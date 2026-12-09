"""A collection as one HTML page; printing it from a browser gives the pages and, when asked, their numbers."""

from pathlib import Path

from core.models import Line, PoemDocument
from core.page_format import PAGE_SIZES_MM
from core.storage.book_export.export_options import (
    CONTENTS_HEADING,
    PLACEMENT_CONTINUOUS,
    PLACEMENT_KEEP_TOGETHER,
    PLACEMENT_NEW_PAGE,
    ExportOptions,
    alignment_groups,
    book_language,
    book_size,
    indent_text,
    poem_title,
    split_stanzas,
    xml_text,
)

_FONT_STACK = '"Fira Sans", "Segoe UI", system-ui, sans-serif'
_ALIGNMENT_CLASSES = {"center": "center", "right": "right", "justify": "justify"}
# the same rules for the page and for the e-book chapters
BASE_STYLE = """body { font-family: %(font)s; line-height: 1.25; }
h1, h2 { font-weight: bold; }
h2 { margin: 0 0 %(title_gap)s; font-size: 1.4em; }
p { margin: 0 0 12pt; }
p.center { text-align: center; }
p.right { text-align: right; }
p.justify { text-align: justify; }
"""


def line_html(line: Line, strike_tag: str = "s") -> str:
    """The runs of a line as inline markup; the indent of the line is kept."""
    pieces = []
    for number, run in enumerate(line.runs):
        piece = xml_text(indent_text(run.text) if number == 0 else run.text)
        for flag, tag in (
            (run.style.bold, "b"),
            (run.style.italic, "i"),
            (run.style.underline, "u"),
            (run.style.strike, strike_tag),
        ):
            if flag:
                piece = f"<{tag}>{piece}</{tag}>"
        pieces.append(piece)
    return "".join(pieces)


def poem_html(poem: PoemDocument, number: int, options: ExportOptions, title_id: str = "") -> str:
    """A poem as an XHTML fragment: a section with the title and one paragraph per stanza piece."""
    parts = [f'<section class="poem" id="poem-{number}">']
    if options.titles:
        parts.append(f"<h2{title_id}>{xml_text(poem_title(poem))}</h2>")
    for stanza in split_stanzas(poem.lines):
        for group in alignment_groups(stanza):
            css_class = _ALIGNMENT_CLASSES.get(group[0].alignment)
            attribute = f' class="{css_class}"' if css_class else ""
            parts.append(f"<p{attribute}>{'<br/>'.join(line_html(line) for line in group)}</p>")
    parts.append("</section>")
    return "\n".join(parts)


def base_style(options: ExportOptions) -> str:
    """The common CSS: fonts, titles, stanzas and the gap before a poem."""
    gap = "1.25em" if options.blank_after_title else "0.3em"
    return BASE_STYLE % {"font": _FONT_STACK, "title_gap": gap}


def _page_style(options: ExportOptions) -> str:
    top, bottom, left, right = options.margins_cm
    width, height = PAGE_SIZES_MM[options.page_size]
    rules = [f"@page {{ size: {width}mm {height}mm; margin: {top}cm {right}cm {bottom}cm {left}cm;"]
    if options.page_numbers:
        rules.append(" @bottom-center { content: counter(page); font-family: %s; font-size: 9pt; }" % _FONT_STACK)
    rules.append(" }")
    placement = {
        PLACEMENT_NEW_PAGE: ".poem + .poem { break-before: page; margin-top: 0; }",
        PLACEMENT_KEEP_TOGETHER: ".poem { break-inside: avoid; }",
        PLACEMENT_CONTINUOUS: "",
    }[options.placement]
    contents = "nav { break-before: page; }" if options.contents_at_end else "nav { break-after: page; }"
    return "@media print {\n" + "".join(rules) + "\n" + placement + "\n" + contents + "\n}"


def export_html(poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> None:
    """Write the page: a title, an optional list of contents and the poems."""
    heading = f"<h1>{xml_text(title)}</h1>"
    if options.author:
        heading += f"\n<p>{xml_text(options.author)}</p>"
    contents = ""
    if options.contents:
        entries = "\n".join(
            f'<li><a href="#poem-{number}">{xml_text(poem_title(poem))}</a></li>'
            for number, poem in enumerate(poems, 1)
        )
        contents = f'<nav>\n<h2>{CONTENTS_HEADING}</h2>\n<ol>\n{entries}\n</ol>\n</nav>'
    body = "\n".join(poem_html(poem, number, options) for number, poem in enumerate(poems, 1))
    style = (
        base_style(options)
        + "body { max-width: 40em; margin: 2em auto; padding: 0 1em; }\n.poem { margin-top: 2.5em; }\n"
        f"body {{ font-size: {book_size(poems)}pt; }}\nnav ol {{ padding-left: 1.5em; }}\n" + _page_style(options)
    )
    parts = f"{body}\n{contents}" if options.contents_at_end else f"{contents}\n{body}"
    document = (
        f'<!DOCTYPE html>\n<html lang="{book_language(poems)}">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{xml_text(title)}</title>\n<style>\n{style}\n</style>\n</head>\n"
        f"<body>\n{heading}\n{parts}\n</body>\n</html>\n"
    )
    target.write_text(document, encoding="utf-8")
