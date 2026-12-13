"""Printing DOCX files as they are laid out: a preview of the pages, then the print dialog of the system."""

from pathlib import Path

from PyQt6.QtCore import QMarginsF, QSizeF, Qt
from PyQt6.QtGui import QPageLayout, QPageSize, QPainter
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from components.auto_repeat import repeat_while_held
from components.hotkeys import CONTROL, add_hotkey
from components.icon_button import IconButton
from components.timed_progress_dialog import TimedProgressDialog
from components.toast import ToastKind, show_toast
from components.zoom_shortcuts import add_zoom_shortcuts
from core.models import PoemDocument
from core.storage.docx_files import free_parsed_documents
from core.storage.docx_layout import PrintDocument, read_print_document
from helpers.fonts import UNITS_PER_POINT
from ui.dialogs.print_pages import PrintPages
from ui.dialogs.print_preview import PrintPreview

_PRINT_TITLE = "Подготовка к печати"
_PROGRESS_FROM = 20  # fewer files are read at once
_ERRORS_SHOWN = 10
_POINTS_PER_INCH = 72
_SCREEN_SHARE = 0.8


class _PrintDialog(QDialog):
    """The pages as they will be printed; the button opens the print dialog of the system."""

    def __init__(self, documents: list[PrintDocument], parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("Печать")
        self.setWindowFlag(Qt.WindowType.WindowMinMaxButtonsHint, True)  # minimize and maximize like a window
        self._pages = PrintPages(documents)
        self._printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self._printer.setFullPage(True)  # the margins are those of the files
        self._set_page_size(self._printer, 0)

        print_button = IconButton("line/printer-line.svg", "Печатать… (Ctrl+P)")
        smaller_button = IconButton("fill/subtract-fill.svg", "Уменьшить (Ctrl −)")
        larger_button = IconButton("fill/add-fill.svg", "Увеличить (Ctrl +)")
        fit_button = IconButton("fill/expand-width-fill.svg", "По ширине окна (Ctrl 9, Ctrl 0)")
        pages_label = QLabel(f"Страниц: {len(self._pages)}")
        pages_label.setObjectName("mutedLabel")
        self._preview = PrintPreview(self._pages)

        bar_layout = QHBoxLayout()
        for widget in (print_button, smaller_button, larger_button, fit_button):
            bar_layout.addWidget(widget)
        bar_layout.addStretch()
        bar_layout.addWidget(pages_label)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(bar_layout)
        main_layout.addWidget(self._preview, 1)

        print_button.clicked.connect(self._print)
        smaller_button.clicked.connect(lambda: self._preview.step_zoom(-1))
        larger_button.clicked.connect(lambda: self._preview.step_zoom(1))
        fit_button.clicked.connect(self._preview.fit_width)
        repeat_while_held(smaller_button, larger_button)
        add_hotkey(self, CONTROL, Qt.Key.Key_P, self._print, window_wide=True)
        add_zoom_shortcuts(self, self._preview.step_zoom, self._preview.fit_width, self._preview.fit_width)

        screen = parent.screen().availableGeometry()
        self.resize(int(screen.width() * _SCREEN_SHARE / 2), int(screen.height() * _SCREEN_SHARE))

    def _set_page_size(self, printer: QPrinter, index: int) -> None:
        size = QPageSize(QSizeF(*self._pages.page_size(index)), QPageSize.Unit.Point)
        printer.setPageLayout(QPageLayout(size, QPageLayout.Orientation.Portrait, QMarginsF()))

    def _render(self, printer: QPrinter) -> None:
        first, last = printer.fromPage(), printer.toPage()  # zeros when all pages are asked for
        numbers = range(max(first, 1) - 1, min(last or len(self._pages), len(self._pages)))
        copies = 1 if printer.supportsMultipleCopies() else printer.copyCount()
        painter = QPainter()
        for position, index in enumerate(list(numbers) * copies):
            self._set_page_size(printer, index)
            if position:
                printer.newPage()
            elif not painter.begin(printer):
                return
            scale = printer.resolution() / _POINTS_PER_INCH / UNITS_PER_POINT
            painter.save()
            painter.scale(scale, scale)
            self._pages.paint(painter, index)
            painter.restore()
        painter.end()

    def _print(self) -> None:
        dialog = QPrintDialog(self._printer, self)
        dialog.setMinMax(1, len(self._pages))
        if dialog.exec():
            self._render(self._printer)
            show_toast(self.parentWidget(), "Отправлено на печать", ToastKind.SUCCESS)
            self.accept()


def _read_documents(parent: QWidget, sources: list[Path | PoemDocument]) -> list[PrintDocument]:
    progress = TimedProgressDialog(_PRINT_TITLE, len(sources), parent) if len(sources) >= _PROGRESS_FROM else None
    documents, errors = [], []
    for number, source in enumerate(sources, 1):
        try:
            documents.append(read_print_document(source))
        except Exception as error:
            name = source.name if isinstance(source, Path) else source.title
            errors.append(f"{name}: {error}")
        free_parsed_documents(number)
        if progress is not None:
            progress.setValue(number)
            QApplication.processEvents()
    free_parsed_documents(0)
    if progress is not None:
        progress.close()
        progress.deleteLater()
    if errors:
        QMessageBox.warning(parent, _PRINT_TITLE, "Не прочитаны:\n" + "\n".join(errors[:_ERRORS_SHOWN]))
    return documents


def print_files(parent: QWidget, sources: list[Path | PoemDocument]) -> None:
    """Preview and print the files, each from a new page; says so when all of them are empty."""
    documents = [document for document in _read_documents(parent, sources) if document.has_text]
    if not documents:
        show_toast(parent, "Нечего печатать", ToastKind.WARNING)
        return
    if any(document.has_omitted_content for document in documents):
        show_toast(parent, "Таблицы и рисунки не печатаются", ToastKind.WARNING)
    dialog = _PrintDialog(documents, parent)
    dialog.exec()
    dialog.deleteLater()
