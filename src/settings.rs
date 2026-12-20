//! JSON settings in %APPDATA%\LinkClick\settings.json and HKCU Run startup registration.

use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const DEFAULT_SCALE: f64 = 0.75;
pub const MODES: &[&str] = &["active", "stay", "sleep"];

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Settings {
    #[serde(skip)]
    pub path: PathBuf,
    #[serde(default = "default_character")]
    pub character: String,
    #[serde(default = "default_mode")]
    pub mode: String,
    #[serde(default = "default_scale")]
    pub scale: f64,
    #[serde(default = "default_true")]
    pub always_on_top: bool,
    #[serde(default = "default_true")]
    pub hide_in_fullscreen: bool,
    #[serde(default)]
    pub start_with_windows: bool,
    #[serde(default)]
    pub hidden: bool,
    #[serde(default = "default_true")]
    pub show_companions: bool,
}

fn default_character() -> String {
    "totoro_cel".to_string()
}
fn default_mode() -> String {
    "active".to_string()
}
fn default_scale() -> f64 {
    DEFAULT_SCALE
}
fn default_true() -> bool {
    true
}

impl Default for Settings {
    fn default() -> Self {
        Self::new(default_settings_path())
    }
}

impl Settings {
    pub fn new(path: PathBuf) -> Self {
        Self {
            path,
            character: default_character(),
            mode: default_mode(),
            scale: DEFAULT_SCALE,
            always_on_top: true,
            hide_in_fullscreen: true,
            start_with_windows: false,
            hidden: false,
            show_companions: true,
        }
    }

    pub fn load(path: Option<PathBuf>) -> Self {
        let target = path.unwrap_or_else(default_settings_path);
        let mut settings = Self::new(target.clone());
        let Ok(raw_text) = fs::read_to_string(&target) else {
            return settings;
        };
        let trimmed = raw_text.trim_start_matches('\u{feff}');
        let Ok(val) = serde_json::from_str::<serde_json::Value>(trimmed) else {
            return settings;
        };
        let Some(obj) = val.as_object() else {
            return settings;
        };
        if let Some(c) = obj.get("character").and_then(|v| v.as_str()) {
            let c = c.trim();
            if !c.is_empty() {
                settings.character = c.to_string();
            }
        }
        if let Some(m) = obj.get("mode").and_then(|v| v.as_str()) {
            if MODES.contains(&m) {
                settings.mode = m.to_string();
            }
        }
        if let Some(s) = obj.get("scale").and_then(|v| v.as_f64()) {
            if s.is_finite() && s > 0.05 && s <= 8.0 {
                settings.scale = s;
            }
        }
        if let Some(b) = obj.get("always_on_top").and_then(|v| v.as_bool()) {
            settings.always_on_top = b;
        }
        if let Some(b) = obj.get("hide_in_fullscreen").and_then(|v| v.as_bool()) {
            settings.hide_in_fullscreen = b;
        }
        if let Some(b) = obj.get("start_with_windows").and_then(|v| v.as_bool()) {
            settings.start_with_windows = b;
        }
        if let Some(b) = obj.get("hidden").and_then(|v| v.as_bool()) {
            settings.hidden = b;
        }
        if let Some(b) = obj.get("show_companions").and_then(|v| v.as_bool()) {
            settings.show_companions = b;
        }
        settings
    }

    pub fn save(&self) -> std::io::Result<()> {
        if let Some(parent) = self.path.parent() {
            fs::create_dir_all(parent)?;
        }
        let payload = serde_json::to_string_pretty(self).unwrap_or_else(|_| "{}".to_string());
        let tmp = self.path.with_extension("json.tmp");
        fs::write(&tmp, format!("{payload}\n"))?;
        let _ = fs::remove_file(&self.path);
        fs::rename(&tmp, &self.path)?;
        Ok(())
    }
}

pub fn default_settings_path() -> PathBuf {
    if let Ok(appdata) = std::env::var("APPDATA") {
        if !appdata.is_empty() {
            return PathBuf::from(appdata).join("LinkClick").join("settings.json");
        }
    }
    PathBuf::from("settings.json")
}

pub fn default_characters_dir() -> PathBuf {
    // 1. Check next to current working directory
    let cwd = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let cwd_chars = cwd.join("characters");
    if cwd_chars.is_dir() {
        return cwd_chars;
    }
    // 2. Check next to the executable (or up through target/release/)
    if let Ok(exe) = std::env::current_exe() {
        let mut dir = exe.parent();
        for _ in 0..4 {
            if let Some(d) = dir {
                let candidate = d.join("characters");
                if candidate.is_dir() {
                    return candidate;
                }
                dir = d.parent();
            }
        }
    }
    cwd_chars
}

pub fn windows_run_command(exe_path: Option<&Path>) -> String {
    let exe = exe_path
        .map(PathBuf::from)
        .or_else(|| std::env::current_exe().ok())
        .unwrap_or_else(|| PathBuf::from("linkclick.exe"));
    format!("\"{}\"", exe.display())
}

#[cfg(windows)]
fn to_wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

#[cfg(windows)]
pub fn run_at_startup_enabled() -> bool {
    use windows_sys::Win32::System::Registry::{
        RegCloseKey, RegOpenKeyExW, RegQueryValueExW, HKEY, HKEY_CURRENT_USER, KEY_READ,
    };
    unsafe {
        let subkey = to_wide(r"Software\Microsoft\Windows\CurrentVersion\Run");
        let name = to_wide("LinkClick");
        let mut hkey: HKEY = std::ptr::null_mut();
        if RegOpenKeyExW(HKEY_CURRENT_USER, subkey.as_ptr(), 0, KEY_READ, &mut hkey) != 0 {
            return false;
        }
        let mut size: u32 = 0;
        let status = RegQueryValueExW(
            hkey,
            name.as_ptr(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            &mut size,
        );
        RegCloseKey(hkey);
        status == 0 && size > 2
    }
}

#[cfg(windows)]
pub fn set_run_at_startup(enabled: bool, command: Option<&str>) {
    use windows_sys::Win32::System::Registry::{
        RegCloseKey, RegDeleteValueW, RegOpenKeyExW, RegSetValueExW, HKEY, HKEY_CURRENT_USER,
        KEY_SET_VALUE, REG_SZ,
    };
    let cmd = command
        .map(str::to_string)
        .unwrap_or_else(|| windows_run_command(None));
    unsafe {
        let subkey = to_wide(r"Software\Microsoft\Windows\CurrentVersion\Run");
        let name = to_wide("LinkClick");
        let mut hkey: HKEY = std::ptr::null_mut();
        if RegOpenKeyExW(HKEY_CURRENT_USER, subkey.as_ptr(), 0, KEY_SET_VALUE, &mut hkey) != 0 {
            return;
        }
        if enabled {
            let wide = to_wide(&cmd);
            let bytes = (wide.len() * 2) as u32;
            RegSetValueExW(hkey, name.as_ptr(), 0, REG_SZ, wide.as_ptr() as *const u8, bytes);
        } else {
            RegDeleteValueW(hkey, name.as_ptr());
        }
        RegCloseKey(hkey);
    }
}
