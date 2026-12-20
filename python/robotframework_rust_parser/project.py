"""Explicit, file-level invalidation for tools that retain their own derived results."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from io import BytesIO
from operator import index
from pathlib import Path
from sys import maxsize
from threading import Lock
from time import perf_counter_ns as _clock
from typing import Literal, NamedTuple

from robot.errors import DataError
from robot.parsing.lexer.lexer import InitFileContext, ResourceFileContext, SuiteFileContext
from robot.parsing.model import File
from robot.utils import get_error_message

from . import _native

SourcePath = str | Path


class FileChange(NamedTuple):
    kind: Literal["added", "modified", "invalidated", "removed"]
    path: Path
    model: File | None


def _absolute(value: SourcePath) -> Path:
    path = value if isinstance(value, Path) else Path(value)
    return path if path.is_absolute() else path.absolute()


def _budget(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError("max_cache_bytes must be an integer or None")
    value = index(value)
    if not 0 <= value <= maxsize:
        raise ValueError("max_cache_bytes must be between zero and sys.maxsize")
    return value


def _paths(values):
    if isinstance(values, (str, bytes, Path)):
        raise TypeError("expected an iterable of file paths")
    return [_absolute(value) for value in values]


def _links(paths, dependencies, invalidated):
    if not dependencies and not invalidated:
        return [], []
    positions = {str(path): i for i, path in enumerate(paths)}

    def locate(path):
        try:
            return positions[str(path)]
        except KeyError:
            raise ValueError(f"Path outside manifest: {path}") from None

    edges = [[] for _ in paths] if dependencies else []
    for source, imports in (dependencies or {}).items():
        user = locate(_absolute(source))
        edges[user].extend(locate(p) for p in _paths(imports))
    return edges, [locate(p) for p in _paths(invalidated)]


class ProjectIndex:
    """Compare complete file manifests and yield ordered FileChange records.

    Each update reads all paths and compares retained bytes exactly. Missing
    payloads force a reparse. Only an exhausted update commits a snapshot.
    The index never stores any RF models.
    Provide a complete dependency mapping when consumers need invalidation.
    """

    def __init__(self, *, threads: int = 1, data_only: bool = False,
                 curdir: str | None = None, lang: str | None = None,
                 max_cache_bytes: int | None = None,
                 cache_policy: Literal["size", "cost"] = "size",
                 staging_dir: SourcePath | None = None):
        self._threads = index(threads)
        if self._threads <= 0:
            raise ValueError("threads must be positive")
        if not isinstance(data_only, bool):
            raise TypeError("data_only must be a bool")
        if any(v is not None and not isinstance(v, str) for v in (lang, curdir)):
            raise TypeError("lang and curdir must be strings or None")
        self._data_only = data_only
        self._lang = lang
        self._curdir = curdir
        self._max_cache_bytes = _budget(max_cache_bytes)
        if cache_policy not in ("size", "cost"):
            raise ValueError("cache_policy must be 'size' or 'cost'")
        self._cache_policy = cache_policy
        self._staging_dir = None if staging_dir is None else _absolute(staging_dir)
        self._committed = _native.SourceIndex(cache_policy == "cost")
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._committed)

    @property
    def cached_bytes(self) -> int:
        """Total original length of all manifest members, including evicted inputs."""
        return self._committed.cached_bytes

    @property
    def stored_bytes(self) -> int:
        """Encoded source payload bytes, excluding paths, graph and allocator overhead."""
        return self._committed.stored_bytes

    @property
    def evicted_files(self) -> int:
        """Count of current files whose source payload is no longer resident."""
        return self._committed.evicted_files

    @property
    def cache_policy(self) -> str:
        """Prefer small payloads or measured rebuild time per encoded byte."""
        return self._cache_policy

    @property
    def staging_dir(self) -> Path | None:
        """Explicit scratch directory for bounded scans, or None for memory only."""
        return self._staging_dir

    @property
    def staged_bytes(self) -> int:
        """Encoded bytes written to scratch in the last committed update."""
        return self._committed.staged_bytes

    @property
    def rebuild_ns(self) -> tuple[int, ...]:
        """Latest model times in committed manifest order, empty in size mode."""
        return tuple(self._committed.rebuild_ns)

    @property
    def max_cache_bytes(self) -> int | None:
        """Committed payload limit, excluding metadata, in-flight updates and models."""
        return self._max_cache_bytes

    @max_cache_bytes.setter
    def max_cache_bytes(self, value: int | None) -> None:
        limit = _budget(value)
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("an update is already active")
        try:
            if limit is not None:
                self._committed.trim(limit)
            self._max_cache_bytes = limit
        finally:
            self._lock.release()

    def clear(self) -> None:
        """Drop the committed snapshot. The next update will report all inputs."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("an update is already active")
        try:
            self._committed = _native.SourceIndex(self._cache_policy == "cost")
        finally:
            self._lock.release()

    def _model(self, path, raw):
        from . import _Lexer, _language_config, _scan

        if path.name.lower() == "__init__.robot":
            context = InitFileContext
        elif path.suffix.lower() == ".resource":
            context = ResourceFileContext
        else:
            context = SuiteFileContext
        lexer = _Lexer(context(lang=_language_config(self._lang)), self._data_only)
        # Decode the bytes we compared. Reopening a live file could parse a
        # different version. RF owns normalization and decoding diagnostics.
        text = lexer._read(BytesIO(raw))
        batch = _scan(text, self._data_only, True)
        return lexer.build(path, self._curdir, batch, path)

    def update(self, paths: Iterable[SourcePath], *,
               dependencies: Mapping[SourcePath, Iterable[SourcePath]] | None = None,
               invalidated: Iterable[SourcePath] = ()) -> Iterator[FileChange]:
        """Yield removals in old order followed by other changes in new order.

        Missing entries in the new manifest are removals. A listed file that
        cannot be opened aborts the update. Consume to exhaustion before
        publishing a new derived index. Close a partially consumed iterator.
        """
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("an update is already active")
        try:
            files = _paths(paths)
            edges, forced = _links(files, dependencies, invalidated)
            limit = self._max_cache_bytes
            staging = ((self._staging_dir, limit)
                       if self._staging_dir is not None and limit is not None else None)
            try:
                pending, removed, changes = self._committed.refresh(
                    files, edges, forced, self._threads, staging
                )
            except _native.ReadFailure as failure:
                i, reason = failure.args
                # Match the CPython open diagnostic including the path and OS
                # spelling. A concurrent repair must not turn failure into success.
                try:
                    with open(str(files[i]), "rb"):
                        pass
                except (OSError, ValueError):
                    raise DataError(get_error_message()) from None
                raise DataError(f"Reading '{files[i]}' failed: {reason}") from failure
            del edges, forced
            try:
                for path in removed:
                    yield FileChange("removed", Path(path), None)
                kinds = (None, "added", "modified", "invalidated")
                timed = self._cache_policy == "cost"
                for i, code in enumerate(changes):
                    if code:
                        path = files[i]
                        if timed:
                            # No scratch I/O or consumer time in model cost.
                            raw = pending.content(i)
                            start = _clock()
                            model = self._model(path, raw)
                            elapsed = _clock() - start
                            del raw
                            pending.record(i, elapsed)
                            yield FileChange(kinds[code], path, model)
                            del model
                        else:
                            yield FileChange(kinds[code], path, self._model(path, pending.content(i)))
                if limit is not None:
                    pending.finish(limit)
            except BaseException:
                # Includes GeneratorExit. A retained traceback must not hold
                # the pending transaction's scratch handle open.
                pending.discard()
                raise
            self._committed = pending
        finally:
            self._lock.release()
