"""Verify the immutable 0.7.0 measurements and regenerate tables without wheels."""
from collections import Counter
from pathlib import Path
from statistics import median
import sys

from compact_report import (MIB, check_order, hashes, memory, paired, stage_times, write)
from iterations import BASE, NEXT, ROOT, isolated, read
from refresh_report import ms, table, verify_release, verify_runs

DATA = ROOT / "results/budget"
LABELS = ("compact", "budget")
AST_CASES = ("n1000", "helsinki", "spryker", "stress")
LIMITS = {"full": None, "quarter": 4*MIB, "zero": 0}


def deltas(run='budget'):
    for label, version, threads in (("pinned", "7.5.2.dev1", 1), ("released", "7.5.1", 4)):
        for suite, counts in (
            ("manifest", dict(seed=5616, comparisons=2258, added=59, invalidated=1456,
                              modified=210, removed=33)),
            ("budget", dict(seed=715616, comparisons=2580, added=351, invalidated=1273,
                            modified=326, removed=330,
                            caps=[0, 400, 1500, 300, None, 1700, 75, 750, None, 0])),
        ):
            folder = NEXT / run / (suite + "-" + label)
            assert read(folder / "summary.json") == dict(robot=version, threads=threads,
                                                         cycles=100, mismatches=0, **counts)
            assert not (folder / "differences.jsonl").read_bytes()


def cache(directory=DATA, current='budget'):
    dataset = dict(files=64, bytes=16*MIB, seed=5616,
                   sha256="eb049f81cf780b927810607404d26176669d705c4c3f2ed213da093d435ece4c")
    rows = []
    for phase, label in zip(("before", "after"), ("compact", current), strict=True):
        modes = ["full"] if phase == "before" else list(LIMITS)
        for mode in modes:
            root = DATA if phase == "before" else directory
            record = read(root / phase / "cache" / (mode + ".json"))
            assert record["dataset"] == dataset and record["threads"] == 4
            assert record["extension"] == hashes(label) and record["label"] == label
            assert record["limit"] == LIMITS[mode]
            group = record["rows"]
            assert [r["trial"] for r in group] == list(range(1, 13))
            assert Counter(r["position"] for r in group) == {i: 12//len(modes) for i in range(len(modes))}
            stored = 16*MIB if mode == "full" else LIMITS[mode]
            evicted = 64 - stored//(256 * 1024)
            for sample in group:
                for state in ("start", "first", "clean", "cleared"):
                    x = sample[state]
                    assert x["peak"] >= x["rss"] > 0 and x["private"] > 0
                    if state in ("first", "clean"):
                        assert x["elapsed_ns"] > 0 and x["stored"] == stored and x["evicted"] == evicted
                        assert x["parsed"] == (64 if state == "first" else evicted)
            start, first, clean, cleared = [median(r[s]["rss"] for r in group)/MIB
                                            for s in ("start", "first", "clean", "cleared")]
            growth = median(r["clean"]["rss"]-r["start"]["rss"] for r in group)/MIB
            peak = max(r["clean"]["peak"] for r in group)/MIB
            timings = [ms([r[s] for r in group]) for s in ("first", "clean")]
            rows.append([label, mode, len(group), stored/MIB, evicted, start, first, clean, cleared,
                         growth, peak, *timings])
    return rows


def real(directory=DATA, current='budget'):
    results = []
    specs = read(BASE / "environment.json")["datasets"]
    for ds in ("helsinki", "spryker", "n10000"):
        record = read(directory / "after/real" / (ds + ".json"))
        assert record["label"] == current and record["threads"] == 4
        assert record["extension"] == hashes(current) and record["dataset"] == specs[ds]
        rows = record["rows"]
        assert [r["trial"] for r in rows] == list(range(1, 11))
        maximum = rows[0]["unlimited"]["stored"]
        missing = rows[0]["trim"]["evicted"]
        assert 0 < missing < specs[ds]["files"]
        assert len(record["reference_sha256"]) == 64
        for state in ("build", "unlimited", "trim", "limited", "refill", "restored"):
            group = [r[state] for r in rows]
            bounded = state in ("trim", "limited")
            parsed = {"build": specs[ds]["files"], "limited": missing, "refill": missing}.get(state, 0)
            for item in group:
                assert item["parsed"] == parsed and item["source_bytes"] == specs[ds]["bytes"]
                assert item["evicted"] == (missing if bounded else 0)
                assert item["cap"] == (maximum//2 if bounded else None)
                assert item["stored"] == (rows[0]["trim"]["stored"] if bounded else maximum)
                assert 0 < item["stored"] <= (maximum//2 if bounded else maximum)
                assert item["outline_sha256"] == record["reference_sha256"]
                assert item["peak"] >= item["rss"] > 0 and item["elapsed_ns"] > 0
            results.append([ds, state, len(group), parsed, group[0]["cap"], group[0]["stored"],
                            group[0]["evicted"], ms(group), median(r["rss"] for r in group)/MIB,
                            max(r["peak"] for r in group)/MIB])
    return results


def ast_costs(directory=DATA, comparison=LABELS):
    specs = read(BASE / "environment.json")["datasets"]
    checksums = {}
    result = {}
    fields = ("statements", "blocks", "validate", "total")
    for folder, labels in (("before/ast", LABELS[:1]), ("paired-ast", comparison)):
        path = (DATA if folder == "before/ast" else directory) / folder
        assert read(path / "extensions.json") == {n: hashes(n) for n in labels}
        for ds in AST_CASES:
            data = read(path / (ds + ".json"))
            assert data["dataset"] == specs[ds]
            rows = data["rows"]
            assert len(rows) == 12*len(labels)
            for i, row in enumerate(rows):
                trial, position = divmod(i, len(labels))
                assert row["trial"] == trial+1 and row["position"] == position
                assert row["label"] == (labels[::-1] if trial%2 else labels)[position]
                assert row["total"] == sum(row[k] for k in fields[:-1])
                assert all(row[k] > 0 for k in fields)
                assert row["checksum"] == checksums.setdefault(ds, row["checksum"])
                assert row["checksum"][0] == read(BASE / (ds + "-python.json"))[0]["checksum"]
            if len(labels) == 2:
                for field in fields:
                    old, new = [median(r[field] for r in rows if r["label"] == n)/1e6 for n in labels]
                    by_trial = {(r["trial"], r["label"]): r[field] for r in rows}
                    wins = sum(by_trial[i, labels[1]] < by_trial[i, labels[0]] for i in range(1, 13))
                    result[ds, field] = [ds, field, old, new, 100*(1-new/old), wins, 12]
    return result


def repeated_core(pairs):
    root = DATA / "repeat-core"
    assert read(root / "extensions.json") == {n: hashes(n) for n in LABELS}
    for ds in ("n10", "n100", "n1000", "n10000"):
        data = read(root / (ds + ".json"))
        first = read(DATA / "paired-core" / (ds + ".json"))
        assert data["dataset"] == first["dataset"]
        assert all(r["checksum"] == first["rows"][0]["checksum"] and r["cpu_ns"] >= 0 for r in data["rows"])
        py, old, new = check_order(data["rows"], ("python", *LABELS), 24)
        pairs["repeat-core", ds] = ["repeat-core", ds, 24, py, old, new, py/new, old/new]


def preloaded(pairs, directory=DATA, labels=LABELS):
    root = directory / "preloaded-model"
    assert read(root / "extensions.json") == {n: hashes(n) for n in labels}
    data = read(root / "n10000.json")
    assert data["dataset"] == read(BASE / "environment.json")["datasets"]["n10000"]
    assert all(row["checksum"] == 20000 and row["cpu_ns"] >= 0 for row in data["rows"])
    py, old, new = check_order(data["rows"], ("python", *labels), 12)
    pairs["preloaded-model", "n10000"] = ["preloaded-model", "n10000", 12, py, old, new, py/new, old/new]


def chart(out, cache_rows, parts, pairs):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 585" role="img">',
           '<title>Committed payload, unchanged refresh cost and AST timings</title>',
           '<rect width="1160" height="585" fill="#f0f4f7"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" fill="#163044">',
           '<text x="32" y="49" font-size="28" font-weight="bold">Parser 0.7.0   /   Cache limits and AST costs</text>',
           '<text x="32" y="78" font-size="16">Windows x64    ·    CPython 3.12    ·    Release    ·    Medians of 12 trials    ·    Lower is better</text>']
    palette = ("#53697e", "#007866")
    for col, (title, subtitle, records) in enumerate([
            ("Index RSS growth", "MiB above process start, 16 MiB of input",
             [(label, [r[9]]) for label, r in zip(("Unlimited", "4 MiB limit", "Zero limit"), cache_rows[1:], strict=True)]),
            ("Unchanged refresh", "Milliseconds, same index workload",
             [(f'{r[4]} files reparsed', [r[-1]]) for r in cache_rows[1:]]),
            ("AST work", "Milliseconds on 1,000 suites, 0.6 vs 0.7",
             [(label, parts["n1000", key][2:4]) for label, key in
              (("Statements", "statements"), ("Blocks", "blocks"), ("Validation", "validate"))])
    ]):
        x = 24 + col*376
        svg.extend([f'<rect x="{x}" y="104" width="360" height="370" rx="10" fill="white"/>',
                    f'<text x="{x+18}" y="142" font-size="22" font-weight="bold">{title}</text>',
                    f'<text x="{x+18}" y="168" font-size="15">{subtitle}</text>'])
        scale = 248/max(max(v) for _, v in records)
        for j, (label, values) in enumerate(records):
            y = 205 + j*88
            svg.append(f'<text x="{x+18}" y="{y}" font-size="17">{label}</text>')
            for i, value in enumerate(values):
                top = y + 10 + i*22
                fill = palette[i] if col == 2 else palette[int(j != 0)]
                svg.extend([f'<rect x="{x+18}" y="{top}" width="{max(0, value)*scale:.3f}" height="14" rx="2" fill="{fill}"/>',
                            f'<text x="{x+340}" y="{top+13}" text-anchor="end" font-size="15">{value:.2f}</text>'])
    speedup = pairs["paired-model", "n10000"][6]
    svg.extend(['<text x="32" y="513" font-size="16">Each panel has its own scale. The budget limits committed source payloads. Transient reads still affect peak memory.</text>',
                f'<text x="32" y="544" font-size="16">On 10,000 paths without indexing, 0.7 built full models {speedup:.2f}× as fast as RF. AST bars compare 0.6 (gray) and 0.7 (green).</text>',
                '</g></svg>'])
    (out / "budget.svg").write_text("\n".join(svg)+"\n", encoding="utf8")


def main(out):
    verify_release("budget", "0.7.0", 20, 255)
    deltas()
    payload = cache()
    projects = real()
    parts = ast_costs()
    mem = memory(ROOT / "results/compact/after", DATA / "after", LABELS)
    pairs = paired(DATA, LABELS, repeats=("n10", "n100", "n1000", "helsinki"))
    repeated_core(pairs)
    preloaded(pairs)
    stages = stage_times(DATA, LABELS)
    updates = verify_runs([(DATA / "after/budget-refresh", "budget", "budget", ["one", "four", "filter"])])
    assert sum(len(v) for k, v in updates.items() if k[1] == "budget") == 270
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, LABELS)
    write(out, "cache", "label mode trials retained_mib reparsed start_mib first_mib clean_mib cleared_mib "
          "rss_growth_mib peak_mib first_ms clean_ms", payload)
    write(out, "resize", "dataset state trials parsed cap_bytes stored_bytes evicted median_ms rss_mib peak_mib", projects)
    write(out, "ast", "dataset stage compact_ms budget_ms time_saved_pct faster_trials trials", parts.values())
    write(out, "memory", "case label edges trials source_bytes stored_bytes start_mib first_mib clean_mib "
          "cleared_mib rss_growth_mib private_growth_mib peak_mib first_ms clean_ms", mem.values())
    write(out, "stages", "label stage median_ms", stages)
    write(out, "paired", "workload case rounds python_ms compact_ms budget_ms vs_python vs_compact", pairs.values())
    table(out, updates)
    chart(out, payload, parts, pairs)
    print("Verified both RF versions, 48 payload workers, 60 default workers, AST and Release results.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
