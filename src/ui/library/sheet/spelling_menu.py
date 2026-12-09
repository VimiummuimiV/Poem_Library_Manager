"""The context menu of the poem inputs: letter and word replacements, then the editing actions."""

from collections.abc import Callable
from functools import partial

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu

from components.icon_button import load_icon
from components.suggestion_loader import SuggestionLoader
from core.text.diacritics import letter_replacements
from core.text.spelling import WORD_PATTERN, spell_checker
from settings.config import config


def add_spelling_actions(
    menu: QMenu,
    loader: SuggestionLoader,
    line: str,
    first: int,
    last: int,
    replace: Callable[[int, int, str], None],
    on_accepted: Callable[[], None],
) -> None:
    """Offer the forms of a selected letter, else the corrections of the misspelled word the selection or cursor is in.

    first and last are the selection in the line (equal for a cursor); replace(start, end, text) edits the line.
    """
    if last - first == 1 and (letters := letter_replacements(line[first:last])):
        for letter in letters:
            _add_bold(menu, letter, None, partial(replace, first, last, letter))
        menu.addSeparator()
        return
    if not config.get("spell_check"):
        return
    match = next(
        (found for found in WORD_PATTERN.finditer(line) if found.start() <= first and last <= found.end()), None
    )
    if match is None or spell_checker.is_correct(match.group()):
        return
    word = match.group()
    shown: list[str] = []

    def add_suggestions(suggestions: list[str], before: QAction | None) -> None:
        for suggestion in suggestions:
            if suggestion not in shown:
                shown.append(suggestion)
                _add_bold(menu, suggestion, before, partial(replace, match.start(), match.end(), suggestion))

    add_suggestions(spell_checker.quick_suggestions(word), None)
    status = menu.addAction("Подбираю варианты…")
    status.setEnabled(False)
    menu.addAction(
        load_icon("fill/book-2-fill.svg"),
        "Добавить в словарь",
        lambda: _accept(spell_checker.add_word, word, on_accepted),
    )
    menu.addAction(
        load_icon("line/skip-forward-line.svg"),
        "Пропустить слово",
        lambda: _accept(spell_checker.ignore_word, word, on_accepted),
    )
    menu.addSeparator()

    def show_found(found: list[str]) -> None:
        add_suggestions(found, status)
        if shown:
            status.setVisible(False)
        else:
            status.setText("Нет вариантов")

    loader.load(word, show_found)


def add_edit_actions(
    menu: QMenu, edit, can_undo: bool, can_redo: bool, has_selection: bool, can_paste: bool = True
) -> None:
    """Add undo, redo, cut, copy, paste and select all of a text input."""
    menu.addAction(load_icon("fill/arrow-left-fill.svg"), "Отменить", edit.undo).setEnabled(can_undo)
    menu.addAction(load_icon("fill/arrow-right-fill.svg"), "Повторить", edit.redo).setEnabled(can_redo)
    menu.addSeparator()
    menu.addAction(load_icon("fill/scissors-fill.svg"), "Вырезать", edit.cut).setEnabled(has_selection)
    menu.addAction(load_icon("fill/file-copy-fill.svg"), "Копировать", edit.copy).setEnabled(has_selection)
    menu.addAction(load_icon("fill/clipboard-fill.svg"), "Вставить", edit.paste).setEnabled(can_paste)
    menu.addAction(load_icon("fill/check-double-fill.svg"), "Выделить всё", edit.selectAll)


def _add_bold(menu: QMenu, text: str, before: QAction | None, handler: Callable[[], None]) -> None:
    action = QAction(text, menu)
    action.setIcon(load_icon("fill/check-fill.svg"))
    action.triggered.connect(handler)
    font = action.font()
    font.setBold(True)
    action.setFont(font)
    menu.insertAction(before, action)


def _accept(accept: Callable[[str], None], word: str, on_accepted: Callable[[], None]) -> None:
    accept(word)
    on_accepted()
