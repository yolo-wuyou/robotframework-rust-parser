"""Estimate potential immutable string reuse, never sharing RF Token objects.

Counts logical token positions before semantic dispatch. Object bytes reflect
CPython getsizeof only. They are not measurements of a process RSS reduction.
"""
import csv
from pathlib import Path
import sys

from corpus import RF, paths
sys.path.insert(0, str(RF / "src"))
from robot.utils import FileReader
import robotframework_rust_parser as parser


def run(out):
    if not parser._native.release:
        raise RuntimeError("Requires Release")
    with out.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["dataset", "min_rows", "slots", "eligible", "hits", "object_bytes"])
        for ds in ("helsinki", "spryker", "n10000", "stress"):
            configs = [(minimum, n) for minimum in (1, 16, 64) for n in (8, 16, 32)]
            counts = {k: [0, 0, 0] for k in configs}
            for path in paths(ds):
                with FileReader(path) as reader:
                    text = reader.read()
                raw = list(parser.Tokenizer().tokenize(text))
                size = 1024 if len(text.encode()) > 128 * 1024 else max(1, len(raw))
                for start in range(0, len(raw), size):
                    rows = raw[start:start+size]
                    cache = [None] * 32
                    for row in rows:
                        for index, token in enumerate(row[:32]):
                            value = token.value
                            if value == "    " or not 2 <= len(value.encode()) <= 128:
                                continue
                            hit = cache[index] == value
                            cache[index] = value
                            for key in configs:
                                if len(rows) >= key[0] and index < key[1]:
                                    count = counts[key]
                                    count[0] += 1
                                    if hit:
                                        count[1] += 1
                                        count[2] += sys.getsizeof(value)
            for key, values in counts.items():
                writer.writerow([ds, *key, *values])
            print(ds, counts[16, 16], flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
