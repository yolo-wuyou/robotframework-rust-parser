"""Summarize raw trials without updating them."""
import gzip
import json
from pathlib import Path
from statistics import median
import sys


def load(p):
    return json.loads(p.read_text(encoding="utf8"))


def series(root, ds, mode, cache="off"):
    path = root / f"{ds}-{mode}.json"
    rows = [r for r in load(path) if r["cache"] == cache]
    if len(rows) < 10 or len({r["checksum"] for r in rows}) != 1:
        raise ValueError(path)
    with gzip.open(str(path)[:-5] + ".ns.json.gz", "rt") as file:
        latency = json.load(file)
    count = load(root / "environment.json")["datasets"][ds]["files"]
    assert len(latency) == len(load(path))
    assert all(len(row) == (0 if mode in ("rs-one", "rs-many") else count) for row in latency)
    values = {k: median(r[k] for r in rows) for k in rows[0]
              if k not in ("cache", "stages_ns") and rows[0][k] is not None}
    values["peak_rss_bytes"] = max(r["peak_rss_bytes"] for r in rows)
    values["stages"] = {k: median(r["stages_ns"][k] for r in rows) / 1e6 for k in rows[0]["stages_ns"]}
    return values


def inspect(root):
    meta = load(root / "environment.json")
    print(root, meta["timestamp"])
    if (root / "startup_ns.json").exists():
        print("startup ms", median(load(root / "startup_ns.json")) / 1e6)
    for ds in meta["datasets"]:
        for mode in meta["modes"]:
            if not (root / f"{ds}-{mode}.json").exists():
                continue
            if mode.endswith("profile"):
                for row in load(root / f"{ds}-{mode}.json")[:12]:
                    print(*row[:5], round(row[5], 4), round(row[6], 4))
                continue
            for state in (["cold", "hot"] if mode == "cache" else ["off"]):
                r = series(root, ds, mode, state)
                print(ds, mode, state, f"{r['elapsed_ns']/1e6:.3f}ms",
                      f"{r['peak_rss_bytes']/2**20:.2f}MiB", int(r['checksum']),
                      {k: round(v, 2) for k, v in r["stages"].items()})


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        inspect(Path(folder))
