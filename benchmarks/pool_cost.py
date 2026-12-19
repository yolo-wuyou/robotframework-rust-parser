"""Isolate the cost of repeating ordered_map on 32 small preloaded suites."""
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns as now

from steps import FileReader, load, metadata, paths, extension_hashes


def run(dest, label):
    module = load(label)
    texts = []
    for path in paths("n1000"):
        with FileReader(path) as reader:
            texts.append(reader.read())
    windows = [texts[i:i+32] for i in range(0, len(texts), 32)]
    expected = module.count_many(texts)
    variants = [("one-call", [texts], 8), ("windows", windows, 8), ("serial", windows, 1)]
    rows = []
    for trial in range(12):
        i = (trial // 2) % len(variants)
        order = variants[i:] + variants[:i]
        for name, groups, threads in order[::(-1 if trial % 2 else 1)]:
            result = []
            start = now()
            for group in groups:
                result.extend(module.count_many(group, threads=threads))
            elapsed = now()-start
            assert expected == result
            rows.append(dict(trial=trial+1, case=name, calls=len(groups), threads=threads,
                             elapsed_ns=elapsed, checksum=sum(result)))
    with dest.open("x", encoding="utf8") as stream:
        json.dump(dict(dataset=metadata("n1000"), extension=extension_hashes(module), rows=rows),
                  stream, indent=2)
        stream.write("\n")
    for name, _, _ in variants:
        print(name, median(r["elapsed_ns"] for r in rows if r["case"] == name)/1e6)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
