"""A collection as an EPUB 3 e-book: one chapter per poem and a table of contents for the reader."""

import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from core.models import PoemDocument
from core.storage.book_export.export_options import ExportOptions, book_language, poem_title, xml_text
from core.storage.book_export.html_export import base_style, poem_html

_XHTML_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
    '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{language}" '
    'lang="{language}">\n'
    '<head><meta charset="utf-8"/><title>{title}</title><link rel="stylesheet" type="text/css" '
    'href="style.css"/></head>\n<body>\n'
)
_XHTML_TAIL = "</body>\n</html>\n"
_CONTAINER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
    '<rootfiles><rootfile full-path="OEBPS/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles>\n</container>\n'
)


def _chapter_name(number: int) -> str:
    return f"poem_{number:04d}.xhtml"


def export_epub(poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> None:
    """Write the e-book: the package, the navigation and the chapters."""
    language = book_language(poems)
    head = _XHTML_HEAD.format(language=language, title="{title}")
    cover = head.replace("{title}", xml_text(title)) + f"<h1>{xml_text(title)}</h1>\n"
    if options.author:
        cover += f"<p>{xml_text(options.author)}</p>\n"
    cover += _XHTML_TAIL
    chapters = {
        _chapter_name(number): head.replace("{title}", xml_text(poem_title(poem)))
        + poem_html(poem, number, options, f' id="title-{number}"')
        + "\n"
        + _XHTML_TAIL
        for number, poem in enumerate(poems, 1)
    }
    entries = "\n".join(
        f'<li><a href="{_chapter_name(number)}">{xml_text(poem_title(poem))}</a></li>'
        for number, poem in enumerate(poems, 1)
    )
    navigation = head.replace("{title}", xml_text(title)) + (
        f'<nav epub:type="toc" id="toc"><h1>Содержание</h1>\n<ol>\n{entries}\n</ol></nav>\n' + _XHTML_TAIL
    )
    manifest = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="style" href="style.css" media-type="text/css"/>',
        '<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>',
    ]
    spine = ['<itemref idref="cover"/>']
    for number in range(1, len(poems) + 1):
        manifest.append(f'<item id="poem{number}" href="{_chapter_name(number)}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="poem{number}"/>')
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator = f"<dc:creator>{xml_text(options.author)}</dc:creator>\n" if options.author else ""
    package = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        'unique-identifier="book-id">\n'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'<dc:identifier id="book-id">urn:uuid:{uuid.uuid4()}</dc:identifier>\n<dc:title>{xml_text(title)}</dc:title>\n'
        f'{creator}<dc:language>{language}</dc:language>\n<meta '
        f'property="dcterms:modified">{modified}</meta>\n</metadata>\n'
        f"<manifest>\n{chr(10).join(manifest)}\n</manifest>\n<spine>\n{chr(10).join(spine)}\n</spine>\n</package>\n"
    )
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", _CONTAINER)
        archive.writestr("OEBPS/content.opf", package)
        archive.writestr("OEBPS/nav.xhtml", navigation)
        archive.writestr("OEBPS/style.css", base_style(options))
        archive.writestr("OEBPS/cover.xhtml", cover)
        for name, content in chapters.items():
            archive.writestr(f"OEBPS/{name}", content)
