from contextlib import closing
from pathlib import Path

import pytest

from differential import freeze, reference
from robot.errors import DataError
import robotframework_rust_parser as parser


def write(path, text):
    path.write_bytes(text.encode("utf8"))
    return path


def suite(name):
    return f"*** Test Cases ***\n{name}\n    Log    中文 🦀\n"


def events(index, paths, **kwargs):
    return [(event.kind, event.path.name) for event in index.update(paths, **kwargs)]


@pytest.mark.parametrize("threads", [1, 4])
def test_same_length_same_time_and_model_ownership(tmp_path, threads):
    import os
    a = write(tmp_path / "测试.robot", suite("A"))
    b = write(tmp_path / "b.robot", suite("B"))
    idx = parser.ProjectIndex(threads=threads)
    first = list(idx.update([a, b]))
    assert [(c.kind, c.path) for c in first] == [("added", a), ("added", b)]
    assert len(idx) == 2 and idx.cached_bytes == a.stat().st_size + b.stat().st_size
    first[0].model.sections.clear()
    assert not list(idx.update([b, a]))
    stamp = a.stat()
    write(a, suite("C"))
    os.utime(a, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert stamp.st_size == a.stat().st_size and stamp.st_mtime_ns == a.stat().st_mtime_ns
    changed, = idx.update([b, a])
    assert changed.kind == "modified" and changed.path == a
    assert freeze(changed.model) == freeze(reference.get_model(a))
    assert not first[0].model.sections
    # A same-content new name stands for remove + add, without moving a fixture.
    c = write(tmp_path / "new.robot", suite("B"))
    removed, added = idx.update([c, a])
    assert (removed.kind, removed.path, removed.model) == ("removed", b, None)
    assert added.kind == "added" and added.path == c and added.model.source == c
    assert events(idx, []) == [("removed", c.name), ("removed", a.name)]
    assert len(idx) == 0 and idx.cached_bytes == 0


def test_close_and_failed_iterator_do_not_commit(tmp_path):
    a = write(tmp_path / "a.robot", suite("A"))
    b = write(tmp_path / "b.robot", suite("B"))
    index = parser.ProjectIndex(threads=3)
    with closing(index.update([a, b])) as pending:
        first = next(pending)
        assert len(index) == 0
        with pytest.raises(RuntimeError):
            list(index.update([b]))
        with pytest.raises(RuntimeError):
            index.clear()
    assert first.model.source == a
    assert len(index) == 0
    assert len(list(index.update([a, b]))) == 2
    write(a, suite("C"))
    b.write_bytes(b"\xff")
    pending = index.update([a, b])
    assert next(pending).path == a
    with pytest.raises(DataError) as failure:
        next(pending)
    with pytest.raises(DataError) as upstream:
        reference.get_model(b)
    assert str(failure.value) == str(upstream.value)
    write(b, suite("B"))
    assert events(index, [a, b]) == [("modified", "a.robot")]
    assert events(index, [a, b]) == []
    index.clear()
    assert len(index) == index.cached_bytes == 0


@pytest.mark.parametrize("threads", [1, 4])
def test_unreadable_input_keeps_last_snapshot(tmp_path, threads):
    index = parser.ProjectIndex(threads=threads)
    a = write(tmp_path / "a.robot", suite("A"))
    assert len(list(index.update([a]))) == 1
    missing = tmp_path / "missing.robot"
    for problem in (missing, tmp_path, tmp_path / "nul\x00.robot"):
        with pytest.raises(DataError) as failure:
            list(index.update([a, problem, tmp_path / "other.robot"]))
        with pytest.raises(DataError) as upstream:
            reference.get_model(problem)
        assert str(failure.value) == str(upstream.value)
        assert events(index, [a]) == []


def test_dependency_graph_cycles_and_removed_edge(tmp_path):
    a, b, c, d = [write(tmp_path / (n + ".robot"), suite(n)) for n in "abcd"]
    graph = {a: [b, b], b: [c], c: [b]}
    idx = parser.ProjectIndex(threads=2)
    assert len(list(idx.update([a, b, c, d], dependencies=graph))) == 4
    assert events(idx, [d, b, c, a], dependencies={a: [b], b: [c], c: [b]}) == []
    write(c, suite("C"))
    assert events(idx, [d, b, c, a], dependencies=graph) == [
        ("invalidated", b.name), ("modified", c.name), ("invalidated", a.name)
    ]
    assert events(idx, [a, d, b], dependencies={a: [b]}) == [
        ("removed", c.name), ("invalidated", a.name), ("invalidated", b.name)
    ]
    assert events(idx, [d, a, b], dependencies={a: [b]}, invalidated=[b]) == [
        ("invalidated", a.name), ("invalidated", b.name)
    ]


@pytest.mark.parametrize("threads", [1, 4])
@pytest.mark.parametrize("simple", [False, True])
def test_roles_bom_language_and_curdir(tmp_path, threads, simple):
    idx = parser.ProjectIndex(data_only=simple, curdir="/tmp/示例", lang="fi", threads=threads)
    paths = [
        write(tmp_path / "main.robot", "\ufeff*** Testit ***\r\nNimi\r\n    Log    ${CURDIR}\r\n"),
        write(tmp_path / "x.RESOURCE", "*** Test Cases ***\nBad\n    No Operation\n"),
        write(tmp_path / "__INIT__.robot", "*** Settings ***\nSuite Setup    Log    hi\n"),
        write(tmp_path / "empty.robot", ""),
    ]
    functions = (reference.get_model, reference.get_resource_model, reference.get_init_model,
                 reference.get_model)
    changes = list(idx.update(map(str, paths)))
    for event, path, getter in zip(changes, paths, functions, strict=True):
        assert event.path == path
        assert freeze(event.model) == freeze(getter(path, simple, "/tmp/示例", "fi"))
    assert not list(idx.update(paths))


def test_inputs_and_configuration(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    a = write(tmp_path / "a.robot", suite("A"))
    b = tmp_path / "b.robot"
    with pytest.raises(ValueError):
        parser.ProjectIndex(threads=0)
    with pytest.raises(TypeError):
        parser.ProjectIndex(lang=["en"])
    idx = parser.ProjectIndex()
    with pytest.raises(TypeError):
        list(idx.update(str(a)))
    with pytest.raises(ValueError):
        list(idx.update([a.name, Path(a)]))
    for kwargs in ({"dependencies": {b: [a]}}, {"dependencies": {a: [b]}}, {"invalidated": [b]}):
        with pytest.raises(ValueError):
            list(idx.update([a], **kwargs))
    assert len(idx) == 0
    assert events(idx, [a.name]) == [("added", a.name)]
    assert events(idx, [a]) == []
    assert events(idx, [a], invalidated=[a]) == [("invalidated", a.name)]
