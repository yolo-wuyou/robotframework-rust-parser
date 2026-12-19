"""Rebuild the batch comparison from raw worker records without loading a wheel."""
import csv
from pathlib import Path
from statistics import median
import sys

from iterations import ROOT, BASE, NEXT, check, read, isolated
from small_report import verify_extension

DATA = ROOT / "results/batches"
SETS = ("spryker", "n10000")
LABELS = {
    "python": "RF get_model loop",
    "eager": "get_models, all, 8 threads",
    "manual": "get_models, 32, 8 threads",
    "single": "iter_models, 1 thread",
    "parallel": "iter_models, 32, 8 threads",
}


def validate():
    check("bounded")
    build = NEXT / "bounded"
    assert read(build / "wheel.json")["package"] == "0.4.0"
    for suite in ("parsing", "units"):
        integration = read(DATA / f"{suite}.json")
        previous = read(ROOT / f"results/small/upstream/{suite}-verified.json")
        verify_extension("bounded", integration["extension"])
        for key in ("revision", "python", "suite", "runner_sha256", "dependencies"):
            assert integration[key] == previous[key]
        result = integration["runs"]["rust"]
        assert result == previous["runs"]["rust"] and not result["exit_code"]
        assert not result["failures"] and not result["errors"]
        if suite == "units":
            # Archive the nonzero control run. The actual integration runner
            # continues to return failure on every failed assertion.
            assert integration["runs"]["python"] == previous["runs"]["python"]
            assert integration["runs"]["python"]["exit_code"] == 1
            print("0.4.0 reference utest failure:", integration["runs"]["python"]["failures"])
        else:
            assert integration["runs"]["python"] == result
    for name in ("pytest.log", "pytest-released.log"):
        assert "193 passed" in (build / name).read_text(encoding="utf8")
    assert "11 passed" in (build / "rust.log").read_text(encoding="utf8")
    for ref, version in (("pinned", "7.5.2.dev1"), ("released", "7.5.1")):
        header = DATA / ("sections-" + ref)
        record = read(header / "summary.json")
        assert record == dict(robot=version, seed=5616, cases=600, comparisons=10800,
                              matching_exceptions=0, mismatches=0)
        assert not (header / "differences.jsonl").read_bytes()
        streams = DATA / ("iter-" + ref)
        report = read(streams / "summary.json")
        assert report["robot"] == version
        assert not (streams / "differences.jsonl").read_bytes()
        sizes = {"helsinki": 51, "spryker": 1064, "n10000": 10000, "stress": 1}
        assert set(report["results"]) == set(sizes)
        for ds, count in sizes.items():
            assert report["results"][ds] == dict(files=count, comparisons=4*count, mismatches=0,
                                                 matching_exceptions=0)
    assert read(DATA / "preloaded/summary.json") == dict(
        robot="7.5.2.dev1", comparisons=10000, matching_exceptions=0, mismatches=0)
    assert not (DATA / "preloaded/differences.jsonl").read_bytes()
    pool = read(DATA / "before/pool.json")
    verify_extension("sections", pool["extension"])
    assert pool["dataset"] == read(BASE / "environment.json")["datasets"]["n1000"]
    assert len({r["checksum"] for r in pool["rows"]}) == 1
    assert len(pool["rows"]) == 36
    for case in ("serial", "windows", "one-call"):
        rows = [r for r in pool["rows"] if r["case"] == case]
        assert [r["trial"] for r in rows] == list(range(1, 13))
        print(case, "ms", median(r["elapsed_ns"] for r in rows) / 1e6)
    windows = read(DATA / "pool.json")
    assert windows["window"] == 32 and windows["dataset"] == pool["dataset"]
    verify_extension("bounded", windows["extension"])
    assert len(windows["rows"]) == 36
    for mode in ("fresh", "reuse", "serial"):
        rows = [r for r in windows["rows"] if r["mode"] == mode]
        assert [r["trial"] for r in rows] == list(range(1, 13))
        assert sorted(r["position"] for r in rows) == [0]*4 + [1]*4 + [2]*4
        assert all(r["elapsed_ns"] > 0 and r["checksum"] == pool["rows"][0]["checksum"] for r in rows)
        print(mode, "scan and conversion ms", median(r["elapsed_ns"] for r in rows) / 1e6)


def batches(out):
    measurements = {}
    base = read(BASE / "environment.json")["datasets"]
    with (out / "batches.csv").open("x", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["dataset", "version", "mode", "rounds", "median_ms", "first_ms",
                         "peak_mib", "cpu_ms", "files_s", "lines_s", "avg_ms"])
        for directory, version, label, modes in (
            ("before", "0.3.0", "sections", ("probe", "manual", "eager")),
            ("after", "0.4.0", "bounded", tuple(LABELS)),
        ):
            meta = read(DATA / directory / "metadata.json")
            assert meta["repeat"] == 10 and meta["label"] == label and meta["window"] == 32
            assert meta["modes"] == list(modes)
            verify_extension(label, meta["extension"])
            for ds in SETS:
                assert meta["datasets"][ds] == base[ds]
                n = base[ds]["files"]
                target = read(BASE / (ds + "-python.json"))[0]["checksum"]
                for mode in modes:
                    run = read(DATA / directory / f"{ds}-{mode}.json")
                    assert run["dataset"] == ds and run["mode"] == mode and run["window"] == 32
                    assert run["extension"] == (None if mode == "python" else meta["extension"])
                    assert run["label"] == (None if mode == "python" else label)
                    if mode == "probe":
                        assert run["checksum"] == target
                        assert list(run["samples"]) == [
                            "paths", "read", "scan_and_tokens", "validated_with_staging",
                            "models_only", "consumed",
                        ]
                        assert all(s["peak"] >= s["rss"] > 0 for s in run["samples"].values())
                        continue
                    rows = run["rows"]
                    assert [r["trial"] for r in rows] == list(range(1, 11))
                    assert all(0 < r["first_ns"] <= r["elapsed_ns"] and
                               r["peak_rss_bytes"] >= r["rss_start_bytes"] > 0 and
                               r["checksum"] == target for r in rows)
                    ms = median(r["elapsed_ns"] for r in rows) / 1e6
                    first = median(r["first_ns"] for r in rows) / 1e6
                    cpu = median(r["cpu_ns"] for r in rows) / 1e6
                    rss = max(r["peak_rss_bytes"] for r in rows) / 2**20
                    metrics = (ms, first, rss, cpu, n*1000/ms, base[ds]["lines"]*1000/ms, ms/n)
                    writer.writerow([ds, "RF" if mode == "python" else version, mode, len(rows),
                                     *(round(v, 5) for v in metrics)])
                    if directory == "after":
                        measurements[ds, mode] = metrics
    return measurements


def draw(out, results):
    chart = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 680" role="img">',
        '<title>Peak process memory while consuming validated RF suites in input order</title>',
        '<rect width="1080" height="680" fill="#f2f6f9"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" fill="#172f44">',
        '<text x="36" y="50" font-size="27" font-weight="bold">Peak memory while consuming complete models</text>',
        '<text x="36" y="82" font-size="16">Windows x64   ·   CPython 3.12   ·   0.4.0 Release   ·   Maximum working set across 10 trials per process</text>',
    ]
    scale = 390 / max(row[2] for row in results.values())
    colors = ["#64778f", "#905079", "#886137", "#017568", "#2772a5"]
    for column, ds in enumerate(SETS):
        x = 32 + 514 * column
        title = ("Spryker   /   1,064 files", "Synthetic   /   10,000 files")[column]
        chart.extend([
            f'<rect x="{x}" y="110" width="498" height="450" rx="12" fill="white"/>',
            f'<text x="{x+20}" y="150" font-size="21" font-weight="bold">{title}</text>',
        ])
        for i, (mode, title) in enumerate(LABELS.items()):
            y = 195 + 74*i
            amount = results[ds, mode][2]
            chart.extend([
                f'<text x="{x+20}" y="{y}" font-size="16">{title}</text>',
                f'<text x="{x+475}" y="{y}" font-size="16" text-anchor="end">{amount:.2f} MiB</text>',
                f'<rect x="{x+20}" y="{y+11}" width="{amount*scale:.2f}" height="22" rx="3" fill="{colors[i]}"/>',
            ])
    chart.extend([
        '<text x="36" y="602" font-size="17">Both panels use the same scale. Consumers check file order and section counts, then release each model.</text>',
        '<text x="36" y="635" font-size="17">The full-list API retains every model. The 32-file variants bound read-ahead by file count.</text>',
        '</g></svg>',
    ])
    (out / "memory.svg").write_text("\n".join(chart)+"\n", encoding="utf8")


if __name__ == "__main__":
    validate()
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=False)
    isolated(dest, ("sections", "bounded"))
    draw(dest, batches(dest))
