"""A batch change as a plan of steps; any combination of steps can be asked for at once."""

from dataclasses import dataclass, replace

from core.models import PoemDocument
from core.storage.numbering import numbered_stem, split_number
from core.text.capitalization import capitalization_edits
from core.text.cleanup import CLEANUP_FINDERS
from core.text.homoglyphs import homoglyph_edits
from core.text.punctuation import punctuation_finder
from core.text.rich_edit import EditFinder, apply_to_line, apply_to_poem, apply_to_text, with_fonts
from core.text.spelling import spell_checker
from core.text.title_case import change_case
from core.text.transliteration import cyrillic_edits, latin_edits

# the keys are the names of the scripts used everywhere else
SCRIPT_FINDERS: dict[str, EditFinder] = {"Latin": latin_edits, "Cyrillic": cyrillic_edits}


@dataclass(frozen=True)
class BatchPlan:
    """What a batch change does to every poem; the file names follow the steps that change letters."""

    script: str = ""
    mixed_letters: bool = False
    romanian_letters: bool = False
    dashes: bool = False
    commas: bool = False
    ellipsis: bool = False
    cleanup: bool = False
    title_case: str = ""
    capitalization_mode: str = ""
    title_font: str | None = None
    body_font: str | None = None
    rename_files: bool = True
    resave: bool = False  # write every file again in the current format, even when its text stays as it is

    def is_empty(self) -> bool:
        """True when the plan changes nothing."""
        return not (
            self._letter_finders()
            or self._punctuation_finder()
            or self.cleanup
            or self.title_case
            or self.capitalization_mode
            or self.title_font
            or self.body_font
            or self.resave
        )

    def renames(self) -> bool:
        """True when the file names are changed too."""
        return self.rename_files and bool(self._letter_finders() or self.title_case)

    def change(self, poem: PoemDocument) -> PoemDocument:
        """Return the poem with every step of the plan applied."""
        finders = self._letter_finders()
        if punctuation := self._punctuation_finder():
            finders.append(punctuation)
        if self.cleanup:
            finders.extend(CLEANUP_FINDERS)
        for find_edits in finders:
            poem = apply_to_poem(poem, find_edits)
        if self.capitalization_mode:
            previous_paragraph = None
            lines = []
            for line in poem.lines:
                if line.text:
                    line = apply_to_line(
                        line, lambda text: capitalization_edits(text, previous_paragraph, self.capitalization_mode)
                    )
                    if line.text.strip():
                        previous_paragraph = line.text
                lines.append(line)
            poem = replace(poem, lines=lines)
        poem = with_fonts(poem, self.title_font, self.body_font)
        return replace(poem, title=change_case(poem.title, self.title_case))

    def new_name(self, stem: str) -> str:
        """Return a file name with the steps that change letters or capitals applied; its number stays."""
        for find_edits in self._letter_finders():
            stem = apply_to_text(stem, find_edits)
        number, name = split_number(stem)
        return numbered_stem(number, change_case(name, self.title_case)) if self.title_case else stem

    def _letter_finders(self) -> list[EditFinder]:
        finders = [homoglyph_edits] if self.mixed_letters else []  # first: the other steps need whole words
        if self.script:
            finders.append(SCRIPT_FINDERS[self.script])
        if self.romanian_letters:
            finders.append(spell_checker.restore_edits)
        return finders

    def _punctuation_finder(self) -> EditFinder | None:
        if not (self.dashes or self.commas or self.ellipsis):
            return None
        return punctuation_finder(self.dashes, self.commas, self.ellipsis)
