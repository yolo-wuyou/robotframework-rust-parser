"""Isolate the scan window from scratch writes, replay and admission on tiny files."""
import gc
from itertools import product
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns as now

from corpus import LOCAL, paths
from measure import extension_hashes, metadata
from small_files import write
from steps import load


def run(out, *labels):
    modules = {name: load(name) for name in labels}
    files = paths("n1000")
    raw = [p.read_bytes() for p in files]
    total = sum(map(len, raw))
    out.mkdir(parents=True, exist_ok=False)
    scratch = LOCAL / ("windows-" + out.name)
    scratch.mkdir()
    samples = []
    # An identical empty snapshot for every cold scan, warmed filesystem.
    # A full quota exercises the staging scheduler with zero scratch I/O.
    for threads, limit in product((1, 4), (total, 0)):
        cases = list(product(labels, (False, True)))
        for trial in range(12):
            offset = trial // 2 % len(cases)
            order = cases[offset:] + cases[:offset]
            if trial % 2:
                order.reverse()
            for pos, (label, disk) in enumerate(order):
                base = modules[label]._native.SourceIndex()
                storage = (scratch, limit) if disk else None
                gc.collect()
                t0 = now()
                idx, removed, events = base.refresh(files, [], [], threads, storage)
                t1 = now()
                contents = [idx.content(i) for i in range(len(files))]
                t2 = now()
                idx.finish(limit)
                t3 = now()
                assert not removed and bytes(events) == bytes([1])*len(files)
                assert contents == raw and idx.stored_bytes == limit
                assert idx.staged_bytes == (total-limit if disk else 0)
                assert not any(scratch.iterdir())
                samples.append(dict(label=label, threads=threads, limit=limit, disk=disk,
                                    trial=trial, position=pos, scan_ns=t1-t0, replay_ns=t2-t1,
                                    finish_ns=t3-t2, staged=idx.staged_bytes))
                del contents, idx
        for label, disk in cases:
            group = [r for r in samples if (r["label"], r["threads"], r["limit"], r["disk"]) ==
                     (label, threads, limit, disk)]
            print(label, threads, limit, disk, *(round(median(r[k] for r in group)/1e6, 3)
                  for k in ("scan_ns", "replay_ns", "finish_ns")), flush=True)
    write(out / "windows.json", dict(dataset=metadata("n1000"), samples=samples,
          extensions={k: extension_hashes(v) for k, v in modules.items()}))


if __name__ == "__main__":
    run(Path(sys.argv[1]), *sys.argv[2:])
