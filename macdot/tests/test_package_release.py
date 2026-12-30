"""Offline release workflow tests with tiny app fixtures and no signing key."""
from pathlib import Path
import os
import plistlib
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import package_release as pkg


class ReleasePackageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.app = self.root / pkg.updates.APP
        exe = self.app / pkg.updates.EXE
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"fixture")
        exe.chmod(0o755)
        (self.app/"Contents/Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": pkg.updates.BUNDLE,
            "CFBundleExecutable": exe.name,
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": pkg.updates.VERSION,
        }))
        self.zip = self.root / f"LiveLens-{pkg.updates.VERSION}-Mac-Dot-arm64.zip"

    def test_real_updater_unpack_preserves_exec_and_relative_links(self):
        base = self.app / "Contents/Frameworks"
        base.mkdir()
        for name in (".DS_Store", "._resource"):
            (base/name).write_bytes(b"not distributable")
        (base/"resource").symlink_to("../MacOS/LiveLens")
        pkg._archive(self.app,self.zip)
        with ZipFile(self.zip) as z:
            self.assertTrue(all(not item.extra and not Path(item.filename).name.startswith(".")
                                for item in z.infolist()))
        work = self.root / "stage"
        work.mkdir()
        restored = pkg.updates._unpack(self.zip, work, Event())
        link = restored / "Contents/Frameworks/resource"
        self.assertEqual(os.readlink(link), "../MacOS/LiveLens")
        self.assertEqual(link.read_bytes(), b"fixture")
        self.assertTrue(os.access(link,os.X_OK))
        pkg._release_check(self.zip,pkg.digest(self.zip))

    def test_no_external_links_or_existing_destination(self):
        (self.app/"Contents/bad").symlink_to(self.root)
        with self.assertRaises(ValueError):
            pkg._archive(self.app,self.zip)
        with self.assertRaises(FileExistsError):
            pkg.package(self.app,self.root)
        with self.assertRaises(ValueError):
            pkg.package(self.app,pkg.ROOT/"release")

    def test_adhoc_bundle_cannot_auto_install_updates(self):
        with patch.object(pkg.subprocess, "check_output", return_value="arm64"), \
             patch.object(pkg.subprocess, "run") as run, patch.object(pkg.updates, "TEAM_ID",""):
            run.return_value.stderr="Signature=adhoc\n"
            status=pkg._identity(self.app,False)
            self.assertEqual(status["signature"],"ad-hoc")
            self.assertFalse(status["updater_signature_accepted"])
            with self.assertRaises(RuntimeError):
                pkg._identity(self.app,True)


if __name__ == "__main__":
    unittest.main()
