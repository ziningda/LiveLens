"""Exercise both release channels without network access or a Mac desktop."""
import json
import os
from pathlib import Path
import ssl
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import updates


def release(version, **flags):
    return dict(tag_name="mac-pro-v" + version, assets=[{
        "state": "uploaded", "size": 100,
        "name": f"LiveLens-Mac-Pro-{version}-macOS-arm64.zip",
    }], **flags)


class MacReleaseTests(unittest.TestCase):
    def test_mac_uses_native_trust_store_without_changing_windows(self):
        store = Mock()
        with (patch.dict(sys.modules, {"truststore": store}),
              patch.object(updates, "urlopen") as get):
            response = get.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = updates.MAC_API + "&page=1"
            response.read.return_value = json.dumps([release("1.2.0")]).encode()
            with patch.object(sys, "platform", "darwin"):
                self.assertEqual(updates.latest_mac(), "1.2.0")
            store.SSLContext.assert_called_once_with(ssl.PROTOCOL_TLS_CLIENT)
            self.assertIs(get.call_args.kwargs["context"], store.SSLContext.return_value)
            response.geturl.return_value = updates.API
            response.read.return_value = b"{}"
            with patch.object(sys, "platform", "win32"):
                updates.latest()
            self.assertNotIn("context", get.call_args.kwargs)

    def test_newest_complete_stable_arm64_release(self):
        items = [release("1.10.0"), release("1.9.9"), release("9.0.0", draft=True),
                 release("9.0.1", prerelease=True), release("9.0.2-rc"),
                 {"tag_name": "v9.1.0", "assets": release("9.1.0")["assets"]},
                 {"tag_name": "mac-pro-v9.2.0", "assets": release("9.2.1")["assets"]}]
        for field, value in [("state", "starter"), ("size", 0),
                             ("name", "LiveLens-9.8.7-Windows-x64-Portable.zip"),
                             ("name", "LiveLens-Mac-Pro-9.8.7-macOS-x86_64.zip")]:
            invalid = release("9.8.7")
            invalid["assets"][0][field] = value
            items.append(invalid)
        with patch.object(updates, "urlopen") as get:
            response = get.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = updates.MAC_API + "&page=1"
            response.read.return_value = json.dumps(items).encode()
            self.assertEqual(updates.latest_mac(), "1.10.0")
            self.assertEqual(get.call_args.args[0].full_url, updates.MAC_API + "&page=1")
            response.geturl.return_value = "https://example.org/releases"
            with self.assertRaises(ValueError):
                updates.latest_mac()

    def test_windows_only_page_does_not_offer_a_mac_update(self):
        windows = {"tag_name": "v9.0.0", "assets": [
            {"name": "LiveLens-9.0.0-Windows-x64-Portable.zip", "state": "uploaded"}]}
        with patch.object(updates, "_fetch", return_value=[windows]):
            with self.assertRaises(ValueError):
                updates.latest_mac()
        with patch.object(updates, "_fetch", side_effect=[[windows]*30, [release("1.1.0")]]):
            self.assertEqual(updates.latest_mac(), "1.1.0")

    def test_only_official_tag_urls(self):
        with self.assertRaises(ValueError):
            updates.mac_release_url("1.0.0/../v2.0.0")
        self.assertEqual(updates.mac_release_url("1.2.0"),
                         "https://github.com/ziningda/LiveLens/releases/tag/mac-pro-v1.2.0")

    def test_mac_ui_uses_correct_channel_and_no_installer(self):
        from PySide6.QtWidgets import QApplication, QPushButton
        import main
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
        with (patch.object(main.mac_platform, "IS_MAC", True),
              patch.object(updates, "MAC_VERSION", "1.1.0"),
              patch.object(updates, "latest_mac", return_value="1.12.0") as latest_mac,
              patch.object(updates, "latest") as windows,
              patch.object(main.update_download, "choose_asset") as installer,
              patch.object(main.QDesktopServices, "openUrl", return_value=True) as opened):
            window = main.Main(test=True)
            self.addCleanup(window.deleteLater)
            self.addCleanup(window.stop, False)
            dialog = main.Settings(window)
            self.assertNotIn("一键升级", [b.text() for b in dialog.findChildren(QPushButton)])
            with patch.object(main.threading, "Thread") as worker:
                window.check_now()
                worker.call_args.kwargs["target"]()
            app.processEvents()
            latest_mac.assert_called_once_with()
            windows.assert_not_called()
            installer.assert_not_called()
            self.assertIsNone(window.update_asset)
            self.assertEqual(window.update_link.text(), "查看更新")
            window.update_link.click()
            self.assertEqual(opened.call_args.args[0].toString(), updates.mac_release_url("1.12.0"))
            for version in ("1.1.0", "1.0.0"):
                window.checked_update(version)
                self.assertTrue(window.update_link.isHidden())
                window.open_release()
                self.assertEqual(opened.call_args.args[0].toString(), updates.mac_release_url("1.1.0"))
