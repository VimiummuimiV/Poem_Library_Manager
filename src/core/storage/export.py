"""Parallel export of one copy of every found poem to DOCX."""
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

from core.models import PoemDocument, PoemOccurrence
from core.storage.docx_files import free_parsed_documents
from core.storage.poem_files import POEM_SUFFIX, write_poem
from core.text.poem_text import file_stem
from helpers.files import safe_filename, unique_path

_FILES_PER_TASK = 10


def _write_batch(items: list[tuple[Path, PoemDocument]]) -> tuple[int, list[str]]:
    """Write a batch of DOCX files in a child process."""
    exported = 0
    errors = []
    for count, (path, poem) in enumerate(items, 1):
        try:
            write_poem(path, poem)
            exported += 1
        except Exception as error:
            errors.append(f"{path}: {error}")
        # DOCX trees stay in lxml cycles; free them every few files (same as index/batch).
        free_parsed_documents(count)
    # Partial last batch never reaches a multiple of the collect interval by itself.
    free_parsed_documents(0)
    return exported, errors


def export_unique_poems(
    groups: list[list[PoemOccurrence]],
    target: Path,
    progress=None,
    interrupted=None,
) -> tuple[int, list[str]]:
    """Write the first copy of every group below target using multiple processes."""
    target.mkdir(parents=True, exist_ok=True)
    source_folders: dict[tuple[str, Path], Path] = {}
    jobs = []
    errors = []
    for group in groups:
        occurrence = group[0]
        key = (occurrence.language, occurrence.path)
        try:
            if key not in source_folders:
                folder = unique_path(
                    target / occurrence.language, safe_filename(occurrence.path.stem, "Без названия")
                )
                folder.mkdir(parents=True)
                source_folders[key] = folder
            stem = file_stem(occurrence.heading, occurrence.text)
            destination = unique_path(source_folders[key], stem, POEM_SUFFIX)
            jobs.append((destination, PoemDocument.from_occurrence(occurrence)))
        except Exception as error:
            errors.append(f"{occurrence.path}: {error}")

    batches = [jobs[start:start + _FILES_PER_TASK] for start in range(0, len(jobs), _FILES_PER_TASK)]
    exported = 0
    if not batches:
        return exported, errors

    workers = max(1, min(os.cpu_count() or 1, len(batches)))
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        futures = {pool.submit(_write_batch, batch): len(batch) for batch in batches}
        completed = 0
        for future in as_completed(futures):
            if interrupted is not None and interrupted():
                for pending in futures:
                    pending.cancel()
                return exported, errors + ["Экспорт прерван."]
            batch_exported, batch_errors = future.result()
            exported += batch_exported
            errors.extend(batch_errors)
            completed += futures[future]
            if progress is not None:
                progress(min(completed, len(jobs)), len(jobs))
    return exported, errors
