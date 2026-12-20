"""Explicit, file-level invalidation for tools that retain their own derived results."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from io import BytesIO
from operator import index
from pathlib import Path
from threading import Lock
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

    Each update reads all paths and compares exact bytes. Only an exhausted
    update commits the new snapshot. The index never stores any RF models.
    Provide a complete dependency mapping when consumers need invalidation.
    """

    def __init__(self, *, threads: int = 1, data_only: bool = False,
                 curdir: str | None = None, lang: str | None = None):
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
        self._committed = _native.SourceIndex()
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._committed)

    @property
    def cached_bytes(self) -> int:
        """Source bytes in the committed snapshot, excluding paths and metadata."""
        return self._committed.cached_bytes

    @property
    def stored_bytes(self) -> int:
        """Encoded source payload bytes, excluding paths, graph and allocator overhead."""
        return self._committed.stored_bytes

    def clear(self) -> None:
        """Drop the committed snapshot. The next update will report all inputs."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("an update is already active")
        try:
            self._committed = _native.SourceIndex()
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
            try:
                pending, removed, changes = self._committed.refresh(
                    files, edges, forced, self._threads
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
            for path in removed:
                yield FileChange("removed", Path(path), None)
            # One byte per input avoids a Python tuple, integer and string for
            # every newly indexed file. A clean refresh returns an empty buffer.
            kinds = (None, "added", "modified", "invalidated")
            for i, code in enumerate(changes):
                if code:
                    path = files[i]
                    yield FileChange(kinds[code], path, self._model(path, pending.content(i)))
            self._committed = pending
        finally:
            self._lock.release()
