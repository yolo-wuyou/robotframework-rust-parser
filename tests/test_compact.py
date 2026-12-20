"""Keep compressed storage, small reads and guarded dispatch observable like RF."""
import os
from types import SimpleNamespace

import pytest

import robotframework_rust_parser as parser
from differential import evaluate, freeze, reference
from robot.errors import DataError


@pytest.mark.parametrize("threads", [1, 4])
def test_storage_and_rollback(tmp_path, threads):
    paths = [tmp_path / f"{i}.robot" for i in range(4)]
    for i, p in enumerate(paths):
        p.write_bytes(f"*** Test Cases ***\r\nT{i}\r\n".encode() + b"    Log    hello\r\n" * 500)
    idx = parser.ProjectIndex(threads=threads)
    a, b, c, d = paths
    dependencies = {a: [b, c], b: [c], d: [a]}
    assert not idx.stored_bytes
    for change in idx.update(paths, dependencies=dependencies):
        assert freeze(change.model) == freeze(reference.get_model(change.path))
    original = (idx.cached_bytes, idx.stored_bytes)
    assert original[0] == sum(p.stat().st_size for p in paths)
    assert 0 < original[1] < original[0] / 4
    assert not list(idx.update(reversed(paths), dependencies={d: [a], b: [c], a: [c, b, c]}))
    previous = c.read_bytes()
    stamp = c.stat().st_mtime_ns
    c.write_bytes(previous.replace(b"hello", b"world", 1))
    os.utime(c, ns=(stamp, stamp))
    pending = idx.update(paths, dependencies=dependencies)
    assert next(pending).kind == "invalidated"
    pending.close()
    assert original == (idx.cached_bytes, idx.stored_bytes)
    changes = list(idx.update(paths, dependencies=dependencies))
    assert [x.kind for x in changes] == ["invalidated", "invalidated", "modified", "invalidated"]
    for change in changes:
        assert freeze(change.model) == freeze(reference.get_model(change.path))
    c.write_bytes(previous + b"\xff")
    with pytest.raises(DataError):
        list(idx.update(paths, dependencies=dependencies))
    c.write_bytes(previous)
    assert len(list(idx.update(paths, dependencies=dependencies))) == 4
    idx.clear()
    assert idx.stored_bytes == idx.cached_bytes == 0


@pytest.mark.parametrize("size", [0, 1, 2047, 2048, 65535, 65536, 65537])
def test_payload_and_read_boundaries(tmp_path, size):
    path = tmp_path / "测试.robot"
    path.write_bytes(b"#" * size)
    idx = parser.ProjectIndex()
    change, = idx.update([path])
    assert freeze(change.model) == freeze(parser.get_model(path)) == freeze(reference.get_model(path))
    assert idx.cached_bytes == size
    if size < 2048:
        assert idx.stored_bytes == size
    assert not list(idx.update([path]))


@pytest.mark.parametrize("reported", [0, 4, 65536, 99999, None])
def test_short_read_and_stale_size(tmp_path, monkeypatch, reported):
    path = tmp_path / "s.robot"
    path.write_bytes("\ufeff\ufeff*** Test Cases ***\r\nA\rB\r\n    Log    🦀\r\n".encode())
    expected = freeze(reference.get_model(path))
    actual = path.stat()
    if reported is None:
        # A short read can split a UTF-8 code point. Decode only after draining.
        monkeypatch.setattr(parser, "_read_fd", lambda fd, count: os.read(fd, 2))
    else:
        info = SimpleNamespace(st_mode=actual.st_mode, st_size=reported)
        monkeypatch.setattr(parser, "os", SimpleNamespace(fstat=lambda fd: info))
    assert freeze(parser.get_model(path)) == expected


def test_read_failure_closes_descriptor(tmp_path, monkeypatch):
    path = tmp_path / "a.robot"
    path.write_bytes(b"*** Settings ***\n")
    handles = []

    def error(fd, size):
        handles.append(fd)
        raise OSError("read interrupted")

    monkeypatch.setattr(parser, "_read_fd", error)
    with pytest.raises(DataError, match="read interrupted"):
        parser.get_model(path)
    assert len(handles) == 1
    with pytest.raises(OSError):
        os.fstat(handles[0])


@pytest.mark.parametrize("header", ["Test Cases", "Tasks", "Keywords"])
@pytest.mark.parametrize("block", [
    "    IF    $ok\n        Log    hello\n    ELSE\u00a0IF    $x\n        中文    y\n    END\n",
    "    WHILE    $a\n    GROUP    G\n    Log    1\n    END\n    BREAK\n    END\n",
    "    TRY\n    Log    ok\n    EXCEPT    *\n    Fail    Oops\n    FINALLY\n    Log\n    END\n",
    "    FOR    ${x}    IN    1\n    IF    $x\n    Log    x\n    END\n    END\n",
    "    GROUP\n    Log    a\n    ...    b\n    END\n    [Template]    Later\n",
])
def test_nested_calls_and_deferred_settings(header, block):
    source = (f"*** {header} ***\nCase\n" + block + "Next    Log    inline\n"
              "*** Settings ***\nDocumentation    A\nDocumentation    B\nTest Template    K\n")
    for simple in (True, False):
        for getter in ("get_model", "get_tokens"):
            options = {"data_only": simple}
            assert evaluate(parser, getter, source, options) == evaluate(reference, getter, source, options)
