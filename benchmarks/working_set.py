"""Track in-flight peaks and actual model rebuild time in separate Release processes."""
import argparse
import gc
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
import subprocess
import sys
from time import perf_counter_ns as now

import psutil

from corpus import REFS, LOCAL, ROOT, check_ref, paths, write_once
from index_memory import observe
from measure import extension_hashes, metadata, peak
from refresh import outline
from small_files import write
from steps import load, reference

COUNT = 128
SIZE = 512 * 1024
LIMIT = 8 * 1024**2
MIB = 2**20
SOURCES = LOCAL / "generated/staging"
REAL = ("helsinki", "spryker", "n1000")
LABELS = ("memory", "scratch", "cost", "both")
STATES = ("cold", "edited", "clean")


def fixtures():
    return [SOURCES / f"{i:03}.robot" for i in range(COUNT)]


def generate():
    rng = Random(801)
    h = sha256()
    for i, p in enumerate(fixtures()):
        prefix = f"*** Test Cases ***\nCase {i:03} A\n    No Operation\n# "
        text = (prefix + rng.randbytes(SIZE//2).hex())[:SIZE-1] + "\n"
        write_once(p, text)
        h.update(text.encode())
    return dict(files=COUNT, bytes=COUNT*SIZE, sha256=h.hexdigest(), seed=801)


def fingerprint(value):
    return sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def index_options(mode, work):
    options = dict(threads=4)
    if mode in ("scratch", "both"):
        options["staging_dir"] = work
    if mode in ("cost", "both"):
        options["cache_policy"] = "cost"
    return options


def snapshot(process):
    mem = process.memory_info()
    return dict(rss=mem.rss, private=getattr(mem, "private", None), peak=peak())


def heavy(package, mode, work):
    # Only the first 32 inputs change. All other inputs stay read-only.
    original = fixtures()
    files = original.copy()
    for i in range(COUNT//4):
        files[i] = work / original[i].name
        files[i].write_bytes(original[i].read_bytes())
    process = psutil.Process()
    graph = {p: [files[-1]] for p in files[:-1]}
    idx = package.ProjectIndex(max_cache_bytes=LIMIT, **index_options(mode, work))
    result = dict(start=observe(process))
    for state in STATES:
        if state == "edited":
            for i in range(COUNT//4):
                with files[i].open("r+b") as stream:
                    stream.seek(len("*** Test Cases ***\nCase 000 "))
                    stream.write(b"B")
        gc.collect()
        marks, seen = {}, []
        start = now()
        for event in idx.update(files, dependencies=graph):
            if len(seen) in (0, COUNT//2):
                marks[str(len(seen))] = snapshot(process)
            seen.append((event.kind, event.path, event.model.sections[0].body[0].name))
        elapsed = now()-start
        del event
        assert idx.stored_bytes == LIMIT and idx.evicted_files == COUNT-LIMIT//SIZE
        assert idx.cached_bytes == COUNT*SIZE and len(idx) == COUNT
        expected = []
        for i, path in enumerate(files):
            edit = state != "cold" and i < COUNT//4
            if state == "cold":
                kind = "added"
            elif state == "edited" and i < LIMIT//SIZE-1:
                kind = "modified"
            elif i < LIMIT//SIZE-1 or i == COUNT-1:
                continue
            else:
                kind = "invalidated"
            expected.append((kind, path, f"Case {i:03} " + ("B" if edit else "A")))
        assert seen == expected
        result[state] = dict(**observe(process), marks=marks, parsed=len(seen), elapsed_ns=elapsed,
                             stored=idx.stored_bytes, evicted=idx.evicted_files,
                             staged=getattr(idx, "staged_bytes", 0))
    return result


def project(package, mode, work, dataset):
    files = paths(dataset)
    positions = {str(p): i for i, p in enumerate(files)}
    records = []
    view = {}
    idx = package.ProjectIndex(**index_options(mode, work))
    process = psutil.Process()
    for state in ("build", "limited", "again", "refill", "restored"):
        if state == "limited":
            idx.max_cache_bytes = idx.stored_bytes//2
        if state == "refill":
            idx.max_cache_bytes = None
        missing = idx.evicted_files
        gc.collect()
        count = 0
        start = now()
        for event in idx.update(files):
            assert event.kind == ("added" if state == "build" else "invalidated")
            assert event.model.source == event.path
            view[positions[str(event.path)]] = outline(event.model)
            count += 1
        elapsed = now()-start
        if count:
            del event
        assert count == (len(files) if state == "build" else missing)
        assert len(idx) == len(view) == len(files)
        assert idx.max_cache_bytes is None or idx.stored_bytes <= idx.max_cache_bytes
        records.append(dict(state=state, elapsed_ns=elapsed, parsed=count, cap=idx.max_cache_bytes,
                            stored=idx.stored_bytes, evicted=idx.evicted_files,
                            staged=getattr(idx, "staged_bytes", 0), **observe(process),
                            digest=fingerprint([view[i] for i in range(len(files))])))
    return records


def costs(package, dataset, out):
    # Directly time the adapter's actual decoding, classification, construction
    # and validation on already-read bytes. No user callback or event pause.
    files = paths(dataset)
    raw = [p.read_bytes() for p in files]
    idx = package.ProjectIndex()
    expected = fingerprint([outline(reference.get_model(p)) for p in files])
    rows = []
    for trial in range(10):
        gc.collect()
        seen, ns = [], []
        for i in (range(len(files)) if trial % 2 == 0 else reversed(range(len(files)))):
            start = now()
            model = idx._model(files[i], raw[i])
            ns.append(now()-start)
            seen.append(outline(model))
            del model
        if trial % 2:
            seen.reverse()
            ns.reverse()
        assert fingerprint(seen) == expected
        rows.append(ns)
    # Capture file sizes and per-file costs in a path-free manifest order.
    payload = dict(dataset=metadata(dataset), bytes=[len(x) for x in raw], digest=expected,
                   times_ns=rows, extension=extension_hashes(package))
    write(out / (dataset+"-costs.json"), payload)
    print(dataset, "model ms", round(median(map(sum, rows))/1e6, 2),
          "max file ms", round(max(map(median, zip(*rows)))/1e6, 2), flush=True)
    return expected


def main(args):
    for ref in REFS:
        check_ref(ref)
    package = load(args.label)
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    work = LOCAL / "staging" / out.name
    work.mkdir(parents=True, exist_ok=False)
    for ds in ("heavy", *REAL):
        if ds == "heavy":
            spec, digest = generate(), None
            modes = ["memory", "scratch"]
        else:
            spec, digest = metadata(ds), costs(package, ds, out)
            modes = ["memory", "cost", "both"]
        if args.control:
            modes = modes[:1]
        rows = {name: [] for name in modes}
        for i in range(12):
            offset = i % len(modes)
            for j, mode in enumerate(modes[offset:]+modes[:offset]):
                cmd = [sys.executable, "-B", __file__, str(out), args.label, "--worker", ds, mode]
                result = json.loads(subprocess.check_output(cmd))
                if ds != "heavy":
                    assert all(r["digest"] == digest for r in result)
                rows[mode].append(dict(trial=i+1, position=j, samples=result))
        for name, group in rows.items():
            write(out / f"{ds}-{name}.json", dict(dataset=spec, digest=digest, threads=4,
                  label=args.label, mode=name, extension=extension_hashes(package), rows=group))
            if ds == "heavy":
                print(ds, name, "peak MiB", round(max(r["samples"]["clean"]["peak"] for r in group)/MIB, 2),
                      "first event growth MiB", round(median(r["samples"]["edited"]["marks"]["0"]["rss"]-
                      r["samples"]["cold"]["rss"] for r in group)/MIB, 2), flush=True)
            else:
                print(ds, name, "limited ms", round(median(r["samples"][1]["elapsed_ns"] for r in group)/1e6, 2),
                      "rebuilt", median(r["samples"][1]["parsed"] for r in group), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("label")
    p.add_argument("--control", action="store_true")
    p.add_argument("--worker", nargs=2)
    opts = p.parse_args()
    if opts.worker:
        ds, mode = opts.worker
        work = LOCAL / "staging" / opts.out.name
        module = load(opts.label)
        print(json.dumps(heavy(module, mode, work) if ds == "heavy" else project(module, mode, work, ds)))
    else:
        main(opts)
