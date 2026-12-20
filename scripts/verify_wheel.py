"""Check the distribution, not a source checkout, from an installed environment."""
import argparse
from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
from importlib import metadata
import io
import json
from pathlib import Path
from zipfile import ZipFile

import robot
from robot.api import parsing as ref
import robotframework_rust_parser as candidate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    with ZipFile(args.wheel) as z:
        names = z.namelist()
        record = next(n for n in names if n.endswith(".dist-info/RECORD"))
        listing = list(csv.reader(io.StringIO(z.read(record).decode("utf8"))))
        assert sorted(row[0] for row in listing) == sorted(names)
        for name, digest, size in listing:
            content = z.read(name)
            if name == record:
                assert not size and not digest
                continue
            assert int(size) == len(content)
            expected = urlsafe_b64encode(sha256(content).digest()).rstrip(b"=").decode()
            assert digest == "sha256=" + expected
            for path in (Path.cwd(), Path.home()):
                for value in (str(path), path.as_posix(), path.as_uri()):
                    assert value.encode().lower() not in content.lower(), name
        sbom = json.loads(z.read(next(n for n in names if n.endswith(".cyclonedx.json"))))
        assert sbom["metadata"]["component"]["name"] == "robotframework-rust-parser"
        for expected in ("LICENSE", "NOTICE", "THIRD_PARTY.md", "THIRD_PARTY_LICENSES.txt"):
            assert any(n.endswith("/"+expected) for n in names), (expected, names)
        assert all(".local/" not in name for name in names)
        assert z.read(next(n for n in names if n.endswith((".pyd", ".so")))) == Path(
            candidate._native.__file__).read_bytes()
        assert z.read("robotframework_rust_parser/__init__.py") == Path(candidate.__file__).read_bytes()
        assert z.read("robotframework_rust_parser/project.py") == Path(candidate.__file__).with_name(
            "project.py").read_bytes()
    assert candidate._native.release
    assert not list(candidate.ProjectIndex().update([]))
    for prefix, source in [
        ("get_", "*** Test Cases ***\nExample\n    Log    🦀\n"),
        ("get_resource_", "*** Keywords ***\nNew Word\n    Log    hello\n"),
        ("get_init_", "*** Settings ***\nSuite Setup    Log    hello\n"),
    ]:
        assert list(getattr(ref, prefix+"tokens")(source)) == list(getattr(candidate, prefix+"tokens")(source))
        expected, actual = io.StringIO(), io.StringIO()
        getattr(ref, prefix+"model")(source).save(expected)
        getattr(candidate, prefix+"model")(source).save(actual)
        assert expected.getvalue() == actual.getvalue()
    result = dict(filename=args.wheel.name, robot=robot.__version__,
                  sha256=sha256(args.wheel.read_bytes()).hexdigest(), record_verified=True,
                  package=metadata.version("robotframework-rust-parser"), release=True,
                  entrypoints=6, wheel_members=names)
    print(result)
    with args.report.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
