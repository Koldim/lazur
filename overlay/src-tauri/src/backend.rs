use std::fs::OpenOptions;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

pub struct BackendState {
    child: Mutex<Option<Child>>,
    spawned: Mutex<bool>,
}

impl BackendState {
    pub fn new() -> Self {
        Self {
            child: Mutex::new(None),
            spawned: Mutex::new(false),
        }
    }
}

pub fn resolve_data_dir() -> PathBuf {
    if let Ok(dir) = std::env::var("LAZUR_DATA_DIR") {
        return PathBuf::from(dir);
    }

    if let Some(home) = dirs::home_dir() {
        let app_support = home.join("Library/Application Support/LAZUR");
        let python = app_support.join(".venv/bin/python");
        if python.exists() {
            return app_support;
        }
    }

    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

fn python_bin(data_dir: &PathBuf) -> PathBuf {
    let venv = data_dir.join(".venv/bin/python");
    if venv.exists() {
        return venv;
    }
    PathBuf::from("python3")
}

pub fn start_backend(state: &BackendState) -> Result<(), String> {
    if reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .and_then(|c| c.get("http://127.0.0.1:8765/ping").send())
        .map(|r| r.status().is_success())
        .unwrap_or(false)
    {
        *state.spawned.lock().unwrap() = false;
        return Ok(());
    }

    let data_dir = resolve_data_dir();
    let python = python_bin(&data_dir);

    if !data_dir.join("core/main.py").exists() {
        return Err(format!(
            "LAZUR backend not found in {}",
            data_dir.display()
        ));
    }

    let log_path = data_dir.join("backend.log");
    let log_file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .ok();

    let child = Command::new(&python)
        .args(["-m", "core.main"])
        .current_dir(&data_dir)
        .env("LAZUR_DATA_DIR", &data_dir)
        .stdout(Stdio::null())
        .stderr(log_file.map(Stdio::from).unwrap_or(Stdio::null()))
        .spawn()
        .map_err(|e| format!("Failed to start backend: {e}"))?;

    *state.child.lock().unwrap() = Some(child);
    *state.spawned.lock().unwrap() = true;

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .map_err(|e| e.to_string())?;

    for _ in 0..30 {
        std::thread::sleep(Duration::from_millis(500));
        if client
            .get("http://127.0.0.1:8765/ping")
            .send()
            .map(|r| r.status().is_success())
            .unwrap_or(false)
        {
            return Ok(());
        }
    }

    Err("Backend started but health check timed out".into())
}

fn kill_port_8765() {
    let script = r#"
PIDS=$(lsof -ti :8765 2>/dev/null)
if [ -n "$PIDS" ]; then
  kill $PIDS 2>/dev/null
  sleep 0.5
  PIDS=$(lsof -ti :8765 2>/dev/null)
  if [ -n "$PIDS" ]; then
    kill -9 $PIDS 2>/dev/null
  fi
fi
"#;
    let _ = Command::new("sh")
        .arg("-c")
        .arg(script)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

pub fn stop_backend(state: &BackendState) {
    if let Some(mut child) = state.child.lock().unwrap().take() {
        eprintln!("[LAZUR] Останавливаю Python backend...");
        let _ = child.kill();
        let _ = child.wait();
    }

    kill_port_8765();
    *state.spawned.lock().unwrap() = false;
}
