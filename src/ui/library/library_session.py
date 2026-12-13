"""Remembering the library as the user left it and bringing it back at the next start."""

from PyQt6.QtCore import QByteArray

from core.state.library_session import LibrarySession, absolute_path, load_session, relative_text, save_session


class LibrarySessionMixin:
    """The session of LibraryPage: open folders, open poem, cursor and scroll places."""

    def save_session(self) -> None:
        """Remember what the next start should bring back; a view not restored yet (page never shown) is kept as it was."""
        root = self._root
        cursor, text_focused = self.editor.cursor_state()
        desk_horizontal, desk_vertical = self.editor.area.scroll_bars()
        view = self._pending_session or LibrarySession(
            tree_scroll=self.tree.verticalScrollBar().value(),
            desk_scroll=[desk_horizontal.value(), desk_vertical.value()],
            text_focused=text_focused,
        )
        save_session(
            root,
            LibrarySession(
                open_folders=[relative_text(root, folder) for folder in self.tree.expanded_folders()],
                open_file=relative_text(root, self.editor.current_path),
                current=relative_text(root, self.tree.shown_path()),
                tree_scroll=view.tree_scroll,
                desk_scroll=view.desk_scroll,
                cursor=cursor,
                text_focused=view.text_focused,
                splitter=bytes(self._splitter.saveState().toBase64()).decode(),
                tree_hidden=self._tree_panel.isHidden(),
            ),
        )

    def restore_session(self) -> None:
        """Open the folders and the poem left open; the scroll places and the keyboard wait for the shown page."""
        session = load_session(self._root)
        if session is None:
            return
        self._splitter.restoreState(QByteArray.fromBase64(session.splitter.encode()))
        self._tree_panel.setHidden(session.tree_hidden)
        self.update_tree_buttons()
        opened = absolute_path(self._root, session.open_file)
        if opened is not None and opened.is_file():
            self._open_file(opened)
            self.editor.restore_cursor(session.cursor)
        self.tree.collapseAll()  # opening the poem showed its row; the folders are as they were left
        self.tree.expand_folders([absolute_path(self._root, text) for text in session.open_folders])
        self.tree.select_path(absolute_path(self._root, session.current), silent=True)
        self._pending_session = session

    def restore_view(self) -> bool:
        """Scroll the tree and the desk back and give the keyboard to the text again.

        The scroll bars have no range and a hidden widget takes no keyboard before the page is shown, so this waits for
        it; returns True when it was done.
        """
        session = self._pending_session
        if session is None or not self.isVisible():
            return False
        self._pending_session = None
        self.tree.verticalScrollBar().setValue(session.tree_scroll)
        desk_horizontal, desk_vertical = self.editor.area.scroll_bars()
        desk_horizontal.setValue(session.desk_scroll[0])
        desk_vertical.setValue(session.desk_scroll[1])
        if session.text_focused and self.editor.current_path is not None:
            self.editor.focus_text()
        return True
