"""Ensure cache pressure cannot turn a changed source into a silent hit."""
import os
import sys
from enum import IntEnum

import pytest

from differential import freeze, reference
from robot.errors import DataError
import robotframework_rust_parser as rf


def write(path, name, count=1):
    data = ("*** Test Cases ***\n" + name + "\n" + "    No Operation\n" * count).encode()
    path.write_bytes(data)
    os.utime(path, ns=(1700000000000000000,)*2)
    return len(data)


def kinds(events):
    return [(e.kind, e.path.name) for e in events]


@pytest.mark.parametrize("value, error", [
    (-1, ValueError), (sys.maxsize+1, ValueError), (False, TypeError),
    (True, TypeError), ("1024", TypeError), (2.0, TypeError),
])
def test_budget_validation(value, error):
    with pytest.raises(error):
        rf.ProjectIndex(max_cache_bytes=value)
    index = rf.ProjectIndex(max_cache_bytes=10)
    with pytest.raises(error):
        index.max_cache_bytes = value
    assert index.max_cache_bytes == 10


@pytest.mark.parametrize("threads", [1, 4])
def test_retention_and_immediate_resize(tmp_path, threads):
    paths = [tmp_path / f"{i}.robot" for i in range(4)]
    for p in paths:
        size = write(p, p.stem)
    graph = {p: [paths[-1], paths[-1]] for p in paths[:-1]}
    index = rf.ProjectIndex(threads=threads)
    assert index.max_cache_bytes is None
    saved = list(index.update(paths, dependencies=graph))
    assert index.stored_bytes == 4 * size
    index.max_cache_bytes = 2 * size
    assert (index.stored_bytes, index.cached_bytes, index.evicted_files) == (2*size, 4*size, 2)
    assert kinds(index.update(paths, dependencies=graph)) == [
        ("invalidated", "1.robot"), ("invalidated", "2.robot")]
    # Same length and timestamp for a resident and an evicted input.
    write(paths[0], "A")
    write(paths[1], "B")
    write(paths[2], "Longer")
    changed = list(index.update(paths, dependencies=graph))
    assert kinds(changed) == [("modified", "0.robot"), ("invalidated", "1.robot"),
                              ("modified", "2.robot")]
    assert saved[1].model.sections[0].body[0].name == "1"
    for event in changed:
        assert freeze(event.model) == freeze(reference.get_model(event.path))
    index.max_cache_bytes = None
    assert index.evicted_files == 2
    assert len(list(index.update(paths, dependencies=graph))) == 2
    assert not list(index.update(paths, dependencies=graph))
    assert index.stored_bytes == index.cached_bytes and index.evicted_files == 0


def test_zero_budget_reparse_removals_and_frozen_read(tmp_path):
    class Cap(IntEnum):
        ZERO = 0
    a, b, empty = [tmp_path / name for name in ("a.robot", "b.robot", "empty.robot")]
    write(a, "α")
    write(b, "旧")
    empty.write_bytes(b"")
    index = rf.ProjectIndex(max_cache_bytes=Cap.ZERO)
    stream = index.update([a, b, empty])
    assert next(stream).path == a
    write(b, "新")
    assert next(stream).model.sections[0].body[0].name == "旧"
    assert len(list(stream)) == 1
    assert (len(index), index.evicted_files, index.stored_bytes) == (3, 2, 0)
    events = list(index.update([empty, b]))
    assert kinds(events) == [("removed", a.name), ("invalidated", b.name)]
    assert freeze(events[1].model) == freeze(reference.get_model(b))
    index.clear()
    assert index.evicted_files == index.cached_bytes == len(index) == index.max_cache_bytes == 0
    assert kinds(index.update([b])) == [("added", b.name)]


def test_dependency_too_large_and_cyclic_invalidation(tmp_path):
    a, b, c = [tmp_path / f"{name}.robot" for name in "abc"]
    size = write(a, "a")
    write(b, "b")
    write(c, "c", 12)
    index = rf.ProjectIndex(max_cache_bytes=2*size)
    graph = {a: [b], b: [a, c], c: [b]}
    list(index.update([a, b, c], dependencies=graph))
    assert index.stored_bytes == 2*size and index.evicted_files == 1
    assert kinds(index.update([c, a, b], dependencies=graph)) == [
        ("invalidated", p.name) for p in (c, a, b)]


def test_compression_exact_limit_and_transactional_rollback(tmp_path):
    a, b = tmp_path / "a.robot", tmp_path / "b.robot"
    size = write(a, "compressed", 500)
    index = rf.ProjectIndex()
    list(index.update([a]))
    cost = index.stored_bytes
    assert 0 < cost < size
    index.max_cache_bytes = cost
    assert not list(index.update([a]))
    write(b, "other")
    pending = index.update([b])
    assert next(pending).kind == "removed"
    with pytest.raises(RuntimeError):
        index.max_cache_bytes = 0
    pending.close()
    assert (index.stored_bytes, index.max_cache_bytes, index.evicted_files) == (cost, cost, 0)
    for corrupt in (False, True):
        bad = tmp_path / "bad.robot"
        if corrupt:
            bad.write_bytes(b"\xff")
        with pytest.raises(DataError):
            list(index.update([b, bad]))
        assert not list(index.update([a]))
        assert index.stored_bytes == cost
    index.max_cache_bytes = cost - 1
    assert index.stored_bytes == 0 and index.evicted_files == 1
    assert kinds(index.update([a])) == [("invalidated", a.name)]
