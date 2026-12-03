use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

const OLLAMA_URL: &str = "http://127.0.0.1:11434/api/tags";

#[derive(Clone)]
pub enum OllamaMode {
    /// Ollama was already running before LAZUR started.
    External,
    /// LAZUR opened Ollama.app because it was not running.
    LaunchedApp,
    /// LAZUR spawned `ollama serve`.
    SpawnedServe,
}

pub struct OllamaState {
    mode: Mutex<OllamaMode>,
    child: Mutex<Option<Child>>,
}

impl OllamaState {
    pub fn new() -> Self {
        Self {
            mode: Mutex::new(OllamaMode::External),
            child: Mutex::new(None),
        }
    }
}

fn ollama_healthy() -> bool {
    reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .and_then(|c| c.get(OLLAMA_URL).send())
        .map(|r| r.status().is_success())
        .unwrap_or(false)
}

fn wait_ollama(seconds: u64) -> bool {
    for _ in 0..(seconds * 2) {
        if ollama_healthy() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    false
}

fn find_ollama_binary() -> Option<PathBuf> {
    let binary_paths = [
        "/Applications/Ollama.app/Contents/Resources/ollama",
        "/opt/homebrew/bin/ollama",
        "/usr/local/bin/ollama",
    ];

    for path in binary_paths {
        let p = PathBuf::from(path);
        if p.exists() {
            return Some(p);
        }
    }

    Command::new("which")
        .arg("ollama")
        .output()
        .ok()
        .filter(|o| o.status.success())
        .and_then(|o| {
            let s = String::from_utf8_lossy(&o.stdout).trim().to_string();
            if s.is_empty() {
                None
            } else {
                Some(PathBuf::from(s))
            }
        })
}

fn open_ollama_app() -> bool {
    if !PathBuf::from("/Applications/Ollama.app").exists() {
        return false;
    }
    Command::new("open")
        .args(["-a", "Ollama"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .is_ok()
}

pub fn ensure_ollama_running(state: &OllamaState) -> Result<(), String> {
    if ollama_healthy() {
        *state.mode.lock().unwrap() = OllamaMode::External;
        return Ok(());
    }

    eprintln!("[LAZUR] Ollama не запущен — стартую...");

    if open_ollama_app() && wait_ollama(15) {
        *state.mode.lock().unwrap() = OllamaMode::LaunchedApp;
        eprintln!("[LAZUR] Ollama готов (Ollama.app)");
        return Ok(());
    }

    let bin = find_ollama_binary().ok_or_else(|| {
        String::from("Ollama не найден. Установи: brew install ollama или https://ollama.com")
    })?;

    let child = Command::new(&bin)
        .arg("serve")
        .env("OLLAMA_FLASH_ATTENTION", "1")
        .env("OLLAMA_KV_CACHE_TYPE", "q8_0")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| format!("ollama serve failed: {e}"))?;

    *state.child.lock().unwrap() = Some(child);
    *state.mode.lock().unwrap() = OllamaMode::SpawnedServe;

    if wait_ollama(15) {
        eprintln!("[LAZUR] Ollama готов (ollama serve)");
        return Ok(());
    }

    Err(String::from(
        "Ollama не ответил за 15 сек. Открой Ollama.app вручную или: ollama serve",
    ))
}

pub fn stop_ollama(state: &OllamaState) {
    if let Some(mut child) = state.child.lock().unwrap().take() {
        eprintln!("[LAZUR] Останавливаю ollama serve (дочерний процесс)...");
        let _ = child.kill();
        let _ = child.wait();
    }

    eprintln!("[LAZUR] Останавливаю Ollama...");
    let _ = Command::new("osascript")
        .args(["-e", "quit app \"Ollama\""])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();

    let _ = Command::new("pkill")
        .args(["-f", "ollama serve"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();

    *state.mode.lock().unwrap() = OllamaMode::External;
}
