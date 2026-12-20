"""Script equal-size edits against static Resource imports from pinned public suites.

The graph is built before timing. The trace is scripted, not a recorded IDE session.
Only the two private edit targets are written. Every refresh checks the same outline.
"""
from collections import Counter
import gc
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns as now

from corpus import LOCAL, check_ref, kind, paths
from measure import extension_hashes, metadata
from refresh import STAMP, outline
from small_files import write
from steps import load, reference

MODES = ("python", "full", "size", "cost")
STATES = ("build", "leaf", "repeat", "resource", "idle")
TRIALS = 12


def digest(data):
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def closure(seeds, graph):
    reached = set(seeds)
    while True:
        added = {p for p, links in graph.items() if links & reached} - reached
        if not added:
            return reached
        reached.update(added)


def plan(ds, work):
    files = paths(ds)
    assert all(kind(p) == "suite" for p in files)
    positions = {p: i for i, p in enumerate(files)}
    links, view = {}, []
    for i, p in enumerate(files):
        model = reference.get_model(p)
        view.append(outline(model))
        links[i] = set()
        for section in model.sections:
            if type(section).__name__ != "SettingSection":
                continue
            for statement in section.body:
                if type(statement).__name__ == "ResourceImport":
                    target = statement.name.replace("${CURDIR}", str(p.parent))
                    # Fail closed if a fixture gains a dynamic or unresolved import.
                    links[i].add(positions[Path(os.path.normpath(p.parent / target))])
    fanout = Counter(q for targets in links.values() for q in targets)
    hot = max(range(len(files)), key=lambda i: fanout[i])
    affected = closure([hot], links)
    leaf = min(i for i in affected if not fanout[i])
    info = dict(edges=sum(fanout.values()), graph=digest([sorted(v) for v in links.values()]),
                hot=hot, direct=fanout[hot], affected=len(affected), leaf=leaf)
    edits = {}
    for i in (leaf, hot):
        original = files[i].read_bytes()
        files[i] = work / f"edit-{i}.robot"
        edits[i] = [original + f"\n*** Keywords ***\nReplay {letter}\n    No Operation\n".encode()
                    for letter in "ABC"]
    order = {p: i for i, p in enumerate(files)}
    graph = {files[i]: {files[j] for j in row} for i, row in links.items()}
    expected = {}
    for state in STATES:
        for i, data in changes(state, edits, leaf, hot):
            view[i] = outline(reference.get_model(BytesIO(data)))
        expected[state] = digest(view)
    assert len(set(expected.values())) == 4 and expected["resource"] == expected["idle"]
    return files, graph, order, info, edits, expected


def changes(state, edits, leaf, hot):
    if state == "build":
        yield leaf, edits[leaf][0]
        yield hot, edits[hot][0]
    elif state in ("leaf", "repeat"):
        yield leaf, edits[leaf][1 if state == "leaf" else 2]
    elif state == "resource":
        yield hot, edits[hot][1]


def python_refresh(previous, files, graph):
    # An exact, unbounded Python byte cache on a fixed manifest and graph.
    raw = {p: p.read_bytes() for p in files}
    changed = {p for p in files if previous.get(p) != raw[p]}
    dirty = closure(changed, graph)
    for p in files:
        if p in dirty:
            model = reference.get_model(BytesIO(raw[p]))
            model.source = p
            yield p, model
    previous.update(raw)


def indexed(index, files, graph):
    for event in index.update(files, dependencies=graph):
        yield event.path, event.model


def replay(module, mode, plan, scratch):
    files, graph, order, info, edits, expected = plan
    bounded = mode in ("size", "cost")
    index = module.ProjectIndex(threads=4, cache_policy=mode if bounded else "size",
                                staging_dir=scratch if bounded else None) if mode != "python" else None
    cache, view, rows = {}, [None]*len(files), []
    for state in STATES:
        targets = list(changes(state, edits, info["leaf"], info["hot"]))
        for i, data in targets:
            files[i].write_bytes(data)
            os.utime(files[i], ns=(STAMP, STAMP))
            assert files[i].stat().st_mtime_ns == STAMP and len(data) == len(edits[i][0])
        required = set(files) if state == "build" else closure([files[i] for i, _ in targets], graph)
        if bounded and state == "leaf":
            index.max_cache_bytes = index.stored_bytes // 2
        gc.collect()
        seen = []
        start = now()
        stream = (python_refresh(cache, files, graph) if index is None
                  else indexed(index, files, graph))
        for p, model in stream:
            i = order[p]
            view[i] = outline(model)
            seen.append(i)
        elapsed = now()-start
        if seen:
            del model
        assert seen == sorted(set(seen))
        actual = {files[i] for i in seen}
        assert required <= actual and (bounded or actual == required)
        assert digest(view) == expected[state] and not any(scratch.iterdir())
        record = dict(state=state, elapsed_ns=elapsed, parsed=len(seen),
                      required=len(required), digest=expected[state])
        if index is None:
            record.update(stored=sum(map(len, cache.values())), staged=0, cap=None, rebuild_ns=None)
        else:
            cap = index.max_cache_bytes
            assert cap is None or index.stored_bytes <= cap
            times = index.rebuild_ns
            record.update(stored=index.stored_bytes, staged=index.staged_bytes, cap=cap,
                          rebuild_ns=sum(times[i] for i in seen) if times else None)
        rows.append(record)
    return rows


def main(out, label):
    check_ref("upstream")
    module = load(label)
    out.mkdir(parents=True, exist_ok=False)
    for ds in ("helsinki", "spryker"):
        check_ref(ds)
        work = LOCAL / "replay" / out.name / ds
        scratch = work / "scratch"
        scratch.mkdir(parents=True, exist_ok=False)
        inputs = plan(ds, work)
        record = dict(dataset=metadata(ds), label=label, extension=extension_hashes(module),
                      threads=4, imports=inputs[3], rows=[])
        print(ds, record["imports"], flush=True)
        for trial in range(TRIALS):
            offset = trial % len(MODES)
            for pos, mode in enumerate(MODES[offset:] + MODES[:offset]):
                samples = replay(module, mode, inputs, scratch)
                record["rows"].append(dict(trial=trial, position=pos, mode=mode, samples=samples))
        check_ref(ds)
        write(out / f"{ds}.json", record)
        for mode in MODES:
            rows = [row["samples"] for row in record["rows"] if row["mode"] == mode]
            print(ds, mode, [round(median(s["elapsed_ns"] for s in group)/1e6, 2)
                             for group in zip(*rows)], flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
