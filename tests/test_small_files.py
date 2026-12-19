"""The path fast path must preserve RF's public File.source and input behavior."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from differential import evaluate, freeze, reference
from robot.conf import Languages
import robotframework_rust_parser as candidate


class VirtualPath(type(Path())):
    def is_file(self):
        return False


@pytest.mark.parametrize("getter", ["get_model", "get_resource_model", "get_init_model"])
def test_path_resolution_and_errors(tmp_path, monkeypatch, getter):
    path = tmp_path / "空 格🦀.robot"
    path.write_bytes("\ufeff*** Settings ***\r\nDocumentation    test\r\n".encode())
    invalid = tmp_path / "broken.robot"
    invalid.write_bytes(b"\xff")
    monkeypatch.chdir(tmp_path)
    for value in (path, str(path), path.name, Path(path.name), VirtualPath(path), tmp_path,
                  invalid, tmp_path / "missing.robot", "not a file", "foo\0bar", ""):
        for options in ({}, {"data_only": True, "curdir": "/suite"}):
            assert evaluate(candidate, getter, value, options) == evaluate(reference, getter, value, options)
    assert getattr(candidate, getter)(path).source is path
    assert getattr(candidate, getter)(VirtualPath(path)).source is None


def test_missing_metadata_uses_file_parser(tmp_path, monkeypatch):
    path = tmp_path / "test.robot"
    path.write_text("*** Test Cases ***\nCase\n    No Operation\n", encoding="utf8")
    expected = freeze(reference.get_model(path))
    seen = []

    def unavailable(fd):
        seen.append(fd)
        raise OSError("descriptor query unavailable")

    monkeypatch.setattr(candidate, "os", SimpleNamespace(fstat=unavailable))
    assert freeze(candidate.get_model(path)) == expected
    assert len(seen) == 1


def test_no_second_path_lookup_for_regular_files(tmp_path, monkeypatch):
    path = tmp_path / "test.robot"
    path.write_bytes(b"*** Test Cases ***\nName\n    Log    message\n")
    original = type(path).is_file
    looked_up = []

    def track(value):
        if value == path:
            looked_up.append(value)
        return original(value)

    monkeypatch.setattr(type(path), "is_file", track)
    assert candidate.get_model(path).source == path
    assert candidate.get_models([path, str(path)], threads=2)[1].source == path
    assert not looked_up


def test_mixed_batch_and_stream_ownership(tmp_path):
    path = tmp_path / "batch.robot"
    path.write_bytes(b"*** Test Cases ***\nCase\n    Log    more\n")
    def inputs():
        return [path, str(path), "empty", StringIO("single line"), BytesIO(path.read_bytes()),
                VirtualPath(path), path]
    expected = [freeze(reference.get_model(source)) for source in inputs()]
    sources = inputs()
    assert [freeze(m) for m in candidate.get_models(sources, threads=3)] == expected
    assert not sources[3].closed and not sources[4].closed


def test_default_language_tables_are_per_file():
    a, b = candidate._language_config(None), candidate._language_config(None)
    ref = Languages()
    assert vars(a) == vars(b) == vars(ref)
    assert a.languages[0] is not b.languages[0]
    for key, value in vars(a).items():
        if isinstance(value, (dict, list, set)):
            assert value is not getattr(b, key)
    a.add_language("fi")
    assert vars(b) == vars(ref)
    assert candidate._language_config(a) is a


def test_language_directive_concurrency():
    texts = ["Language: fi\n*** Testit ***\nTapaus\n    Log    Hei\n",
             "*** Testit ***\nCase\n    Log    English\n",
             "*** Test Cases ***\nCase\n    Log    Hi\n"] * 20
    expected = [freeze(reference.get_model(text)) for text in texts]
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert [freeze(m) for m in pool.map(candidate.get_model, texts)] == expected
    assert [freeze(m) for m in candidate.get_models(texts, threads=4)] == expected
