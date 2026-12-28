"""Windows 11 переводит процессы фонового окна в режим экономии (EcoQoS) — они работают только на 4 малых ядрах i7-12700
(замер 28.12: matmul 7,2/с → 12,7/с, ffmpeg-сборки в 2–4 раза медленнее). high_qos() снимает экономию со своего процесса,
patch_subprocess() — со всех запускаемых им ffmpeg/ffprobe."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys

_ON = sys.platform == "win32"
if _ON:
    from ctypes import wintypes

    class _PPTS(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    _k = ctypes.WinDLL("kernel32", use_last_error=True)
    _k.GetCurrentProcess.restype = wintypes.HANDLE
    _k.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k.SetProcessInformation.restype = wintypes.BOOL


def high_qos(handle=None) -> bool:
    """Скорость исполнения без EcoQoS (ProcessPowerThrottling, EXECUTION_SPEED под управлением, состояние 0)."""
    if not _ON:
        return False
    st = _PPTS(1, 0x1, 0)
    h = _k.GetCurrentProcess() if handle is None else wintypes.HANDLE(int(handle))
    return bool(_k.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st)))


_patched = False


def patch_subprocess() -> None:
    global _patched
    if not _ON or _patched:
        return
    _patched = True
    high_qos()
    orig = subprocess.Popen.__init__

    def init(self, *a, **k):
        orig(self, *a, **k)
        try:
            high_qos(self._handle)
        except Exception:
            pass

    subprocess.Popen.__init__ = init


if os.environ.get("FARM_NO_QOS") != "1":
    patch_subprocess()
