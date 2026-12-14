"""The file of a poem sheet when another program, such as a sync program, writes it too."""

import shutil
from typing import NamedTuple

from components.toast import ToastKind
from core.models import PoemDocument
from core.storage.poem_files import read_poem
from helpers.files import file_stamp, unique_path

_OTHER_VERSION = "другая версия"


class DiskState(NamedTuple):
    """The file of a sheet as the sheet last read or wrote it."""

    stamp: tuple[int, int] | None
    title: str
    body: str


class SheetDiskMixin:
    """The disk side of PoemSheet, which declares path, disk, has_unsaved_changes, body_edit and status_message."""

    def remember_disk(self, poem: PoemDocument) -> None:
        """Take the file as it is now for the one this sheet knows; poem is what it holds."""
        self.disk = DiskState(file_stamp(self.path), poem.title, poem.body)

    def keep_outside_version(self) -> None:
        """Before writing: copy the file aside when another program changed its words, so that nothing is lost."""
        if self._outside_poem() is None:
            return
        copy = unique_path(self.path.parent, f"{self.path.stem} ({_OTHER_VERSION})", self.path.suffix)
        shutil.copy2(self.path, copy)
        message = f"Файл изменён не здесь: та версия сохранена как «{copy.stem}»"
        self.status_message.emit(message, ToastKind.WARNING)

    def follow_disk(self) -> None:
        """Show the file again when another program changed it and nothing here is unsaved."""
        if self.has_unsaved_changes or self._outside_poem() is None:
            return
        position = self.body_edit.textCursor().position()
        self.load(self.path)
        cursor = self.body_edit.textCursor()
        cursor.setPosition(min(position, len(self.body_edit.toPlainText())))
        self.body_edit.setTextCursor(cursor)

    def _outside_poem(self) -> PoemDocument | None:
        """Return the poem of the file when its title or text is not the one this sheet knows."""
        if self.path is None or self.disk is None:
            return None
        stamp = file_stamp(self.path)
        if stamp is None or stamp == self.disk.stamp:
            return None
        try:
            poem = read_poem(self.path)
        except Exception:  # not readable now: it is looked at again the next time
            return None
        if (poem.title, poem.body) == (self.disk.title, self.disk.body):
            self.disk = self.disk._replace(stamp=stamp)  # written again with the same words, as new margins are
            return None
        return poem
