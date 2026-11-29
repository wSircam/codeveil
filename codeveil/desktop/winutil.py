"""Windows-only helper: dark title bar via DWM. Silently does nothing elsewhere."""

from __future__ import annotations

import sys


def set_dark_title_bar(win_id: int, dark: bool) -> bool:
    """Returns True when the DWM call succeeded."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        hwnd = ctypes.c_void_p(int(win_id))
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 20H1+/Win11), 19 on older builds.
        for attribute in (20, 19):
            if dwm.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                return True
    except Exception:  # noqa: BLE001 - cosmetic only, never fatal
        pass
    return False
