"""Summarize the archived isolated and same-interpreter trials, no remeasurement."""
from collections import Counter
import csv
from pathlib import Path
from statistics import median
import sys

from corpus import DATASETS, ROOT
sys.path.insert(0, str(ROOT / "scripts"))
from check_next import BASE, NEXT, check, native, read

LABEL = {"helsinki": "Helsinki", "spryker": "Spryker", "n10000": "10,000 small files",
         "stress": "30,002 lines"}
PALETTE = ["#58687b", "#a394c6", "#6493ca", "#4484a2", "#158e86", "#006450"]


def isolated(root, runs):
    with (root / "iterations.csv").open("x", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["run", "dataset", "mode", "median_ms", "speedup", "peak_rss_mib", "rss_reduction_pct",
                    "p95_ms", "p99_ms", "cpu_pct", "files_s", "lines_s"])
        for ds in DATASETS:
            for mode, ref in (("rs-core", "py-core"), ("rs-model", "python")):
                for name, folder in [("python", BASE), ("v2", ROOT / "results/rust-v2"),
                                     *((k, NEXT / k / "release") for k in runs)]:
                    rows = read(folder / f"{ds}-{ref if name == 'python' else mode}.json")
                    def mid(field):
                        return median(r[field] for r in rows)
                    time = mid("elapsed_ns") / 1e6
                    rss = max(r["peak_rss_bytes"] for r in rows) / 2**20
                    if name == "python":
                        base_time, base_mem = time, rss
                    w.writerow([name, ds, ref, round(time, 4), round(base_time / time, 4),
                                round(rss, 3), round(100 * (1 - rss / base_mem), 3),
                                *[round(mid(key), 5) for key in
                                  ("p95_ms", "p99_ms", "cpu_pct", "files_s", "lines_s")]])
    with (root / "native.csv").open("x", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["run", "case", "v1_us", "v2_us", "candidate_us", "vs_v2"])
        for name in runs:
            samples = native(NEXT / name / "native")
            for case in ["space", "pipes", "continued", "long_chain"]:
                vals = [samples[case, k] for k in ("v1", "v2", "candidate")]
                w.writerow([name, case, *[round(n, 3) for n in vals], round(vals[1]/vals[2], 4)])


def paired(root, runs):
    modes = ["python", "v2", *runs]
    summary = {}
    with (root / "paired-iterations.csv").open("x", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["test", "mode", "trials", "median_ms", "speedup_vs_python", "speedup_vs_v2"])
        for folder in ("paired", "paired-core", "focused"):
            versions = read(NEXT / folder / "extensions.json")
            assert list(versions) == modes[1:]
            for name in runs:
                ext = read(NEXT / name / "release/environment.json")["extension"]
                assert all(ext[k] == v for k, v in versions[name].items())
            files = sorted(p for p in (NEXT / folder).glob("*.json") if p.stem != "extensions")
            assert len(files) == (10 if folder == "focused" else 4)
            for path in files:
                payload = read(path)
                if folder != "focused":
                    assert payload["dataset"] == read(BASE / "environment.json")["datasets"][path.stem]
                data = payload["rows"]
                assert len({r["checksum"] for r in data}) == 1
                assert {r["mode"] for r in data} == set(modes)
                values = {}
                for mode in modes:
                    rows = [r for r in data if r["mode"] == mode]
                    hist = Counter(r["position"] for r in rows)
                    assert set(hist) == set(range(len(modes))) and len(set(hist.values())) == 1
                    assert len(rows) >= 10 and len({r["trial"] for r in rows}) == len(rows)
                    values[mode] = median(r["elapsed_ns"] for r in rows) / 1e6
                label = path.stem + ("-core" if folder == "paired-core" else "")
                summary[label] = values
                for mode, ms in values.items():
                    w.writerow([label, mode, len(rows), round(ms, 4),
                                round(values["python"]/ms, 4), round(values["v2"]/ms, 4)])
                print(label, " ".join(f"{v:.3f}" for v in values.values()))
    return modes, summary


def plot(path, modes, results):
    # Normalize each panel to its own Python median. Label actual times.
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 666" role="img">',
           '<title>Validated RF model latency, milliseconds per full corpus</title>',
           '<rect width="100%" height="100%" fill="#f6f8fa"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" fill="#172b40">',
           '<text x="32" y="44" font-size="26" font-weight="bold">Robot Framework   /   Full model latency</text>',
           '<text x="32" y="76" font-size="16">Windows x64   ·   CPython 3.12   ·   Release   ·   Interleaved medians in ms   ·   Shorter is faster</text>']
    for idx, (ds, label) in enumerate(LABEL.items()):
        x, y = 28 + 512 * (idx % 2), 102 + 260 * (idx // 2)
        svg.extend([f'<rect x="{x}" y="{y}" width="490" height="245" rx="12" fill="white"/>',
                    f'<text x="{x+18}" y="{y+34}" font-size="19" font-weight="bold">{label}</text>'])
        values = results[ds]
        for i, mode in enumerate(modes):
            ms = values[mode]
            top = y + 56 + 29*i
            width = 240 * ms/max(values.values())
            svg.extend([f'<text x="{x+18}" y="{top+13}" font-size="15">{mode}</text>',
                        f'<rect x="{x+108}" y="{top}" width="{width:.2f}" height="16" rx="3" fill="{PALETTE[i]}"/>',
                        f'<text x="{x+470}" y="{top+13}" font-size="14" text-anchor="end">{ms:.2f}   ({values["python"]/ms:.2f}×)</text>'])
    svg.append('<text x="32" y="646" font-size="14">Bar scales vary by panel. Ratios use the Python median on the same inputs. Includes reading and validation.</text></g></svg>')
    path.write_text("\n".join(svg) + "\n", encoding="utf8")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    runs = sys.argv[2:]
    for item in runs:
        check(item)
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, runs)
    plot(out / "iterations.svg", *paired(out, runs))
