mod backend;
mod ollama;
mod screen;
mod system_audio;

use backend::{BackendState, start_backend, stop_backend};
use ollama::{ensure_ollama_running, stop_ollama, OllamaState};
use screen::{
    cancel_capture, capture_interactive, capture_screen_rect, capture_screen_region, finish_capture,
    get_region_capture_context, process_capture_rect, show_capture_overlay, start_region_capture,
};
use std::sync::Mutex;
use system_audio::{start_tap, stop_tap, TapState};
use tauri::Manager;

pub struct AppState {
    pub backend: BackendState,
    pub ollama: OllamaState,
    pub system_audio: Mutex<TapState>,
}

impl AppState {
    pub fn new() -> Self {
        Self {
            backend: BackendState::new(),
            ollama: OllamaState::new(),
            system_audio: Mutex::new(TapState::new()),
        }
    }

    pub fn shutdown(&self) {
        eprintln!("[LAZUR] Завершение...");
        stop_tap();
        if let Ok(tap) = self.system_audio.lock() {
            tap.signal_stop();
        }
        stop_backend(&self.backend);
        stop_ollama(&self.ollama);
        eprintln!("[LAZUR] Все процессы остановлены");
    }
}

fn backend_http_url() -> String {
    std::env::var("LAZUR_BACKEND_URL").unwrap_or_else(|_| "http://127.0.0.1:8765".to_string())
}

#[tauri::command]
fn system_audio_tap_available() -> bool {
    system_audio::is_available()
}

#[tauri::command]
fn start_system_audio_tap(state: tauri::State<AppState>) -> Result<(), String> {
    let tap = state.system_audio.lock().map_err(|e| e.to_string())?;
    start_tap(&tap, &backend_http_url())
}

#[tauri::command]
fn stop_system_audio_tap(state: tauri::State<AppState>) -> Result<(), String> {
    if let Ok(tap) = state.system_audio.lock() {
        tap.signal_stop();
    }
    stop_tap();
    Ok(())
}

#[cfg(target_os = "macos")]
fn apply_stealth(window: &tauri::WebviewWindow) {
    use objc::{msg_send, sel, sel_impl};

    if let Ok(raw) = window.ns_window() {
        unsafe {
            let ns_window = raw as *mut objc::runtime::Object;
            #[allow(unexpected_cfgs)]
            let _: () = msg_send![ns_window, setSharingType: 0usize];
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app_state = AppState::new();

    tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .manage(app_state)
        .invoke_handler(tauri::generate_handler![
            capture_screen_rect,
            capture_screen_region,
            show_capture_overlay,
            finish_capture,
            cancel_capture,
            process_capture_rect,
            capture_interactive,
            start_region_capture,
            get_region_capture_context,
            system_audio_tap_available,
            start_system_audio_tap,
            stop_system_audio_tap,
        ])
        .setup(|app| {
            let state = app.state::<AppState>();

            if let Err(e) = ensure_ollama_running(&state.ollama) {
                eprintln!("[LAZUR] Ollama warning: {e}");
            }

            if let Err(e) = start_backend(&state.backend) {
                eprintln!("[LAZUR] Backend warning: {e}");
            }

            if let Some(window) = app.get_webview_window("main") {
                let _ = window.set_always_on_top(true);
                #[cfg(target_os = "macos")]
                apply_stealth(&window);

                if let Ok(Some(monitor)) = window.current_monitor() {
                    let screen = monitor.size();
                    if let Ok(size) = window.outer_size() {
                        let x = (screen.width as i32 - size.width as i32) / 2;
                        let _ = window.set_position(tauri::PhysicalPosition::new(x, 32));
                    }
                }
            }

            if let Some(capture) = app.get_webview_window("capture") {
                let _ = capture.hide();
                #[cfg(target_os = "macos")]
                apply_stealth(&capture);
            }

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error building LAZUR")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                let state = app.state::<AppState>();
                state.shutdown();
            }
        });
}
