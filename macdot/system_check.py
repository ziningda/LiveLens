"""Opt-in, bounded physical test. Screen output is allowlisted to a child news card.
The result contains booleans only. Never store transcripts, samples or screenshots.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
import time
from PySide6.QtCore import QProcess, QProcessEnvironment, QRect, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
import capture
import sample
from voice import Reader


def area():
    monitor = QApplication.primaryScreen().geometry()
    unit = min(80, (monitor.width()-64)//16, (monitor.height()-145)//9)
    if unit < 40:
        raise RuntimeError("主屏幕尺寸不足")
    box = QRect(0, 0, 16*unit, 9*unit)
    box.moveCenter(monitor.center())
    return box


def player(app):
    """Dedicated process so normal playback capture can exclude the translator."""
    box = area()
    card = QLabel(None, Qt.Window | Qt.FramelessWindowHint)
    card.setWindowTitle("LiveLens Mac Dot · News Fixture")
    card.setGeometry(box)
    card.setPixmap(QPixmap.fromImage(sample.newscard()).scaled(box.size(), Qt.KeepAspectRatio,
                                                                Qt.SmoothTransformation))
    voice = Reader()
    card.show()
    started = time.monotonic()
    def poll():
        if not card.isVisible() or os.getppid() <= 1 or time.monotonic()-started > 32:
            voice.stop()
            app.quit()
    def play():
        if card.isVisible():
            voice.speak("Here is the latest news from London.", "en")
    timer=QTimer()
    timer.timeout.connect(poll)
    timer.start(200)
    QTimer.singleShot(5500, play)
    QTimer.singleShot(12500, play)
    return app.exec()


class Sources:
    """Run a video stream pinned to the fixture and normal sound-only SCK."""
    def __init__(self, pid, stats):
        self.video = capture.Capture(fixture_pid=pid)
        self.audio = capture.Capture()
        self.stats = stats

    def start(self, index, rect, video, audio, on_frame, on_audio, error, interval):
        if not video or not audio or index != 0:
            raise ValueError("模拟新闻测试需要两项来源")
        def frame(image):
            self.stats["card_received"] = True
            on_frame(image)
        def sound(data):
            if abs(data).max() > .01:
                self.stats["system_audio"] = True
            on_audio(data)
        self.video.start(0, rect, True, False, frame, None, error, interval)
        self.audio.start(0, rect, False, True, None, sound, error, interval)

    def stop(self):
        self.video.stop()
        self.audio.stop()


def run(app, window, report=None):
    """Run on the UI thread. Always ask locally, including on repeat launches."""
    stats = dict(accepted=False, permission=False, card_received=False, title=False, other=False,
                 system_audio=False, english=False, translated=False, playback=False, stopped=False)
    player_process = QProcess()
    try:
        notice=QMessageBox(window if window.isVisible() else None)
        notice.setWindowTitle("映译 · 真实采集测试")
        notice.setText("测试模拟新闻卡和系统播放声音")
        notice.setInformativeText("只读取程序生成的新闻卡窗口。将播放两次英文新闻并朗读译文。系统声音包含其他应用的播放，请先暂停其他音频。不会使用麦克风，不保存音视频或文字。约 20 秒后自动停止。")
        go=notice.addButton("开始测试",QMessageBox.AcceptRole)
        cancel=notice.addButton("取消",QMessageBox.RejectRole)
        notice.setDefaultButton(cancel)
        notice.exec()
        if notice.clickedButton()!=go:
            return 1
        stats["accepted"]=True
        if not (capture.has_permission() or capture.request_permission()):
            window.permissions_help()
            return 2
        stats["permission"]=True
        box=area()
        env=QProcessEnvironment.systemEnvironment()
        env.insert("PYINSTALLER_RESET_ENVIRONMENT","1")
        player_process.setProcessEnvironment(env)
        args=[] if getattr(sys,"frozen",False) else [str(Path(__file__).with_name("main.py"))]
        player_process.start(sys.executable, args+["--news-fixture"])
        if not player_process.waitForStarted(5000):
            return 3
        window.test_source=Sources(player_process.processId(),stats)
        window.region=box
        window.monitors.addItem("模拟新闻卡",0)
        window.monitors.setCurrentIndex(1)
        window.voice.setChecked(True)
        window.auto_hide=False
        window.go.click()
        deadline=time.monotonic()+20
        while window.session and time.monotonic()<deadline:
            app.processEvents()
            if player_process.state()==QProcess.NotRunning or window.test_error:
                break
            for _,_,kind,raw,out in window.records:
                if kind=="标题" and "markets" in raw.lower():
                    stats["title"]=True
                if kind=="屏幕" and "london" in raw.lower():
                    stats["other"]=True
                if kind=="语音" and ("news" in raw.lower() or "london" in raw.lower()):
                    stats["english"]=True
                    stats["translated"]=any("一"<=ch<="鿿" for ch in out)
            stats["playback"] |= window.reader.player is not None
            time.sleep(.02)
        return 0 if all(val for key,val in stats.items() if key!="stopped") else 4
    finally:
        window.stop(False)
        window.clear_log()
        window.hide()
        if player_process.state()!=QProcess.NotRunning:
            player_process.terminate()
            if not player_process.waitForFinished(1500):
                player_process.kill()
                player_process.waitForFinished(1000)
        stats["stopped"]=True
        if report:
            with Path(report).open("x",encoding="utf8") as f:
                json.dump(stats,f,indent=2)
