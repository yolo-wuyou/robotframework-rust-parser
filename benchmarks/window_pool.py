"""Same token conversion cost with and without reusing a window's Rayon pool."""
import gc
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns as now, process_time_ns

from steps import FileReader, load, metadata, paths, extension_hashes


def measure(module, groups, mode):
    gc.collect()
    checks = []
    cpu = process_time_ns()
    start = now()
    threads = 1 if mode == "serial" else 8
    pool = module._native.WindowPool(threads) if mode == "reuse" else None
    for texts in groups:
        rows = module._factory.scan_many(texts, False, True, threads, pool)
        checks.extend(sum(map(len, lines)) for lines, hints in rows)
        del rows
    del pool
    elapsed = now() - start
    return checks, elapsed, process_time_ns() - cpu


def run(out, label):
    module = load(label)
    texts = []
    for path in paths("n1000"):
        with FileReader(path) as reader:
            texts.append(reader.read())
    windows = [texts[i:i+32] for i in range(0, len(texts), 32)]
    expected = module.count_many(texts)
    rows = []
    variants = ["fresh", "reuse", "serial"]
    for trial in range(12):
        offset = trial // 2 % 3
        order = variants[offset:] + variants[:offset]
        for position, mode in enumerate(order[::(-1 if trial % 2 else 1)]):
            checks, elapsed, cpu = measure(module, windows, mode)
            assert checks == expected
            rows.append(dict(trial=trial+1, position=position, mode=mode, elapsed_ns=elapsed,
                             cpu_ns=cpu, checksum=sum(checks)))
    with out.open("x", encoding="utf8") as f:
        json.dump(dict(dataset=metadata("n1000"), extension=extension_hashes(module),
                       window=32, rows=rows), f, indent=2)
        f.write("\n")
    for mode in variants:
        print(mode, median(r["elapsed_ns"] for r in rows if r["mode"] == mode)/1e6)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
