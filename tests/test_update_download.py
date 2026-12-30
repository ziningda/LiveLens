"""Offline tests: use in-memory HTTP responses and an isolated staging directory."""
import hashlib
import io
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import update_download as updater


OLD = "1.9.0"
NEW = "1.10.0"
FULL = f"LiveLens-{NEW}-Windows-x64-Portable.zip"
PATCH = f"LiveLens-Update-{OLD}-to-{NEW}-Windows.zip"
BASE = f"https://github.com/ziningda/LiveLens/releases/download/v{NEW}/"
CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/1/file?x=1"
DATA = b"sample archive content"
HASH = hashlib.sha256(DATA).hexdigest()


def item(name=PATCH, **changes):
    fields = dict(name=name, state="uploaded", size=len(DATA), digest="sha256:" + HASH,
                  browser_download_url=BASE + name)
    fields.update(changes)
    return fields


def release(*items, **changes):
    fields = dict(tag_name="v" + NEW, draft=False, prerelease=False, assets=list(items))
    fields.update(changes)
    return fields


class ChooseAsset(unittest.TestCase):
    def test_patch_wins_and_digest_is_normalized(self):
        data = release(item(FULL), item(digest="sha256:" + HASH.upper()))
        self.assertEqual(updater.choose_asset(data, OLD),
                         dict(version=NEW, name=PATCH, url=BASE+PATCH, size=len(DATA),
                              sha256=HASH, patch=True))

    def test_full_fallback_when_patch_invalid_or_wrong_source(self):
        for bad in (item(digest=None), item(state="starter"), item(size=0),
                    item(PATCH.replace(OLD, "1.8.0")), item(browser_download_url=CDN)):
            with self.subTest(bad=bad):
                choice = updater.choose_asset(release(item(FULL), bad), OLD)
                self.assertEqual(choice["name"], FULL)
                self.assertIs(choice["patch"], False)

    def test_ignore_other_platforms_ocr_and_checksum_files(self):
        names = [FULL.replace("Windows", "macOS"), FULL.replace("x64", "arm64"),
                 PATCH.replace("Windows", "Linux"), PATCH + ".sha256", FULL + ".exe",
                 "LiveLens-OCR-2.0.0.zip", "other/" + FULL, FULL.lower()]
        self.assertIsNone(updater.choose_asset(release(*(item(name) for name in names)), OLD))

    def test_stable_and_strictly_newer_only(self):
        for installed in (NEW, "1.11.0", "2.0.0", "1.9", "1.09.0", "v1.9.0", "", None):
            with self.subTest(installed=installed):
                self.assertIsNone(updater.choose_asset(release(item(FULL)), installed))
        for changes in ({"draft": True}, {"prerelease": True}, {"prerelease": 0},
                        {"draft": None}, {"assets": None}, {"assets": [None, "invalid"]},
                        {"html_url": "https://github.com/other/LiveLens/releases/tag/v" + NEW}):
            with self.subTest(changes=changes):
                self.assertIsNone(updater.choose_asset(release(item(), **changes), OLD))
        for tag in (None, 42, "1.10.0", "v01.10.0", "v1.10", "v1.10.0rc1",
                    "v1.10.0.1", "v1.10.0\n", "v1.10.0+build", "v１.10.0"):
            with self.subTest(tag=tag):
                self.assertIsNone(updater.choose_asset(release(item(), tag_name=tag), OLD))

    def test_reject_bad_integrity_metadata(self):
        for value in (0, -1, 1.25, "1024", True, None, 2**31 + 1):
            self.assertIsNone(updater.choose_asset(release(item(size=value)), OLD))
        self.assertEqual(updater.choose_asset(release(item(size=2**31)), OLD)["size"], 2**31)
        for digest in (None, 55, "", HASH, "md5:"+HASH, "sha256:"+"g"*64,
                       "sha256:"+HASH[:-1], "sha256:"+HASH+"a", "sha256:"+HASH+"\n"):
            self.assertIsNone(updater.choose_asset(release(item(digest=digest)), OLD))
        self.assertIsNone(updater.choose_asset(release(item(), item()), OLD))

    def test_reject_unofficial_asset_url(self):
        for bad in (None, CDN, BASE+FULL, BASE+PATCH+"?download=1", BASE+PATCH+"#x",
                    BASE.replace("https:", "http:")+PATCH, BASE.replace("ziningda", "other")+PATCH,
                    BASE.replace(NEW, OLD)+PATCH, BASE.replace("github.com", "github.com@other.test")+PATCH,
                    BASE+PATCH.replace("-", "%2D"), BASE+"../"+PATCH):
            with self.subTest(bad=bad):
                self.assertIsNone(updater.choose_asset(release(item(browser_download_url=bad)), OLD))


class Response(io.BytesIO):
    def __init__(self, body=DATA, url=CDN, status=200, headers=None):
        super().__init__(body)
        self.url, self.status = url, status
        self.headers = headers if headers is not None else {"Content-Length": str(len(DATA))}

    def geturl(self):
        return self.url


class Download(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / "更新.zip"
        self.dest.write_bytes(b"keep")
        self.stop = threading.Event()
        self.asset = updater.choose_asset(release(item()), OLD)
        self.opener = Mock()
        build = patch.object(updater, "build_opener", return_value=self.opener)
        self.build = build.start()
        self.addCleanup(build.stop)
        self.events = []

    def fetch(self, progress=None):
        updater.download(self.asset, self.dest,
                         progress or (lambda n, total: self.events.append((n, total))), self.stop)

    def assert_clean(self, content=b"keep"):
        self.assertEqual(list(self.dest.parent.iterdir()), [self.dest])
        self.assertEqual(self.dest.read_bytes(), content)

    def test_download_both_packages_without_content_length(self):
        for name in (FULL, PATCH):
            self.events.clear()
            self.asset = updater.choose_asset(release(item(name)), OLD)
            self.opener.open.return_value = Response(headers={})
            self.fetch()
            self.assert_clean(DATA)
            self.assertEqual(self.events, [(0, len(DATA)), (len(DATA), len(DATA))])
            req = self.opener.open.call_args.args[0]
            self.assertEqual(req.full_url, BASE + name)
            self.assertEqual(req.get_method(), "GET")
            self.assertGreater(self.opener.open.call_args.kwargs["timeout"], 0)

    def test_bad_status_origin_size_or_digest_never_replace(self):
        for response in (Response(status=206), Response(status=403), Response(url="http://github.com/x"),
                         Response(url="https://github.com.other.test/x"), Response(DATA[:-1]),
                         Response(DATA+b"x", headers={}), Response(b"x"*len(DATA)),
                         Response(headers={"Content-Length": "bad"}),
                         Response(headers={"Content-Encoding": "gzip"})):
            with self.subTest(url=response.url, status=response.status, headers=response.headers):
                self.opener.open.return_value = response
                with self.assertRaises(ValueError):
                    self.fetch()
                self.assertTrue(response.closed)
                self.assert_clean()

    def test_tampered_descriptor_rejected_before_request(self):
        good = self.asset
        for changes in ({"sha256": "00"}, {"size": True}, {"name": "../x.zip"},
                        {"url": CDN}, {"patch": False}, {"version": "0.1.0"}):
            self.asset = dict(good, **changes)
            with self.assertRaises(ValueError):
                self.fetch()
            self.assert_clean()
        self.opener.open.assert_not_called()

    def test_cancellation_before_connection_and_before_replace(self):
        self.stop.set()
        with self.assertRaises(InterruptedError):
            self.fetch()
        self.opener.open.assert_not_called()
        self.stop.clear()
        self.opener.open.return_value = Response()
        with self.assertRaises(InterruptedError):
            self.fetch(lambda n, total: self.stop.set() if n == total else None)
        self.assert_clean()

    def test_cancellation_during_body(self):
        response = Response()
        response.read1 = lambda n: response.read(min(n, 4))
        self.opener.open.return_value = response
        def progress(n, total):
            self.events.append((n, total))
            if n:
                self.stop.set()
        with patch.object(updater.time, "monotonic", side_effect=[0., .25]):
            with self.assertRaises(InterruptedError):
                self.fetch(progress)
        self.assertEqual(self.events[-1], (4, len(DATA)))
        self.assert_clean()

    def test_timeout_and_commit_error(self):
        for exc in (TimeoutError("timeout"), URLError(ssl.SSLCertVerificationError("certificate"))):
            self.opener.open.side_effect = exc
            with self.assertRaises(type(exc)):
                self.fetch()
            self.assert_clean()
        self.opener.open.side_effect = None
        self.opener.open.return_value = Response()
        with patch.object(updater.os, "replace", side_effect=PermissionError("busy")):
            with self.assertRaises(PermissionError):
                self.fetch()
        self.assert_clean()

    def test_redirect_blocked_before_next_request(self):
        handler = updater._GitHubRedirect(self.stop)
        req = Request(BASE + PATCH)
        valid = handler.redirect_request(req, None, 302, "", {}, CDN)
        self.assertEqual(valid.full_url, CDN)
        for url in ("http://github.com/x", "https://example.org/x", "file:///tmp/x",
                    "https://objects.githubusercontent.com.evil.test/x",
                    "https://github.com@evil.test/x", "https://user@github.com/x",
                    "https://github.com:8443/x", "https://github.com\\@evil.test/x"):
            with self.subTest(url=url), io.BytesIO() as stream:
                with self.assertRaises(ValueError):
                    handler.redirect_request(valid, stream, 302, "", {}, url)


if __name__ == "__main__":
    unittest.main()
