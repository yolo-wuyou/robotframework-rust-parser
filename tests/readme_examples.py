"""Run the README examples against the installed wheel from the repository root."""
from pathlib import Path
import re
import subprocess
import sys

import robotframework_rust_parser as parser

ROOT = Path(__file__).resolve().parents[1]


def examples(filename):
    text = (ROOT / filename).read_text(encoding="utf8")
    return re.findall(r"^```python\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)


def main():
    if not parser._native.release:
        raise RuntimeError("Install the Release wheel before running the examples")
    snippets = examples("README.md")
    if len(snippets) != 2 or snippets != examples("README.zh-CN.md"):
        raise AssertionError("Keep both runnable examples in sync across the two READMEs")
    expected = ("Greet the team 5\n[('世界', 6, 13)]\n", "")
    for code, output in zip(snippets, expected, strict=True):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-c", code],
            cwd=ROOT, stdout=subprocess.PIPE, encoding="utf8", check=True,
        )
        if result.stdout != output:
            raise AssertionError((result.stdout, output))
    print("Both READMEs match. The model, token positions and workspace refresh passed.")


if __name__ == "__main__":
    main()
