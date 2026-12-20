//! Windows notification-area tray icon (in-memory HICON, zero temp files) and shared popup menu.

use std::collections::HashMap;
use std::ptr::{null, null_mut};

use windows_sys::Win32::Foundation::HWND;
use windows_sys::Win32::Graphics::Gdi::{
    CreateBitmap, CreateDIBSection, DeleteObject, GetDC, ReleaseDC, BITMAPINFO, BITMAPINFOHEADER,
    BI_RGB, DIB_RGB_COLORS, HGDIOBJ,
};
use windows_sys::Win32::UI::Shell::{
    Shell_NotifyIconW, NIF_ICON, NIF_MESSAGE, NIF_TIP, NIM_ADD, NIM_DELETE, NIM_MODIFY,
    NOTIFYICONDATAW,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    AppendMenuW, CreateIconIndirect, CreatePopupMenu, DestroyIcon, DestroyMenu, GetWindowLongW,
    PostMessageW, SetForegroundWindow, SetWindowLongW, TrackPopupMenu, GWL_EXSTYLE, HICON, HMENU,
    ICONINFO, MF_CHECKED, MF_POPUP, MF_SEPARATOR, MF_STRING, TPM_LEFTALIGN, TPM_NONOTIFY,
    TPM_RETURNCMD, TPM_RIGHTBUTTON, WM_NULL, WS_EX_NOACTIVATE,
};

use crate::win32_overlay::{to_wide, TRAY_MESSAGE};

const SCALES: &[(f64, &str)] = &[
    (0.50, "50%"),
    (0.75, "75%"),
    (1.00, "100%"),
    (1.25, "125%"),
    (1.50, "150%"),
];
const MODES: &[(&str, &str)] = &[
    ("active", "Active (Autonomous)"),
    ("stay", "Stay Put"),
    ("sleep", "Nap (Sleep)"),
];

pub struct MenuState {
    pub characters: Vec<(String, String)>,
    pub active_character: String,
    pub mode: String,
    pub hidden: bool,
    pub scale: f64,
    pub always_on_top: bool,
    pub hide_in_fullscreen: bool,
    pub start_with_windows: bool,
    pub show_companions: bool,
}

pub struct TrayIcon {
    hwnd: isize,
    uid: u32,
    tooltip: String,
    hicon: HICON,
    added: bool,
}

impl TrayIcon {
    pub fn new(hwnd: isize, tooltip: &str, icon_bgra_32: &[u8]) -> Self {
        let hicon = hicon_from_bgra_32(icon_bgra_32);
        let mut tray = Self {
            hwnd,
            uid: 1,
            tooltip: tooltip.chars().take(127).collect(),
            hicon,
            added: false,
        };
        tray.register();
        tray
    }

    pub fn register(&mut self) -> bool {
        if self.hwnd == 0 || self.hicon.is_null() {
            return false;
        }
        let nid = self.build_nid();
        let ok = unsafe { Shell_NotifyIconW(NIM_ADD, &nid) };
        self.added = ok != 0;
        self.added
    }

    pub fn update(&mut self, icon_bgra_32: &[u8], tooltip: Option<&str>) {
        if let Some(tip) = tooltip {
            self.tooltip = tip.chars().take(127).collect();
        }
        let new_icon = hicon_from_bgra_32(icon_bgra_32);
        let old = self.hicon;
        self.hicon = new_icon;
        if self.added {
            let nid = self.build_nid();
            if unsafe { Shell_NotifyIconW(NIM_MODIFY, &nid) } == 0 {
                self.added = false;
            }
        } else {
            self.register();
        }
        if !old.is_null() {
            unsafe {
                DestroyIcon(old);
            }
        }
    }

    pub fn remove(&mut self) {
        if self.added {
            let nid = self.build_nid();
            unsafe {
                Shell_NotifyIconW(NIM_DELETE, &nid);
            }
            self.added = false;
        }
        if !self.hicon.is_null() {
            unsafe {
                DestroyIcon(self.hicon);
            }
            self.hicon = null_mut();
        }
    }

    fn build_nid(&self) -> NOTIFYICONDATAW {
        let mut nid: NOTIFYICONDATAW = unsafe { std::mem::zeroed() };
        nid.cbSize = std::mem::size_of::<NOTIFYICONDATAW>() as u32;
        nid.hWnd = self.hwnd as HWND;
        nid.uID = self.uid;
        nid.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
        nid.uCallbackMessage = TRAY_MESSAGE;
        nid.hIcon = self.hicon;
        let tip_w: Vec<u16> = self.tooltip.encode_utf16().take(127).collect();
        for (i, &c) in tip_w.iter().enumerate() {
            nid.szTip[i] = c;
        }
        nid
    }
}

impl Drop for TrayIcon {
    fn drop(&mut self) {
        self.remove();
    }
}

fn hicon_from_bgra_32(bgra: &[u8]) -> HICON {
    let mut pixels = vec![0u8; 32 * 32 * 4];
    let has_alpha = bgra.len() == 32 * 32 * 4 && bgra.chunks_exact(4).any(|p| p[3] > 0);
    if has_alpha {
        pixels.copy_from_slice(bgra);
    } else {
        // Fallback soft blue dot if icon is completely empty
        for y in 0..32 {
            for x in 0..32 {
                let dx = x as f32 - 15.5;
                let dy = y as f32 - 15.5;
                if dx * dx + dy * dy <= 13.0 * 13.0 {
                    let i = (y * 32 + x) * 4;
                    pixels[i] = 255;
                    pixels[i + 1] = 160;
                    pixels[i + 2] = 80;
                    pixels[i + 3] = 255;
                }
            }
        }
    }
    unsafe {
        let hdc = GetDC(null_mut());
        let bmi = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: 32,
                biHeight: -32,
                biPlanes: 1,
                biBitCount: 32,
                biCompression: BI_RGB,
                biSizeImage: 0,
                biXPelsPerMeter: 0,
                biYPelsPerMeter: 0,
                biClrUsed: 0,
                biClrImportant: 0,
            },
            bmiColors: [std::mem::zeroed()],
        };
        let mut bits: *mut core::ffi::c_void = null_mut();
        let hbm_color = CreateDIBSection(hdc, &bmi, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
        if !hbm_color.is_null() && !bits.is_null() {
            std::ptr::copy_nonoverlapping(pixels.as_ptr(), bits as *mut u8, pixels.len());
        }
        let hbm_mask = CreateBitmap(32, 32, 1, 1, null());
        let info = ICONINFO {
            fIcon: 1,
            xHotspot: 0,
            yHotspot: 0,
            hbmMask: hbm_mask,
            hbmColor: hbm_color,
        };
        let hicon = CreateIconIndirect(&info);
        if !hbm_color.is_null() {
            DeleteObject(hbm_color as HGDIOBJ);
        }
        if !hbm_mask.is_null() {
            DeleteObject(hbm_mask as HGDIOBJ);
        }
        ReleaseDC(null_mut(), hdc);
        hicon
    }
}

pub fn show_menu(owner_hwnd: isize, x: i32, y: i32, state: &MenuState) -> Option<String> {
    if owner_hwnd == 0 {
        return None;
    }
    let hwnd = owner_hwnd as HWND;
    let (menu, mapping) = build_menu(state);
    let prev_style = unsafe {
        let style = GetWindowLongW(hwnd, GWL_EXSTYLE);
        let stripped = style & !(WS_EX_NOACTIVATE as i32);
        if stripped != style {
            SetWindowLongW(hwnd, GWL_EXSTYLE, stripped);
        }
        SetForegroundWindow(hwnd);
        style
    };
    let cmd = unsafe {
        let c = TrackPopupMenu(
            menu,
            TPM_LEFTALIGN | TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
            x,
            y,
            0,
            hwnd,
            null(),
        );
        PostMessageW(hwnd, WM_NULL, 0, 0);
        SetWindowLongW(hwnd, GWL_EXSTYLE, prev_style);
        DestroyMenu(menu);
        c as usize
    };
    if cmd == 0 {
        None
    } else {
        mapping.get(&cmd).cloned()
    }
}

fn build_menu(state: &MenuState) -> (HMENU, HashMap<usize, String>) {
    let mut mapping = HashMap::new();
    let mut next_id: usize = 1;
    let mut add = |parent: HMENU, label: &str, token: String, checked: bool| {
        let mut flags = MF_STRING;
        if checked {
            flags |= MF_CHECKED;
        }
        let id = next_id;
        next_id += 1;
        mapping.insert(id, token);
        let w = to_wide(label);
        unsafe {
            AppendMenuW(parent, flags, id, w.as_ptr());
        }
    };

    unsafe {
        let menu = CreatePopupMenu();

        let chars_menu = CreatePopupMenu();
        if state.characters.is_empty() {
            add(chars_menu, "(none found)", "nop".into(), false);
        } else {
            for (cid, cname) in &state.characters {
                add(
                    chars_menu,
                    cname,
                    format!("character:{cid}"),
                    cid == &state.active_character,
                );
            }
        }
        let lbl = to_wide("Character");
        AppendMenuW(menu, MF_POPUP | MF_STRING, chars_menu as usize, lbl.as_ptr());

        let modes_menu = CreatePopupMenu();
        for &(mid, mlabel) in MODES {
            add(
                modes_menu,
                mlabel,
                format!("mode:{mid}"),
                state.mode == mid,
            );
        }
        let lbl = to_wide("Mode");
        AppendMenuW(menu, MF_POPUP | MF_STRING, modes_menu as usize, lbl.as_ptr());

        add(menu, "Summon to Center", "summon".into(), false);
        add(menu, "Hop onto Active Window", "hop".into(), false);
        add(
            menu,
            if state.hidden { "Show" } else { "Hide" },
            "toggle-hidden".into(),
            false,
        );

        let sizes_menu = CreatePopupMenu();
        for &(val, slabel) in SCALES {
            add(
                sizes_menu,
                slabel,
                format!("scale:{val:.2}"),
                (state.scale - val).abs() < 0.021,
            );
        }
        let lbl = to_wide("Size");
        AppendMenuW(menu, MF_POPUP | MF_STRING, sizes_menu as usize, lbl.as_ptr());

        add(menu, "Always on Top", "toggle-top".into(), state.always_on_top);
        add(
            menu,
            "Hide in Fullscreen",
            "toggle-fullscreen".into(),
            state.hide_in_fullscreen,
        );
        add(
            menu,
            "Show Companions",
            "toggle-companions".into(),
            state.show_companions,
        );
        add(
            menu,
            "Start with Windows",
            "toggle-startup".into(),
            state.start_with_windows,
        );
        AppendMenuW(menu, MF_SEPARATOR, 0, null());
        add(menu, "Quit", "quit".into(), false);

        (menu, mapping)
    }
}
