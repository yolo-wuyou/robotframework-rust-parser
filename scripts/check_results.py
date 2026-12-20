"""Audit delivered measurements and test evidence without changing them."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
VALIDATION = RESULTS / "validation"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def validation():
    for name in ("python", "rust-v1", "rust-v2", "portable-upstream"):
        data = read(VALIDATION / (name + ".json"))
        assert data["total"] == 327
        assert not any(data[k] for k in ("errors", "failures", "skipped", "unexpected_successes"))
    for name, n, files in (
        ("final-pinned", 99926, 12491), ("final-released", 99926, 12491),
        ("batches", 88920, 11115), ("optimized", 24982, 12491),
    ):
        folder = VALIDATION / name
        data = read(folder / "summary.json")
        assert sum(x["files"] for x in data.values()) == files
        assert sum(x["comparisons"] for x in data.values()) == n
        assert all(x["mismatches"] == 0 for x in data.values())
        assert not (folder / "differences.jsonl").read_bytes()
        if name.startswith("final-"):
            assert sum(x["exceptions"] for x in data.values()) == 20
            assert "52 passed" in (VALIDATION / f"{name}.log").read_text()
    assert len(read(VALIDATION / "expected-exceptions.json")) == 20
    evidence = read(VALIDATION / "wheel-integrity.json")
    assert evidence["record_verified"] and evidence["release"]
    wheel = ROOT / "dist/portable" / evidence["filename"]
    if wheel.exists():
        assert hashlib.sha256(wheel.read_bytes()).hexdigest() == evidence["sha256"]


def upstream_suites():
    folder = RESULTS / "small/upstream"
    env = read(RESULTS / "next/sections/release/environment.json")
    runner = ROOT / "tests/integration/rf_suite_runner.py"
    expected_skip = ["_test_typealiasresolver.TestTypeAliasResolver.test_param_defaults"]
    # Preserve failed attempts as evidence, including the reference-only
    # clock assertion. Live test runs still return failure on every mismatch.
    setup = read(folder / "setup-attempt.json")
    assert setup["parser_calls"] == 0 and not setup["candidate_started"]
    assert len(setup["failures"]) == setup["total"] == 297
    clock = read(folder / "clock.json")
    assert len(clock["rows"]) == 100 and clock["monotonic"]["resolution"] == 0.015625
    assert sum(row["after"] == 1 for row in clock["rows"]) == 34
    assert min(row["slept_ns"] for row in clock["rows"]) >= 10_000_000
    repeat = read(folder / "units-verified.json")
    assert repeat == read(folder / "units-serial.json")
    print("Both full unit repeats exited 1 on the Python reference clock test. Probe failures: 34/100.")
    for name, suite, count, skipped in (
        ("units", "utest", 2464, expected_skip), ("parsing", "parsing", 297, []),
    ):
        first = read(folder / f"{name}.json")
        data = first if name == "units" else read(folder / "parsing-verified.json")
        assert data["suite"] == suite and data["revision"] == env["revisions"]["upstream"][1]
        latest = repeat if name == "units" else data
        assert latest["runner_sha256"] == hashlib.sha256(runner.read_bytes()).hexdigest()
        # Both the candidate results and the reference timer failure recurred
        # in the refresh run. Check the complete records, including exit codes.
        refresh = read(RESULTS / "refresh" / f"{name}.json")
        build = read(RESULTS / "next/refresh/release/environment.json")
        hashes = {k: v for k, v in build["extension"].items() if k.endswith("sha256")}
        assert refresh == dict(latest, extension=hashes)
        print("0.5.0", name, "archived status by backend:",
              {backend: result["exit_code"] for backend, result in refresh["runs"].items()})
        compact = read(RESULTS / "compact" / f"{name}.json")
        build = read(RESULTS / "next/compact/release/environment.json")
        hashes = {k: v for k, v in build["extension"].items() if k.endswith("sha256")}
        assert compact == dict(latest, extension=hashes)
        print("0.6.0", name, "archived status by backend:",
              {backend: result["exit_code"] for backend, result in compact["runs"].items()})
        for label, version in (("budget", "0.7.0"), ("leaves", "0.7.1"), ("staging", "0.8.0")):
            current = read(RESULTS / label / f"{name}.json")
            build = read(RESULTS / "next" / label / "release/environment.json")
            hashes = {k: v for k, v in build["extension"].items() if k.endswith("sha256")}
            passed = latest["runs"]["rust"]
            expected = {"python": passed, "rust": passed}
            assert current == dict(latest, extension=hashes, runs=expected)
            print(version, name, "archived status by backend:",
                  {backend: result["exit_code"] for backend, result in current["runs"].items()})
        # Archive both the failed clock assertions and the two unchanged full
        # repeats. These checks do not alter the exit status of live tests.
        base = RESULTS / "windows"
        build = read(RESULTS / "next/windows/release/environment.json")
        hashes = {k: v for k, v in build["extension"].items() if k.endswith("sha256")}
        passed = latest["runs"]["rust"]
        clean = dict(latest, extension=hashes, runs=dict(python=passed, rust=passed))
        if name == "units":
            timer_failure = dict(passed, failures=["test_timeouts.TestTimer.test_time_left"],
                                 exit_code=1)
            assert read(base / "units.json") == dict(
                clean, runs=dict(python=timer_failure, rust=timer_failure))
            clock = read(base / "clock.json")
            assert clock["revision"] == clean["revision"] and clock["python"] == clean["python"]
            assert clock["monotonic"]["resolution"] == 0.015625
            assert len(clock["rows"]) == 100 and min(r["slept_ns"] for r in clock["rows"]) >= 10_000_000
            assert sum(r["after"] >= 1 for r in clock["rows"]) == 34
            for attempt in (1, 2):
                assert read(base / f"units-repeat{attempt}.json") == clean
            print("0.8.1 timer failure on both backends, probe 34/100, both full repeats passed.")
        else:
            assert read(base / "parsing.json") == clean
            print("0.8.1 upstream parsing acceptance passed on both backends.")
        assert latest["extension"] == {k: env["extension"][k] for k in ("sha256", "adapter_sha256")}
        assert first["extension"] == env["extension"]
        assert first["dependencies"] == latest["dependencies"]
        lock = ROOT / f"tests/integration/requirements-{'utest' if name == 'units' else 'atest'}.txt"
        lines = lock.read_text(encoding="utf8").splitlines()
        assert dict(line.split("==") for line in lines if line and not line.startswith("#")) == data["dependencies"]
        assert data["runs"]["python"] == data["runs"]["rust"]
        result = data["runs"]["rust"]
        for backend in ("python", "rust"):
            assert first["runs"][backend]["id_sha256"] == result["id_sha256"]
        assert result["total"] == count and result["skipped"] == skipped
        assert not any(result[k] for k in ("errors", "failures", "exit_code",
                                           "expected_failures", "unexpected_successes"))
        assert result["calls"]["get_model"] and result["calls"]["get_resource_model"]
        assert result["calls"]["get_init_model"] and result["processes"] >= 1
        if name == "units":
            assert repeat["runs"]["rust"] == result
            assert repeat["runs"]["python"] == dict(
                result, exit_code=1, failures=["test_timeouts.TestTimer.test_time_left"]
            )
            print("First full unit run:", count - len(skipped), "passed on both, one upstream skip.")
        else:
            assert result["processes"] > 1
            assert first["runs"]["python"]["failures"] == first["runs"]["rust"]["failures"]
            assert len(first["runs"]["python"]["failures"]) == 17
            print("Parsing acceptance after runner fixes:", count, "passed on both backends.")

        # The packaging run preserved the timer assertion, including the failing repeat.
        preview = RESULTS / "preview"
        build = read(RESULTS / "next/preview/release/environment.json")
        hashes = {k: v for k, v in build["extension"].items() if k.endswith("sha256")}
        expected = dict(clean, extension=hashes)
        if name == "units":
            failed = dict(expected, runs=dict(python=timer_failure, rust=timer_failure))
            assert read(preview / "units.json") == read(preview / "units-repeat1.json") == failed
            assert read(preview / "units-repeat2.json") == expected
            clock = read(preview / "clock.json")
            assert clock["revision"] == expected["revision"] and clock["python"] == expected["python"]
            assert clock["monotonic"]["resolution"] == 0.015625
            assert len(clock["rows"]) == 100 and min(r["slept_ns"] for r in clock["rows"]) >= 10_000_000
            assert sum(r["after"] >= 1 for r in clock["rows"]) == 33
            print("0.8.2rc1 timer failure twice on both backends, probe 33/100, final repeat passed.")
        else:
            assert read(preview / "parsing.json") == expected
            print("0.8.2rc1 parsing acceptance passed on both backends.")


def tables():
    for folder in ("criterion", "criterion-v2", "criterion-repeat"):
        for case in ("space", "pipes", "continued"):
            raw = read(RESULTS / folder / case / "sample.json")
            assert len(raw["times"]) == len(raw["iters"]) == 20
    with tempfile.TemporaryDirectory(dir=ROOT / ".local") as work:
        output = Path(work) / "charts"
        subprocess.run([sys.executable, "-B", ROOT / "benchmarks/report.py",
                        RESULTS, output], check=True)
        for p in output.iterdir():
            archived = ROOT / "docs/performance" / p.name
            assert p.read_text(encoding="utf8") == archived.read_text(encoding="utf8"), p.name
            if p.suffix == ".svg":
                ET.parse(p)
    with (ROOT / "docs/performance/summary.csv").open(encoding="utf8") as f:
        assert len(list(csv.DictReader(f))) == 112
    for p in RESULTS.rglob("*.ns.json.gz"):
        raw = json.loads(gzip.decompress(p.read_bytes()))
        assert len(raw) >= 10
        assert all(v >= 0 for row in raw for v in row)


def links():
    for path in (*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"),
                 *(ROOT / ".github").rglob("*.md"), *(ROOT / "release").glob("*.md"),
                 ROOT / "benchmarks/README.md", ROOT / "tests/integration/README.md"):
        text = path.read_text(encoding="utf8")
        for url in re.findall(r"\]\(([^)]+)\)", text):
            if not url.startswith(("https://", "http://", "#")):
                target = (path.parent / url.split("#", 1)[0]).resolve()
                assert target.is_relative_to(ROOT) and target.exists(), (path.name, url)


def iterations(name, *runs):
    with tempfile.TemporaryDirectory(dir=ROOT / ".local") as work:
        out = Path(work) / name
        report = {"small": "small_report.py", "workers": "worker_report.py",
                  "batches": "batch_report.py", "refresh": "refresh_report.py",
                  "compact": "compact_report.py", "budget": "budget_report.py",
                  "leaves": "leaves_report.py", "staging": "staging_report.py",
                  "windows": "windows_report.py", "preview": "preview_report.py"}.get(name, "iterations.py")
        subprocess.run([sys.executable, "-B", ROOT / "benchmarks" / report, out,
                        *runs], check=True)
        archived = ROOT / "docs/performance" / name
        assert {p.name for p in archived.iterdir()} == {p.name for p in out.iterdir()}
        for path in out.iterdir():
            assert path.read_text(encoding="utf8") == (archived / path.name).read_text(encoding="utf8")
            if path.suffix == ".svg":
                ET.parse(path)


if __name__ == "__main__":
    (ROOT / ".local").mkdir(exist_ok=True)
    validation()
    tables()
    iterations("iterations", "scan", "tokens", "semantics", "reuse")
    iterations("stream", "stream")
    iterations("small")
    iterations("workers")
    iterations("batches")
    iterations("refresh")
    iterations("compact")
    iterations("budget")
    iterations("leaves")
    iterations("staging")
    iterations("windows")
    iterations("preview")
    upstream_suites()
    links()
    print("Archived results, regenerated plots and local documentation links verified.")
