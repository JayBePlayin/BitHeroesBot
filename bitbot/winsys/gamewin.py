"""The Bit Heroes window: finding it, docking it in the bot's window, and keeping it there.

Docked, the game keeps its own window, without its title bar, laid exactly over a frame of the bot's window and owned by
it: it moves, minimizes and comes to the front with the bot's window. (Made a child of the bot's window, the game ignores
some of its own buttons, so it stays a window of its own.) All game positions the bot uses are relative to the game's
client area, so they keep working whatever size the frame has and wherever the bot's window is moved."""

import win32api
import win32con
import win32gui
import pywintypes

GAME_TITLE = "Bit Heroes"
_FRAME_STYLES = (win32con.WS_CAPTION | win32con.WS_THICKFRAME | win32con.WS_SYSMENU | win32con.WS_MINIMIZEBOX |
                 win32con.WS_MAXIMIZEBOX | win32con.WS_BORDER)
# Pixels the game may differ from its frame before it is resized again (it sometimes resizes itself by a pixel)
_SIZE_TOLERANCE = 2


def find_game_window() -> int | None:
    """The visible top-level window titled exactly "Bit Heroes", or None."""
    found = []

    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == GAME_TITLE:
            found.append(hwnd)
        return True

    win32gui.EnumWindows(visit, None)
    return found[0] if found else None


class GameWindow:

    def __init__(self):
        self.hwnd: int | None = None
        self.host: int | None = None

    # =======================
    # DOCKING
    # =======================

    def attach(self, hwnd: int, host: int):
        """Docks the game window `hwnd` over the frame `host` (a window handle of the bot's UI)."""
        self.hwnd, self.host = hwnd, host
        self._strip_frame()
        self._own()
        self._fill_host()
        win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)

    def detach(self):
        """Gives the game its title bar back and lets it go, e.g. when the bot closes: an owned window would close with
        its owner."""
        if not self.is_open():
            return
        try:
            left, top, _, _ = win32gui.GetWindowRect(self.hwnd)
            win32gui.SetWindowLong(self.hwnd, win32con.GWL_HWNDPARENT, 0)
            style = win32gui.GetWindowLong(self.hwnd, win32con.GWL_STYLE)
            win32gui.SetWindowLong(self.hwnd, win32con.GWL_STYLE, style | win32con.WS_OVERLAPPEDWINDOW)
            win32gui.SetWindowPos(self.hwnd, None, left, top, 0, 0, win32con.SWP_NOSIZE | win32con.SWP_NOZORDER |
                                  win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW)
        except pywintypes.error:
            pass
        self.host = None

    def is_open(self) -> bool:
        return self.hwnd is not None and bool(win32gui.IsWindow(self.hwnd))

    def keep_fitted(self) -> bool:
        """Puts the game back over its frame if something moved it: the bot's window moved or resized, the game's own
        resolution or fullscreen setting. Returns True when it had to be fitted again."""
        if not self.is_open() or self.host is None:
            return False
        try:
            changed = False
            if win32gui.GetWindow(self.hwnd, win32con.GW_OWNER) != self._root():
                self._own()
                changed = True
            if win32gui.GetWindowLong(self.hwnd, win32con.GWL_STYLE) & _FRAME_STYLES:
                self._strip_frame()
                changed = True
            left, top, right, bottom = win32gui.GetWindowRect(self.hwnd)
            _, _, width, height = win32gui.GetClientRect(self.host)
            if (left, top) != win32gui.ClientToScreen(self.host, (0, 0)) \
                    or abs((right - left) - width) > _SIZE_TOLERANCE or abs((bottom - top) - height) > _SIZE_TOLERANCE:
                changed = True
            if changed:
                self._fill_host()
            return changed
        except pywintypes.error:
            # The game closed meanwhile: the autopilot notices and restarts it
            return False

    def uncovered(self) -> bool:
        """Whether the game is what the screen shows where it is: nothing in front of it, not minimized. Checked at its
        middle and near its corners."""
        if not self.is_open():
            return False
        try:
            if win32gui.IsIconic(self.hwnd):
                return False
            left, top, width, height = self.client_rect()
            if width <= 0 or height <= 0:
                return False
            spots = [(0.5, 0.5), (0.05, 0.05), (0.95, 0.05), (0.05, 0.95), (0.95, 0.95)]
            return all(self._shows_game(left + round(width * x), top + round(height * y)) for x, y in spots)
        except pywintypes.error:
            return False

    def _shows_game(self, x: int, y: int) -> bool:
        under = win32gui.WindowFromPoint((x, y))
        while under:
            if under == self.hwnd:
                return True
            under = win32gui.GetParent(under)
        return False

    def client_rect(self) -> tuple[int, int, int, int]:
        """(left, top, width, height) of the game's drawing area on the screen."""
        _, _, width, height = win32gui.GetClientRect(self.hwnd)
        left, top = win32gui.ClientToScreen(self.hwnd, (0, 0))
        return left, top, width, height

    # =======================
    # FOCUS
    # =======================

    def focus(self) -> bool:
        """Brings the game (and the bot's window under it) to the front with the keyboard focus, so clicks and keys reach
        it. Windows only lets a program take the focus after it received input: tapping Alt lifts that lock. Returns
        False when Windows still refuses (e.g. someone is typing in another program)."""
        if not self.is_open():
            return False
        try:
            if win32gui.GetForegroundWindow() == self.hwnd:
                return True
            root = self._root()
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
            if root and win32gui.IsIconic(root):
                win32gui.ShowWindow(root, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(self.hwnd)
        except pywintypes.error:
            pass
        return win32gui.GetForegroundWindow() == self.hwnd

    def is_minimized(self) -> bool:
        if not self.is_open():
            return False
        root = self._root()
        return bool(win32gui.IsIconic(root if root else self.hwnd))

    # =======================
    # PRIVATE METHODS
    # =======================

    def _root(self) -> int:
        """The bot's window the frame belongs to (0 when not docked)."""
        return win32gui.GetAncestor(self.host, win32con.GA_ROOT) if self.host else 0

    def _own(self):
        # An owned window stays in front of its owner and minimizes with it
        win32gui.SetWindowLong(self.hwnd, win32con.GWL_HWNDPARENT, self._root())

    def _strip_frame(self):
        style = win32gui.GetWindowLong(self.hwnd, win32con.GWL_STYLE)
        win32gui.SetWindowLong(self.hwnd, win32con.GWL_STYLE, style & ~_FRAME_STYLES)

    def _fill_host(self):
        _, _, width, height = win32gui.GetClientRect(self.host)
        left, top = win32gui.ClientToScreen(self.host, (0, 0))
        # In front of the bot's window; SWP_FRAMECHANGED applies the removed title bar right away
        win32gui.SetWindowPos(self.hwnd, win32con.HWND_TOP, left, top, width, height,
                              win32con.SWP_NOACTIVATE | win32con.SWP_FRAMECHANGED)
