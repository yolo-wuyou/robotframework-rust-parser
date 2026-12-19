"""Diagnostic only. Compare normal GC with an isolated GC-off process scope."""
import csv
from pathlib import Path
import gc
from statistics import median
import sys
from time import perf_counter_ns as clock

from steps import load, paths, FileReader


def probe(out, name):
    tokenizer = load(name).Tokenizer()
    with out.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["case", "trial", "gc", "elapsed_ns", "gen0", "gen1", "gen2", "checksum"])
        for ds in ("spryker", "stress"):
            texts = []
            for path in paths(ds):
                with FileReader(path) as reader:
                    texts.append(reader.read())
            expected = None
            times = {True: [], False: []}
            try:
                for trial in range(10):
                    for enabled in [(trial % 2 == 0), (trial % 2 == 1)]:
                        gc.collect()
                        (gc.enable if enabled else gc.disable)()
                        before = gc.get_stats()
                        start = clock()
                        total = sum(sum(map(len, tokenizer.tokenize(text))) for text in texts)
                        elapsed = clock() - start
                        after = gc.get_stats()
                        counts = [b["collections"] - a["collections"] for a, b in zip(before, after)]
                        if expected is None:
                            expected = total
                        assert expected == total
                        writer.writerow([ds, trial, enabled, elapsed, *counts, total])
                        times[enabled].append(elapsed / 1e6)
            finally:
                gc.enable()
            print(name, ds, {k: round(median(v), 2) for k, v in times.items()})


if __name__ == "__main__":
    probe(Path(sys.argv[1]), sys.argv[2])
