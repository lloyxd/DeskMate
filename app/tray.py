"""Notification-area icon and the shared right-click menu."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass

import win32con
import win32gui
from PIL import Image, ImageDraw

from app.win32_overlay import TRAY_MESSAGE

SCALES = ((0.50, "50%"), (0.75, "75%"), (1.00, "100%"), (1.25, "125%"), (1.50, "150%"))
MODES = (("active", "Active (Autonomous)"), ("stay", "Stay Put"), ("sleep", "Nap (Sleep)"))
_TPM_RETURNCMD = getattr(win32con, "TPM_RETURNCMD", 0x0100)
_TPM_NONOTIFY = getattr(win32con, "TPM_NONOTIFY", 0x0080)


@dataclass
class MenuState:
    characters: list[tuple[str, str]]
    active_character: str
    mode: str
    hidden: bool
    scale: float
    always_on_top: bool
    hide_in_fullscreen: bool
    start_with_windows: bool
    show_companions: bool = True


class TrayIcon:
    def __init__(self, hwnd: int, tooltip: str, image: Image.Image) -> None:
        self.hwnd = int(hwnd)
        self.uid = 1
        self.tooltip = tooltip[:127]
        self.hicon = _hicon_from_image(image)
        self._added = False
        self.register()

    @property
    def registered(self) -> bool:
        return self._added

    def register(self) -> bool:
        if not self.hwnd or not self.hicon:
            return False
        try:
            ok = win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, self._tuple())
            self._added = bool(ok is not False and ok != 0)
        except win32gui.error:
            self._added = False
        return self._added

    def update(self, image: Image.Image, tooltip: str | None = None) -> None:
        if tooltip:
            self.tooltip = tooltip[:127]
        new_icon = _hicon_from_image(image)
        old = self.hicon
        self.hicon = new_icon
        try:
            if self._added:
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, self._tuple())
            else:
                self.register()
        except win32gui.error:
            self._added = False
        if old:
            try:
                win32gui.DestroyIcon(old)
            except win32gui.error:
                pass

    def remove(self) -> None:
        if self._added:
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, self.uid))
            except win32gui.error:
                pass
            self._added = False
        if self.hicon:
            try:
                win32gui.DestroyIcon(self.hicon)
            except win32gui.error:
                pass
            self.hicon = None

    def _tuple(self):
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        return (self.hwnd, self.uid, flags, TRAY_MESSAGE, self.hicon, self.tooltip)


def show_menu(owner_hwnd: int, x: int, y: int, state: MenuState) -> str | None:
    """Modal popup shared by the tray icon and a right-click on the companion."""
    if not owner_hwnd:
        return None
    menu, mapping = _build_menu(state)
    previous_style = _allow_foreground(owner_hwnd)
    try:
        command = win32gui.TrackPopupMenu(
            menu,
            win32con.TPM_LEFTALIGN | win32con.TPM_RIGHTBUTTON | _TPM_RETURNCMD | _TPM_NONOTIFY,
            int(x),
            int(y),
            0,
            owner_hwnd,
            None,
        )
        try:
            win32gui.PostMessage(owner_hwnd, win32con.WM_NULL, 0, 0)
        except win32gui.error:
            pass
    finally:
        _restore_style(owner_hwnd, previous_style)
        try:
            win32gui.DestroyMenu(menu)
        except win32gui.error:
            pass
    if isinstance(command, (tuple, list)):
        command = command[0] if command else 0
    if not command:
        return None
    return mapping.get(int(command))


def _build_menu(state: MenuState) -> tuple[int, dict[int, str]]:
    menu = win32gui.CreatePopupMenu()
    mapping: dict[int, str] = {}
    next_id = 1

    def add(parent, label: str, token: str, checked: bool = False) -> None:
        nonlocal next_id
        flags = win32con.MF_STRING
        if checked:
            flags |= win32con.MF_CHECKED
        command_id = next_id
        next_id += 1
        mapping[command_id] = token
        win32gui.AppendMenu(parent, flags, command_id, label)

    characters = win32gui.CreatePopupMenu()
    if state.characters:
        for character_id, name in state.characters:
            add(characters, name, f"character:{character_id}", checked=character_id == state.active_character)
    else:
        add(characters, "(none found)", "nop")
    win32gui.AppendMenu(menu, win32con.MF_POPUP | win32con.MF_STRING, characters, "Character")

    modes = win32gui.CreatePopupMenu()
    for mode_id, label in MODES:
        add(modes, label, f"mode:{mode_id}", checked=state.mode == mode_id)
    win32gui.AppendMenu(menu, win32con.MF_POPUP | win32con.MF_STRING, modes, "Mode")

    add(menu, "Summon to Center", "summon")
    add(menu, "Hop onto Active Window", "hop")
    add(menu, "Show" if state.hidden else "Hide", "toggle-hidden")

    sizes = win32gui.CreatePopupMenu()
    for value, label in SCALES:
        add(sizes, label, f"scale:{value:.2f}", checked=abs(state.scale - value) < 0.021)
    win32gui.AppendMenu(menu, win32con.MF_POPUP | win32con.MF_STRING, sizes, "Size")

    add(menu, "Always on Top", "toggle-top", checked=state.always_on_top)
    add(menu, "Hide in Fullscreen", "toggle-fullscreen", checked=state.hide_in_fullscreen)
    add(menu, "Show Companions", "toggle-companions", checked=state.show_companions)
    add(menu, "Start with Windows", "toggle-startup", checked=state.start_with_windows)
    win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
    add(menu, "Quit", "quit")
    return menu, mapping


def _allow_foreground(hwnd: int) -> int:
    style = int(win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE))
    stripped = style & ~win32con.WS_EX_NOACTIVATE
    if stripped != style:
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, stripped)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except win32gui.error:
        pass
    return style


def _restore_style(hwnd: int, style: int) -> None:
    try:
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, int(style))
    except win32gui.error:
        pass


def _hicon_from_image(image: Image.Image) -> int:
    image = image.convert("RGBA")
    if image.getchannel("A").getbbox() is None:
        image = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        ImageDraw.Draw(image).ellipse((2, 2, 30, 30), fill=(80, 160, 255, 255))
    else:
        image = image.resize((32, 32), Image.Resampling.LANCZOS)
    handle, path = tempfile.mkstemp(suffix=".ico")
    os.close(handle)
    try:
        image.save(path, format="ICO", sizes=[(32, 32)])
        icon = win32gui.LoadImage(0, path, win32con.IMAGE_ICON, 32, 32, win32con.LR_LOADFROMFILE)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if not icon:
        raise RuntimeError("could not create the tray icon")
    return int(icon)
