"""Small macOS platform bridge: window exclusion, level, hotkeys, permissions."""

from __future__ import annotations

import ctypes
import platform
import sys
from ctypes import CFUNCTYPE, POINTER, Structure, byref, c_int32, c_uint32, c_void_p

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtGui import QGuiApplication


IS_MAC = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"


def macos_version() -> tuple[int, ...]:
    if not IS_MAC:
        return (0,)
    try:
        return tuple(int(part) for part in platform.mac_ver()[0].split(".")[:3])
    except ValueError:
        return (0,)


def audio_supported() -> bool:
    """Core Audio process taps (macOS 14.2+) power system audio capture."""
    return not IS_MAC or macos_version() >= (14, 2)


def _ns_window(widget):
    import objc

    view = objc.objc_object(c_void_p=int(widget.winId()))
    return view.window() if view is not None else None


def configure_overlay(widget, shadow: bool = False) -> bool:
    """Keep an overlay above full-screen apps and on every desktop Space."""
    if not IS_MAC:
        return True
    if QGuiApplication.instance() is None or QGuiApplication.platformName() != "cocoa":
        return False
    try:
        from AppKit import (
            NSWindowCollectionBehaviorCanJoinAllSpaces,
            NSWindowCollectionBehaviorFullScreenAuxiliary,
            NSWindowCollectionBehaviorIgnoresCycle,
            NSWindowCollectionBehaviorStationary,
        )

        window = _ns_window(widget)
        if window is None:
            return False
        behavior = (
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorStationary
            | NSWindowCollectionBehaviorFullScreenAuxiliary
            | NSWindowCollectionBehaviorIgnoresCycle
        )
        window.setCollectionBehavior_(behavior)
        window.setHasShadow_(bool(shadow))
        return True
    except Exception:
        return False


def exclude_from_capture(widget, enabled: bool = True) -> bool:
    """Hide our own windows from CoreGraphics/WindowServer screen captures."""
    if not IS_MAC:
        return False
    if QGuiApplication.instance() is None or QGuiApplication.platformName() != "cocoa":
        return False
    try:
        from AppKit import NSWindowSharingNone, NSWindowSharingReadOnly

        window = _ns_window(widget)
        if window is None:
            return False
        window.setSharingType_(NSWindowSharingNone if enabled else NSWindowSharingReadOnly)
        return True
    except Exception:
        return False


def screen_capture_allowed() -> bool:
    if not IS_MAC:
        return True
    try:
        from Quartz import CGPreflightScreenCaptureAccess

        return bool(CGPreflightScreenCaptureAccess())
    except Exception:
        return False


def request_screen_capture() -> bool:
    """Trigger the system Screen Recording prompt and report current consent."""
    if not IS_MAC:
        return True
    try:
        from Quartz import CGRequestScreenCaptureAccess

        return bool(CGRequestScreenCaptureAccess())
    except Exception:
        return False


if IS_MAC:
    _carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")

    class _EventTypeSpec(Structure):
        _fields_ = [("eventClass", c_uint32), ("eventKind", c_uint32)]

    class _EventHotKeyID(Structure):
        _fields_ = [("signature", c_uint32), ("id", c_uint32)]

    _EVENT_HANDLER = CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)
    _carbon.GetApplicationEventTarget.argtypes = []
    _carbon.GetApplicationEventTarget.restype = c_void_p
    _carbon.InstallEventHandler.argtypes = [
        c_void_p, _EVENT_HANDLER, c_uint32, POINTER(_EventTypeSpec), c_void_p, POINTER(c_void_p)
    ]
    _carbon.InstallEventHandler.restype = c_int32
    _carbon.RemoveEventHandler.argtypes = [c_void_p]
    _carbon.RemoveEventHandler.restype = c_int32
    _carbon.RegisterEventHotKey.argtypes = [
        c_uint32, c_uint32, _EventHotKeyID, c_void_p, c_uint32, POINTER(c_void_p)
    ]
    _carbon.RegisterEventHotKey.restype = c_int32
    _carbon.UnregisterEventHotKey.argtypes = [c_void_p]
    _carbon.UnregisterEventHotKey.restype = c_int32
    _carbon.GetEventParameter.argtypes = [
        c_void_p, c_uint32, c_uint32, c_void_p, c_uint32, POINTER(c_uint32), c_void_p
    ]
    _carbon.GetEventParameter.restype = c_int32

    _K_EVENT_CLASS_KEYBOARD = 0x6B657962  # 'keyb'
    _K_EVENT_HOTKEY_PRESSED = 5
    _K_EVENT_PARAM_DIRECT_OBJECT = 0x2D2D2D2D  # '----'
    _TYPE_EVENT_HOTKEY_ID = 0x686B6964  # 'hkid'
    _CONTROL_KEY = 1 << 12
    _OPTION_KEY = 1 << 11
    _HOTKEY_SIGNATURE = 0x4C4C4E53  # 'LLNS'


class Hotkeys(QAbstractNativeEventFilter):
    """Control+Option+F8/F9 global shortcuts via the Carbon hotkey API."""

    def __init__(self, stop, toggle):
        super().__init__()
        self.handlers = {}
        self._refs = []
        self._callbacks = {}
        self._handler_ref = c_void_p()
        self._handler = None
        if not IS_MAC:
            return
        target = _carbon.GetApplicationEventTarget()
        spec = _EventTypeSpec(_K_EVENT_CLASS_KEYBOARD, _K_EVENT_HOTKEY_PRESSED)

        @_EVENT_HANDLER
        def handler(call_ref, event, user_data):
            hotkey = _EventHotKeyID()
            size = c_uint32(ctypes.sizeof(_EventHotKeyID))
            _carbon.GetEventParameter(
                event, _K_EVENT_PARAM_DIRECT_OBJECT, _TYPE_EVENT_HOTKEY_ID,
                None, size, byref(size), byref(hotkey),
            )
            callback = self._callbacks.get(hotkey.id)
            if callback is not None:
                QTimer.singleShot(0, callback)
            return 0

        self._handler = handler
        status = _carbon.InstallEventHandler(
            target, handler, 1, byref(spec), None, byref(self._handler_ref)
        )
        if status != 0:
            return
        # macOS virtual key codes: F8=100, F9=101. Keeping Control+Option
        # matches the Windows Control+Alt shortcuts.
        for index, callback in enumerate((stop, toggle)):
            hotkey_id = _EventHotKeyID(_HOTKEY_SIGNATURE, index + 1)
            ref = c_void_p()
            status = _carbon.RegisterEventHotKey(
                100 + index, _CONTROL_KEY | _OPTION_KEY,
                hotkey_id, target, 0, byref(ref),
            )
            if status == 0:
                self.handlers[100 + index] = callback
                self._callbacks[index + 1] = callback
                self._refs.append(ref)

    def nativeEventFilter(self, typ, msg):
        return False, 0

    def shutdown(self):
        if IS_MAC:
            for ref in self._refs:
                _carbon.UnregisterEventHotKey(ref)
            self._refs.clear()
            if self._handler_ref.value:
                _carbon.RemoveEventHandler(self._handler_ref)
                self._handler_ref = c_void_p()
            self._handler = None
            self._callbacks.clear()
        self.handlers.clear()
