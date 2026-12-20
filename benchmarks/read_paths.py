"""Compare binary reads and regular-file checks on known suite paths only."""
import json
import os
from pathlib import Path
from stat import S_ISREG
from statistics import median
import sys
from time import perf_counter_ns

from corpus import paths
from steps import load


def run(out, label):
    package = load(label)
    lexer = package._Lexer(package.SuiteFileContext(), False)
    files = paths("n1000")
    read = package._read_model_source
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)

    def original(path):
        text, regular = read(lexer, path)
        assert regular is path
        return text

    def direct(path):
        with open(str(path), "rb", buffering=0) as f:
            raw = f.read()
            assert S_ISREG(os.fstat(f.fileno()).st_mode)
        return raw.decode("utf8").removeprefix("\ufeff").replace("\r\n", "\n")

    def sized(path):
        fd = os.open(str(path), flags)
        try:
            info = os.fstat(fd)
            assert S_ISREG(info.st_mode)
            raw = os.read(fd, info.st_size + 1)
            assert len(raw) == info.st_size
        finally:
            os.close(fd)
        return raw.decode("utf8").removeprefix("\ufeff").replace("\r\n", "\n")

    modes = [original, direct, sized]
    expected = [original(p) for p in files]
    rows = []
    for trial in range(12):
        offset = trial // 2 % len(modes)
        order = modes[offset:] + modes[:offset]
        if trial % 2:
            order.reverse()
        for pos, mode in enumerate(order):
            start = perf_counter_ns()
            result = [mode(p) for p in files]
            elapsed = perf_counter_ns() - start
            assert result == expected
            rows.append(dict(trial=trial+1, position=pos, mode=mode.__name__,
                             elapsed_ns=elapsed, checksum=sum(map(len, result))))
    with out.open("x", encoding="utf8") as f:
        json.dump(dict(label=label, files=len(files), rows=rows), f, indent=2)
        f.write("\n")
    print({m.__name__: median(r["elapsed_ns"] for r in rows if r["mode"] == m.__name__) / 1e6
           for m in modes}, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
