from __future__ import annotations

import codecs
import ctypes
import importlib.util
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unicodedata
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from pathlib import Path

for _module, _package in {"docx": "python-docx", "PyQt6": "PyQt6"}.items():
    if importlib.util.find_spec(_module) is None:
        subprocess.check_call([sys.executable, "-m", "pip", "install", _package])
        importlib.invalidate_caches()

from docx import Document
from docx.shared import Pt
from PyQt6.QtCore import QSettings, QSize, Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDesktopServices, QFont, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
    QMenu, QMessageBox, QProgressBar, QPushButton, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QVBoxLayout, QWidget,
)

APP_NAME = "Poem Library Manager"
LANGUAGES = ("Latin", "Cyrillic", "Mixed", "Other")
SQLITE_FILTER = "SQLite (*.sqlite3 *.db);;Все файлы (*.*)"

# Remix Icon files: icons/<ICON_STYLE>/<name>-<ICON_STYLE>.svg, ICON_STYLE is "line" or "fill".
ICON_STYLE = "line"
ICON_ROOT = Path(__file__).resolve().parent / "icons"
ICON_DIR = ICON_ROOT / ICON_STYLE
APP_ICON = ICON_ROOT / "app" / "app.svg"
ICON_SIZE = 20
RULES = (
    "Сканируются только TXT-файлы во всех подпапках. Две или более пустые строки разделяют блоки: "
    "первая строка — заголовок/маркер, далее идёт стих. Исходные файлы не изменяются; "
    "в экспорт попадает только одна копия каждого стиха."
)
COLOR_EXPORT = QColor("#3fb950")
COLOR_DUPLICATE = QColor("#d29922")

SCHEMA_VERSION = 2
SCHEMA = f"""
PRAGMA user_version = {SCHEMA_VERSION};
CREATE TABLE books (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE
);
CREATE TABLE poems (
    id INTEGER PRIMARY KEY,
    normalized TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL
);
CREATE TABLE occurrences (
    id INTEGER PRIMARY KEY,
    book_id INTEGER NOT NULL REFERENCES books(id),
    block_number INTEGER NOT NULL,
    poem_id INTEGER NOT NULL REFERENCES poems(id),
    heading TEXT NOT NULL,
    text TEXT NOT NULL,
    is_canonical INTEGER NOT NULL
);
CREATE VIEW book_poems AS
    SELECT b.path, o.block_number, o.heading, o.text, o.poem_id, o.is_canonical
    FROM occurrences o JOIN books b ON b.id = o.book_id
    ORDER BY o.id;
CREATE VIEW unique_poems AS
    SELECT o.poem_id AS id, b.path, o.block_number, o.heading, o.text, p.language
    FROM occurrences o JOIN books b ON b.id = o.book_id JOIN poems p ON p.id = o.poem_id
    WHERE o.is_canonical = 1
    ORDER BY o.id;
"""


@dataclass
class PoemOccurrence:
    path: Path
    heading: str
    text: str
    block_number: int
    language: str = "Other"


def normalize_poem(text: str) -> str:
    """Normalize typography/spacing but preserve words, punctuation and line order."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u00a0", " ")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"[‐‑‒–—―]", "-", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def detect_language(text: str) -> str:
    """Classify by the dominant alphabetic script in the poem body."""
    cyrillic = latin = 0
    for char in text:
        if not char.isalpha():
            continue
        name = unicodedata.name(char, "")
        if "CYRILLIC" in name:
            cyrillic += 1
        elif "LATIN" in name:
            latin += 1

    if cyrillic == 0 and latin == 0:
        return "Other"
    if cyrillic > latin:
        return "Cyrillic"
    if latin > cyrillic:
        return "Latin"
    return "Mixed"


def read_txt(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1251", "cp1252"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if encoding == "utf-8-sig" and not data.startswith(codecs.BOM_UTF8):
            encoding = "utf-8"
        return text, encoding
    return data.decode("latin-1"), "latin-1"


def split_poems(text: str) -> list[tuple[str, str, int, int]]:
    """
    Two or more consecutive empty lines delimit blocks.
    First non-empty line is the heading/marker; following lines are the poem.
    One empty line inside a block remains a stanza break.
    Returns (heading, poem, first_line, last_line) with 0-based source line numbers.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    empty_count = 0

    for number, line in enumerate(lines):
        if not line.strip():
            empty_count += 1
            if empty_count >= 2:
                if current:
                    blocks.append(current)
                    current = []
            elif current:
                current.append((number, ""))
        else:
            empty_count = 0
            current.append((number, line.rstrip()))

    if current:
        blocks.append(current)

    poems: list[tuple[str, str, int, int]] = []
    for block in blocks:
        while block and not block[0][1]:
            block.pop(0)
        while block and not block[-1][1]:
            block.pop()

        if len(block) < 2:
            continue

        heading = block[0][1].strip()
        poem_text = "\n".join(line for _, line in block[1:]).strip()
        if poem_text:
            poems.append((heading, poem_text, block[0][0], block[-1][0]))

    return poems


def is_generic_heading(heading: str) -> bool:
    """Treat decorative markers and separator-only headings as untitled."""
    return not any(char.isalnum() for char in heading)


def safe_filename(text: str, fallback: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:100].rstrip(" .") or fallback


def poem_title(occurrence: PoemOccurrence) -> str:
    """Real heading, or the first poem line for *** / --- style markers."""
    if is_generic_heading(occurrence.heading):
        return next(
            (line.strip() for line in occurrence.text.splitlines() if line.strip()),
            "Poem",
        )
    return occurrence.heading


def poem_stem(occurrence: PoemOccurrence) -> str:
    return safe_filename(poem_title(occurrence), "Poem")


def load_icon(name: str, palette: QPalette, color: QColor | None = None) -> QIcon:
    """Remix SVGs are black, so recolor them to the theme; a missing file gives an empty icon."""
    path = ICON_DIR / f"{name}-{ICON_STYLE}.svg"
    icon = QIcon()
    if not path.is_file():
        return icon

    renderer = QSvgRenderer(str(path))
    tints = {
        QIcon.Mode.Normal: color or palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText),
        QIcon.Mode.Disabled: palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText),
    }
    for mode, tint in tints.items():
        pixmap = QPixmap(ICON_SIZE * 2, ICON_SIZE * 2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), tint)
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


def unique_path(folder: Path, stem: str, suffix: str = "") -> Path:
    candidate = folder / f"{stem}{suffix}"
    number = 2
    while candidate.exists():
        candidate = folder / f"{stem} ({number}){suffix}"
        number += 1
    return candidate


def build_groups(poems: list[PoemOccurrence]) -> list[list[PoemOccurrence]]:
    """One group per unique poem; group[0] is the copy that gets exported."""
    grouped: dict[str, list[PoemOccurrence]] = defaultdict(list)
    for poem in poems:
        grouped[normalize_poem(poem.text)].append(poem)
    for group in grouped.values():
        group.sort(key=lambda item: is_generic_heading(item.heading))
    return list(grouped.values())


def write_poem(path: Path, occurrence: PoemOccurrence) -> None:
    if path.suffix.lower() == ".docx":
        document = Document()
        if not is_generic_heading(occurrence.heading):
            title = document.add_paragraph()
            title.add_run(occurrence.heading).bold = True
            title.paragraph_format.space_after = Pt(12)
        for stanza in re.split(r"\n(?:[ \t]*\n)+", occurrence.text.strip()):
            paragraph = document.add_paragraph(stanza)
            paragraph.paragraph_format.space_after = Pt(12)
        document.save(path)
    else:
        path.write_text(occurrence.text.rstrip() + "\n", encoding="utf-8")


def remove_poem(occurrence: PoemOccurrence) -> None:
    """Delete one poem block from its source file, keeping the first original as *.bak."""
    text, encoding = read_txt(occurrence.path)
    poems = split_poems(text)
    index = occurrence.block_number - 1
    if index >= len(poems) or normalize_poem(poems[index][1]) != normalize_poem(occurrence.text):
        raise ValueError("Файл изменился после сканирования. Выполни поиск заново.")

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start, end = poems[index][2], poems[index][3] + 1
    while end < len(lines) and not lines[end].strip():
        end += 1
    if end == len(lines):
        while start > 0 and not lines[start - 1].strip():
            start -= 1

    kept = lines[:start] + lines[end:]
    while kept and not kept[-1].strip():
        kept.pop()
    eol = "\r\n" if "\r\n" in text else "\n"
    data = (eol.join(kept) + eol if kept else "").encode(encoding)

    backup = occurrence.path.with_name(occurrence.path.name + ".bak")
    if not backup.exists():
        shutil.copy2(occurrence.path, backup)
    temp = occurrence.path.with_name(occurrence.path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, occurrence.path)


def save_backup(path: Path, groups: list[list[PoemOccurrence]]) -> None:
    """Books are stored one after another, poems in book order; occurrences.id is the reading order."""
    temp = path.with_name(path.name + ".tmp")
    temp.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(temp)) as conn, conn:
            conn.executescript(SCHEMA)
            copies = []
            for group in groups:
                poem_id = conn.execute(
                    "INSERT INTO poems (normalized, language) VALUES (?, ?)",
                    (normalize_poem(group[0].text), group[0].language),
                ).lastrowid
                copies.extend((item, poem_id, index == 0) for index, item in enumerate(group))

            copies.sort(key=lambda copy: (str(copy[0].path).casefold(), copy[0].block_number))
            book_ids: dict[Path, int] = {}
            for item, poem_id, is_canonical in copies:
                if item.path not in book_ids:
                    book_ids[item.path] = conn.execute(
                        "INSERT INTO books (path) VALUES (?)", (str(item.path),)
                    ).lastrowid
                conn.execute(
                    "INSERT INTO occurrences (book_id, block_number, poem_id, heading, text, "
                    "is_canonical) VALUES (?, ?, ?, ?, ?, ?)",
                    (book_ids[item.path], item.block_number, poem_id,
                     item.heading, item.text, is_canonical),
                )
        os.replace(temp, path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def load_backup(path: Path) -> list[list[PoemOccurrence]]:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Файл резервной копии повреждён.")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Резервная копия создана другой версией программы.")
        rows = conn.execute(
            "SELECT o.poem_id, b.path, o.block_number, o.heading, o.text, p.language, o.is_canonical "
            "FROM occurrences o JOIN books b ON b.id = o.book_id JOIN poems p ON p.id = o.poem_id "
            "ORDER BY o.id"
        ).fetchall()

    grouped: dict[int, list[tuple[bool, PoemOccurrence]]] = defaultdict(list)
    for poem_id, source, block_number, heading, text, language, is_canonical in rows:
        grouped[poem_id].append(
            (not is_canonical, PoemOccurrence(Path(source), heading, text, block_number, language))
        )
    return [[item for _, item in sorted(copies, key=lambda copy: copy[0])] for copies in grouped.values()]


class ScanWorker(QThread):
    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    finished_scan = pyqtSignal(object, object, int)

    def __init__(self, root: Path):
        super().__init__()
        self.root = root

    def run(self):
        language_folders = {name.casefold() for name in LANGUAGES}
        files = sorted(
            (
                path for path in self.root.rglob("*")
                if path.is_file()
                and path.suffix.lower() == ".txt"
                and not path.name.startswith("~$")
                and not any(part.casefold() in language_folders
                            for part in path.relative_to(self.root).parts[:-1])
            ),
            key=lambda path: str(path).casefold(),
        )

        all_poems: list[PoemOccurrence] = []
        errors: list[tuple[Path, str]] = []
        total = len(files)

        for index, path in enumerate(files, 1):
            try:
                self.status.emit(f"Проверка: {path.relative_to(self.root)}")
                for block_number, (heading, poem_text, *_) in enumerate(
                    split_poems(read_txt(path)[0]), 1
                ):
                    if len(normalize_poem(poem_text)) < 20:
                        continue
                    all_poems.append(
                        PoemOccurrence(
                            path=path,
                            heading=heading,
                            text=poem_text,
                            block_number=block_number,
                            language=detect_language(poem_text),
                        )
                    )
            except Exception as exc:
                errors.append((path, str(exc)))

            self.progress.emit(index, total)

        self.finished_scan.emit(build_groups(all_poems), errors, total)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 760)

        self.settings = QSettings(APP_NAME, APP_NAME)
        saved_root = self.settings.value("root", "")
        self.root: Path | None = (
            Path(saved_root) if saved_root and Path(saved_root).is_dir() else None
        )
        self.worker: ScanWorker | None = None
        self.groups: list[list[PoemOccurrence]] = []

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        layout.addWidget(self.intro)
        self.update_intro()

        controls = QHBoxLayout()
        self.highlight_checkbox = QCheckBox("Подсвечивать дубликаты")
        self.highlight_checkbox.setChecked(True)
        self.highlight_checkbox.toggled.connect(self.refresh_results)
        controls.addWidget(self.highlight_checkbox)
        controls.addStretch()

        self.open_root_button = self.make_button("Открыть папку…", "folder-open", self.choose_root)
        self.scan_button = self.make_button("Начать поиск", "search", self.start_scan)
        self.backup_button = self.make_button("Резервная копия…", "database-2", self.backup_library)
        self.restore_button = self.make_button("Восстановить из копии…", "history", self.restore_library)
        self.export_button = self.make_button(
            "Экспортировать уникальные (DOCX)…", "file-word", self.export_unique
        )
        for button in (self.open_root_button, self.scan_button, self.backup_button, self.restore_button, self.export_button):
            controls.addWidget(button)
        layout.addLayout(controls)

        self.progress = QProgressBar()
        layout.addWidget(self.progress)

        self.status_label = QLabel("Готов к поиску." if self.root else "Сначала выбери корневую папку со стихами.")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.results = QTreeWidget()
        self.results.setHeaderLabels(["Стихотворение", "Файл", "Блок", "Папка", "Статус"])
        for column, width in enumerate((250, 230, 50, 150)):
            self.results.setColumnWidth(column, width)
        self.results.setIconSize(QSize(16, 16))
        self.results.currentItemChanged.connect(self.show_selected)
        self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self.show_context_menu)
        splitter.addWidget(self.results)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Выбери стихотворение слева для просмотра.")
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        self.save_button = self.make_button("Сохранить выбранный стих как…", "save", self.save_selected)
        bottom.addWidget(self.save_button)

        self.delete_button = self.make_button(
            "Удалить дубликат из файла…", "delete-bin", self.delete_selected
        )
        bottom.addWidget(self.delete_button)

        self.open_button = self.make_button(
            "Открыть папку исходного файла", "external-link", self.open_selected_folder
        )
        bottom.addWidget(self.open_button)
        bottom.addStretch()
        layout.addLayout(bottom)

        self.update_buttons()

    def make_button(self, text: str, icon_name: str, slot) -> QPushButton:
        button = QPushButton(load_icon(icon_name, self.palette()), text)
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.clicked.connect(slot)
        return button

    def update_buttons(self):
        scanning = bool(self.worker and self.worker.isRunning())
        has_library = bool(self.groups)
        has_selection = self.selected_occurrence() is not None
        self.open_root_button.setEnabled(not scanning)
        self.scan_button.setEnabled(not scanning and self.root is not None)
        self.restore_button.setEnabled(not scanning)
        self.backup_button.setEnabled(has_library and not scanning)
        self.export_button.setEnabled(has_library and not scanning)
        self.save_button.setEnabled(has_selection)
        item = self.results.currentItem()
        self.delete_button.setEnabled(
            has_selection and item.parent() is not None and not scanning
        )
        self.open_button.setEnabled(has_selection)

    def update_intro(self):
        self.intro.setText(f"Корневая папка: {self.root or 'не выбрана'}\n{RULES}")

    def start_dir(self) -> str:
        return str(self.root or Path.home())

    def choose_root(self):
        folder = QFileDialog.getExistingDirectory(self, "Корневая папка со стихами", self.start_dir())
        if not folder:
            return
        self.root = Path(folder)
        self.settings.setValue("root", folder)
        self.groups = []
        self.results.clear()
        self.preview.clear()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.update_intro()
        self.status_label.setText("Папка выбрана. Нажми «Начать поиск».")
        self.update_buttons()

    def display_folder(self, path: Path) -> str:
        if self.root is None:
            return str(path.parent)
        try:
            folder = str(path.parent.relative_to(self.root))
        except ValueError:
            return str(path.parent)
        return "(корневая папка)" if folder == "." else folder

    def stats_text(self) -> str:
        total = sum(len(group) for group in self.groups)
        duplicates = sum(1 for group in self.groups if len(group) > 1)
        return (
            f"Найдено стихов: {total}. Уникальных: {len(self.groups)}. "
            f"Лишних копий: {total - len(self.groups)}. Групп дубликатов: {duplicates}."
        )

    def start_scan(self):
        if self.root is None or (self.worker and self.worker.isRunning()):
            return

        self.results.clear()
        self.preview.clear()
        self.groups = []
        self.progress.setRange(0, 0)
        self.status_label.setText("Подготовка к сканированию…")

        self.worker = ScanWorker(self.root)
        self.worker.progress.connect(self.update_progress)
        self.worker.status.connect(self.status_label.setText)
        self.worker.finished_scan.connect(self.scan_finished)
        self.worker.start()
        self.update_buttons()

    def update_progress(self, current: int, total: int):
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(current)

    def scan_finished(self, groups, errors, total_files):
        self.worker.wait()
        self.progress.setRange(0, max(total_files, 1))
        self.progress.setValue(max(total_files, 1))
        self.load_library(groups)

        self.status_label.setText(
            f"Готово. Проверено TXT-файлов: {total_files}. {self.stats_text()} "
            f"Ошибок чтения: {len(errors)}."
        )

        if errors:
            details = "\n".join(f"{path}: {error}" for path, error in errors[:15])
            if len(errors) > 15:
                details += f"\n… и ещё {len(errors) - 15}."
            QMessageBox.warning(self, "Некоторые файлы не удалось прочитать", details)

        if not groups:
            self.preview.setPlainText("Стихотворения по заданной структуре не найдены.")

    def load_library(self, groups):
        self.groups = groups
        self.refresh_results()
        if self.results.topLevelItemCount():
            self.results.setCurrentItem(self.results.topLevelItem(0))
        self.update_buttons()

    def refresh_results(self, *_):
        self.results.clear()
        duplicate_groups = [group for group in self.groups if len(group) > 1]
        duplicate_groups.sort(key=lambda group: (-len(group), poem_title(group[0]).casefold()))
        highlight = self.highlight_checkbox.isChecked()
        export_icon = load_icon("check", self.palette(), COLOR_EXPORT)
        duplicate_icon = load_icon("file-copy", self.palette(), COLOR_DUPLICATE)
        bold = QFont(self.font())
        bold.setBold(True)

        for group_number, group in enumerate(duplicate_groups, 1):
            parent = QTreeWidgetItem([
                f"#{group_number}  {poem_title(group[0])}", "", "", "", f"копий: {len(group)}",
            ])
            parent.setFont(0, bold)
            parent.setData(0, Qt.ItemDataRole.UserRole, group[0])
            self.results.addTopLevelItem(parent)
            if highlight:
                for column in range(5):
                    parent.setBackground(column, QBrush(QColor(255, 190, 0, 45)))

            for index, occurrence in enumerate(group):
                exported = index == 0
                child = QTreeWidgetItem([
                    occurrence.heading,
                    occurrence.path.stem,
                    str(occurrence.block_number),
                    self.display_folder(occurrence.path),
                    "В экспорт" if exported else "Дубликат",
                ])
                child.setIcon(4, export_icon if exported else duplicate_icon)
                child.setToolTip(1, str(occurrence.path))
                child.setData(0, Qt.ItemDataRole.UserRole, occurrence)
                if highlight:
                    child.setForeground(4, QBrush(COLOR_EXPORT if exported else COLOR_DUPLICATE))
                parent.addChild(child)
            parent.setExpanded(True)

        if self.groups and not duplicate_groups:
            self.results.addTopLevelItem(QTreeWidgetItem(["Дубликаты не найдены — все стихи уникальны"]))

    def selected_occurrence(self):
        item = self.results.currentItem()
        if item is None:
            return None
        value = item.data(0, Qt.ItemDataRole.UserRole)
        return value if isinstance(value, PoemOccurrence) else None

    def show_selected(self, current, previous):
        occurrence = self.selected_occurrence()
        if occurrence is None:
            self.preview.clear()
        else:
            self.preview.setPlainText(
                f"{occurrence.heading}\n\n{occurrence.text}\n\n{'─' * 24}\n"
                f"Язык: {occurrence.language}\n"
                f"Файл: {occurrence.path.name}\n"
                f"Путь: {occurrence.path.parent}\n"
                f"Блок: {occurrence.block_number}"
            )
        self.update_buttons()

    def show_context_menu(self, position):
        item = self.results.itemAt(position)
        if item is None or item.parent() is None:
            return
        self.results.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction(self.delete_button.icon(), "Удалить дубликат из файла…", self.delete_selected)
        menu.exec(self.results.viewport().mapToGlobal(position))

    def delete_selected(self):
        item = self.results.currentItem()
        occurrence = self.selected_occurrence()
        if occurrence is None or item.parent() is None:
            return
        group = next(group for group in self.groups if any(o is occurrence for o in group))

        answer = QMessageBox.question(
            self, "Удалить из файла",
            f"Удалить стихотворение из исходного файла?\n\n"
            f"Файл: {occurrence.path}\nБлок {occurrence.block_number}: {occurrence.heading}\n\n"
            f"Других копий останется: {len(group) - 1}.\n"
            "Перед первой правкой файла рядом создаётся его копия *.bak.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            remove_poem(occurrence)
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось удалить", str(exc))
            return

        group[:] = [o for o in group if o is not occurrence]
        for other in (o for g in self.groups for o in g):
            if other.path == occurrence.path and other.block_number > occurrence.block_number:
                other.block_number -= 1

        row = self.results.indexOfTopLevelItem(item.parent())
        self.refresh_results()
        count = self.results.topLevelItemCount()
        self.results.setCurrentItem(self.results.topLevelItem(min(row, count - 1)))
        self.status_label.setText(
            f"Удалено из {occurrence.path.name}, блок {occurrence.block_number}. {self.stats_text()}"
        )

    def save_selected(self):
        occurrence = self.selected_occurrence()
        if occurrence is None:
            return

        suggested = str(occurrence.path.parent / f"{poem_stem(occurrence)}.docx")
        filename, _ = QFileDialog.getSaveFileName(
            self, "Сохранить стихотворение", suggested,
            "Word (*.docx);;Текстовые файлы (*.txt)",
        )
        if not filename:
            return

        destination = Path(filename)
        if destination.suffix.lower() not in (".docx", ".txt"):
            destination = destination.with_suffix(".docx")
        try:
            write_poem(destination, occurrence)
            self.status_label.setText(f"Сохранено: {destination}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))

    def export_unique(self):
        if not self.groups:
            return

        destination_root = QFileDialog.getExistingDirectory(
            self, "Выбери папку для экспорта стихотворений", self.start_dir()
        )
        if not destination_root:
            return

        export_root = Path(destination_root)
        counts = dict.fromkeys(LANGUAGES, 0)
        errors = []
        source_folders: dict[tuple[str, Path], Path] = {}

        for group in self.groups:
            occurrence = group[0]
            key = (occurrence.language, occurrence.path)
            try:
                if key not in source_folders:
                    folder = unique_path(
                        export_root / occurrence.language,
                        safe_filename(occurrence.path.stem, "Без названия"),
                    )
                    folder.mkdir(parents=True)
                    source_folders[key] = folder

                write_poem(
                    unique_path(source_folders[key], poem_stem(occurrence), ".docx"),
                    occurrence,
                )
                counts[occurrence.language] += 1
            except Exception as exc:
                errors.append(f"{occurrence.path}: {exc}")

        skipped = sum(len(group) - 1 for group in self.groups)
        summary = (
            "Экспорт завершён.\n\n"
            + "\n".join(f"{name}: {count}" for name, count in counts.items())
            + f"\n\nПропущено дубликатов: {skipped}\n"
            "Структура: язык → исходный файл → отдельные стихотворения\n"
            f"Папка: {export_root}"
        )
        if errors:
            summary += f"\n\nОшибок: {len(errors)}\n" + "\n".join(errors[:10])
        QMessageBox.information(self, "Экспорт стихотворений", summary)
        self.status_label.setText(
            f"Экспортировано стихотворений: {sum(counts.values())}. Папка: {export_root}"
        )

    def backup_library(self):
        suggested = Path(self.start_dir()) / f"PoemLibrary_Backup_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
        filename, _ = QFileDialog.getSaveFileName(
            self, "Сохранить резервную копию", str(suggested), SQLITE_FILTER
        )
        if not filename:
            return
        try:
            save_backup(Path(filename), self.groups)
            self.status_label.setText(f"Резервная копия сохранена: {filename}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка резервного копирования", str(exc))

    def restore_library(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "Восстановить из резервной копии", self.start_dir(), SQLITE_FILTER
        )
        if not filename:
            return
        try:
            groups = load_backup(Path(filename))
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось восстановить", str(exc))
            return

        self.preview.clear()
        self.load_library(groups)
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.status_label.setText(f"Восстановлено из {Path(filename).name}. {self.stats_text()}")

    def closeEvent(self, event):
        if self.worker:
            self.worker.wait()
        super().closeEvent(event)

    def open_selected_folder(self):
        occurrence = self.selected_occurrence()
        if occurrence is None:
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(occurrence.path.parent))):
            QMessageBox.warning(self, "Не удалось открыть папку", str(occurrence.path.parent))


def main():
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PoemLibraryManager")
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(APP_ICON)))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
