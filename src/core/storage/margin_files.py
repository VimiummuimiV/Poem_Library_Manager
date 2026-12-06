"""Page margins written into an existing DOCX file in place: only the page settings of the document part change."""
import os
import zipfile
from pathlib import Path

from lxml import etree

from core.storage.batch_edit import backup_file
from core.storage.docx_files import set_margins

_DOCUMENT_PART = "word/document.xml"


def apply_margins(path: Path, root: Path, backup_folder: Path) -> bool:
    """Give the file the page margins of the settings; returns False, touching nothing, when it already has them."""
    temp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(path) as source:
        document = etree.fromstring(source.read(_DOCUMENT_PART))
        if not set_margins(document):
            return False
        backup_file(path, root, backup_folder)
        document_xml = etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True)
        try:
            with zipfile.ZipFile(temp, "w") as target:
                for item in source.infolist():
                    target.writestr(item, document_xml if item.filename == _DOCUMENT_PART else source.read(item.filename))
        except Exception:
            temp.unlink(missing_ok=True)
            raise
    os.replace(temp, path)
    return True
