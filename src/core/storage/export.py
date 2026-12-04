"""Export of one copy of every found poem to DOCX: language / source file / poem."""
from pathlib import Path

from core.models import PoemDocument, PoemOccurrence
from core.storage.docx_files import free_parsed_documents
from core.storage.poem_files import POEM_SUFFIX, write_poem
from core.text.poem_text import file_stem
from helpers.files import safe_filename, unique_path


def export_unique_poems(groups: list[list[PoemOccurrence]], target: Path) -> tuple[int, list[str]]:
    """Write the first copy of every group below target; returns the number written and the errors."""
    target.mkdir(parents=True, exist_ok=True)
    exported = 0
    errors = []
    source_folders: dict[tuple[str, Path], Path] = {}
    for count, group in enumerate(groups, 1):
        free_parsed_documents(count)
        occurrence = group[0]
        key = (occurrence.language, occurrence.path)
        try:
            if key not in source_folders:
                folder = unique_path(
                    target / occurrence.language, safe_filename(occurrence.path.stem, "Без названия")
                )
                folder.mkdir(parents=True)
                source_folders[key] = folder
            stem = file_stem(occurrence.heading, occurrence.text)
            write_poem(
                unique_path(source_folders[key], stem, POEM_SUFFIX), PoemDocument.from_occurrence(occurrence)
            )
            exported += 1
        except Exception as error:
            errors.append(f"{occurrence.path}: {error}")
    return exported, errors
