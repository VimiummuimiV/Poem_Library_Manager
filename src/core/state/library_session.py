"""The library as the user left it, restored at the next start: open folders, open poem, scroll places, cursor."""

from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from core.state.ui_state import ui_state
from helpers.files import portable_path

_STATE_KEY = "library_session"


@dataclass
class LibrarySession:
    """What a restart brings back; paths are relative to the library folder, places are scroll bar values."""

    open_folders: list[str] = field(default_factory=list)
    open_file: str = ""
    current: str = ""
    tree_scroll: int = 0
    desk_scroll: list[int] = field(default_factory=lambda: [0, 0])
    cursor: int = 0
    text_focused: bool = False
    splitter: str = ""
    tree_hidden: bool = False


def save_session(root: Path, session: LibrarySession) -> None:
    """Remember the session of the library folder."""
    ui_state.set(_STATE_KEY, {"root": str(root), **asdict(session)})


def load_session(root: Path) -> LibrarySession | None:
    """Return the remembered session, None when there is none for this library folder."""
    stored = ui_state.get(_STATE_KEY)
    if not stored or stored.get("root") != str(root):
        return None
    names = {item.name for item in fields(LibrarySession)}
    return LibrarySession(**{key: value for key, value in stored.items() if key in names})


def relative_text(root: Path, path: Path | None) -> str:
    """The path inside the library folder as stored text; empty for nothing, the folder itself or a path outside."""
    if path is None or path == root or not path.is_relative_to(root):
        return ""
    return path.relative_to(root).as_posix()


def absolute_path(root: Path, text: str) -> Path | None:
    """The path of stored text inside the library folder, None when nothing was stored."""
    return root / portable_path(text) if text else None
