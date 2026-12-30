"""Mac Dot updater tests. No installed app, network request or production asset."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "macdot"), str(ROOT / "src")]
import mac_updates as updater


NEW = "1.10.0"
OLD = updater.VERSION
BODY = b"simulated GitHub asset"
CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/123/test"


def release(version=NEW, content=BODY):
    tag = "mac-dot-v" + version
    name = f"LiveLens-{version}-Mac-Dot-arm64.zip"
    item = dict(name=name, state="uploaded", size=len(content),
                digest="sha256:" + hashlib.sha256(content).hexdigest(),
                browser_download_url=f"{updater.BASE}/download/{tag}/{name}")
    return dict(draft=False, prerelease=False, tag_name=tag, assets=[item],
                html_url=f"{updater.BASE}/tag/{tag}")


class Response(io.BytesIO):
    def __init__(self, body, url=CDN):
        super().__init__(body)
        self.url = url
        self.status = 200
        self.headers = {"Content-Length": str(len(body))}

    def geturl(self):
        return self.url


class MacUpdates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.stop = threading.Event()
        self.asset = updater.choose_asset(release(), OLD)

    def test_windows_and_pro_ignored_and_highest_semver_wins(self):
        other = [dict(release("8.1.0"), tag_name=x)
                 for x in ("v8.1.0", "mac-pro-v8.1.0", "mac-dot-v8.1.0-rc1", "mac-dot-v08.1.0")]
        self.assertEqual(updater.compare(other, "0.0.1"), [])
        mixed = [*other, release("1.2.0"), release(), release("1.3.2")]
        self.assertEqual(updater.choose_asset(mixed, OLD)["version"], NEW)
        self.assertEqual(updater.compare(mixed), [f"映译 Mac 版 v{NEW}"])
        self.assertIsNone(updater.choose_asset(release(OLD), OLD))
        self.assertIsNone(updater.choose_asset(release("1.0.0"), OLD))
        self.assertFalse(updater.due(100, 99))
        self.assertTrue(updater.due(86500, 100))

    def test_bad_metadata(self):
        for changes in (dict(draft=True), dict(prerelease=True), dict(draft=0),
                        dict(html_url="https://example.org/"), dict(assets=release()["assets"] * 2)):
            self.assertIsNone(updater.choose_asset(dict(release(), **changes), OLD))
        for changes in (dict(name="LiveLens-1.10.0-Windows-x64-Portable.zip"),
                        dict(name="LiveLens-1.10.0-Mac-Pro-arm64.zip"), dict(state="draft"),
                        dict(browser_download_url="https://github.com@other.invalid/x"),
                        dict(size=True), dict(size=0), dict(size=2**31 + 1), dict(digest=None),
                        dict(digest="sha256:" + "g" * 64)):
            data = release()
            data["assets"][0].update(changes)
            self.assertIsNone(updater.choose_asset(data, OLD))

    @patch.object(updater, "_opener")
    def test_pagination_ignores_global_latest(self, opener):
        opener.return_value.open.side_effect = [
            Response(json.dumps([{"tag_name": "v9.0.0"}] * 30).encode(), updater.API + "?per_page=30&page=1"),
            Response(json.dumps([release()]).encode(), updater.API + "?per_page=30&page=2")]
        self.assertEqual(updater.choose_asset(updater.latest(), OLD), self.asset)
        self.assertEqual(opener.return_value.open.call_count, 2)

    @patch.object(updater, "_opener")
    def test_unsigned_trial_refuses_before_download(self, opener):
        with patch.object(updater, "_running", return_value=self.root / updater.APP):
            with self.assertRaisesRegex(RuntimeError, "签名"):
                updater.prepare(self.asset, Mock(), self.stop)
        opener.assert_not_called()

    @patch.object(updater, "_opener")
    def test_digest_length_and_https(self, opener):
        for i, response in enumerate([Response(b"x" * len(BODY)), Response(BODY[:-1]),
                                      Response(BODY, "http://github.com/x"),
                                      Response(BODY, "https://github.com.evil.test/x")]):
            opener.return_value.open.return_value = response
            with self.assertRaises(ValueError):
                updater._download(self.asset, self.root / f"{i}.zip", Mock(), self.stop)
        opener.return_value.open.return_value = Response(BODY)
        updater._download(self.asset, self.root / "ok.zip", Mock(), self.stop)
        self.assertEqual((self.root / "ok.zip").read_bytes(), BODY)

    @patch.object(updater, "_opener")
    def test_tamper_and_cancellation(self, opener):
        with self.assertRaises(ValueError):
            updater._download(dict(self.asset, url=CDN), self.root / "bad.zip", Mock(), self.stop)
        self.stop.set()
        with self.assertRaises(InterruptedError):
            updater._download(self.asset, self.root / "cancel.zip", Mock(), self.stop)
        opener.assert_not_called()

    def test_dangerous_paths_and_links(self):
        for i, (name, link) in enumerate([
                ("LiveLens.app/Contents/../../outside", None), ("LiveLens.app/../another", None),
                ("/tmp/other", None), ("LiveLens.app/Contents/x\\x", None),
                ("LiveLens.app/Contents/X", "../../outside"),
                ("LiveLens.app/Contents/X", "/Applications/Other.app"),
                ("LiveLens.app/Contents/X", "../Contents/../../outside"),
                ("Other.app/Contents/exe", None)]):
            stage = self.root / str(i)
            stage.mkdir()
            archive = self.root / "bad.zip"
            with ZipFile(archive, "w") as z:
                entry = ZipInfo(name)
                if link:
                    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(entry, link or b"x")
            with self.subTest(name=name, link=link), self.assertRaises(ValueError):
                updater._unpack(archive, stage, self.stop)
        self.assertFalse((self.root / "outside").exists())

    def fixture(self, folder, version, bundle=updater.BUNDLE):
        app = folder / updater.APP
        exe = app / updater.EXE
        exe.parent.mkdir(parents=True)
        exe.write_text(version)
        exe.chmod(0o755)
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier=bundle, CFBundleExecutable="LiveLens", CFBundlePackageType="APPL",
            CFBundleVersion=version, CFBundleShortVersionString=version)))
        return app

    def stage(self, version=NEW):
        job = self.root / (".LiveLens-macdot-" + "a" * 32)
        job.mkdir(mode=0o700)
        return self.fixture(job, version)

    @patch.object(updater, "TEAM_ID", "ABCDEFGHIJ")
    def test_wrong_identity_and_version_blocked_before_codesign(self):
        app = self.fixture(self.root, OLD, "com.ziningda.LiveLens.macpro")
        stage = self.stage()
        with patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "标识"):
                updater._verify(app, OLD)
            with self.assertRaisesRegex(ValueError, "版本"):
                updater._verify(stage, OLD)
            run.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "macOS codesign only")
    @patch.object(updater, "TEAM_ID", "ABCDEFGHIJ")
    def test_real_adhoc_signature_cannot_pass_developer_id(self):
        app = self.fixture(self.root, OLD)
        shutil.copyfile("/usr/bin/true", app / updater.EXE)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(app)],
                       capture_output=True, check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)],
                       capture_output=True, check=True)
        with self.assertRaisesRegex(ValueError, "Developer ID"):
            updater._verify(app, OLD)

    @unittest.skipUnless(sys.platform == "darwin", "macOS APFS only")
    @patch.object(updater, "_verify")
    @patch.object(updater, "_start")
    @patch.object(updater, "_opener")
    def test_full_simulated_download_arm_commit_exchange_and_ack(self, opener, start, verify):
        app = self.fixture(self.root, OLD)
        incoming = self.fixture(self.root / "build", NEW)
        alias = incoming / "Contents/Resources/link"
        alias.parent.mkdir()
        alias.symlink_to("../MacOS/LiveLens")
        stream = io.BytesIO()
        with ZipFile(stream, "w") as z:
            for file in incoming.rglob("*"):
                if file.is_symlink():
                    link = ZipInfo(file.relative_to(incoming.parent).as_posix())
                    link.external_attr = (stat.S_IFLNK | 0o777) << 16
                    z.writestr(link, os.readlink(file))
                else:
                    z.write(file, file.relative_to(incoming.parent))
        data = stream.getvalue()
        asset = updater.choose_asset(release(content=data), OLD)
        opener.return_value.open.return_value = Response(data)
        child = Mock()
        child.poll.return_value = None

        def arm(_, flag, version, job_name):
            self.assertEqual((flag, version), ("--apply-update", NEW))
            (self.root / job_name / "armed").write_text(str(os.getppid()))
            return child

        start.side_effect = arm
        with patch.object(updater, "_running", return_value=app):
            prepared = updater.prepare(asset, Mock(), self.stop)
            job = prepared[0]
            self.assertFalse((job / "confirmed").exists())
            self.assertEqual((app / updater.EXE).read_text(), OLD)
            updater.commit(prepared)
            self.assertTrue((job / "confirmed").exists())

            def launch():
                self.assertEqual((app / updater.EXE).read_text(), NEW)
                self.assertEqual((app / "Contents/Resources/link").read_text(), NEW)
                self.assertTrue(os.access(app / updater.EXE, os.X_OK))
                self.assertIsNone(updater.acknowledge("--updated", job.name, NEW))
                with patch.object(updater, "VERSION", NEW):
                    self.assertTrue(updater.acknowledge("--updated", job.name, NEW))
                updater._wait(child, job / "started", 1)

            updater._apply(app, job / updater.APP, NEW, launch)
            self.assertEqual((job / updater.APP / updater.EXE).read_text(), OLD)
            self.assertEqual((app / updater.EXE).read_text(), NEW)
            self.assertEqual(verify.call_count, 4)

    @unittest.skipUnless(sys.platform == "darwin", "macOS APFS only")
    @patch.object(updater, "_verify")
    def test_apfs_rolls_back_failed_start(self, verify):
        app = self.fixture(self.root, OLD)
        stage = self.stage()
        failed_child = Mock()
        failed_child.poll.return_value = 1
        with self.assertRaises(RuntimeError):
            updater._apply(app, stage, NEW, lambda: updater._wait(failed_child, self.root / "started", 1))
        self.assertEqual((app / updater.EXE).read_text(), OLD)
        self.assertEqual((stage / updater.EXE).read_text(), NEW)
        self.assertEqual(verify.call_count, 2)

    def test_unapproved_destination_rejected(self):
        app = self.fixture(self.root, OLD)
        stage = self.fixture(self.root / "unexpected", NEW)
        with self.assertRaises(ValueError):
            updater._apply(app, stage, NEW, Mock())
        self.assertEqual((app / updater.EXE).read_text(), OLD)

    def test_cancel_before_confirmation_leaves_active_app_alone(self):
        app = self.fixture(self.root, OLD)
        job = self.stage().parent
        (job / "armed").touch()
        child = Mock()
        child.poll.return_value = None
        with patch.object(updater, "_running", return_value=app):
            updater.cancel((job, child))
        child.terminate.assert_called_once()
        self.assertFalse(job.exists())
        self.assertEqual((app / updater.EXE).read_text(), OLD)

    @unittest.skipUnless(sys.platform == "darwin", "macOS APFS only")
    @patch.object(updater, "_verify")
    def test_rollback_error_preserves_signed_backup(self, verify):
        app = self.fixture(self.root, OLD)
        stage = self.stage()
        swap = updater._swap

        def refuse_rollback(first, second):
            if (first / updater.EXE).read_text() == NEW:
                raise PermissionError("simulated volume error")
            swap(first, second)

        with patch.object(updater, "_swap", refuse_rollback), self.assertRaises(updater.RollbackError):
            updater._apply(app, stage, NEW, Mock(side_effect=RuntimeError("failed launch")))
        self.assertEqual((stage / updater.EXE).read_text(), OLD)


if __name__ == "__main__":
    unittest.main()
