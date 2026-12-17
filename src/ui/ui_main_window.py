"""The main window: a module bar on the left (analysis, library, batch review) and the module screens."""

from pathlib import Path

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from components.icon_button import IconButton
from components.diacritic_keys import install_diacritic_keys
from components.hotkeys import CONTROL_SHIFT, add_hotkey
from components.loading_screen import LoadingScreen
from components.toast import Toast, ToastKind
from core.state.ui_state import ui_state
from core.storage.session_edits import session_edits
from core.text.suggestion_search import shutdown_dictionary_pool
from core.workers.dictionary_worker import DictionaryWorker
from settings.config import config
from themes.theme import theme_manager
from ui.analysis.ui_analysis import AnalysisPage
from ui.dialogs.guide.guide_dialog import show_guide
from ui.dialogs.page_dialog import PageDialog
from ui.library.ui_library import LibraryPage
from ui.read.ui_read import ReadView
from ui.review.ui_review import ReviewPage
from ui.search.ui_search import SearchPanel
from ui.update_controller import UpdateController

_SIDEBAR_WIDTH = 60
_SIDEBAR_BUTTON_SIZE = 44
_SIDEBAR_ICON_SIZE = 24
_MINIMUM_SIZE = (560, 420)
_DEFAULT_SIZE = (1200, 760)
_LIBRARY_PAGE = 1
_REVIEW_PAGE = 2
_LAST_RESTORED_PAGE = _LIBRARY_PAGE


def _sidebar_button(icon_name: str, tooltip: str, *, checkable: bool = False) -> IconButton:
    return IconButton(
        icon_name,
        tooltip,
        checkable=checkable,
        size=_SIDEBAR_BUTTON_SIZE,
        icon_size=_SIDEBAR_ICON_SIZE,
        object_name="sidebarButton",
    )


class MainWindow(QMainWindow):
    """Hosts the analysis, library and review modules; it shows itself at once, and the loading screen covers it while
    the pages are built.
    """

    def __init__(self, loading: LoadingScreen):
        super().__init__()
        self._is_loading = True
        self._is_shutdown = False
        self.setWindowTitle("Poem Library")
        self.setMinimumSize(*_MINIMUM_SIZE)
        self.resize(*_DEFAULT_SIZE)
        geometry = ui_state.get("window_geometry")
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))
        self.setWindowOpacity(0)  # a native window is white until its first paint, so it stays invisible till then
        self.show()
        self.repaint()
        QApplication.processEvents()
        self.setWindowOpacity(1)
        loading.cover(self.geometry())

        self._analysis_page = AnalysisPage()
        self._library_page = LibraryPage()
        self._review_page = ReviewPage()
        self._pages = QStackedWidget()
        self._pages.addWidget(self._analysis_page)
        self._pages.addWidget(self._library_page)
        self._pages.addWidget(self._review_page)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(_SIDEBAR_WIDTH)
        sidebar_layout = QVBoxLayout(sidebar)
        search_button = _sidebar_button("fill/search-fill.svg", "Поиск по всем стихам (Ctrl+Shift+F)")
        sidebar_layout.addWidget(search_button)
        sidebar_layout.addSpacing(8)
        group = QButtonGroup(self)
        modules = (
            ("fill/file-search-fill.svg", "Анализ TXT: дубликаты, резервная копия, экспорт"),
            ("fill/book-2-fill.svg", "Библиотека: просмотр и редактирование DOCX"),
            ("fill/check-double-fill.svg", "Правки: файлы до и после, с правкой"),
        )
        for page_index, (icon_name, tooltip) in enumerate(modules):
            button = _sidebar_button(icon_name, tooltip, checkable=True)
            group.addButton(button, page_index)
            sidebar_layout.addWidget(button)
        sidebar_layout.addStretch()
        guide_button = _sidebar_button("fill/information-fill.svg", "Справка (F1)")
        sidebar_layout.addWidget(guide_button)
        self._update_button = _sidebar_button("line/refresh-line.svg", "Проверить обновления")
        sidebar_layout.addWidget(self._update_button)
        read_button = _sidebar_button("fill/book-open-fill.svg", "Режим чтения (F11)")
        sidebar_layout.addWidget(read_button)
        page_button = _sidebar_button("fill/page-margin-fill.svg", "Формат и поля страницы: для листов и всех DOCX")
        sidebar_layout.addWidget(page_button)
        self._paper_button = _sidebar_button(
            "fill/page-contrast-fill.svg", "Тёмный лист (в тёмной теме): листы везде, кроме печати", checkable=True
        )
        sidebar_layout.addWidget(self._paper_button)
        theme_button = _sidebar_button("fill/contrast-2-fill.svg", "Тема: светлая / тёмная")
        sidebar_layout.addWidget(theme_button)

        workspace = QWidget()
        content_layout = QHBoxLayout(workspace)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(sidebar)
        content_layout.addWidget(self._pages, 1)
        self._read_view = ReadView()
        self._screens = QStackedWidget()
        self._screens.addWidget(workspace)
        self._screens.addWidget(self._read_view)
        self.setCentralWidget(self._screens)
        self._toast = Toast(self)
        self._search_panel = SearchPanel(self._library_page.search, self._library_page.is_indexing, workspace)
        self._modules = group

        search_button.clicked.connect(self._toggle_search)
        add_hotkey(self, CONTROL_SHIFT, Qt.Key.Key_F, self._toggle_search)
        install_diacritic_keys()
        self._search_panel.result_chosen.connect(self._open_search_result)
        group.idClicked.connect(self._show_page)
        theme_button.clicked.connect(theme_manager.toggle)
        self._paper_button.toggled.connect(self._on_paper_toggled)
        theme_manager.theme_changed.connect(self._update_paper_button)
        self._update_paper_button()
        page_button.clicked.connect(self._show_page_settings)
        read_button.clicked.connect(self._start_reading)
        QShortcut(QKeySequence(Qt.Key.Key_F11), self, self._toggle_reading)
        self._read_view.files_changed.connect(self._library_page.reload_after_edits_elsewhere)
        self._read_view.files_changed.connect(self._update_review_button)
        self._read_view.closed.connect(self._stop_reading)
        self._read_view.status_message.connect(self._toast.show_message)
        self._analysis_page.status_message.connect(self._toast.show_message)
        self._library_page.status_message.connect(self._toast.show_message)
        self._library_page.batch_finished.connect(self._show_review)
        self._library_page.edits_changed.connect(self._on_edits_changed)
        self._review_page.status_message.connect(self._toast.show_message)
        self._review_page.files_changed.connect(self._library_page.reload_after_edits_elsewhere)
        self._review_page.open_requested.connect(self._open_from_review)
        self._analysis_page.export_finished.connect(self._on_export_finished)
        guide_button.clicked.connect(self._show_guide)
        QShortcut(QKeySequence.StandardKey.HelpContents, self, self._show_guide)

        self._updates = UpdateController(self)
        self._update_button.clicked.connect(self._updates.on_button)
        self._updates.update_found.connect(self._show_update_available)
        self._updates.start()

        self._dictionary_worker = DictionaryWorker()
        self._dictionary_worker.finished.connect(self._library_page.refresh_spelling)
        self._dictionary_worker.failed.connect(self._on_dictionary_failed)
        self._dictionary_worker.start()

        self._update_review_button()
        page_index = min(ui_state.get("page", 0), _LAST_RESTORED_PAGE)  # the review has nothing to show at the start
        group.button(page_index).setChecked(True)
        self._pages.setCurrentIndex(page_index)
        self._is_loading = False
        self.repaint()  # the pages are painted before the loading screen goes away
        QApplication.processEvents()
        if self._library_page.restore_view():  # the scroll bars have a range only once the page is laid out
            self.repaint()
        loading.finish()

    def shutdown(self) -> None:
        """Stop background workers and the persistent dictionary process once."""
        if self._is_shutdown:
            return
        self._is_shutdown = True
        self._analysis_page.shutdown()
        self._library_page.shutdown()
        session_edits.clear()
        self._dictionary_worker.wait()
        shutdown_dictionary_pool()

    def closeEvent(self, event):
        """Save the open poem first; the user may cancel closing; a window still loading cannot be closed."""
        if self._is_loading:
            event.ignore()
            return
        if not (self._library_page.commit() and self._review_page.commit()):
            event.ignore()
            return
        self.shutdown()
        self._library_page.save_session()
        ui_state.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
        super().closeEvent(event)

    def resizeEvent(self, event):
        """Keep the search panel centered."""
        super().resizeEvent(event)
        if not self._is_loading and self._search_panel.isVisible():
            self._search_panel.reposition()

    def _on_paper_toggled(self, checked: bool) -> None:
        if theme_manager.name == "dark" and checked != config.get("dark_paper"):
            theme_manager.set_dark_paper(checked)

    def _update_paper_button(self) -> None:
        is_dark = theme_manager.name == "dark"
        self._paper_button.setEnabled(is_dark)
        self._paper_button.setChecked(is_dark and config.get("dark_paper"))

    def _show_update_available(self, available: bool) -> None:
        self._update_button.setToolTip("Доступно обновление" if available else "Проверить обновления")
        self._update_button.set_alert(available)

    def _toggle_search(self) -> None:
        selected = self._library_page.selected_text() if self._pages.currentWidget() is self._library_page else ""
        self._search_panel.toggle_panel(selected)

    def _open_search_result(self, path, line: int) -> None:
        self._modules.button(_LIBRARY_PAGE).click()
        self._library_page.open_result(path, line)

    def _toggle_reading(self) -> None:
        if self._screens.currentWidget() is self._read_view:
            self._read_view.leave()
        else:
            self._start_reading()

    def _start_reading(self) -> None:
        """Cover the window with the reading mode, beginning at the poem open in the library."""
        paths, current = self._library_page.reading_list()
        if not paths:
            self._toast.show_message("В библиотеке нет стихов для чтения", ToastKind.WARNING)
            return
        self._search_panel.hide()
        self._read_view.start(paths, current, self._library_page.root)
        self._screens.setCurrentWidget(self._read_view)

    def _stop_reading(self, last: Path | None) -> None:
        """Leave the reading mode and open the poem that was read last."""
        self._screens.setCurrentIndex(0)
        if last is not None and self._pages.currentWidget() is self._library_page:
            self._library_page.open_and_reveal(last)

    def _show_page_settings(self) -> None:
        dialog = PageDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.apply():
                self._review_page.refresh_page_setup()
                self._read_view.apply_page_setup()
                self._library_page.apply_page_setup()
            else:
                self._toast.show_message("Формат и поля страницы не изменились")

    def _show_guide(self) -> None:
        view = "analysis" if self._pages.currentWidget() is self._analysis_page else "library"
        show_guide(self, view)

    def _on_export_finished(self, folder, open_in_library: bool) -> None:
        if not open_in_library:
            self._library_page.reload()
            return
        self._library_page.show_folder(folder)
        self._modules.button(_LIBRARY_PAGE).click()

    def _on_dictionary_failed(self, error: str) -> None:
        message = f"Словарь орфографии не загрузился: {error}"
        self._toast.show_message(message, ToastKind.ERROR)

    def _show_page(self, page_index: int) -> None:
        """Show a module; the poem being edited in the module left is saved first."""
        leaving = self._pages.currentWidget()
        if leaving in (self._library_page, self._review_page) and not leaving.commit():
            self._modules.button(self._pages.currentIndex()).setChecked(True)
            return
        if page_index == _REVIEW_PAGE:
            self._review_page.refresh()  # the files edited by hand since the last visit are added
        self._pages.setCurrentIndex(page_index)
        ui_state.set("page", page_index)
        self._update_review_button()

    def _on_edits_changed(self) -> None:
        """A poem was saved here or written by a sync program: the workspace of the edits follows it, shown or not."""
        self._update_review_button()
        if self._pages.currentWidget() is self._review_page:
            self._review_page.refresh()

    def _update_review_button(self) -> None:
        """The edits workspace opens only when there is something to show; it stays open while it is the one shown."""
        is_shown = self._pages.currentWidget() is self._review_page
        self._modules.button(_REVIEW_PAGE).setEnabled(is_shown or self._review_page.has_changes())

    def _show_review(self, review) -> None:
        self._review_page.show_review(review)
        self._update_review_button()
        self._modules.button(_REVIEW_PAGE).click()

    def _open_from_review(self, path) -> None:
        self._modules.button(_LIBRARY_PAGE).click()
        self._library_page.open_and_reveal(path)
