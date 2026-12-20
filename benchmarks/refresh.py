"""Measure directory refreshes using the same lightweight suite outline on every path."""
import argparse
from collections import defaultdict
import gc
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns as now, process_time_ns

from corpus import check_ref, kind, paths, ROOT
from measure import extension_hashes, metadata, peak, robot
from steps import load, reference

DATASETS = ("helsinki", "spryker", "n10000")
BASELINES = ("python", "bounded", "filter", "notified")
MODES = BASELINES + ("one", "four")
STAMP = 1_700_000_000_000_000_000


def outline(model):
    return tuple((type(s).__name__, len(s.body),
                  tuple((type(t).__name__, getattr(t, "name", None)) for t in s.body))
                 if type(s).__name__ in ("TestCaseSection", "KeywordSection")
                 else (type(s).__name__, len(s.body)) for s in model.sections)


def prepare(files, directory):
    # Only private, newly created fixtures are rewritten during the experiment.
    directory.mkdir(parents=True, exist_ok=False)
    assert all(kind(p) == "suite" for p in files)
    edits = {}
    for i in range(0, len(files), 100):
        p = directory / f"edit{i}.robot"
        original = files[i].read_bytes()
        edits[p] = tuple(original + f"\n*** Test Cases ***\nRefresh {i} {x}\n    No Operation\n".encode()
                         for x in ("A", "B"))
        files[i] = p
    return edits


def change(edits, state):
    for p, variants in edits.items():
        p.write_bytes(variants[state])
        os.utime(p, ns=(STAMP, STAMP))
        assert p.stat().st_mtime_ns == STAMP and len(variants[0]) == len(variants[1])


def outputs(mode, module, files, changed, index):
    if mode == "python":
        yield from map(reference.get_model, files)
    elif mode in ("bounded", "notified"):
        yield from module.iter_models(files if mode == "bounded" else changed)
    elif mode == "filter":
        # A Python filtering control using exact bytes and the same parser as
        # bounded. Keep the original state until all changed sources succeed.
        pending = {}
        for path in files:
            raw = path.read_bytes()
            if index.get(path) != raw:
                model = module.get_model(BytesIO(raw))
                model.source = path
                pending[path] = raw
                yield model
        index.update(pending)
    else:
        for event in index.update(files):
            assert event.kind in ("added", "modified") and event.model.source == event.path
            yield event.model


def trial(mode, module, files, changed, index, previous):
    gc.collect()
    cpu = process_time_ns()
    start = now()
    result = previous.copy()
    seen = []
    for model in outputs(mode, module, files, changed, index):
        seen.append(model.source)
        result[model.source] = outline(model)
    elapsed = now() - start
    used = process_time_ns() - cpu
    assert seen == (files if mode in ("python", "bounded") else list(changed))
    assert len(result) == len(files)
    digest = sha256(json.dumps([result[p] for p in files], separators=(",", ":")).encode()).hexdigest()
    return result, dict(elapsed_ns=elapsed, cpu_ns=used, parsed=len(seen),
                        peak_bytes=peak(), outline_sha256=digest)


def worker(out, ds, mode, label):
    module = None if mode == "python" else load(label)
    files = paths(ds)
    directory = ROOT / ".local" / "refresh" / out.name / f"{ds}-{mode}"
    edits = prepare(files, directory)
    samples = []
    groups = defaultdict(list)
    full = mode in ("python", "bounded")
    for i in range(10):
        change(edits, i % 2)
        index = module.ProjectIndex(threads=1 if mode == "one" else 4) if mode in ("one", "four") else {}
        result = {}
        for state in (["full"] if full else ["cold", "clean", "edited"]):
            if state == "edited":
                change(edits, 1 - i % 2)
            changed = {"clean": (), "edited": edits}.get(state, files)
            result, data = trial(mode, module, files, changed, index, result)
            groups[state].append(data["elapsed_ns"]/1e6)
            samples.append(dict(trial=i+1, state=state, **data))
        del result, index
    record = dict(dataset=ds, mode=mode, robot=robot.__version__, edited=len(edits),
                  label=label if module else None, extension=extension_hashes(module) if module else None,
                  rows=samples)
    with (out / f"{ds}-{mode}.json").open("x", encoding="utf8") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    print(ds, mode, {k: round(median(v), 3) for k, v in groups.items()},
          "MiB", round(max(row["peak_bytes"] for row in samples)/2**20, 2), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("label")
    parser.add_argument("--modes", nargs="+", choices=MODES)
    parser.add_argument("--worker", nargs=2)
    args = parser.parse_args()
    if args.worker:
        worker(args.out, *args.worker, args.label)
        return
    if not args.modes:
        parser.error("Select one or more modes")
    for ref in ("upstream", "spryker", "helsinki"):
        check_ref(ref)
    args.out.mkdir(parents=True, exist_ok=False)
    spec = dict(robot=robot.__version__, datasets={ds: metadata(ds) for ds in DATASETS},
                repeat=10, stride=100, modes=args.modes, stamp=STAMP, label=args.label,
                extension=extension_hashes(load(args.label)))
    with (args.out / "metadata.json").open("x", encoding="utf8") as stream:
        json.dump(spec, stream, indent=2)
        stream.write("\n")
    for ds in DATASETS:
        for mode in args.modes:
            subprocess.run([sys.executable, "-B", __file__, args.out, args.label,
                            "--worker", ds, mode], check=True)


if __name__ == "__main__":
    main()
