"""Exercise floating controls with a virtual clock and synthetic pointer events."""
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QFontDatabase, QMouseEvent
from PySide6.QtWidgets import QApplication

from main import Main
import overlay
from session import Session


class AutoHideBar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() and QApplication.platformName() != "offscreen":
            raise unittest.SkipTest("Auto-hide tests require Qt offscreen.")
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="1.5"):
            cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        for name in ("msyh.ttc", "msyhbd.ttc", "arial.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / name))

    def setUp(self):
        # Patch for the entire test, including any stop/start transitions.
        for mock in (patch.object(Session, "start", autospec=True),
                     patch.object(overlay, "exclude", return_value=True)):
            mock.start()
            self.addCleanup(mock.stop)
        self.main = Main(test=True)
        self.addCleanup(self.main.deleteLater)
        self.addCleanup(self.main.hide)
        self.addCleanup(self.main.stop, False)
        self.assertTrue(self.main.auto_hide)
        self.main.go.click()
        self.bar = self.main.panel
        self.assertTrue(self.bar.isVisible())
        self.assertFalse(self.bar.pin.isChecked())
        self.t0 = self.bar.last_hover
        screen = self.bar.screen().geometry()
        self.outside = screen.bottomRight() - QPoint(30, 30)
        self.top = QPoint(screen.center().x(), screen.top() + 3)
        self.assertFalse(self.bar.geometry().contains(self.outside))

    def test_three_seconds_outside_only_hides_controls(self):
        session = self.main.session
        self.main.ontop.set_audio("Hello", "你好")
        self.bar.poll_idle(self.t0 + 2.99, self.outside)
        self.assertTrue(self.bar.isVisible())
        self.bar.poll_idle(self.t0 + 3.01, self.outside)
        self.assertFalse(self.bar.isVisible())
        self.assertIs(self.main.session, session)
        self.assertFalse(session.stop.is_set())
        self.assertTrue(self.main.ontop.isVisible())
        self.assertTrue(self.main.ontop.caption.isVisible())
        self.main.tick()
        self.bar.poll_idle(self.t0 + 15, self.outside)
        self.assertFalse(self.bar.isVisible())

    def test_hover_restarts_timeout_and_previous_location_wakes(self):
        inside = self.bar.geometry().center()
        self.bar.poll_idle(self.t0 + 2.8, inside)
        self.bar.poll_idle(self.t0 + 5.6, self.outside)
        self.assertTrue(self.bar.isVisible())
        self.bar.poll_idle(self.t0 + 6, self.outside)
        self.assertFalse(self.bar.isVisible())
        self.bar.poll_idle(self.t0 + 7, inside)
        self.assertTrue(self.bar.isVisible())
        self.bar.poll_idle(self.t0 + 9.9, self.outside)
        self.assertTrue(self.bar.isVisible())
        self.bar.poll_idle(self.t0 + 10.1, self.outside)
        self.assertFalse(self.bar.isVisible())

    def test_top_edge_restores_controls_after_bar_was_moved(self):
        self.bar.move(self.bar.pos() + QPoint(0, 164))
        moved = self.bar.geometry().center()
        self.assertFalse(self.bar.geometry().contains(self.top))
        self.bar.poll_idle(self.t0 + 4, self.outside)
        self.assertFalse(self.bar.isVisible())
        self.bar.poll_idle(self.t0 + 5, self.top)
        self.assertTrue(self.bar.isVisible())
        self.assertEqual(self.bar.geometry().center(), moved)

    def test_pinning_survives_session_restart_until_unpinned(self):
        self.bar.pin.click()
        self.assertTrue(self.bar.pin.isChecked())
        self.assertFalse(self.main.auto_hide)
        self.bar.poll_idle(self.t0 + 600, self.outside)
        self.assertTrue(self.bar.isVisible())
        self.main.stop(False)
        self.main.go.click()
        bar = self.main.panel
        self.assertTrue(bar.pin.isChecked())
        bar.pin.click()
        self.assertTrue(self.main.auto_hide)
        bar.poll_idle(bar.last_hover + 4, self.outside)
        self.assertFalse(bar.isVisible())

    def test_drag_suppresses_idle_timeout(self):
        def send(kind, position, held):
            event = QMouseEvent(kind, QPointF(self.bar.mapFromGlobal(position)),
                                QPointF(position), Qt.LeftButton, held, Qt.NoModifier)
            self.app.sendEvent(self.bar, event)
        send(QEvent.MouseButtonPress, self.bar.geometry().center(), Qt.LeftButton)
        self.bar.poll_idle(self.t0 + 15, self.outside)
        self.assertTrue(self.bar.isVisible())
        send(QEvent.MouseButtonRelease, self.bar.geometry().center(), Qt.NoButton)
        self.bar.poll_idle(self.bar.last_hover + 4, self.outside)
        self.assertFalse(self.bar.isVisible())

    def test_stop_prevents_waking_hidden_bar(self):
        inside = self.bar.geometry().center()
        self.bar.poll_idle(self.t0 + 4, self.outside)
        self.assertFalse(self.bar.isVisible())
        self.main.stop(False)
        # Simulate a queued timer firing just before deleteLater destroys the bar.
        for cursor in (inside, self.top):
            self.bar.poll_idle(self.t0 + 5, cursor)
            self.assertFalse(self.bar.isVisible())

    def test_reopened_panel_respects_hover_and_restarts_grace_period(self):
        self.assertTrue(self.main.auto_main)
        self.assertFalse(self.main.isVisible())
        session = self.main.session
        with patch("main.time") as clock, patch("main.QCursor") as cursor:
            clock.monotonic.return_value = self.t0 + 30
            self.bar.back.click()
            self.assertTrue(self.main.isVisible())
            self.assertEqual(self.main.main_hover, self.t0 + 30)
            cursor.pos.return_value = self.main.frameGeometry().center()
            clock.monotonic.return_value = self.t0 + 40
            self.main.tick()
            self.assertEqual(self.main.main_hover, self.t0 + 40)
            cursor.pos.return_value = self.main.frameGeometry().bottomRight() + QPoint(8, 8)
            clock.monotonic.return_value = self.t0 + 42.9
            self.main.tick()
            self.assertTrue(self.main.isVisible())
            clock.monotonic.return_value = self.t0 + 43.1
            self.main.tick()
            self.assertFalse(self.main.isVisible())
            self.assertTrue(self.main.ontop.isVisible())
            self.assertIs(self.main.session, session)
            clock.monotonic.return_value = self.t0 + 60
            self.main.restore()
            self.main.tick()
            self.assertTrue(self.main.isVisible())
            self.assertEqual(self.main.main_hover, self.t0 + 60)

    def test_panel_stays_open_when_disabled_and_after_stop(self):
        self.main.auto_main = False
        self.main.restore()
        with patch("main.time") as clock, patch("main.QCursor") as cursor:
            cursor.pos.return_value = self.main.frameGeometry().bottomRight() + QPoint(8, 8)
            clock.monotonic.return_value = self.t0 + 90
            self.main.tick()
            self.assertTrue(self.main.isVisible())
            self.main.auto_main = True
            self.main.stop()
            clock.monotonic.return_value = self.t0 + 180
            self.main.tick()
            self.assertTrue(self.main.isVisible())


if __name__ == "__main__":
    unittest.main()
