"""Verify batches against the public single-file API on all external projects."""
import argparse
from collections import Counter
import json
from pathlib import Path
from differential import (ROOT, ReferenceTokenizer, check_ref, differences,
                          freeze, kind, paths, reference)
import robotframework_rust_parser as candidate
from robot.utils import FileReader


def compare(files, log):
    counts = Counter(files=len(files), comparisons=0, mismatches=0)

    def check(path, label, expected, actual):
        counts["comparisons"] += 1
        if expected != actual:
            counts["mismatches"] += 1
            changes = list(differences(expected, actual))
            record = dict(file=path.relative_to(ROOT).as_posix(), mode=label, changes=changes)
            log.write(json.dumps(record, ensure_ascii=True) + "\n")
            log.flush()

    for start in range(0, len(files), 32):
        chunk = files[start:start+32]
        sources = []
        for path in chunk:
            if kind(path) != "suite":
                raise ValueError("The batch model API accepts suite inputs")
            with FileReader(path) as reader:
                sources.append(reader.read())
        for simple in (False, True):
            tokens = candidate.tokenize_many(sources, data_only=simple, threads=8)
            sizes = candidate.count_many(sources, data_only=simple, threads=8)
            for path, text, rows, n in zip(chunk, sources, tokens, sizes, strict=True):
                original = list(ReferenceTokenizer().tokenize(text, simple))
                check(path, f"tokenize_many/{simple}", freeze(original), freeze(rows))
                check(path, f"count_many/{simple}", sum(map(len, original)), n)
            for parallelism in (1, 8):
                models = candidate.get_models(chunk, data_only=simple, threads=parallelism)
                for path, model in zip(chunk, models, strict=True):
                    check(path, f"get_models/{simple}/{parallelism}",
                          freeze(reference.get_model(path, data_only=simple)), freeze(model))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    check_ref("upstream")
    results = {}
    with (args.output / "differences.jsonl").open("x", encoding="utf8") as log:
        for ds in ("helsinki", "spryker", "n10000"):
            if not ds.startswith("n"):
                check_ref(ds)
            items = paths(ds)
            if not items:
                raise ValueError(ds)
            results[ds] = compare(items, log)
            print(ds, results[ds], flush=True)
    with (args.output / "summary.json").open("x") as f:
        json.dump(results, f, indent=2)
    raise SystemExit(int(any(row["mismatches"] for row in results.values())))
