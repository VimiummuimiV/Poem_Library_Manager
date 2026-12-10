"""The analysis screen: scan TXT files, find duplicate poems, preview them."""

from pathlib import Path

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.elided_label import ElidedLabel
from components.icon_button import IconButton, load_icon
from components.progress_indicator import ProgressIndicator
from components.stat_card import StatCard
from components.toast import ToastKind
from core.models import PoemOccurrence
from core.state.ui_state import ui_state
from core.text.poem_text import display_title
from core.workers.restore_worker import RestoreWorker
from core.workers.export_worker import ExportWorker
from core.workers.scan_worker import ScanWorker
from themes.theme import theme_manager
from ui.analysis.analysis_actions import AnalysisActionsMixin

_EXPORT_COLOR = QColor("#3fb950")
_DUPLICATE_COLOR = QColor("#d29922")
_GROUP_TINT = QColor(255, 190, 0, 45)
_COLUMN_WIDTHS = (250, 200, 50, 150)
_COLUMN_TITLES = ["Стихотворение", "Файл", "Блок", "Папка", "Статус"]
_STATUS_ICON_SIZE = 16


class AnalysisPage(AnalysisActionsMixin, QWidget):
    """Finds duplicate poems in TXT files, backs them up and exports the unique ones to DOCX."""

    status_message = pyqtSignal(str, object)
    export_finished = pyqtSignal(object, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        saved_root = ui_state.get("scan_root")
        self.root: Path | None = Path(saved_root) if saved_root and Path(saved_root).is_dir() else None
        self.groups: list[list[PoemOccurrence]] = []
        self.scan_worker: ScanWorker | None = None
        self.restore_worker: RestoreWorker | None = None
        self.restore_source: Path | None = None
        self.export_worker: ExportWorker | None = None
        self.export_folder: Path | None = None
        self.export_open_in_library = True

        self.open_button = IconButton("fill/folder-open-fill.svg", "Открыть папку с TXT")
        self.path_label = ElidedLabel()
        self.scan_button = IconButton("fill/search-fill.svg", "Начать поиск дубликатов")
        self.backup_button = IconButton("fill/database-2-fill.svg", "Сохранить резервную копию (SQLite)")
        self.restore_button = IconButton("fill/history-fill.svg", "Восстановить из резервной копии")
        self.export_button = IconButton("line/file-2-line.svg", "Экспортировать уникальные в DOCX")
        self.highlight_button = IconButton("fill/mark-pen-fill.svg", "Подсветка дубликатов", checkable=True)
        self.highlight_button.setChecked(True)
        self.save_button = IconButton("fill/save-fill.svg", "Сохранить выбранный стих как…")
        self.delete_button = IconButton("fill/delete-bin-fill.svg", "Удалить дубликат из файла")
        self.folder_button = IconButton("fill/external-link-fill.svg", "Открыть папку исходного файла")
        self.progress_indicator = ProgressIndicator()
        self.found_card = StatCard("Найдено")
        self.unique_card = StatCard("Уникальных")
        self.extra_card = StatCard("Лишних копий")
        self.results_tree = QTreeWidget()
        self.results_tree.setHeaderLabels(_COLUMN_TITLES)
        self.results_tree.setIconSize(QSize(_STATUS_ICON_SIZE, _STATUS_ICON_SIZE))
        for column, width in enumerate(_COLUMN_WIDTHS):
            self.results_tree.setColumnWidth(column, width)
        self.results_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Выбери стихотворение слева для просмотра.")

        header_layout = QHBoxLayout()
        header_layout.addWidget(self.open_button)
        header_layout.addWidget(self.path_label, 1)
        for button in (self.scan_button, self.backup_button, self.restore_button, self.export_button):
            header_layout.addWidget(button)
        stats_layout = QHBoxLayout()
        for card in (self.found_card, self.unique_card, self.extra_card):
            stats_layout.addWidget(card)
        stats_layout.addStretch()
        stats_layout.addWidget(self.highlight_button)
        preview_header_layout = QHBoxLayout()
        for button in (self.save_button, self.delete_button, self.folder_button):
            preview_header_layout.addWidget(button)
        preview_header_layout.addStretch()
        preview_layout = QVBoxLayout()
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.addLayout(preview_header_layout)
        preview_layout.addWidget(self.preview)
        preview_panel = QWidget()
        preview_panel.setLayout(preview_layout)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.results_tree)
        splitter.addWidget(preview_panel)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 2)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(header_layout)
        main_layout.addWidget(self.progress_indicator)
        main_layout.addLayout(stats_layout)
        main_layout.addWidget(splitter, 1)

        self.open_button.clicked.connect(self.choose_root)
        self.scan_button.clicked.connect(self.start_scan)
        self.backup_button.clicked.connect(self.backup_library)
        self.restore_button.clicked.connect(self.restore_library)
        self.export_button.clicked.connect(self.export_unique)
        self.save_button.clicked.connect(self.save_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.folder_button.clicked.connect(self.open_selected_folder)
        self.highlight_button.toggled.connect(self.refresh_results)
        self.results_tree.currentItemChanged.connect(self._show_selected)
        self.results_tree.customContextMenuRequested.connect(self.show_context_menu)
        theme_manager.theme_changed.connect(self.refresh_results)

        self.path_label.set_full_text(str(self.root) if self.root else "Папка не выбрана")
        self.show_counts()
        self.update_buttons()

    def shutdown(self) -> None:
        """Stop the background scan."""
        for worker in (self.scan_worker, self.restore_worker, self.export_worker):
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
                worker.wait()

    def start_scan(self) -> None:
        """Scan the chosen folder in the background."""
        if self.root is None or (self.scan_worker and self.scan_worker.isRunning()):
            return
        self.groups = []
        self.refresh_results()
        self.preview.clear()
        self.show_counts()
        self.progress_indicator.set_busy("Сканирование TXT-файлов")
        self.scan_worker = ScanWorker(self.root)
        self.scan_worker.progress.connect(self._update_progress)
        self.scan_worker.scan_finished.connect(self._scan_finished)
        self.scan_worker.start()
        self.update_buttons()

    def load_groups(self, groups: list[list[PoemOccurrence]]) -> None:
        """Show a new analysis result."""
        self.groups = groups
        self.refresh_results()
        if self.results_tree.topLevelItemCount():
            self.results_tree.setCurrentItem(self.results_tree.topLevelItem(0))
        self.show_counts()
        self.update_buttons()

    def update_buttons(self) -> None:
        """Enable the buttons that make sense now."""
        scanning = any(
            worker is not None and worker.isRunning()
            for worker in (self.scan_worker, self.restore_worker, self.export_worker)
        )
        selected_copy = self.selected_occurrence() is not None
        item = self.results_tree.currentItem()
        self.open_button.setEnabled(not scanning)
        self.scan_button.setEnabled(not scanning and self.root is not None)
        self.restore_button.setEnabled(not scanning)
        self.backup_button.setEnabled(bool(self.groups) and not scanning)
        self.export_button.setEnabled(bool(self.groups) and not scanning)
        self.save_button.setEnabled(selected_copy)
        self.folder_button.setEnabled(selected_copy)
        self.delete_button.setEnabled(selected_copy and item.parent() is not None and not scanning)

    def display_folder(self, path: Path) -> str:
        """Return the folder of a file relative to the scan folder, or the full folder outside it."""
        if self.root is None:
            return str(path.parent)
        try:
            folder = str(path.parent.relative_to(self.root))
        except ValueError:
            return str(path.parent)
        return "(корневая папка)" if folder == "." else folder

    def selected_occurrence(self) -> PoemOccurrence | None:
        """Return the poem copy selected in the results, None when a group or nothing is selected."""
        item = self.results_tree.currentItem()
        value = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        return value if isinstance(value, PoemOccurrence) else None

    def refresh_results(self, *_) -> None:
        """Rebuild the tree of duplicate groups."""
        self.results_tree.clear()
        duplicate_groups = [group for group in self.groups if len(group) > 1]
        duplicate_groups.sort(
            key=lambda group: (-len(group), display_title(group[0].heading, group[0].text).casefold())
        )
        highlight = self.highlight_button.isChecked()
        export_icon = load_icon("fill/check-fill.svg", _EXPORT_COLOR)
        duplicate_icon = load_icon("fill/file-copy-fill.svg", _DUPLICATE_COLOR)
        bold = QFont(self.font())
        bold.setBold(True)

        for group_number, group in enumerate(duplicate_groups, 1):
            parent = QTreeWidgetItem([
                f"#{group_number}  {display_title(group[0].heading, group[0].text)}", "", "", "", f"копий: {len(group)}",
            ])
            parent.setFont(0, bold)
            parent.setData(0, Qt.ItemDataRole.UserRole, group[0])
            self.results_tree.addTopLevelItem(parent)
            if highlight:
                for column in range(len(_COLUMN_TITLES)):
                    parent.setBackground(column, QBrush(_GROUP_TINT))
            for index, occurrence in enumerate(group):
                exported = index == 0
                child = QTreeWidgetItem(
                    [
                        occurrence.heading,
                        occurrence.path.stem,
                        str(occurrence.block_number),
                        self.display_folder(occurrence.path),
                        "В экспорт" if exported else "Дубликат",
                    ]
                )
                child.setIcon(4, export_icon if exported else duplicate_icon)
                child.setToolTip(1, str(occurrence.path))
                child.setData(0, Qt.ItemDataRole.UserRole, occurrence)
                if highlight:
                    child.setForeground(4, QBrush(_EXPORT_COLOR if exported else _DUPLICATE_COLOR))
                parent.addChild(child)
            parent.setExpanded(True)

        if self.groups and not duplicate_groups:
            self.results_tree.addTopLevelItem(QTreeWidgetItem(["Дубликаты не найдены, все стихи уникальны"]))

    def show_counts(self) -> None:
        if not self.groups:
            for card in (self.found_card, self.unique_card, self.extra_card):
                card.set_value(None)
            return
        total = sum(len(group) for group in self.groups)
        self.found_card.set_value(total)
        self.unique_card.set_value(len(self.groups))
        self.extra_card.set_value(total - len(self.groups))

    def _update_progress(self, current: int, total: int) -> None:
        self.progress_indicator.set_progress("Сканирование TXT-файлов", current, total)

    def _scan_finished(self, groups: list, errors: list, total_files: int) -> None:
        self.scan_worker.wait()
        self.progress_indicator.finish()
        self.load_groups(groups)
        self.status_message.emit(
            f"Проверено TXT-файлов: {total_files}. Ошибок чтения: {len(errors)}.",
            ToastKind.WARNING if errors else ToastKind.SUCCESS,
        )
        if errors:
            details = "\n".join(f"{path}: {error}" for path, error in errors[:15])
            QMessageBox.warning(self, "Некоторые файлы не удалось прочитать", details)
        if not groups:
            self.preview.setPlainText("Стихотворения по заданной структуре не найдены.")

    def _show_selected(self, current, previous) -> None:
        occurrence = self.selected_occurrence()
        if occurrence is None:
            self.preview.clear()
        else:
            self.preview.setPlainText(
                f"{occurrence.heading}\n\n{occurrence.text}\n\n{'─' * 16}\n"
                f"Язык: {occurrence.language}\nФайл: {occurrence.path.name}\n"
                f"Путь: {occurrence.path.parent}\nБлок: {occurrence.block_number}"
            )
        self.update_buttons()
