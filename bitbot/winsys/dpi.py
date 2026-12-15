"""The screen: real pixels, and the room a window has on it.

With display scaling above 100%, a process that isn't DPI aware is handed shrunken coordinates and stretched
screenshots, which blurs the game's pixel font. Declaring per-monitor awareness first keeps captures, window sizes and
clicks all in physical pixels."""

import ctypes

import win32api
import win32con

# DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
_PER_MONITOR_V2 = ctypes.c_void_p(-4)
_PROCESS_PER_MONITOR_DPI_AWARE = 2


def make_dpi_aware():
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(_PER_MONITOR_V2):
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE)
    except (AttributeError, OSError):
        pass


def work_area(x: int = 0, y: int = 0) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the screen this point is on (the main one by default), without the taskbar."""
    monitor = win32api.MonitorFromPoint((int(x), int(y)), win32con.MONITOR_DEFAULTTONEAREST)
    return win32api.GetMonitorInfo(monitor)["Work"]


def title_bar_height() -> int:
    """Pixels a window's title bar and top border take."""
    padded_border = 92  # SM_CXPADDEDBORDER
    return sum(win32api.GetSystemMetrics(part) for part in (win32con.SM_CYCAPTION, win32con.SM_CYSIZEFRAME, padded_border))
