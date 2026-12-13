use serde::Serialize;
use std::fs;
use std::fs::OpenOptions;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::Manager;

struct SidecarState {
    child: Mutex<Option<Child>>,
}

#[derive(Serialize, Clone)]
struct RuntimeInfo {
    port: u16,
    token: String,
}

fn data_dir() -> PathBuf {
    dirs::data_local_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("blox")
}

fn runtime_path() -> PathBuf {
    data_dir().join("runtime").join("sidecar.json")
}

fn find_python(sidecar_dir: &Path) -> String {
    // Prefer the uv-managed virtualenv so the sidecar gets its installed deps.
    let venv_python = sidecar_dir.join(".venv").join("bin").join("python");
    if venv_python.exists() {
        return venv_python.to_string_lossy().into_owned();
    }
    if let Ok(python) = std::env::var("BLOX_PYTHON") {
        if Command::new(&python).arg("--version").output().is_ok() {
            return python;
        }
    }
    if Command::new("python3").arg("--version").output().is_ok() {
        return "python3".into();
    }
    "python".into()
}

fn spawn_sidecar(app: &tauri::AppHandle) -> Result<RuntimeInfo, String> {
    let resource_dir = app
        .path()
        .resource_dir()
        .map_err(|e| e.to_string())?;

    // In dev, sidecar lives next to the project; in prod it may be bundled
    let mut sidecar_dir = resource_dir.join("sidecar");
    if !sidecar_dir.exists() {
        // Dev fallback: walk up from CWD
        let cwd = std::env::current_dir().unwrap_or_default();
        for candidate in [
            cwd.join("sidecar"),
            cwd.join("../sidecar"),
            cwd.join("../../sidecar"),
        ] {
            if candidate.exists() {
                sidecar_dir = candidate;
                break;
            }
        }
    }

    let run_py = sidecar_dir.join("run.py");
    if !run_py.exists() {
        return Err(format!(
            "Sidecar not found at {:?}. Ensure the Python sidecar is present.",
            run_py
        ));
    }

    // Clear any stale runtime file
    let rt = runtime_path();
    if let Some(parent) = rt.parent() {
        let _ = fs::create_dir_all(parent);
    }
    let _ = fs::remove_file(&rt);

    let python = find_python(&sidecar_dir);
    let log_path = data_dir().join("runtime").join("sidecar.log");
    let log_file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .ok();

    let mut command = Command::new(&python);
    command
        .arg("run.py")
        .arg("--host")
        .arg("127.0.0.1")
        .arg("--port")
        .arg("0")
        .current_dir(&sidecar_dir);

    // Send output to a log file so a full pipe can never block the sidecar.
    match log_file {
        Some(file) => {
            let stderr = file.try_clone().map(Stdio::from).unwrap_or_else(|_| Stdio::null());
            command.stdout(Stdio::from(file)).stderr(stderr);
        }
        None => {
            command.stdout(Stdio::null()).stderr(Stdio::null());
        }
    }

    let mut child = command
        .spawn()
        .map_err(|e| format!("Failed to spawn sidecar: {e}"))?;

    // Poll for runtime file (up to ~15s)
    for _ in 0..30 {
        std::thread::sleep(std::time::Duration::from_millis(500));
        if rt.exists() {
            let content = fs::read_to_string(&rt).map_err(|e| e.to_string())?;
            let v: serde_json::Value =
                serde_json::from_str(&content).map_err(|e| e.to_string())?;
            let port = v["port"].as_u64().unwrap_or(0) as u16;
            let token = v["token"].as_str().unwrap_or("").to_string();
            if port > 0 && !token.is_empty() {
                // Store child so we can kill on exit
                if let Some(state) = app.try_state::<SidecarState>() {
                    *state.child.lock().unwrap() = Some(child);
                } else {
                    // Keep alive by forgetting (dev path)
                    std::mem::forget(child);
                }
                return Ok(RuntimeInfo { port, token });
            }
        }
        // Check if process died
        if let Ok(Some(status)) = child.try_wait() {
            return Err(format!("Sidecar exited early: {status}"));
        }
    }
    let _ = child.kill();
    Err("Timed out waiting for sidecar runtime file".into())
}

#[tauri::command]
fn get_runtime(state: tauri::State<'_, Option<RuntimeInfo>>) -> Result<RuntimeInfo, String> {
    state
        .inner()
        .clone()
        .ok_or_else(|| "Sidecar not started".into())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState {
            child: Mutex::new(None),
        })
        .setup(|app| {
            match spawn_sidecar(app.handle()) {
                Ok(info) => {
                    app.manage(Some(info));
                }
                Err(e) => {
                    eprintln!("[blox] sidecar start failed: {e}");
                    app.manage(None::<RuntimeInfo>);
                }
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_runtime])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                if let Some(state) = window.try_state::<SidecarState>() {
                    if let Ok(mut guard) = state.child.lock() {
                        if let Some(mut child) = guard.take() {
                            let _ = child.kill();
                        }
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
