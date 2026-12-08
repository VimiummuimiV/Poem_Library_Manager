---
name: poem-library-rules
description: Coding rules and structure of Poem_Library_Manager, PyQt6 poem library app (core/, ui/, themes/, Poem_Library_Manager_Data). Use for any code, file or review task in that project.
---

# Poem_Library_Manager coding rules

## Clean code

- No over-engineering. Add only what the task needs: no speculative classes, layers, options or state.
- No duplication. Before writing, search for code doing the same thing by nature (storage, text rules, styling, threading) and reuse or extend it; extract shared logic once.
- `core/` holds logic, storage and text rules; widgets only display and wire signals.
- A file near 500 lines or a class mixing concerns is split: shell class plus mixins `<screen>_<topic>.py` (see ui/library/).
- Buttons are icon buttons (`IconButton`, `BadgeButton`) with a tooltip: no symbol characters (▸ → ✕) and no long text on a button. Menus and dialogs may use words. Two opposite actions (expand/collapse, top/bottom) are one button that swaps icon and tooltip with `IconButton.set_icon_name`, showing what the next click does.
- Comments are terse one-liners only where the reason is not obvious. Comments, docstrings and identifiers are English. UI strings are Russian, written inline (the project has no tr()).
- No refactoring or renaming of unrelated code. Match the surrounding style.
- Before finishing check for duplicates, unused names, needless helpers.

## Naming and imports

- Full words, no abbreviations, no digits in names. `_private` for everything not used outside its module or class.
- Widgets end with their kind: `_button`, `_label`, `_edit`, `_box`, `_layout`.
- Three import groups (standard library, third party, project), absolute imports, no unused imports. No wildcard imports.
- Magic numbers and repeated strings are named module constants.

## Attributes and widgets

- Every attribute is declared in `__init__` of the class that owns it. No `getattr`, `hasattr`, `setattr` or `SimpleNamespace` to probe or build state: use declared attributes, `None` defaults, dictionaries and explicit methods.
- Do not reach into another widget's private members; add a public method or a signal.
- Children report up with signals; a parent calls public methods. Components never open dialogs.
- Every public class and function has a one-line docstring.
- A Qt widget that a longer-lived object keeps (the format bar's sheet, the active sheet of the editor) can be deleted under it: a removed duplicate, a `deleteLater` widget, a child of a closed window. Its Python wrapper stays but the C++ object is gone, and any call, even `disconnect`, raises `RuntimeError`. Check with `is_alive` of `helpers/lifetime.py` (on the child that is deleted, such as `sheet.body_edit`) before touching its signals or methods, and drop or replace the reference; never wrap that in `try/except RuntimeError`.
- A delayed call to something that can be destroyed (`QTimer.singleShot` with a bound method or lambda) goes through `run_after_delay(owner, delay_ms, callback)` of `helpers/lifetime.py`: the timer is a child of the owner and dies with it. No bare `QTimer.singleShot` with a callback that touches widgets.
- When an object is removed (`remove_sheet`, `compare.clear()`), the owner of the references to it (the editor's active sheet, the format bar) is switched away first, before the object is destroyed.

## Structure

```
requirements.txt
scripts/             launchers/ and setup/ (install, uninstall, shortcuts.ps1; no venv); .sh files use LF, .bat .ps1 .pyw use CRLF
src/                 source root
  main.py            entry; main() calls ensure_dependencies(), then imports the rest inside the function (no noqa); `MainWindow` is imported after the loading screen starts
  settings/          config.py + config.json (defaults of settings only)
  core/              no widgets
    models.py        PoemDocument, Line, Run, TextStyle, PoemOccurrence
    page_format.py   PAGE_SIZES_MM and the page size chosen in the settings (`chosen_page_size`, `chosen_page_mm`)
    deduplication.py grouping of identical poems for the TXT analysis (the library duplicates are core/text/duplicates.py)
    storage/         docx_files, poem_files, library_files, library_index, numbering,
                     collection_files, batch_edit, export, backup, source_scan, source_files, library_archive
    text/            transliteration, similarity, search, find_replace, rich_edit, dashes, punctuation,
                     diacritics, spelling, title_case, batch_plan, duplicates, text_diff, poem_text, indentation
    state/           json_state, ui_state, collection_sources
    workers/         QThread workers (index, duplicate, batch, dictionary, scan, export, restore, call_worker for one function); the only core/ files that import Qt
    web/             updater.py: self-update from GitHub (urllib only), REPOSITORY must be set
  helpers/           data (folders), files (names, trash, portable_path), fonts (bundled fonts), dependencies, lifetime (is_alive, run_after_delay), elapsed (humanize_duration, ElapsedClock)
  components/        widgets and behaviors used by more than one screen: icon_button, badge_button, toggle_panel, scaled_dialog, timed_progress_dialog,
                     scrollable_container, auto_scroll, auto_repeat, zoom_shortcuts, suggestion_loader, smart_search_button, progress_indicator,
                     stat_card, elided_label, scroll_edge_button (down while in the upper half, up otherwise), loading_screen (loading screen in its own process), scroll_link (two scroll bars kept together);
                     font_picker/ (font_picker_box, font_picker, font_list: one component of three files)
  ui/ui_main_window.py  main window: module bar (analysis, library, batch review) and the screens
  ui/analysis/       TXT analysis screen (ui_analysis, analysis_actions)
  ui/review/         the third workspace: the result of a batch change (ui_review)
  ui/library/        ui_library (LibraryPage) plus mixins library_<topic> (compare, batch, order, archive); collection_view, rich_text (used by editor and sheet)
    tree/            library_tree, library_model, library_delegate
    editor/          poem_editor, format_bar, find_bar, spelling_panel, compare_panel
    sheet/           poem_sheet, sheet_area, sheet_header, sheet_marks (mixin of poem_sheet), sheet_paper, sheet_text, sheet_title, spelling_menu,
                     spell_highlighter, diacritic_inputs
  ui/read/           reading mode (ui_read: ReadView covers the whole window on a SheetArea, F11 or the sidebar book button, read-only, arrows turn poems)
  ui/search/         global search panel
  ui/dialogs/        one file per dialog (batch_dialog, update_dialog, ...) and shared dialog widgets; guide/ (guide_dialog, guide_content)
  ui/                update_controller.py (update checks of the main window)
  themes/            theme, palette, stylesheet, contrast (WCAG ratio, readable_color), styles/*.qss (common, sidebar, library, sheet, search)
  icons/line/        Remix icons, names end with -line.svg; a missing one is drawn in the same style (24 grid, currentColor)
  icons/app/         app.svg and app.ico (the ico is rendered from the svg by svg2ico.py)
  fonts/             bundled Fira Sans TTF files with OFL.txt and README.txt
  dictionaries/      Hunspell ro_RO with its license README
```

A new file goes to the folder that owns its kind of code. No folder for a single unrelated file.

A component made of more than one file (a main class with files only it uses) lives in its own folder named after it, in any layer: `components/font_picker/`, `ui/library/sheet/`. A file used by several components stays in the folder above them. Folders have no `__init__.py`; imports are absolute (`from components.font_picker.font_picker_box import FontPickerBox`). Moving a file means rewriting every import of it and this tree.

## Data, settings, state

- User data lives in `Documents/Poem_Library_Manager_Data` through `get_data_dir()` (QStandardPaths), never next to the sources: `data/` (JSON state), `exports/`, `backups/`.
- `config` holds only settings the user chooses. Remembered UI state goes to `ui_state`; a feature's own records get their own `JsonState` file private to one module. No migration code.
- A batch change is a `BatchPlan` (core/text/batch_plan.py): any steps together (script, Romanian letters, dashes, commas, ellipsis, title case, fonts); the dialog, the context menu presets and collections reuse it and `SCRIPT_FINDERS`. Never write a second path for one more step. The preset "Всё сразу" (`custom`) ticks every step that can be ticked together (letters, punctuation, fonts); script and title case are radio choices and stay "Не менять". A preset is never an empty plan: the dialog's OK is disabled for it.
- Romanian letters are restored only through `SpellChecker.autocorrection` (one dictionary-valid variant, the 1993 rule î/â breaks ties); live typing, names, batch and the review pane share it.
- A failed dictionary lookup costs about a millisecond (the Hunspell affix search), a word typed without diacritics can have thousands of variants: never look a word up twice (`_dictionary_knows`), never put the variants into the cache of words (`_known` holds words of the text only), and cache the result per word (`_autocorrections`, cleared when the user adds or skips a word). The first poem with many new names is slow, the next ones are fast.
- The file name and the title of a poem share only the name without the number (`sync_file_name`, `name_part`): a rename of the name in the tree rewrites the title with `retitle_to_name`. A number is only in the file name; numbering, reset and renumbering never touch a title, and a number the user typed in a title stays.
- Bundled resources are found with `get_resource_dir(name)`. Fonts are registered once in `main.py` by `load_bundled_fonts()`; a new font goes to `fonts/` with its license.
- The default font of new poems and exports is `DEFAULT_FONT_FAMILY` (Fira Sans), never a literal name elsewhere.
- The page is the settings `page_size` (a key of `PAGE_SIZES_MM`, A4 by default) and `margin_top`, `margin_bottom`, `margin_left`, `margin_right` (centimeters). `PageDialog` (the sidebar button of the main window; margin presets in `_PRESETS`, a new preset is one more tuple there; a new size is one more entry of `PAGE_SIZES_MM`) edits them. `set_page_setup` of `docx_files.py` writes size and margins (the template of python-docx is Letter): `new_document` for every new DOCX (poem, batch, export, collection) and `margin_files.apply_margins` in place for the existing ones (only `w:pgSz` and `w:pgMar` of document.xml, backup first, nothing touched when the values already match); OK of `PageDialog` runs `MarginsWorker` over the whole library through `LibraryPage.apply_page_setup`. `BookExportDialog` has no size of its own: it passes `chosen_page_size()`. Never a second place that sets a size or a margin.
- A sheet is laid out in pages as in Word. `SheetTextEdit.set_page_layout` gives the document a page height (`pageSize`) and the root frame the page margins, so Qt itself breaks the lines between pages (the bottom margin of the frame holds `PAGE_GAP` too, so pages are `PAGE_GAP` apart); Qt resets the frame margins on `clear()` and the page size on a width change, so `clear` and `resizeEvent` of `SheetTextEdit` set them again. `blockBoundingRect` of a line pushed to the next page is stale: use `cursorRect`. `SheetPaper` (sheet_paper.py) holds the title and the text, paints one rectangle per page with tokens `paper_bg`, `paper_border`, and makes itself as tall as the pages; the first page is taller than the others by the height of the title (a first block's top margin is ignored by Qt, so the title cannot take room from the text any other way). `page_pixels()` of poem_sheet.py is the page in pixels (96 per inch); `apply_page_setup` of every sheet (editor, compare, collection view, review) follows a change. The desk scrolls the sheets, a sheet never scrolls inside.
- A blank sheet: the left sheet with no file is `show_blank()` (editable, hint in the text). The first text typed in its title or text makes `PoemSheet.file_requested` fire; `LibraryPage._create_poem_for_typing` makes the file with `LibraryTree.make_poem` in `current_folder()` (the selected folder or the root) and `PoemEditor.attach_new_file` gives it to the sheet without reloading, so the typed text and the cursor stay and the usual autosave and rename after the title follow. `close_path` and `close_document` (the first button of the editor, Ctrl+N: commit, then the blank sheet, compare closed) show a blank sheet again through `_show_blank`. A file made this way (`PoemSheet._made_by_typing`) is not kept empty: when title and text are empty again `PoemSheet.emptied` (checked by `is_unwritten`) reaches `LibraryPage._discard_unwritten_poem` through a queued connection (the sheet is still inside its own edit signal), which unlinks the file, or moves it to the trash when the file on disk still holds text, then goes through `_on_entry_deleted` and selects the folder again so the next typed poem lands there. Files made by the tree button or opened from disk are never deleted this way. The hint of the blank sheet and of an empty text names the diacritic key (`_DIACRITIC_HINT`).
- A new dependency is added to `requirements.txt`.
- Reading mode is `ui/read/ui_read.py`: `ReadView` is the second screen of the main window's `_screens` stack (it covers the sidebar too), started by `MainWindow._start_reading` with `LibraryPage.reading_list()` (the open poem is saved first; poems in the order of the tree via `LibraryModel.poem_paths`, collections left out). It is a `SheetArea` (zoom key `read_zoom`) with one `PoemSheet` filled by `show_poem` (a message poem for an empty library or an unreadable file), so pages, page size and margins are the ones of every other desk and `MainWindow` calls `ReadView.apply_page_setup` after the page dialog. J and K scroll the desk. The sheet is attached to the file (`PoemSheet.load`, then `lock_for_reading`: no typing, but `corrections_allowed` keeps the menu replacements and the ` key working, see `may_correct` in diacritic_inputs.py, which every read-only sheet without a file lacks), so a correction is saved like in the review page: `ReadView.files_changed` (emitted on leaving when a file was saved) reaches `LibraryPage.reload_after_edits_elsewhere` before the last poem opens, and `renamed` updates the list. `ReadView.start` takes the library root, so files outside it are not renamed. Leaving opens the last read poem in the library.
- Export of a collection to other formats is `core/storage/book_export/` (one module per format: pdf, idml, epub, fb2, html, txt; `export_options.py` holds `ExportOptions`, `FORMATS`, `PLACEMENTS`, the stanza helpers; `export_book.export_format` writes one format through a temporary file). The poems come from `read_collection`; `BookExportWorker` runs each format in its own spawned process (reportlab layout is pure Python), started from `LibraryOrderMixin.export_collection` (tree menu of a collection and the export button of the collection view); `BookExportDialog` chooses formats, folder, author, numbers, placement, titles, contents (none, start or end: `contents_at_end`; at the end it starts a new page). Format labels are bare names (PDF, EPUB), no notes in parentheses. A new format is one module, one `FORMATS` entry and one `_EXPORTERS` entry. Poem placement is one of `PLACEMENTS`: in PDF a spacing before the title (dropped at a page top), `KeepTogether`, or a page break; in IDML paragraph styles (`StartParagraph`, `KeepWithNext`); IDML takes its page count from the PDF layout plus a spare page and was not opened in InDesign or DesignCraft by the author of the code. A line is its own PDF paragraph (a `<br/>` paragraph that splits across pages starts one line low).

## File safety

- Write through a temporary file and `os.replace`.
- Bulk changes back up originals first. Files outside the library get a `.bak` and are never auto-renamed.
- Delete through `move_to_trash()`; PyQt's `QFile.moveToTrash` returns a tuple.
- The index reads DOCX files in a `ProcessPoolExecutor` (context `spawn`, never fork in a Qt app) with `read_entries` of `library_index`, outside `core/workers`, so a child never imports a widget. Launchers call `main()` only under `if __name__ == "__main__"`. A task is a multiple of 10 files. A loop over many DOCX files (index, batch, export of TXT poems) calls `free_parsed_documents(count)` after each file: parsed trees wait in reference cycles and their lxml memory is invisible to the garbage collector (618 poems once reached 3.5 GB). Read only a file's properties through `zipfile`, as `is_collection` does, not with `Document()`.
- Comparison runs off the GUI lock: alike keys go through `rapidfuzz` `process.cdist(workers=-1)` in blocks (progress and stop between blocks), containment through the sorted numpy index of hashed runs of 10 letters (never short pieces, which any long text contains). No `difflib`.
- Duplicate comparison is optional work: `auto_duplicates` or a button start `DuplicateWorker` (`DuplicateFinder.add_all`) after the index; one saved poem goes through `DuplicateFinder.add`; `LibraryIndex.duplicates_ready` says whether it ran, and nothing is compared while it is off. A poem that sits inside a longer file is a `Match` with a relation (contains/inside) and is never removed by a bulk delete.
- The library moves between computers as one ZIP (`library_archive`: files, folders, collection recipes with relative paths); conflicts are skipped, replaced or kept both.
- Windows paths compare ignoring case: detect a rename by comparing `.name`; a path looked up in strings (`LibraryModel.index_of`) goes through `os.path.normcase` on both sides.
- A file that travels between computers (SQLite backup, library ZIP) may come from another system: relative paths are written with `as_posix()`, and every stored path is read through `portable_path` (`helpers/files.py`). On Linux `Path` takes a Windows path for one long name, which once became the folder names of an export.
- After renames or moves call `LibraryPage.apply_moves`, so index, open sheets, tree and collection recipes follow.
- Save the open poem (`editor.commit()`) before any action that renames or rewrites files.

## Domain rules

- Poem order is the `N. ` prefix of the file name (core/storage/numbering.py). Renaming by title keeps it; a used number is only taken by shifting the others.
- Hyphen `-` joins words; the dash is the en dash `–` (`DASH` in core/text/dashes.py). The long dash `—` is always replaced by it in poem text.
- Collections are DOCX files marked by the document category; they are excluded from the index and batch changes and are rebuilt from their poems, not edited.
- A collection's look is `CollectionOptions`, stored with its recipe (`collection_sources`, library ZIP) and restored by `CollectionOptions(**options)`: a new option is a new field with a default, never a renamed one. Defaults: titles, an empty line after the title, every poem on a new page (else a gap of two lines between poems, written as space before the title, never as empty paragraphs: Word and LibreOffice drop space before at the top of a page, but keep an empty paragraph, which left a stray empty line on the page after a poem that ended at the bottom), no contents; contents go to the start or the end, and at the end they always start a new page. The list of poems is written in the `Contents` style, which `read_collection` skips.
- Duplicates compare the body letters only, across scripts; title, case, punctuation, digits and diacritics are ignored. Alike keys are compared exhaustively, so there is no candidate gate; after a change of the comparison check that the pairs found equal the old ones on a test library.
- A pair is linked in three ways: alike (`fuzz.ratio` of the keys at 0.85 and above), one inside the other (the shorter poem's 10-letter runs found in the longer, 0.75, when the lengths differ much), and `SHARES` (the lengths are alike, 0.4 of the shorter poem's runs are shared: two versions of one poem). The run coverage tracks the real shared text, the ratio does not (unrelated poems of one language already give 0.5), so versions with 60 to 80% in common are found only that way. A relation other than alike is never deleted in bulk (`delete_group`) and reads "общих фрагментов N%" on the sheet; a new relation is one constant, one `_FLIPPED` entry and one line in `compare_panel.describe`.
- Latin to Cyrillic: `ie` after a vowel is е (bătaie is бэтае, as `ia` is я, `iu` is ю). Cyrillic to Latin: where the Cyrillic spelling leaves two readings (ж as j or soft g, ы as î or â, е after a vowel as e or ie, я after к or г as ea or ia, ча/ӂа as cea/cia and gea/gia, кс as cs or x; `_is_unsure`, `_other_reading`) `_convert_cyrillic_word` takes the one the dictionary knows, the literal one otherwise. A change here is measured by the round trip Latin to Cyrillic to Latin over the dictionary (12000 words: 576 failures became 65, the rest loanwords with k, w, y). Never a list of words: only the sunt-forms are exceptions. Typing ж for ӂ is common in sources, so ninje/jerul must come out as ninge/gerul.
- Title case (`core/text/title_case.py`, `title_case` step of `BatchPlan`, the Aa button of the format bar): ALL CAPITALS or a capital first letter with small letters after it, for the title and the name part of the file name; the number of the file stays. The button changes the title and saves with the rename.
- Spelling: a part after a hyphen that begins with n or m and a consonant is checked with the î it lost (a-ncercat, s-a-ncins). The words the user added are `personal_words.json` in the data folder; the library ZIP carries them (`words` of its manifest) and an import adds them.
- Romanian text uses comma letters ș ț, `â` and `sunt`. Cyrillic keeps ӂ and ж distinct.
- Spell checking is Latin only.

## Styling and icons

- No per-widget stylesheets or hardcoded theme colors: give an `objectName`, style it in `themes/styles/<component>.qss` with `$tokens` from `palette.py`; both themes have the same keys.
- Icon buttons are `IconButton`; icons are loaded with `load_icon`. Remove icons nothing uses.
- Custom painting reads `theme_manager.tokens`.
- Blocks that join (a header on a sheet) set all four border radii in QSS explicitly and share one border line.

## Speed

- CPU-bound work never runs as pure Python in a `QThread` (it holds the GIL and freezes the window): use processes, or native libraries that release the GIL (`rapidfuzz`, `numpy`) with all cores. Slow standard-library pieces are replaced by pip modules; `rapidfuzz` and `numpy` are in `requirements.txt`.
- After loading millions of objects that live forever (the dictionary) call `gc.freeze()`, with `gc.disable()` while loading: a full collection of them stalls the window.
- A batch change reads and writes every file once: `edit_file` returns the written poem, `BatchWorker.changed` carries `(old path, new path, poem)`, and the page indexes those poems by their old paths (`index.set_poem`) before `apply_moves`, which ends with the one `apply_index`; no `read_poem` of a file the worker just wrote, and no `tree.refresh` when no file was renamed. What is left is the DOCX read and write of each file (about 45 ms).
- A long task shows its running time: `ProgressIndicator` owns an `ElapsedClock` (starts with the first `set_busy`/`set_progress`, runs through the phases, stops at `set_message`/`finish`); a `QProgressDialog` uses `clock.show_in(dialog.setLabelText, title)` and `clock.stop()` after `exec()` (a hidden dialog stays a child, so its clock would keep ticking). Durations are written by `humanize_duration`, never by hand. Work on the GUI thread (archive ZIP) cannot tick.
- A progress dialog is a `TimedProgressDialog` (fixed width, cannot be stretched, shows the time, stops its clock after `exec`); never a bare `QProgressDialog`.
- Open a long poem (4000 words, 700+ errors) and its duplicate on the desk: each must take well under a second on the GUI thread.
- Test speed and stalls on a library of at least 600 poems made from copies, Cyrillic variants, typos and injected misspellings, offscreen, with a 10 ms timer measuring the worst gap of the GUI thread.

## Qt practices

- Long work runs in a `QThread` worker with signals; workers are stopped or waited for on close. A restart of background work never `wait()`s on the GUI thread (a worker may sit in one long step): `requestInterruption()`, disconnect its signals, keep it until `finished`. Requests that come together (export, folder change, focus) are merged by a short timer into one index build.
- Sheets are proxy widgets in a graphics view: build popups without a parent, use window shortcuts, check Esc conflicts. `SheetArea.remove_sheet` destroys the sheet (`deleteLater`), so every holder of it is rebound first (`PoemEditor._activate`, `FormatBar.set_sheet`).
- A syntax highlighter emits `textChanged`; detect edits by comparing content.
- A popup that opens from a button or box (font picker) toggles: the first click opens, the second closes. The popup's `mousePressEvent` sets `WA_NoMouseReplay` when the press is over its anchor, so the closing click is not replayed to the anchor and does not reopen it. A popup is never shown in the same event-loop turn it was built (it is closed at once): open it through `run_after_delay` (`_OPEN_DELAY_MS` of `FontPickerBox`). Panels with a button use `TogglePanel`.
- `ScrollableContainer` filters the wheel of its children but leaves the widgets of other windows alone (a combo box list is a popup window and scrolls itself). Its size hint adds the frame of the scroll area (`frameWidth`, 1 px per side even with `NoFrame` under QSS); without it the bar crops the bottom of its buttons.
- Loading text into a `QTextEdit` whose signals have listeners that read the whole document (`PoemSheet._on_body_changed`, the highlighter's cursor slot) blocks its signals (`QSignalBlocker`) and reads once afterwards: a poem of 4000 words once froze the window for 9 s, 3400 full reads at 4 ms each.
- The context menu of a poem input (text and title) is built by `spelling_menu`: the forms of a selected letter (a: ă â, i: î â, s: ș, t: ț, ж: ӂ, `letter_replacements`), else the corrections of the misspelled word, then the editing actions. A menu of a sheet has no parent.
- DOCX written by the app (`save_document`) carries the proofing language: ro-RO for Latin text (the python-docx template says en-US, so Word underlined every Romanian word), `noProof` for Cyrillic. A stanza paragraph is `keep_together`. Reading ignores both.
- A typed straight quote becomes a typographic one in `SheetTextEdit._type_quote` (`typographic_quote`, settings `live_quotes` and `quote_style`; the styles are `QUOTE_STYLES` in core/text/punctuation.py: auto = „…” for Latin and «…» for Cyrillic, guillemets, low, curly; a new style is one more entry there): opening at the start of a line and after a space, dash or bracket, else closing; not while text is selected.
- The status bar under a desk (`SheetArea`): state, selected lines (empty lines count, as in Sublime Text; the tooltip gives the non-empty ones), proofing language (`PROOFING` in poem_text.py: ro-RO for Latin; ro-Cyrl-MD for Cyrillic, unchecked and `noProof` in DOCX, not ru-RU; the sheet detects it in `refresh_errors`), error badge, duplicates badge (`add_status_widget`), zoom. A badge of a sheet goes there, not into a toolbar.
- A trash button of a duplicate asks first; a right click on it deletes without asking (the file still goes to the system trash).
- After a deletion in the tree the row above the deleted ones is selected (the row below when the first row went); its poem opens when the open poem was deleted (`LibraryTree.deletion_finished`).
- The library tree uses its own model, not `QFileSystemModel`. Poems are counted in that model from the tree on disk, not from the index (which may still be building): `LibraryModel._count_poems` stores the count on every folder (`poem_count_of`, drawn muted at the right of the row by `LibraryDelegate`) and emits `poem_count_changed` for the total label above the tree. Collections (`_is_collection_path`, as for the icon) are not poems and are not counted.
- Middle button: plain press is `AutoScroller` (tree and sheet desks, vertical only); Shift + middle button pans the sheet desk in `_SheetView`, as in Blender. A new mouse gesture is handled in the view or an event filter before proxy widgets see it.
- A dialog whose content scales (the guide) resizes with it, never beyond 90% of the screen, and stays on the screen.
- Misspellings of a sheet come from `PoemSheet.misspellings()`; red `errorBadge` (status bar of the left desk, sheet header of copies, tree row of the open file) and `SpellingPanel` (F7) use them. The misspelled words of the whole library are found once, in the index read (`IndexEntry.words`, `check_spelling`, `LibraryIndex.error_counts`): the index worker looks up every word once, words the user added or skipped (`is_accepted`) are applied when the counts are made. The tree shows a badge on every file with errors; its click opens the file and the pane.
- Ctrl+F searches the open poem, Ctrl+Shift+F the whole library, Ctrl+H replaces. Ctrl+F and Ctrl+H are two modes of the one `FindBar`; never a second search field for a sheet. Smart search is one setting and one button (`SmartSearchButton`), matched through `core/text/search.py` (`find_smart_matches` for one text); it highlights whole words, and replacing is always exact. A word is searched in both spellings of `search_forms` (î as a, as â, and as i); `fold_text` stays for duplicates.
- Places of a sheet (find, spelling) live in `sheet_marks.py`: `find_spans`, `misspellings`, `current_span`, `select_span`, `replace_span`. Extra selections of `body_edit` are set only there (`mark_found`, `highlight_error`), or one mark erases the other.
- Panels and their buttons (search, find and replace, spelling pane, compare, guide) use `TogglePanel.toggle_panel`: the same button or hotkey opens and closes. A new panel gets it, not its own show/hide code.
- Tab in a poem without a selection types a tab; with a selection it indents its lines, never replaces the text; Shift+Tab outdents the line or the selected lines (`core/text/indentation.py`).
- Slow dictionary work never blocks a menu or a pane: show `quick_suggestions` at once and add `dictionary_suggestions` through `SuggestionLoader`.
- What the editor fixes while typing is one button, the wand of the format bar, with a menu: `TypingDialog` (a new fix is one more line of `OPTIONS` there plus its setting in config.json, never another toolbar button) and the batch change of the open poem (`FormatBar.batch_requested` → `PoemEditor.batch_requested` → `LibraryBatchMixin.run_batch_on_file`: the same `BatchDialog` with the preset `custom` as the tree menu, then the same review). It is enabled for poems of the library only (`_update_batch_action`, on `aboutToShow`): a file opened from outside has no backup folder and is never renamed. The punctuation button stays: it works on the selection and is undone with Ctrl+Z, the batch change rewrites the file.
- A dialog with fixed content takes `setFixedSize(self.sizeHint())` after its layout is built. A dialog with scaling text (guide, update notes) is a `ScaledTextDialog` (`components/scaled_dialog.py`): stored zoom, Ctrl +/−/0, size through `fit_scaled_dialog`.
- Packages are installed one way only, directly with the Python of the system: `ensure_dependencies()` at start, and install scripts call the same function. No venv.
- SQLite files of the TXT backup use `.db` (`.sqlite3` and `.sqlite` still open).
- Updates: `core/web/updater.py` (never overwrite a git working copy), run through `UpdateController`; no new dependency for it.
- A new hotkey or view feature is described in `ui/dialogs/guide_content.py`.
- The loading screen is a separate process (`components/loading_screen.py`, `LoadingScreen`: `spawn` context, imports only PyQt6 and the standard library, talks through a `Pipe`), so its arc keeps turning while this process imports and builds the window; an overlay inside the window cannot do that, any stall of the GUI thread stops it and the arc jumps. `main()` starts it hidden right after `theme_manager.apply()` (the window color of the theme and the accent are its arguments) and before importing `MainWindow`, so the process is ready when the window appears. `MainWindow(loading)` shows itself at the start of `__init__` (geometry restored before `show()`, window opacity 0 until the first paint, `repaint()`, `processEvents()`, opacity 1) and at once calls `loading.cover(self.geometry())`: the window with its own frame and the spinner over its client area appear together. The pages are built without any `processEvents`; `_is_loading` blocks closing and `resizeEvent` while pages do not exist yet; at the end `repaint()`, `processEvents()` and `loading.finish()`, so the pages are painted before the screen goes away. The screen quits on `finish()` and when the main process dies (the pipe closes). Anything slow at start goes into the `MainWindow` constructor or the imports after the loading screen has started, never before it.
- Two scroll bars that must stay equal (the desks of the review) are joined by `ScrollLink`, never by two plain `valueChanged.connect(setValue)`: when the follower has a shorter range it clamps the value and its echo would pull the bar being dragged back, and both desks jerk. The bar the user moves leads; the echo is ignored.
- The result of a batch change is the third workspace (`ui/review/ui_review.py`, `ReviewPage`, page index 2 of the main window, reached through `LibraryPage.batch_finished` with a `BatchReview`): the list of changed files (`FileChange` from `edit_file`, filtered by name, text, formatting) and two `SheetArea`s side by side with the poem before (read-only, read from the backup copy only when the file is selected) and after (a normal editable `PoemSheet` that saves like the editor). The two areas share zoom (`SheetArea.zoom_changed`) and both scroll bars (`SheetArea.scroll_bars`), so Shift+MMB pan, Ctrl+MMB zoom, the wheel and Ctrl+wheel on either desk move both: two desks that belong together are always linked this way. Changes are marked by `core/text/text_diff.py` (by line, then by word) through `PoemSheet.show_changed_spans`, recomputed 300 ms after every edit; The current change is the one under the cursor of the poem on the right: it is stronger and underlined on both sides (`diff_*_current` tokens), the counter says "Изменение N из M", Ctrl+N / Ctrl+P (and two arrow buttons) move the cursor to the next / previous change, Ctrl+R puts the old text back in place of it. J / K step through the files (a bare letter fires only where nothing is typed, the editable text keeps it), Ctrl+J / Ctrl+K work inside the text too. "Open in library" is `LibraryPage.open_and_reveal`: the poem opens, its folders expand and its row scrolls to the middle of the tree (the tree reveal comes first, so the folders open even when the poem does not open; then again through `run_after_delay` once the page has its size). Leaving the workspace commits the poem and, when files were edited, `LibraryPage.reload_after_edits_elsewhere` reads the tree, the open files and the index again. When nothing changed a message box is enough.

## Delivery and verification

- Files use CRLF. Never ship `__pycache__` or `.pyc`.
- Deliver changed files in their folder structure and list files to delete.
- Verify before delivering: pyflakes, an offscreen run exercising the changed behaviour (for a crash: first reproduce it on the old code, then show it gone), a look at both themes, every icon and `$token` exists. Say what could not be tested (for example Windows-only behaviour). Offscreen test scripts that start the index need an `if __name__ == "__main__"` guard (processes are spawned), and a right click on a button in a sheet needs a real right press first before the context menu event reaches the proxy widget.
- If a request is ambiguous and a wrong guess is costly, ask first.

- Zoom of the left desk and of the compare desk of the library is linked (`SheetArea.link_zoom`, also used by the review page); their scrolling is not, because the compare desk holds several duplicates one under another.
- An empty sheet has no icon or message in its body: the title shows its short placeholder and the empty text a hint drawn by `SheetTextEdit.set_hint` at the first line (the placeholder of Qt ignores the page margins and would overlap the title). The blank sheet of the library says that the file is made by typing. Reading mode shows an empty library or an unreadable file as a poem with that message as the title or the text.

- The ` key cycles the forms of a letter and ends at the plain letter (a: ă â a; i: î â i, â only inside a word; s ș s; t ț t; ж ӂ ж). `next_diacritic_variant` takes the `origin` letter, and `DiacriticCycle` (diacritic_inputs.py, one per input, reset by any other key) remembers it, because â and î are one sound and belong to both a and i: without the origin î → â → would go on as a. A new letter or form is one entry of `_VARIANTS` (and of the guide).
