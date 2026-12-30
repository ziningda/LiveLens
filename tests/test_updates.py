import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
import updates

def release(app=updates.VERSION, ocr="1.0.0"):
    return {"tag_name":"v"+app,"assets":[
        {"name":f"LiveLens-{app}-Windows-x64-Portable.zip","state":"uploaded"},
        {"name":f"LiveLens-OCR-{ocr}.zip","state":"uploaded"}]}

class Updates(unittest.TestCase):
    def test_current(self):
        self.assertEqual(updates.compare(release(),"1.0.0"),[])
    def test_previous_release_detects_windows_upgrade_only(self):
        data = release(updates.VERSION, "1.0.0")
        with patch.object(updates, "VERSION", "1.0.0"):
            self.assertEqual(updates.compare(data,"1.0.0"), ["程序 v"+data["tag_name"][1:]])

    def test_pack_only(self):
        self.assertEqual(updates.compare(release(ocr="1.10.0"),"1.9.1"),["识别包 v1.10.0"])
    def test_stable(self):
        self.assertEqual(updates.compare(release("1.2.3","1.2.1"),"1.0.0"),
                         ["程序 v1.2.3","识别包 v1.2.1"])
    def test_previews(self):
        for flag in ("draft","prerelease"):
            self.assertFalse(updates.compare(dict(release("2.0.0"),**{flag:True}),"1.0.0"))
    def test_only_downloadable(self):
        data=release("2.0.0")
        data["assets"][0]["state"]="starter"
        self.assertFalse(updates.compare(data,"1.0.0"))
    def test_invalid_tag(self):
        with self.assertRaises(ValueError):
            updates.compare(release("1.2.4-rc"),"1.0.0")
    def test_daily(self):
        self.assertFalse(updates.due(100+86399,100))
        self.assertTrue(updates.due(100+86400,100))
        self.assertTrue(updates.due(100,0))
    def test_request(self):
        with patch.object(updates,"urlopen") as get:
            res=get.return_value.__enter__.return_value
            res.geturl.return_value=updates.API
            res.status=200
            res.read.return_value=b'{"tag_name":"v1.0.0","assets":[]}'
            self.assertFalse(updates.check("1.0.0"))
            req=get.call_args.args[0]
            self.assertEqual(req.full_url,updates.API)
            self.assertIsNone(req.data)

