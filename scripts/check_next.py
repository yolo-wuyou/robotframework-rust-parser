"""Audit the extra Release rounds without changing any measurements."""
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NEXT = ROOT / "results/next"
BASE = ROOT / "results/baseline"


def read(path):
    return json.loads(path.read_bytes())


def native(folder):
    samples = defaultdict(list)
    positions = defaultdict(Counter)
    with (folder / "native.csv").open() as stream:
        for row in csv.DictReader(stream):
            key = row["case"], row["version"]
            positions[key][row["position"]] += 1
            samples[key].append(int(row["elapsed_ns"]) / int(row["iterations"]) / 1000)
    assert len(samples) == 12
    for key, counts in positions.items():
        assert counts == {"0": 8, "1": 8, "2": 8}, key
        assert min(samples[key]) > 0
    return {k: median(v) for k, v in samples.items()}


def check(run):
    dest = NEXT / run
    release = dest / "release"
    env = read(release / "environment.json")
    original = read(BASE / "environment.json")
    for key in ("datasets", "revisions", "robot", "python"):
        assert env[key] == original[key], key
    assert env["extension"]["release"]
    assert env["repeat"] == 10 and len(read(release / "startup_ns.json")) == 10
    for label, totals in [("pinned", (12491, 99926, 20)), ("released", (12491, 99926, 20)),
                          ("batch", (11115, 88920, 0))]:
        rows = read(dest / label / "summary.json").values()
        assert tuple(sum(r.get(k, 0) for r in rows) for k in
                     ("files", "comparisons", "exceptions")) == totals
        assert not any(r["mismatches"] for r in rows)
        assert not (dest / label / "differences.jsonl").read_bytes()
    assert read(dest / "pinned/environment.json")["robot"] == env["robot"]
    assert read(dest / "released/environment.json")["robot"] == "7.5.1"
    upstream = read(dest / "upstream.json")
    assert upstream.pop("total") == 327 and upstream.pop("backend") == "rust"
    assert not any(upstream.values())
    assert re.search(r"^\d+ passed in ", (dest / "pytest.log").read_text(), re.M)
    if (dest / "pytest-released.log").exists():
        assert (dest / "pytest.log").read_text().split(" passed in ")[0] == (
            dest / "pytest-released.log").read_text().split(" passed in ")[0]
    assert "0 failed; 0 ignored" in (dest / "rust.log").read_text()
    wheel = read(dest / "wheel.json")
    assert wheel["release"] and wheel["record_verified"] and wheel["entrypoints"] == 6
    path = ROOT / "dist" / run / wheel["filename"]
    if path.exists():
        assert sha256(path.read_bytes()).hexdigest() == wheel["sha256"]
        with ZipFile(path) as archive:
            [binary] = [p for p in archive.namelist() if p.endswith((".pyd", ".so"))]
            for member, field in ((binary, "sha256"), ("robotframework_rust_parser/__init__.py", "adapter_sha256")):
                assert sha256(archive.read(member)).hexdigest() == env["extension"][field]
            if "project_sha256" in env["extension"]:
                assert sha256(archive.read("robotframework_rust_parser/project.py")).hexdigest() == (
                    env["extension"]["project_sha256"]
                )
    n = native(dest / "native")
    assert read(dest / "inputs.json")["src/tokenizer.rs"] in (dest / "native/sources.txt").read_text()
    for case in ("space", "pipes", "continued"):
        sample = read(dest / "criterion" / case / "sample.json")
        assert len(sample["times"]) == len(sample["iters"]) == 20
    print(run, "native v2 / current in microseconds",
          {case: tuple(round(n[case, name], 2) for name in ("v2", "candidate"))
           for case in ("space", "pipes", "continued", "long_chain")})
    for ds, spec in env["datasets"].items():
        for mode in ("rs-model", "rs-core", "rs-stages", "rs-one", "rs-many"):
            prefix = release / (ds + "-" + mode)
            data = read(prefix.with_suffix(".json"))
            key = "python" if mode in ("rs-model", "rs-stages") else "py-core"
            ref = read(BASE / (ds + "-" + key + ".json"))
            assert len(data) == 10 and {r["trial"] for r in data} == set(range(1, 11))
            assert len({r["checksum"] for r in ref + data}) == 1, (ds, mode)
            assert all(r["elapsed_ns"] > 0 and r["peak_rss_bytes"] > 0 for r in data)
            raw = json.loads(gzip.decompress(prefix.with_suffix(".ns.json.gz").read_bytes()))
            count = 0 if mode in ("rs-one", "rs-many") else spec["files"]
            assert len(raw) == 10 and all(len(row) == count for row in raw)
        if ds in ("spryker", "helsinki"):
            profile = read(release / (ds + "-rs-profile.json"))
            assert any(r[0].endswith("lexer/tokens.py") and r[2] == "__init__" for r in profile)
    print(run, "verified")


def check_gc_probes():
    repeat = NEXT / "stream-repeat"
    native(repeat)
    assert read(NEXT / "stream/inputs.json")["src/tokenizer.rs"] in (repeat / "sources.txt").read_text()
    for case in ("space", "pipes", "continued"):
        sample = read(repeat / "criterion" / case / "sample.json")
        assert len(sample["times"]) == len(sample["iters"]) == 20
    for run in ("reuse", "stream"):
        with (NEXT / "probe" / (run + "-gc.csv")).open() as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 40
        for ds in ("spryker", "stress"):
            checksum = read(BASE / (ds + "-py-core.json"))[0]["checksum"]
            for state in ("True", "False"):
                measurements = [r for r in rows if r["case"] == ds and r["gc"] == state]
                assert sorted(int(r["trial"]) for r in measurements) == list(range(10))
                assert all(int(r["elapsed_ns"]) > 0 and int(r["checksum"]) == checksum
                           for r in measurements)
                for r in measurements:
                    collections = [int(r[g]) for g in ("gen0", "gen1", "gen2")]
                    assert min(collections) >= 0
                    if state == "False":
                        assert not any(collections)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        check(name)
