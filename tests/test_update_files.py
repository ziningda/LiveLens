"""Offline installer tests. Executables here are inert byte strings."""
from pathlib import Path
import os
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import warnings
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import update_files as uf


class UpdateFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.app = self.root / "应用"
        self.stage = self.root / "stage"
        self.backup = self.root / "backup"
        self.archive = self.root / "update.zip"
        self.app.mkdir()
        self.exe = self.app / "LiveLens.exe"
        self.exe.write_bytes(b"old")
        self.ini = self.app / "LiveLens.ini"
        self.ini.write_bytes(b"settings")
        self.previous = self.app / "_internal" / "old.dll"
        self.previous.parent.mkdir()
        self.previous.write_bytes(b"previous")

    def make(self, *extra, include_exe=True, method=ZIP_DEFLATED):
        with ZipFile(self.archive, "w", compression=method) as z:
            if include_exe:
                z.writestr("LiveLens/LiveLens.exe", b"new")
            for name, data in extra:
                z.writestr(name, data)

    def prepare(self):
        self.make(("LiveLens/_internal/old.dll", b"updated"),
                  ("LiveLens/docs/new/guide.md", b"new file"))
        uf.unpack(self.archive, self.stage, patch=True)

    def assert_original(self):
        self.assertEqual(self.exe.read_bytes(), b"old")
        self.assertEqual(self.ini.read_bytes(), b"settings")
        self.assertEqual(self.previous.read_bytes(), b"previous")
        self.assertFalse((self.app / "docs/new/guide.md").exists())

    def rejected(self, patch=True):
        with self.assertRaises((ValueError, BadZipFile, OSError)):
            uf.unpack(self.archive, self.stage, patch=patch)
        self.assertFalse(self.stage.exists())
        self.assert_original()

    def test_patch_updates_then_launches_once_with_backups_and_preserved_preferences(self):
        self.prepare()
        extra = self.app / "用户导出.txt"
        extra.write_bytes(b"local notes")
        calls = []

        def launch():
            self.assertEqual(self.exe.read_bytes(), b"new")
            self.assertEqual(self.previous.read_bytes(), b"updated")
            self.assertEqual((self.app / "docs/new/guide.md").read_bytes(), b"new file")
            self.assertEqual((self.backup / "LiveLens.exe").read_bytes(), b"old")
            self.assertEqual((self.backup / "_internal/old.dll").read_bytes(), b"previous")
            calls.append(True)

        uf.apply(self.stage, self.app, self.backup, launch)
        self.assertEqual(calls, [True])
        self.assertEqual(self.ini.read_bytes(), b"settings")
        self.assertEqual(extra.read_bytes(), b"local notes")
        self.assertFalse((self.backup / "LiveLens.ini").exists())

    def test_complete_package_unchanged_model_not_replaced(self):
        model = self.app / "models/base/model.bin"
        model.parent.mkdir(parents=True)
        model.write_bytes(b"data")
        old = model.stat()
        self.make(*[("LiveLens/" + key, b"data") for key in sorted(uf._FULL)],
                  ("LiveLens/_internal/runtime.dist-info/REQUESTED", b""))
        uf.unpack(self.archive, self.stage, patch=False)
        self.assertEqual((self.stage / "_internal/base_library.zip").read_bytes(), b"data")
        uf.apply(self.stage, self.app, self.backup, lambda: None)
        self.assertTrue(os.path.samestat(old, model.stat()))
        self.assertFalse((self.backup / "models/base/model.bin").exists())
        self.assertEqual((self.app / "ocrpacks/tessdata/jpn.traineddata").read_bytes(), b"data")
        self.assertEqual(self.ini.read_bytes(), b"settings")

    def test_launch_failure_rolls_back_all_replacements_and_new_files(self):
        self.prepare()
        launch = Mock(side_effect=TimeoutError("startup failed"))
        with self.assertRaisesRegex(TimeoutError, "startup failed"):
            uf.apply(self.stage, self.app, self.backup, launch)
        launch.assert_called_once_with()
        self.assert_original()
        self.assertFalse((self.app / "docs").exists())

    def test_launch_failure_keeps_unrelated_new_data(self):
        self.prepare()
        note = self.app / "docs/new/notes.txt"

        def launch():
            note.write_bytes(b"not managed by the installer")
            raise RuntimeError("failed")

        with self.assertRaisesRegex(RuntimeError, "failed"):
            uf.apply(self.stage, self.app, self.backup, launch)
        self.assert_original()
        self.assertTrue(note.exists())

    def test_install_error_after_backup_rolls_back_before_launch(self):
        self.prepare()
        replace = os.replace
        launch = Mock()

        def blocked(src, dst):
            if src == self.stage / "LiveLens.exe":
                raise PermissionError("locked")
            replace(src, dst)

        with patch.object(uf.os, "replace", blocked), self.assertRaises(PermissionError):
            uf.apply(self.stage, self.app, self.backup, launch)
        launch.assert_not_called()
        self.assert_original()

    def test_incomplete_rollback_keeps_recovery_copy_and_restores_remaining_files(self):
        self.prepare()
        replace = os.replace

        def blocked(src, dst):
            if src == self.backup / "LiveLens.exe":
                raise PermissionError("locked by process")
            replace(src, dst)

        with patch.object(uf.os, "replace", blocked), self.assertRaises(uf.RollbackError):
            uf.apply(self.stage, self.app, self.backup, Mock(side_effect=RuntimeError("failed")))
        self.assertEqual((self.backup / "LiveLens.exe").read_bytes(), b"old")
        self.assertEqual(self.previous.read_bytes(), b"previous")
        self.assertEqual(self.ini.read_bytes(), b"settings")
        self.assertFalse((self.app / "docs/new/guide.md").exists())

    def test_reject_unmanaged_stage_and_existing_backup(self):
        self.prepare()
        launch = Mock()
        injected = self.stage / "LiveLens.ini"
        injected.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            uf.apply(self.stage, self.app, self.backup, launch)
        injected.unlink()
        self.backup.mkdir()
        with self.assertRaises(FileExistsError):
            uf.apply(self.stage, self.app, self.backup, launch)
        launch.assert_not_called()
        self.assert_original()

    def test_existing_stage_and_nested_backup_rejected(self):
        self.prepare()
        with self.assertRaises(FileExistsError):
            uf.unpack(self.archive, self.stage, patch=True)
        for parent in (self.stage, self.app):
            with self.subTest(parent=parent), self.assertRaises(ValueError):
                uf.apply(self.stage, self.app, parent / "backup", lambda: None)
        self.assert_original()

    def test_no_reparse_point_in_stage_app_ancestors_or_destination(self):
        self.prepare()
        real = Path.lstat
        launch = Mock()
        # Non-admin Windows accounts cannot always create symlinks. Simulate the
        # attributes returned by lstat for a junction on the real path.
        for marker in (self.root, self.app, self.previous.parent, self.previous,
                       self.stage, self.stage / "_internal", self.stage / "LiveLens.exe"):
            def metadata(p):
                result = real(p)
                if p == marker:
                    return SimpleNamespace(st_mode=result.st_mode,
                                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return result
            with self.subTest(marker=marker), patch.object(Path, "lstat", metadata):
                with self.assertRaises(ValueError):
                    uf.apply(self.stage, self.app, self.backup, launch)
        self.assertFalse(self.backup.exists())
        launch.assert_not_called()
        self.assert_original()

    def test_reject_windows_paths_preferences_and_unlisted_targets(self):
        for path in ("other.exe", "Other/LiveLens.exe", "LiveLens/extra.exe",
                     "LiveLens/LiveLens.ini", "LiveLens/licenses/LiveLens.INI",
                     "LiveLens/docs/a.LOG", "LiveLens/_internal/.env", "LiveLens/models/.git/config",
                     "LiveLens/docs/../outside", "LiveLens/docs/./test", "LiveLens/docs//extra",
                     "/LiveLens/docs/file", "LiveLens/docs/C:/outside", "LiveLens/docs/file:stream",
                     r"LiveLens/docs\..\danger", r"LiveLens/\\server\share", "LiveLens/docs/COM1.log.txt",
                     "LiveLens/docs/LPT².exe", "LiveLens/docs/nul .txt", "LiveLens/docs/CONIN$",
                     "LiveLens/docs/alias~1", "LiveLens/docs/test.", "LiveLens/docs/test ",
                     "LiveLens/docs/aux", "LiveLens/docs/x\nfile", "LiveLens/_internal"):
            with self.subTest(path=path):
                self.make((path, b"bad"))
                self.rejected()
        self.assertFalse((self.root / "outside").exists())

    def test_case_alias_file_prefix_and_duplicate_conflicts(self):
        for left, right in (("x", "X"), ("x", "x"), ("Foo/a", "foo/b"),
                            ("a/b", "a"), ("a", "a/b"), ("a/", "a"),
                            ("\u00e9", "e\u0301")):
            with self.subTest(left=left, right=right), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                self.make(("LiveLens/docs/" + left, b""), ("LiveLens/docs/" + right, b"x"))
                self.rejected()

    def test_reject_zip_links_and_devices(self):
        for attr in ((stat.S_IFLNK | 0o777) << 16, (stat.S_IFCHR | 0o666) << 16,
                     stat.FILE_ATTRIBUTE_REPARSE_POINT, stat.FILE_ATTRIBUTE_DIRECTORY):
            with self.subTest(attr=attr):
                link = ZipInfo("LiveLens/docs/entry")
                link.external_attr = attr
                self.make((link, b"../other"))
                self.rejected()

    def test_required_files_and_limits(self):
        self.make(("LiveLens/docs/readme.txt", b"hello"), include_exe=False)
        self.rejected()
        self.make(("LiveLens/LiveLens.exe", b""), include_exe=False)
        self.rejected()
        self.make(("LiveLens/docs/other", b"abc"))
        self.rejected(patch=False)
        for key, limit in (("_MAX_FILE", 2), ("_MAX_BYTES", 5), ("_MAX_ENTRIES", 1)):
            with self.subTest(key=key), patch.object(uf, key, limit):
                self.rejected()
        for key in ("models/small/model.bin", "ocrpacks/tessdata/eng.traineddata"):
            self.make(*[("LiveLens/" + name, b"data") for name in uf._FULL if name != key])
            self.rejected(patch=False)

    def test_crc_error_does_not_leave_a_partial_stage(self):
        self.make(("LiveLens/docs/sample", b"verify-me"), method=ZIP_STORED)
        data = self.archive.read_bytes().replace(b"verify-me", b"tamper-me")
        self.archive.write_bytes(data)
        self.rejected()

    def test_explicit_directories_and_minimal_patch(self):
        self.make(("LiveLens/", b""), ("LiveLens/docs/", b""), ("LiveLens/docs/a", b"data"))
        uf.unpack(self.archive, self.stage, patch=True)
        self.assertEqual((self.stage / "docs/a").read_bytes(), b"data")
        self.assertFalse((self.stage / "LiveLens").exists())


if __name__ == "__main__":
    unittest.main()
