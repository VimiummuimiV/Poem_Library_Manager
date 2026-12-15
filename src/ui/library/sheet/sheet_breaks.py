"""Page breaks of a sheet text: Ctrl+Enter starts a page, Enter only a line, and the buttons of the margin undo a transfer."""

from PyQt6.QtGui import QTextBlock, QTextCursor

from ui.library.rich_text import allows_split, starts_page, with_flags
from ui.library.sheet.page_layout import BREAK, MOVED


class SheetBreaksMixin:
    """The flags of lines (starts a page, stanza may be torn) of `SheetTextEdit`: keys, copies of flags and markers."""

    def show_page_markers(self) -> None:
        """Put the margin buttons where pages are transferred; a text that cannot change has none."""
        self._markers.show_transfers(self.transfers, self.page_breaks_allowed and not self.isReadOnly())

    def insert_page_break(self) -> None:
        """Start a new line that begins a page, as Ctrl+Enter does in Word; the selection is replaced."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        cursor.insertBlock()
        cursor.setBlockFormat(with_flags(cursor.blockFormat(), page_break=True, split_allowed=False))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def remove_break_before_cursor(self) -> bool:
        """Take the page break of the line at the cursor when it is at the line start; True when there was one."""
        cursor = self.textCursor()
        if cursor.hasSelection() or not cursor.atBlockStart() or not starts_page(cursor.blockFormat()):
            return False
        self._set_flags(cursor.block(), page_break=False, split_allowed=allows_split(cursor.blockFormat()))
        return True

    def change_transfer(self, page: int) -> None:
        """Undo what put a page where it is: remove the break, let the stanza split, or keep it whole."""
        transfer = next((found for found in self.transfers if found.page == page), None)
        if transfer is None:
            return
        block = self.document().findBlockByNumber(transfer.block_number)
        block_format = block.blockFormat()
        if transfer.kind == BREAK:
            self._set_flags(block, page_break=False, split_allowed=allows_split(block_format))
        else:
            self._set_flags(block, page_break=starts_page(block_format), split_allowed=transfer.kind == MOVED)

    def drop_copied_flags(self, first_number: int) -> None:
        """Lines made after the line first_number copy its flags: only the first piece of a split line keeps them."""
        last = self.textCursor().blockNumber()
        block = self.document().findBlockByNumber(first_number + 1)
        while block.isValid() and block.blockNumber() <= last:
            block_format = block.blockFormat()
            if starts_page(block_format) or allows_split(block_format):
                self._set_flags(block, page_break=False, split_allowed=False)
            block = block.next()

    @staticmethod
    def _set_flags(block: QTextBlock, *, page_break: bool, split_allowed: bool) -> None:
        cursor = QTextCursor(block)
        cursor.setBlockFormat(with_flags(block.blockFormat(), page_break=page_break, split_allowed=split_allowed))
