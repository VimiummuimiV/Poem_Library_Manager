"""The font picker: a popup with a preview, filters, font classes, a search and the list of families."""

from PyQt6.QtCore import QEvent, QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from components.elided_label import ElidedLabel
from components.font_picker.font_list import FontListModel, FontListView, FontRow, row_font, sample_text
from components.icon_button import IconButton, load_icon
from core.state.font_favorites import favorite_fonts, toggle_favorite
from helpers.font_catalog import (
    BLACKLETTER,
    DECORATIVE,
    HANDWRITTEN,
    MONOSPACE,
    SANS_SERIF,
    SCRIPT,
    SERIF,
    SLAB_SERIF,
    VARIABLE,
    FontEntry,
    font_catalog,
    font_distance,
)
from themes.theme import theme_manager

_PICKER_SIZE = QSize(600, 580)
_MARGIN = 10
_SPACING = 8
_BUTTON_SIZE = 28
_BUTTON_ICON_SIZE = 18
_CLASS_LIST_WIDTH = 140
_CLASS_ICON_SIZE = 14
_CLASS_ROW_HEIGHT = 30
_CLASS_LIST_PADDING = 4
_PREVIEW_HEIGHT = 84
_PREVIEW_SAMPLE_HEIGHT = 44
_PREVIEW_PIXELS = 34
_SIMILAR_COUNT = 30
_ALL_CLASSES = ""
_CLASS_LABELS = (
    (_ALL_CLASSES, "Все классы"),
    (SERIF, "С засечками"),
    (SLAB_SERIF, "Брусковые"),
    (SANS_SERIF, "Без засечек"),
    (SCRIPT, "Каллиграфия"),
    (MONOSPACE, "Моноширинные"),
    (HANDWRITTEN, "Рукописные"),
    (BLACKLETTER, "Готические"),
    (DECORATIVE, "Декоративные"),
)
_CHECK_ICON = "fill/check-fill.svg"
_LIST_KEYS = (
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_PageUp,
    Qt.Key.Key_PageDown,
    Qt.Key.Key_Return,
    Qt.Key.Key_Enter,
)


class FontPicker(QWidget):
    """Pick a family or one of its styles; filters by font class, variable, favorite and similar;
    the star keeps favorites.
    """

    font_chosen = pyqtSignal(str, object)  # the family and its FontStyle, None for the family itself

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # the rounded corners of the panel
        self.setFixedSize(_PICKER_SIZE)
        self._catalog = font_catalog()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._entries = self._catalog.entries()
        QApplication.restoreOverrideCursor()
        self._anchor: QWidget | None = None
        self._family = ""
        self._current_row: FontRow | None = None
        self._reference: FontEntry | None = None
        self._favorites = favorite_fonts()
        self._model = FontListModel(self)
        self._model.set_favorites(self._favorites)
        self._list = FontListView(self._model)

        self._preview_name_label = ElidedLabel()
        self._preview_sample_label = QLabel()
        self._preview_sample_label.setObjectName("fontPreviewSample")
        self._preview_sample_label.setFixedHeight(_PREVIEW_SAMPLE_HEIGHT)
        self._preview_sample_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        preview_frame = QFrame()
        preview_frame.setObjectName("fontPreview")
        preview_frame.setFixedHeight(_PREVIEW_HEIGHT)
        preview_layout = QVBoxLayout(preview_frame)
        preview_layout.setSpacing(0)
        preview_layout.addWidget(self._preview_name_label)
        preview_layout.addWidget(self._preview_sample_label)

        self._classes_button = self._filter_button("fill/arrow-left-double-fill.svg", "Скрыть классы шрифтов")
        self._variable_button = self._filter_button("fill/font-size-2-fill.svg", "Только вариативные шрифты")
        self._favorites_button = self._filter_button("fill/star-outline-fill.svg", "Только избранные шрифты")
        self._similar_button = self._filter_button("fill/font-similar-fill.svg", "Похожие на текущий шрифт")
        self._clear_button = QPushButton("Сбросить")
        self._clear_button.setObjectName("fontClearButton")
        self._clear_button.setToolTip("Сбросить поиск и фильтры")
        self._search_edit = QLineEdit()
        self._search_edit.setObjectName("fontSearch")
        self._search_edit.setPlaceholderText("Поиск шрифта")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.installEventFilter(self)
        toolbar_layout = QHBoxLayout()
        toolbar_layout.setSpacing(2)
        for button in (
            self._classes_button,
            self._variable_button,
            self._favorites_button,
            self._similar_button,
            self._clear_button,
        ):
            toolbar_layout.addWidget(button)
        toolbar_layout.addSpacing(_SPACING)
        toolbar_layout.addWidget(self._search_edit, 1)

        self._class_list = QListWidget()
        self._class_list.setObjectName("fontClassList")
        self._class_list.setFixedWidth(_CLASS_LIST_WIDTH)
        self._class_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._class_list.setIconSize(QSize(_CLASS_ICON_SIZE, _CLASS_ICON_SIZE))
        self._class_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for key, label in _CLASS_LABELS:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(
                QSize(_CLASS_LIST_WIDTH, _CLASS_ROW_HEIGHT)
            )  # a fixed height: the rows never stretch with the popup
            self._class_list.addItem(item)
        self._class_list.setFixedHeight(len(_CLASS_LABELS) * _CLASS_ROW_HEIGHT + _CLASS_LIST_PADDING)
        self._class_list.setCurrentRow(0)
        self._empty_label = QLabel("Шрифты не найдены")
        self._empty_label.setObjectName("mutedLabel")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._list_stack = QStackedLayout()
        self._list_stack.addWidget(self._list)
        self._list_stack.addWidget(self._empty_label)
        body_layout = QHBoxLayout()
        body_layout.setSpacing(_SPACING)
        body_layout.addWidget(self._class_list, 0, Qt.AlignmentFlag.AlignTop)
        body_layout.addLayout(self._list_stack, 1)

        panel_frame = QFrame()
        panel_frame.setObjectName("fontPicker")
        window_layout = QVBoxLayout(self)
        window_layout.setContentsMargins(0, 0, 0, 0)
        window_layout.addWidget(panel_frame)
        main_layout = QVBoxLayout(panel_frame)
        main_layout.setContentsMargins(_MARGIN, _MARGIN, _MARGIN, _MARGIN)
        main_layout.setSpacing(_SPACING)
        main_layout.addWidget(preview_frame)
        main_layout.addLayout(toolbar_layout)
        main_layout.addLayout(body_layout, 1)

        self._list.favorite_clicked.connect(self._toggle_favorite)
        self._list.group_clicked.connect(self._toggle_group)
        self._list.row_chosen.connect(self._choose)
        self._list.row_hovered.connect(self._preview_row)
        self._search_edit.textChanged.connect(self._refresh)
        for button in (self._variable_button, self._favorites_button, self._similar_button):
            button.toggled.connect(self._refresh)
        self._classes_button.toggled.connect(self._set_classes_hidden)
        self._class_list.currentRowChanged.connect(self._refresh)
        self._class_list.currentRowChanged.connect(self._refresh_class_icons)
        self._clear_button.clicked.connect(self._clear_filters)
        theme_manager.theme_changed.connect(self._refresh_class_icons)
        self._refresh_class_icons()

    def open_below(self, anchor: QWidget, family: str) -> None:
        """Show the picker under a widget, or over it when the screen has no room below, with a family marked as the current."""
        self._anchor = anchor
        self._family = family
        self._reference = self._catalog.find(family)
        self._current_row = None if self._reference is None else FontRow(self._reference)
        self._list.delegate.set_current_family(family)
        if self._reference is None:
            self._similar_button.setChecked(False)
        self._similar_button.setEnabled(self._reference is not None)
        self._search_edit.clear()
        below = anchor.mapToGlobal(QPoint(0, anchor.height()))
        area = anchor.screen().availableGeometry()
        top = below.y()
        if top + self.height() > area.bottom() + 1:
            top = max(area.top(), anchor.mapToGlobal(QPoint(0, 0)).y() - self.height())
        self.move(max(area.left(), min(below.x(), area.right() - self.width() + 1)), top)
        self.show()
        self._refresh()
        self._preview_row(None)
        self._search_edit.setFocus()

    def mousePressEvent(self, event) -> None:
        """A click outside closes the popup; over the anchor it is not replayed to it, so the anchor toggles."""
        point = self._anchor.mapFromGlobal(event.globalPosition().toPoint())
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, self._anchor.rect().contains(point))
        super().mousePressEvent(event)

    def eventFilter(self, watched, event):
        """Keys that move through the list work while the cursor stays in the search field."""
        if watched is self._search_edit and event.type() == QEvent.Type.KeyPress and event.key() in _LIST_KEYS:
            QApplication.sendEvent(self._list, event)
            return True
        return super().eventFilter(watched, event)

    def _filter_button(self, icon_name: str, tooltip: str) -> IconButton:
        return IconButton(icon_name, tooltip, checkable=True, size=_BUTTON_SIZE, icon_size=_BUTTON_ICON_SIZE)

    def _selected_class(self) -> str:
        """The font class that filters, none while the classes are hidden."""
        item = self._class_list.currentItem()
        return _ALL_CLASSES if item is None or self._class_list.isHidden() else item.data(Qt.ItemDataRole.UserRole)

    def _has_filters(self) -> bool:
        return bool(
            self._search_edit.text()
            or self._selected_class()
            or self._variable_button.isChecked()
            or self._favorites_button.isChecked()
            or self._similar_button.isChecked()
        )

    def _passes(self, entry: FontEntry, words: list[str], font_class: str) -> bool:
        name = entry.family.casefold()
        return (
            all(word in name for word in words)
            and (not font_class or entry.font_class == font_class)
            and (not self._variable_button.isChecked() or entry.kind == VARIABLE)
            and (not self._favorites_button.isChecked() or entry.family in self._favorites)
        )

    def _refresh(self, *_) -> None:
        """Show the families that pass every filter; a search puts the cursor on the first one."""
        words = self._search_edit.text().casefold().split()
        font_class = self._selected_class()
        entries = [entry for entry in self._entries if self._passes(entry, words, font_class)]
        if self._similar_button.isChecked() and self._reference is not None:
            entries = sorted(entries, key=lambda entry: font_distance(self._reference, entry))[:_SIMILAR_COUNT]
        self._model.set_entries(entries)
        self._list_stack.setCurrentWidget(self._list if entries else self._empty_label)
        self._clear_button.setEnabled(self._has_filters())
        if words and entries:
            self._list.setCurrentIndex(self._model.index(0))
        else:
            self._list.select_family(self._family)

    def _clear_filters(self) -> None:
        self._search_edit.clear()
        self._class_list.setCurrentRow(0)
        for button in (self._variable_button, self._favorites_button, self._similar_button):
            button.setChecked(False)

    def _set_classes_hidden(self, hidden: bool) -> None:
        self._class_list.setHidden(hidden)
        self._classes_button.setToolTip("Показать классы шрифтов" if hidden else "Скрыть классы шрифтов")
        self._refresh()

    def _toggle_favorite(self, family: str) -> None:
        toggle_favorite(family)
        self._favorites = favorite_fonts()
        self._model.set_favorites(self._favorites)
        if self._favorites_button.isChecked():
            self._refresh()

    def _toggle_group(self, family: str, everything: bool) -> None:
        self._model.toggle_group(family, everything)
        if everything:
            self._list.select_family(family)

    def _choose(self, row: FontRow) -> None:
        self.font_chosen.emit(row.entry.family, row.style)
        self.close()

    def _preview_row(self, row: FontRow | None) -> None:
        """Show a row in the header; without a row, the family of the current text."""
        row = row or self._current_row
        if row is None:
            self._preview_name_label.set_full_text(self._family)
            self._preview_sample_label.clear()
            return
        self._preview_name_label.set_full_text(
            row.entry.family if row.style is None else f"{row.entry.family} {row.style.name}"
        )
        self._preview_sample_label.setFont(row_font(row, _PREVIEW_PIXELS))
        self._preview_sample_label.setText(sample_text(row.entry))

    def _refresh_class_icons(self, *_) -> None:
        """The checked class has a check mark in front, the others an empty place of the same size."""
        blank = QPixmap(_CLASS_ICON_SIZE, _CLASS_ICON_SIZE)
        blank.fill(QColor(Qt.GlobalColor.transparent))
        check = load_icon(_CHECK_ICON, QColor(theme_manager.tokens["accent"]))
        for number in range(self._class_list.count()):
            self._class_list.item(number).setIcon(check if number == self._class_list.currentRow() else QIcon(blank))
