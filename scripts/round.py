"""Build one immutable candidate and require parity before measuring it.

Run from a configured checkout with both RF references and the generated inputs.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-B"]
CARGO = ["--offline", "--locked"]


def run(cmd, env=None, log=None):
    print(" ".join(map(str, cmd[1:])), flush=True)
    result = subprocess.run(cmd, env=env, cwd=ROOT, stdout=subprocess.PIPE if log else None,
                            stderr=subprocess.STDOUT if log else None, encoding="utf8", errors="replace")
    if log:
        data = result.stdout.replace(str(ROOT), "<project>").replace(str(Path.home()), "<home>")
        log.write_text(data, encoding="utf8")
        if result.returncode:
            print(data[-2500:], flush=True)
    result.check_returncode()


def verify(directory, expected):
    rows = json.loads((directory / "summary.json").read_text()).values()
    actual = tuple(sum(row.get(key, 0) for row in rows)
                   for key in ("files", "comparisons", "exceptions", "mismatches"))
    if actual != expected or (directory / "differences.jsonl").stat().st_size:
        raise RuntimeError((directory, actual, expected))


def main(name):
    if not re.fullmatch(r"[a-z][a-z0-9.-]*", name):
        raise ValueError(name)
    os.chdir(ROOT)
    out = Path("results/next") / name
    dest = Path("dist") / name
    package = ROOT / ".local" / ("install-" + name)
    if any(p.exists() for p in (out, dest, package)):
        raise FileExistsError("Use a new run name")
    out.mkdir(parents=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
    env.pop("RF_TEST_INSTALLED_VERSION", None)
    env["PYTHONPATH"] = os.pathsep.join(map(str, [package, ROOT / ".local/refs/upstream/src"]))
    released = dict(env, RF_TEST_INSTALLED_VERSION="7.5.1",
                    PYTHONPATH=os.pathsep.join(map(str, [package, ROOT / ".local/released"])))
    inputs = [*Path("src").rglob("*.rs"), *Path("python/robotframework_rust_parser").glob("*.py"),
              Path("Cargo.toml"), Path("Cargo.lock"), Path("pyproject.toml"), Path("PYPI.md"),
              Path("LICENSE"), Path("NOTICE"), Path("THIRD_PARTY.md"), Path("THIRD_PARTY_LICENSES.txt")]
    hashes = {p.as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(inputs)}
    (out / "inputs.json").write_text(json.dumps(hashes, indent=2) + "\n")
    run(["cargo", "fmt", "--check"])
    run(["cargo", "clippy", *CARGO, "--release", "--all-features", "--all-targets", "--", "-D", "warnings"])
    run(["cargo", "test", *CARGO, "--release", "--lib"], log=out / "rust.log")
    run([*PY, "scripts/build_wheel.py", "--offline", "--out", dest])
    [wheel] = dest.glob("*.whl")
    run([*PY, "-m", "pip", "install", "--no-index", "--no-deps", "--target", package, wheel])
    run([*PY, "scripts/verify_wheel.py", wheel, out / "wheel.json"], released)
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [
            pool.submit(run, [*PY, "tests/differential.py", out / "pinned"], env),
            pool.submit(run, [*PY, "tests/differential.py", out / "released"], released),
            pool.submit(run, [*PY, "tests/batch_parity.py", out / "batch"], env),
            pool.submit(run, [*PY, "tests/upstream.py", "rust", out / "upstream.json"], env),
            pool.submit(run, [*PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], env, out / "pytest.log"),
            pool.submit(run, [*PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], released, out / "pytest-released.log"),
        ]
        for label, settings in (("pinned", env), ("released", released)):
            for test, suite in (("iter_parity", "iter"), ("section_matrix", "matrix"),
                                ("index_parity", "index")):
                jobs.append(pool.submit(run, [*PY, f"tests/{test}.py", out / f"{suite}-{label}"],
                                        settings))
            jobs.append(pool.submit(run, [*PY, "tests/index_parity.py", out / f"spill-{label}",
                                          "--staging"], settings))
            for suite in ("manifest", "budget", "staging"):
                jobs.append(pool.submit(run, [*PY, f"tests/{suite}_parity.py", out / f"{suite}-{label}",
                                              "--threads", "1" if label == "pinned" else "4"], settings))
        jobs.append(pool.submit(run, [*PY, "tests/preloaded.py", out / "preloaded"], env))
        for job in jobs:
            job.result()
    for ref in ("pinned", "released"):
        verify(out / ref, (12491, 99926, 20, 0))
    verify(out / "batch", (11115, 88920, 0, 0))
    for ref in ("pinned", "released"):
        for kind in ("manifest", "budget", "staging"):
            manifest = out / f"{kind}-{ref}"
            summary = json.loads((manifest / "summary.json").read_bytes())
            if (summary["cycles"] != 100 or summary["mismatches"] or
                    any(not summary[k] for k in ("added", "removed", "modified", "invalidated")) or
                    (manifest / "differences.jsonl").stat().st_size):
                raise RuntimeError((manifest, summary))
        for suite, expected in (("iter", (11116, 44464, 0, 0)),
                                ("spill", (12491, 49962, 2, 0)),
                                ("index", (12491, 49962, 2, 0))):
            folder = out / f"{suite}-{ref}"
            rows = json.loads((folder / "summary.json").read_bytes())["results"].values()
            totals = tuple(sum(r[key] for r in rows)
                           for key in ("files", "comparisons", "matching_exceptions", "mismatches"))
            if totals != expected or (folder / "differences.jsonl").stat().st_size:
                raise RuntimeError((folder, totals, expected))
    upstream = json.loads((out / "upstream.json").read_text())
    if upstream.pop("total") != 327 or upstream.pop("backend") != "rust" or any(upstream.values()):
        raise RuntimeError(upstream)
    print("Parity passed. Starting isolated Release trials.", flush=True)
    run([*PY, "benchmarks/native_compare.py", out / "native"], env)
    run(["cargo", "bench", *CARGO, "--bench", "tokenizer"], log=out / "criterion.log")
    for case in ("space", "pipes", "continued"):
        shutil.copytree(Path("target/criterion/tokenizer") / case / "new", out / "criterion" / case)
    run([*PY, "benchmarks/measure.py", out / "release", "--modes", "rs-model", "rs-core",
         "rs-one", "rs-many", "rs-stages", "rs-profile"], env)
    if any(sha256(Path(p).read_bytes()).hexdigest() != value for p, value in hashes.items()):
        raise RuntimeError("Candidate source changed during measurement")
    print("Completed", name, flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
