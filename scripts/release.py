"""Prepare and validate candidate distributions. Never upload or tag anything."""
import argparse
from email.parser import BytesParser
from email.policy import default
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
from zipfile import ZipFile

from packaging.utils import parse_wheel_filename
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
NAME = "robotframework-rust-parser"
MODULE = NAME.replace("-", "_")
LICENSES = {"LICENSE", "NOTICE", "THIRD_PARTY.md", "THIRD_PARTY_LICENSES.txt"}
PLATFORMS = {"win_amd64", "manylinux_2_17_x86_64", "macosx_arm64"}
INTERPRETERS = {"cp310", "cp311", "cp312", "cp313", "cp314"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def candidate():
    def field(path):
        versions = re.findall(r'^version = "([^"]+)"$', (ROOT / path).read_text("utf8"), re.M)
        value, = versions
        return value

    version = field("pyproject.toml")
    require(re.fullmatch(r"\d+\.\d+\.\d+rc[1-9]\d*", version), "Expected a release candidate")
    require(Version(field("Cargo.toml")) == Version(version), "Rust and Python versions differ")
    require(f"{NAME}=={version}" in (ROOT / "PYPI.md").read_text("utf8"), "Stale PyPI example")
    return version


def sources():
    fixed = LICENSES | {"Cargo.toml", "Cargo.lock", "pyproject.toml", "PYPI.md", "benches/tokenizer.rs"}
    return fixed | {p.relative_to(ROOT).as_posix() for pattern in ("src/**/*.rs", f"python/{MODULE}/*.py")
                    for p in ROOT.glob(pattern)}


def metadata(content, version):
    info = BytesParser(policy=default).parsebytes(content)
    require(info["Name"] == NAME and info["Version"] == version, "Unexpected distribution")
    require(info["License-Expression"] == "Apache-2.0" and
            set(info.get_all("License-File", [])) == LICENSES, "Unexpected licensing")
    require(info["Requires-Python"] == ">=3.10" and
            info.get_all("Requires-Dist") == ["robotframework>=7.5,<7.6"], "Unexpected dependencies")
    require(info.get_payload(decode=True).decode().strip() == (ROOT / "PYPI.md").read_text("utf8").strip(),
            "Wrong project description")


def check_sdist(path, version):
    prefix = f"{MODULE}-{version}/"
    expected = sources() | {"PKG-INFO"}
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            name = member.name.removeprefix(prefix)
            require(member.isfile() and member.name.startswith(prefix) and name in expected,
                    f"Invalid, extra or duplicate archive member: {member.name}")
            expected.remove(name)
            data = archive.extractfile(member).read()
            if name == "PKG-INFO":
                metadata(data, version)
            else:
                require(data == (ROOT / name).read_bytes(), f"Source differs: {name}")
    require(not expected, f"Missing sdist files: {expected}")


def build_sdist(out, version):
    # A dirty working tree can contain unrelated virtual environments and licenses.
    (ROOT / ".local").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=ROOT / ".local", prefix="sdist-"))
    for name in sorted(sources()):
        src = ROOT / name
        require(src.resolve() == src and src.is_file(), f"Unexpected source path: {name}")
        (stage / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, stage / name)
    subprocess.run(["maturin", "sdist", "--out", "built"], cwd=stage, check=True)
    source, = (stage / "built").glob("*.tar.gz")
    require(source.name == f"{MODULE}-{version}.tar.gz", source.name)
    check_sdist(source, version)
    out.mkdir(parents=True, exist_ok=True)
    with (out / source.name).open("xb") as handle:
        handle.write(source.read_bytes())
    print(source.name, "verified against", len(sources()), "source files")


def wheel_target(path, version):
    name, ver, build, tags = parse_wheel_filename(path.name)
    require(name == NAME and str(ver) == version and not build, path.name)
    py, = {tag.interpreter for tag in tags}
    require(py in INTERPRETERS and all(t.abi == py for t in tags), path.name)
    platforms = {re.sub(r"^macosx_\d+_\d+_arm64$", "macosx_arm64", t.platform) for t in tags}
    require(platforms <= PLATFORMS | {"manylinux2014_x86_64"}, path.name)
    platform, = platforms & PLATFORMS
    with ZipFile(path) as wheel:
        info = f"{MODULE}-{version}.dist-info/"
        sbom = info + f"sboms/{NAME}.cyclonedx.json"
        component = json.loads(wheel.read(sbom))["metadata"]["component"]
        require(component["name"] == NAME and Version(component["version"]) == ver, "SBOM mismatch")
        suffix = ".pyd" if platform == "win_amd64" else ".so"
        native, = [n for n in wheel.namelist() if n.startswith(MODULE + "/_native.")
                   and n.endswith(suffix) and n.count("/") == 1]
        allowed = {native, sbom, info + "METADATA", info + "WHEEL", info + "RECORD"}
        allowed.update(info + "licenses/" + name for name in LICENSES)
        for file in (ROOT / "python" / MODULE).glob("*.py"):
            name = MODULE + "/" + file.name
            allowed.add(name)
            require(wheel.read(name) == file.read_bytes(), f"Adapter differs: {name}")
        require(sorted(allowed) == sorted(wheel.namelist()), "Unexpected wheel contents")
        metadata(wheel.read(info + "METADATA"), version)
        for item in LICENSES:
            require(wheel.read(info + "licenses/" + item) == (ROOT / item).read_bytes(), item)
    return py, platform


def bundle(out, version, manifest, full):
    paths = sorted(out.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in paths), "Unexpected directory or link")
    sdist = out / f"{MODULE}-{version}.tar.gz"
    check_sdist(sdist, version)
    targets = [wheel_target(p, version) for p in paths if p != sdist]
    require(targets and len(set(targets)) == len(targets), "Empty or duplicate wheel matrix")
    if full:
        expected = {(py, platform) for py in INTERPRETERS for platform in PLATFORMS}
        require(set(targets) == expected, f"Missing wheels: {expected - set(targets)}")
    with manifest.open("x", encoding="utf8", newline="\n") as handle:
        for p in paths:
            handle.write(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n")
    print(version, len(targets), "wheels and one sdist verified")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=["version", "sdist", "bundle"])
    cli.add_argument("--dist", type=Path, default=Path("dist"))
    cli.add_argument("--manifest", type=Path, default=Path("SHA256SUMS"))
    cli.add_argument("--local", action="store_true", help="Allow a partial matrix for local smoke tests")
    args = cli.parse_args()
    version = candidate()
    if args.command == "version":
        print(version)
    elif args.command == "sdist":
        build_sdist(args.dist, version)
    else:
        bundle(args.dist, version, args.manifest, not args.local)
