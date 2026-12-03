//! macOS system audio capture via Core Audio process tap (14.2+).

#[cfg(target_os = "macos")]
mod platform {
    use base64::{engine::general_purpose::STANDARD, Engine as _};
    use std::ffi::c_void;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::mpsc::{self, SyncSender};
    use std::sync::Mutex;
    use std::fs::OpenOptions;
    use std::io::Write;
    use std::path::PathBuf;

    use std::thread;
    use std::time::Duration;

    fn tap_log(msg: &str) {
        let path = dirs::home_dir()
            .map(|h| h.join("Library/Application Support/LAZUR/tap.log"))
            .unwrap_or_else(|| PathBuf::from("/tmp/lazur-tap.log"));
        if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(path) {
            let _ = writeln!(f, "{msg}");
        }
        eprintln!("[LAZUR tap] {msg}");
    }

    use super::TapState;

    extern "C" {
        fn lazur_system_audio_available() -> i32;
        fn lazur_system_audio_request_permission() -> i32;
        fn lazur_system_audio_start(
            callback: Option<extern "C" fn(*const f32, u32, u32, *mut c_void)>,
            userdata: *mut c_void,
        ) -> i32;
        fn lazur_system_audio_stop();
        fn lazur_system_audio_sample_rate() -> f64;
    }

    static TAP_ACTIVE: AtomicBool = AtomicBool::new(false);
    static TX: Mutex<Option<SyncSender<Vec<f32>>>> = Mutex::new(None);

    extern "C" fn on_audio(samples: *const f32, frames: u32, _channels: u32, _userdata: *mut c_void) {
        if samples.is_null() || frames == 0 {
            return;
        }
        let frames = frames as usize;
        let slice = unsafe { std::slice::from_raw_parts(samples, frames) };
        if let Ok(guard) = TX.lock() {
            if let Some(tx) = guard.as_ref() {
                let _ = tx.try_send(slice.to_vec());
            }
        }
    }

    pub fn is_available() -> bool {
        unsafe { lazur_system_audio_available() != 0 }
    }

    pub fn request_permission() -> Result<(), String> {
        let code = unsafe { lazur_system_audio_request_permission() };
        if code == 0 {
            Ok(())
        } else {
            Err("System audio permission denied".into())
        }
    }

    pub fn start(state: &TapState, backend_url: String) -> Result<(), String> {
        if TAP_ACTIVE.load(Ordering::SeqCst) {
            return Ok(());
        }
        if !is_available() {
            return Err("Core Audio tap requires macOS 14.2+".into());
        }

        request_permission()?;

        let (tx, rx) = mpsc::sync_channel::<Vec<f32>>(256);
        if let Ok(mut guard) = TX.lock() {
            *guard = Some(tx);
        }

        let code = unsafe { lazur_system_audio_start(Some(on_audio), std::ptr::null_mut()) };
        if code != 0 {
            if let Ok(mut guard) = TX.lock() {
                *guard = None;
            }
            let err = format!(
                "system audio tap start failed: OSStatus {code} — проверь «Запись системного звука» для LAZUR"
            );
            tap_log(&err);
            return Err(err);
        }

        let sample_rate = unsafe { lazur_system_audio_sample_rate() };
        let sample_rate_i = sample_rate.round().max(8000.0) as u32;
        tap_log(&format!("tap started sample_rate={sample_rate_i}"));

        TAP_ACTIVE.store(true, Ordering::SeqCst);

        let stop_flag = state.stop.clone();
        thread::spawn(move || {
            let client = reqwest::blocking::Client::builder()
                .timeout(Duration::from_millis(800))
                .build()
                .unwrap_or_else(|_| reqwest::blocking::Client::new());

            let url = format!("{backend_url}/audio/chunk");
            let mut pending: Vec<f32> = Vec::with_capacity(4800);
            let min_batch = (sample_rate / 100.0).max(160.0) as usize;
            let mut posts_ok: u64 = 0;
            let mut posts_fail: u64 = 0;

            let mut native_frames: u64 = 0;
            while !stop_flag.load(Ordering::SeqCst) {
                match rx.recv_timeout(Duration::from_millis(40)) {
                    Ok(chunk) => {
                        native_frames += chunk.len() as u64;
                        pending.extend_from_slice(&chunk);
                    }
                    Err(mpsc::RecvTimeoutError::Timeout) => {}
                    Err(mpsc::RecvTimeoutError::Disconnected) => break,
                }

                if pending.len() < min_batch {
                    continue;
                }

                let batch_frames = pending.len();
                let bytes: Vec<u8> = pending
                    .iter()
                    .flat_map(|s| s.to_le_bytes())
                    .collect();
                pending.clear();

                let body = serde_json::json!({
                    "speaker": "them",
                    "sample_rate": sample_rate_i,
                    "samples_b64": STANDARD.encode(bytes),
                });

                match client.post(&url).json(&body).send() {
                    Ok(resp) if resp.status().is_success() => {
                        posts_ok += 1;
                        if posts_ok == 1 {
                            tap_log(&format!(
                                "first chunk posted frames={batch_frames} native_frames={native_frames}"
                            ));
                        }
                    }
                    Ok(resp) => {
                        posts_fail += 1;
                        if posts_fail <= 3 {
                            eprintln!(
                                "[LAZUR] audio chunk HTTP {}: {}",
                                resp.status(),
                                resp.text().unwrap_or_default()
                            );
                        }
                    }
                    Err(e) => {
                        posts_fail += 1;
                        if posts_fail <= 3 {
                            eprintln!("[LAZUR] audio chunk send failed: {e}");
                        }
                    }
                }
            }
            tap_log(&format!(
                "thread exit ok={posts_ok} fail={posts_fail} native_frames={native_frames}"
            ));
        });

        Ok(())
    }

    pub fn stop() {
        if !TAP_ACTIVE.load(Ordering::SeqCst) {
            return;
        }
        unsafe { lazur_system_audio_stop() };
        TAP_ACTIVE.store(false, Ordering::SeqCst);
        if let Ok(mut guard) = TX.lock() {
            *guard = None;
        }
    }
}

#[cfg(not(target_os = "macos"))]
mod platform {
    use super::TapState;

    pub fn is_available() -> bool {
        false
    }

    pub fn request_permission() -> Result<(), String> {
        Err("System audio tap is macOS only".into())
    }

    pub fn start(_state: &TapState, _backend_url: String) -> Result<(), String> {
        Err("System audio tap is macOS only".into())
    }

    pub fn stop() {}
}

use std::sync::atomic::AtomicBool;
use std::sync::Arc;

pub struct TapState {
    pub stop: Arc<AtomicBool>,
}

impl TapState {
    pub fn new() -> Self {
        Self {
            stop: Arc::new(AtomicBool::new(false)),
        }
    }

    pub fn signal_stop(&self) {
        self.stop.store(true, Ordering::SeqCst);
    }

    pub fn reset(&self) {
        self.stop.store(false, Ordering::SeqCst);
    }
}

use std::sync::atomic::Ordering;

pub fn is_available() -> bool {
    platform::is_available()
}

pub fn start_tap(state: &TapState, backend_url: &str) -> Result<(), String> {
    state.reset();
    platform::start(state, backend_url.to_string())
}

pub fn stop_tap() {
    platform::stop();
}
