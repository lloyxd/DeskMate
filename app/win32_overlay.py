"""Per-pixel alpha layered window. Transparent pixels are click-through."""

from __future__ import annotations

import ctypes
import math
import time
from collections import deque
from ctypes import wintypes

import win32api
import win32con
import win32event
import win32gui

CLASS_NAME = "LinkClickOverlay"
TRAY_MESSAGE = win32con.WM_USER + 20
TASKBAR_CREATED = win32gui.RegisterWindowMessage("TaskbarCreated")
DRAG_PIXELS = 4.0
CLICK_SECONDS = 0.180
CLICK_PIXELS = 5.0
PET_COOLDOWN = 2.5

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_user32.GetDC.argtypes = [wintypes.HWND]
_user32.GetDC.restype = wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user32.ReleaseDC.restype = ctypes.c_int
_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_gdi32.DeleteDC.restype = wintypes.BOOL
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteObject.restype = wintypes.BOOL

_DPI_READY = False
_WNDCLASS = None
_INSTANCES: dict[int, Overlay] = {}


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


_gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFOHEADER),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
_gdi32.CreateDIBSection.restype = wintypes.HBITMAP


def enable_per_monitor_dpi() -> None:
    """Physical pixels for the overlay, monitors, and window rects."""
    global _DPI_READY
    if _DPI_READY:
        return
    _DPI_READY = True
    try:
        _user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        _user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        if int(shcore.SetProcessDpiAwareness(2)) == 0:
            return
    except Exception:
        pass
    try:
        _user32.SetProcessDPIAware()
    except Exception:
        pass


def pump_messages() -> bool:
    """Dispatch queued messages. False means WM_QUIT."""
    while True:
        status, msg = win32gui.PeekMessage(0, 0, 0, win32con.PM_REMOVE)
        if not status:
            return True
        if msg[1] == win32con.WM_QUIT:
            return False
        win32gui.TranslateMessage(msg)
        win32gui.DispatchMessage(msg)


def wait_for_input(timeout_s: float) -> None:
    ms = int(max(0.0, timeout_s) * 1000)
    if ms <= 0:
        return
    try:
        win32event.MsgWaitForMultipleObjects(0, [], False, ms, win32event.QS_ALLINPUT)
    except Exception:
        time.sleep(timeout_s)


class _Dib:
    def __init__(self) -> None:
        self.hdc_screen = None
        self.hdc = None
        self.hdc_value = 0
        self.hbmp = None
        self.old = None
        self.bits = None
        self.size = (0, 0)

    def ensure(self, width: int, height: int) -> None:
        if self.hdc is None:
            self.hdc_screen = _user32.GetDC(0)
            self.hdc = _gdi32.CreateCompatibleDC(self.hdc_screen)
            self.hdc_value = int(self.hdc)
        if self.size == (width, height) and self.bits:
            return
        if self.hbmp and self.old:
            _gdi32.SelectObject(self.hdc, self.old)
            _gdi32.DeleteObject(self.hbmp)
            self.hbmp = None
            self.old = None
            self.bits = None
        header = BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.biWidth = int(width)
        header.biHeight = -int(height)
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = 0
        bits = ctypes.c_void_p()
        hbmp = _gdi32.CreateDIBSection(self.hdc_screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        if not hbmp or not bits:
            raise RuntimeError(f"CreateDIBSection failed ({ctypes.get_last_error()})")
        self.hbmp = hbmp
        self.bits = bits
        self.old = _gdi32.SelectObject(self.hdc, hbmp)
        self.size = (width, height)

    def blit(self, bgra: bytes) -> None:
        ctypes.memmove(self.bits, bgra, len(bgra))

    def free(self) -> None:
        if self.hdc and self.old:
            _gdi32.SelectObject(self.hdc, self.old)
            self.old = None
        if self.hbmp:
            _gdi32.DeleteObject(self.hbmp)
            self.hbmp = None
        self.bits = None
        self.size = (0, 0)
        if self.hdc:
            _gdi32.DeleteDC(self.hdc)
            self.hdc = None
            self.hdc_value = 0
        if self.hdc_screen:
            _user32.ReleaseDC(0, self.hdc_screen)
            self.hdc_screen = None


class Overlay:
    def __init__(self) -> None:
        self.hwnd = 0
        self.visible = True
        self.always_on_top = True
        self.suspend_input = False
        self.grab_ox = 0.0
        self.grab_oy = 0.0
        self.on_grab_begin = None
        self.on_grab_move = None
        self.on_grab_end = None
        self.on_click = None
        self.on_pet = None
        self.on_context = None
        self.on_tray_menu = None
        self.on_tray_click = None
        self.on_taskbar_created = None
        self.tray_message = TRAY_MESSAGE
        self._dib = _Dib()
        self._x = 0
        self._y = 0
        self._last_blob: bytes | None = None
        self._last_size: tuple[int, int] = (0, 0)
        self._pressed = False
        self._dragging = False
        self._grab_sent = False
        self._ending = False
        self._press_x = 0.0
        self._press_y = 0.0
        self._press_t = 0.0
        self._samples: deque[tuple[float, float, float]] = deque(maxlen=12)
        self._hover: deque[tuple[float, float]] = deque(maxlen=24)
        self._last_pet = 0.0

    def create(self, x: int, y: int, width: int, height: int, always_on_top: bool = True) -> None:
        enable_per_monitor_dpi()
        _ensure_class()
        exstyle = (
            win32con.WS_EX_LAYERED
            | win32con.WS_EX_TOOLWINDOW
            | win32con.WS_EX_NOACTIVATE
        )
        if always_on_top:
            exstyle |= win32con.WS_EX_TOPMOST
        hwnd = win32gui.CreateWindowEx(
            exstyle,
            CLASS_NAME,
            "LinkClick",
            win32con.WS_POPUP,
            int(x),
            int(y),
            max(1, int(width)),
            max(1, int(height)),
            0,
            0,
            win32api.GetModuleHandle(None),
            None,
        )
        self.hwnd = int(hwnd)
        _INSTANCES[self.hwnd] = self
        self.always_on_top = always_on_top
        self.visible = True
        self._x, self._y = int(x), int(y)
        win32gui.ShowWindow(self.hwnd, win32con.SW_SHOWNA)

    def present(self, bgra: bytes, width: int, height: int, x: int, y: int) -> None:
        x = int(round(x))
        y = int(round(y))
        width = int(width)
        height = int(height)
        if width <= 0 or height <= 0:
            return
        if len(bgra) != width * height * 4:
            raise ValueError("frame byte size does not match dimensions")
        if not self.visible or not self.hwnd:
            self._x, self._y = x, y
            self._last_blob = None
            return
        # Fast path: identical sprite pixels — skip DIB memmove & UpdateLayeredWindow!
        if bgra is self._last_blob and (width, height) == self._last_size:
            if x != self._x or y != self._y:
                self.move_to(x, y)
            return
        self._x, self._y = x, y
        self._last_blob = bgra
        self._last_size = (width, height)
        self._dib.ensure(width, height)
        self._dib.blit(bgra)
        win32gui.UpdateLayeredWindow(
            self.hwnd,
            None,
            (x, y),
            (width, height),
            self._dib.hdc_value,
            (0, 0),
            0,
            (0, 0, 255, 1),
            2,
        )

    def move_to(self, x: int, y: int) -> None:
        self._x, self._y = int(x), int(y)
        if not self.hwnd or not self.visible:
            return
        win32gui.SetWindowPos(
            self.hwnd,
            0,
            self._x,
            self._y,
            0,
            0,
            win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER,
        )

    def set_always_on_top(self, enabled: bool) -> None:
        self.always_on_top = bool(enabled)
        if not self.hwnd:
            return
        insert = win32con.HWND_TOPMOST if enabled else win32con.HWND_NOTOPMOST
        flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
        win32gui.SetWindowPos(self.hwnd, insert, 0, 0, 0, 0, flags)

    def hide(self) -> None:
        self.visible = False
        self._last_blob = None
        if self.hwnd:
            win32gui.ShowWindow(self.hwnd, win32con.SW_HIDE)

    def show(self) -> None:
        self.visible = True
        self._last_blob = None
        if self.hwnd:
            win32gui.ShowWindow(self.hwnd, win32con.SW_SHOWNA)

    def poll_hold(self) -> None:
        if self.suspend_input or not self._pressed or self._dragging:
            return
        if time.perf_counter() - self._press_t >= CLICK_SECONDS:
            x, y = win32gui.GetCursorPos()
            self._begin_drag(x, y)

    def destroy(self) -> None:
        self._dib.free()
        hwnd = self.hwnd
        self.hwnd = 0
        if hwnd:
            _INSTANCES.pop(int(hwnd), None)
            try:
                win32gui.DestroyWindow(hwnd)
            except win32gui.error:
                pass

    def _on_message(self, hwnd, msg, wparam, lparam):
        if msg == TASKBAR_CREATED and TASKBAR_CREATED:
            self._emit(self.on_taskbar_created)
            return 0
        if msg == self.tray_message:
            return self._on_tray(lparam)
        if msg == win32con.WM_ERASEBKGND:
            return 1
        if msg == win32con.WM_MOUSEACTIVATE:
            return win32con.MA_NOACTIVATE
        if msg == win32con.WM_SETCURSOR:
            win32gui.SetCursor(win32gui.LoadCursor(0, win32con.IDC_ARROW))
            return 1
        if self.suspend_input and msg in (
            win32con.WM_LBUTTONDOWN,
            win32con.WM_LBUTTONDBLCLK,
            win32con.WM_LBUTTONUP,
            win32con.WM_MOUSEMOVE,
            win32con.WM_RBUTTONUP,
        ):
            return 0
        if msg in (win32con.WM_LBUTTONDOWN, win32con.WM_LBUTTONDBLCLK):
            self._on_left_down()
            return 0
        if msg == win32con.WM_MOUSEMOVE:
            self._on_mouse_move()
            return 0
        if msg == win32con.WM_LBUTTONUP:
            self._on_left_up()
            return 0
        if msg == win32con.WM_RBUTTONUP:
            x, y = win32gui.GetCursorPos()
            self._emit(self.on_context, x, y)
            return 0
        if msg == win32con.WM_CAPTURECHANGED:
            self._on_capture_changed()
            return 0
        if msg == win32con.WM_DESTROY:
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _on_tray(self, lparam) -> int:
        code = int(lparam) & 0xFFFF
        if code in (win32con.WM_RBUTTONUP, win32con.WM_CONTEXTMENU):
            x, y = win32gui.GetCursorPos()
            self._emit(self.on_tray_menu, x, y)
        elif code in (win32con.WM_LBUTTONUP, win32con.WM_LBUTTONDBLCLK):
            self._emit(self.on_tray_click)
        return 0

    def _on_left_down(self) -> None:
        x, y = win32gui.GetCursorPos()
        self._pressed = True
        self._dragging = False
        self._grab_sent = False
        self._press_x = float(x)
        self._press_y = float(y)
        self._press_t = time.perf_counter()
        self._samples.clear()
        self._push_sample(x, y)
        try:
            win32gui.SetCapture(self.hwnd)
        except win32gui.error:
            pass

    def _on_mouse_move(self) -> None:
        x, y = win32gui.GetCursorPos()
        if self._pressed:
            self._push_sample(x, y)
            dist = math.hypot(x - self._press_x, y - self._press_y)
            elapsed = time.perf_counter() - self._press_t
            if not self._dragging and (dist > DRAG_PIXELS or elapsed >= CLICK_SECONDS):
                self._begin_drag(x, y)
            elif self._dragging:
                self._drag_to(x, y)
            return
        self._note_hover(float(x))

    def _on_left_up(self) -> None:
        if not self._pressed and not self._grab_sent:
            return
        x, y = win32gui.GetCursorPos()
        self._push_sample(x, y)
        dist = math.hypot(x - self._press_x, y - self._press_y)
        elapsed = time.perf_counter() - self._press_t
        was_drag = self._dragging or self._grab_sent or dist > DRAG_PIXELS or elapsed >= CLICK_SECONDS
        self._pressed = False
        self._dragging = False
        self._ending = True
        try:
            win32gui.ReleaseCapture()
        except win32gui.error:
            pass
        finally:
            self._ending = False
        if was_drag:
            if not self._grab_sent:
                self._emit(self.on_grab_begin, x, y)
                self._grab_sent = True
            vx, vy = self._velocity()
            self._grab_sent = False
            self._emit(self.on_grab_end, vx, vy)
        else:
            self._grab_sent = False
            self._emit(self.on_click)

    def _on_capture_changed(self) -> None:
        if self._ending:
            return
        if not self._pressed and not self._grab_sent:
            return
        x, y = win32gui.GetCursorPos()
        was_drag = self._grab_sent or self._dragging
        self._pressed = False
        self._dragging = False
        if was_drag:
            vx, vy = self._velocity()
            self._grab_sent = False
            self._emit(self.on_grab_end, vx, vy)
        else:
            self._grab_sent = False
            self._emit(self.on_click)

    def _begin_drag(self, x: int, y: int) -> None:
        self._dragging = True
        if not self._grab_sent:
            self._grab_sent = True
            self._emit(self.on_grab_begin, x, y)
        self._drag_to(x, y)

    def _drag_to(self, x: int, y: int) -> None:
        self._push_sample(x, y)
        vx, vy = self._velocity()
        self.move_to(int(round(x - self.grab_ox)), int(round(y - self.grab_oy)))
        self._emit(self.on_grab_move, x, y, vx, vy)

    def _push_sample(self, x: float, y: float) -> None:
        now = time.perf_counter()
        self._samples.append((now, float(x), float(y)))
        while self._samples and now - self._samples[0][0] > 0.18:
            self._samples.popleft()

    def _velocity(self) -> tuple[float, float]:
        if len(self._samples) < 2:
            return 0.0, 0.0
        t1, x1, y1 = self._samples[-1]
        t0, x0, y0 = self._samples[0]
        for t, x, y in self._samples:
            if t1 - t <= 0.09:
                t0, x0, y0 = t, x, y
                break
        dt = max(0.001, t1 - t0)
        return (x1 - x0) / dt, (y1 - y0) / dt

    def _note_hover(self, x: float) -> None:
        now = time.perf_counter()
        self._hover.append((now, x))
        while self._hover and now - self._hover[0][0] > 1.15:
            self._hover.popleft()
        if now - self._last_pet < PET_COOLDOWN or len(self._hover) < 4:
            return
        flips = 0
        last_sign = 0
        extreme = self._hover[0][1]
        previous = self._hover[0][1]
        for _t, sample in list(self._hover)[1:]:
            delta = sample - previous
            previous = sample
            if abs(delta) < 4:
                continue
            sign = 1 if delta > 0 else -1
            if last_sign and sign != last_sign and abs(sample - extreme) >= 12:
                flips += 1
                extreme = sample
            last_sign = sign
        if flips >= 3:
            self._last_pet = now
            self._hover.clear()
            self._emit(self.on_pet)

    def _emit(self, callback, *args) -> None:
        if callback is None:
            return
        callback(*args)


def _ensure_class() -> None:
    global _WNDCLASS
    if _WNDCLASS is not None:
        return
    window_class = win32gui.WNDCLASS()
    window_class.hInstance = win32api.GetModuleHandle(None)
    window_class.lpszClassName = CLASS_NAME
    window_class.lpfnWndProc = _wndproc
    window_class.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
    window_class.style = win32con.CS_HREDRAW | win32con.CS_VREDRAW
    try:
        win32gui.RegisterClass(window_class)
    except win32gui.error:
        pass
    _WNDCLASS = window_class


def _wndproc(hwnd, msg, wparam, lparam):
    overlay = _INSTANCES.get(int(hwnd))
    if overlay is None:
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
    return overlay._on_message(hwnd, msg, wparam, lparam)
