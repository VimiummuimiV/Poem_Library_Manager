"""A collection as an IDML package: InDesign opens it, and so does DesignCraft; the text keeps its paragraph styles."""

import zipfile
from pathlib import Path

from core.models import Line, PoemDocument
from core.storage.book_export.export_options import (
    CONTENTS_HEADING,
    GAP_LINES,
    LINE_HEIGHT_FACTOR,
    PLACEMENT_KEEP_TOGETHER,
    PLACEMENT_NEW_PAGE,
    STANZA_GAP_POINTS,
    ExportOptions,
    alignment_groups,
    book_size,
    poem_title,
    split_stanzas,
    xml_text,
)
from core.storage.book_export.pdf_export import page_count

_MIMETYPE = "application/vnd.adobe.indesign-idml-package"
_PROLOG = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PACKAGING = 'xmlns:idPkg="http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging"'
_DOM = "8.0"
_LAYER, _MASTER, _BOOK_STORY, _FOLIO_STORY = "uLayer", "uMaster", "uBook", "uFolio"
_FONT = "Fira Sans"
_LINE_BREAK = "&#x2028;"
_SPARE_PAGES = 1  # InDesign sets lines a little differently, so the last frame gets room to spare
_FOLIO_HEIGHT = 14.0
_FOLIO_SIZE = 9.0
_COLUMN_GUTTER = 12
_NO_CHARACTER_STYLE = 'AppliedCharacterStyle="CharacterStyle/$ID/[No character style]"'
_JUSTIFICATION = {
    "": "LeftAlign",
    "left": "LeftAlign",
    "center": "CenterAlign",
    "right": "RightAlign",
    "justify": "LeftJustified",
}
_FONT_FILES = (
    ("Regular", "FiraSans-Regular"),
    ("Bold", "FiraSans-Bold"),
    ("Italic", "FiraSans-Italic"),
    ("Bold Italic", "FiraSans-BoldItalic"),
)


def _part(name: str, body: str) -> str:
    return f'{_PROLOG}<idPkg:{name} {_PACKAGING} DOMVersion="{_DOM}">\n{body}\n</idPkg:{name}>\n'


def _number(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _paragraph_style(
    name: str,
    size: float,
    font_style: str = "Regular",
    justification: str = "LeftAlign",
    space_before: float = 0,
    space_after: float = 0,
    extra: str = "",
) -> str:
    return (
        f'<ParagraphStyle Self="ParagraphStyle/{name}" Name="{name}" Imported="false" KeyboardShortcut="0 0" '
        f'PointSize="{_number(size)}" FontStyle="{font_style}" Justification="{justification}" '
        f'SpaceBefore="{_number(space_before)}" SpaceAfter="{_number(space_after)}" Hyphenation="false"{extra}>'
        '<Properties><BasedOn type="object">ParagraphStyle/$ID/NormalParagraphStyle</BasedOn>'
        f'<AppliedFont type="string">{_FONT}</AppliedFont>'
        f'<Leading type="unit">{_number(size * LINE_HEIGHT_FACTOR)}</Leading></Properties></ParagraphStyle>'
    )


def _styles_part(size: float, options: ExportOptions) -> str:
    leading = size * LINE_HEIGHT_FACTOR
    new_page = options.placement == PLACEMENT_NEW_PAGE
    title_size = size * 1.4
    styles = [
        _paragraph_style("BookTitle", size * 2, "Bold", "CenterAlign", 0, leading),
        _paragraph_style("BookAuthor", size, "Regular", "CenterAlign", 0, leading),
        _paragraph_style("ContentsHeading", title_size, "Bold", space_after=leading),
        _paragraph_style("ContentsEntry", size),
        _paragraph_style(
            "PoemTitle",
            title_size,
            "Bold",
            space_before=0 if new_page else GAP_LINES * leading,
            space_after=leading if options.blank_after_title else leading * 0.25,
            extra=(' StartParagraph="NextPage"' if new_page else "") + ' KeepWithNext="1"',
        ),
        _paragraph_style("PoemStanza", size, space_after=STANZA_GAP_POINTS),
        _paragraph_style("Folio", _FOLIO_SIZE, justification="CenterAlign"),
    ]
    normal = (
        '<ParagraphStyle Self="ParagraphStyle/$ID/NormalParagraphStyle" Name="$ID/NormalParagraphStyle" '
        'Imported="false" '
        f'KeyboardShortcut="0 0" PointSize="{_number(size)}" FontStyle="Regular"><Properties>'
        f'<AppliedFont type="string">{_FONT}</AppliedFont><Leading '
        f'type="unit">{_number(leading)}</Leading></Properties></ParagraphStyle>'
    )
    return _part(
        "Styles",
        (
            '<RootCharacterStyleGroup Self="uRootCharacterStyles"><CharacterStyle Self="CharacterStyle/$ID/[No '
            'character style]" '
            'Imported="false" KeyboardShortcut="0 0" Name="$ID/[No character style]"/></RootCharacterStyleGroup>\n'
            '<RootParagraphStyleGroup Self="uRootParagraphStyles"><ParagraphStyle Self="ParagraphStyle/$ID/[No '
            'paragraph style]" '
            'Name="$ID/[No paragraph style]" Imported="false" KeyboardShortcut="0 0"/>\n'
            + normal
            + "\n"
            + "\n".join(styles)
            + "\n</RootParagraphStyleGroup>\n"
            '<RootObjectStyleGroup Self="uRootObjectStyles"><ObjectStyle Self="ObjectStyle/$ID/[None]" '
            'Name="$ID/[None]" '
            'Imported="false" KeyboardShortcut="0 0"/></RootObjectStyleGroup>'
        ),
    )


def _fonts_part() -> str:
    fonts = "\n".join(
        f'<Font Self="Font/{_FONT}{style}" FontFamily="{_FONT}" Name="{_FONT} {style}" PostScriptName="{file_stem}" '
        f'Status="Installed" FontStyleName="{style}" FontType="TrueType" WritingScript="0"/>'
        for style, file_stem in _FONT_FILES
    )
    return _part("Fonts", f'<FontFamily Self="FontFamily/{_FONT}" Name="{_FONT}">\n{fonts}\n</FontFamily>')


def _graphic_part() -> str:
    return _part(
        "Graphic",
        (
            '<Color Self="Color/Black" Model="Process" Space="CMYK" ColorValue="0 0 0 100" '
            'ColorOverride="Specialblack" '
            'Name="Black" ColorEditable="false" ColorRemovable="false" Visible="true" SwatchCreatorID="7937"/>\n'
            '<Swatch Self="Swatch/None" Name="None" ColorEditable="false" ColorRemovable="false" Visible="true" '
            'SwatchCreatorID="7937"/>'
        ),
    )


def _preferences_part(options: ExportOptions, pages: int) -> str:
    width, height = options.page_points
    top, bottom, left, right = options.margins_points
    return _part(
        "Preferences",
        (
            f'<DocumentPreference PageHeight="{_number(height)}" PageWidth="{_number(width)}" '
            f'PagesPerDocument="{pages}" '
            'FacingPages="false" DocumentBleedTopOffset="0" DocumentBleedBottomOffset="0" '
            'DocumentBleedInsideOrLeftOffset="0" '
            'DocumentBleedOutsideOrRightOffset="0" PageBinding="LeftToRight" AllowPageShuffle="true" '
            'Intent="PrintIntent"/>\n'
            f'<MarginPreference ColumnCount="1" ColumnGutter="{_COLUMN_GUTTER}" Top="{_number(top)}" '
            f'Bottom="{_number(bottom)}" '
            f'Left="{_number(left)}" Right="{_number(right)}" ColumnDirection="Horizontal"/>'
        ),
    )


def _tags_part() -> str:
    return _part(
        "Tags",
        '<XMLTag Self="XMLTag/Root" Name="Root"><Properties><TagColor '
        'type="enumeration">LightBlue</TagColor></Properties></XMLTag>',
    )


def _backing_story_part() -> str:
    return _part(
        "BackingStory",
        '<XmlStory Self="uBackingStory" AppliedTOCStyle="n" TrackChanges="false" StoryTitle="$ID/" '
        'AppliedNamedGrid="n"><XMLElement Self="uRootElement" MarkupTag="XMLTag/Root"/></XmlStory>',
    )


def _frame(
    frame_id: str, story: str, bounds: tuple[float, float, float, float], previous: str = "n", following: str = "n"
) -> str:
    left, top, right, bottom = (_number(value) for value in bounds)
    points = "".join(
        f'<PathPointType Anchor="{x} {y}" LeftDirection="{x} {y}" RightDirection="{x} {y}"/>'
        for x, y in ((left, top), (left, bottom), (right, bottom), (right, top))
    )
    return (
        f'<TextFrame Self="{frame_id}" ParentStory="{story}" PreviousTextFrame="{previous}" '
        f'NextTextFrame="{following}" '
        f'ContentType="TextType" ItemLayer="{_LAYER}" ItemTransform="1 0 0 1 0 0" Visible="true">'
        '<Properties><PathGeometry><GeometryPathType PathOpen="false"><PathPointArray>'
        f"{points}</PathPointArray></GeometryPathType></PathGeometry></Properties>"
        f'<TextFramePreference TextColumnCount="1" TextColumnGutter="{_COLUMN_GUTTER}"/></TextFrame>'
    )


def _page(page_id: str, name: str, master: str, options: ExportOptions) -> str:
    width, height = options.page_points
    top, bottom, left, right = options.margins_points
    return (
        f'<Page Self="{page_id}" AppliedMaster="{master}" GeometricBounds="0 0 {_number(height)} {_number(width)}" '
        f'ItemTransform="1 0 0 1 {_number(-width / 2)} {_number(-height / 2)}" Name="{name}" OverrideList="" '
        'PageColor="UseMasterColor" TabOrder="" GridStartingPoint="TopOutside" UseMasterGrid="true">'
        f'<MarginPreference ColumnCount="1" ColumnGutter="{_COLUMN_GUTTER}" Top="{_number(top)}" '
        f'Bottom="{_number(bottom)}" '
        f'Left="{_number(left)}" Right="{_number(right)}" ColumnDirection="Horizontal"/></Page>'
    )


def _text_area(options: ExportOptions) -> tuple[float, float, float, float]:
    """The text frame of a page in the coordinates of its spread: left, top, right, bottom."""
    width, height = options.page_points
    top, bottom, left, right = options.margins_points
    return -width / 2 + left, -height / 2 + top, width / 2 - right, height / 2 - bottom


def _master_part(options: ExportOptions) -> str:
    _, height = options.page_points
    bottom = options.margins_points[1]
    left, _, right, _ = _text_area(options)
    middle = height / 2 - bottom / 2
    folio = ""
    if options.page_numbers:
        folio = _frame(
            "uFolioFrame", _FOLIO_STORY, (left, middle - _FOLIO_HEIGHT / 2, right, middle + _FOLIO_HEIGHT / 2)
        )
    return _part(
        "MasterSpread",
        (
            f'<MasterSpread Self="{_MASTER}" Name="A-Master" NamePrefix="A" BasedOn="n" PageCount="1" '
            'ItemTransform="1 0 0 1 0 0" OverriddenPageItemProps="" PageTransitionType="None">\n'
            + _page("uMasterPage", "A", "n", options)
            + folio
            + "\n</MasterSpread>"
        ),
    )


def _spread_part(number: int, pages: int, options: ExportOptions) -> str:
    previous = f"uFrame{number - 1}" if number > 1 else "n"
    following = f"uFrame{number + 1}" if number < pages else "n"
    return _part(
        "Spread",
        (
            f'<Spread Self="uSpread{number}" PageCount="1" BindingLocation="0" AllowPageShuffle="true" '
            'ItemTransform="1 0 0 1 0 0" '
            'ShowMasterItems="true" FlattenerOverride="Default">\n'
            + _page(f"uPage{number}", str(number), _MASTER, options)
            + _frame(f"uFrame{number}", _BOOK_STORY, _text_area(options), previous, following)
            + "\n</Spread>"
        ),
    )


def _run_xml(text: str, bold: bool, italic: bool, underline: bool, strike: bool) -> str:
    attributes = ""
    if bold or italic:
        attributes += f' FontStyle="{"Bold Italic" if bold and italic else "Bold" if bold else "Italic"}"'
    if underline:
        attributes += ' Underline="true"'
    if strike:
        attributes += ' StrikeThru="true"'
    return (
        "<CharacterStyleRange "
        f"{_NO_CHARACTER_STYLE}{attributes}><Content>{xml_text(text)}</Content></CharacterStyleRange>"
    )


def _line_xml(line: Line) -> str:
    return "".join(
        _run_xml(run.text, run.style.bold, run.style.italic, run.style.underline, run.style.strike) for run in line.runs
    )


def _paragraph_xml(style: str, content: str, attributes: str = "") -> str:
    ending = f"<CharacterStyleRange {_NO_CHARACTER_STYLE}><Br/></CharacterStyleRange>"
    return (
        '<ParagraphStyleRange '
        f'AppliedParagraphStyle="ParagraphStyle/{style}"{attributes}>{content}{ending}</ParagraphStyleRange>'
    )


def _contents_paragraphs(poems: list[PoemDocument], attributes: str) -> list[str]:
    heading = _paragraph_xml("ContentsHeading", _run_xml(CONTENTS_HEADING, False, False, False, False), attributes)
    return [heading] + [
        _paragraph_xml("ContentsEntry", _run_xml(f"{number}. {poem_title(poem)}", False, False, False, False))
        for number, poem in enumerate(poems, 1)
    ]


def _book_story(poems: list[PoemDocument], title: str, options: ExportOptions) -> str:
    paragraphs = [_paragraph_xml("BookTitle", _run_xml(title, False, False, False, False))]
    if options.author:
        paragraphs.append(_paragraph_xml("BookAuthor", _run_xml(options.author, False, False, False, False)))
    contents_first = options.contents and not options.contents_at_end
    if contents_first:
        paragraphs += _contents_paragraphs(poems, "")
    keep = options.placement == PLACEMENT_KEEP_TOGETHER
    for number, poem in enumerate(poems, 1):
        starts_page = number == 1 and contents_first and options.placement != PLACEMENT_NEW_PAGE
        if options.titles:
            paragraphs.append(
                _paragraph_xml(
                    "PoemTitle",
                    _run_xml(poem_title(poem), False, False, False, False),
                    ' StartParagraph="NextPage"' if starts_page else "",
                )
            )
        groups = [group for stanza in split_stanzas(poem.lines) for group in alignment_groups(stanza)]
        for position, group in enumerate(groups):
            attributes = f' Justification="{_JUSTIFICATION.get(group[0].alignment, "LeftAlign")}"'
            if keep and (position < len(groups) - 1 or options.titles):
                attributes += ' KeepWithNext="1"'
            if keep:
                attributes += ' KeepLinesTogether="true"'
            separator = (
                f"<CharacterStyleRange {_NO_CHARACTER_STYLE}><Content>{_LINE_BREAK}</Content></CharacterStyleRange>"
            )
            paragraphs.append(
                _paragraph_xml("PoemStanza", separator.join(_line_xml(line) for line in group), attributes)
            )
    if options.contents and options.contents_at_end:
        paragraphs += _contents_paragraphs(poems, ' StartParagraph="NextPage"')
    return _story_part(_BOOK_STORY, "".join(paragraphs))


def _story_part(story_id: str, content: str) -> str:
    return _part(
        "Story",
        (
            f'<Story Self="{story_id}" AppliedTOCStyle="n" TrackChanges="false" StoryTitle="$ID/" AppliedNamedGrid="n">'
            '<StoryPreference OpticalMarginAlignment="false" OpticalMarginSize="12" FrameType="TextFrameType" '
            'StoryOrientation="Horizontal" StoryDirection="LeftToRightDirection"/>' + content + "</Story>"
        ),
    )


def _folio_story() -> str:
    page_number = f"<CharacterStyleRange {_NO_CHARACTER_STYLE}><Content><?ACE 18?></Content></CharacterStyleRange>"
    return _story_part(
        _FOLIO_STORY,
        f'<ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Folio">{page_number}</ParagraphStyleRange>',
    )


def _design_map(title: str, pages: int, options: ExportOptions) -> str:
    stories = [_BOOK_STORY] + ([_FOLIO_STORY] if options.page_numbers else [])
    references = [
        '<idPkg:Graphic src="Resources/Graphic.xml"/>',
        '<idPkg:Fonts src="Resources/Fonts.xml"/>',
        '<idPkg:Styles src="Resources/Styles.xml"/>',
        '<idPkg:Preferences src="Resources/Preferences.xml"/>',
        '<idPkg:Tags src="XML/Tags.xml"/>',
        f'<Layer Self="{_LAYER}" Name="Layer 1" Visible="true" Locked="false" IgnoreWrap="false" ShowGuides="true" '
        'LockGuides="false" UI="true" Expendable="true" Printable="true"><Properties><LayerColor '
        'type="enumeration">LightBlue</LayerColor></Properties></Layer>',
        f'<idPkg:MasterSpread src="MasterSpreads/MasterSpread_{_MASTER}.xml"/>',
        *(f'<idPkg:Spread src="Spreads/Spread_uSpread{number}.xml"/>' for number in range(1, pages + 1)),
        '<idPkg:BackingStory src="XML/BackingStory.xml"/>',
        *(f'<idPkg:Story src="Stories/Story_{story}.xml"/>' for story in stories),
    ]
    return (
        f'{_PROLOG}<?aid style="50" type="document" readerVersion="6.0" featureSet="257" product="8.0(370)" ?>\n'
        f'<Document {_PACKAGING} DOMVersion="{_DOM}" Self="uDocument" StoryList="{" ".join(stories)}" '
        f'Name="{xml_text(title)}" '
        f'ZeroPoint="0 0" ActiveLayer="{_LAYER}">\n' + "\n".join(references) + "\n</Document>\n"
    )


def export_idml(poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> None:
    """Write the package: the pages are counted as the PDF lays the same book out, plus one spare page."""
    pages = page_count(poems, title, options) + _SPARE_PAGES
    parts = {
        "designmap.xml": _design_map(title, pages, options),
        "META-INF/container.xml": (
            f'{_PROLOG}<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="designmap.xml" media-type="text/xml"/></rootfiles></container>\n'
        ),
        "Resources/Graphic.xml": _graphic_part(),
        "Resources/Fonts.xml": _fonts_part(),
        "Resources/Styles.xml": _styles_part(book_size(poems), options),
        "Resources/Preferences.xml": _preferences_part(options, pages),
        "XML/Tags.xml": _tags_part(),
        "XML/BackingStory.xml": _backing_story_part(),
        f"MasterSpreads/MasterSpread_{_MASTER}.xml": _master_part(options),
        f"Stories/Story_{_BOOK_STORY}.xml": _book_story(poems, title, options),
    }
    for number in range(1, pages + 1):
        parts[f"Spreads/Spread_uSpread{number}.xml"] = _spread_part(number, pages, options)
    if options.page_numbers:
        parts[f"Stories/Story_{_FOLIO_STORY}.xml"] = _folio_story()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), _MIMETYPE, compress_type=zipfile.ZIP_STORED)
        for name, content in parts.items():
            archive.writestr(name, content)
