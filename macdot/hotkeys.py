"""Register system shortcuts, with no keyboard monitor or accessibility access."""
import ctypes as C
from PySide6.QtCore import QTimer

UInt = C.c_uint32
Ptr = C.c_void_p
Status = C.c_int32
Handler = C.CFUNCTYPE(Status, Ptr, Ptr, Ptr)


class Pair(C.Structure):
    _fields_ = [("signature", UInt), ("value", UInt)]


def four(s):
    return int.from_bytes(s.encode("ascii"), "big")


class Hotkeys:
    def __init__(self, stop, toggle):
        self.handlers = {}
        self.handler = Ptr()
        self.callbacks = {1: stop, 2: toggle}
        self.callback = Handler(self._pressed)
        try:
            api = self.lib = C.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
            api.GetApplicationEventTarget.argtypes = []
            api.GetApplicationEventTarget.restype = Ptr
            target = api.GetApplicationEventTarget()
            api.InstallEventHandler.argtypes = [Ptr, Handler, UInt, C.POINTER(Pair), Ptr, C.POINTER(Ptr)]
            api.RegisterEventHotKey.argtypes = [UInt, UInt, Pair, Ptr, UInt, C.POINTER(Ptr)]
            api.UnregisterEventHotKey.argtypes = api.RemoveEventHandler.argtypes = [Ptr]
            api.GetEventParameter.argtypes = [Ptr, UInt, UInt, Ptr, UInt, Ptr, Ptr]
            spec = Pair(four("keyb"), 5)
            if not target or api.InstallEventHandler(target, self.callback, 1, C.byref(spec),
                                                     None, C.byref(self.handler)):
                return
            # Control + Option + Command + S / T.
            for ident, key in ((1, 1), (2, 17)):
                ref = Ptr()
                if not api.RegisterEventHotKey(key, 0x1900, Pair(four("LLDt"), ident),
                                               target, 0, C.byref(ref)):
                    self.handlers[ident] = ref
        except (OSError, AttributeError):
            self.shutdown()

    def _pressed(self, call, event, context):
        key = Pair()
        if self.lib.GetEventParameter(event, four("----"), four("hkid"), None,
                                      C.sizeof(key), None, C.byref(key)) == 0:
            if key.signature == four("LLDt") and key.value in self.handlers:
                QTimer.singleShot(0, self.callbacks[key.value])
                return 0
        return -9874

    def shutdown(self):
        for ref in self.handlers.values():
            self.lib.UnregisterEventHotKey(ref)
        self.handlers.clear()
        if self.handler:
            self.lib.RemoveEventHandler(self.handler)
            self.handler = Ptr()
