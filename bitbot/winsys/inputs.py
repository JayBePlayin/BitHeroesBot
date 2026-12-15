"""Mouse and keyboard for the game.

Clicks: the cursor is put on the spot and rests there a moment (the game reads where the cursor is, once per frame),
then the button press is sent straight to the game's window. Real clicks often don't reach the game once it's docked in
the bot's window, but these do, and they can't land in another program. Wheel turns are real input, so they are only
sent when the game is under the cursor. Keys go to the window with the focus, so the caller focuses the game first."""

import ctypes
import time
from ctypes import wintypes

import win32api
import win32con
import win32gui
import pywintypes

# The game has to see the press and the release in different frames
CLICK_HOLD = 0.05
# Time for the game to see the cursor on the spot before the press
CURSOR_REST = 0.12
# Pixels under the game where the cursor is parked (over the bot's own window)
PARK_BELOW = 24

_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP, _MOUSEEVENTF_WHEEL = 0x0002, 0x0004, 0x0800
_INPUT_MOUSE = 0


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _Union(ctypes.Union):
        _fields_ = [("mi", _MouseInput), ("padding", ctypes.c_byte * 32)]
    _anonymous_ = ("union",)
    _fields_ = [("type", wintypes.DWORD), ("union", _Union)]


def _mouse(flags: int, data: int = 0):
    event = _Input(type=_INPUT_MOUSE)
    event.mi = _MouseInput(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))


def cursor_position() -> tuple[int, int]:
    return win32api.GetCursorPos()


def move_cursor(x: int, y: int):
    win32api.SetCursorPos((int(x), int(y)))


def park_cursor(hwnd: int):
    """Moves the cursor just under the game when it rests over it: a cursor left on an item or a button makes the game
    show a tooltip, which can hide what the bot reads."""
    try:
        x, y = win32api.GetCursorPos()
        left, top = win32gui.ClientToScreen(hwnd, (0, 0))
        _, _, width, height = win32gui.GetClientRect(hwnd)
    except pywintypes.error:
        return
    if left <= x < left + width and top <= y < top + height:
        move_cursor(left + width // 2, top + height + PARK_BELOW)


def game_is_under(hwnd: int, x: int, y: int) -> bool:
    """Whether the game's window (or a window inside it) is what a click at this screen position would land on."""
    try:
        under = win32gui.WindowFromPoint((int(x), int(y)))
        while under:
            if under == hwnd:
                return True
            under = win32gui.GetParent(under)
    except pywintypes.error:
        pass
    return False


def hover(hwnd: int, x: int, y: int):
    """Rests the cursor on a spot of the game, e.g. to show a tooltip."""
    move_cursor(x, y)
    try:
        win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, _client_point(hwnd, x, y))
    except pywintypes.error:
        pass


def _client_point(hwnd: int, x: int, y: int) -> int:
    client_x, client_y = win32gui.ScreenToClient(hwnd, (int(x), int(y)))
    return win32api.MAKELONG(client_x & 0xFFFF, client_y & 0xFFFF)


def click(hwnd: int, x: int, y: int, hold: float = CLICK_HOLD, rest: float = CURSOR_REST) -> bool:
    """Left click at a screen position. False when the game window is gone."""
    move_cursor(x, y)
    time.sleep(rest)
    try:
        position = _client_point(hwnd, x, y)
        win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, position)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, position)
        time.sleep(hold)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, position)
        return True
    except pywintypes.error:
        return False


def wheel(hwnd: int, x: int, y: int, notches: int) -> bool:
    """Mouse wheel over a spot, only when the game is under it: positive notches scroll up."""
    move_cursor(x, y)
    if not game_is_under(hwnd, x, y):
        return False
    _mouse(_MOUSEEVENTF_WHEEL, 120 * notches)
    return True


def press_key(virtual_key: int):
    win32api.keybd_event(virtual_key, 0, 0, 0)
    time.sleep(0.03)
    win32api.keybd_event(virtual_key, 0, win32con.KEYEVENTF_KEYUP, 0)


def press_escape():
    press_key(win32con.VK_ESCAPE)


def idle_seconds() -> float:
    """Seconds since the last keyboard or mouse input anywhere on the PC (the bot's own clicks count too)."""
    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    info = LastInput(cbSize=ctypes.sizeof(LastInput))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000
