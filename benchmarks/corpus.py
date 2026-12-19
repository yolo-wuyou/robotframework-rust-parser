"""Pinned public inputs and deterministic, generated UTF-8 suites."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
REFS = json.loads((ROOT / "refs.json").read_text(encoding="utf8"))
RF = LOCAL / "refs" / "upstream"
SIZES = (10, 100, 1000, 10000)
DATASETS = ["helsinki", "spryker", *(f"n{x}" for x in SIZES), "stress"]


def check_ref(name):
    path = LOCAL / "refs" / name
    actual = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True)
    if actual.strip() != REFS[name][1]:
        raise RuntimeError(f"Wrong revision of {name}")
    if subprocess.check_output(["git", "-C", path, "status", "--porcelain"]):
        raise RuntimeError(f"Dirty reference {name}")


def fetch(names):
    for name in names:
        repo, rev = REFS[name]
        path = LOCAL / "refs" / name
        if not path.exists():
            subprocess.run(["git", "init", "-q", path], check=True)
            for args in [
                ["config", "core.autocrlf", "false"],
                ["fetch", "--depth=1", f"https://github.com/{repo}.git", rev],
                ["checkout", "--detach", rev],
            ]:
                subprocess.run(["git", "-C", path, *args], check=True)
        check_ref(name)


def generated(i):
    header = f"*** Settings ***\nDocumentation    文档 {i}\n*** Test Cases ***\nCase {i}\n"
    variants = (
        "    Log    hello world    # note\n    ...    more\n",
        "    IF    $ok\n        Log    ${name}\n    END\n",
        "| | Log | café 🦀 |\n| | Log | ${CURDIR} |\n",
        "\tLog\tHello\n    No Operation\n",
        "    FOR    ${x}    IN    a    b\n        Log    ${x}\n    END\n",
    )
    text = header + variants[i % len(variants)]
    return text.replace("\n", "\r\n") if i % 3 == 0 else text


def write_once(path, text):
    data = text.encode()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    elif path.read_bytes() != data:
        raise RuntimeError(f"Generated input changed: {path.name}")


def generate(n=10000):
    for i in range(n):
        write_once(synthetic(i), generated(i))
    write_once(LOCAL / "generated/stress.robot",
               "*** Test Cases ***\nLarge\n" + "    Log    中文 🦀    ${value}\n" * 30000)


def synthetic(i):
    return LOCAL / f"generated/{i // 1000}/case{i:05}.robot"


def paths(name):
    if name == "stress":
        return [LOCAL / "generated/stress.robot"]
    if name.startswith("n"):
        return [synthetic(i) for i in range(int(name[1:]))]
    root = LOCAL / "refs" / name
    return sorted((p for p in root.rglob("*") if p.suffix.lower() in {".robot", ".resource"}
                   and p.is_file()), key=lambda p: p.relative_to(root).as_posix())


def kind(p):
    if p.name.lower() == "__init__.robot":
        return "init"
    return "resource" if p.suffix.lower() == ".resource" else "suite"


if __name__ == "__main__":
    fetch(sys.argv[1:] or REFS)
    generate()
