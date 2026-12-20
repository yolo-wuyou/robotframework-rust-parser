"""Check the follow-up validation experiment and reproduce the 0.7.1 tables."""
from pathlib import Path
import sys

from budget_report import DATA as BUDGET, ast_costs, cache, deltas, preloaded, real
from compact_report import check_order, hashes, paired, stage_times, write
from iterations import NEXT, ROOT, isolated, read
from refresh_report import verify_release

DATA = ROOT / "results/leaves"
ADAPTERS = ("budget", "leaves")
VERSIONS = ("compact", "leaves")


def dispatch_models(repeat=False):
    """Pair the adjacent releases directly, including input reads."""
    root = DATA / ("dispatch-repeat" if repeat else "dispatch-model")
    trials = 24 if repeat else 12
    assert read(root / "extensions.json") == {n: hashes(n) for n in ADAPTERS}
    rows = []
    names = ("spryker", "n1000") if repeat else ("helsinki", "spryker", "n10", "n100", "n1000", "n10000", "stress")
    assert {p.stem for p in root.glob("*.json")} == {*names, "extensions"}
    for name in names:
        record = read(root / (name + ".json"))
        previous = read(BUDGET / "paired-model" / (name + ".json"))
        assert record["dataset"] == previous["dataset"]
        samples = record["rows"]
        assert all(r["checksum"] == previous["rows"][0]["checksum"] and r["cpu_ns"] >= 0 for r in samples)
        py, first, second = check_order(samples, ("python", *ADAPTERS), trials)
        by_trial = {(r["trial"], r["mode"]): r["elapsed_ns"] for r in samples}
        wins = sum(by_trial[t, "leaves"] < by_trial[t, "budget"] for t in range(1, trials + 1))
        rows.append([name, trials, py, first, second, py/second, first/second, wins])
    return rows


def profiles():
    rows = []
    for name in ("n10000", "helsinki", "spryker"):
        for label in ADAPTERS:
            if name == "n10000":
                path = ROOT / "results" / label / "after/small" / (label + "-profile.json")
            else:
                path = NEXT / label / "release" / (name + "-rs-profile.json")
            profile = read(path)
            visits = [r for r in profile if r[0] == "__init__.py" and r[2] == "visit"]
            checks = [r for r in profile if r[2] == "__instancecheck__"]
            assert len(visits) == len(checks) == 1
            rows.append((name, label, visits[0][4], checks[0][4], checks[0][5]*1000))
        old, new = rows[-2:]
        assert old[2] == new[2] and old[3] - new[3] == old[2]
    return rows


def plot(out, timings, pairs):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 590" role="img">',
           '<title>Complete models and independent validation measurements</title>',
           '<rect width="1120" height="590" fill="#f4f7fa"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" fill="#17334b">',
           '<text x="32" y="46" font-size="27" font-weight="bold">Robot Framework   /   Complete models and validation</text>',
           '<text x="32" y="76" font-size="16">Windows x64   ·   CPython 3.12.10   ·   Release   ·   12 interleaved trials per implementation</text>']
    for col, (title, subtitle, datasets) in enumerate([
        ("Full model speedup", "0.6.0 and 0.7.1 vs RF, including file reads",
         [("helsinki", "Helsinki"), ("spryker", "Spryker"), ("n10000", "10,000 suites"), ("stress", "30,000 calls")]),
        ("Validation time", "0.7.0 and 0.7.1 in ms, fresh models",
         [("helsinki", "Helsinki"), ("spryker", "Spryker"), ("n1000", "1,000 suites"), ("stress", "30,000 calls")]),
    ]):
        x = 22+548*col
        svg.extend([f'<rect x="{x}" y="98" width="528" height="414" rx="12" fill="white"/>',
                    f'<text x="{x+24}" y="134" font-size="21" font-weight="bold">{title}</text>',
                    f'<text x="{x+24}" y="159" font-size="15">{subtitle}</text>'])
        values = []
        for ds, name in datasets:
            if col:
                numbers = timings[ds, "validate"][2:4]
            else:
                _, _, _, reference, previous, latest, *_ = pairs["paired-model", ds]
                numbers = [reference/previous, reference/latest]
            values.append((name, numbers))
        scale = 398 / max(max(n) for _, n in values)
        for row, (name, numbers) in enumerate(values):
            top = 192 + row*79
            svg.append(f'<text x="{x+24}" y="{top}" font-size="15">{name}</text>')
            for i, v in enumerate(numbers):
                fill = ("#69798e", "#00766b")[i]
                y = top + 8 + i*20
                suffix = "" if col else "×"
                svg.extend([f'<rect x="{x+24}" y="{y}" width="{v*scale:.3f}" height="13" rx="2" fill="{fill}"/>',
                            f'<text x="{x+500}" y="{y+12}" text-anchor="end" font-size="15">{v:.2f}{suffix}</text>'])
    svg.extend(['<text x="32" y="549" font-size="16">Gray shows the comparison version in each panel. Green shows 0.7.1. Higher speedup and lower validation time are better.</text>',
                '</g></svg>'])
    (out / "leaves.svg").write_text("\n".join(svg)+"\n", encoding="utf8")


def main(out):
    verify_release("leaves", "0.7.1", 20, 256)
    deltas("leaves")
    inputs, prior = (read(NEXT / n / "inputs.json") for n in ("leaves", "budget"))
    assert inputs.keys() == prior.keys()
    assert {p for p in inputs if inputs[p] != prior[p]} == {
        "Cargo.lock", "Cargo.toml", "pyproject.toml", "python/robotframework_rust_parser/__init__.py"}
    visits = profiles()
    payloads = cache(DATA, "leaves")
    projects = real(DATA, "leaves")
    timing = ast_costs(DATA, ADAPTERS)
    stages = stage_times(DATA, ADAPTERS, before=BUDGET / "after/small")
    pairs = paired(DATA, VERSIONS, repeats=())
    direct = dispatch_models() + dispatch_models(repeat=True)
    text = {}
    preloaded(text, DATA, ADAPTERS)
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, ("compact", *ADAPTERS))
    write(out, "profiles", "dataset label visits abc_checks abc_self_ms", visits)
    write(out, "cache", "label mode trials retained_mib reparsed start_mib first_mib clean_mib cleared_mib "
          "rss_growth_mib peak_mib first_ms clean_ms", payloads)
    write(out, "resize", "dataset state trials parsed cap_bytes stored_bytes evicted median_ms rss_mib peak_mib", projects)
    write(out, "ast", "dataset stage budget_ms leaves_ms time_saved_pct faster_trials trials", timing.values())
    write(out, "stages", "label stage median_ms", stages)
    write(out, "paired", "workload case rounds python_ms compact_ms leaves_ms vs_python vs_compact", pairs.values())
    write(out, "preloaded", "workload case rounds python_ms budget_ms leaves_ms vs_python vs_budget", text.values())
    write(out, "dispatch", "case rounds python_ms budget_ms leaves_ms vs_python vs_budget faster_trials", direct)
    plot(out, timing, pairs)
    print("Verified 0.7.1 AST dispatch, differential coverage, cache pressure and Release measurements.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
