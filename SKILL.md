---
name: poem-library-rules
description: Coding rules and structure of PoemLibraryManager, PyQt6 poem library app (core/, ui/, themes/, PoemLibrary_Data). Use for any code, file or review task in that project.
---

# PoemLibraryManager coding rules

## Clean code

- No over-engineering. Add only what the task needs: no speculative classes, layers, options or state.
- No duplication. Before writing, search for code doing the same thing by nature (storage, text rules, styling, threading) and reuse or extend it; extract shared logic once.
- `core/` holds logic, storage and text rules; widgets only display and wire signals.
- A file near 500 lines or a class mixing concerns is split: shell class plus mixins `<screen>_<topic>.py` (see ui/library/).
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

## Structure

```
requirements.txt
src/                 source root
  main.py            entry; ensure_dependencies() runs before third-party imports
  settings/          config.py + config.json (defaults of settings only)
  core/              no widgets
    models.py        PoemDocument, Line, Run, TextStyle, PoemOccurrence
    storage/         docx_files, poem_files, library_files, library_index, numbering,
                     collection_files, batch_edit, export, backup, source_files
    text/            transliteration, similarity, search, find_replace, rich_edit,
                     dashes, diacritics, spelling, poem_text
    state/           json_state, ui_state, collection_sources
    workers/         QThread workers
  helpers/           data (folders), files (names, trash), fonts (bundled fonts), dependencies
  components/        widgets used by more than one screen (icon_button, auto_scroll, ...)
  ui/analysis/       TXT analysis screen
  ui/library/        tree, editor, sheets, compare, batch, order, collection view
  ui/search/         global search panel
  ui/dialogs/        one file per dialog, plus guide_content and shared dialog widgets
  themes/            theme, palette, stylesheet, styles/*.qss
  icons/line/        Remix icons, names end with -line.svg
  fonts/             bundled Fira Sans TTF files with OFL.txt and README.txt
  dictionaries/      Hunspell ro_RO with its license README
```

A new file goes to the folder that owns its kind of code. No folder for a single unrelated file.

## Data, settings, state

- User data lives in `Documents/PoemLibrary_Data` through `get_data_dir()` (QStandardPaths), never next to the sources: `data/` (JSON state), `Exports/`, `backups/`.
- `config` holds only settings the user chooses. Remembered UI state goes to `ui_state`; a feature's own records get their own `JsonState` file private to one module. No migration code.
- Bundled resources are found with `get_resource_dir(name)`. Fonts are registered once in `main.py` by `load_bundled_fonts()`; a new font goes to `fonts/` with its license.
- The default font of new poems and exports is `DEFAULT_FONT_FAMILY` (Fira Sans), never a literal name elsewhere.
- A new dependency is added to `requirements.txt`.

## File safety

- Write through a temporary file and `os.replace`.
- Bulk changes back up originals first. Files outside the library get a `.bak` and are never auto-renamed.
- Delete through `move_to_trash()`; PyQt's `QFile.moveToTrash` returns a tuple.
- A loop over many DOCX files calls `free_parsed_documents(count)` after each file: parsed trees wait in reference cycles and their lxml memory is invisible to the garbage collector (618 poems once reached 3.5 GB). Read only a file's properties through `zipfile`, as `is_collection` does, not with `Document()`.
- Windows paths compare ignoring case: detect a rename by comparing `.name`.
- After renames or moves call `LibraryPage.apply_moves`, so index, open sheets, tree and collection recipes follow.
- Save the open poem (`editor.commit()`) before any action that renames or rewrites files.

## Domain rules

- Poem order is the `N. ` prefix of the file name (core/storage/numbering.py). Renaming by title keeps it; a used number is only taken by shifting the others.
- Hyphen `-` joins words; the dash is the en dash `–` (`DASH` in core/text/dashes.py). The long dash `—` is always replaced by it in poem text.
- Collections are DOCX files marked by the document category; they are excluded from the index and batch changes and are rebuilt from their poems, not edited.
- Duplicates compare the body letters only, across scripts; title, case, punctuation, digits and diacritics are ignored. The candidate gate in core/text/duplicates.py (short pieces, low share) must never be stricter than `MINIMUM_SIMILARITY`: measure recall with mutated copies before changing either.
- Romanian text uses comma letters ș ț, `â` and `sunt`. Cyrillic keeps ӂ and ж distinct.
- Spell checking is Latin only.

## Styling and icons

- No per-widget stylesheets or hardcoded theme colors: give an `objectName`, style it in `themes/styles/<component>.qss` with `$tokens` from `palette.py`; both themes have the same keys.
- Icon buttons are `IconButton`; icons are loaded with `load_icon`. Remove icons nothing uses.
- Custom painting reads `theme_manager.tokens`.
- Blocks that join (a header on a sheet) set all four border radii in QSS explicitly and share one border line.

## Qt practices

- Long work runs in a `QThread` worker with signals; workers are stopped or waited for on close.
- Sheets are proxy widgets in a graphics view: build popups without a parent, use window shortcuts, check Esc conflicts.
- A syntax highlighter emits `textChanged`; detect edits by comparing content.
- The library tree uses its own model, not `QFileSystemModel`.
- Middle button: plain press is `AutoScroller` (tree and sheet desks, vertical only); Shift + middle button pans the sheet desk in `_SheetView`, as in Blender. A new mouse gesture is handled in the view or an event filter before proxy widgets see it.
- A dialog whose content scales (the guide) resizes with it, never beyond 90% of the screen, and stays on the screen.
- A new hotkey or view feature is described in `ui/dialogs/guide_content.py`.

## Delivery and verification

- Files use CRLF. Never ship `__pycache__` or `.pyc`.
- Deliver changed files in their folder structure and list files to delete.
- Verify before delivering: pyflakes, an offscreen run exercising the changed behaviour, a look at both themes, every icon and `$token` exists. Say what could not be tested (for example Windows-only behaviour).
- If a request is ambiguous and a wrong guess is costly, ask first.
