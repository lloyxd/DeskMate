"""JSON settings in %APPDATA%\\LinkClick and the Windows startup command."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "LinkClick"
MODES = ("active", "stay", "sleep")
DEFAULT_SCALE = 0.75


def default_settings_path() -> Path:
    base = os.environ.get("APPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "LinkClick" / "settings.json"


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def windows_run_command(project_root_path: Path | None = None) -> str:
    """Command stored in HKCU Run. Starts `pythonw.exe -m app` in the project folder."""
    root = Path(project_root_path) if project_root_path is not None else project_root()
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        pythonw = Path(sys.executable)
    return f'cmd.exe /c start "" /D "{root}" "{pythonw}" -m app'


def run_at_startup_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _kind = winreg.QueryValueEx(key, RUN_VALUE)
    except FileNotFoundError:
        return False
    except OSError:
        return False
    return bool(value)


def set_run_at_startup(enabled: bool, command: str | None = None) -> None:
    import winreg

    command = command or windows_run_command()
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
            return
        try:
            winreg.DeleteValue(key, RUN_VALUE)
        except FileNotFoundError:
            pass


class Settings:
    """Persisted user preferences. Invalid files fall back to defaults."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_settings_path()
        self.character = "link"
        self.mode = "active"
        self.scale = DEFAULT_SCALE
        self.always_on_top = True
        self.hide_in_fullscreen = True
        self.start_with_windows = False
        self.hidden = False
        self.show_companions = True

    def to_dict(self) -> dict:
        return {
            "character": self.character,
            "mode": self.mode,
            "scale": self.scale,
            "always_on_top": self.always_on_top,
            "hide_in_fullscreen": self.hide_in_fullscreen,
            "start_with_windows": self.start_with_windows,
            "hidden": self.hidden,
            "show_companions": self.show_companions,
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(payload + "\n", encoding="utf-8")
        temporary.replace(self.path)

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        settings = cls(path)
        if not settings.path.is_file():
            return settings
        try:
            raw = json.loads(settings.path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            return settings
        if not isinstance(raw, dict):
            return settings
        settings._apply(raw)
        return settings

    def _apply(self, raw: dict) -> None:
        character = raw.get("character")
        if isinstance(character, str) and character.strip():
            self.character = character.strip()
        mode = raw.get("mode")
        if isinstance(mode, str) and mode in MODES:
            self.mode = mode
        scale = raw.get("scale")
        if _valid_scale(scale):
            self.scale = float(scale)
        self.always_on_top = _pick_bool(raw, "always_on_top", self.always_on_top)
        self.hide_in_fullscreen = _pick_bool(raw, "hide_in_fullscreen", self.hide_in_fullscreen)
        self.start_with_windows = _pick_bool(raw, "start_with_windows", self.start_with_windows)
        self.hidden = _pick_bool(raw, "hidden", self.hidden)
        self.show_companions = _pick_bool(raw, "show_companions", self.show_companions)


def _valid_scale(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    number = float(value)
    if number != number or number <= 0.05 or number > 8.0:
        return False
    return True


def _pick_bool(raw: dict, key: str, default: bool) -> bool:
    if key not in raw or not isinstance(raw[key], bool):
        return default
    return raw[key]
