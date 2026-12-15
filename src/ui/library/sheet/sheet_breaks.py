"""Page breaks of a sheet text: Ctrl+Enter starts a page, Enter only a line, and the buttons of the margin take a break away."""

from PyQt6.QtGui import QTextBlock, QTextCursor

from ui.library.rich_text import starts_page, with_page_break


class SheetBreaksMixin:
    """The page break flag of lines in `SheetTextEdit`: keys, copies of the flag and the margin buttons."""

    def show_page_markers(self) -> None:
        """Put the margin buttons at the pages the writer started; a text that cannot change has none."""
        self._markers.show_breaks(self.breaks, self.page_breaks_allowed and not self.isReadOnly())

    def insert_page_break(self) -> None:
        """Begin a page at the cursor, as Ctrl+Enter does in Word: at a line start that line begins it, else the line is
        split; the selection is replaced.
        """
        cursor = self.textCursor()
        if cursor.atBlockStart() and not cursor.hasSelection():
            self._set_page_break(cursor.block(), True)
            return
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        cursor.insertBlock()
        cursor.setBlockFormat(with_page_break(cursor.blockFormat(), True))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def remove_break_before_cursor(self) -> bool:
        """Take the page break of the line at the cursor when it is at the line start; True when there was one."""
        cursor = self.textCursor()
        if cursor.hasSelection() or not cursor.atBlockStart() or not starts_page(cursor.blockFormat()):
            return False
        self._set_page_break(cursor.block(), False)
        return True

    def remove_page_break(self, page: int) -> None:
        """Take away the break that started a page."""
        page_break = next((found for found in self.breaks if found.page == page), None)
        if page_break is not None:
            self._set_page_break(self.document().findBlockByNumber(page_break.block_number), False)

    def drop_copied_breaks(self, first_number: int) -> None:
        """Lines made after the line first_number copy its break: only the first piece of a split line keeps it."""
        last = self.textCursor().blockNumber()
        block = self.document().findBlockByNumber(first_number + 1)
        while block.isValid() and block.blockNumber() <= last:
            if starts_page(block.blockFormat()):
                self._set_page_break(block, False)
            block = block.next()

    @staticmethod
    def _set_page_break(block: QTextBlock, page_break: bool) -> None:
        QTextCursor(block).setBlockFormat(with_page_break(block.blockFormat(), page_break))
