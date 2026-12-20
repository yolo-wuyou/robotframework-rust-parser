"""Run both backends on independent writable archives of the pinned RF tree."""
import argparse
from collections import Counter
from hashlib import sha256
from importlib import metadata
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from corpus import LOCAL, REFS, RF, check_ref

RUNNER = Path(__file__).resolve().parent / "integration"
PACKAGE = "robotframework_rust_parser"


def read(file):
    return json.loads(file.read_bytes())


def acceptance(xml):
    report = dict(ids=[], skipped=[], failures=[], errors=[], expected_failures=[],
                  unexpected_successes=[])

    def collect(suite, parent):
        path = parent + suite.attrib["name"] + "."
        for test in suite.findall("test"):
            name = path + test.attrib["name"]
            report["ids"].append(name)
            status = test.find("status").attrib["status"]
            if status != "PASS":
                report[{"SKIP": "skipped", "FAIL": "failures"}[status]].append(name)
        for child in suite.findall("suite"):
            collect(child, path)

    collect(ET.parse(xml).getroot().find("suite"), "")
    return report


def execute(workspace, source, backend, package, suite, deps):
    work = workspace / backend
    root = work / "rf"
    tmp = work / "tmp"
    tmp.mkdir(parents=True)
    (work / "calls").mkdir()
    with ZipFile(io.BytesIO(source)) as archive:
        archive.extractall(root)
    search = [root / "src", deps, workspace]
    if backend == "rust":
        search.append(package)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, search)),
               PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               PYTHONNOUSERSITE="1", TMP=str(tmp), TEMP=str(tmp), TEMPDIR=str(tmp),
               RF_TEST_ROOT=str(root), RF_TEST_OUTPUT=str(work), RF_TEST_BACKEND=backend,
               RF_TEST_EXECUTABLE=sys.executable, RF_TEST_PACKAGE=str(package / PACKAGE),
               PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    for option in ("ROBOT_OPTIONS", "REBOT_OPTIONS", "ROBOT_SYSLOG_FILE", "ROBOT_SYSLOG_LEVEL"):
        env.pop(option, None)
    if suite == "utest":
        args = ["-m", "rf_suite_runner", "--units"]
    else:
        # The pinned driver splits interpreter commands on whitespace. On
        # Windows a bare python can select the base install before PATH.
        interpreter = sys.executable
        if any(char.isspace() for char in interpreter):
            interpreter = os.path.relpath(sys.executable, root)
            if any(char.isspace() for char in interpreter):
                raise ValueError("Use a project-local venv for atest")
        (root / "atest/results").mkdir(exist_ok=True)
        args = ["atest/run.py", "-I", f"{interpreter} -B -m rf_suite_runner",
                "--outputdir", str(work / "output"), "atest/robot/parsing"]
    with (work / "run.log").open("xb") as log:
        run = subprocess.run([sys.executable, "-B", *args], env=env, cwd=root,
                             stdout=log, stderr=subprocess.STDOUT)
    report = (read(work / "units.json") if suite == "utest" else
              acceptance(work / "output/output.xml"))
    ids = sorted(report.pop("ids"))
    counts = Counter()
    calls = list((work / "calls").glob("*.json"))
    for file in calls:
        counts.update(read(file))
    assert ids and counts["get_model"] > 0, "No parser activity recorded"
    report.update(total=len(ids), id_sha256=sha256(json.dumps(ids).encode()).hexdigest(),
                  exit_code=run.returncode, processes=len(calls), calls=dict(sorted(counts.items())))
    print(backend, report["total"], "tests,", len(report["failures"]), "failures,",
          len(report["errors"]), "errors,", len(report["skipped"]), "skips,", counts, flush=True)
    return report


def main(out, label, suite, installation):
    check_ref("upstream")
    revision = REFS["upstream"][1]
    package = LOCAL / ("install-" + label) if label else installation.resolve()
    library = package / PACKAGE
    binary, = [p for p in library.glob("_native.*") if p.suffix in (".so", ".pyd")]
    artifacts = {"sha256": binary, "adapter_sha256": library / "__init__.py"}
    if (library / "project.py").exists():
        artifacts["project_sha256"] = library / "project.py"
    hashes = {key: sha256(p.read_bytes()).hexdigest() for key, p in artifacts.items()}
    if label:
        expected = read(ROOT / "results/next" / label / "release/environment.json")["extension"]
        assert expected["release"] and all(expected[k] == v for k, v in hashes.items())
    if out.exists():
        raise FileExistsError(out)
    deps = LOCAL / ("utest-deps" if suite == "utest" else "atest-deps")
    dependencies = {d.name: d.version for d in metadata.distributions(path=[str(deps)])}
    if not dependencies:
        raise RuntimeError(f"Install pinned RF test dependencies into {deps}")
    source = subprocess.check_output(["git", "-C", RF, "archive", "--format=zip", revision])
    workspace = Path(tempfile.mkdtemp(prefix="rf-", dir=LOCAL))
    # All children must see the same test adapter, even during long runs.
    runner = (RUNNER / "rf_suite_runner.py").read_bytes()
    (workspace / "rf_suite_runner.py").write_bytes(runner)
    print("Run logs and extracted test data in", workspace.relative_to(ROOT), flush=True)
    runs = {b: execute(workspace, source, b, package, suite, deps) for b in ("python", "rust")}
    check_ref("upstream")
    assert all(sha256(p.read_bytes()).hexdigest() == hashes[k] for k, p in artifacts.items())
    record = dict(revision=revision, python=sys.version.split()[0], suite=suite,
                  runner_sha256=sha256(runner).hexdigest(),
                  dependencies=dict(sorted(dependencies.items())), extension=hashes, runs=runs)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
    if any(run["exit_code"] or run["errors"] or run["failures"] or run["unexpected_successes"]
           for run in runs.values()):
        return 1
    return int(runs["python"] != runs["rust"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("suite", choices=("utest", "parsing"))
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--label", help="Verify a scripts/round.py build against its archive")
    origin.add_argument("--installation", type=Path, help="Separate pip --target for a fresh Release wheel")
    args = parser.parse_args()
    sys.exit(main(args.out, args.label, args.suite, args.installation))
