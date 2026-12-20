//! Multi-monitor work areas, top-level window surfaces, occlusion, and Win32 tracking.

use std::collections::HashSet;
use std::time::Instant;

pub const OVERLAY_CLASS_NAME: &str = "LinkClickOverlay";
pub const LANDING_INSET: f64 = 10.0;
const SHELL_CLASSES: &[&str] = &[
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MonitorArea {
    pub index: usize,
    pub rect: (i32, i32, i32, i32),
    pub work: (i32, i32, i32, i32),
    pub primary: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TrackedWindow {
    pub hwnd: isize,
    pub rect: (i32, i32, i32, i32),
    pub z: usize,
    pub class_name: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SurfaceKind {
    Taskbar,
    Window,
    Peek,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PeekSide {
    Left,
    Right,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SurfaceRef {
    pub kind: SurfaceKind,
    pub monitor_index: Option<usize>,
    pub hwnd: Option<isize>,
    pub rel_x: f64,
    pub rel_y: f64,
    pub side: Option<PeekSide>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Landing {
    pub y: f64,
    pub surface: SurfaceRef,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PeekEdge {
    pub x: f64,
    pub y: f64,
    pub side: PeekSide,
    pub hwnd: Option<isize>,
    pub monitor_index: usize,
    pub rel_y: f64,
}

pub trait SurfaceProvider {
    fn monitors(&self) -> &[MonitorArea];
    fn windows(&self) -> &[TrackedWindow];
    fn monitor_by_index(&self, index: usize) -> Option<MonitorArea> {
        self.monitors().iter().copied().find(|m| m.index == index)
    }
    fn find_landing_surface(
        &self,
        x: f64,
        prev_y: f64,
        new_y: f64,
        min_y: Option<f64>,
    ) -> Option<Landing> {
        find_landing_surface(x, prev_y, new_y, self.windows(), self.monitors(), min_y)
    }
    fn get_window_rect(&self, hwnd: isize) -> Option<(i32, i32, i32, i32)> {
        let target = self.windows().iter().find(|w| w.hwnd == hwnd)?;
        if !top_edge_usable(target, self.windows()) {
            return None;
        }
        Some(target.rect)
    }
}

pub fn monitor_for_x(x: f64, monitors: &[MonitorArea]) -> Option<MonitorArea> {
    for &m in monitors {
        if (m.work.0 as f64) <= x && x <= (m.work.2 as f64) {
            return Some(m);
        }
    }
    monitors.iter().copied().min_by(|a, b| {
        let da = ((a.work.0 + a.work.2) as f64 * 0.5 - x).abs();
        let db = ((b.work.0 + b.work.2) as f64 * 0.5 - x).abs();
        da.total_cmp(&db)
    })
}

pub fn occluded_by_higher(
    x: f64,
    y: f64,
    z_limit: usize,
    windows: &[TrackedWindow],
    ignore_hwnd: Option<isize>,
) -> bool {
    for w in windows {
        if let Some(ign) = ignore_hwnd {
            if w.hwnd == ign {
                continue;
            }
        }
        if w.z >= z_limit {
            continue;
        }
        let (l, t, r, b) = w.rect;
        if (l as f64) <= x && x < (r as f64) && (t as f64) <= y && y < (b as f64) {
            return true;
        }
    }
    false
}

pub fn top_edge_usable(target: &TrackedWindow, windows: &[TrackedWindow]) -> bool {
    let (left, top, right, _bottom) = target.rect;
    let width = right - left;
    if width < 32 {
        return false;
    }
    let step = (width / 12).max(8);
    let mut free_run = 0;
    let mut x = left + 8;
    while x < right - 8 {
        if occluded_by_higher(x as f64, top as f64, target.z, windows, Some(target.hwnd)) {
            free_run = 0;
        } else {
            free_run += step;
            if free_run >= 32 {
                return true;
            }
        }
        x += step;
    }
    false
}

pub fn find_landing_surface(
    x: f64,
    prev_foot_y: f64,
    new_foot_y: f64,
    windows: &[TrackedWindow],
    monitors: &[MonitorArea],
    min_y: Option<f64>,
) -> Option<Landing> {
    if new_foot_y < prev_foot_y {
        return None;
    }
    let mut best: Option<Landing> = None;
    for w in windows {
        let (l, t, r, _b) = w.rect;
        let lf = l as f64;
        let tf = t as f64;
        let rf = r as f64;
        if rf - lf <= LANDING_INSET * 2.0 {
            continue;
        }
        if !(lf + LANDING_INSET <= x && x <= rf - LANDING_INSET) {
            continue;
        }
        if !(prev_foot_y < tf && tf <= new_foot_y) {
            continue;
        }
        if let Some(my) = min_y {
            if tf < my {
                continue;
            }
        }
        if occluded_by_higher(x, tf, w.z, windows, Some(w.hwnd)) {
            continue;
        }
        let cand = Landing {
            y: tf,
            surface: SurfaceRef {
                kind: SurfaceKind::Window,
                monitor_index: None,
                hwnd: Some(w.hwnd),
                rel_x: x - lf,
                rel_y: 0.0,
                side: None,
            },
        };
        if best.map_or(true, |b| cand.y < b.y) {
            best = Some(cand);
        }
    }
    for &m in monitors {
        let floor = m.work.3 as f64;
        if !((m.work.0 as f64) <= x && x <= (m.work.2 as f64)) {
            continue;
        }
        if !(prev_foot_y < floor && floor <= new_foot_y) {
            continue;
        }
        if let Some(my) = min_y {
            if floor < my {
                continue;
            }
        }
        if occluded_by_higher(x, floor, usize::MAX, windows, None) {
            continue;
        }
        let cand = Landing {
            y: floor,
            surface: SurfaceRef {
                kind: SurfaceKind::Taskbar,
                monitor_index: Some(m.index),
                hwnd: None,
                rel_x: x - (m.work.0 as f64),
                rel_y: 0.0,
                side: None,
            },
        };
        if best.map_or(true, |b| cand.y < b.y) {
            best = Some(cand);
        }
    }
    best
}

fn edge_open(
    x: f64,
    top: i32,
    bottom: i32,
    z_limit: usize,
    windows: &[TrackedWindow],
    ignore_hwnd: Option<isize>,
) -> bool {
    if bottom - top < 80 {
        return false;
    }
    let mut free = 0;
    for frac in [0.25, 0.5, 0.75] {
        let y = (top as f64) + ((bottom - top) as f64) * frac;
        if !occluded_by_higher(x, y, z_limit, windows, ignore_hwnd) {
            free += 1;
        }
    }
    free >= 2
}

pub fn find_peek_edges(windows: &[TrackedWindow], monitors: &[MonitorArea]) -> Vec<PeekEdge> {
    let mut edges = Vec::new();
    for w in windows {
        let (l, t, r, b) = w.rect;
        let h = b - t;
        if h < 80 || r - l < 40 {
            continue;
        }
        let rel_y = 0.28;
        let y = (t as f64) + (h as f64) * rel_y;
        if edge_open(l as f64, t, b, w.z, windows, Some(w.hwnd)) {
            let mi = monitor_for_x(l as f64, monitors).map_or(0, |m| m.index);
            edges.push(PeekEdge {
                x: l as f64,
                y,
                side: PeekSide::Left,
                hwnd: Some(w.hwnd),
                monitor_index: mi,
                rel_y,
            });
        }
        if edge_open(r as f64, t, b, w.z, windows, Some(w.hwnd)) {
            let mi = monitor_for_x(r as f64, monitors).map_or(0, |m| m.index);
            edges.push(PeekEdge {
                x: r as f64,
                y,
                side: PeekSide::Right,
                hwnd: Some(w.hwnd),
                monitor_index: mi,
                rel_y,
            });
        }
    }
    for &m in monitors {
        let (l, t, r, b) = m.work;
        let h = b - t;
        if h < 80 {
            continue;
        }
        let rel_y = 0.45;
        let y = (t as f64) + (h as f64) * rel_y;
        if edge_open(l as f64, t, b, usize::MAX, windows, None) {
            edges.push(PeekEdge {
                x: l as f64,
                y,
                side: PeekSide::Left,
                hwnd: None,
                monitor_index: m.index,
                rel_y,
            });
        }
        if edge_open(r as f64, t, b, usize::MAX, windows, None) {
            edges.push(PeekEdge {
                x: r as f64,
                y,
                side: PeekSide::Right,
                hwnd: None,
                monitor_index: m.index,
                rel_y,
            });
        }
    }
    edges
}

pub struct WindowTracker {
    ignored_hwnds: HashSet<isize>,
    monitors: Vec<MonitorArea>,
    windows: Vec<TrackedWindow>,
    peek_edges: Vec<PeekEdge>,
    initialized: bool,
    last_refresh: Instant,
}

impl WindowTracker {
    pub fn new() -> Self {
        Self {
            ignored_hwnds: HashSet::new(),
            monitors: Vec::new(),
            windows: Vec::new(),
            peek_edges: Vec::new(),
            initialized: false,
            last_refresh: Instant::now(),
        }
    }

    pub fn set_ignored_hwnds(&mut self, hwnds: &[isize]) {
        self.ignored_hwnds.clear();
        for &h in hwnds {
            if h != 0 {
                self.ignored_hwnds.insert(h);
            }
        }
    }

    pub fn begin_frame(&mut self) {
        self.monitors = enumerate_monitors();
        self.windows = enumerate_windows(&self.ignored_hwnds, &self.monitors);
        self.peek_edges = find_peek_edges(&self.windows, &self.monitors);
        self.initialized = true;
        self.last_refresh = Instant::now();
    }

    pub fn refresh_if_stale(&mut self, min_interval_s: f64) {
        if !self.initialized || self.last_refresh.elapsed().as_secs_f64() >= min_interval_s {
            self.begin_frame();
        }
    }

    pub fn peek_edges(&self) -> &[PeekEdge] {
        &self.peek_edges
    }

    pub fn is_fullscreen_app_active(&self) -> bool {
        #[cfg(windows)]
        unsafe {
            use windows_sys::Win32::UI::WindowsAndMessaging::GetForegroundWindow;
            let hwnd = GetForegroundWindow() as isize;
            if hwnd == 0 || self.ignored_hwnds.contains(&hwnd) {
                return false;
            }
            let cls = get_class_name(hwnd);
            if SHELL_CLASSES.contains(&cls.as_str()) || cls == OVERLAY_CLASS_NAME {
                return false;
            }
            if is_cloaked(hwnd) {
                return false;
            }
            let Some(rect) = extended_frame_bounds(hwnd) else {
                return false;
            };
            for &m in &self.monitors {
                if covers(rect, m.rect, 8) {
                    return true;
                }
            }
            false
        }
        #[cfg(not(windows))]
        false
    }

    pub fn get_foreground_process_name(&self) -> String {
        #[cfg(windows)]
        unsafe {
            use windows_sys::Win32::Foundation::CloseHandle;
            use windows_sys::Win32::System::Threading::{
                OpenProcess, QueryFullProcessImageNameW, PROCESS_QUERY_LIMITED_INFORMATION,
            };
            use windows_sys::Win32::UI::WindowsAndMessaging::{
                GetForegroundWindow, GetWindowThreadProcessId,
            };
            let hwnd = GetForegroundWindow();
            if hwnd.is_null() {
                return String::new();
            }
            let mut pid: u32 = 0;
            GetWindowThreadProcessId(hwnd, &mut pid);
            if pid == 0 {
                return String::new();
            }
            let handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
            if handle.is_null() {
                return String::new();
            }
            let mut buf = vec![0u16; 512];
            let mut size = buf.len() as u32;
            let ok = QueryFullProcessImageNameW(handle, 0, buf.as_mut_ptr(), &mut size);
            CloseHandle(handle);
            if ok == 0 || size == 0 {
                return String::new();
            }
            let full = String::from_utf16_lossy(&buf[..size as usize]);
            std::path::Path::new(&full)
                .file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_string()
        }
        #[cfg(not(windows))]
        String::new()
    }

    pub fn get_foreground_title(&self) -> String {
        #[cfg(windows)]
        unsafe {
            use windows_sys::Win32::UI::WindowsAndMessaging::{
                GetForegroundWindow, GetWindowTextW, SendMessageTimeoutW, SMTO_ABORTIFHUNG,
                WM_GETTEXTLENGTH,
            };
            let hwnd = GetForegroundWindow();
            if hwnd.is_null() {
                return String::new();
            }
            let mut result: usize = 0;
            let ok = SendMessageTimeoutW(
                hwnd,
                WM_GETTEXTLENGTH,
                0,
                0,
                SMTO_ABORTIFHUNG,
                40,
                &mut result,
            );
            if ok == 0 || result == 0 {
                return String::new();
            }
            let mut buf = vec![0u16; (result + 1).min(512)];
            let len = GetWindowTextW(hwnd, buf.as_mut_ptr(), buf.len() as i32);
            if len <= 0 {
                return String::new();
            }
            String::from_utf16_lossy(&buf[..len as usize])
        }
        #[cfg(not(windows))]
        String::new()
    }

    pub fn seconds_since_input(&self) -> f64 {
        seconds_since_input()
    }
}

impl SurfaceProvider for WindowTracker {
    fn monitors(&self) -> &[MonitorArea] {
        &self.monitors
    }

    fn windows(&self) -> &[TrackedWindow] {
        &self.windows
    }
}

fn covers(rect: (i32, i32, i32, i32), mon: (i32, i32, i32, i32), tol: i32) -> bool {
    rect.0 <= mon.0 + tol && rect.1 <= mon.1 + tol && rect.2 >= mon.2 - tol && rect.3 >= mon.3 - tol
}

fn intersects_any(rect: (i32, i32, i32, i32), monitors: &[MonitorArea]) -> bool {
    for &m in monitors {
        if rect.0 < m.rect.2 && rect.2 > m.rect.0 && rect.1 < m.rect.3 && rect.3 > m.rect.1 {
            return true;
        }
    }
    false
}

#[cfg(windows)]
pub fn seconds_since_input() -> f64 {
    use windows_sys::Win32::System::SystemInformation::GetTickCount;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
    unsafe {
        let mut info = LASTINPUTINFO {
            cbSize: std::mem::size_of::<LASTINPUTINFO>() as u32,
            dwTime: 0,
        };
        if GetLastInputInfo(&mut info) == 0 {
            return 0.0;
        }
        let now = GetTickCount();
        let elapsed = now.wrapping_sub(info.dwTime);
        (elapsed as f64) / 1000.0
    }
}

#[cfg(windows)]
fn get_class_name(hwnd: isize) -> String {
    use windows_sys::Win32::UI::WindowsAndMessaging::GetClassNameW;
    unsafe {
        let mut buf = [0u16; 128];
        let len = GetClassNameW(hwnd as _, buf.as_mut_ptr(), buf.len() as i32);
        if len <= 0 {
            return String::new();
        }
        String::from_utf16_lossy(&buf[..len as usize])
    }
}

#[cfg(windows)]
fn is_cloaked(hwnd: isize) -> bool {
    use windows_sys::Win32::Graphics::Dwm::{DwmGetWindowAttribute, DWMWA_CLOAKED};
    unsafe {
        let mut flag: u32 = 0;
        let hr = DwmGetWindowAttribute(
            hwnd as _,
            DWMWA_CLOAKED as u32,
            &mut flag as *mut u32 as *mut _,
            std::mem::size_of::<u32>() as u32,
        );
        hr == 0 && flag != 0
    }
}

#[cfg(windows)]
fn extended_frame_bounds(hwnd: isize) -> Option<(i32, i32, i32, i32)> {
    use windows_sys::Win32::Foundation::RECT;
    use windows_sys::Win32::Graphics::Dwm::{DwmGetWindowAttribute, DWMWA_EXTENDED_FRAME_BOUNDS};
    use windows_sys::Win32::UI::WindowsAndMessaging::GetWindowRect;
    unsafe {
        let mut r = RECT {
            left: 0,
            top: 0,
            right: 0,
            bottom: 0,
        };
        let hr = DwmGetWindowAttribute(
            hwnd as _,
            DWMWA_EXTENDED_FRAME_BOUNDS as u32,
            &mut r as *mut RECT as *mut _,
            std::mem::size_of::<RECT>() as u32,
        );
        if hr == 0 && r.right > r.left && r.bottom > r.top {
            return Some((r.left, r.top, r.right, r.bottom));
        }
        if GetWindowRect(hwnd as _, &mut r) != 0 && r.right > r.left && r.bottom > r.top {
            return Some((r.left, r.top, r.right, r.bottom));
        }
        None
    }
}

#[cfg(windows)]
pub fn enumerate_monitors() -> Vec<MonitorArea> {
    use windows_sys::Win32::Foundation::{BOOL, LPARAM, RECT};
    use windows_sys::Win32::Graphics::Gdi::{
        EnumDisplayMonitors, GetMonitorInfoW, HDC, HMONITOR, MONITORINFO,
    };

    struct Acc {
        items: Vec<(bool, (i32, i32, i32, i32), (i32, i32, i32, i32))>,
    }

    unsafe extern "system" fn callback(
        hmon: HMONITOR,
        _hdc: HDC,
        _rect: *mut RECT,
        data: LPARAM,
    ) -> BOOL {
        let acc = &mut *(data as *mut Acc);
        let mut info = MONITORINFO {
            cbSize: std::mem::size_of::<MONITORINFO>() as u32,
            rcMonitor: RECT {
                left: 0,
                top: 0,
                right: 0,
                bottom: 0,
            },
            rcWork: RECT {
                left: 0,
                top: 0,
                right: 0,
                bottom: 0,
            },
            dwFlags: 0,
        };
        if GetMonitorInfoW(hmon, &mut info) != 0 {
            let mon = (
                info.rcMonitor.left,
                info.rcMonitor.top,
                info.rcMonitor.right,
                info.rcMonitor.bottom,
            );
            let work = (
                info.rcWork.left,
                info.rcWork.top,
                info.rcWork.right,
                info.rcWork.bottom,
            );
            acc.items.push(((info.dwFlags & 1) != 0, mon, work));
        }
        1
    }

    let mut acc = Acc { items: Vec::new() };
    unsafe {
        EnumDisplayMonitors(
            std::ptr::null_mut(),
            std::ptr::null(),
            Some(callback),
            &mut acc as *mut Acc as LPARAM,
        );
    }
    acc.items
        .sort_by_key(|&(primary, mon, _)| (!primary, mon.1, mon.0));
    let mut areas: Vec<MonitorArea> = acc
        .items
        .into_iter()
        .enumerate()
        .map(|(index, (primary, rect, work))| MonitorArea {
            index,
            rect,
            work,
            primary,
        })
        .collect();
    if areas.is_empty() {
        areas.push(MonitorArea {
            index: 0,
            rect: (0, 0, 1920, 1080),
            work: (0, 0, 1920, 1040),
            primary: true,
        });
    }
    areas
}

#[cfg(windows)]
fn enumerate_windows(ignored: &HashSet<isize>, monitors: &[MonitorArea]) -> Vec<TrackedWindow> {
    use windows_sys::Win32::Foundation::{BOOL, HWND, LPARAM};
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        EnumWindows, GetWindowLongW, IsIconic, IsWindowVisible, GWL_EXSTYLE, WS_EX_TOOLWINDOW,
    };

    unsafe extern "system" fn callback(hwnd: HWND, data: LPARAM) -> BOOL {
        let handles = &mut *(data as *mut Vec<isize>);
        handles.push(hwnd as isize);
        1
    }

    let mut handles: Vec<isize> = Vec::with_capacity(64);
    unsafe {
        EnumWindows(Some(callback), &mut handles as *mut Vec<isize> as LPARAM);
    }
    let mut windows = Vec::new();
    for (z, hwnd) in handles.into_iter().enumerate() {
        if ignored.contains(&hwnd) {
            continue;
        }
        unsafe {
            if IsWindowVisible(hwnd as _) == 0 || IsIconic(hwnd as _) != 0 {
                continue;
            }
            let ex = GetWindowLongW(hwnd as _, GWL_EXSTYLE) as u32;
            if (ex & WS_EX_TOOLWINDOW) != 0 {
                continue;
            }
        }
        let cls = get_class_name(hwnd);
        if SHELL_CLASSES.contains(&cls.as_str()) || cls == OVERLAY_CLASS_NAME {
            continue;
        }
        if is_cloaked(hwnd) {
            continue;
        }
        let Some(rect) = extended_frame_bounds(hwnd) else {
            continue;
        };
        if !monitors.is_empty() && !intersects_any(rect, monitors) {
            continue;
        }
        windows.push(TrackedWindow {
            hwnd,
            rect,
            z,
            class_name: cls,
        });
    }
    windows
}
