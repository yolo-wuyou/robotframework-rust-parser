"""Match all file roles, fresh and forced rebuilds, removals and rollback."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from differential import ROOT, check_ref, differences, kind, outcome, paths, reference, robot
from iter_parity import snapshot
import robotframework_rust_parser as candidate


GETTERS = {"suite": reference.get_model, "resource": reference.get_resource_model,
           "init": reference.get_init_model}


def compare(ds, log, scratch=None):
    files = paths(ds)
    counts = Counter(files=len(files), comparisons=0, mismatches=0,
                     matching_exceptions=0, clean_files=0, removed_files=0)

    def check(path, operation, expected, actual):
        if expected == actual:
            return
        counts["mismatches"] += 1
        log.write(json.dumps(dict(file=path.relative_to(ROOT).as_posix(), operation=operation,
                                  changes=list(differences(expected, actual))), default=str) + "\n")
        log.flush()

    for simple, curdir in [(False, None), (True, "/tmp/source")]:
        index = candidate.ProjectIndex(threads=4, data_only=simple, curdir=curdir,
                                       staging_dir=scratch, cache_policy="cost" if scratch else "size")
        for start in range(0, len(files), 64):
            chunk = files[start:start+64]
            if scratch:
                index.max_cache_bytes = 0
            valid = []
            for path in chunk:
                try:
                    path.read_bytes().decode("utf8")
                except UnicodeDecodeError:
                    expected = outcome(lambda: GETTERS[kind(path)](path, simple, curdir))
                    actual = outcome(lambda: list(index.update([path])))
                    counts["comparisons"] += 1
                    check(path, "decoding", expected, actual)
                    if expected == actual and expected[0] == "exception":
                        counts["matching_exceptions"] += 1
                    check(path, "rollback", 0, len(index))
                    if scratch:
                        check(path, "rollback cleanup", [], list(scratch.iterdir()))
                else:
                    valid.append(path)
            if not valid:
                continue
            for event in ("added", "invalidated"):
                forced = valid if event == "invalidated" else ()
                stream = index.update(valid, invalidated=forced)
                for path in valid:
                    original = GETTERS[kind(path)]
                    expected = outcome(lambda: (event, path, snapshot(original(path, simple, curdir), simple)))

                    def capture():
                        change = next(stream)
                        return change.kind, change.path, snapshot(change.model, simple)

                    actual = outcome(capture)
                    counts["comparisons"] += 1
                    check(path, f"{event}/{simple}", expected, actual)
                check(valid[0], "no extras", [], [c.path for c in stream])
                if scratch:
                    check(valid[0], "cleanup", [], list(scratch.iterdir()))
                    check(valid[0], "cost timings", (len(valid), True),
                          (len(index.rebuild_ns), all(ns > 0 for ns in index.rebuild_ns)))
                    if event == "added":
                        check(valid[0], "zero budget", 0, index.stored_bytes)
                        check(valid[0], "spill", any(p.stat().st_size for p in valid),
                              index.staged_bytes > 0)
                        index.max_cache_bytes = None
                    else:
                        check(valid[0], "refill", (0, 0), (index.evicted_files, index.staged_bytes))
            check(valid[0], "unchanged after reordering", [],
                  [c.path for c in index.update(reversed(valid))])
            counts["clean_files"] += len(valid)
            check(valid[0], "removal order", [("removed", p, True) for p in reversed(valid)],
                  [(c.kind, c.path, c.model is None) for c in index.update([])])
            counts["removed_files"] += len(valid)
    return counts


def run(directory, staging=False):
    assert candidate._native.release
    check_ref("upstream")
    directory.mkdir(parents=True, exist_ok=False)
    scratch = Path(tempfile.mkdtemp(dir=ROOT / '.local')) if staging else None
    results = {}
    with (directory / "differences.jsonl").open("x", encoding="utf8") as log:
        for ds in ("helsinki", "spryker", "upstream", "n10000", "stress"):
            if ds in ("helsinki", "spryker"):
                check_ref(ds)
            results[ds] = compare(ds, log, scratch)
            print(ds, results[ds], flush=True)
    with (directory / "summary.json").open("x", encoding="utf8") as f:
        json.dump(dict(robot=robot.__version__, results=results), f, indent=2)
        f.write("\n")
    return int(any(not row["files"] or row["mismatches"] for row in results.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--staging", action="store_true")
    opts = parser.parse_args()
    raise SystemExit(run(opts.directory, opts.staging))
