"""Regenerate v0.6.0 tables and verify the original data without a local installation."""
from collections import Counter
import csv
from pathlib import Path
from statistics import median
import sys

from iterations import BASE, NEXT, ROOT, isolated, read
from refresh_report import ms, table, verify_release, verify_runs

DATA = ROOT / "results/compact"
LABELS = ("refresh", "compact")
CASES = {"flat": ("n10000", 0), "imports": ("n10000", 79936), "large": ("spryker", 0)}
MIB = 2**20


def hashes(label):
    env = read(NEXT / label / "release/environment.json")
    return {k: v for k, v in env["extension"].items() if k.endswith("sha256")}


def write(out, name, columns, rows):
    with (out / (name + ".csv")).open("x", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(columns.split())
        for row in rows:
            writer.writerow(round(v, 6) if isinstance(v, float) else v for v in row)


def memory(before=DATA/"before", after=DATA/"after", labels=LABELS):
    datasets = read(BASE / "environment.json")["datasets"]
    result = {}
    for case, (ds, edges) in CASES.items():
        spec = datasets[ds]
        for folder, label in zip((before, after), labels, strict=True):
            record = read(folder / "memory" / (case + ".json"))
            assert record["label"] == label and record["extension"] == hashes(label)
            assert record["threads"] == 4 and record["case"] == case
            assert record["dataset"] == spec and record["edges"] == edges
            rows = record["rows"]
            assert [r["trial"] for r in rows] == list(range(1, 11))
            for r in rows:
                for state in ("start", "first", "clean", "cleared"):
                    assert r[state]["peak"] >= r[state]["rss"] > 0 and r[state]["private"] > 0
                for state in ("first", "clean"):
                    x = r[state]
                    assert x["source_bytes"] == spec["bytes"] and x["elapsed_ns"] > 0
                    assert x["parsed"] == (spec["files"] if state == "first" else 0)
                    if label != "refresh":
                        assert 0 < x["stored_bytes"] <= x["source_bytes"]
                assert r["clean"]["sections"] == 0
            assert len({r["first"]["sections"] for r in rows}) == 1
            sections = rows[0]["first"]["sections"]
            assert sections == read(BASE / (ds + "-python.json"))[0]["checksum"]
            sizes = {r[s].get("stored_bytes", spec["bytes"]) for r in rows for s in ("first", "clean")}
            assert len(sizes) == 1
            start, first, clean, cleared = (median(r[s]["rss"] for r in rows) / MIB
                                            for s in ("start", "first", "clean", "cleared"))
            growth, private = (median(r["clean"][key] - r["start"][key] for r in rows) / MIB
                               for key in ("rss", "private"))
            peak = max(r["clean"]["peak"] for r in rows) / MIB
            times = [ms([r[s] for r in rows]) for s in ("first", "clean")]
            result[case, label] = [case, label, edges, 10, spec["bytes"], sizes.pop(),
                                   start, first, clean, cleared, growth, private, peak, *times]
    return result


def check_order(rows, names, trials):
    assert len(rows) == len(names)*trials and len({r["checksum"] for r in rows}) == 1
    positions = [(r["trial"], r["position"]) for r in rows]
    assert positions == [(i, p) for i in range(1, trials+1) for p in range(len(names))]
    assert all(r["elapsed_ns"] > 0 for r in rows)
    times = []
    for name in names:
        group = [r for r in rows if r["mode"] == name]
        assert [r["trial"] for r in group] == list(range(1, trials + 1))
        assert Counter(r["position"] for r in group) == {p: trials//len(names) for p in range(len(names))}
        times.append(ms(group))
    return times


def paired(data_root=DATA, labels=LABELS, repeats=("helsinki", "n1000", "stress")):
    spec = read(BASE / "environment.json")["datasets"]
    result = {}
    folders = ["paired-model", "paired-core", "focused"]
    if repeats:
        folders.append("repeat-model")
    for folder in folders:
        root = data_root / folder
        assert read(root / "extensions.json") == {label: hashes(label) for label in labels}
        source = "paired-model" if folder == "repeat-model" else folder
        trials = 24 if folder == "repeat-model" else 12
        if folder == "focused":
            cases = sorted(p.stem for p in (ROOT / "results/refresh/focused").glob("*-*.json"))
            assert len(cases) == 10
        elif folder == "repeat-model":
            cases = repeats
        else:
            cases = list(spec)
        assert {p.stem for p in root.glob("*.json")} == {*cases, "extensions"}
        for ds in cases:
            data = read(root / f"{ds}.json")
            old = read(ROOT / "results/refresh" / source / f"{ds}.json")
            assert data["dataset"] == old["dataset"]
            if folder != "focused":
                assert data["dataset"] == spec[ds]
            rows = data["rows"]
            assert all(r["cpu_ns"] >= 0 and r["checksum"] == old["rows"][0]["checksum"] for r in rows)
            py, prev, new = check_order(rows, ("python", *labels), trials)
            result[folder, ds] = [folder, ds, trials, py, prev, new, py/new, prev/new]
    return result


def stages():
    probes = read(DATA / "before/paths.json")
    assert probes["label"] == "refresh" and probes["files"] == 1000
    check_order(probes["rows"], ("original", "direct", "sized"), 12)
    return stage_times(DATA, LABELS)


def stage_times(directory, labels, before=None):
    result = []
    spec = read(BASE / "environment.json")["datasets"]["n10000"]
    for phase, label in zip(("before", "after"), labels, strict=True):
        folder = before if phase == "before" and before else directory / phase / "small"
        meta = read(folder / "metadata.json")
        assert meta["extension"] == hashes(label) and meta["dataset"] == spec and meta["wheel"] == label
        data = read(folder / "stages.json")
        assert [row["trial"] for row in data] == list(range(1, 11))
        assert all(row["checksum"] == 20000 for row in data)
        for key in ("context", "read", "scan", "consume", "statements", "source_path",
                    "blocks", "config", "validate", "elapsed_ns"):
            result.append((label, key, median(row[key] for row in data) / 1e6))
    return result

def chart(out, mem, pairs):
    bars = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1140 590" role="img">',
            '<title>Index working set and small-file model benchmarks on Windows</title>',
            '<rect width="1140" height="590" fill="#f3f6fa"/>',
            '<g font-family="Segoe UI,Arial,sans-serif" fill="#172f45">',
            '<text x="36" y="48" font-size="26" font-weight="bold">Index memory and full model parsing</text>',
            '<text x="36" y="80" font-size="16">Windows x64   /   CPython 3.12   /   RF 7.5.2.dev1   /   Release</text>']
    colors = ("#68758a", "#00776d")
    for i, version in enumerate(("0.5.0", "0.6.0")):
        x = 852 + i*128
        bars.extend([f'<rect x="{x}" y="37" width="20" height="12" rx="2" fill="{colors[i]}"/>',
                     f'<text x="{x+28}" y="49" font-size="18">{version}</text>'])
    for column, (title, subtitle, metric) in enumerate([
        ("Index RSS growth", "Median MiB above loaded inputs, 10 fresh processes", 10),
        ("Peak working set", "Maximum MiB across 10 fresh processes", 12),
        ("Full model speedup", "Relative to RF, 12 interleaved rounds", None),
    ]):
        x = 24 + 370*column
        bars.extend([f'<rect x="{x}" y="106" width="352" height="396" rx="10" fill="white"/>',
                     f'<text x="{x+16}" y="141" font-size="21" font-weight="bold">{title}</text>',
                     f'<text x="{x+16}" y="167" font-size="13">{subtitle}</text>'])
        if metric is None:
            values = []
            for ds in ("n100", "n1000", "n10000"):
                _, _, _, py, prev, current, *_ = pairs["paired-model", ds]
                values.append((f"{int(ds[1:]):,} suites", [py/prev, py/current]))
        else:
            values = [(title, [mem[ds, label][metric] for label in LABELS])
                      for ds, title in zip(CASES, ("10,000 flat", "10,000 with 79,936 edges", "Spryker"), strict=True)]
        scale = 244 / max(max(v) for _, v in values)
        for row, (label, numbers) in enumerate(values):
            y = 205 + row*99
            bars.append(f'<text x="{x+16}" y="{y}" font-size="16">{label}</text>')
            for i, value in enumerate(numbers):
                top = y + 10 + 24*i
                unit = "×" if metric is None else ""
                bars.extend([f'<rect x="{x+16}" y="{top}" width="{value*scale:.3f}" height="15" rx="2" fill="{colors[i]}"/>',
                             f'<text x="{x+332}" y="{top+14}" text-anchor="end" font-size="16">{value:.2f}{unit}</text>'])
    bars.extend(['<text x="36" y="540" font-size="15">Index workers use four readers. RSS growth includes allocator and runtime overhead. Lower memory is better.</text>',
                 '<text x="36" y="565" font-size="15">Model speedup compares path-to-validated-File calls without an index. Higher is better. Each panel uses its own scale.</text>',
                 '</g></svg>'])
    (out / "compact.svg").write_text("\n".join(bars) + "\n", encoding="utf8")


def main(out):
    verify_release("compact", "0.6.0", 17, 234)
    for ref, version, threads in (("pinned", "7.5.2.dev1", 1), ("released", "7.5.1", 4)):
        folder = DATA / ("manifest-" + ref)
        assert read(folder / "summary.json") == dict(
            robot=version, seed=5616, cycles=100, threads=threads, comparisons=2258,
            added=59, invalidated=1456, modified=210, removed=33, mismatches=0)
        assert not (folder / "differences.jsonl").read_bytes()
    mem = memory()
    pairs = paired()
    parts = stages()
    updates = verify_runs([(DATA / "after/compact-refresh", "compact", "compact", ["one", "four", "filter"])])
    assert sum(len(v) for k, v in updates.items() if k[1] == "compact") == 270
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, LABELS)
    write(out, "memory", "case label edges trials source_bytes stored_bytes start_mib first_mib clean_mib "
          "cleared_mib rss_growth_mib private_growth_mib peak_mib first_ms clean_ms", mem.values())
    write(out, "paired", "workload case rounds python_ms refresh_ms compact_ms vs_python vs_refresh", pairs.values())
    write(out, "stages", "label stage median_ms", parts)
    table(out, updates)
    chart(out, mem, pairs)
    print("Verified 60 index workers, 27 paired cases, 270 new refresh results and the Release measurement archive.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
