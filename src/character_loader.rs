//! Character pack discovery, JSON manifest parsing, lazy PNG decoding, and LRU BGRA frame caching.

use serde_json::Value;
use std::collections::{HashMap, HashSet, VecDeque};
use std::fs::{self, File};
use std::io::BufReader;
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;

pub const CORE_NAMES: &[&str] = &[
    "idle", "walk", "sit", "grab", "fall", "land", "peek", "react", "sleep",
];

/// Max decoded custom states kept hot per character (core idle/walk stay pinned).
const MAX_DECODED_CUSTOM_STATES: usize = 8;

#[derive(Clone, Debug)]
pub struct Anchors {
    pub foot_y: f64,
    pub sit_y: f64,
    pub grab_point: (f64, f64),
    pub peek_edge_x: f64,
    pub body_half_width: Option<f64>,
    pub body_height: Option<f64>,
}

#[derive(Clone, Debug)]
pub enum HoldSeconds {
    Fixed(f64),
    Range(f64, f64),
}

#[derive(Clone, Debug)]
pub struct AnimStateSpec {
    pub name: String,
    pub sprite_path: PathBuf,
    pub frames: usize,
    pub fps: f64,
    pub loop_anim: bool,
    pub directional: bool,
    pub time_scale: f64,
    pub ping_pong: bool,
    pub crossfade: Option<f64>,
    pub chain_next: Option<String>,
    pub hold_seconds: Option<HoldSeconds>,
    pub velocity_scale: Option<f64>,
    pub layer_weights: HashMap<String, f64>,
}

#[derive(Clone, Debug)]
pub struct DecodedFrames {
    pub bgra_right: Vec<Arc<Vec<u8>>>,
    pub bgra_left: Vec<Arc<Vec<u8>>>,
}

#[derive(Clone, Debug, Default)]
pub struct AnimationConfig {
    pub preset: String,
    pub crossfade_duration: f64,
    pub walk_speed: Option<f64>,
    pub gravity_scale: f64,
    pub layers: HashMap<String, f64>,
    pub state_overrides: HashMap<String, Value>,
}

#[derive(Clone, Debug)]
pub struct CompanionSpec {
    pub id: String,
    pub scale_ratio: f64,
    pub follow_distance: f64,
    pub follow_speed_ratio: f64,
    pub y_offset: f64,
    pub behavior_mode: String, // "follow" | "independent"
    pub spawn_spread: f64,
}

#[derive(Clone, Debug, Default)]
pub struct ChoreographyConfig {
    pub personality: String,
    pub curiosity_radius: f64,
    pub curiosity_chance: f64,
    pub approach_cursor: bool,
    pub shy_cursor: bool,
    pub window_leap_chance: f64,
    pub peer_notice_chance: f64,
    pub peer_state: Option<String>,
    pub curious_states: Vec<String>,
    pub play_states: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct AppTrigger {
    pub process: String,
    pub title_contains: String,
    pub state: String,
}

pub struct Character {
    pub id: String,
    pub name: String,
    pub description: String,
    pub frame_size: (u32, u32),
    pub pixel_size: (u32, u32),
    pub scale: f64,
    pub default_scale: f64,
    pub facing_default: String,
    pub anchors: Anchors,
    pub states: HashMap<String, AnimStateSpec>,
    pub idle_weights: HashMap<String, f64>,
    pub app_triggers: Vec<AppTrigger>,
    pub animation: AnimationConfig,
    pub companions: Vec<CompanionSpec>,
    pub choreography: ChoreographyConfig,
    pub walk_speed: Option<f64>,
    pub gravity_scale: f64,
    decoded: HashMap<String, DecodedFrames>,
    lru_custom: VecDeque<String>,
}

impl Character {
    pub fn bgra_frame(&mut self, state: &str, index: usize, facing: &str) -> Option<Arc<Vec<u8>>> {
        let key = if self.states.contains_key(state) {
            state.to_string()
        } else if self.states.contains_key("idle") {
            "idle".to_string()
        } else {
            return None;
        };
        self.ensure_decoded(&key);
        let decoded = self.decoded.get(&key)?;
        let list = if facing == "left" {
            &decoded.bgra_left
        } else {
            &decoded.bgra_right
        };
        if list.is_empty() {
            return None;
        }
        Some(Arc::clone(&list[index % list.len()]))
    }

    pub fn icon_bgra_32(&mut self) -> Vec<u8> {
        let Some(frame) = self.bgra_frame("idle", 0, "right") else {
            return vec![0; 32 * 32 * 4];
        };
        let (w, h) = self.pixel_size;
        resize_bgra(&frame, w, h, 32, 32)
    }

    pub fn match_app_trigger(&self, process_name: &str, window_title: &str) -> Option<String> {
        let process = process_name.trim();
        let proc_file = Path::new(process)
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or(process)
            .to_lowercase();
        let proc_lower = process.to_lowercase();
        let title_lower = window_title.to_lowercase();
        for trig in &self.app_triggers {
            if !self.states.contains_key(&trig.state) {
                continue;
            }
            if trig.process.is_empty() && trig.title_contains.is_empty() {
                continue;
            }
            if !trig.process.is_empty() && trig.process != proc_file && trig.process != proc_lower {
                continue;
            }
            if !trig.title_contains.is_empty() && !title_lower.contains(&trig.title_contains) {
                continue;
            }
            return Some(trig.state.clone());
        }
        None
    }

    fn ensure_decoded(&mut self, state_name: &str) {
        if self.decoded.contains_key(state_name) {
            if state_name != "idle" && state_name != "walk" {
                self.touch_lru(state_name);
            }
            return;
        }
        let Some(spec) = self.states.get(state_name).cloned() else {
            return;
        };
        if let Ok(frames) = decode_state_frames(&spec, self.frame_size, self.pixel_size) {
            self.decoded.insert(state_name.to_string(), frames);
            if state_name != "idle" && state_name != "walk" {
                self.touch_lru(state_name);
                while self.lru_custom.len() > MAX_DECODED_CUSTOM_STATES {
                    if let Some(evicted) = self.lru_custom.pop_front() {
                        self.decoded.remove(&evicted);
                    }
                }
            }
        }
    }

    fn touch_lru(&mut self, state_name: &str) {
        if let Some(pos) = self.lru_custom.iter().position(|s| s == state_name) {
            self.lru_custom.remove(pos);
        }
        self.lru_custom.push_back(state_name.to_string());
    }
}

pub struct CharacterLibrary {
    pub root: PathBuf,
}

impl CharacterLibrary {
    pub fn new(root: PathBuf) -> Self {
        Self { root }
    }

    pub fn catalog(&self) -> Vec<(String, String)> {
        let mut items = Vec::new();
        let Ok(entries) = fs::read_dir(&self.root) else {
            return items;
        };
        for entry in entries.flatten() {
            let folder = entry.path();
            if !folder.is_dir() {
                continue;
            }
            let manifest = folder.join("character.json");
            if !manifest.is_file() {
                continue;
            }
            if let Ok(data) = read_json(&manifest) {
                if validate_pack(&folder, &data).is_ok() {
                    let folder_name = folder
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("unknown")
                        .to_string();
                    let id = data
                        .get("id")
                        .and_then(|v| v.as_str())
                        .filter(|s| !s.is_empty())
                        .unwrap_or(&folder_name)
                        .to_string();
                    let name = data
                        .get("name")
                        .and_then(|v| v.as_str())
                        .filter(|s| !s.is_empty())
                        .unwrap_or(&id)
                        .to_string();
                    items.push((id, name));
                }
            }
        }
        items.sort_by(|a, b| a.1.to_lowercase().cmp(&b.1.to_lowercase()));
        items
    }

    pub fn load(&self, character_id: &str, scale: f64) -> Result<Character, String> {
        let (folder, data) = self.find(character_id)?;
        build_character(&folder, &data, scale)
    }

    fn find(&self, character_id: &str) -> Result<(PathBuf, Value), String> {
        if !self.root.is_dir() {
            return Err(format!("no characters directory at {}", self.root.display()));
        }
        let mut folders: Vec<PathBuf> = fs::read_dir(&self.root)
            .map_err(|e| e.to_string())?
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.is_dir())
            .collect();
        folders.sort();
        for folder in folders {
            let manifest = folder.join("character.json");
            if !manifest.is_file() {
                continue;
            }
            let Ok(data) = read_json(&manifest) else {
                continue;
            };
            let folder_name = folder.file_name().and_then(|n| n.to_str()).unwrap_or("");
            let pack_id = data
                .get("id")
                .and_then(|v| v.as_str())
                .filter(|s| !s.is_empty())
                .unwrap_or(folder_name);
            if pack_id == character_id || folder_name == character_id {
                return Ok((folder, data));
            }
        }
        Err(format!(
            "character {:?} not found in {}",
            character_id,
            self.root.display()
        ))
    }
}

fn read_json(path: &Path) -> Result<Value, String> {
    let raw = fs::read_to_string(path).map_err(|e| e.to_string())?;
    let trimmed = raw.trim_start_matches('\u{feff}');
    serde_json::from_str::<Value>(trimmed).map_err(|e| format!("{}: {e}", path.display()))
}

fn safe_sprite(folder: &Path, relative: &str) -> Result<PathBuf, String> {
    if relative.is_empty() {
        return Err("sprite path is empty".into());
    }
    let rel = Path::new(relative);
    if rel.is_absolute()
        || rel
            .components()
            .any(|c| matches!(c, Component::ParentDir))
    {
        return Err(format!("sprite path escapes character folder: {relative}"));
    }
    let joined = folder.join(rel);
    if !joined.is_file() {
        return Err(format!("missing sprite {relative}"));
    }
    Ok(joined)
}

fn parse_frame_size(data: &Value) -> Result<(u32, u32), String> {
    let arr = data
        .get("frame_size")
        .and_then(|v| v.as_array())
        .ok_or("frame_size must be [width, height]")?;
    if arr.len() < 2 {
        return Err("frame_size must have 2 elements".into());
    }
    let w = arr[0].as_u64().ok_or("invalid frame width")? as u32;
    let h = arr[1].as_u64().ok_or("invalid frame height")? as u32;
    if w == 0 || h == 0 {
        return Err("frame_size must be positive".into());
    }
    Ok((w, h))
}

fn parse_anchors(data: &Value) -> Result<Anchors, String> {
    let obj = data
        .get("anchors")
        .and_then(|v| v.as_object())
        .ok_or("anchors must be an object")?;
    let foot_y = obj
        .get("foot_y")
        .and_then(|v| v.as_f64())
        .ok_or("anchors.foot_y required")?;
    let sit_y = obj
        .get("sit_y")
        .and_then(|v| v.as_f64())
        .ok_or("anchors.sit_y required")?;
    let grab = obj
        .get("grab_point")
        .and_then(|v| v.as_array())
        .ok_or("anchors.grab_point required")?;
    if grab.len() < 2 {
        return Err("anchors.grab_point needs [x, y]".into());
    }
    let gx = grab[0].as_f64().ok_or("invalid grab_point[0]")?;
    let gy = grab[1].as_f64().ok_or("invalid grab_point[1]")?;
    let peek_edge_x = obj
        .get("peek_edge_x")
        .and_then(|v| v.as_f64())
        .ok_or("anchors.peek_edge_x required")?;
    let body_half_width = obj
        .get("body_half_width")
        .and_then(|v| v.as_f64())
        .filter(|v| v.is_finite() && *v > 0.0)
        .map(|v| v.max(4.0));
    let body_height = obj
        .get("body_height")
        .and_then(|v| v.as_f64())
        .filter(|v| v.is_finite() && *v > 0.0)
        .map(|v| v.max(8.0));
    Ok(Anchors {
        foot_y,
        sit_y,
        grab_point: (gx, gy),
        peek_edge_x,
        body_half_width,
        body_height,
    })
}

fn validate_pack(folder: &Path, data: &Value) -> Result<(), String> {
    let obj = data.as_object().ok_or("character.json must be an object")?;
    let states = obj
        .get("states")
        .and_then(|v| v.as_object())
        .ok_or("missing states")?;
    if !states.contains_key("idle") {
        return Err("states.idle is required".into());
    }
    let _ = parse_frame_size(data)?;
    let _ = parse_anchors(data)?;
    for (name, spec) in states {
        let sprite = spec
            .get("sprite")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("{name} is missing sprite"))?;
        safe_sprite(folder, sprite)?;
    }
    if let Some(custom) = obj
        .get("extensions")
        .and_then(|v| v.get("custom_states"))
        .and_then(|v| v.as_object())
    {
        for (name, spec) in custom {
            if CORE_NAMES.contains(&name.as_str()) {
                continue;
            }
            let sprite = spec
                .get("sprite")
                .and_then(|v| v.as_str())
                .ok_or_else(|| format!("custom state {name} is missing sprite"))?;
            safe_sprite(folder, sprite)?;
        }
    }
    Ok(())
}

fn parse_hold(val: Option<&Value>) -> Option<HoldSeconds> {
    let val = val?;
    if let Some(arr) = val.as_array() {
        if arr.len() >= 2 {
            let a = arr[0].as_f64()?;
            let b = arr[1].as_f64()?;
            let (lo, hi) = if a <= b { (a, b) } else { (b, a) };
            return Some(HoldSeconds::Range(lo.max(0.0), hi.max(0.0)));
        }
    }
    val.as_f64().map(|v| HoldSeconds::Fixed(v.max(0.0)))
}

fn parse_float_map(val: Option<&Value>) -> HashMap<String, f64> {
    let mut out = HashMap::new();
    if let Some(obj) = val.and_then(|v| v.as_object()) {
        for (k, v) in obj {
            if let Some(n) = v.as_f64() {
                if n.is_finite() {
                    out.insert(k.clone(), n);
                }
            }
        }
    }
    out
}

fn parse_state_spec(
    folder: &Path,
    name: &str,
    spec: &Value,
    frame_size: (u32, u32),
) -> Result<AnimStateSpec, String> {
    let obj = spec
        .as_object()
        .ok_or_else(|| format!("{name} is not an object"))?;
    let frames = obj
        .get("frames")
        .and_then(|v| v.as_u64())
        .ok_or_else(|| format!("{name} needs frames"))? as usize;
    let fps = obj
        .get("fps")
        .and_then(|v| v.as_f64())
        .ok_or_else(|| format!("{name} needs fps"))?;
    if frames == 0 || fps <= 0.0 {
        return Err(format!("{name} has invalid frames or fps"));
    }
    let sprite_rel = obj
        .get("sprite")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{name} missing sprite"))?;
    let sprite_path = safe_sprite(folder, sprite_rel)?;
    // Validate PNG header dimensions without decoding pixels
    let file = File::open(&sprite_path).map_err(|e| format!("{}: {e}", sprite_path.display()))?;
    let decoder = png::Decoder::new(BufReader::new(file));
    let reader = decoder
        .read_info()
        .map_err(|e| format!("{}: {e}", sprite_path.display()))?;
    let info = reader.info();
    let (fw, fh) = frame_size;
    let horiz = info.width >= fw * (frames as u32) && info.height >= fh;
    let vert = info.height >= fh * (frames as u32) && info.width >= fw;
    if !horiz && !vert {
        return Err(format!(
            "sprite {} is {}x{}, cannot hold {} frames of {}x{}",
            sprite_rel, info.width, info.height, frames, fw, fh
        ));
    }

    Ok(AnimStateSpec {
        name: name.to_string(),
        sprite_path,
        frames,
        fps,
        loop_anim: obj.get("loop").and_then(|v| v.as_bool()).unwrap_or(true),
        directional: obj
            .get("directional")
            .and_then(|v| v.as_bool())
            .unwrap_or(false),
        time_scale: obj
            .get("time_scale")
            .and_then(|v| v.as_f64())
            .filter(|v| v.is_finite() && *v != 0.0)
            .unwrap_or(1.0),
        ping_pong: obj
            .get("ping_pong")
            .and_then(|v| v.as_bool())
            .unwrap_or(false),
        crossfade: obj
            .get("crossfade")
            .and_then(|v| v.as_f64())
            .filter(|v| v.is_finite() && *v >= 0.0),
        chain_next: obj
            .get("chain_next")
            .and_then(|v| v.as_str())
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty()),
        hold_seconds: parse_hold(obj.get("hold_seconds")),
        velocity_scale: obj
            .get("velocity_scale")
            .and_then(|v| v.as_f64())
            .filter(|v| v.is_finite()),
        layer_weights: parse_float_map(obj.get("layer_weights")),
    })
}

fn build_character(folder: &Path, data: &Value, scale: f64) -> Result<Character, String> {
    validate_pack(folder, data)?;
    let frame_size = parse_frame_size(data)?;
    let pixel_size = (
        ((frame_size.0 as f64) * scale).round().max(1.0) as u32,
        ((frame_size.1 as f64) * scale).round().max(1.0) as u32,
    );
    let anchors = parse_anchors(data)?;

    let ext = data.get("extensions").and_then(|v| v.as_object());

    // Animation config
    let mut anim_cfg = AnimationConfig {
        preset: "default".to_string(),
        crossfade_duration: 0.22,
        walk_speed: None,
        gravity_scale: 1.0,
        layers: HashMap::new(),
        state_overrides: HashMap::new(),
    };
    if let Some(block) = ext.and_then(|e| e.get("animation")).and_then(|v| v.as_object()) {
        if let Some(p) = block.get("preset").and_then(|v| v.as_str()) {
            let p = p.trim();
            if !p.is_empty() {
                anim_cfg.preset = p.to_string();
            }
        }
        if let Some(cf) = block.get("crossfade_duration").and_then(|v| v.as_f64()) {
            if cf.is_finite() && cf >= 0.0 {
                anim_cfg.crossfade_duration = cf;
            }
        }
        if let Some(ws) = block.get("walk_speed").and_then(|v| v.as_f64()) {
            if ws.is_finite() && ws > 0.0 {
                anim_cfg.walk_speed = Some(ws);
            }
        }
        if let Some(gs) = block.get("gravity_scale").and_then(|v| v.as_f64()) {
            if gs.is_finite() && gs > 0.0 {
                anim_cfg.gravity_scale = gs;
            }
        }
        anim_cfg.layers = parse_float_map(block.get("layers"));
        if let Some(ov) = block.get("state_overrides").and_then(|v| v.as_object()) {
            for (k, v) in ov {
                if v.is_object() {
                    anim_cfg.state_overrides.insert(k.clone(), v.clone());
                }
            }
        }
    }

    // States (core + custom)
    let mut states = HashMap::new();
    if let Some(core_map) = data.get("states").and_then(|v| v.as_object()) {
        for (name, spec) in core_map {
            states.insert(name.clone(), parse_state_spec(folder, name, spec, frame_size)?);
        }
    }
    if let Some(custom_map) = ext
        .and_then(|e| e.get("custom_states"))
        .and_then(|v| v.as_object())
    {
        for (name, spec) in custom_map {
            if CORE_NAMES.contains(&name.as_str()) {
                continue;
            }
            states.insert(name.clone(), parse_state_spec(folder, name, spec, frame_size)?);
        }
    }
    for req in CORE_NAMES {
        if !states.contains_key(*req) {
            return Err(format!("missing core state {req}"));
        }
    }
    // Apply animation.state_overrides
    for (name, ov) in &anim_cfg.state_overrides {
        if let Some(st) = states.get_mut(name) {
            if let Some(ts) = ov.get("time_scale").and_then(|v| v.as_f64()) {
                if ts.is_finite() && ts != 0.0 {
                    st.time_scale = ts;
                }
            }
            if let Some(pp) = ov.get("ping_pong").and_then(|v| v.as_bool()) {
                st.ping_pong = pp;
            }
            if let Some(cf) = ov.get("crossfade").and_then(|v| v.as_f64()) {
                if cf.is_finite() && cf >= 0.0 {
                    st.crossfade = Some(cf);
                }
            }
            if let Some(cn) = ov.get("chain_next").and_then(|v| v.as_str()) {
                let cn = cn.trim();
                st.chain_next = if cn.is_empty() { None } else { Some(cn.to_string()) };
            }
            if let Some(h) = parse_hold(ov.get("hold_seconds")) {
                st.hold_seconds = Some(h);
            }
            if let Some(vs) = ov.get("velocity_scale").and_then(|v| v.as_f64()) {
                if vs.is_finite() {
                    st.velocity_scale = Some(vs);
                }
            }
            if ov.get("layer_weights").is_some() {
                st.layer_weights = parse_float_map(ov.get("layer_weights"));
            }
        }
    }

    // Idle weights (preserve only positive weights)
    let mut idle_weights = HashMap::new();
    if let Some(w_obj) = ext.and_then(|e| e.get("idle_weights")).and_then(|v| v.as_object()) {
        for (k, v) in w_obj {
            if let Some(n) = v.as_f64() {
                if n.is_finite() && n > 0.0 {
                    idle_weights.insert(k.clone(), n);
                }
            }
        }
    }

    // App triggers
    let mut app_triggers = Vec::new();
    if let Some(arr) = ext.and_then(|e| e.get("app_triggers")).and_then(|v| v.as_array()) {
        for item in arr {
            if let Some(obj) = item.as_object() {
                let state = obj
                    .get("state")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .trim()
                    .to_string();
                let process = obj
                    .get("process")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .trim()
                    .to_lowercase();
                let title_contains = obj
                    .get("title_contains")
                    .or_else(|| obj.get("title"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .trim()
                    .to_lowercase();
                if !state.is_empty() && (!process.is_empty() || !title_contains.is_empty()) {
                    app_triggers.push(AppTrigger {
                        process,
                        title_contains,
                        state,
                    });
                }
            }
        }
    }

    // Companions
    let mut companions = Vec::new();
    let mut seen_comp = HashSet::new();
    if let Some(arr) = ext.and_then(|e| e.get("companions")).and_then(|v| v.as_array()) {
        for item in arr {
            if let Some(obj) = item.as_object() {
                let id = obj
                    .get("id")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .trim()
                    .to_string();
                if id.is_empty() || !seen_comp.insert(id.clone()) {
                    continue;
                }
                let mode = obj
                    .get("behavior_mode")
                    .and_then(|v| v.as_str())
                    .unwrap_or("follow")
                    .trim()
                    .to_lowercase();
                let behavior_mode = if mode == "independent" {
                    "independent".to_string()
                } else {
                    "follow".to_string()
                };
                companions.push(CompanionSpec {
                    id,
                    scale_ratio: obj
                        .get("scale_ratio")
                        .and_then(|v| v.as_f64())
                        .unwrap_or(0.72)
                        .max(0.15),
                    follow_distance: obj
                        .get("follow_distance")
                        .and_then(|v| v.as_f64())
                        .unwrap_or(78.0)
                        .max(0.0),
                    follow_speed_ratio: obj
                        .get("follow_speed_ratio")
                        .and_then(|v| v.as_f64())
                        .unwrap_or(1.08)
                        .max(0.2),
                    y_offset: obj.get("y_offset").and_then(|v| v.as_f64()).unwrap_or(0.0),
                    behavior_mode,
                    spawn_spread: obj
                        .get("spawn_spread")
                        .and_then(|v| v.as_f64())
                        .unwrap_or(0.0)
                        .max(0.0),
                });
            }
        }
    }

    // Choreography
    let mut choreo = ChoreographyConfig {
        personality: "default".to_string(),
        curiosity_radius: 240.0,
        ..Default::default()
    };
    if let Some(block) = ext
        .and_then(|e| e.get("choreography"))
        .and_then(|v| v.as_object())
    {
        if let Some(p) = block.get("personality").and_then(|v| v.as_str()) {
            choreo.personality = p.trim().to_string();
        }
        choreo.curiosity_radius = block
            .get("curiosity_radius")
            .and_then(|v| v.as_f64())
            .unwrap_or(240.0)
            .max(20.0);
        choreo.curiosity_chance = block
            .get("curiosity_chance")
            .and_then(|v| v.as_f64())
            .unwrap_or(0.0)
            .clamp(0.0, 1.0);
        choreo.approach_cursor = block
            .get("approach_cursor")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);
        choreo.shy_cursor = block
            .get("shy_cursor")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);
        choreo.window_leap_chance = block
            .get("window_leap_chance")
            .and_then(|v| v.as_f64())
            .unwrap_or(0.0)
            .clamp(0.0, 1.0);
        choreo.peer_notice_chance = block
            .get("peer_notice_chance")
            .and_then(|v| v.as_f64())
            .unwrap_or(0.0)
            .clamp(0.0, 1.0);
        choreo.peer_state = block
            .get("peer_state")
            .and_then(|v| v.as_str())
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty());
        if let Some(arr) = block.get("curious_states").and_then(|v| v.as_array()) {
            choreo.curious_states = arr
                .iter()
                .filter_map(|v| v.as_str().map(|s| s.trim().to_string()))
                .filter(|s| !s.is_empty())
                .collect();
        }
        if let Some(arr) = block.get("play_states").and_then(|v| v.as_array()) {
            choreo.play_states = arr
                .iter()
                .filter_map(|v| v.as_str().map(|s| s.trim().to_string()))
                .filter(|s| !s.is_empty())
                .collect();
        }
    }

    let folder_name = folder
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("character")
        .to_string();
    let id = data
        .get("id")
        .and_then(|v| v.as_str())
        .filter(|s| !s.is_empty())
        .unwrap_or(&folder_name)
        .to_string();
    let name = data
        .get("name")
        .and_then(|v| v.as_str())
        .filter(|s| !s.is_empty())
        .unwrap_or(&id)
        .to_string();
    let description = data
        .get("description")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let default_scale = data
        .get("default_scale")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.75);
    let facing_raw = data
        .get("facing_default")
        .and_then(|v| v.as_str())
        .unwrap_or("right");
    let facing_default = if facing_raw == "left" {
        "left".to_string()
    } else {
        "right".to_string()
    };

    let walk_speed = anim_cfg.walk_speed;
    let gravity_scale = anim_cfg.gravity_scale;

    let mut ch = Character {
        id,
        name,
        description,
        frame_size,
        pixel_size,
        scale,
        default_scale,
        facing_default,
        anchors,
        states,
        idle_weights,
        app_triggers,
        animation: anim_cfg,
        companions,
        choreography: choreo,
        walk_speed,
        gravity_scale,
        decoded: HashMap::new(),
        lru_custom: VecDeque::new(),
    };
    // Eagerly decode idle and walk for instant first frame
    ch.ensure_decoded("idle");
    ch.ensure_decoded("walk");
    Ok(ch)
}

fn decode_png_rgba(path: &Path) -> Result<(u32, u32, Vec<u8>), String> {
    let file = File::open(path).map_err(|e| e.to_string())?;
    let mut decoder = png::Decoder::new(BufReader::new(file));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().map_err(|e| e.to_string())?;
    let mut buf = vec![0u8; reader.output_buffer_size()];
    let info = reader.next_frame(&mut buf).map_err(|e| e.to_string())?;
    let src = &buf[..info.buffer_size()];
    let (w, h) = (info.width, info.height);
    let rgba = match info.color_type {
        png::ColorType::Rgba => src.to_vec(),
        png::ColorType::Rgb => {
            let mut out = Vec::with_capacity((w * h * 4) as usize);
            for px in src.chunks_exact(3) {
                out.extend_from_slice(&[px[0], px[1], px[2], 255]);
            }
            out
        }
        png::ColorType::GrayscaleAlpha => {
            let mut out = Vec::with_capacity((w * h * 4) as usize);
            for px in src.chunks_exact(2) {
                out.extend_from_slice(&[px[0], px[0], px[0], px[1]]);
            }
            out
        }
        png::ColorType::Grayscale => {
            let mut out = Vec::with_capacity((w * h * 4) as usize);
            for &g in src {
                out.extend_from_slice(&[g, g, g, 255]);
            }
            out
        }
        png::ColorType::Indexed => return Err("unexpected indexed PNG after EXPAND".into()),
    };
    Ok((w, h, rgba))
}

fn decode_state_frames(
    spec: &AnimStateSpec,
    frame_size: (u32, u32),
    pixel_size: (u32, u32),
) -> Result<DecodedFrames, String> {
    let (sheet_w, sheet_h, rgba) = decode_png_rgba(&spec.sprite_path)?;
    let (fw, fh) = frame_size;
    let (pw, ph) = pixel_size;
    let horizontal = sheet_w >= fw * (spec.frames as u32) && sheet_h >= fh;
    let vertical = sheet_h >= fh * (spec.frames as u32) && sheet_w >= fw;
    let use_vertical = vertical && !horizontal;

    let mut bgra_right = Vec::with_capacity(spec.frames);
    let mut bgra_left = Vec::with_capacity(spec.frames);

    for idx in 0..spec.frames {
        let (ox, oy) = if use_vertical {
            (0, (idx as u32) * fh)
        } else {
            ((idx as u32) * fw, 0)
        };
        let cropped = crop_rgba_to_premul_bgra(&rgba, sheet_w, ox, oy, fw, fh);
        let scaled = if (fw, fh) == (pw, ph) {
            cropped
        } else {
            resize_bgra(&cropped, fw, fh, pw, ph)
        };
        let right_arc = Arc::new(scaled);
        if spec.directional {
            let flipped = flip_bgra_horizontal(&right_arc, pw, ph);
            bgra_left.push(Arc::new(flipped));
        } else {
            bgra_left.push(Arc::clone(&right_arc));
        }
        bgra_right.push(right_arc);
    }

    Ok(DecodedFrames {
        bgra_right,
        bgra_left,
    })
}

/// Crop a rectangle from an RGBA sheet and convert straight to premultiplied BGRA.
pub fn crop_rgba_to_premul_bgra(
    sheet: &[u8],
    sheet_w: u32,
    ox: u32,
    oy: u32,
    fw: u32,
    fh: u32,
) -> Vec<u8> {
    let mut out = vec![0u8; (fw * fh * 4) as usize];
    let sw = sheet_w as usize;
    let fw_u = fw as usize;
    for y in 0..(fh as usize) {
        let src_row = ((oy as usize + y) * sw + ox as usize) * 4;
        let dst_row = y * fw_u * 4;
        for x in 0..fw_u {
            let si = src_row + x * 4;
            let di = dst_row + x * 4;
            let r = sheet[si] as u32;
            let g = sheet[si + 1] as u32;
            let b = sheet[si + 2] as u32;
            let a = sheet[si + 3] as u32;
            if a == 0 {
                // already zeroed
            } else if a == 255 {
                out[di] = b as u8;
                out[di + 1] = g as u8;
                out[di + 2] = r as u8;
                out[di + 3] = 255;
            } else {
                out[di] = ((b * a + 127) / 255) as u8;
                out[di + 1] = ((g * a + 127) / 255) as u8;
                out[di + 2] = ((r * a + 127) / 255) as u8;
                out[di + 3] = a as u8;
            }
        }
    }
    out
}

/// Fast bilinear resize on premultiplied BGRA (no alpha fringing because pixels are premultiplied!).
pub fn resize_bgra(src: &[u8], sw: u32, sh: u32, dw: u32, dh: u32) -> Vec<u8> {
    if sw == dw && sh == dh {
        return src.to_vec();
    }
    let mut out = vec![0u8; (dw * dh * 4) as usize];
    let sw_f = sw as f32;
    let sh_f = sh as f32;
    let dw_f = dw as f32;
    let dh_f = dh as f32;
    let sw_i = sw as usize;
    let sh_max = (sh.saturating_sub(1)) as usize;
    let sw_max = (sw.saturating_sub(1)) as usize;

    for dy in 0..(dh as usize) {
        let sy = ((dy as f32 + 0.5) * (sh_f / dh_f) - 0.5).clamp(0.0, sh_max as f32);
        let y0 = sy.floor() as usize;
        let y1 = (y0 + 1).min(sh_max);
        let fy = sy - (y0 as f32);
        let wy0 = 1.0 - fy;
        let wy1 = fy;
        let row0 = y0 * sw_i * 4;
        let row1 = y1 * sw_i * 4;
        let dst_row = dy * (dw as usize) * 4;

        for dx in 0..(dw as usize) {
            let sx = ((dx as f32 + 0.5) * (sw_f / dw_f) - 0.5).clamp(0.0, sw_max as f32);
            let x0 = sx.floor() as usize;
            let x1 = (x0 + 1).min(sw_max);
            let fx = sx - (x0 as f32);
            let wx0 = 1.0 - fx;
            let wx1 = fx;

            let i00 = row0 + x0 * 4;
            let i10 = row0 + x1 * 4;
            let i01 = row1 + x0 * 4;
            let i11 = row1 + x1 * 4;

            let w00 = wx0 * wy0;
            let w10 = wx1 * wy0;
            let w01 = wx0 * wy1;
            let w11 = wx1 * wy1;

            let di = dst_row + dx * 4;
            for c in 0..4 {
                let v = src[i00 + c] as f32 * w00
                    + src[i10 + c] as f32 * w10
                    + src[i01 + c] as f32 * w01
                    + src[i11 + c] as f32 * w11;
                out[di + c] = v.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    out
}

pub fn flip_bgra_horizontal(src: &[u8], w: u32, h: u32) -> Vec<u8> {
    let mut out = vec![0u8; src.len()];
    let wu = w as usize;
    for y in 0..(h as usize) {
        let row = y * wu * 4;
        for x in 0..wu {
            let si = row + x * 4;
            let di = row + (wu - 1 - x) * 4;
            out[di..di + 4].copy_from_slice(&src[si..si + 4]);
        }
    }
    out
}
