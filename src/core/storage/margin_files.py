"""The page setup (size and margins) written into an existing DOCX file in place: only the section properties change."""

import zipfile
from pathlib import Path

from lxml import etree

from core.storage.batch_edit import backup_file
from core.storage.docx_files import set_page_setup
from helpers.files import replacing

_DOCUMENT_PART = "word/document.xml"


def apply_margins(path: Path, root: Path, backup_folder: Path) -> bool:
    """Give the file the page size and the margins of the settings; returns False, touching nothing,
    when it already has them.
    """
    with zipfile.ZipFile(path) as source:
        document = etree.fromstring(source.read(_DOCUMENT_PART))
    if not set_page_setup(document):
        return False
    backup_file(path, root, backup_folder)
    document_xml = etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True)
    # the source is closed before the new file replaces it: Windows keeps an open file locked
    with replacing(path) as temporary:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
            for item in source.infolist():
                data = document_xml if item.filename == _DOCUMENT_PART else source.read(item.filename)
                target.writestr(item, data)
    return True
