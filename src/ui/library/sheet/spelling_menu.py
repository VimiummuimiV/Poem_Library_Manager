"""The context menu of the poem inputs: letter and word replacements, then the editing actions."""

from collections.abc import Callable
from functools import partial

from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import QMenu

from components.icon_button import load_icon
from components.menu_actions import add_shortcut_action
from components.suggestion_loader import SuggestionLoader
from core.text.diacritics import letter_replacements
from core.text.spelling import WORD_PATTERN, spell_checker
from settings.config import config

ADDED_NOTICE = "Добавлено в словарь: {word}"
IGNORED_NOTICE = "Пропускается до закрытия программы: {word}"


def add_spelling_actions(
    menu: QMenu,
    loader: SuggestionLoader,
    line: str,
    first: int,
    last: int,
    replace: Callable[[int, int, str], None],
    on_accepted: Callable[[str], None],
) -> None:
    """Offer the forms of a selected letter, else the corrections of the misspelled word the selection or cursor is in.

    first and last are the selection in the line (equal for a cursor); replace(start, end, text) edits the line;
    on_accepted gets the notice about a word that was added or skipped.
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

    def add_suggestions(suggestions: list[str]) -> None:
        for suggestion in suggestions:
            if suggestion not in shown:
                shown.append(suggestion)
                _add_bold(menu, suggestion, status, partial(replace, match.start(), match.end(), suggestion))

    status = menu.addAction("Подбираю варианты…")
    status.setEnabled(False)
    menu.addSeparator()
    menu.addAction(
        load_icon("fill/book-2-fill.svg"),
        "Добавить в словарь",
        lambda: _accept(spell_checker.add_word, word, on_accepted, ADDED_NOTICE),
    )
    menu.addAction(
        load_icon("line/skip-forward-line.svg"),
        "Пропустить слово",
        lambda: _accept(spell_checker.ignore_word, word, on_accepted, IGNORED_NOTICE),
    )

    def show_found(found: list[str], last: bool) -> None:
        add_suggestions(found)
        if shown:
            status.setVisible(False)
        elif last:
            status.setText("Нет вариантов")

    loader.load(word, show_found)


def add_edit_actions(
    menu: QMenu, edit, can_undo: bool, can_redo: bool, has_selection: bool, can_paste: bool = True
) -> None:
    """Add undo, redo, cut, copy, paste and select all of a text input."""
    add_shortcut_action(
        menu, "Отменить", QKeySequence.StandardKey.Undo, edit.undo, load_icon("fill/arrow-left-fill.svg")
    ).setEnabled(can_undo)
    add_shortcut_action(
        menu, "Повторить", QKeySequence.StandardKey.Redo, edit.redo, load_icon("fill/arrow-right-fill.svg")
    ).setEnabled(can_redo)
    menu.addSeparator()
    add_shortcut_action(
        menu, "Вырезать", QKeySequence.StandardKey.Cut, edit.cut, load_icon("fill/scissors-fill.svg")
    ).setEnabled(has_selection)
    add_shortcut_action(
        menu,
        "Копировать",
        QKeySequence.StandardKey.Copy,
        edit.copy,
        load_icon("fill/file-copy-fill.svg"),
    ).setEnabled(has_selection)
    add_shortcut_action(
        menu, "Вставить", QKeySequence.StandardKey.Paste, edit.paste, load_icon("line/clipboard-line.svg")
    ).setEnabled(can_paste)
    add_shortcut_action(
        menu,
        "Выделить всё",
        QKeySequence.StandardKey.SelectAll,
        edit.selectAll,
        load_icon("fill/check-double-fill.svg"),
    )


def _add_bold(menu: QMenu, text: str, before: QAction | None, handler: Callable[[], None]) -> None:
    action = QAction(text, menu)
    action.setIcon(load_icon("fill/check-fill.svg"))
    action.triggered.connect(handler)
    font = action.font()
    font.setBold(True)
    action.setFont(font)
    menu.insertAction(before, action)


def _accept(accept: Callable[[str], None], word: str, on_accepted: Callable[[str], None], notice: str) -> None:
    accept(word)
    on_accepted(notice.format(word=word))
