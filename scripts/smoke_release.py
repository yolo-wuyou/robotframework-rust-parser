"""Install a single local artifact in a clean environment, without falling back to PyPI for it."""
import argparse
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import venv

from release import NAME, ROOT, candidate, require


def smoke(kind, dist, deps):
    version = candidate()
    artifact, = dist.glob("*.whl" if kind == "wheel" else "*.tar.gz")
    (ROOT / ".local").mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=ROOT / ".local", prefix=f"pip-{kind}-"))
    env = {k: v for k, v in os.environ.items()
           if k not in {"PYTHONPATH", "PYTHONHOME", "PYO3_PYTHON", "VIRTUAL_ENV"}}
    env["PYTHONNOUSERSITE"] = "1"
    if deps:
        env["CARGO_NET_OFFLINE"] = "true"
    venv.EnvBuilder(with_pip=True).create(directory)
    python = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def run(*args):
        subprocess.run([python, "-B", *args], cwd=ROOT, env=env, check=True)

    # Use the package pin and a local wheelhouse when testing offline. On hosted
    # runners use a direct path so the index can supply only the dependencies.
    flags = ["--no-index", "--find-links", deps.resolve(), "--find-links", dist.resolve()] if deps else []
    selection = "--only-binary=:all:" if kind == "wheel" else "--no-binary=" + NAME
    run("-m", "pip", "--isolated", "install", "--no-cache-dir", "--disable-pip-version-check",
        *flags, selection, "--report", directory / "install.json",
        f"{NAME}=={version}" if deps else artifact)
    installed = json.loads((directory / "install.json").read_bytes())["install"]
    record, = [r for r in installed if r["metadata"]["name"] == NAME]
    require(record["download_info"]["url"] == artifact.resolve().as_uri() and
            record["metadata"]["version"] == version, "pip selected a different file")
    run("-m", "pip", "check")
    run("tests/readme_examples.py")
    example, = (ROOT / "PYPI.md").read_text("utf8").split("```python\n")[1:]
    run("-I", "-c", example.split("```")[0])
    if kind == "wheel":
        run("scripts/verify_wheel.py", artifact, directory / "wheel.json")
    print(kind, version, "passed in an isolated environment")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["wheel", "sdist"])
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    parser.add_argument("--deps", type=Path, help="Offline wheelhouse for Robot Framework and maturin")
    ns = parser.parse_args()
    smoke(ns.kind, ns.dist, ns.deps)
