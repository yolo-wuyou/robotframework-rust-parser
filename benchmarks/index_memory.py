"""Measure public ProjectIndex memory in fresh workers with identical caller-owned inputs."""
import argparse
import gc
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

import psutil

from corpus import REFS, check_ref, paths
from measure import extension_hashes, metadata, peak
from steps import load

CASES = {"flat": ("n10000", 0), "imports": ("n10000", 8), "large": ("spryker", 0)}


def observe(process):
    gc.collect()
    info = process.memory_info()
    return dict(rss=info.rss, private=getattr(info, "private", None), peak=peak())


def worker(label, case):
    package = load(label)
    ds, width = CASES[case]
    files = paths(ds)
    # Precompute the same caller-owned path strings before the initial sample.
    assert all(p.is_absolute() and str(p) for p in files)
    deps = {p: files[:width] for p in files[width:]} if width else {}
    process = psutil.Process()
    index = package.ProjectIndex(threads=4)
    result = dict(start=observe(process))
    for state in ("first", "clean"):
        count = sections = 0
        start = perf_counter_ns()
        for event in index.update(files, dependencies=deps):
            assert event.path == files[count] and event.kind == "added"
            sections += len(event.model.sections)
            count += 1
        elapsed = perf_counter_ns() - start
        if count:
            del event
        assert count == (len(files) if state == "first" else 0)
        assert len(index) == len(files)
        result[state] = dict(**observe(process), elapsed_ns=elapsed, parsed=count,
                             source_bytes=index.cached_bytes, sections=sections)
        if hasattr(index, "stored_bytes"):
            result[state]["stored_bytes"] = index.stored_bytes
    index.clear()
    assert len(index) == index.cached_bytes == 0
    result["cleared"] = observe(process)
    print(json.dumps(result))


def main(out, label):
    for ref in REFS:
        check_ref(ref)
    out.mkdir(parents=True, exist_ok=False)
    hashes = extension_hashes(load(label))
    for case, (ds, width) in CASES.items():
        spec = metadata(ds)
        rows = []
        for trial in range(1, 11):
            cmd = [sys.executable, "-B", __file__, str(out), label, "--worker", case]
            data = json.loads(subprocess.check_output(cmd))
            assert all(data[state]["source_bytes"] == spec["bytes"] for state in ("first", "clean"))
            rows.append(dict(trial=trial, **data))
        record = dict(label=label, extension=hashes, threads=4, case=case, dataset=spec,
                      edges=(spec["files"] - width) * width, rows=rows)
        with (out / (case + ".json")).open("x", encoding="utf8") as f:
            json.dump(record, f, indent=2)
            f.write("\n")
        print(case, "process RSS MiB",
              {s: round(median(r[s]["rss"] for r in rows) / 2**20, 2)
               for s in ("start", "first", "clean", "cleared")},
              "peak", round(max(r["clean"]["peak"] for r in rows) / 2**20, 2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("label")
    parser.add_argument("--worker", choices=CASES)
    args = parser.parse_args()
    if args.worker:
        worker(args.label, args.worker)
    else:
        main(args.out, args.label)
