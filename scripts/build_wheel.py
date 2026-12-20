"""Build the project's unsigned local Release wheel with portable source paths."""
import argparse
from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED


def portable_env(root):
    env = os.environ.copy()
    flags = env.get("CARGO_ENCODED_RUSTFLAGS", "")
    existing = flags.split("\x1f") if flags else env.get("RUSTFLAGS", "").split()
    for path, label in [(Path.home(), "/home/builder"), (root, "/project")]:
        existing.append(f"--remap-path-prefix={path}={label}")
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(existing)
    return env


def portable_sbom(data, root):
    sbom = json.loads(data)
    component = sbom["metadata"]["component"]
    local = component.get("bom-ref", "")
    if local.startswith("path+file:"):
        if root.as_uri().lower() not in local.lower():
            raise ValueError("Unexpected source location in SBOM")
        # All references to this local component must change together.
        portable = "pkg:cargo/" + component["name"] + "@" + component["version"]
        return (json.dumps(sbom, indent=2).replace(local, portable) + "\n").encode()
    return data


def assemble(source, dest, root):
    with ZipFile(source) as archive:
        record = next(n for n in archive.namelist() if n.endswith(".dist-info/RECORD"))
        members = {}
        for name in archive.namelist():
            if name == record:
                continue
            if name.endswith(("RECORD.jws", "RECORD.p7s")):
                raise ValueError("Expected an unsigned development wheel")
            data = archive.read(name)
            if name.endswith(".cyclonedx.json"):
                data = portable_sbom(data, root)
            for path in [root, Path.home()]:
                for spelling in (str(path), path.as_posix(), path.as_uri()):
                    if spelling.encode().lower() in data.lower():
                        raise ValueError(f"Build path remains in {name}")
            members[name] = data
    listing = io.StringIO(newline="")
    writer = csv.writer(listing, lineterminator="\n")
    for name, data in members.items():
        digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
        writer.writerow((name, "sha256=" + digest, len(data)))
    writer.writerow((record, "", ""))
    dest.mkdir(parents=True, exist_ok=True)
    wheel = dest / source.name
    with ZipFile(wheel, "x", ZIP_DEFLATED) as output:
        for name, data in members.items():
            output.writestr(name, data)
        output.writestr(record, listing.getvalue())
    print(wheel, sha256(wheel.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--manylinux", action="store_true",
                        help="Use Zig to target glibc 2.17 on Linux")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    (project / ".local").mkdir(exist_ok=True)
    build = Path(tempfile.mkdtemp(prefix="wheel-", dir=project / ".local"))
    command = ["maturin", "build", "--locked", "--release", "--strip",
               "--out", str(build), "-i", sys.executable]
    if args.manylinux:
        command.extend(["--zig", "--compatibility", "manylinux_2_17"])
    if args.offline:
        command.append("--offline")
    subprocess.run(command, check=True, cwd=project, env=portable_env(project))
    [wheel] = build.glob("*.whl")
    assemble(wheel, args.out, project)
