"""Child processes for the heavy work, which would otherwise share the interpreter lock with the window."""

import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context


def spawn_pool(task_count: int) -> ProcessPoolExecutor:
    """A pool with a process per task, at most one per core; "spawn" because forking a Qt application is unsafe."""
    workers = max(1, min(os.cpu_count() or 1, task_count))
    return ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"))


def spawn_single(initializer: Callable[..., None], initargs: tuple) -> ProcessPoolExecutor:
    """One process that lives on and calls the initializer once, so it keeps what that loaded (a dictionary)."""
    return ProcessPoolExecutor(
        max_workers=1, mp_context=get_context("spawn"), initializer=initializer, initargs=initargs
    )


def in_chunks(items: list, size: int) -> list[list]:
    """Split the items into lists of at most size, one per task."""
    return [items[start : start + size] for start in range(0, len(items), size)]
