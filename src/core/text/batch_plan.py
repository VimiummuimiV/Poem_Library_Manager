"""A batch change as a plan of steps; any combination of steps can be asked for at once."""
from dataclasses import dataclass

from core.models import PoemDocument
from core.text.punctuation import punctuation_finder
from core.text.rich_edit import EditFinder, apply_to_poem, apply_to_text, with_fonts
from core.text.spelling import restore_edits
from core.text.transliteration import cyrillic_edits, latin_edits

# the keys are the names of the scripts used everywhere else
SCRIPT_FINDERS: dict[str, EditFinder] = {"Latin": latin_edits, "Cyrillic": cyrillic_edits}


@dataclass(frozen=True)
class BatchPlan:
    """What a batch change does to every poem; the file names follow the steps that change letters."""

    script: str = ""
    romanian_letters: bool = False
    dashes: bool = False
    commas: bool = False
    ellipsis: bool = False
    title_font: str | None = None
    body_font: str | None = None
    rename_files: bool = True

    def is_empty(self) -> bool:
        """True when the plan changes nothing."""
        return not (self._letter_finders() or self._punctuation_finder() or self.title_font or self.body_font)

    def renames(self) -> bool:
        """True when the file names are changed too."""
        return self.rename_files and bool(self._letter_finders())

    def change(self, poem: PoemDocument) -> PoemDocument:
        """Return the poem with every step of the plan applied."""
        finders = self._letter_finders()
        if punctuation := self._punctuation_finder():
            finders.append(punctuation)
        for find_edits in finders:
            poem = apply_to_poem(poem, find_edits)
        return with_fonts(poem, self.title_font, self.body_font)

    def new_name(self, stem: str) -> str:
        """Return a file name with the steps that change letters applied."""
        for find_edits in self._letter_finders():
            stem = apply_to_text(stem, find_edits)
        return stem

    def _letter_finders(self) -> list[EditFinder]:
        finders = [SCRIPT_FINDERS[self.script]] if self.script else []
        if self.romanian_letters:
            finders.append(restore_edits)
        return finders

    def _punctuation_finder(self) -> EditFinder | None:
        if not (self.dashes or self.commas or self.ellipsis):
            return None
        return punctuation_finder(self.dashes, self.commas, self.ellipsis)
