"""Counterbalanced full-model follow-up. Never mix this with original trial data."""
import gc
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns, process_time_ns

from corpus import RF, check_ref, paths, kind
sys.path.insert(0, str(RF / "src"))
from robot.api import parsing as api
import robotframework_rust_parser as rust
import optimized
from measure import metadata, peak


def run(root):
    if not rust._native.release:
        raise RuntimeError("Requires Release wheel")
    root.mkdir(parents=True, exist_ok=False)
    check_ref("upstream")
    for ds in ["helsinki", "spryker", "n10000"]:
        if ds != "n10000":
            check_ref(ds)
        files = paths(ds)
        if not all(kind(p) == "suite" for p in files):
            raise ValueError("get_models uses suite semantics")
        cases = ["python", "optimized", "rust", "batch1", "batch8"]
        getters = dict(python=api.get_model, optimized=optimized.get_model, rust=rust.get_model)
        rows = []
        expected = None
        for trial in range(10):
            offset = trial // 2
            order = cases[offset:] + cases[:offset]
            if trial % 2:
                order.reverse()
            for mode in order:
                gc.collect()
                total = 0
                cpu_start = process_time_ns()
                start = perf_counter_ns()
                if mode.startswith("batch"):
                    for i in range(0, len(files), 128):
                        total += sum(len(m.sections) for m in rust.get_models(
                            files[i:i+128], threads=int(mode[-1])))
                else:
                    get = getters[mode]
                    total = sum(len(get(p).sections) for p in files)
                elapsed = perf_counter_ns() - start
                cpu = process_time_ns() - cpu_start
                if expected is None:
                    expected = total
                if total != expected:
                    raise AssertionError((ds, mode, total, expected))
                rows.append(dict(mode=mode, trial=trial+1, elapsed_ns=elapsed,
                                 cpu_ns=cpu, checksum=total, process_high_water=peak()))
            print(ds, trial+1, [round(r["elapsed_ns"]/1e6) for r in rows[-5:]], order, flush=True)
        payload = dict(dataset=metadata(ds), batch_size=128, rows=rows)
        with (root / f"{ds}.json").open("x") as f:
            json.dump(payload, f, indent=1)
        print({k:median(r["elapsed_ns"] for r in rows if r["mode"] == k)/1e6 for k in cases})


if __name__ == "__main__":
    run(Path(sys.argv[1]))
