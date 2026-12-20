"""Audit the complete 0.8.1 run and reproduce every table using the standard library."""
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median
import sys

from budget_report import deltas
from compact_report import hashes, write
from iterations import BASE, NEXT, ROOT, isolated, read
from refresh_report import verify_release
from staging_report import heavy, projects

DATA = ROOT / "results/windows"
LABELS = ("staging", "windows")
DATASETS = read(BASE / "environment.json")["datasets"]


def parity(label="windows", version="0.8.1", total=624155):
    verify_release(label, version, 25, 269)
    deltas(label)
    folder = NEXT / label
    for ref, threads in (("pinned", 1), ("released", 4)):
        spill = read(folder / f"spill-{ref}/summary.json")
        assert spill == read(folder / f"index-{ref}/summary.json")
        staged = read(folder / f"staging-{ref}/summary.json")
        assert staged["robot"] == spill["robot"] and staged["threads"] == threads
        assert (staged["cycles"], staged["seed"]) == (100, 801715)
        assert staged["caps"] == [0, 400, 1500, 300, None, 1700, 75, 750, None, 0]
        assert (staged["added"], staged["removed"]) == (356, 335)
        # Timed admission may change which entries get rebuilt between runs.
        events = sum(staged[k] for k in ("added", "removed", "modified", "invalidated"))
        assert staged["comparisons"] == events + 4*staged["cycles"]
    counts = []
    for path in sorted(folder.glob("*/summary.json")):
        data = read(path)
        rows = [data] if "comparisons" in data else data.get("results", data).values()
        assert not (path.parent / "differences.jsonl").read_bytes()
        assert all(not r["mismatches"] for r in rows)
        counts.append((path.parent.name, sum(r["comparisons"] for r in rows), 0))
    assert len(counts) == 18 and sum(c for _, c, _ in counts) == total
    return counts


def scans():
    result = []
    for phase, labels in (("before-staging", LABELS[:1]), ("paired-windows", LABELS)):
        record = read(DATA / phase / "windows.json")
        assert record["dataset"] == DATASETS["n1000"]
        assert record["extensions"] == {label: hashes(label) for label in labels}
        total = record["dataset"]["bytes"]
        assert len(record["samples"]) == 12 * 8 * len(labels)
        for threads, limit, label, disk in product((1, 4), (total, 0), labels, (False, True)):
            rows = [r for r in record["samples"]
                    if (r["threads"], r["limit"], r["label"], r["disk"]) ==
                    (threads, limit, label, disk)]
            assert [r["trial"] for r in rows] == list(range(12))
            # Each forward/reverse pair balances early and late positions.
            width = 2*len(labels)
            assert all(a["position"] + b["position"] == width-1
                       for a, b in zip(rows[::2], rows[1::2]))
            staged = total-limit if disk else 0
            assert all(r["staged"] == staged for r in rows)
            fields = ("scan_ns", "replay_ns", "finish_ns")
            assert all(r[key] > 0 for r in rows for key in fields)
            result.append((phase, label, threads, limit, disk, staged, len(rows),
                           *(median(r[key] for r in rows)/1e6 for key in fields)))
    return result


def edits():
    result = []
    for ds, edges, direct, impacted in (("helsinki", 173, 26, 40), ("spryker", 3946, 721, 967)):
        record = read(DATA / "edit-windows" / (ds + ".json"))
        assert record["dataset"] == DATASETS[ds]
        assert record["extension"] == hashes("windows") and record["label"] == "windows"
        assert record["threads"] == 4
        graph = record["imports"]
        assert (graph["edges"], graph["direct"], graph["affected"]) == (edges, direct, impacted)
        assert len(record["rows"]) == 48
        digests = {}
        required = dict(build=record["dataset"]["files"], leaf=1, repeat=1,
                        resource=impacted, idle=0)
        for mode in ("python", "full", "size", "cost"):
            group = [r for r in record["rows"] if r["mode"] == mode]
            assert Counter(r["position"] for r in group) == dict.fromkeys(range(4), 3)
            assert [r["trial"] for r in group] == list(range(12))
            assert all([s["state"] for s in r["samples"]] == list(required) for r in group)
            for i, (state, minimum) in enumerate(required.items()):
                rows = [r["samples"][i] for r in group]
                for row in rows:
                    assert row["elapsed_ns"] > 0 and row["required"] == minimum
                    assert row["digest"] == digests.setdefault(state, row["digest"])
                    if mode in ("size", "cost") and i:
                        assert minimum <= row["parsed"] <= required["build"]
                        assert row["stored"] <= row["cap"] == group[0]["samples"][0]["stored"]//2
                    else:
                        assert row["cap"] is None and row["parsed"] == minimum and not row["staged"]
                    if mode == "cost":
                        assert 0 <= row["rebuild_ns"] <= row["elapsed_ns"]
                    else:
                        assert row["rebuild_ns"] is None
                result.append((ds, mode, state, len(rows), minimum,
                               *(median(r[k] for r in rows) for k in ("parsed", "stored", "staged")),
                               median(r["elapsed_ns"] for r in rows)/1e6,
                               median(r["rebuild_ns"] for r in rows)/1e6 if mode == "cost" else ""))
        assert len(set(digests.values())) == 4 and digests["idle"] == digests["resource"]
    return result


def chart(out, windows, sessions):
    scans_by_mode = {(r[1], r[3], r[4]): r[7] for r in windows
                     if r[0] == "paired-windows" and r[2] == 4}
    edits_by_mode = {(r[0], r[1], r[2]): r[8] for r in sessions}
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 498" role="img">',
           '<title>Scan latency and exact-cache edit speedups in two public projects</title>',
           '<rect width="1080" height="498" fill="#f5f7fa"/>',
           '<g fill="#122f43" font-family="Segoe UI,Arial,sans-serif">',
           '<text x="34" y="47" font-size="26" font-weight="700">Robot Framework   /   Incremental indexing</text>',
           '<text x="34" y="76" font-size="16">Windows x64 · CPython 3.12 · Release · 12 interleaved trials · median</text>']
    total = DATASETS["n1000"]["bytes"]
    left = [(title, [scans_by_mode[label, cap, disk] for label in LABELS])
            for title, cap, disk in (("Full quota, no staging", total, False),
                                     ("Full quota, staging enabled", total, True),
                                     ("Zero quota, no staging", 0, False),
                                     ("Zero quota, all inputs staged", 0, True))]
    right = [(title, [edits_by_mode[ds, "python", state] / edits_by_mode[ds, "full", state]
                      for ds in ("helsinki", "spryker")])
             for title, state in (("Build", "build"), ("One leaf edit", "leaf"),
                                  ("High-fanout resource edit", "resource"), ("No change", "idle"))]
    for col, (title, note, items, colors, unit) in enumerate((
        ("1,000 files · native scan", "0.8.0 (gray) vs 0.8.1 (green) · lower is better",
         left, ("#8190a3", "#00766b"), " ms"),
        ("Edit speedup vs Python byte cache", "Helsinki (blue) and Spryker (gold) · full caches",
         right, ("#27659a", "#ae620a"), "×"),
    )):
        x = 24+col*524
        svg.extend([f'<rect x="{x}" y="100" rx="12" width="508" height="372" fill="white"/>',
                    f'<text x="{x+22}" y="138" font-size="21" font-weight="600">{title}</text>',
                    f'<text x="{x+22}" y="163" font-size="15">{note}</text>'])
        scale = 356 / max(max(pair) for _, pair in items)
        for i, (label, pair) in enumerate(items):
            y = 199 + i*67
            svg.append(f'<text x="{x+22}" y="{y}" font-size="15">{label}</text>')
            for j, value in enumerate(pair):
                top = y + 7 + j*18
                svg.append(f'<rect x="{x+22}" y="{top}" width="{value*scale:.3f}" height="12" rx="2" fill="{colors[j]}"/>')
                svg.append(f'<text x="{x+480}" text-anchor="end" y="{top+11}" font-size="14">{value:.2f}{unit}</text>')
    svg.append('</g></svg>')
    (out / "windows.svg").write_text("\n".join(svg)+"\n", encoding="utf8")


def main(out):
    counts, windows, sessions = parity(), scans(), edits()
    phases = [(ROOT / "results" / name / ("after-" + name), name) for name in LABELS]
    memory = heavy([(p, name, ("memory", "scratch")) for p, name in phases])
    real, costs = projects([(p, name, ("memory", "cost", "both")) for p, name in phases])
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, LABELS)
    write(out, "parity", "suite comparisons mismatches", counts)
    write(out, "scan", "phase label threads cap staging staged_bytes trials scan_ms replay_ms finish_ms", windows)
    write(out, "edits", "dataset mode state trials required parsed stored_bytes staged_bytes median_ms model_ms", sessions)
    write(out, "heavy", "label mode state trials parsed stored_mib evicted staged_mib "
          "first_growth_mib mid_growth_mib rss_mib peak_mib median_ms", memory)
    write(out, "projects", "dataset label mode state trials parsed stored_bytes evicted staged_bytes "
          "median_ms rss_mib peak_mib", real)
    write(out, "costs", "dataset label files total_bytes total_ms median_file_ms p90_file_ms max_file_ms", costs)
    chart(out, windows, sessions)
    print("Verified 0.8.1 scan windows, public import replays, memory and compatibility.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
