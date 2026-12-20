"""Audit immutable refresh evidence, then regenerate the comparison CSV and SVG."""
from collections import Counter
import csv
from pathlib import Path
from statistics import median
import sys

from iterations import BASE, NEXT, ROOT, check, isolated, read

DATA = ROOT / "results/refresh"
BUILD = NEXT / "refresh"
DATASETS = {"helsinki": "Helsinki", "spryker": "Spryker", "n10000": "10,000 small suites"}
RUNS = [
    ("reference", "bounded", ["python", "bounded", "filter", "notified"]),
    ("current", "refresh", ["one", "four", "filter"]),
]


def verify_release(label="refresh", package="0.5.0", rust_tests=14, tests=204):
    check(label)
    build = NEXT / label
    assert read(build / "wheel.json")["package"] == package
    assert f" {rust_tests} passed" in (build / "rust.log").read_text(encoding="utf8")
    for name in ("pytest.log", "pytest-released.log"):
        assert (build / name).read_text(encoding="utf8").strip().splitlines()[-1].startswith(f"{tests} passed in ")
    env = read(build / "release/environment.json")
    inputs = read(build / "inputs.json")
    for field, filename in (("project_sha256", "project.py"), ("adapter_sha256", "__init__.py")):
        assert env["extension"][field] == inputs["python/robotframework_rust_parser/" + filename]
    for ref, version in (("pinned", "7.5.2.dev1"), ("released", "7.5.1")):
        matrix = build / ("matrix-" + ref)
        assert read(matrix / "summary.json") == dict(
            robot=version, seed=5616, cases=600, comparisons=10800, matching_exceptions=0, mismatches=0)
        assert not (matrix / "differences.jsonl").read_bytes()
        for name in ("index", "iter"):
            directory = build / f"{name}-{ref}"
            summary = read(directory / "summary.json")
            assert not (directory / "differences.jsonl").read_bytes()
            assert summary["robot"] == version
            sizes = {"helsinki": 51, "spryker": 1064, "n10000": 10000, "stress": 1}
            if name == "index":
                sizes["upstream"] = 1375
            assert set(summary["results"]) == set(sizes)
            for dataset, count in sizes.items():
                invalid = int(dataset == "upstream")
                valid = count - invalid
                expected = dict(files=count, comparisons=valid*4+invalid*2,
                                matching_exceptions=2*invalid, mismatches=0)
                if name == "index":
                    expected.update(clean_files=2*valid, removed_files=2*valid)
                assert summary["results"][dataset] == expected
    assert read(build / "preloaded/summary.json") == dict(
        robot=env["robot"], comparisons=10000, matching_exceptions=0, mismatches=0)
    assert not (build / "preloaded/differences.jsonl").read_bytes()


def verify_runs(extra=()):
    datasets = read(BASE / "environment.json")["datasets"]
    result = {}
    archives = [(DATA / folder, folder, label, modes) for folder, label, modes in RUNS]
    for directory, folder, label, modes in [*archives, *extra]:
        meta = read(directory / "metadata.json")
        assert meta["label"] == label and meta["modes"] == modes
        assert meta["repeat"] == 10 and meta["stride"] == 100
        assert meta["stamp"] == 1_700_000_000_000_000_000
        assert meta["datasets"] == {ds: datasets[ds] for ds in DATASETS}
        env = read(NEXT / label / "release/environment.json")
        assert meta["robot"] == env["robot"]
        hashes = {"sha256", "adapter_sha256"}
        if label != "bounded":
            hashes.add("project_sha256")
        assert meta["extension"] == {k: env["extension"][k] for k in hashes}
        for ds in DATASETS:
            n = datasets[ds]["files"]
            edited = (n + 99) // 100
            for mode in modes:
                run = read(directory / f"{ds}-{mode}.json")
                assert run["dataset"] == ds and run["edited"] == edited
                assert run["robot"] == meta["robot"] and run["mode"] == mode
                assert run["label"] == (None if mode == "python" else label)
                assert run["extension"] == (None if mode == "python" else meta["extension"])
                states = ({"full": n} if mode in ("python", "bounded") else
                          {"cold": n, "clean": 0, "edited": edited})
                assert Counter(row["state"] for row in run["rows"]) == {k: 10 for k in states}
                for state, parsed in states.items():
                    rows = [r for r in run["rows"] if r["state"] == state]
                    assert [r["trial"] for r in rows] == list(range(1, 11))
                    assert all(r["parsed"] == parsed and r["elapsed_ns"] > 0 and
                               r["cpu_ns"] >= 0 and r["peak_bytes"] > 0 for r in rows)
                    digests = [r["outline_sha256"] for r in rows]
                    if mode == "python":
                        assert len(set(digests)) == 2 and digests == digests[:2] * 5
                    else:
                        expected = [r["outline_sha256"] for r in result[ds, "reference", "python", "full"]]
                        assert digests == (expected[::-1] if state == "edited" else expected)
                    result[ds, folder, mode, state] = rows
    return result


def ms(rows):
    return median(r["elapsed_ns"] for r in rows) / 1e6


def paired_table(out):
    """Verify and summarize 12 interleaved observations for each backend."""
    env = read(BUILD / "release/environment.json")
    hashes = {k: v for k, v in env["extension"].items() if k.endswith("sha256")}
    focused = {f"{case}-{mode}" for case in ("plain", "pipe", "continued", "assign", "var")
               for mode in ("raw", "model")}
    rows = []
    for folder in ("paired-core", "paired-model", "focused"):
        root = DATA / folder
        assert read(root / "extensions.json") == {"refresh": hashes}
        cases = sorted(focused) if folder == "focused" else list(env["datasets"])
        assert {p.stem for p in root.glob("*.json")} == {*cases, "extensions"}
        for case in cases:
            record = read(root / f"{case}.json")
            if folder == "focused":
                assert record["dataset"]["copies"] == 1000
                assert record["dataset"] == read(root / f"{case.split('-')[0]}-raw.json")["dataset"]
            else:
                assert record["dataset"] == env["datasets"][case]
            samples = record["rows"]
            assert len(samples) == 24 and len({r["checksum"] for r in samples}) == 1
            assert all(r["elapsed_ns"] > 0 and r["cpu_ns"] >= 0 for r in samples)
            keys = [(r["trial"], r["position"]) for r in samples]
            assert keys == [(i, pos) for i in range(1, 13) for pos in range(2)]
            medians = []
            for backend in ("python", "refresh"):
                group = [r for r in samples if r["mode"] == backend]
                assert [r["trial"] for r in group] == list(range(1, 13))
                assert Counter(r["position"] for r in group) == {0: 6, 1: 6}
                medians.append(ms(group))
            baseline, candidate = medians
            rows.append([folder, case, 12, round(baseline, 6), round(candidate, 6),
                         round(baseline / candidate, 5)])
    with (out / "paired.csv").open("x", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["workload", "case", "rounds", "python_ms", "refresh_ms", "speedup"])
        writer.writerows(rows)


def table(out, runs):
    with (out / "refresh.csv").open("x", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["dataset", "experiment", "mode", "state", "trials", "files_parsed",
                         "median_ms", "min_ms", "max_ms", "median_cpu_ms", "worker_peak_mib",
                         "relative_to_python_full"])
        for (ds, experiment, mode, state), rows in runs.items():
            baseline = ms(runs[ds, "reference", "python", "full"])
            elapsed = [r["elapsed_ns"]/1e6 for r in rows]
            cpu = median(r["cpu_ns"] for r in rows) / 1e6
            rss = max(r["peak_bytes"] for k, group in runs.items()
                      if k[:3] == (ds, experiment, mode) for r in group) / 2**20
            values = (median(elapsed), min(elapsed), max(elapsed), cpu, rss, baseline/ms(rows))
            writer.writerow([ds, experiment, mode, state, len(rows), rows[0]["parsed"],
                             *(round(v, 6) for v in values)])


def plot(out, runs):
    cases = [
        ("reference", "python", "Full RF rebuild", "#59677a"),
        ("reference", "bounded", "Full 0.4.0 rebuild", "#7c629f"),
        ("current", "filter", "Python byte filter", "#97592c"),
        ("current", "one", "Index, 1 reader", "#026b64"),
        ("current", "four", "Index, 4 readers", "#246098"),
        ("reference", "notified", "Known changes only", "#727c3a"),
    ]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 688" role="img">',
           '<title>Workspace outline refresh after fixed-size edits</title>',
           '<rect width="1200" height="688" fill="#eff4f8"/>',
           '<g font-family="Segoe UI, Arial, sans-serif" fill="#182d41">',
           '<text x="32" y="47" font-size="27" font-weight="bold">Refresh time after editing one file in every 100</text>',
           '<text x="32" y="79" font-size="17">Windows x64   /   CPython 3.12   /   Release   /   10 trials   /   Median milliseconds per workspace</text>']
    for column, (ds, label) in enumerate(DATASETS.items()):
        x = 28 + column*386
        values = [ms(runs[ds, group, mode, "full" if mode in ("python", "bounded") else "edited"])
                  for group, mode, _, _ in cases]
        scale = 315 / max(values)
        svg.extend([f'<rect x="{x}" y="102" width="370" height="470" rx="12" fill="white"/>',
                    f'<text x="{x+18}" y="143" font-size="21" font-weight="bold">{label}</text>'])
        for i, ((_, _, title, color), duration) in enumerate(zip(cases, values, strict=True)):
            y = 187 + 66*i
            svg.extend([f'<text x="{x+18}" y="{y}" font-size="16">{title}</text>',
                        f'<text x="{x+348}" y="{y}" font-size="16" text-anchor="end">{duration:,.2f}</text>',
                        f'<rect x="{x+18}" y="{y+10}" width="{scale*duration:.3f}" height="19" fill="{color}" rx="2"/>'])
    svg.extend(['<text x="32" y="612" font-size="16">Each panel has its own time scale. All modes produce identical outlines. Workers run separately.</text>',
                '<text x="32" y="645" font-size="16">The index and Python filter read all inputs. Known changes only assumes a complete list of edits from the caller.</text>',
                '</g></svg>'])
    (out / "refresh.svg").write_text("\n".join(svg)+"\n", encoding="utf8")


if __name__ == "__main__":
    verify_release()
    runs = verify_runs()
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=False)
    isolated(dest, ("bounded", "refresh"))
    table(dest, runs)
    plot(dest, runs)
    paired_table(dest)
    print("Verified", sum(len(rows) for rows in runs.values()), "refresh outlines and timings")
