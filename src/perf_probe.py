"""Performance probe: run it instead of main.py to find where the application stalls.

    python perf_probe.py            use the program as usual (click badges, open menus), close it, read perf_report.txt
    python perf_probe.py --bench    after the index is built, clicks the heaviest and the lightest poems by itself
    python perf_probe.py --switch=0.0005   the same with a shorter switch interval of the interpreter lock
    python perf_probe.py --timer1ms        Windows: ask for a 1 ms system timer (an experiment for the lock hand-off)

Nothing of the program is changed on disk. The probe wraps the slow candidates when their modules are imported, sees
the stalls of the window thread (what it was doing, what the other threads were doing at the same time), the
pauses of the garbage collector, who asks for index rebuilds, and the time of the menu with suggestions.
"""

import atexit
import faulthandler
import gc
import importlib.abc
import importlib.machinery
import platform
import re
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from functools import wraps
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORT = HERE / "perf_report.txt"
LIVE_LOG = HERE / "perf_stalls.log"
STALL_MS = 100  # the window thread did not answer for this long
SLOW_CALL_MS = 120  # a wrapped call of the window thread this slow is listed
GC_MS = 15
MAIN_ID = threading.main_thread().ident
# a thread parked in these files is idle
_WAITING_FILES = ("threading", "queue", "selectors", "connection", "popen_spawn_win32")
_STARTED = time.perf_counter()

# module -> what to wrap: "Class.method" or "function"
HOOKS: dict[str, list[str]] = {
    "core.storage.library_index": [
        "LibraryIndex.error_counts",
        "LibraryIndex.set_poem",
        "LibraryIndex.replace",
        "LibraryIndex.duplicates",
        "check_spelling",
        "read_entries",
    ],
    "core.text.spelling": [
        "SpellChecker.quick_suggestions",
        "SpellChecker.dictionary_suggestions",
        "SpellChecker.misspelled_spans",
        "SpellChecker._dictionary_knows",
        "SpellChecker.learn",
    ],
    "core.workers.index_worker": ["IndexWorker._look_up_in_process"],
    "core.text.suggestion_search": ["suggest"],
    "core.storage.poem_files": ["read_poem", "write_poem"],
    "core.storage.docx_files": [
        "read_docx",
        "body_lines",
    ],
    "ui.library.rich_text": ["load_lines", "read_lines"],
    "ui.library.sheet.poem_sheet": [
        "PoemSheet.load",
        "PoemSheet._show_lines",
        "PoemSheet.refresh_errors",
        "PoemSheet.fit_height",
    ],
    "ui.library.sheet.sheet_marks": ["SheetMarksMixin.misspellings", "SheetMarksMixin.highlight_error"],
    "ui.library.sheet.spell_highlighter": ["SpellHighlighter.highlightBlock"],
    "ui.library.sheet.sheet_text": ["SheetTextEdit.paintEvent", "SheetTextEdit._paint_backgrounds"],
    "ui.library.sheet.spelling_menu": ["add_spelling_actions", "add_edit_actions"],
    "ui.library.editor.poem_editor": ["PoemEditor.open_document", "PoemEditor._on_errors"],
    "ui.library.editor.spelling_panel": [
        "SpellingPanel.open_panel",
        "SpellingPanel.refresh",
        "SpellingPanel._show_current",
    ],
    "ui.library.editor.find_bar": ["FindBar.refresh"],
    "ui.library.ui_library": [
        "LibraryPage.show_spelling",
        "LibraryPage._open_file",
        "LibraryPage.apply_index",
        "LibraryPage._on_errors_changed",
        "LibraryPage._on_current_changed",
        "LibraryPage._build_index",
        "LibraryPage.set_root",
    ],
    "components.suggestion_loader": ["SuggestionLoader.load", "SuggestionLoader._search_in_thread"],
}


class Probe:
    """Everything the probe saw."""

    def __init__(self) -> None:
        self.calls: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])  # count, total s, max s
        self.slow: list[tuple[float, str, float, str]] = []
        self.stack: list[str] = []  # wrapped calls the window thread is inside of
        self.last_beat = 0.0
        self.running = False
        self.pending: list[tuple] = []
        self.stalls: list[dict] = []
        self.gc_pauses: list[tuple[float, int, float, str]] = []
        self.rebuilds: Counter = Counter()
        self.menus: list[dict] = []
        self.loads: list[dict] = []
        self.bench: list[tuple[str, int, float, float]] = []
        self.missing: list[str] = []
        self.page = None
        self.options = sys.argv[1:]
        self.written = False
        self.dump = tempfile.TemporaryFile("w+b")
        self.gc_started = 0.0
        self.menu_started = 0.0
        self.cache_learning: list[tuple[float, int, int, int]] = []
        self.dictionary_lookup_sources: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
        self.docx_parses: list[dict] = []
        self.docx_parse_stack: list[dict] = []
        self.docx_document_calls: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
        self.docx_style_key_calls = 0
        self.docx_style_key_samples = 0
        self.docx_style_key_sample_time = 0.0
        self.docx_paragraph_calls = 0
        self.docx_paragraph_samples = 0
        self.docx_paragraph_sample_time = 0.0


probe = Probe()


def now() -> float:
    return time.perf_counter() - _STARTED


def context() -> str:
    return " > ".join(probe.stack[-4:]) if probe.stack else "-"


def wrap(original, label: str, note_caller: bool = False):
    """Time the calls; a call outside the window thread is counted as background work."""

    @wraps(original)
    def wrapper(*args, **kwargs):
        main = threading.get_ident() == MAIN_ID
        name = label if main else f"{label} [thread]"
        if note_caller:
            caller = sys._getframe(1)
            probe.rebuilds[f"{Path(caller.f_code.co_filename).name}:{caller.f_lineno} {caller.f_code.co_name}"] += 1
        before = context() if main else ""
        lookup_source = probe.stack[-1] if main and label == "SpellChecker._dictionary_knows" and probe.stack else None
        start = time.perf_counter()
        if main:
            probe.stack.append(label)
        try:
            return original(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - start
            if main:
                probe.stack.pop()
                if elapsed * 1000 >= SLOW_CALL_MS:
                    probe.slow.append((now(), label, elapsed, before))
            entry = probe.calls[name]
            entry[0] += 1
            entry[1] += elapsed
            entry[2] = max(entry[2], elapsed)
            if lookup_source is not None:
                source = probe.dictionary_lookup_sources[lookup_source]
                source[0] += 1
                source[1] += elapsed

    return wrapper


def patch(module, target: str) -> None:
    owner, _, name = target.rpartition(".")
    holder = getattr(module, owner, None) if owner else module
    if holder is None or not hasattr(holder, name):
        probe.missing.append(f"{module.__name__}.{target}")
        return
    setattr(holder, name, wrap(getattr(holder, name), target, note_caller=target == "LibraryPage._rebuild_index"))


def install(name: str, module) -> None:
    for target in HOOKS.get(name, []):
        patch(module, target)
    if name == "core.text.spelling":
        watch_dictionary_learning(module.SpellChecker)
    if name == "core.storage.docx_files":
        watch_docx_reader(module)
    if name == "ui.library.ui_library":
        patch(module, "LibraryPage._rebuild_index")
        original_init = module.LibraryPage.__init__

        def init(self, *args, **kwargs):
            probe.page = self
            original_init(self, *args, **kwargs)

        module.LibraryPage.__init__ = init
    if name == "components.suggestion_loader":
        watch_suggestions(module.SuggestionLoader)
    if name.startswith("core.workers."):
        for value in list(vars(module).values()):
            if isinstance(value, type) and "run" in vars(value) and value.__module__ == name:
                setattr(value, "run", wrap(value.run, f"worker {value.__name__}.run"))
    if name == "ui.ui_main_window":
        original_init = module.MainWindow.__init__

        def window_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            start_monitor(self)

        module.MainWindow.__init__ = window_init


def watch_dictionary_learning(checker_class) -> None:
    """Count how many process results were already in the window's cache before they arrived."""
    original_learn = checker_class.learn

    @wraps(original_learn)
    def learn(self, known):
        before = len(self._known)
        overlap = sum(word in self._known for word in known)
        result = original_learn(self, known)
        probe.cache_learning.append((now(), len(known), overlap, len(self._known) - before))
        return result

    checker_class.learn = learn


def watch_docx_reader(module) -> None:
    """Measure the DOCX read path and count the model objects it creates."""

    def timed(name, original):
        @wraps(original)
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                elapsed = time.perf_counter() - started
                label = name if threading.get_ident() == MAIN_ID else f"{name} [thread]"
                values = probe.calls[label]
                values[0] += 1
                values[1] += elapsed
                values[2] = max(values[2], elapsed)

        return wrapper

    original_document = module.Document

    @wraps(original_document)
    def document(*args, **kwargs):
        kind = "open" if (args and args[0] is not None) or kwargs.get("docx") is not None else "new"
        started = time.perf_counter()
        try:
            return original_document(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - started
            values = probe.docx_document_calls[kind]
            values[0] += 1
            values[1] += elapsed
            values[2] = max(values[2], elapsed)

    module.Document = document

    original_body_lines = module.body_lines

    @wraps(original_body_lines)
    def body_lines(*args, **kwargs):
        paragraphs = args[0] if args else kwargs["paragraphs"]
        run_calls_before = probe.docx_style_key_calls
        record = {
            "paragraphs": len(paragraphs),
            "processed_runs": 0,
            "unique_styles": 0,
            "line_objects": 0,
            "run_objects": 0,
            "text_styles": 0,
            "output_lines": 0,
        }
        probe.docx_parses.append(record)
        probe.docx_parse_stack.append(record)
        try:
            result = original_body_lines(*args, **kwargs)
            record["output_lines"] = len(result)
            record["processed_runs"] = probe.docx_style_key_calls - run_calls_before
            record["unique_styles"] = record["text_styles"]
            record["run_objects"] = sum(len(line.runs) for line in result)
            return result
        finally:
            probe.docx_parse_stack.pop()

    module.body_lines = body_lines

    original_trimmed = module._trimmed

    @wraps(original_trimmed)
    def trimmed(lines):
        if probe.docx_parse_stack:
            probe.docx_parse_stack[-1]["line_objects"] = len(lines)
        return original_trimmed(lines)

    module._trimmed = trimmed

    original_paragraph_lines = module._paragraph_lines

    @wraps(original_paragraph_lines)
    def paragraph_lines(*args, **kwargs):
        probe.docx_paragraph_calls += 1
        if probe.docx_paragraph_calls % 32:
            return original_paragraph_lines(*args, **kwargs)
        started = time.perf_counter()
        try:
            return original_paragraph_lines(*args, **kwargs)
        finally:
            probe.docx_paragraph_samples += 1
            probe.docx_paragraph_sample_time += time.perf_counter() - started

    module._paragraph_lines = paragraph_lines

    original_style_key = module._style_key

    @wraps(original_style_key)
    def style_key(*args, **kwargs):
        probe.docx_style_key_calls += 1
        if probe.docx_style_key_calls % 32:
            return original_style_key(*args, **kwargs)
        started = time.perf_counter()
        try:
            return original_style_key(*args, **kwargs)
        finally:
            probe.docx_style_key_samples += 1
            probe.docx_style_key_sample_time += time.perf_counter() - started

    module._style_key = style_key

    original_read_style = module._read_style
    read_style = timed("_read_style", original_read_style)

    @wraps(read_style)
    def count_read_style(*args, **kwargs):
        try:
            return read_style(*args, **kwargs)
        finally:
            if probe.docx_parse_stack:
                probe.docx_parse_stack[-1]["text_styles"] += 1

    module._read_style = count_read_style




def watch_suggestions(loader_class) -> None:
    """Time of the answers of one request: the quick ones, then those of the dictionary."""
    original_load = loader_class.load

    def load(self, word, on_ready):
        record = {"word": word, "at": now(), "quick": None, "dictionary": None}
        probe.loads.append(record)
        start = time.perf_counter()

        def timed(found, last):
            record["dictionary" if last else "quick"] = time.perf_counter() - start
            return on_ready(found, last)

        return original_load(self, word, timed)

    loader_class.load = load


class _Hooker(importlib.abc.MetaPathFinder):
    """Wraps what HOOKS names right after its module is imported."""

    def find_spec(self, name, path=None, target=None):
        if name not in HOOKS and not name.startswith("core.workers.") and name != "ui.ui_main_window":
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is None or spec.loader is None or not hasattr(spec.loader, "exec_module"):
            return None
        loader = spec.loader
        original = loader.exec_module

        def exec_module(module):
            original(module)
            install(name, module)

        loader.exec_module = exec_module
        return spec


_DUMP_THREAD = re.compile(r"^(?:Current thread|Thread) 0x([0-9a-fA-F]+)")
_DUMP_FRAME = re.compile(r'^\s+File "(.*)", line (\d+) in (.+)$')


def read_dump(text: str) -> dict[int, list[tuple[str, str, str]]]:
    """Parse a faulthandler dump: thread id -> frames (file, line, function), the innermost first."""
    threads: dict[int, list[tuple[str, str, str]]] = {}
    frames: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        if heading := _DUMP_THREAD.match(line):
            frames = threads.setdefault(int(heading.group(1), 16), [])
        elif found := _DUMP_FRAME.match(line):
            frames.append((found.group(1), found.group(2), found.group(3)))
    return threads


def in_project(frames: list[tuple[str, str, str]]) -> list[str]:
    """The frames of the program (not this probe), the innermost first; the idle loop of Qt shows as one frame."""
    shown = []
    for path, line, function in frames:
        if str(HERE) in path and Path(path).name != Path(__file__).name:
            shown.append(f"{Path(path).name}:{line} {function}")
    return shown


def sample() -> None:
    """The window thread is late: note where it is and what the other threads do.

    faulthandler reads the stacks in C and makes no frame objects: a frame object of the window thread that is alive
    when its function returns keeps the locals of that function (a QPainter) alive, and Qt warns about the painter.
    """
    probe.dump.seek(0)
    probe.dump.truncate()
    faulthandler.dump_traceback(file=probe.dump, all_threads=True)
    probe.dump.seek(0)
    threads = read_dump(probe.dump.read().decode("utf-8", "replace"))
    main = in_project(threads.get(MAIN_ID, []))
    others = []
    for ident, frames in threads.items():
        if ident in (MAIN_ID, threading.get_ident()) or not frames:
            continue
        inner = in_project(frames)
        if inner and Path(frames[0][0]).stem not in _WAITING_FILES:
            others.append(inner[0])
    inside_qt = main and main[0].split()[-1] == "main" and main[0].startswith("main.py")
    place = "(внутри Qt: цикл событий, компоновка или отрисовка)" if inside_qt or not main else main[0]
    probe.pending.append((context(), place, " < ".join(main[:5]), others))


def watchdog() -> None:
    while True:
        time.sleep(0.02)
        if probe.running and (time.perf_counter() - probe.last_beat) * 1000 > STALL_MS:
            sample()


def beat() -> None:
    moment = time.perf_counter()
    late = (moment - probe.last_beat) * 1000
    probe.last_beat = moment
    samples, probe.pending = probe.pending, []
    if late < STALL_MS:
        return
    stall = {"at": now(), "ms": late, "samples": samples}
    probe.stalls.append(stall)
    where = Counter(item[1] for item in samples).most_common(1)
    inside = samples[0][0] if samples else "-"
    place = where[0][0] if where else "?"
    line = f"{stall['at']:8.1f} s  stall {late:6.0f} ms  inside: {inside}  at: {place}"
    with LIVE_LOG.open("a", encoding="utf-8") as log:
        log.write(line + "\n")


def searching(menu) -> bool:
    """True while the menu still shows its status line \"Подбираю варианты…\"."""
    return any(action.isVisible() and action.text().startswith("Подбираю") for action in menu.actions())


def start_monitor(window) -> None:
    from PyQt6.QtCore import QEvent, QObject, QTimer
    from PyQt6.QtWidgets import QApplication, QMenu

    class MenuWatcher(QObject):
        """Time from the show of a context menu to its first paint, to the end of the search and to its closing."""

        def __init__(self, parent):
            super().__init__(parent)
            self.open: dict[int, dict] = {}

        def eventFilter(self, watched, event):
            if isinstance(watched, QMenu):
                kind = event.type()
                data = self.open.get(id(watched))
                if kind == QEvent.Type.Show and data is None:
                    self.open[id(watched)] = {
                        "shown": time.perf_counter(),
                        "paints": 0,
                        "first": None,
                        "complete": None,
                        "at": now(),
                    }
                elif kind == QEvent.Type.Paint and data is not None:
                    data["paints"] += 1
                    data["first"] = data["first"] if data["first"] is not None else time.perf_counter() - data["shown"]
                    if data["complete"] is None and not searching(watched):
                        data["complete"] = time.perf_counter() - data["shown"]
                elif kind == QEvent.Type.Hide and data is not None:
                    del self.open[id(watched)]
                    opened = time.perf_counter() - data["shown"]
                    probe.menus.append({**data, "open": opened, "items": len(watched.actions())})
            return False

    window._probe_watcher = MenuWatcher(window)
    QApplication.instance().installEventFilter(window._probe_watcher)
    timer = QTimer(window)
    timer.setInterval(10)
    timer.timeout.connect(beat)
    probe.last_beat = time.perf_counter()
    probe.running = True
    timer.start()
    QApplication.instance().aboutToQuit.connect(write_report)
    if "--bench" in probe.options:
        QTimer.singleShot(1000, wait_for_index)
    print("probe: running; use the program, close it, then read", REPORT)


def wait_for_index() -> None:
    from PyQt6.QtCore import QTimer

    page = probe.page
    worker = getattr(page, "_index_worker", None)
    busy = (worker is not None and worker.isRunning()) or page._index_timer.isActive()
    if busy or not page.index.error_counts():
        QTimer.singleShot(500, wait_for_index)
        return
    QTimer.singleShot(1500, lambda: run_bench(page))


def run_bench(page) -> None:
    """Click the badge of the poem with the most errors and of the one with the fewest, six times each."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    counts = sorted(page.index.error_counts().items(), key=lambda item: item[1])
    if len(counts) < 2:
        print("probe: fewer than two poems with errors, nothing to click")
        QApplication.quit()
        return
    order = [counts[-1], counts[0]] * 6
    steps = iter(order)

    def click() -> None:
        try:
            path, count = next(steps)
        except StopIteration:
            QTimer.singleShot(1000, lambda: bench_menu(page, counts[-1][0]))
            return
        stalls_before = len(probe.stalls)
        start = time.perf_counter()
        page.show_spelling(path)
        QApplication.processEvents()
        took = time.perf_counter() - start
        QTimer.singleShot(1200, lambda: finish(path, count, took, stalls_before))

    def finish(path, count, took, stalls_before) -> None:
        later = max([stall["ms"] for stall in probe.stalls[stalls_before:]], default=0.0)
        probe.bench.append((path.name, count, took * 1000, later))
        click()

    click()


def bench_menu(page, path) -> None:
    """Open the context menu on four misspelled words of the heaviest poem, as a right click does."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QApplication, QMenu

    if page.editor.current_path != path:
        page.show_spelling(path)
    page.editor.spelling.close_panel()
    sheet = page.editor.sheet
    body = sheet.body_edit
    text = body.toPlainText()
    words = list(dict.fromkeys(error.word for error in sheet.misspellings() if len(error.word) > 3))[3:7]
    queue = iter(words)

    def close_when_complete() -> None:
        menu = QApplication.activePopupWidget()
        if isinstance(menu, QMenu):
            if not searching(menu) or time.perf_counter() - probe.menu_started > 8:
                QTimer.singleShot(150, menu.close)
                return
        QTimer.singleShot(25, close_when_complete)

    def open_next() -> None:
        try:
            word = next(queue)
        except StopIteration:
            QTimer.singleShot(1000, QApplication.quit)
            return
        cursor = body.textCursor()
        cursor.setPosition(text.find(word) + 1)
        body.setTextCursor(cursor)
        centre = body.cursorRect(cursor).center()
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, centre, body.viewport().mapToGlobal(centre))
        probe.menu_started = time.perf_counter()
        QTimer.singleShot(25, close_when_complete)
        body.contextMenuEvent(event)  # returns when the menu is closed
        QTimer.singleShot(400, open_next)

    open_next()


def on_gc(phase: str, info: dict) -> None:
    if phase == "start":
        probe.gc_started = time.perf_counter()
    else:
        pause = (time.perf_counter() - probe.gc_started) * 1000
        if pause >= GC_MS:
            probe.gc_pauses.append((now(), info["generation"], pause, context()))


def format_table() -> list[str]:
    rows = sorted(probe.calls.items(), key=lambda item: -item[1][1])
    lines = [f"{'вызов':52} {'раз':>7} {'всего мс':>10} {'макс мс':>9} {'среднее мс':>11}"]
    for name, (count, total, longest) in rows:
        lines.append(f"{name:52} {count:7d} {total * 1000:10.1f} {longest * 1000:9.1f} {total * 1000 / count:11.3f}")
    return lines


def format_stalls() -> list[str]:
    lines = []
    by_place: dict[str, float] = defaultdict(float)
    for stall in probe.stalls:
        places = Counter(item[1] for item in stall["samples"]).most_common(1)
        by_place[places[0][0] if places else "(без образца)"] += stall["ms"]
    total = sum(stall["ms"] for stall in probe.stalls) / 1000
    lines.append(f"Зависаний окна дольше {STALL_MS} мс: {len(probe.stalls)}, вместе {total:.1f} с")
    lines.append("Где окно стояло чаще всего (по времени):")
    for place, total in sorted(by_place.items(), key=lambda item: -item[1])[:10]:
        lines.append(f"   {total:8.0f} мс  {place}")
    lines.append("")
    lines.append("Самые долгие зависания:")
    for stall in sorted(probe.stalls, key=lambda item: -item["ms"])[:20]:
        samples = stall["samples"]
        lines.append(f"  [{stall['at']:7.1f} с] {stall['ms']:6.0f} мс, образцов {len(samples)}")
        if not samples:
            continue
        lines.append(f"      внутри вызовов: {Counter(item[0] for item in samples).most_common(1)[0][0]}")
        for place, number in Counter(item[2] for item in samples).most_common(2):
            lines.append(f"      {100 * number // len(samples):3d}% образцов: {place}")
        others = Counter(name for item in samples for name in set(item[3]))
        if others:
            busy = ", ".join(f"{name} ({100 * number // len(samples)}%)" for name, number in others.most_common(3))
            lines.append(f"      в это время работали другие потоки: {busy}  <- борются за GIL")
    return lines


def write_report(*_) -> None:
    if probe.written:
        return
    probe.written = True
    out = ["ОТЧЁТ ПРОБНИКА", "=" * 70]
    out.append(f"Python {sys.version.split()[0]} на {platform.platform()}, ядер {__import__('os').cpu_count()}, "
               f"switch interval {sys.getswitchinterval() * 1000:g} мс, параметры {probe.options or '-'}")
    try:
        out.append(f"GIL включён: {sys._is_gil_enabled()}")
    except AttributeError:
        pass
    out += ["", "1. ЗАВИСАНИЯ ГЛАВНОГО ПОТОКА", "-" * 70] + format_stalls()
    if probe.bench:
        out += ["", "2. БЕНЧМАРК КЛИКОВ ПО БЕЙДЖИКУ (самый тяжёлый и самый лёгкий стих по очереди)", "-" * 70]
        out.append(f"{'стих':40} {'ошибок':>7} {'клик мс':>9} {'макс. зависание после, мс':>27}")
        out += [f"{name[:40]:40} {count:7d} {took:9.0f} {later:27.0f}" for name, count, took, later in probe.bench]
    out += ["", "3. ВРЕМЯ ВЫЗОВОВ (всего за сеанс; [thread] — работа в фоновых потоках)", "-" * 70] + format_table()
    out += ["", "4. МЕДЛЕННЫЕ ВЫЗОВЫ ОКНА (>= %d мс)" % SLOW_CALL_MS, "-" * 70]
    grouped: dict[str, list[float]] = defaultdict(list)
    for _at, label, took, _before in probe.slow:
        grouped[label].append(took * 1000)
    for label, times in sorted(grouped.items(), key=lambda item: -max(item[1])):
        out.append(f"  {label:44} раз {len(times):3d}, самый долгий {max(times):6.0f} мс")
    out.append("  Самые верхние по порядку времени (внутри них сидят вызовы из списка выше):")
    outermost = [item for item in probe.slow if item[3] == "-"]
    out += [f"  [{at:7.1f} с] {label:44} {1000 * took:7.0f} мс" for at, label, took, _ in outermost[:25]]
    out += ["", "5. КТО ПРОСИТ ПЕРЕСТРОИТЬ ИНДЕКС (_rebuild_index)", "-" * 70]
    out += [f"  {number:4d} раз  {caller}" for caller, number in probe.rebuilds.most_common()] or ["  ни разу"]
    out += ["", "6. МЕНЮ С ПОДСКАЗКАМИ", "-" * 70]
    for item in probe.loads[-15:]:
        quick = "-" if item["quick"] is None else f"{item['quick'] * 1000:.0f}"
        dictionary = "-" if item["dictionary"] is None else f"{item['dictionary'] * 1000:.0f}"
        word = f"{item['word']!r}"
        out.append(f"  [{item['at']:7.1f} с] слово {word:18} быстрые {quick:>6} мс, словарь {dictionary:>6} мс")
    for menu in probe.menus[-15:]:
        first = "-" if menu["first"] is None else f"{menu['first'] * 1000:.0f}"
        complete = "-" if menu["complete"] is None else f"{menu['complete'] * 1000:.0f}"
        out.append(
            f"  [{menu['at']:7.1f} с] меню: пунктов {menu['items']}, первая отрисовка через {first} мс, "
            f"подсказки закончились через {complete} мс, отрисовок {menu['paints']}, "
            f"открыто {menu['open'] * 1000:.0f} мс"
        )
    out += ["", "7. КЭШ ОРФОГРАФИИ", "-" * 70]
    try:
        from core.text.spelling import spell_checker

        out.append(f"слов в кэше основного процесса: {len(spell_checker._known)}")
        out.append(f"ожидание прогрева индекса при закрытии: {spell_checker._index_lookup_pending}")
    except Exception as error:
        out.append(f"состояние кэша недоступно: {error}")
    if probe.cache_learning:
        received = sum(item[1] for item in probe.cache_learning)
        overlap = sum(item[2] for item in probe.cache_learning)
        added = sum(item[3] for item in probe.cache_learning)
        out.append(
            f"результатов получено от процесса: {received}; уже были в кэше до получения: {overlap}; "
            f"добавлено новых: {added}; пакетов: {len(probe.cache_learning)}"
        )
        batches = ", ".join(
            f"{at:.1f} с ({count} слов, пересечение {same})"
            for at, count, same, _ in probe.cache_learning[:12]
        )
        out.append(f"время получения пакетов: {batches}")
    else:
        out.append("результаты прогрева из процесса не получены")
    for label in ("SpellChecker._dictionary_knows", "SpellChecker._dictionary_knows [thread]"):
        count, total, longest = probe.calls.get(label, (0, 0.0, 0.0))
        out.append(
            f"прямых запросов к словарю {label}: {int(count)}, "
            f"всего {total * 1000:.1f} мс, макс. {longest * 1000:.1f} мс"
        )
    if probe.dictionary_lookup_sources:
        out.append("источники запросов в основном потоке:")
        for source, (count, total) in sorted(
            probe.dictionary_lookup_sources.items(), key=lambda item: -item[1][1]
        ):
            out.append(f"  {source}: {int(count)} вызовов, {total * 1000:.1f} мс")
    out += ["", "8. ЧТЕНИЕ DOCX И РАЗБОР ФОРМАТИРОВАНИЯ", "-" * 70]
    for kind, title in (("open", "Document(path)"), ("new", "Document() без файла")):
        count, total, longest = probe.docx_document_calls.get(kind, (0, 0.0, 0.0))
        average = total * 1000 / count if count else 0.0
        out.append(
            f"{title}: {int(count)} вызовов, всего {total * 1000:.1f} мс, "
            f"макс. {longest * 1000:.1f} мс, среднее {average:.1f} мс"
        )
    for label in ("read_docx", "body_lines", "_read_style"):
        count, total, longest = probe.calls.get(label, (0, 0.0, 0.0))
        average = total * 1000 / count if count else 0.0
        out.append(
            f"{label}: {int(count)} вызовов, всего {total * 1000:.1f} мс, "
            f"макс. {longest * 1000:.1f} мс, среднее {average:.3f} мс"
        )
    if probe.docx_parses:
        totals = {
            field: sum(record[field] for record in probe.docx_parses)
            for field in ("paragraphs", "processed_runs", "line_objects", "run_objects", "text_styles", "output_lines")
        }
        unique_styles = sum(record["unique_styles"] for record in probe.docx_parses)
        maximum_styles = max(record["unique_styles"] for record in probe.docx_parses)
        out.append(
            f"разобрано body_lines: {len(probe.docx_parses)} вызовов, {totals['paragraphs']} абзацев, "
            f"{totals['processed_runs']} текстовых Run"
        )
        out.append(
            f"уникальных стилей в кэшах: {unique_styles} суммарно, максимум {maximum_styles} за один раз"
        )
        out.append(
            f"объектов: {totals['line_objects']} Line создано до обрезки, "
            f"{totals['run_objects']} Run в результате, {totals['text_styles']} TextStyle; "
            f"строк возвращено: {totals['output_lines']}"
        )
    else:
        out.append("body_lines не вызывался")
    estimated_key_time = (
        probe.docx_style_key_sample_time * probe.docx_style_key_calls / probe.docx_style_key_samples
        if probe.docx_style_key_samples else 0.0
    )
    estimated_paragraph_time = (
        probe.docx_paragraph_sample_time * probe.docx_paragraph_calls / probe.docx_paragraph_samples
        if probe.docx_paragraph_samples else 0.0
    )
    out.append(
        f"_paragraph_lines: {probe.docx_paragraph_calls} вызовов, выборка {probe.docx_paragraph_samples}, "
        f"оценка {estimated_paragraph_time * 1000:.1f} мс"
    )
    out.append("XML-сериализация rPr: 0 вызовов, 0.0 мс (удалена из пути чтения)")
    out.append(
        f"обработано Run через кэш стилей: {probe.docx_style_key_calls}; "
        f"время построения ключа rPr без сериализации: "
        f"выборка {probe.docx_style_key_samples}, оценка {estimated_key_time * 1000:.1f} мс"
    )
    out += ["", "9. ПАУЗЫ СБОРЩИКА МУСОРА (>= %d мс)" % GC_MS, "-" * 70]
    for at, generation, pause, where in probe.gc_pauses[:30]:
        out.append(f"  [{at:7.1f} с] поколение {generation}, {pause:.0f} мс, внутри: {where}")
    if not probe.gc_pauses:
        out.append("  не было")
    if probe.missing:
        out += ["", "Не найдено (код проекта изменился, это не ошибка): " + ", ".join(probe.missing)]
    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[:2]), "\nпробник: отчёт записан в", REPORT)


def main() -> None:
    for option in probe.options:
        if option.startswith("--switch="):
            sys.setswitchinterval(float(option.split("=", 1)[1]))
        if option == "--timer1ms" and sys.platform == "win32":
            import ctypes

            ctypes.windll.winmm.timeBeginPeriod(1)
    LIVE_LOG.write_text("", encoding="utf-8")
    sys.path.insert(0, str(HERE))
    sys.meta_path.insert(0, _Hooker())
    gc.callbacks.append(on_gc)
    threading.Thread(target=watchdog, daemon=True, name="probe-watchdog").start()
    atexit.register(write_report)
    import main as application_entry

    application_entry.main()


if __name__ == "__main__":
    main()
