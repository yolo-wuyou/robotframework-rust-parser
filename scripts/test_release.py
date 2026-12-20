"""Regression checks against the actual artifacts, including fail-closed release checks."""
import io
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from zipfile import ZipFile

from release import ROOT, bundle, candidate, check_sdist, wheel_target


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = candidate()
        cls.wheel = next(DIST.glob("*.whl"))
        cls.source, = DIST.glob("*.tar.gz")
        (ROOT / ".local").mkdir(exist_ok=True)

    def setUp(self):
        self.output = Path(tempfile.mkdtemp(dir=ROOT / ".local", prefix="check-release-"))

    def test_partial_matrix_is_never_publishable(self):
        folder = self.output / "dist"
        folder.mkdir()
        for p in (self.wheel, self.source):
            shutil.copyfile(p, folder / p.name)
        manifest = self.output / "SHA256SUMS"
        with self.assertRaisesRegex(ValueError, "Missing wheels"):
            bundle(folder, self.version, manifest, full=True)
        self.assertFalse(manifest.exists())
        bundle(folder, self.version, manifest, full=False)
        with self.assertRaises(FileExistsError):
            bundle(folder, self.version, manifest, full=False)

    def test_unrelated_license_rejected(self):
        archive = self.output / self.source.name
        with tarfile.open(archive, "w:gz") as out, tarfile.open(self.source) as src:
            for entry in src:
                out.addfile(entry, src.extractfile(entry))
            extra = tarfile.TarInfo(entry.name.split("/")[0] + "/.local/dependency/LICENSE")
            out.addfile(extra, io.BytesIO())
        with self.assertRaisesRegex(ValueError, "extra or duplicate"):
            check_sdist(archive, self.version)

    def test_adapter_tampering_rejected(self):
        path = self.output / self.wheel.name
        with ZipFile(self.wheel) as src, ZipFile(path, "x") as out:
            for name in src.namelist():
                out.writestr(name, b"" if name.endswith("/project.py") else src.read(name))
        with self.assertRaisesRegex(ValueError, "Adapter differs"):
            wheel_target(path, self.version)

    def test_wrong_version_rejected(self):
        with self.assertRaises(ValueError):
            wheel_target(self.wheel, "0.0.0rc1")

    def test_generic_linux_tag_rejected(self):
        stem = self.wheel.name.rsplit("-", 1)[0]
        with self.assertRaises(ValueError):
            wheel_target(self.output / (stem + "-linux_x86_64.whl"), self.version)


if __name__ == "__main__":
    DIST = Path(sys.argv.pop(1))
    unittest.main()
