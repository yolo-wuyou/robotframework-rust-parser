"""In-flight storage, measured eviction and transaction isolation."""
from contextlib import closing

import pytest
from differential import freeze, reference
from robot.errors import DataError
import robotframework_rust_parser as rf
from robotframework_rust_parser import project


def suite(path, name, lines=1):
    data = f"*** Test Cases ***\n{name}\n" + "    Log    中文 🦀\n" * lines
    path.write_bytes(data.encode())
    return path


def events(index, files, **opts):
    return [(e.path, e.kind) for e in index.update(files, **opts)]


def test_options(tmp_path):
    assert rf.ProjectIndex().cache_policy == "size"
    assert rf.ProjectIndex().staging_dir is None
    assert rf.ProjectIndex().rebuild_ns == ()
    for wrong in (None, "lru", "Cost", 0, [], True):
        with pytest.raises(ValueError, match="cache_policy"):
            rf.ProjectIndex(cache_policy=wrong)
    with pytest.raises(TypeError):
        rf.ProjectIndex(staging_dir=1)
    idx = rf.ProjectIndex(cache_policy="cost", staging_dir=str(tmp_path))
    assert idx.staging_dir == tmp_path and idx.staged_bytes == 0
    for name in ("staging_dir", "cache_policy", "staged_bytes", "rebuild_ns"):
        with pytest.raises(AttributeError):
            setattr(idx, name, None)


@pytest.mark.parametrize("threads", [1, 4])
@pytest.mark.parametrize("policy", ["size", "cost"])
def test_frozen_payloads_zero_budget_and_early_close(tmp_path, threads, policy):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    files = [suite(tmp_path / f"{i}.robot", f"例 {i}", 150 if i % 2 else 1) for i in range(15)]
    expected = [freeze(reference.get_model(p)) for p in files]
    idx = rf.ProjectIndex(threads=threads, staging_dir=scratch, cache_policy=policy, max_cache_bytes=0)
    with closing(idx.update(files)) as pending:
        assert freeze(next(pending).model) == expected[0]
        assert not len(idx) and not idx.staged_bytes and not idx.rebuild_ns
        with pytest.raises(RuntimeError):
            idx.max_cache_bytes = None
    assert not len(idx) and not list(scratch.iterdir())
    with closing(idx.update(files)) as stream:
        first = next(stream)
        # Overwrite later source paths after the scan. Never reopen a path
        # when decoding its event, even if the payload has been staged.
        for p in files[1:]:
            p.write_bytes(b"\xff")
        actual = [first, *stream]
    assert [e.path for e in actual] == files
    assert [freeze(e.model) for e in actual] == expected
    assert idx.evicted_files == len(files) and idx.stored_bytes == 0
    assert 0 < idx.staged_bytes < idx.cached_bytes
    assert not list(scratch.iterdir())
    if policy == "cost":
        assert len(idx.rebuild_ns) == len(files) and all(n > 0 for n in idx.rebuild_ns)
    else:
        assert idx.rebuild_ns == ()
    before = (len(idx), idx.evicted_files, idx.cached_bytes, idx.staged_bytes, idx.rebuild_ns)
    with pytest.raises(DataError) as error:
        list(idx.update(files))
    with pytest.raises(DataError) as upstream:
        reference.get_model(files[1])
    assert str(error.value) == str(upstream.value)
    assert not list(scratch.iterdir())
    assert before == (len(idx), idx.evicted_files, idx.cached_bytes, idx.staged_bytes, idx.rebuild_ns)
    idx.clear()
    assert not idx.staged_bytes and not idx.rebuild_ns and not len(idx)
    assert idx.max_cache_bytes == 0 and idx.cache_policy == policy


@pytest.mark.parametrize("threads", [1, 4])
def test_failed_staging_and_late_read_are_atomic(tmp_path, threads):
    a = suite(tmp_path / "a.robot", "A")
    size = a.stat().st_size
    scratch = tmp_path / "not-yet-created"
    index = rf.ProjectIndex(staging_dir=scratch, max_cache_bytes=size, threads=threads, cache_policy="cost")
    assert events(index, [a]) == [(a, "added")]
    original = index.rebuild_ns
    b = suite(tmp_path / "b.robot", "longer")
    with pytest.raises(OSError):
        next(index.update([a, b]))
    assert len(index) == 1 and index.stored_bytes == size and index.rebuild_ns == original
    assert not events(index, [a])
    scratch.mkdir()
    missing = tmp_path / "missing.robot"
    files = [suite(tmp_path / f"{i}.robot", "large" * 20) for i in range(12)]
    with pytest.raises(DataError) as failure:
        next(index.update([*files, missing]))
    with pytest.raises(DataError) as ref:
        reference.get_model(missing)
    assert str(failure.value) == str(ref.value)
    assert not list(scratch.iterdir())
    assert not events(index, [a]) and index.rebuild_ns == original


@pytest.mark.parametrize("policy", ["size", "cost"])
def test_budgeted_promotion_and_nested_rollback(tmp_path, monkeypatch, policy):
    scratch = tmp_path / "stage"
    scratch.mkdir()
    a, b, c = [suite(tmp_path / (s+".robot"), s) for s in "abc"]
    n = a.stat().st_size
    graph = {a: [c], b: [c]}
    index = rf.ProjectIndex(staging_dir=scratch, max_cache_bytes=n, cache_policy=policy)
    list(index.update([a, b, c], dependencies=graph))
    assert index.evicted_files == 2 and index.staged_bytes == 2*n
    assert events(index, [a, b, c], dependencies=graph) == [(a, "invalidated"), (b, "invalidated")]
    # c was stored after both a and b, but should win admission.
    suite(c, "C")
    stats = index.cached_bytes, index.staged_bytes, index.rebuild_ns
    original = index._model

    def fail(path, raw):
        if path == b:
            raise RuntimeError("injected model error")
        return original(path, raw)

    with monkeypatch.context() as patch:
        patch.setattr(index, "_model", fail)
        with pytest.raises(RuntimeError, match="injected") as error:
            list(index.update([a, b, c], dependencies=graph))
        assert error.traceback and not list(scratch.iterdir())
    assert stats == (index.cached_bytes, index.staged_bytes, index.rebuild_ns)
    assert events(index, [a, b, c], dependencies=graph) == [
        (a, "invalidated"), (b, "invalidated"), (c, "modified")]
    index.max_cache_bytes = None
    assert len(list(index.update([a, b, c], dependencies=graph))) == 2
    assert not index.staged_bytes and not index.evicted_files
    assert not events(index, [c, b, a], dependencies=graph)
    assert not list(scratch.iterdir())


def test_same_cost_per_byte_ties_and_timing_excludes_consumer(tmp_path, monkeypatch):
    a, b, c = [suite(tmp_path / (s+".robot"), s) for s in "abc"]
    n = a.stat().st_size
    # A controlled clock only for the timing boundary. All model work is real.
    ticks = iter([3, 13, 10000, 10030, 90000, 90030])
    monkeypatch.setattr(project, "_clock", lambda: next(ticks))
    idx = rf.ProjectIndex(cache_policy="cost", staging_dir=tmp_path)
    assert len(list(idx.update([a, b, c]))) == 3
    assert idx.rebuild_ns == (10, 30, 30)
    assert not events(idx, [c, a, b])
    assert idx.rebuild_ns == (30, 10, 30)
    idx.max_cache_bytes = n
    assert idx.stored_bytes == n
    ticks = iter([1, 2, 3, 4])
    assert events(idx, [a, b, c]) == [(a, "invalidated"), (b, "invalidated")]
    assert idx.rebuild_ns == (1, 1, 30)


@pytest.mark.parametrize("policy", ["size", "cost"])
def test_many_small_files_late_read_failure_and_recovery(tmp_path, policy):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    files = [suite(tmp_path / f"{i}.robot", str(i)) for i in range(541)]
    graph = {p: [files[-1]] for p in files[:-1]}
    idx = rf.ProjectIndex(threads=4, staging_dir=scratch, cache_policy=policy,
                          max_cache_bytes=files[-1].stat().st_size)
    assert events(idx, files, dependencies=graph) == [(p, "added") for p in files]
    # The last input wins admission despite its position. Change its contents
    # before an update that cannot commit, then retry with a reordered manifest.
    suite(files[-1], "XYZ")
    previous = (len(idx), idx.staged_bytes, idx.stored_bytes, idx.rebuild_ns)
    missing = [tmp_path / "first.robot", tmp_path / "second.robot"]
    with pytest.raises(DataError, match="first[.]robot"):
        next(idx.update(files + missing, dependencies=graph))
    assert previous == (len(idx), idx.staged_bytes, idx.stored_bytes, idx.rebuild_ns)
    assert not list(scratch.iterdir())
    changes = list(idx.update(reversed(files), dependencies=graph))
    assert [c.path for c in changes] == files[::-1]
    assert [c.kind for c in changes] == ["modified"] + ["invalidated"] * (len(files) - 1)
    assert changes[0].model.sections[0].body[0].name == "XYZ"
    assert not list(scratch.iterdir())


def test_default_does_not_time_or_use_scratch(tmp_path, monkeypatch):
    a = suite(tmp_path / "a.robot", "A")
    monkeypatch.setattr(project, "_clock", lambda: pytest.fail("unexpected timing"))
    idx = rf.ProjectIndex(max_cache_bytes=0)
    list(idx.update([a]))
    assert not idx.staged_bytes and not idx.rebuild_ns
    assert idx.evicted_files == 1 and not idx.stored_bytes
