"""Writes a collection in the chosen formats; one format is one task, so formats can run in separate processes."""
import os
from pathlib import Path

from core.models import PoemDocument
from core.storage.book_export.epub_export import export_epub
from core.storage.book_export.export_options import FORMATS, ExportOptions
from core.storage.book_export.fb2_export import export_fb2
from core.storage.book_export.html_export import export_html
from core.storage.book_export.idml_export import export_idml
from core.storage.book_export.pdf_export import export_pdf
from core.storage.book_export.text_export import export_text

_EXPORTERS = {
    "pdf": export_pdf,
    "idml": export_idml,
    "epub": export_epub,
    "fb2": export_fb2,
    "html": export_html,
    "txt": export_text,
}
_SUFFIXES = {export_format.key: export_format.suffix for export_format in FORMATS}


def target_path(folder: Path, name: str, key: str) -> Path:
    """The file of a format in the folder."""
    return folder / f"{name}{_SUFFIXES[key]}"


def export_format(key: str, poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> str:
    """Write one format through a temporary file; returns the path written."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    try:
        _EXPORTERS[key](poems, title, temporary, options)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    os.replace(temporary, target)
    return str(target)
