import importlib.util
from io import BytesIO
from pathlib import Path
import shutil
import tempfile
import unittest
from zipfile import ZipFile

TOOL = Path(__file__).resolve().parents[1] / "tools/package_alpha.py"
spec = importlib.util.spec_from_file_location("package_alpha", TOOL)
pkg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pkg)


class PackageTests(unittest.TestCase):
    def test_exact_source_zip_shape_and_bytes(self):
        manifest, data = pkg.contents(pkg.ROOT)
        first = pkg.archive(manifest, data)
        self.assertEqual(first, pkg.archive(manifest, dict(reversed(list(data.items())))))
        with ZipFile(BytesIO(first)) as z:
            p = f"powerfusion-{manifest['version']}/"
            self.assertEqual(z.namelist(), [p + rel for rel in sorted(data)])
            self.assertIsNone(z.testzip())
            for name in z.namelist():
                self.assertEqual(z.read(name), data[name.removeprefix(p)])
                self.assertFalse(any(part.startswith(".") for part in name.split("/")))

    def test_packager_rejects_symlink_even_for_an_allowlisted_name(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            shutil.copytree(pkg.ROOT / "custom_components", path / "custom_components")
            for rel in pkg.PUBLIC:
                target = path / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((pkg.ROOT / rel).read_bytes())
            (path / "hacs.json").unlink()
            (path / "hacs.json").symlink_to(pkg.ROOT / "hacs.json")
            with self.assertRaisesRegex(ValueError, "symlinks"):
                pkg.contents(path)

    def test_release_gate_requires_explicit_identity_and_license_file(self):
        manifest, data = pkg.contents(pkg.ROOT)
        self.assertTrue(pkg.check_release(manifest, data, None))
        repo = "approved-owner/powerfusion"
        fixture = {**manifest, "codeowners": ["@approved-owner"],
                   "documentation": f"https://github.com/{repo}/blob/main/docs/INSTALLATION.md",
                   "issue_tracker": f"https://github.com/{repo}/issues"}
        self.assertEqual(pkg.check_release(fixture, {"LICENSE": b"test fixture, not a grant"}, repo), [])
        self.assertEqual(pkg.check_release(fixture, {}, repo), ["no approved license file"])
        self.assertTrue(pkg.check_release(fixture, {"LICENSE": b"fixture"}, "unrelated/powerfusion"))
