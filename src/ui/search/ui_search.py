"""The search panel: a box at the top center that searches every poem of the library."""
from collections.abc import Callable
from html import escape
from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout,
)

from components.icon_button import IconButton
from core.text.search import LineHit, SearchHit, SearchResults
from settings.config import config
from themes.theme import theme_manager
from ui.search.search_delegate import HTML_ROLE, HtmlDelegate

_MAXIMUM_WIDTH = 780
_MARGIN = 16
_TOP_OFFSET = 12
_MAXIMUM_RESULTS_HEIGHT = 380
_RESULTS_SPACE = 110
_DEBOUNCE_MS = 150
_SNIPPET_LENGTH = 150
_SNIPPET_LEAD = 40
_PATH_ROLE = Qt.ItemDataRole.UserRole
_LINE_ROLE = Qt.ItemDataRole.UserRole + 2
_ROOT_LABEL = "(корень)"


def _snippet_html(line: LineHit, accent: str, soft: str) -> str:
    text, spans = line.text, line.spans
    offset = 0
    if len(text) > _SNIPPET_LENGTH:
        offset = max(0, spans[0][0] - _SNIPPET_LEAD)
        text = text[offset: offset + _SNIPPET_LENGTH]
    pieces, position = [], 0
    for start, end in spans:
        start, end = max(start - offset, position), min(end - offset, len(text))
        if start >= end:
            continue
        pieces.append(escape(text[position:start]))
        pieces.append(f'<span style="background-color:{soft}; color:{accent}"><b>{escape(text[start:end])}</b></span>')
        position = end
    pieces.append(escape(text[position:]))
    return ("…" if offset else "") + "".join(pieces) + ("…" if offset + _SNIPPET_LENGTH < len(line.text) else "")


def _folder_label(path: Path, root: Path) -> str:
    try:
        folder = path.parent.relative_to(root).as_posix()
    except ValueError:
        return path.parent.as_posix()
    return _ROOT_LABEL if folder == "." else folder


class SearchPanel(QFrame):
    """Type to find poems in all DOCX files; every result shows the file, the line and the match."""

    result_chosen = pyqtSignal(object, int)

    def __init__(self, search: Callable[[str, bool], SearchResults], is_indexing: Callable[[], bool], parent):
        super().__init__(parent)
        self._search = search
        self._is_indexing = is_indexing
        self.setObjectName("searchPanel")
        self.hide()
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 110))
        self.setGraphicsEffect(shadow)

        self._input = QLineEdit()
        self._input.setPlaceholderText("Поиск по всем стихам: слово, строка, заголовок")
        self._input.setClearButtonEnabled(True)
        self._smart_button = IconButton("line/magic-line.svg", "", checkable=True)
        self._smart_button.setChecked(config.get("smart_search"))
        close_button = IconButton("line/close-line.svg", "Закрыть (Esc)")
        self._summary_label = QLabel()
        self._summary_label.setObjectName("mutedLabel")
        self._results = QTreeWidget()
        self._results.setHeaderHidden(True)
        self._results.setIndentation(14)
        self._results.setItemDelegate(HtmlDelegate(self._results))
        self._results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._results.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)

        input_layout = QHBoxLayout()
        input_layout.addWidget(self._input, 1)
        input_layout.addWidget(self._smart_button)
        input_layout.addWidget(close_button)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(input_layout)
        main_layout.addWidget(self._summary_label)
        main_layout.addWidget(self._results)

        self._update_smart_tooltip()
        self._input.installEventFilter(self)
        self._results.installEventFilter(self)
        self._input.textChanged.connect(self._timer.start)
        self._timer.setInterval(_DEBOUNCE_MS)
        self._timer.timeout.connect(self._run_search)
        self._smart_button.toggled.connect(self._on_smart_toggled)
        self._input.returnPressed.connect(self._choose_current)
        close_button.clicked.connect(self.hide)
        self._results.itemClicked.connect(self._choose)
        self._results.itemActivated.connect(self._choose)

    def open_panel(self, prefill: str = "") -> None:
        """Show the panel with the cursor in the search box; selected text becomes the query."""
        first_line = prefill.strip().split("\n")[0][:100]
        if first_line:
            self._input.setText(first_line)
        self.show()
        self.raise_()
        self.reposition()
        self._input.setFocus()
        self._input.selectAll()
        self._run_search()

    def toggle_panel(self, prefill: str = "") -> None:
        """Hide the panel when it is shown, show it otherwise."""
        if self.isVisible():
            self.hide()
        else:
            self.open_panel(prefill)

    def reposition(self) -> None:
        """Center the panel at the top of its parent."""
        parent = self.parentWidget()
        self.setFixedWidth(min(_MAXIMUM_WIDTH, parent.width() - 2 * _MARGIN))
        maximum_height = max(80, min(_MAXIMUM_RESULTS_HEIGHT, parent.height() - _RESULTS_SPACE))
        self._results.setFixedHeight(min(maximum_height, self._rows_height()))
        self.adjustSize()
        self.move((parent.width() - self.width()) // 2, _TOP_OFFSET)

    def eventFilter(self, watched, event):
        """Esc closes; Down moves from the box into the results, Up from the first result back to the box."""
        if event.type() == QEvent.Type.ShortcutOverride and event.key() == Qt.Key.Key_Escape:
            # claim the key, otherwise the Esc shortcut of the editor competes for it
            event.accept()
            return True
        if event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.hide()
                return True
            if watched is self._input and event.key() == Qt.Key.Key_Down and self._results.topLevelItemCount():
                self._results.setFocus()
                self._results.setCurrentItem(self._results.topLevelItem(0))
                return True
            if watched is self._results and event.key() == Qt.Key.Key_Up and self._results.currentItem() is self._results.topLevelItem(0):
                self._input.setFocus()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        """Esc closes the panel from its buttons too."""
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def _rows_height(self) -> int:
        model = self._results.model()
        total = 2 * self._results.frameWidth()
        for row in range(model.rowCount()):
            parent_index = model.index(row, 0)
            total += self._results.sizeHintForIndex(parent_index).height()
            total += sum(self._results.sizeHintForIndex(model.index(child, 0, parent_index)).height() for child in range(model.rowCount(parent_index)))
        return total

    def _run_search(self) -> None:
        query = self._input.text().strip()
        self._results.clear()
        if not query:
            self._summary_label.setText("")
            self._results.hide()
            self.reposition()
            return
        results = self._search(query, self._smart_button.isChecked())
        for hit in results.hits:
            self._results.addTopLevelItem(self._build_item(hit, results.root))
        self._results.expandAll()
        self._results.setVisible(bool(results.hits))
        self._summary_label.setText(self._summary(results))
        self.reposition()

    def _summary(self, results: SearchResults) -> str:
        if not results.hits:
            text = "Ничего не найдено"
        else:
            text = f"Найдено стихов: {results.total}"
            if results.total > len(results.hits):
                text += f" (показаны первые {len(results.hits)})"
        return text + (". Индекс ещё строится, результаты неполные" if self._is_indexing() else "")

    def _build_item(self, hit: SearchHit, root: Path) -> QTreeWidgetItem:
        tokens = theme_manager.tokens
        muted, accent, soft = tokens["text_muted"], tokens["accent"], tokens["accent_soft"]
        badge = (
            f'&nbsp;&nbsp;<b style="color:{tokens["duplicate"]}">дубликатов: {hit.copy_count}</b>' if hit.copy_count else ""
        )
        matching_lines = len(hit.lines) + hit.hidden_lines
        parent = QTreeWidgetItem()
        parent.setData(0, HTML_ROLE, (
            f"<b>{escape(hit.title)}</b>&nbsp;&nbsp;"
            f'<span style="color:{muted}">{escape(_folder_label(hit.path, root))} · совпадений: {matching_lines}</span>{badge}'
        ))
        parent.setData(0, _PATH_ROLE, hit.path)
        parent.setData(0, _LINE_ROLE, hit.lines[0].number)
        for line in hit.lines:
            label = "заголовок" if line.number == 0 else f"стр.&nbsp;{line.number}"
            child = QTreeWidgetItem(parent)
            child.setData(0, HTML_ROLE, f'<span style="color:{muted}">{label}</span>&nbsp;&nbsp;{_snippet_html(line, accent, soft)}')
            child.setData(0, _PATH_ROLE, hit.path)
            child.setData(0, _LINE_ROLE, line.number)
        return parent

    def _choose_current(self) -> None:
        item = self._results.currentItem() or self._results.topLevelItem(0)
        if item is not None:
            self._choose(item)

    def _choose(self, item: QTreeWidgetItem, column: int = 0) -> None:
        self.hide()
        self.result_chosen.emit(item.data(0, _PATH_ROLE), item.data(0, _LINE_ROLE))

    def _on_smart_toggled(self, checked: bool) -> None:
        config.set("smart_search", checked)
        self._update_smart_tooltip()
        self._run_search()

    def _update_smart_tooltip(self) -> None:
        state = "включён" if self._smart_button.isChecked() else "выключен"
        self._smart_button.setToolTip(
            f"Умный поиск: {state}. Не различает регистр, диакритику и письмо (кириллица ⇄ латиница)"
        )
