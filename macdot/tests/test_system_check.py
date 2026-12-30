"""The hardware check fails closed and never opens a source on cancellation."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
import json
from unittest.mock import patch, MagicMock
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
from PySide6.QtWidgets import QApplication, QMessageBox
import system_check


class HardwareChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_cancel(self):
        with tempfile.TemporaryDirectory() as d, patch.object(QMessageBox, "exec", return_value=0), \
             patch.object(system_check.capture,"has_permission") as check, \
             patch.object(system_check.QProcess,"start") as start:
            w=main.Main(test=True)
            self.addCleanup(w.deleteLater)
            result=Path(d)/"data.json"
            self.assertEqual(system_check.run(self.app,w,result),1)
            start.assert_not_called()
            check.assert_not_called()
            flags=json.loads(result.read_text())
            self.assertTrue(all(type(v) is bool for v in flags.values()))
            self.assertTrue(flags["stopped"])
            self.assertFalse(flags["accepted"])

    def test_deny(self):
        def accept(box):
            return next(x for x in box.buttons() if x.text()=="开始测试")
        with patch.object(QMessageBox,"exec",return_value=0),patch.object(QMessageBox,"clickedButton",accept), \
             patch.object(system_check.capture,"has_permission",return_value=False), \
             patch.object(system_check.capture,"request_permission",return_value=False) as request, \
             patch.object(system_check.QProcess,"start") as start:
            w=main.Main(test=True)
            self.addCleanup(w.deleteLater)
            with patch.object(w,"permissions_help") as help_dialog:
                self.assertEqual(system_check.run(self.app,w),2)
                request.assert_called_once()
                help_dialog.assert_called_once()
                start.assert_not_called()

    def test_pid_restriction_and_sound_only(self):
        source=system_check.Sources(731,{})
        self.assertEqual(source.video._fixture_pid,731)
        self.assertIsNone(source.audio._fixture_pid)
        with patch.object(source.video,"start") as video,patch.object(source.audio,"start") as audio:
            source.start(0,(120,80,640,360),True,True,MagicMock(),MagicMock(),MagicMock(),.48)
            self.assertEqual(video.call_args.args[2:4],(True,False))
            self.assertIsNone(video.call_args.args[5])
            self.assertEqual(audio.call_args.args[2:4],(False,True))
            self.assertIsNone(audio.call_args.args[4])
            with self.assertRaises(ValueError):
                source.start(1,(120,80,640,360),True,True,None,None,None,.48)
