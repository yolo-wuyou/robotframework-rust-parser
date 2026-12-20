"""Verify the immutable 0.8.0 staging measurements and regenerate tables without wheels."""
from collections import Counter
from pathlib import Path
from statistics import median
import sys

from budget_report import deltas
from compact_report import MIB, hashes, write
from iterations import NEXT, ROOT, isolated, read
from refresh_report import verify_release

DATA = ROOT / "results/staging"
REAL = ("helsinki", "spryker", "n1000")
STATES = ("cold", "edited", "clean")
PROJECT_STATES = ("build", "limited", "again", "refill", "restored")


def staging_deltas():
    deltas("staging")
    for label, version, threads, comps, inv, mod in (
        ("pinned", "7.5.2.dev1", 1, 2662, 1251, 320),
        ("released", "7.5.1", 4, 2660, 1246, 323),
    ):
        folder = NEXT / "staging" / ("staging-" + label)
        assert read(folder / "summary.json") == dict(
            robot=version, seed=801715, cycles=100, threads=threads,
            caps=[0, 400, 1500, 300, None, 1700, 75, 750, None, 0],
            comparisons=comps, added=356, removed=335,
            invalidated=inv, modified=mod, mismatches=0,
        )
        assert not (folder / "differences.jsonl").read_bytes()


def heavy(phases=(
    (DATA / "before-leaves", "leaves", ("memory",)),
    (DATA / "after-staging", "staging", ("memory", "scratch")),
)):
    rows = []
    spec = None
    for directory, label, modes in phases:
        for mode in modes:
            record = read(directory / f"heavy-{mode}.json")
            if spec is None:
                spec = record["dataset"]
            else:
                assert record["dataset"] == spec
            assert record["label"] == label and record["mode"] == mode and record["threads"] == 4
            assert record["extension"] == hashes(label)
            group = record["rows"]
            assert [r["trial"] for r in group] == list(range(1, 13))
            assert Counter(r["position"] for r in group) == {i: 12 // len(modes) for i in range(len(modes))}
            for state in STATES:
                first_growth = median(
                    r["samples"][state]["marks"]["0"]["rss"]
                    - r["samples"]["start" if state == "cold" else ("cold" if state == "edited" else "edited")]["rss"]
                    for r in group
                ) / MIB
                mid_growth = median(
                    r["samples"][state]["marks"]["64"]["rss"]
                    - r["samples"]["start" if state == "cold" else ("cold" if state == "edited" else "edited")]["rss"]
                    for r in group
                ) / MIB
                rss = median(r["samples"][state]["rss"] for r in group) / MIB
                peak = max(r["samples"][state]["peak"] for r in group) / MIB
                ms = median(r["samples"][state]["elapsed_ns"] for r in group) / 1e6
                parsed = median(r["samples"][state]["parsed"] for r in group)
                stored = median(r["samples"][state]["stored"] for r in group) / MIB
                evicted = median(r["samples"][state]["evicted"] for r in group)
                staged = median(r["samples"][state]["staged"] for r in group) / MIB
                rows.append((
                    label, mode, state, len(group), parsed, stored, evicted, staged,
                    first_growth, mid_growth, rss, peak, ms,
                ))
    return rows


def projects(phases=(
    (DATA / "before-leaves", "leaves", ("memory",)),
    (DATA / "after-staging", "staging", ("memory", "cost", "both")),
)):
    rows = []
    costs = []
    for ds in REAL:
        expected_spec = None
        expected_digest = None
        for directory, label, modes in phases:
            cost_rec = read(directory / f"{ds}-costs.json")
            if expected_spec is None:
                expected_spec = cost_rec["dataset"]
                expected_digest = cost_rec["digest"]
            else:
                assert cost_rec["dataset"] == expected_spec and cost_rec["digest"] == expected_digest
            assert cost_rec["extension"] == hashes(label)
            per_file = [median(col) / 1e6 for col in zip(*cost_rec["times_ns"])]
            ordered = sorted(per_file)
            p90 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))]
            costs.append((
                ds, label, len(per_file), sum(cost_rec["bytes"]),
                median(map(sum, cost_rec["times_ns"])) / 1e6,
                median(per_file), p90, max(per_file),
            ))
            for mode in modes:
                record = read(directory / f"{ds}-{mode}.json")
                assert record["dataset"] == expected_spec and record["digest"] == expected_digest
                assert record["label"] == label and record["mode"] == mode and record["threads"] == 4
                assert record["extension"] == hashes(label)
                group = record["rows"]
                assert [r["trial"] for r in group] == list(range(1, 13))
                assert Counter(r["position"] for r in group) == {i: 12 // len(modes) for i in range(len(modes))}
                for idx, state in enumerate(PROJECT_STATES):
                    samples = [r["samples"][idx] for r in group]
                    assert all(s["state"] == state and s["digest"] == expected_digest for s in samples)
                    rows.append((
                        ds, label, mode, state, len(group),
                        median(s["parsed"] for s in samples),
                        median(s["stored"] for s in samples),
                        median(s["evicted"] for s in samples),
                        median(s["staged"] for s in samples),
                        median(s["elapsed_ns"] for s in samples) / 1e6,
                        median(s["rss"] for s in samples) / MIB,
                        max(s["peak"] for s in samples) / MIB,
                    ))
    return rows, costs


def plot(out, heavy_rows, project_rows):
    by_heavy = {(r[0], r[1], r[2]): r for r in heavy_rows}
    by_proj = {(r[0], r[1], r[2], r[3]): r for r in project_rows}
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 590" role="img">',
        '<title>0.8.0 staging memory bounds and measured cost admission</title>',
        '<rect width="1120" height="590" fill="#f4f7fa"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" fill="#17334b">',
        '<text x="32" y="46" font-size="27" font-weight="bold">Robot Framework   /   Staging memory and cost admission</text>',
        '<text x="32" y="76" font-size="16">Windows x64   ·   CPython 3.12.10   ·   Release   ·   12 separate-process trials per mode (4 threads)</text>',
    ]
    # Left panel: heavy 64 MiB manifest (memory vs scratch)
    left_items = [
        ("Process peak (clean)", [by_heavy["staging", "memory", "clean"][11], by_heavy["staging", "scratch", "clean"][11]]),
        ("First-event growth (edited)", [by_heavy["staging", "memory", "edited"][8], by_heavy["staging", "scratch", "edited"][8]]),
        ("Mid-scan growth (edited)", [by_heavy["staging", "memory", "edited"][9], by_heavy["staging", "scratch", "edited"][9]]),
        ("Cold peak RSS", [by_heavy["staging", "memory", "cold"][11], by_heavy["staging", "scratch", "cold"][11]]),
    ]
    x = 22
    svg.extend([
        f'<rect x="{x}" y="98" width="528" height="414" rx="12" fill="white"/>',
        f'<text x="{x+24}" y="134" font-size="21" font-weight="bold">64 MiB manifest, 8 MiB budget</text>',
        f'<text x="{x+24}" y="159" font-size="15">Memory-only (gray) vs scratch staging (green), MiB</text>',
    ])
    scale = 380 / max(max(v) for _, v in left_items)
    for row, (name, values) in enumerate(left_items):
        top = 192 + row * 79
        svg.append(f'<text x="{x+24}" y="{top}" font-size="15">{name}</text>')
        for i, v in enumerate(values):
            fill = ("#69798e", "#00766b")[i]
            y = top + 8 + i * 20
            svg.extend([
                f'<rect x="{x+24}" y="{y}" width="{max(1.0, v * scale):.3f}" height="13" rx="2" fill="{fill}"/>',
                f'<text x="{x+500}" y="{y+12}" text-anchor="end" font-size="15">{v:.2f} MiB</text>',
            ])

    # Right panel: half-budget refresh latency (memory vs cost vs both)
    right_items = [
        ("Spryker (half cap)", [by_proj["spryker", "staging", m, "limited"][9] for m in ("memory", "cost", "both")]),
        ("1,000 suites (half cap)", [by_proj["n1000", "staging", m, "limited"][9] for m in ("memory", "cost", "both")]),
        ("Helsinki (half cap)", [by_proj["helsinki", "staging", m, "limited"][9] for m in ("memory", "cost", "both")]),
    ]
    x = 570
    svg.extend([
        f'<rect x="{x}" y="98" width="528" height="414" rx="12" fill="white"/>',
        f'<text x="{x+24}" y="134" font-size="21" font-weight="bold">Half-budget clean refresh</text>',
        f'<text x="{x+24}" y="159" font-size="15">Size (gray), cost (teal), cost+scratch (blue), ms</text>',
    ])
    scale = 380 / max(max(v) for _, v in right_items)
    for row, (name, values) in enumerate(right_items):
        top = 192 + row * 102
        svg.append(f'<text x="{x+24}" y="{top}" font-size="15">{name}</text>')
        for i, v in enumerate(values):
            fill = ("#69798e", "#00766b", "#1e66b0")[i]
            y = top + 8 + i * 20
            svg.extend([
                f'<rect x="{x+24}" y="{y}" width="{max(1.0, v * scale):.3f}" height="13" rx="2" fill="{fill}"/>',
                f'<text x="{x+500}" y="{y+12}" text-anchor="end" font-size="15">{v:.2f} ms</text>',
            ])

    svg.extend([
        '<text x="32" y="549" font-size="16">Lower is better in both panels. Staging cuts heavy-manifest peaks; cost policy halves Spryker limited refreshes.</text>',
        '</g></svg>',
    ])
    (out / "staging.svg").write_text("\n".join(svg) + "\n", encoding="utf8")


def main(out):
    verify_release("staging", "0.8.0", 23, 267)
    staging_deltas()
    heavy_rows = heavy()
    project_rows, cost_rows = projects()
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, ("leaves", "staging"))
    write(
        out, "heavy",
        "label mode state trials parsed stored_mib evicted staged_mib "
        "first_growth_mib mid_growth_mib rss_mib peak_mib median_ms",
        heavy_rows,
    )
    write(
        out, "projects",
        "dataset label mode state trials parsed stored_bytes evicted staged_bytes median_ms rss_mib peak_mib",
        project_rows,
    )
    write(
        out, "costs",
        "dataset label files total_bytes total_ms median_file_ms p90_file_ms max_file_ms",
        cost_rows,
    )
    plot(out, heavy_rows, project_rows)
    print("Verified 0.8.0 staging memory bounds, cost admission, differential coverage and Release measurements.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
