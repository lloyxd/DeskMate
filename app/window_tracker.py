"""Multi-monitor work areas and top-level window surfaces.

Landing and peek tests use the pure helpers with synthetic rectangles.
The tracker methods feed those helpers with live Win32 data.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import win32api
import win32con
import win32gui
import win32process

SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
OVERLAY_CLASS_NAME = "LinkClickOverlay"
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
LANDING_INSET = 10

_dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
_DwmGetWindowAttribute = ctypes.WINFUNCTYPE(
    ctypes.c_long, wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
)(("DwmGetWindowAttribute", _dwmapi))


@dataclass(frozen=True)
class MonitorArea:
    index: int
    rect: tuple[int, int, int, int]
    work: tuple[int, int, int, int]
    primary: bool = False


@dataclass(frozen=True)
class TrackedWindow:
    hwnd: int
    rect: tuple[int, int, int, int]
    z: int
    class_name: str = ""
    title: str = ""


@dataclass(frozen=True)
class SurfaceRef:
    kind: str
    monitor_index: int | None = None
    hwnd: int | None = None
    rel_x: float = 0.0
    rel_y: float = 0.0
    side: str | None = None


@dataclass(frozen=True)
class Landing:
    y: float
    surface: SurfaceRef


@dataclass(frozen=True)
class PeekEdge:
    x: float
    y: float
    side: str
    hwnd: int | None
    monitor_index: int
    rel_y: float


def find_landing_surface(
    x: float,
    prev_foot_y: float,
    new_foot_y: float,
    windows: list[TrackedWindow],
    monitors: list[MonitorArea],
    min_y: float | None = None,
) -> Landing | None:
    """First unoccluded window top or taskbar floor crossed while moving downward."""
    if new_foot_y < prev_foot_y:
        return None
    candidates: list[tuple[float, SurfaceRef]] = []
    for window in windows:
        left, top, right, _bottom = window.rect
        if right - left <= LANDING_INSET * 2:
            continue
        if not (left + LANDING_INSET <= x <= right - LANDING_INSET):
            continue
        if not (prev_foot_y < top <= new_foot_y):
            continue
        if min_y is not None and top < min_y:
            continue
        if _occluded_by_higher(x, top, window.z, windows, ignore_hwnd=window.hwnd):
            continue
        candidates.append((float(top), SurfaceRef("window", hwnd=window.hwnd, rel_x=x - left)))
    for monitor in monitors:
        floor = float(monitor.work[3])
        if not (monitor.work[0] <= x <= monitor.work[2]):
            continue
        if not (prev_foot_y < floor <= new_foot_y):
            continue
        if min_y is not None and floor < min_y:
            continue
        if _occluded_by_higher(x, floor, 10**9, windows):
            continue
        candidates.append(
            (floor, SurfaceRef("taskbar", monitor_index=monitor.index, rel_x=x - monitor.work[0]))
        )
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    y, surface = candidates[0]
    return Landing(y=y, surface=surface)


def find_peek_edges(windows: list[TrackedWindow], monitors: list[MonitorArea]) -> list[PeekEdge]:
    edges: list[PeekEdge] = []
    for window in windows:
        left, top, right, bottom = window.rect
        height = bottom - top
        if height < 80 or right - left < 40:
            continue
        rel_y = 0.28
        y = top + height * rel_y
        if _edge_open(left, top, bottom, window.z, windows, window.hwnd):
            edges.append(PeekEdge(left, y, "left", window.hwnd, _monitor_index_for_x(left, monitors), rel_y))
        if _edge_open(right, top, bottom, window.z, windows, window.hwnd):
            edges.append(PeekEdge(right, y, "right", window.hwnd, _monitor_index_for_x(right, monitors), rel_y))
    for monitor in monitors:
        left, top, right, bottom = monitor.work
        height = bottom - top
        if height < 80:
            continue
        rel_y = 0.45
        y = top + height * rel_y
        if _edge_open(left, top, bottom, 10**9, windows, None):
            edges.append(PeekEdge(left, y, "left", None, monitor.index, rel_y))
        if _edge_open(right, top, bottom, 10**9, windows, None):
            edges.append(PeekEdge(right, y, "right", None, monitor.index, rel_y))
    return edges


def monitor_for_x(x: float, monitors: list[MonitorArea]) -> MonitorArea | None:
    for monitor in monitors:
        if monitor.work[0] <= x <= monitor.work[2]:
            return monitor
    if not monitors:
        return None
    return min(monitors, key=lambda monitor: abs(((monitor.work[0] + monitor.work[2]) * 0.5) - x))


class WindowTracker:
    def __init__(self) -> None:
        self.ignored_hwnd = 0
        self.ignored_hwnds: set[int] = set()
        self._monitors: list[MonitorArea] | None = None
        self._windows: list[TrackedWindow] | None = None
        self._peek: list[PeekEdge] | None = None
        self._last_refresh: float = 0.0

    def set_ignored_hwnd(self, hwnd: int) -> None:
        self.ignored_hwnd = int(hwnd or 0)
        self.ignored_hwnds = {self.ignored_hwnd} if self.ignored_hwnd else set()

    def set_ignored_hwnds(self, hwnds) -> None:
        found = {int(hwnd) for hwnd in hwnds if hwnd}
        self.ignored_hwnds = found
        self.ignored_hwnd = next(iter(found), 0)

    def begin_frame(self) -> None:
        self._monitors = enumerate_monitors()
        self._windows = self._enumerate_windows()
        self._peek = find_peek_edges(self._windows, self._monitors)
        self._last_refresh = time.perf_counter()

    def refresh_if_stale(self, min_interval_s: float = 0.12) -> None:
        now = time.perf_counter()
        if self._monitors is None or self._windows is None or (now - self._last_refresh) >= min_interval_s:
            self.begin_frame()

    def monitors(self) -> list[MonitorArea]:
        if self._monitors is None:
            self.begin_frame()
        return self._monitors or []

    def windows(self) -> list[TrackedWindow]:
        if self._windows is None:
            self.begin_frame()
        return self._windows or []

    @property
    def peek_edges(self) -> list[PeekEdge]:
        if self._peek is None:
            self.begin_frame()
        return self._peek or []

    def monitor_by_index(self, index: int | None) -> MonitorArea | None:
        if index is None:
            return None
        for monitor in self.monitors():
            if monitor.index == index:
                return monitor
        return None

    def find_landing_surface(self, x, prev_foot_y, new_foot_y, min_y=None) -> Landing | None:
        return find_landing_surface(x, prev_foot_y, new_foot_y, self.windows(), self.monitors(), min_y)

    def get_window_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        hwnd = int(hwnd or 0)
        if not hwnd:
            return None
        target = next((window for window in self.windows() if window.hwnd == hwnd), None)
        if target is None:
            return None
        if not _top_edge_usable(target, self.windows()):
            return None
        return target.rect

    def is_fullscreen_app_active(self) -> bool:
        try:
            hwnd = int(win32gui.GetForegroundWindow() or 0)
        except win32gui.error:
            return False
        if not hwnd or hwnd in self.ignored_hwnds or hwnd == self.ignored_hwnd:
            return False
        try:
            class_name = win32gui.GetClassName(hwnd) or ""
        except win32gui.error:
            return False
        if class_name in SHELL_CLASSES or class_name == OVERLAY_CLASS_NAME:
            return False
        if _is_cloaked(hwnd):
            return False
        try:
            rect = extended_frame_bounds(hwnd)
        except Exception:
            return False
        for monitor in self.monitors():
            if _covers(rect, monitor.rect):
                return True
        return False

    def get_foreground_process_name(self) -> str:
        try:
            hwnd = int(win32gui.GetForegroundWindow() or 0)
        except win32gui.error:
            return ""
        if not hwnd:
            return ""
        handle = None
        path = ""
        try:
            _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            handle = win32api.OpenProcess(0x1000, False, pid)
            path = win32process.GetModuleFileNameEx(handle, 0)
        except Exception:
            path = ""
        finally:
            if handle:
                try:
                    win32api.CloseHandle(handle)
                except Exception:
                    pass
        return Path(path).name if path else ""

    def get_foreground_title(self) -> str:
        try:
            hwnd = int(win32gui.GetForegroundWindow() or 0)
        except win32gui.error:
            return ""
        if not hwnd:
            return ""
        try:
            result = win32gui.SendMessageTimeout(
                hwnd,
                win32con.WM_GETTEXTLENGTH,
                0,
                0,
                win32con.SMTO_ABORTIFHUNG,
                40,
            )
        except Exception:
            return ""
        if not result or not result[0]:
            return ""
        try:
            return win32gui.GetWindowText(hwnd) or ""
        except Exception:
            return ""

    def seconds_since_input(self) -> float:
        return seconds_since_input()

    def _enumerate_windows(self) -> list[TrackedWindow]:
        handles: list[int] = []

        def callback(hwnd, extra):
            extra.append(int(hwnd))
            return True

        try:
            win32gui.EnumWindows(callback, handles)
        except win32gui.error:
            return []
        monitors = self._monitors or []
        windows: list[TrackedWindow] = []
        for z, hwnd in enumerate(handles):
            try:
                info = self._inspect(hwnd, z, monitors)
            except Exception:
                info = None
            if info is not None:
                windows.append(info)
        return windows

    def _inspect(self, hwnd: int, z: int, monitors: list[MonitorArea]) -> TrackedWindow | None:
        hwnd = int(hwnd)
        if hwnd == self.ignored_hwnd or hwnd in self.ignored_hwnds:
            return None
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            return None
        exstyle = int(win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE))
        if exstyle & win32con.WS_EX_TOOLWINDOW:
            return None
        class_name = win32gui.GetClassName(hwnd) or ""
        if class_name in SHELL_CLASSES or class_name == OVERLAY_CLASS_NAME:
            return None
        if _is_cloaked(hwnd):
            return None
        rect = extended_frame_bounds(hwnd)
        if rect[2] <= rect[0] or rect[3] <= rect[1]:
            return None
        if monitors and not _intersects_any(rect, monitors):
            return None
        return TrackedWindow(hwnd=hwnd, rect=rect, z=z, class_name=class_name, title="")


def enumerate_monitors() -> list[MonitorArea]:
    found: list[tuple[bool, tuple[int, int, int, int], tuple[int, int, int, int]]] = []
    try:
        raw = win32api.EnumDisplayMonitors(None, None)
    except win32api.error:
        raw = []
    for hmon, _hdc, _rect in raw:
        try:
            info = win32api.GetMonitorInfo(hmon)
        except win32api.error:
            continue
        monitor = tuple(int(value) for value in info["Monitor"])
        work = tuple(int(value) for value in info["Work"])
        primary = bool(int(info.get("Flags", 0)) & 1)
        found.append((primary, monitor, work))  # type: ignore[arg-type]
    found.sort(key=lambda item: (not item[0], item[1][1], item[1][0]))
    areas = [
        MonitorArea(index=index, rect=monitor, work=work, primary=primary)
        for index, (primary, monitor, work) in enumerate(found)
    ]
    if not areas:
        areas = [MonitorArea(0, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)]
    return areas


def extended_frame_bounds(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    hr = _DwmGetWindowAttribute(int(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.addressof(rect), ctypes.sizeof(rect))
    if int(hr) == 0 and rect.right > rect.left and rect.bottom > rect.top:
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    left, top, right, bottom = win32gui.GetWindowRect(int(hwnd))
    return (int(left), int(top), int(right), int(bottom))


def seconds_since_input() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32 = ctypes.windll.user32
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    now = int(ctypes.windll.kernel32.GetTickCount())
    elapsed = (now - int(info.dwTime)) & 0xFFFFFFFF
    return elapsed / 1000.0


def _is_cloaked(hwnd: int) -> bool:
    flag = wintypes.DWORD()
    hr = _DwmGetWindowAttribute(int(hwnd), DWMWA_CLOAKED, ctypes.addressof(flag), ctypes.sizeof(flag))
    return int(hr) == 0 and int(flag.value) != 0


def _occluded_by_higher(x: float, y: float, z_limit: int, windows: list[TrackedWindow], ignore_hwnd: int | None = None) -> bool:
    for window in windows:
        if ignore_hwnd is not None and window.hwnd == ignore_hwnd:
            continue
        if window.z >= z_limit:
            continue
        left, top, right, bottom = window.rect
        if left <= x < right and top <= y < bottom:
            return True
    return False


def _edge_open(x: float, top: int, bottom: int, z_limit: int, windows: list[TrackedWindow], ignore_hwnd: int | None) -> bool:
    if bottom - top < 80:
        return False
    free = 0
    for frac in (0.25, 0.5, 0.75):
        y = top + (bottom - top) * frac
        if not _occluded_by_higher(x, y, z_limit, windows, ignore_hwnd):
            free += 1
    return free >= 2


def _top_edge_usable(target: TrackedWindow, windows: list[TrackedWindow]) -> bool:
    left, top, right, _bottom = target.rect
    width = right - left
    if width < 32:
        return False
    step = max(8, width // 12)
    free_run = 0
    x = left + 8
    while x < right - 8:
        if _occluded_by_higher(x, top, target.z, windows, ignore_hwnd=target.hwnd):
            free_run = 0
        else:
            free_run += step
            if free_run >= 32:
                return True
        x += step
    return False


def _covers(rect: tuple[int, int, int, int], monitor: tuple[int, int, int, int], tolerance: int = 8) -> bool:
    left, top, right, bottom = rect
    ml, mt, mr, mb = monitor
    return left <= ml + tolerance and top <= mt + tolerance and right >= mr - tolerance and bottom >= mb - tolerance


def _intersects_any(rect: tuple[int, int, int, int], monitors: list[MonitorArea]) -> bool:
    left, top, right, bottom = rect
    for monitor in monitors:
        ml, mt, mr, mb = monitor.rect
        if left < mr and right > ml and top < mb and bottom > mt:
            return True
    return False


def _monitor_index_for_x(x: float, monitors: list[MonitorArea]) -> int:
    monitor = monitor_for_x(x, monitors)
    if monitor is None:
        return 0
    return monitor.index
