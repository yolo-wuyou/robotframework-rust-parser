"""Shrink an existing project index in place, then refill it on unchanged real inputs."""
import argparse
import gc
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns as now

import psutil

from corpus import REFS, check_ref, paths, kind
from index_memory import observe
from measure import extension_hashes, metadata
from refresh import outline
from small_files import write
from steps import load, reference

DATASETS = ("helsinki", "spryker", "n10000")


def digest(items):
    return sha256(json.dumps(items, separators=(",", ":")).encode()).hexdigest()


def worker(label, ds):
    package = load(label)
    files = paths(ds)
    assert all(p.is_absolute() and str(p) and kind(p) == "suite" for p in files)
    process = psutil.Process()
    index = package.ProjectIndex(threads=4)
    view = {}
    measurements = {}
    missing = None
    for state in ("build", "unlimited", "trim", "limited", "refill", "restored"):
        gc.collect()
        seen = []
        start = now()
        if state == "trim":
            index.max_cache_bytes = index.stored_bytes//2
            missing = index.evicted_files
        else:
            if state == "refill":
                index.max_cache_bytes = None
            for event in index.update(files):
                assert event.kind == ("added" if state == "build" else "invalidated")
                assert event.model.source == event.path
                view[event.path] = outline(event.model)
                seen.append(event.path)
        elapsed = now() - start
        if seen:
            del event
        if state == "limited":
            missed = seen
            assert len(missed) == missing and list(dict.fromkeys(missed)) == missed
        elif state == "refill":
            assert seen == missed
        else:
            assert seen == (files if state == "build" else [])
        assert len(view) == len(files) == len(index)
        measurements[state] = dict(**observe(process), elapsed_ns=elapsed, parsed=len(seen),
                                   cap=index.max_cache_bytes, stored=index.stored_bytes,
                                   evicted=index.evicted_files, source_bytes=index.cached_bytes,
                                   outline_sha256=digest([view[p] for p in files]))
    print(json.dumps(measurements))


def run(args):
    for ref in REFS:
        check_ref(ref)
    extension = extension_hashes(load(args.label))
    args.out.mkdir(parents=True, exist_ok=False)
    for ds in DATASETS:
        expected = digest([outline(reference.get_model(p)) for p in paths(ds)])
        rows = []
        for trial in range(1, 11):
            result = json.loads(subprocess.check_output(
                [sys.executable, "-B", __file__, str(args.out), args.label, "--worker", ds]))
            assert all(r["outline_sha256"] == expected for r in result.values())
            rows.append(dict(trial=trial, **result))
        write(args.out / (ds + ".json"), dict(label=args.label, extension=extension, dataset=metadata(ds),
                                              threads=4, reference_sha256=expected, rows=rows))
        print(ds, "evicted", rows[0]["limited"]["evicted"], "ms",
              {k: round(median(r[k]["elapsed_ns"] for r in rows)/1e6, 3) for k in result}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("label")
    parser.add_argument("--worker", choices=DATASETS)
    opts = parser.parse_args()
    if opts.worker:
        worker(opts.label, opts.worker)
    else:
        run(opts)
