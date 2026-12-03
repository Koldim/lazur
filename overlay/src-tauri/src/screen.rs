use std::fs::OpenOptions;
use std::io::Write;
use std::path::PathBuf;
use std::process::Command;
use std::sync::Mutex;
use std::sync::mpsc::sync_channel;
use std::time::Duration;

use image::imageops;
use serde::Serialize;
use serde::Deserialize;
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize};

#[derive(Debug, Deserialize, Clone)]
pub struct CaptureRect {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct RegionCaptureContext {
    /// Monitor origin in global logical points.
    pub origin_x: f64,
    pub origin_y: f64,
    /// Monitor origin in global physical pixels (for screencapture -R).
    pub origin_px_x: f64,
    pub origin_px_y: f64,
    pub scale: f64,
    pub width: f64,
    pub height: f64,
}

static REGION_CTX: Mutex<Option<RegionCaptureContext>> = Mutex::new(None);

fn screen_capture_preflight() -> bool {
    #[cfg(target_os = "macos")]
    {
        extern "C" {
            fn CGPreflightScreenCaptureAccess() -> bool;
        }
        return unsafe { CGPreflightScreenCaptureAccess() };
    }
    #[cfg(not(target_os = "macos"))]
    {
        true
    }
}

fn open_screen_recording_settings() {
    log_capture("opening Screen Recording settings");
    let _ = Command::new("open")
        .arg("x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_ScreenRecording")
        .spawn();
}

fn lazur_captures_dir() -> PathBuf {
    dirs::home_dir()
        .expect("home dir")
        .join("Library/Application Support/LAZUR/captures")
}

fn log_capture(msg: &str) {
    let line = format!("{} {}\n", chrono_lite_timestamp(), msg);
    eprintln!("[LAZUR capture] {msg}");
    if let Some(home) = dirs::home_dir() {
        let log_path = home.join("Library/Application Support/LAZUR/capture.log");
        if let Some(parent) = log_path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(&log_path) {
            let _ = f.write_all(line.as_bytes());
        }
    }
}

fn chrono_lite_timestamp() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}")
}

fn backend_url() -> String {
    std::env::var("LAZUR_BACKEND_URL").unwrap_or_else(|_| "http://127.0.0.1:8765".to_string())
}

fn notify_backend_capture(path: &str) -> Result<(), String> {
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(45))
        .build()
        .map_err(|e| format!("http client: {e}"))?;

    let res = client
        .post(format!("{}/capture", backend_url()))
        .json(&serde_json::json!({ "image_path": path }))
        .send()
        .map_err(|e| format!("backend unreachable: {e}"))?;

    res.error_for_status()
        .map_err(|e| format!("backend error: {e}"))?;

    log_capture(&format!("backend ok: {path}"));
    Ok(())
}

fn save_png(cropped: image::RgbaImage) -> Result<String, String> {
    let dir = lazur_captures_dir();
    std::fs::create_dir_all(&dir).map_err(|e| format!("mkdir: {e}"))?;
    let path = dir.join("last.png");
    let _ = std::fs::remove_file(&path);

    cropped
        .save(&path)
        .map_err(|e| format!("save png: {e}"))?;

    let meta = std::fs::metadata(&path).map_err(|e| format!("stat: {e}"))?;
    if meta.len() < 200 {
        return Err("empty capture".into());
    }

    log_capture(&format!("saved {} ({} bytes)", path.display(), meta.len()));
    Ok(path.to_string_lossy().to_string())
}

fn show_main_window(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("capture") {
        let _ = w.hide();
    }
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.set_focus();
    }
}

#[cfg(target_os = "macos")]
fn screen_permission_error() -> String {
    if screen_capture_preflight() {
        SCREEN_PERMISSION_HINT_OTHER.into()
    } else {
        open_screen_recording_settings();
        SCREEN_PERMISSION_HINT.into()
    }
}

#[cfg(not(target_os = "macos"))]
fn screen_permission_error() -> String {
    SCREEN_PERMISSION_HINT.into()
}

const SCREEN_PERMISSION_HINT: &str = "Нет доступа к Записи экрана. \
Открой Настройки → Конфиденциальность → Запись экрана → включи LAZUR. \
Затем полностью закрой LAZUR (⌘Q) и открой снова из Applications.";

const SCREEN_PERMISSION_HINT_OTHER: &str = "Снимок не получен. \
Проверь, что LAZUR включён в Настройки → Запись экрана, \
и запускай только /Applications/LAZUR.app.";

/// macOS `screencapture -R` — captures real window content (not wallpaper-only).
fn screencapture_region(x: i32, y: i32, w: u32, h: u32) -> Result<String, String> {
    let dir = lazur_captures_dir();
    std::fs::create_dir_all(&dir).map_err(|e| format!("mkdir: {e}"))?;
    let path = dir.join("last.png");
    let _ = std::fs::remove_file(&path);
    let path_str = path.to_string_lossy().to_string();

    let region = format!("{x},{y},{w},{h}");
    log_capture(&format!("screencapture -R {region}"));

    let output = Command::new("/usr/sbin/screencapture")
        .args(["-T", "0", "-R", &region, "-x", "-t", "png", &path_str])
        .output()
        .map_err(|e| format!("screencapture spawn: {e}"))?;

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        log_capture(&format!("screencapture failed: {stderr}"));
        return Err(format!("screencapture: {stderr}"));
    }

    let meta = std::fs::metadata(&path).map_err(|e| format!("stat: {e}"))?;
    if meta.len() < 200 {
        log_capture("screencapture empty file");
        return Err("screencapture empty".into());
    }

    log_capture(&format!("screencapture ok ({} bytes)", meta.len()));
    Ok(path_str)
}

fn monitor_for_rect(rect: &CaptureRect) -> Result<xcap::Monitor, String> {
    use xcap::Monitor;

    let x = rect.x.round() as i32;
    let y = rect.y.round() as i32;
    Monitor::from_point(x, y).or_else(|_| {
        Monitor::all()
            .ok()
            .and_then(|list| list.into_iter().find(|m| m.is_primary()))
            .ok_or_else(|| "no monitor".to_string())
    })
}

/// In-process capture via xcap (CGWindowListCreateImage) — uses LAZUR.app permission.
fn capture_rect_xcap(rect: CaptureRect) -> Result<String, String> {
    if rect.width < 2.0 || rect.height < 2.0 {
        return Err("region too small".into());
    }

    let x = rect.x.round() as i32;
    let y = rect.y.round() as i32;
    let w = rect.width.round() as u32;
    let h = rect.height.round() as u32;

    log_capture(&format!("xcap {w}x{h} at ({x}, {y})"));

    let monitor = monitor_for_rect(&rect)?;

    let scale = monitor.scale_factor() as f64;

    let full = monitor
        .capture_image()
        .map_err(|e| format!("capture_image: {e} — включи LAZUR в Запись экрана"))?;

    let rel_x = ((x - monitor.x()) as f64 * scale).round().max(0.0) as u32;
    let rel_y = ((y - monitor.y()) as f64 * scale).round().max(0.0) as u32;
    let crop_w = (w as f64 * scale).round().max(1.0) as u32;
    let crop_h = (h as f64 * scale).round().max(1.0) as u32;

    let crop_w = crop_w.min(full.width().saturating_sub(rel_x));
    let crop_h = crop_h.min(full.height().saturating_sub(rel_y));

    if crop_w < 4 || crop_h < 4 {
        return Err(format!(
            "region too small after crop ({}x{} in {}x{} image)",
            crop_w,
            crop_h,
            full.width(),
            full.height()
        ));
    }

    let cropped = imageops::crop_imm(&full, rel_x, rel_y, crop_w, crop_h).to_image();
    save_png(cropped)
}

fn capture_rect_inner(rect: CaptureRect) -> Result<String, String> {
    if rect.width < 2.0 || rect.height < 2.0 {
        return Err("region too small".into());
    }

    log_capture(&format!(
        "capture preflight={}",
        screen_capture_preflight()
    ));

    // xcap runs in-process — uses this LAZUR.app binary's Screen Recording grant.
    log_capture("trying xcap (in-process)");
    match capture_rect_xcap(rect.clone()) {
        Ok(path) => return Ok(path),
        Err(e) => log_capture(&format!("xcap failed: {e}")),
    }

    // Fallback: screencapture subprocess (may fail if TCC was granted to another build).
    log_capture("screencapture fallback");
    let lx = rect.x.round() as i32;
    let ly = rect.y.round() as i32;
    let lw = rect.width.round().max(1.0) as u32;
    let lh = rect.height.round().max(1.0) as u32;

    log_capture(&format!("screencapture logical {lw}x{lh} at ({lx}, {ly})"));
    if let Ok(path) = screencapture_region(lx, ly, lw, lh) {
        return Ok(path);
    }

    // Try physical pixels via monitor scale for systems where -R expects px.
    let monitor = {
        use xcap::Monitor;
        Monitor::all()
            .ok()
            .and_then(|list| list.into_iter().find(|m| m.is_primary()))
            .ok_or_else(|| "no monitor".to_string())?
    };
    let scale = monitor.scale_factor() as f64;
    let px_x = ((rect.x - monitor.x() as f64) * scale).round() as i32 + monitor.x();
    let px_y = ((rect.y - monitor.y() as f64) * scale).round() as i32 + monitor.y();
    let px_w = (rect.width * scale).round().max(1.0) as u32;
    let px_h = (rect.height * scale).round().max(1.0) as u32;

    log_capture(&format!("screencapture px {px_w}x{px_h} at ({px_x}, {px_y})"));
    if let Ok(path) = screencapture_region(px_x, px_y, px_w, px_h) {
        return Ok(path);
    }

    Err(screen_permission_error())
}

async fn run_capture_on_main(app: &AppHandle, rect: CaptureRect) -> Result<String, String> {
    let (tx, rx) = sync_channel(1);
    let app_handle = app.clone();
    app.run_on_main_thread(move || {
        let result = capture_rect_inner(rect);
        if let Err(ref err) = result {
            let _ = app_handle.emit_to("main", "capture-error", err.clone());
        }
        let _ = tx.send(result);
    })
    .map_err(|e| format!("main thread: {e}"))?;

    tauri::async_runtime::spawn_blocking(move || rx.recv())
        .await
        .map_err(|e| format!("capture task: {e}"))?
        .map_err(|e| format!("capture channel: {e}"))?
}

async fn finish_capture_inner(app: &AppHandle, path: String) -> Result<(), String> {
    let path_for_backend = path.clone();
    let backend_result = tauri::async_runtime::spawn_blocking(move || {
        notify_backend_capture(&path_for_backend)
    })
    .await
    .map_err(|e| format!("backend task: {e}"))?;

    show_main_window(app);

    let _ = app.emit_to("capture", "capture-region-reset", ());
    if let Ok(mut guard) = REGION_CTX.lock() {
        *guard = None;
    }

    match backend_result {
        Ok(()) => {
            let _ = app.emit_to("main", "capture-done", path);
            Ok(())
        }
        Err(e) => {
            let _ = app.emit_to("main", "capture-error", e.clone());
            Err(e)
        }
    }
}

#[tauri::command]
pub fn get_region_capture_context() -> Result<RegionCaptureContext, String> {
    REGION_CTX
        .lock()
        .map_err(|e| format!("lock: {e}"))?
        .clone()
        .ok_or_else(|| "capture context missing".into())
}

#[tauri::command]
pub async fn start_region_capture(app: AppHandle) -> Result<(), String> {
    log_capture("start_region_capture");

    let main = app
        .get_webview_window("main")
        .ok_or("main window missing")?;
    let monitor = main
        .current_monitor()
        .map_err(|e| e.to_string())?
        .ok_or("no monitor")?;

    let pos = monitor.position();
    let size = monitor.size();
    let scale = monitor.scale_factor();

    // xcap uses logical points (CGDisplayBounds); webview coords are logical too.
    let ctx = RegionCaptureContext {
        origin_x: pos.x as f64 / scale,
        origin_y: pos.y as f64 / scale,
        origin_px_x: pos.x as f64,
        origin_px_y: pos.y as f64,
        scale,
        width: size.width as f64 / scale,
        height: size.height as f64 / scale,
    };

    log_capture(&format!(
        "monitor origin=({}, {}) scale={} logical={}x{}",
        ctx.origin_x, ctx.origin_y, ctx.scale, ctx.width, ctx.height
    ));

    {
        let mut guard = REGION_CTX
            .lock()
            .map_err(|e| format!("lock: {e}"))?;
        *guard = Some(ctx.clone());
    }

    let capture = app
        .get_webview_window("capture")
        .ok_or("capture window missing — переустанови LAZUR")?;

    if let Some(main) = app.get_webview_window("main") {
        let _ = main.hide();
    }

    capture
        .set_position(PhysicalPosition::new(pos.x, pos.y))
        .map_err(|e| e.to_string())?;
    capture
        .set_size(PhysicalSize::new(size.width, size.height))
        .map_err(|e| e.to_string())?;

    app.emit_to("capture", "capture-region-ready", ctx)
        .map_err(|e| e.to_string())?;

    capture.show().map_err(|e| e.to_string())?;
    capture.set_focus().map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
pub async fn capture_screen_rect(app: AppHandle, rect: CaptureRect) -> Result<String, String> {
    run_capture_on_main(&app, rect).await
}

#[tauri::command]
pub async fn process_capture_rect(app: AppHandle, rect: CaptureRect) -> Result<(), String> {
    log_capture(&format!(
        "process_capture_rect {}x{} at ({}, {})",
        rect.width, rect.height, rect.x, rect.y
    ));

    // Hide overlay before xcap — otherwise the gray layer is captured instead of content.
    if let Some(w) = app.get_webview_window("capture") {
        let _ = w.hide();
    }
    let _ = tauri::async_runtime::spawn_blocking(|| {
        std::thread::sleep(Duration::from_millis(350));
    })
    .await;

    match run_capture_on_main(&app, rect).await {
        Ok(path) => finish_capture_inner(&app, path).await,
        Err(e) => {
            show_main_window(&app);
            Err(e)
        }
    }
}

#[tauri::command]
pub async fn finish_capture(app: AppHandle, path: String) -> Result<(), String> {
    finish_capture_inner(&app, path).await
}

#[tauri::command]
pub async fn cancel_capture(app: AppHandle) -> Result<(), String> {
    log_capture("cancel_capture");
    if let Ok(mut guard) = REGION_CTX.lock() {
        *guard = None;
    }
    let _ = app.emit_to("capture", "capture-region-reset", ());
    show_main_window(&app);
    app.emit_to("main", "capture-cancelled", ())
        .map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
pub async fn show_capture_overlay(app: AppHandle) -> Result<(), String> {
    start_region_capture(app).await
}

#[tauri::command]
pub async fn capture_screen_region(app: AppHandle) -> Result<String, String> {
    start_region_capture(app.clone()).await?;
    Err("use_overlay".into())
}

/// Backward-compatible alias — in-app overlay + xcap (no screencapture subprocess).
#[tauri::command]
pub async fn capture_interactive(app: AppHandle) -> Result<(), String> {
    start_region_capture(app).await
}
