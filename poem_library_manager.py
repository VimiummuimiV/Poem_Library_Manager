from __future__ import annotations

import importlib.util
import os
import re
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
from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QSplitter, QTreeWidget,
    QTreeWidgetItem, QPlainTextEdit, QVBoxLayout, QWidget,
)

APP_NAME = "Poem Library Manager"
LANGUAGES = ("Latin", "Cyrillic", "Mixed", "Other")
SQLITE_FILTER = "SQLite (*.sqlite3 *.db);;Все файлы (*.*)"

SCHEMA = """
CREATE TABLE poems (
    id INTEGER PRIMARY KEY,
    normalized TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL
);
CREATE TABLE occurrences (
    id INTEGER PRIMARY KEY,
    poem_id INTEGER NOT NULL REFERENCES poems(id),
    source_path TEXT NOT NULL,
    block_number INTEGER NOT NULL,
    heading TEXT NOT NULL,
    text TEXT NOT NULL,
    is_canonical INTEGER NOT NULL
);
CREATE VIEW unique_poems AS
    SELECT p.id, o.heading, o.text, p.language, o.source_path
    FROM poems p JOIN occurrences o ON o.poem_id = p.id AND o.is_canonical = 1;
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


def read_txt(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def split_poems(text: str) -> list[tuple[str, str]]:
    """
    Two or more consecutive empty lines delimit blocks.
    First non-empty line is the heading/marker; following lines are the poem.
    One empty line inside a block remains a stanza break.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[list[str]] = []
    current: list[str] = []
    empty_count = 0

    for line in lines:
        if not line.strip():
            empty_count += 1
            if empty_count >= 2:
                if current:
                    blocks.append(current)
                    current = []
            elif current:
                current.append("")
        else:
            if empty_count >= 2:
                current = []
            empty_count = 0
            current.append(line.rstrip())

    if current:
        blocks.append(current)

    poems: list[tuple[str, str]] = []
    for block in blocks:
        while block and not block[0].strip():
            block.pop(0)
        while block and not block[-1].strip():
            block.pop()

        if len(block) < 2:
            continue

        heading = block[0].strip()
        poem_text = "\n".join(block[1:]).strip()
        if poem_text:
            poems.append((heading, poem_text))

    return poems


def is_generic_heading(heading: str) -> bool:
    """Treat decorative markers and separator-only headings as untitled."""
    return not any(char.isalnum() for char in heading)


def safe_filename(text: str, fallback: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:100].rstrip(" .") or fallback


def poem_stem(occurrence: PoemOccurrence) -> str:
    """Real heading, or the first poem line for *** / --- style markers."""
    if is_generic_heading(occurrence.heading):
        first_line = next(
            (line.strip() for line in occurrence.text.splitlines() if line.strip()),
            "Poem",
        )
        return safe_filename(first_line, "Poem")
    return safe_filename(occurrence.heading, "Poem")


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


def save_backup(path: Path, groups: list[list[PoemOccurrence]]) -> None:
    """Write to a temp file and swap it in, so a failure never damages an existing backup."""
    temp = path.with_name(path.name + ".tmp")
    temp.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(temp)) as conn, conn:
            conn.executescript(SCHEMA)
            for group in groups:
                poem_id = conn.execute(
                    "INSERT INTO poems (normalized, language) VALUES (?, ?)",
                    (normalize_poem(group[0].text), group[0].language),
                ).lastrowid
                conn.executemany(
                    "INSERT INTO occurrences (poem_id, source_path, block_number, "
                    "heading, text, is_canonical) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (poem_id, str(item.path), item.block_number,
                         item.heading, item.text, index == 0)
                        for index, item in enumerate(group)
                    ],
                )
        os.replace(temp, path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def load_backup(path: Path) -> list[list[PoemOccurrence]]:
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Файл резервной копии повреждён.")
        rows = conn.execute(
            "SELECT o.poem_id, o.source_path, o.block_number, o.heading, o.text, p.language "
            "FROM occurrences o JOIN poems p ON p.id = o.poem_id "
            "ORDER BY o.poem_id, o.is_canonical DESC, o.id"
        ).fetchall()

    return [
        [
            PoemOccurrence(Path(source), heading, text, block_number, language)
            for _, source, block_number, heading, text, language in group_rows
        ]
        for _, group_rows in groupby(rows, key=lambda row: row[0])
    ]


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
                for block_number, (heading, poem_text) in enumerate(
                    split_poems(read_txt(path)), 1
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
        self.resize(1180, 760)

        # Search starts in the folder containing this script.
        self.root = Path(__file__).resolve().parent
        self.worker: ScanWorker | None = None
        self.groups: list[list[PoemOccurrence]] = []

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        intro = QLabel(
            f"Корневая папка: {self.root}\n"
            "Сканируются только TXT-файлы во всех подпапках. Две или более пустые "
            "строки разделяют блоки: первая строка — заголовок/маркер, далее идёт стих. "
            "Исходные файлы не изменяются; в экспорт попадает только одна копия каждого стиха."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        controls = QHBoxLayout()
        self.highlight_checkbox = QCheckBox("Подсвечивать дубликаты")
        self.highlight_checkbox.setChecked(True)
        self.highlight_checkbox.toggled.connect(self.refresh_results)
        controls.addWidget(self.highlight_checkbox)
        controls.addStretch()

        self.scan_button = QPushButton("Начать поиск")
        self.scan_button.clicked.connect(self.start_scan)
        controls.addWidget(self.scan_button)

        self.backup_button = QPushButton("Резервная копия…")
        self.backup_button.clicked.connect(self.backup_library)
        controls.addWidget(self.backup_button)

        self.restore_button = QPushButton("Восстановить из копии…")
        self.restore_button.clicked.connect(self.restore_library)
        controls.addWidget(self.restore_button)

        self.export_button = QPushButton("Экспортировать уникальные (DOCX)…")
        self.export_button.clicked.connect(self.export_unique)
        controls.addWidget(self.export_button)
        layout.addLayout(controls)

        self.progress = QProgressBar()
        layout.addWidget(self.progress)

        self.status_label = QLabel("Готов к поиску.")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.results = QTreeWidget()
        self.results.setHeaderLabels(["Результаты", "Файл и расположение"])
        self.results.setColumnWidth(0, 340)
        self.results.currentItemChanged.connect(self.show_selected)
        splitter.addWidget(self.results)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Выбери стихотворение слева для просмотра.")
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        self.save_button = QPushButton("Сохранить выбранный стих как…")
        self.save_button.clicked.connect(self.save_selected)
        bottom.addWidget(self.save_button)

        self.open_button = QPushButton("Открыть папку исходного файла")
        self.open_button.clicked.connect(self.open_selected_folder)
        bottom.addWidget(self.open_button)
        bottom.addStretch()
        layout.addLayout(bottom)

        self.update_buttons()

    def update_buttons(self):
        scanning = bool(self.worker and self.worker.isRunning())
        has_library = bool(self.groups)
        has_selection = self.selected_occurrence() is not None
        self.scan_button.setEnabled(not scanning)
        self.restore_button.setEnabled(not scanning)
        self.backup_button.setEnabled(has_library and not scanning)
        self.export_button.setEnabled(has_library and not scanning)
        self.save_button.setEnabled(has_selection)
        self.open_button.setEnabled(has_selection)

    def display_path(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)

    def stats_text(self) -> str:
        total = sum(len(group) for group in self.groups)
        duplicates = sum(1 for group in self.groups if len(group) > 1)
        return (
            f"Найдено стихов: {total}. Уникальных: {len(self.groups)}. "
            f"Лишних копий: {total - len(self.groups)}. Групп дубликатов: {duplicates}."
        )

    def start_scan(self):
        if self.worker and self.worker.isRunning():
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
        self.progress.setRange(0, max(total_files, 1))
        self.progress.setValue(max(total_files, 1))
        self.worker = None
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
        duplicate_groups.sort(key=lambda group: (-len(group), group[0].heading.casefold()))
        highlight = self.highlight_checkbox.isChecked()

        for group_number, group in enumerate(duplicate_groups, 1):
            parent = QTreeWidgetItem([
                f"Дубликат #{group_number} — копий: {len(group)}",
                f"Заголовок: {group[0].heading}",
            ])
            parent.setData(0, Qt.ItemDataRole.UserRole, group[0])
            self.results.addTopLevelItem(parent)

            for index, occurrence in enumerate(group):
                note = " | идёт в экспорт" if index == 0 else ""
                child = QTreeWidgetItem([
                    f"{occurrence.path.name} — блок {occurrence.block_number}",
                    f"{self.display_path(occurrence.path)} | {occurrence.language}{note}",
                ])
                child.setData(0, Qt.ItemDataRole.UserRole, occurrence)
                parent.addChild(child)

                if highlight:
                    for column in range(2):
                        child.setBackground(column, QBrush(QColor("#fff0b3")))
                        child.setForeground(column, QBrush(QColor("#3b2d00")))

            if highlight:
                for column in range(2):
                    parent.setBackground(column, QBrush(QColor("#ffe08a")))
                    parent.setForeground(column, QBrush(QColor("#352600")))
            parent.setExpanded(True)

        if self.groups and not duplicate_groups:
            item = QTreeWidgetItem(["Дубликаты не найдены", "Все найденные стихи уникальны"])
            self.results.addTopLevelItem(item)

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
                f"{occurrence.heading}\n\n{occurrence.text}\n\n"
                f"Язык: {occurrence.language}\n"
                f"Файл: {occurrence.path}\n"
                f"Блок: {occurrence.block_number}"
            )
        self.update_buttons()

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
            self, "Выбери папку для экспорта стихотворений", str(self.root)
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
        suggested = self.root / f"PoemLibrary_Backup_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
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
            self, "Восстановить из резервной копии", str(self.root), SQLITE_FILTER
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

    def open_selected_folder(self):
        occurrence = self.selected_occurrence()
        if occurrence is None:
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(occurrence.path.parent))):
            QMessageBox.warning(self, "Не удалось открыть папку", str(occurrence.path.parent))


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()