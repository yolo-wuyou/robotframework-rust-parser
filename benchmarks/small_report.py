"""Audit and summarize the small-file experiments using only the archived records."""
from collections import Counter
import csv
from pathlib import Path
from statistics import median
import sys

from iterations import BASE, NEXT, ROOT, LABEL, check, isolated, read

SMALL = ROOT / "results/small"
RUNS = ("stream", "handle", "sections")
NAMES = {"python": "Python", "stream": "0.2.1", "handle": "0.2.2", "sections": "0.3.0"}
COLORS = ["#65768c", "#7564ae", "#3983b2", "#007c68"]
FIELDS = ["context", "read", "scan", "consume", "statements", "source_path", "blocks", "config", "validate"]


def verify_extension(name, hashes):
    env = read(NEXT/name/"release/environment.json")
    assert set(hashes) == {"sha256", "adapter_sha256"}
    assert all(env["extension"][k] == value for k, value in hashes.items())


def validate():
    for name in RUNS:
        check(name)
    for ref, version in (("pinned", "7.5.2.dev1"), ("released", "7.5.1")):
        root = SMALL / ("sections-" + ref)
        record = read(root/"summary.json")
        assert record == dict(robot=version, seed=5616, cases=600, comparisons=10800,
                              matching_exceptions=0, mismatches=0)
        assert not (root/"differences.jsonl").read_bytes()
    for ref in ("stream", "python"):
        data = read(SMALL/"before"/(ref+"-profile.json"))
        assert any(r[2] == "get_model" and r[4] == 10000 for r in data)
    assert read(SMALL/"preloaded/summary.json") == dict(
        robot="7.5.2.dev1", comparisons=10000, mismatches=0, matching_exceptions=0)
    assert not (SMALL/"preloaded/differences.jsonl").read_bytes()
    visit = read(SMALL/"validation.json")
    verify_extension("sections", visit["extension"])
    assert visit["dataset"] == read(BASE/"environment.json")["datasets"]["n1000"]
    assert len(visit["rows"]) == 24
    for name in ("python", "sections"):
        times = [r for r in visit["rows"] if r["mode"] == name]
        assert sorted(r["trial"] for r in times) == list(range(1, 13))
        assert min(r["elapsed_ns"] for r in times) > 0
        print(name, "validation", round(median(r["elapsed_ns"] for r in times)/1e6, 4))
    probes = read(SMALL/"stream/metadata-probe.json")
    assert len(probes) == 20 and len({r["checksum"] for r in probes}) == 1
    for name in ("handle", "path"):
        assert sorted(r["trial"] for r in probes if r["mode"] == name) == list(range(1, 11))
        print(name, "probe", round(median(r["elapsed_ns"] for r in probes if r["mode"] == name)/1e6, 3))


def stages(out):
    payload = read(BASE/"environment.json")
    with (out/"stages.csv").open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["version", "elapsed_ns", "read_and_path", *FIELDS])
        for name in RUNS:
            meta = read(SMALL/name/"metadata.json")
            assert meta["dataset"] == payload["datasets"]["n10000"]
            assert meta["wheel"] == name
            verify_extension(name, meta["extension"])
            rows = read(SMALL/name/"stages.json")
            assert sorted(r["trial"] for r in rows) == list(range(1, 11))
            for row in rows:
                assert row["checksum"] == 20000 and all(row[k] > 0 for k in FIELDS)
                assert sum(row[k] for k in FIELDS) <= row["elapsed_ns"]
                row["read_and_path"] = row["read"] + row["source_path"]
            writer.writerow([NAMES[name], *[median(row[k] for row in rows)
                                             for k in ("elapsed_ns", "read_and_path", *FIELDS)]])


def paired(out):
    summary = {}
    datasets = read(BASE/"environment.json")["datasets"]
    with (out/"paired.csv").open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["workload", "dataset", "version", "rounds", "median_ms", "speedup",
                         "p25_ms", "p75_ms", "median_cpu_ms", "paired_wins_over_python"])
        for folder in ("models", "memory", "core"):
            names = ["python", *RUNS] if folder != "core" else ["python", "stream", "sections"]
            n = 16 if len(names) == 4 else 12
            versions = read(SMALL/folder/"extensions.json")
            assert list(versions) == names[1:]
            for name, hashes in versions.items():
                verify_extension(name, hashes)
            for ds in (["n10000"] if folder == "memory" else list(LABEL)):
                data = read(SMALL/folder/(ds+".json"))
                assert data["dataset"] == datasets[ds]
                rows = data["rows"]
                control = "py-core" if folder == "core" else "python"
                expected = read(BASE/f"{ds}-{control}.json")[0]["checksum"]
                assert len(rows) == n * len(names)
                assert all(r["checksum"] == expected and r["elapsed_ns"] > 0 for r in rows)
                for trial in range(1, n+1):
                    assert sorted(r["position"] for r in rows if r["trial"] == trial) == list(range(len(names)))
                values = {}
                for name in names:
                    group = [r for r in rows if r["mode"] == name]
                    assert sorted(r["trial"] for r in group) == list(range(1, n+1))
                    assert Counter(r["position"] for r in group) == {
                        pos: n // len(names) for pos in range(len(names))
                    }
                    times = {r["trial"]: r["elapsed_ns"]/1e6 for r in group}
                    if name == "python":
                        base = times
                    ordered = sorted(times.values())
                    midpoint = len(ordered)//2
                    values[name] = median(ordered)
                    writer.writerow([folder, ds, NAMES[name], n, round(values[name], 5),
                                     round(values["python"]/values[name], 5),
                                     round(median(ordered[:midpoint]), 5), round(median(ordered[midpoint:]), 5),
                                     round(median(r["cpu_ns"] for r in group)/1e6, 5),
                                     sum(times[i] < base[i] for i in times) if name != "python" else ""])
                summary[folder, ds] = values
    return summary


def plot(out, summary):
    chart = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 646" role="img">',
             '<title>End-to-end performance on 10,000 small suites</title>',
             '<rect width="1080" height="646" fill="#f2f6f9"/>',
             '<g font-family="Segoe UI,Arial,sans-serif" fill="#172f44">',
             '<text x="36" y="48" font-size="28" font-weight="bold">10,000 small suites   /   Validated Robot Framework models</text>',
             '<text x="36" y="82" font-size="16">Windows x64    ·    CPython 3.12    ·    Release    ·    16 interleaved trials per build    ·    Median milliseconds</text>']
    for i, (label, title) in enumerate([("models", "From file paths"), ("memory", "From preloaded text")]):
        x = 32 + i * 514
        results = summary[label, "n10000"]
        factor = 350 / max(results.values())
        chart.extend([f'<rect x="{x}" y="110" width="498" height="373" rx="14" fill="#fff"/>',
                      f'<text x="{x+20}" y="150" font-size="21" font-weight="bold">{title}</text>'])
        for p, (key, ms) in enumerate(results.items()):
            y = 189 + p * 75
            chart.extend([f'<text x="{x+20}" y="{y}" font-size="16">{NAMES[key]}</text>',
                          f'<text x="{x+474}" y="{y}" text-anchor="end" font-size="16">{ms:,.2f} ms</text>',
                          f'<rect x="{x+20}" y="{y+11}" width="{factor*ms:.2f}" height="22" rx="4" fill="{COLORS[p]}"/>',
                          f'<text x="{x+474}" y="{y+29}" text-anchor="end" font-size="17" font-weight="bold">{results["python"]/ms:.2f}×</text>'])
    chart.extend(['<text x="36" y="522" font-size="17" font-weight="bold">What changed</text>',
                  '<text x="36" y="552" font-size="16">0.2.2    Reuse open-file metadata and prepare independent language tables.</text>',
                  '<text x="36" y="580" font-size="16">0.3.0    Classify canonical section headers in Rust and specialize traversal for ordinary RF blocks.</text>',
                  '<text x="36" y="617" font-size="14">Shorter bars are faster. Panels have independent scales. Ratios compare to Python in each panel.</text>',
                  '</g></svg>'])
    (out/"small.svg").write_text("\n".join(chart)+"\n", encoding="utf8")


if __name__ == "__main__":
    validate()
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=False)
    stages(dest)
    isolated(dest, RUNS)
    plot(dest, paired(dest))
