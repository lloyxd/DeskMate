//! Per-pixel alpha Win32 layered overlay window with zero-upload fast path and input tracking.

use std::cell::RefCell;
use std::collections::{HashMap, VecDeque};
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Instant;

use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
use windows_sys::Win32::Graphics::Gdi::{
    CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC, SelectObject,
    BITMAPINFO, BITMAPINFOHEADER, BI_RGB, BLENDFUNCTION, DIB_RGB_COLORS, HBITMAP, HDC, HGDIOBJ,
};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::HiDpi::{
    SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
};
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{ReleaseCapture, SetCapture};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DestroyWindow, DispatchMessageW, GetCursorPos, LoadCursorW,
    MsgWaitForMultipleObjects, PeekMessageW, RegisterClassW, RegisterWindowMessageW, SetCursor,
    SetWindowPos, ShowWindow, TranslateMessage, UpdateLayeredWindow, CS_HREDRAW, CS_VREDRAW,
    HWND_NOTOPMOST, HWND_TOPMOST, IDC_ARROW, MA_NOACTIVATE, MSG, PM_REMOVE, QS_ALLINPUT,
    SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SW_HIDE, SW_SHOWNA, ULW_ALPHA,
    WM_CAPTURECHANGED, WM_CONTEXTMENU, WM_DESTROY, WM_ERASEBKGND, WM_LBUTTONDBLCLK,
    WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEACTIVATE, WM_MOUSEMOVE, WM_QUIT, WM_RBUTTONUP,
    WM_SETCURSOR, WM_USER, WNDCLASSW, WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST, WS_POPUP,
};

pub const CLASS_NAME: &str = "LinkClickOverlay";
pub const TRAY_MESSAGE: u32 = WM_USER + 20;
const DRAG_PIXELS: f64 = 4.0;
const CLICK_SECONDS: f64 = 0.180;
const PET_COOLDOWN: f64 = 2.5;
const AC_SRC_OVER: u8 = 0;
const AC_SRC_ALPHA: u8 = 1;

static DPI_READY: AtomicBool = AtomicBool::new(false);
static CLASS_REGISTERED: AtomicBool = AtomicBool::new(false);

#[derive(Clone, Debug)]
pub enum OverlayEvent {
    GrabBegin { actor_id: usize, x: i32, y: i32 },
    GrabMove { actor_id: usize, x: i32, y: i32, vx: f64, vy: f64 },
    GrabEnd { actor_id: usize, vx: f64, vy: f64 },
    Click { actor_id: usize },
    Pet { actor_id: usize },
    ContextMenu { x: i32, y: i32 },
    TrayMenu { x: i32, y: i32 },
    TrayClick,
    TaskbarCreated,
}

struct InputState {
    actor_id: usize,
    suspend_input: bool,
    grab_ox: f64,
    grab_oy: f64,
    pressed: bool,
    dragging: bool,
    grab_sent: bool,
    ending: bool,
    press_x: f64,
    press_y: f64,
    press_t: Instant,
    samples: VecDeque<(Instant, f64, f64)>,
    hover: VecDeque<(Instant, f64)>,
    last_pet: Option<Instant>,
}

thread_local! {
    static INPUT_STATES: RefCell<HashMap<isize, InputState>> = RefCell::new(HashMap::new());
    static EVENTS: RefCell<Vec<OverlayEvent>> = RefCell::new(Vec::new());
    static TASKBAR_CREATED_MSG: RefCell<u32> = const { RefCell::new(0) };
}

pub fn to_wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

pub fn enable_per_monitor_dpi() {
    if DPI_READY.swap(true, Ordering::SeqCst) {
        return;
    }
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    }
}

pub fn drain_events() -> Vec<OverlayEvent> {
    EVENTS.with(|q| std::mem::take(&mut *q.borrow_mut()))
}

pub fn cursor_pos() -> Option<(i32, i32)> {
    let mut pt = POINT { x: 0, y: 0 };
    unsafe {
        if GetCursorPos(&mut pt) != 0 {
            Some((pt.x, pt.y))
        } else {
            None
        }
    }
}

pub fn pump_messages() -> bool {
    unsafe {
        let mut msg: MSG = std::mem::zeroed();
        while PeekMessageW(&mut msg, null_mut(), 0, 0, PM_REMOVE) != 0 {
            if msg.message == WM_QUIT {
                return false;
            }
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
    true
}

pub fn wait_for_input(timeout_s: f64) {
    let ms = (timeout_s.max(0.0) * 1000.0) as u32;
    if ms == 0 {
        return;
    }
    unsafe {
        MsgWaitForMultipleObjects(0, null(), 0, ms, QS_ALLINPUT);
    }
}

struct Dib {
    hdc_screen: HDC,
    hdc: HDC,
    hbmp: HBITMAP,
    old: HGDIOBJ,
    bits: *mut u8,
    size: (i32, i32),
}

impl Dib {
    fn new() -> Self {
        Self {
            hdc_screen: null_mut(),
            hdc: null_mut(),
            hbmp: null_mut(),
            old: null_mut(),
            bits: null_mut(),
            size: (0, 0),
        }
    }

    fn ensure(&mut self, width: i32, height: i32) {
        unsafe {
            if self.hdc.is_null() {
                self.hdc_screen = GetDC(null_mut());
                self.hdc = CreateCompatibleDC(self.hdc_screen);
            }
            if self.size == (width, height) && !self.bits.is_null() {
                return;
            }
            if !self.hbmp.is_null() && !self.old.is_null() {
                SelectObject(self.hdc, self.old);
                DeleteObject(self.hbmp as HGDIOBJ);
                self.hbmp = null_mut();
                self.old = null_mut();
                self.bits = null_mut();
            }
            let bmi = BITMAPINFO {
                bmiHeader: BITMAPINFOHEADER {
                    biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                    biWidth: width,
                    biHeight: -height,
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
            let hbmp = CreateDIBSection(
                self.hdc_screen,
                &bmi,
                DIB_RGB_COLORS,
                &mut bits,
                null_mut(),
                0,
            );
            if !hbmp.is_null() && !bits.is_null() {
                self.hbmp = hbmp;
                self.bits = bits as *mut u8;
                self.old = SelectObject(self.hdc, hbmp as HGDIOBJ);
                self.size = (width, height);
            }
        }
    }

    fn blit(&mut self, bgra: &[u8]) {
        if !self.bits.is_null() {
            unsafe {
                std::ptr::copy_nonoverlapping(bgra.as_ptr(), self.bits, bgra.len());
            }
        }
    }

    fn free(&mut self) {
        unsafe {
            if !self.hdc.is_null() && !self.old.is_null() {
                SelectObject(self.hdc, self.old);
                self.old = null_mut();
            }
            if !self.hbmp.is_null() {
                DeleteObject(self.hbmp as HGDIOBJ);
                self.hbmp = null_mut();
            }
            self.bits = null_mut();
            self.size = (0, 0);
            if !self.hdc.is_null() {
                DeleteDC(self.hdc);
                self.hdc = null_mut();
            }
            if !self.hdc_screen.is_null() {
                ReleaseDC(null_mut(), self.hdc_screen);
                self.hdc_screen = null_mut();
            }
        }
    }
}

impl Drop for Dib {
    fn drop(&mut self) {
        self.free();
    }
}

pub struct Overlay {
    pub hwnd: isize,
    pub visible: bool,
    pub always_on_top: bool,
    dib: Dib,
    x: i32,
    y: i32,
    last_blob: Option<Arc<Vec<u8>>>,
    last_size: (i32, i32),
}

impl Overlay {
    pub fn create(
        actor_id: usize,
        x: i32,
        y: i32,
        width: i32,
        height: i32,
        always_on_top: bool,
    ) -> Result<Self, String> {
        enable_per_monitor_dpi();
        ensure_class();
        let class_w = to_wide(CLASS_NAME);
        let title_w = to_wide("LinkClick");
        let mut ex = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
        if always_on_top {
            ex |= WS_EX_TOPMOST;
        }
        let hwnd = unsafe {
            let hinst = GetModuleHandleW(null());
            CreateWindowExW(
                ex,
                class_w.as_ptr(),
                title_w.as_ptr(),
                WS_POPUP,
                x,
                y,
                width.max(1),
                height.max(1),
                null_mut(),
                null_mut(),
                hinst,
                null(),
            )
        };
        if hwnd.is_null() {
            return Err("CreateWindowExW failed".into());
        }
        let hwnd_i = hwnd as isize;
        INPUT_STATES.with(|m| {
            m.borrow_mut().insert(
                hwnd_i,
                InputState {
                    actor_id,
                    suspend_input: false,
                    grab_ox: 0.0,
                    grab_oy: 0.0,
                    pressed: false,
                    dragging: false,
                    grab_sent: false,
                    ending: false,
                    press_x: 0.0,
                    press_y: 0.0,
                    press_t: Instant::now(),
                    samples: VecDeque::with_capacity(12),
                    hover: VecDeque::with_capacity(24),
                    last_pet: None,
                },
            );
        });
        unsafe {
            ShowWindow(hwnd, SW_SHOWNA);
        }
        Ok(Self {
            hwnd: hwnd_i,
            visible: true,
            always_on_top,
            dib: Dib::new(),
            x,
            y,
            last_blob: None,
            last_size: (0, 0),
        })
    }

    pub fn set_grab_offset(&self, ox: f64, oy: f64) {
        INPUT_STATES.with(|m| {
            if let Some(st) = m.borrow_mut().get_mut(&self.hwnd) {
                st.grab_ox = ox;
                st.grab_oy = oy;
            }
        });
    }

    pub fn set_suspend_input(&self, suspend: bool) {
        INPUT_STATES.with(|m| {
            if let Some(st) = m.borrow_mut().get_mut(&self.hwnd) {
                st.suspend_input = suspend;
            }
        });
    }

    pub fn poll_hold(&self) {
        let drag_pos = INPUT_STATES.with(|m| {
            let mut map = m.borrow_mut();
            let st = map.get_mut(&self.hwnd)?;
            if st.suspend_input || !st.pressed || st.dragging {
                return None;
            }
            if st.press_t.elapsed().as_secs_f64() >= CLICK_SECONDS {
                let (cx, cy) = cursor_pos()?;
                return Some(begin_drag_state(st, cx, cy));
            }
            None
        });
        if let Some((nx, ny)) = drag_pos {
            move_hwnd(self.hwnd, nx, ny);
        }
    }

    pub fn present(&mut self, bgra: &Arc<Vec<u8>>, width: u32, height: u32, x: i32, y: i32) {
        let w = width as i32;
        let h = height as i32;
        if w <= 0 || h <= 0 || bgra.len() != (w * h * 4) as usize {
            return;
        }
        if !self.visible || self.hwnd == 0 {
            self.x = x;
            self.y = y;
            self.last_blob = None;
            return;
        }
        // Zero-upload fast path: same Arc pixels -> SetWindowPos only (or 0 syscalls if stationary)
        if let Some(prev) = &self.last_blob {
            if Arc::ptr_eq(prev, bgra) && self.last_size == (w, h) {
                if x != self.x || y != self.y {
                    self.move_to(x, y);
                }
                return;
            }
        }
        self.x = x;
        self.y = y;
        self.last_blob = Some(Arc::clone(bgra));
        self.last_size = (w, h);
        self.dib.ensure(w, h);
        self.dib.blit(bgra);
        let dst = POINT { x, y };
        let sz = SIZE { cx: w, cy: h };
        let src = POINT { x: 0, y: 0 };
        let blend = BLENDFUNCTION {
            BlendOp: AC_SRC_OVER,
            BlendFlags: 0,
            SourceConstantAlpha: 255,
            AlphaFormat: AC_SRC_ALPHA,
        };
        unsafe {
            UpdateLayeredWindow(
                self.hwnd as HWND,
                null_mut(),
                &dst,
                &sz,
                self.dib.hdc,
                &src,
                0,
                &blend,
                ULW_ALPHA,
            );
        }
    }

    pub fn move_to(&mut self, x: i32, y: i32) {
        self.x = x;
        self.y = y;
        if self.hwnd == 0 || !self.visible {
            return;
        }
        unsafe {
            SetWindowPos(
                self.hwnd as HWND,
                null_mut(),
                x,
                y,
                0,
                0,
                SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER,
            );
        }
    }

    pub fn set_always_on_top(&mut self, enabled: bool) {
        self.always_on_top = enabled;
        if self.hwnd == 0 {
            return;
        }
        let insert = if enabled {
            HWND_TOPMOST
        } else {
            HWND_NOTOPMOST
        };
        unsafe {
            SetWindowPos(
                self.hwnd as HWND,
                insert,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            );
        }
    }

    pub fn hide(&mut self) {
        self.visible = false;
        self.last_blob = None;
        if self.hwnd != 0 {
            unsafe {
                ShowWindow(self.hwnd as HWND, SW_HIDE);
            }
        }
    }

    pub fn show(&mut self) {
        self.visible = true;
        self.last_blob = None;
        if self.hwnd != 0 {
            unsafe {
                ShowWindow(self.hwnd as HWND, SW_SHOWNA);
            }
        }
    }

    pub fn destroy(&mut self) {
        self.dib.free();
        let h = self.hwnd;
        self.hwnd = 0;
        if h != 0 {
            INPUT_STATES.with(|m| {
                m.borrow_mut().remove(&h);
            });
            unsafe {
                DestroyWindow(h as HWND);
            }
        }
    }
}

impl Drop for Overlay {
    fn drop(&mut self) {
        self.destroy();
    }
}

fn ensure_class() {
    if CLASS_REGISTERED.swap(true, Ordering::SeqCst) {
        return;
    }
    let tc_name = to_wide("TaskbarCreated");
    let tc_msg = unsafe { RegisterWindowMessageW(tc_name.as_ptr()) };
    TASKBAR_CREATED_MSG.with(|m| *m.borrow_mut() = tc_msg);

    let class_w = to_wide(CLASS_NAME);
    unsafe {
        let hinst = GetModuleHandleW(null());
        let wc = WNDCLASSW {
            style: CS_HREDRAW | CS_VREDRAW,
            lpfnWndProc: Some(wndproc),
            cbClsExtra: 0,
            cbWndExtra: 0,
            hInstance: hinst,
            hIcon: null_mut(),
            hCursor: LoadCursorW(null_mut(), IDC_ARROW),
            hbrBackground: null_mut(),
            lpszMenuName: null(),
            lpszClassName: class_w.as_ptr(),
        };
        RegisterClassW(&wc);
    }
}

fn push_event(ev: OverlayEvent) {
    EVENTS.with(|q| q.borrow_mut().push(ev));
}

fn push_sample(st: &mut InputState, x: f64, y: f64) {
    let now = Instant::now();
    st.samples.push_back((now, x, y));
    while st.samples.len() > 12 {
        st.samples.pop_front();
    }
    while let Some(&(t, _, _)) = st.samples.front() {
        if now.duration_since(t).as_secs_f64() > 0.18 {
            st.samples.pop_front();
        } else {
            break;
        }
    }
}

fn compute_velocity(st: &InputState) -> (f64, f64) {
    if st.samples.len() < 2 {
        return (0.0, 0.0);
    }
    let (t1, x1, y1) = *st.samples.back().unwrap();
    let mut best = *st.samples.front().unwrap();
    for &(t, x, y) in &st.samples {
        if t1.duration_since(t).as_secs_f64() <= 0.09 {
            best = (t, x, y);
            break;
        }
    }
    let dt = t1.duration_since(best.0).as_secs_f64().max(0.001);
    ((x1 - best.1) / dt, (y1 - best.2) / dt)
}

fn move_hwnd(hwnd: isize, nx: i32, ny: i32) {
    unsafe {
        SetWindowPos(
            hwnd as HWND,
            null_mut(),
            nx,
            ny,
            0,
            0,
            SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER,
        );
    }
}

fn begin_drag_state(st: &mut InputState, x: i32, y: i32) -> (i32, i32) {
    st.dragging = true;
    if !st.grab_sent {
        st.grab_sent = true;
        push_event(OverlayEvent::GrabBegin {
            actor_id: st.actor_id,
            x,
            y,
        });
    }
    drag_to_state(st, x, y)
}

fn drag_to_state(st: &mut InputState, x: i32, y: i32) -> (i32, i32) {
    push_sample(st, x as f64, y as f64);
    let (vx, vy) = compute_velocity(st);
    let nx = ((x as f64) - st.grab_ox).round() as i32;
    let ny = ((y as f64) - st.grab_oy).round() as i32;
    push_event(OverlayEvent::GrabMove {
        actor_id: st.actor_id,
        x,
        y,
        vx,
        vy,
    });
    (nx, ny)
}

fn note_hover(st: &mut InputState, x: f64) {
    let now = Instant::now();
    st.hover.push_back((now, x));
    while st.hover.len() > 24 {
        st.hover.pop_front();
    }
    while let Some(&(t, _)) = st.hover.front() {
        if now.duration_since(t).as_secs_f64() > 1.15 {
            st.hover.pop_front();
        } else {
            break;
        }
    }
    if let Some(last) = st.last_pet {
        if now.duration_since(last).as_secs_f64() < PET_COOLDOWN {
            return;
        }
    }
    if st.hover.len() < 4 {
        return;
    }
    let mut flips = 0;
    let mut last_sign = 0i32;
    let mut extreme = st.hover[0].1;
    let mut prev = st.hover[0].1;
    for &(_, sample) in st.hover.iter().skip(1) {
        let delta = sample - prev;
        prev = sample;
        if delta.abs() < 4.0 {
            continue;
        }
        let sign = if delta > 0.0 { 1 } else { -1 };
        if last_sign != 0 && sign != last_sign && (sample - extreme).abs() >= 12.0 {
            flips += 1;
            extreme = sample;
        }
        last_sign = sign;
    }
    if flips >= 3 {
        st.last_pet = Some(now);
        st.hover.clear();
        push_event(OverlayEvent::Pet {
            actor_id: st.actor_id,
        });
    }
}

unsafe extern "system" fn wndproc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    let tc_msg = TASKBAR_CREATED_MSG.with(|m| *m.borrow());
    if tc_msg != 0 && msg == tc_msg {
        push_event(OverlayEvent::TaskbarCreated);
        return 0;
    }
    if msg == TRAY_MESSAGE {
        let code = (lparam as u32) & 0xFFFF;
        if code == WM_RBUTTONUP || code == WM_CONTEXTMENU {
            if let Some((cx, cy)) = cursor_pos() {
                push_event(OverlayEvent::TrayMenu { x: cx, y: cy });
            }
        } else if code == WM_LBUTTONUP || code == WM_LBUTTONDBLCLK {
            push_event(OverlayEvent::TrayClick);
        }
        return 0;
    }
    if msg == WM_ERASEBKGND {
        return 1;
    }
    if msg == WM_MOUSEACTIVATE {
        return MA_NOACTIVATE as LRESULT;
    }
    if msg == WM_SETCURSOR {
        SetCursor(LoadCursorW(null_mut(), IDC_ARROW));
        return 1;
    }
    if msg == WM_DESTROY {
        return 0;
    }

    if !matches!(
        msg,
        WM_LBUTTONDOWN
            | WM_LBUTTONDBLCLK
            | WM_MOUSEMOVE
            | WM_LBUTTONUP
            | WM_CAPTURECHANGED
            | WM_RBUTTONUP
    ) {
        return DefWindowProcW(hwnd, msg, wparam, lparam);
    }

    enum PostAction {
        None,
        Capture,
        ReleaseCapture,
        MoveTo(i32, i32),
    }

    let hwnd_i = hwnd as isize;
    let (handled, post_action) = INPUT_STATES.with(|m| {
        let mut map = m.borrow_mut();
        let Some(st) = map.get_mut(&hwnd_i) else {
            return (false, PostAction::None);
        };
        if st.suspend_input
            && matches!(
                msg,
                WM_LBUTTONDOWN | WM_LBUTTONDBLCLK | WM_LBUTTONUP | WM_MOUSEMOVE | WM_RBUTTONUP
            )
        {
            return (true, PostAction::None);
        }
        match msg {
            WM_LBUTTONDOWN | WM_LBUTTONDBLCLK => {
                if let Some((cx, cy)) = cursor_pos() {
                    st.pressed = true;
                    st.dragging = false;
                    st.grab_sent = false;
                    st.press_x = cx as f64;
                    st.press_y = cy as f64;
                    st.press_t = Instant::now();
                    st.samples.clear();
                    push_sample(st, cx as f64, cy as f64);
                    return (true, PostAction::Capture);
                }
                (true, PostAction::None)
            }
            WM_MOUSEMOVE => {
                if let Some((cx, cy)) = cursor_pos() {
                    if st.pressed {
                        push_sample(st, cx as f64, cy as f64);
                        let dist = (cx as f64 - st.press_x).hypot(cy as f64 - st.press_y);
                        let elapsed = st.press_t.elapsed().as_secs_f64();
                        if !st.dragging && (dist > DRAG_PIXELS || elapsed >= CLICK_SECONDS) {
                            let (nx, ny) = begin_drag_state(st, cx, cy);
                            return (true, PostAction::MoveTo(nx, ny));
                        } else if st.dragging {
                            let (nx, ny) = drag_to_state(st, cx, cy);
                            return (true, PostAction::MoveTo(nx, ny));
                        }
                    } else {
                        note_hover(st, cx as f64);
                    }
                }
                (true, PostAction::None)
            }
            WM_LBUTTONUP => {
                if st.pressed || st.grab_sent {
                    let (cx, cy) = cursor_pos().unwrap_or((st.press_x as i32, st.press_y as i32));
                    push_sample(st, cx as f64, cy as f64);
                    let dist = (cx as f64 - st.press_x).hypot(cy as f64 - st.press_y);
                    let elapsed = st.press_t.elapsed().as_secs_f64();
                    let was_drag =
                        st.dragging || st.grab_sent || dist > DRAG_PIXELS || elapsed >= CLICK_SECONDS;
                    st.pressed = false;
                    st.dragging = false;
                    st.ending = true;
                    if was_drag {
                        if !st.grab_sent {
                            push_event(OverlayEvent::GrabBegin {
                                actor_id: st.actor_id,
                                x: cx,
                                y: cy,
                            });
                        }
                        let (vx, vy) = compute_velocity(st);
                        st.grab_sent = false;
                        push_event(OverlayEvent::GrabEnd {
                            actor_id: st.actor_id,
                            vx,
                            vy,
                        });
                    } else {
                        st.grab_sent = false;
                        push_event(OverlayEvent::Click {
                            actor_id: st.actor_id,
                        });
                    }
                    return (true, PostAction::ReleaseCapture);
                }
                (true, PostAction::None)
            }
            WM_CAPTURECHANGED => {
                if !st.ending && (st.pressed || st.grab_sent) {
                    let was_drag = st.grab_sent || st.dragging;
                    st.pressed = false;
                    st.dragging = false;
                    if was_drag {
                        let (vx, vy) = compute_velocity(st);
                        st.grab_sent = false;
                        push_event(OverlayEvent::GrabEnd {
                            actor_id: st.actor_id,
                            vx,
                            vy,
                        });
                    } else {
                        st.grab_sent = false;
                        push_event(OverlayEvent::Click {
                            actor_id: st.actor_id,
                        });
                    }
                }
                (true, PostAction::None)
            }
            WM_RBUTTONUP => {
                if let Some((cx, cy)) = cursor_pos() {
                    push_event(OverlayEvent::ContextMenu { x: cx, y: cy });
                }
                (true, PostAction::None)
            }
            _ => (false, PostAction::None),
        }
    });

    // Execute Win32 calls AFTER releasing the INPUT_STATES borrow so synchronous
    // re-entrant messages (WM_CAPTURECHANGED, WM_WINDOWPOSCHANGED) never panic!
    match post_action {
        PostAction::None => {}
        PostAction::Capture => {
            SetCapture(hwnd);
        }
        PostAction::ReleaseCapture => {
            ReleaseCapture();
            INPUT_STATES.with(|m| {
                if let Some(st) = m.borrow_mut().get_mut(&hwnd_i) {
                    st.ending = false;
                }
            });
        }
        PostAction::MoveTo(nx, ny) => {
            move_hwnd(hwnd_i, nx, ny);
        }
    }

    if handled {
        0
    } else {
        DefWindowProcW(hwnd, msg, wparam, lparam)
    }
}
