"""Inventory the lockfile and retain notices for bundled dependencies."""
from collections import defaultdict
import json
from pathlib import Path
import subprocess


def cargo(*args):
    return subprocess.check_output(["cargo", *args, "--locked", "--offline"], text=True)


packages = json.loads(cargo("metadata", "--all-features", "--format-version", "1"))["packages"]
tree = cargo("tree", "--features", "python", "--target", "all", "-e", "normal,build",
             "--prefix", "none", "--format", "{p}")
runtime = {tuple(row.split()[:2]) for row in tree.splitlines()}
inventory = """# Third-party components

The Python package depends on [Robot Framework](https://github.com/robotframework/robotframework)
under Apache-2.0. See NOTICE for adaptation details. External benchmark projects
are retrieved separately and are not distributed.

Build and test tools include maturin (MIT or Apache-2.0), pytest (MIT),
psutil (BSD-3-Clause), CPython and Rust. See requirements-dev.txt for pinned
Python tools. The Windows build used GNU binutils and the libraries supplied
by Rust. Review platform and binary licensing before distribution.

## Cargo.lock inventory

License expressions come from crate metadata. The build column includes all
target-specific build and normal dependencies of the Python feature.
See THIRD_PARTY_LICENSES.txt for their texts. Regenerate after cargo fetch
with python scripts/notices.py.

|Crate|Version|License|Build|
|---|---|---|---|
"""
texts = defaultdict(list)
for p in sorted(packages, key=lambda p: (p["name"], p["version"])):
    if not p["source"]:
        continue
    name, version = p["name"], p["version"]
    build = (name, "v"+version) in runtime
    inventory += (f"|[{name}](https://crates.io/crates/{name}/{version})|{version}|"
                  f"{p['license']}|{'yes' if build else 'dev'}|\n")
    if not build:
        continue
    parent = Path(p["manifest_path"]).parent
    found = False
    for file in sorted(parent.iterdir()):
        # The r-efi package includes the license texts in AUTHORS.
        if file.is_file() and (file.name.lower().startswith(("license", "copying", "notice"))
                               or (name == "r-efi" and file.name == "AUTHORS")):
            body = "\n".join(line.rstrip() for line in file.read_text(encoding="utf8").strip().splitlines())
            texts[body].append(f"{name} {version} / {file.name}")
            found = True
    if not found:
        print("Review missing text", name)
Path("THIRD_PARTY.md").write_text(inventory, encoding="utf8", newline="\n")
with Path("THIRD_PARTY_LICENSES.txt").open("w", encoding="utf8", newline="\n") as stream:
    for text, credits in texts.items():
        stream.write("="*75 + "\n" + "\n".join(credits) + "\n\n" + text + "\n")
