"""Isolate the working set, high-water mark and reparse cost of payload limits."""
import argparse
import hashlib
import json
from pathlib import Path
from random import Random
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

import psutil

from corpus import LOCAL, check_ref, write_once
from index_memory import observe
from measure import extension_hashes
from small_files import write
from steps import load

COUNT, SIZE = 64, 256 * 1024
ROOT = LOCAL / "generated/budget"
LIMITS = {"full": None, "quarter": COUNT * SIZE // 4, "zero": 0}


def paths():
    return [ROOT / f"source{i:02}.robot" for i in range(COUNT)]


def prepare():
    # Hex comments model incompressible input, keeping model complexity constant.
    rng = Random(5616)
    digest = hashlib.sha256()
    for i, path in enumerate(paths()):
        header = f"*** Test Cases ***\nCase {i:02}\n    No Operation\n# "
        text = (header + rng.randbytes(SIZE//2).hex())[:SIZE-1] + "\n"
        write_once(path, text)
        digest.update(text.encode())
    return dict(sha256=digest.hexdigest(), files=COUNT, bytes=COUNT * SIZE, seed=5616)


def worker(label, mode):
    package = load(label)
    files = paths()
    assert all(str(p) and p.is_absolute() for p in files)
    # Last in the manifest. Keeping this one prevents 63 unnecessary reparses.
    graph = {p: [files[-1]] for p in files[:-1]}
    kwargs = {} if mode == "full" else dict(max_cache_bytes=LIMITS[mode])
    index = package.ProjectIndex(threads=4, **kwargs)
    process = psutil.Process()
    result = dict(start=observe(process))
    evicted = {"full": 0, "quarter": COUNT*3//4, "zero": COUNT}[mode]
    for state in ("first", "clean"):
        start = perf_counter_ns()
        events = []
        for event in index.update(files, dependencies=graph):
            events.append((event.kind, event.path, event.model.sections[0].body[0].name))
        elapsed = perf_counter_ns() - start
        if events:
            del event
        missed = [] if not evicted else files if evicted == COUNT else files[-evicted-1:-1]
        expected = files if state == "first" else missed
        assert events == [("added" if state == "first" else "invalidated", p,
                           f"Case {files.index(p):02}") for p in expected]
        assert len(index) == COUNT and index.cached_bytes == COUNT * SIZE
        assert index.stored_bytes == (COUNT-evicted)*SIZE
        assert getattr(index, "evicted_files", 0) == evicted
        result[state] = dict(**observe(process), elapsed_ns=elapsed, parsed=len(events),
                             stored=index.stored_bytes, evicted=evicted)
    index.clear()
    assert len(index) == index.cached_bytes == index.stored_bytes == 0
    result["cleared"] = observe(process)
    print(json.dumps(result))


def main(args):
    check_ref("upstream")
    data = prepare()
    args.out.mkdir(parents=True, exist_ok=False)
    hashes = extension_hashes(load(args.label))
    modes = list(LIMITS) if args.bounded else ["full"]
    runs = {mode: [] for mode in modes}
    for trial in range(12):
        start = trial % len(modes)
        for position, mode in enumerate(modes[start:] + modes[:start]):
            result = subprocess.check_output(
                [sys.executable, "-B", __file__, str(args.out), args.label, "--worker", mode]
            )
            runs[mode].append(dict(trial=trial+1, position=position, **json.loads(result)))
    for mode, rows in runs.items():
        write(args.out / (mode + ".json"), dict(dataset=data, label=args.label, extension=hashes,
                                                 threads=4, limit=LIMITS[mode], rows=rows))
        print(mode, "MiB", [round(median(r[s]["rss"] for r in rows)/2**20, 2)
                             for s in ("start", "first", "clean", "cleared")],
              "clean ms", round(median(r["clean"]["elapsed_ns"] for r in rows)/1e6, 2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("label")
    parser.add_argument("--bounded", action="store_true")
    parser.add_argument("--worker", choices=LIMITS)
    opts = parser.parse_args()
    if opts.worker:
        worker(opts.label, opts.worker)
    else:
        main(opts)
