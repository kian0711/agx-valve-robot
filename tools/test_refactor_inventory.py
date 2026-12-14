"""Offline inventory and drift checks on a temporary package layout."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import refactor_inventory as inv


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.private = self.root / "runtime-private"
        self.private.mkdir()
        for package in inv.PACKAGES:
            dest = self.root / "install" / package
            dest.mkdir(parents=True)
            (dest / "module.py").write_text("example")
        self.src = self.root / inv.SRC / inv.WEB
        (self.src / inv.WEB).mkdir(parents=True)
        self.mod = self.src / inv.WEB / "driver.py"
        self.mod.write_text("original")
        build = self.root / "build" / inv.WEB
        build.mkdir(parents=True)
        (build / inv.WEB).symlink_to(self.src / inv.WEB)
        self.alias = dest / "resource"
        self.alias.symlink_to(self.mod)
        login = self.root / "deploy/web-login"
        login.mkdir(parents=True)
        for name in ("login.html", "login_server.py"):
            (login / name).write_text("example")

    def snapshot(self):
        with patch.object(inv.subprocess, "check_output", return_value="offline"):
            return inv.capture(self.root, self.private)

    def test_capture_is_private_and_deduplicated(self):
        out = self.snapshot()
        self.assertEqual(out.stat().st_mode & 0o777, 0o700)
        with ZipFile(out / "payload.zip") as archive:
            self.assertEqual(len(archive.namelist()), 2)
        self.mod.write_text("changed")
        with self.assertRaisesRegex(ValueError, "differ"):
            inv.verify(out, self.root)

    def test_extra_and_removed_files(self):
        out = self.snapshot()
        extra = self.alias.parent / "extra.py"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "differ"):
            inv.verify(out, self.root)
        extra.unlink()
        self.alias.unlink()
        with self.assertRaisesRegex(ValueError, "differ"):
            inv.verify(out, self.root)

    def test_private_link_rejected(self):
        target = self.private / "outside"
        target.touch()
        self.alias.unlink()
        self.alias.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "target"):
            inv.inventory(self.root)

    def test_corrupt_manifest_and_archive(self):
        out = self.snapshot()
        with ZipFile(out / "payload.zip", "a") as archive:
            archive.writestr("unexpected", b"")
        with self.assertRaisesRegex(ValueError, "payload"):
            inv.verify(out, self.root)
        (out / "manifest.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "manifest"):
            inv.verify(out, self.root)


if __name__ == "__main__":
    unittest.main()
