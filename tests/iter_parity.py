"""Compare ordered model streams with RF, including unexpected ends and exceptions."""
from collections import Counter
from io import StringIO
import json
from pathlib import Path
import sys

from differential import ROOT, check_ref, differences, freeze, kind, outcome, paths, reference, robot
import robotframework_rust_parser as candidate


def snapshot(model, simple):
    if simple:
        return freeze(model)
    buffer = StringIO()
    status = outcome(lambda: model.save(buffer))
    return freeze(model), status, buffer.getvalue()


def compare(files, log):
    counts = Counter(files=len(files), comparisons=0, mismatches=0, matching_exceptions=0)
    assert all(kind(p) == "suite" for p in files)
    for simple in (False, True):
        streams = {threads: candidate.iter_models(iter(files), data_only=simple, threads=threads)
                   for threads in (1, 8)}
        for path in files:
            left = outcome(lambda: snapshot(reference.get_model(path, data_only=simple), simple))
            for threads, stream in streams.items():
                right = outcome(lambda: snapshot(next(stream), simple))
                counts["comparisons"] += 1
                if left != right:
                    counts["mismatches"] += 1
                    log.write(json.dumps(dict(file=path.relative_to(ROOT).as_posix(),
                                              data_only=simple, threads=threads,
                                              changes=list(differences(left, right)))) + "\n")
                    log.flush()
                elif left[0] == "exception":
                    counts["matching_exceptions"] += 1
        for threads, stream in streams.items():
            for extra in stream:
                counts["mismatches"] += 1
                log.write(json.dumps(dict(extra=freeze(extra), data_only=simple, threads=threads)) + "\n")
    return counts


def run(folder):
    assert candidate._native.release
    check_ref("upstream")
    folder.mkdir(parents=True, exist_ok=False)
    results = {}
    with (folder / "differences.jsonl").open("x", encoding="utf8") as log:
        for ds in ("helsinki", "spryker", "n10000", "stress"):
            if ds in ("helsinki", "spryker"):
                check_ref(ds)
            results[ds] = compare(paths(ds), log)
            print(ds, results[ds], flush=True)
    with (folder / "summary.json").open("x", encoding="utf8") as f:
        json.dump(dict(robot=robot.__version__, results=results), f, indent=2)
        f.write("\n")
    return int(any(not row["files"] or row["mismatches"] or row["matching_exceptions"]
                   for row in results.values()))


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
