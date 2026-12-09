"""Self-update from GitHub: compare the installed commit with the branch head, stage the changed files, apply them at the next start."""

import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from core.state.json_state import JsonState
from helpers.data import get_app_dir, get_data_dir
from settings.config import config

# "owner/repository" on GitHub; updates stay off while it is empty
REPOSITORY = "VimiummuimiV/Poem_Library_Manager"
_BRANCH = "main"
_SOURCE_PREFIX = "src/"
_REQUIREMENTS_PATH = (
    "requirements.txt"  # beside src/, applied with the update: dependencies.py installs the packages at the start
)
_INSTALLED_COMMIT_FILE = "installed_commit.txt"
_state = JsonState("update.json")
_STATE_KEY = "check"
_STAGING_FOLDER = "update"
_MANIFEST_NAME = "manifest.json"
_STAGED_FILES_NAME = "files"
_ARCHIVE_NAME = "archive.zip"
_COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")
_SHORT_COMMIT_LENGTH = 7
_COMPARE_FILE_LIMIT = 300
_DOWNLOAD_WORKERS = 8
_DOWNLOAD_CHUNK_BYTES = 1 << 16
_CHECK_TIMEOUT_SECONDS = 20
_DOWNLOAD_TIMEOUT_SECONDS = 60
_SECONDS_PER_DAY = 86400
_USER_AGENT = "Poem_Library_Manager-updater"


@dataclass
class UpdateInfo:
    """An available update: the commit to install, its release notes and the files it changes."""

    latest_commit: str
    messages: list[str]  # commit messages between the installed and the latest commit, newest first
    written_paths: list[str]  # repository paths to download
    removed_paths: list[str]  # repository paths to delete
    outside_paths: list[str]  # changed files outside src/ and requirements.txt: the app cannot apply them
    needs_archive: bool = False  # the changes cannot be listed: download the whole repository once


def is_configured() -> bool:
    """True once the repository of the updates is set."""
    return bool(REPOSITORY)


def short_commit(commit: str) -> str:
    """The first characters of a commit hash, as GitHub shows it."""
    return commit[:_SHORT_COMMIT_LENGTH]


def changes_url(info: UpdateInfo) -> str:
    """The GitHub page of the update: the commits and changed files, or the latest commit when the history cannot be compared."""
    current = installed_commit()
    if current is None or not info.messages:
        return f"https://github.com/{REPOSITORY}/commit/{info.latest_commit}"
    return f"https://github.com/{REPOSITORY}/compare/{current}...{info.latest_commit}"


def is_development_checkout() -> bool:
    """True when the app runs from a git working copy, which an update must never overwrite."""
    return (get_app_dir().parent / ".git").exists()


def installed_commit() -> str | None:
    """The commit the files of the app come from; None until the first check records it."""
    try:
        commit = (get_app_dir() / _INSTALLED_COMMIT_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return commit if _COMMIT_PATTERN.fullmatch(commit) else None


def is_check_due() -> bool:
    """True when the automatic check is on and the days between checks have passed."""
    if not config.get("update_auto_check") or not is_configured():
        return False
    last = _state.get(_STATE_KEY, {}).get("last_checked_at")
    return not isinstance(last, int) or time.time() - last >= config.get("update_interval_days") * _SECONDS_PER_DAY


def saved_update() -> UpdateInfo | None:
    """The update found by an earlier check that is still newer than the installed files."""
    try:
        info = UpdateInfo(**_state.get(_STATE_KEY, {}).get("available"))
    except TypeError:
        return None
    current = installed_commit()
    return None if current is None or info.latest_commit == current else info


def save_check_result(info: UpdateInfo | None) -> None:
    """Remember when the check ran and the update it found, if any."""
    _state.set(_STATE_KEY, {"last_checked_at": int(time.time()), "available": asdict(info) if info else None})


def check_for_update() -> UpdateInfo | None:
    """The available update, or None when the app is current. The first run only records the installed commit."""
    if is_development_checkout():
        return None
    latest = _fetch_latest_commit()
    current = installed_commit()
    if current is None:
        (get_app_dir() / _INSTALLED_COMMIT_FILE).write_text(latest, encoding="utf-8")
        return None
    if current == latest:
        return None
    return _build_update_info(current, latest)


def _request(url: str, accept: str = "") -> Request:
    headers = {"User-Agent": _USER_AGENT}
    if accept:
        headers["Accept"] = accept
    return Request(url, headers=headers)


def _fetch_latest_commit() -> str:
    url = f"https://api.github.com/repos/{REPOSITORY}/commits/{_BRANCH}"
    with urlopen(_request(url, "application/vnd.github.sha"), timeout=_CHECK_TIMEOUT_SECONDS) as response:
        commit = response.read().decode().strip()
    if not _COMMIT_PATTERN.fullmatch(commit):
        raise ValueError(f"Unexpected commit answer: {commit[:80]}")
    return commit


def _build_update_info(current: str, latest: str) -> UpdateInfo:
    url = f"https://api.github.com/repos/{REPOSITORY}/compare/{current}...{latest}"
    try:
        with urlopen(_request(url), timeout=_CHECK_TIMEOUT_SECONDS) as response:
            data = json.load(response)
    except HTTPError as error:
        if error.code == 404:  # the installed commit is gone from the history
            return UpdateInfo(latest, [], [], [], [], needs_archive=True)
        raise
    written, removed, outside = [], [], []
    for entry in data.get("files", []):
        path, status = entry["filename"], entry["status"]
        previous_path = entry.get("previous_filename")
        if status in ("removed", "renamed") and (previous_path or path).startswith(_SOURCE_PREFIX):
            removed.append(previous_path or path)
        if status in ("removed", "unchanged"):
            continue
        (written if path.startswith(_SOURCE_PREFIX) or path == _REQUIREMENTS_PATH else outside).append(path)
    messages = [commit["commit"]["message"].strip() for commit in reversed(data.get("commits", []))]
    needs_archive = data.get("status") != "ahead" or len(data.get("files", [])) >= _COMPARE_FILE_LIMIT
    return UpdateInfo(latest, messages, written, removed, outside, needs_archive)


def stage_update(info: UpdateInfo) -> None:
    """Download the update into Poem_Library_Manager_Data/update; apply_pending_update installs it at the next start."""
    staging = get_data_dir() / _STAGING_FOLDER
    shutil.rmtree(staging, ignore_errors=True)
    (staging / _STAGED_FILES_NAME).mkdir(parents=True)
    if info.needs_archive:
        _stage_archive(info.latest_commit, staging)
    else:
        raw_url = f"https://raw.githubusercontent.com/{REPOSITORY}/{info.latest_commit}"
        with ThreadPoolExecutor(max_workers=_DOWNLOAD_WORKERS) as pool:
            list(pool.map(lambda path: _stage_file(raw_url, path, _staged_path(staging, path)), info.written_paths))
    removed = [] if info.needs_archive else [path[len(_SOURCE_PREFIX) :] for path in info.removed_paths]
    manifest = {"commit": info.latest_commit, "removed": removed}
    (staging / _MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")  # last: marks a complete download


def _staged_path(staging: Path, path: str) -> Path:
    """Where a repository path is kept until it is applied: the source files under files/, requirements.txt beside it."""
    return staging / path if path == _REQUIREMENTS_PATH else staging / _STAGED_FILES_NAME / path[len(_SOURCE_PREFIX) :]


def _stage_file(raw_url: str, path: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    _download(f"{raw_url}/{quote(path)}", target)


def _stage_archive(commit: str, staging: Path) -> None:
    archive_path = staging / _ARCHIVE_NAME
    _download(f"https://github.com/{REPOSITORY}/archive/{commit}.zip", archive_path)
    root = staging.resolve()
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            _, _, path = member.filename.partition("/")  # the first folder is the repository name
            if member.is_dir() or not (path.startswith(_SOURCE_PREFIX) or path == _REQUIREMENTS_PATH):
                continue
            target = _staged_path(staging, path).resolve()
            if root not in target.parents:
                raise ValueError(f"Unsafe path in the archive: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, open(target, "wb") as destination:
                shutil.copyfileobj(source, destination)
    archive_path.unlink()


def _download(url: str, target: Path) -> None:
    with urlopen(_request(url), timeout=_DOWNLOAD_TIMEOUT_SECONDS) as response, open(target, "wb") as file:
        shutil.copyfileobj(response, file, _DOWNLOAD_CHUNK_BYTES)


def apply_pending_update() -> bool:
    """Install the staged update into the app folder; True when files were replaced and the app must restart."""
    staging = get_data_dir() / _STAGING_FOLDER
    manifest_path = staging / _MANIFEST_NAME
    if not manifest_path.exists():
        return False
    app_dir = get_app_dir()
    staged_files = staging / _STAGED_FILES_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for relative_path in manifest["removed"]:
            _remove_file(app_dir, app_dir / relative_path)
        if (staging / _REQUIREMENTS_PATH).is_file():
            shutil.copy2(staging / _REQUIREMENTS_PATH, app_dir.parent / _REQUIREMENTS_PATH)
        relative_paths = [path.relative_to(staged_files) for path in staged_files.rglob("*") if path.is_file()]
        for relative_path in sorted(
            relative_paths, key=lambda path: path == Path("main.py")
        ):  # the entry point goes last
            target = app_dir / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(staged_files / relative_path, target)
        (app_dir / _INSTALLED_COMMIT_FILE).write_text(manifest["commit"], encoding="utf-8")
    except Exception as error:
        print(f"Update was not applied: {error}")
        return False
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return True


def _remove_file(app_dir: Path, path: Path) -> None:
    """Delete a file and the folders it leaves empty, never above the app folder."""
    path.unlink(missing_ok=True)
    for folder in path.parents:
        if folder == app_dir or not folder.is_dir() or any(folder.iterdir()):
            return
        folder.rmdir()


def relaunch_application() -> None:
    """Start a new instance of the app that outlives this process."""
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, *sys.argv], **options)
