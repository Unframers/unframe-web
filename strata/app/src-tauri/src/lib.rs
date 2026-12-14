//! STRATA desktop shell.
//!
//! Responsibilities are deliberately small:
//! * spawn and supervise the analysis engine (Python, frozen in release builds),
//! * hand the webview the engine's loopback address and per-launch token,
//! * provide native dialogs and a narrowly scoped "write exported playlist" command.
//!
//! The shell never reads or writes audio files and never touches DJ-software databases.

use serde::Serialize;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tauri::{Manager, RunEvent};

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct EngineInfo {
    base_url: String,
    token: String,
}

#[derive(Default)]
struct EngineState {
    info: Option<EngineInfo>,
    child: Option<Child>,
    last_error: Option<String>,
    shutting_down: bool,
}

type Shared = Arc<Mutex<EngineState>>;

fn new_token() -> String {
    let mut buf = [0u8; 32];
    getrandom::getrandom(&mut buf).expect("OS randomness unavailable");
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

/// Command to start the engine.
/// Release: `<Resources>/engine/strata-engine` (PyInstaller onedir output).
/// Dev: `STRATA_ENGINE_CMD` if set, otherwise `../../engine/.venv/bin/python -m strata_engine`.
fn engine_command(app: &tauri::AppHandle) -> Result<Command, String> {
    if let Ok(cmd) = std::env::var("STRATA_ENGINE_CMD") {
        let mut parts = cmd.split_whitespace();
        let prog = parts.next().ok_or("STRATA_ENGINE_CMD is empty")?;
        let mut c = Command::new(prog);
        c.args(parts);
        return Ok(c);
    }
    let exe = if cfg!(windows) { "strata-engine.exe" } else { "strata-engine" };
    if let Ok(res) = app.path().resource_dir() {
        let bundled = res.join("engine").join(exe);
        if bundled.exists() {
            return Ok(Command::new(bundled));
        }
    }
    let engine_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../engine");
    let engine_dir = engine_dir.canonicalize().unwrap_or(engine_dir);
    let py = if cfg!(windows) {
        engine_dir.join(".venv/Scripts/python.exe")
    } else {
        engine_dir.join(".venv/bin/python")
    };
    if py.exists() {
        eprintln!("[strata] dev engine: {} -m strata_engine", py.display());
        let mut c = Command::new(&py);
        c.arg("-m").arg("strata_engine").current_dir(&engine_dir);
        // A stray PYTHONHOME/PYTHONPATH from the user's shell makes the venv load the wrong
        // standard library ("No module named 'encodings'"). The venv must be self-contained.
        for var in ["PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__"] {
            c.env_remove(var);
        }
        return Ok(c);
    }
    Err(format!(
        "Analysis engine not found at {}. Create it: cd engine && python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'",
        py.display()
    ))
}

fn spawn_engine(app: &tauri::AppHandle, state: &Shared) -> Result<(), String> {
    let data_dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&data_dir).map_err(|e| e.to_string())?;
    let token = new_token();
    let mut cmd = engine_command(app)?;
    cmd.arg("--port").arg("0")
        .arg("--data-dir").arg(&data_dir)
        .arg("--watch-stdin")
        .env("STRATA_TOKEN", &token) // via env, never argv: argv is visible to other processes
        .stdin(Stdio::piped())
        .stdout(Stdio::piped());
    if cfg!(debug_assertions) {
        cmd.stderr(Stdio::inherit());
    } else {
        // Launched from Finder there is no terminal: keep the engine's errors in a file.
        let log = std::fs::OpenOptions::new().create(true).append(true).open(data_dir.join("engine.log"));
        cmd.stderr(log.map(Stdio::from).unwrap_or_else(|_| Stdio::null()));
    }
    if cfg!(debug_assertions) {
        cmd.arg("--dev");
    }
    let mut child = cmd.spawn().map_err(|e| format!("could not start engine: {e}"))?;
    let stdout = child.stdout.take().ok_or("engine stdout unavailable")?;
    {
        let mut s = state.lock().unwrap();
        s.child = Some(child);
        s.info = None;
    }

    let st = state.clone();
    thread::spawn(move || {
        let reader = BufReader::new(stdout);
        for line in reader.lines().map_while(Result::ok) {
            if let Some(json) = line.strip_prefix("STRATA_READY ") {
                if let Ok(v) = serde_json::from_str::<serde_json::Value>(json) {
                    if let Some(port) = v.get("port").and_then(|p| p.as_u64()) {
                        let mut s = st.lock().unwrap();
                        s.info = Some(EngineInfo { base_url: format!("http://127.0.0.1:{port}"), token: token.clone() });
                        s.last_error = None;
                    }
                }
            } else {
                println!("[engine] {line}");
            }
        }
    });
    Ok(())
}

/// Restart the engine if it exits unexpectedly (max 3 restarts per 5 minutes).
fn supervise(app: tauri::AppHandle, state: Shared) {
    thread::spawn(move || {
        let mut restarts: Vec<Instant> = Vec::new();
        loop {
            thread::sleep(Duration::from_millis(1000));
            let exited = {
                let mut s = state.lock().unwrap();
                if s.shutting_down {
                    return;
                }
                match s.child.as_mut().map(|c| c.try_wait()) {
                    Some(Ok(Some(status))) => {
                        s.info = None;
                        s.last_error = Some(format!("engine exited ({status})"));
                        true
                    }
                    _ => false,
                }
            };
            if exited {
                restarts.retain(|t| t.elapsed() < Duration::from_secs(300));
                if restarts.len() >= 3 {
                    eprintln!(
                        "engine keeps crashing; giving up.\n\
                         In development this almost always means engine/.venv is broken \
                         (e.g. its Homebrew Python was upgraded or removed). Recreate it:\n  \
                         cd strata/engine && rm -rf .venv && python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'"
                    );
                    return;
                }
                restarts.push(Instant::now());
                if let Err(e) = spawn_engine(&app, &state) {
                    state.lock().unwrap().last_error = Some(e);
                }
            }
        }
    });
}

#[tauri::command]
fn engine_info(state: tauri::State<'_, Shared>) -> Result<Option<EngineInfo>, String> {
    let s = state.lock().unwrap();
    if s.info.is_none() {
        if let Some(e) = &s.last_error {
            return Err(e.clone());
        }
    }
    Ok(s.info.clone())
}

/// Writes an exported playlist to a path the user chose in the native save dialog.
/// Restricted to playlist extensions as defence in depth.
#[tauri::command]
fn write_text_file(path: String, contents: String) -> Result<(), String> {
    let p = PathBuf::from(&path);
    let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase();
    if !matches!(ext.as_str(), "m3u8" | "m3u" | "csv") {
        return Err("Only .m3u8, .m3u and .csv exports can be written".into());
    }
    std::fs::write(&p, contents).map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let state: Shared = Arc::new(Mutex::new(EngineState::default()));
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(state.clone())
        .invoke_handler(tauri::generate_handler![engine_info, write_text_file])
        .setup({
            let state = state.clone();
            move |app| {
                let handle = app.handle().clone();
                if let Err(e) = spawn_engine(&handle, &state) {
                    state.lock().unwrap().last_error = Some(e);
                }
                supervise(handle, state);
                Ok(())
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building STRATA");

    app.run(move |_, event| {
        if let RunEvent::Exit = event {
            let mut s = state.lock().unwrap();
            s.shutting_down = true;
            if let Some(mut c) = s.child.take() {
                drop(c.stdin.take()); // engine exits when stdin closes (--watch-stdin)
                let deadline = Instant::now() + Duration::from_secs(3);
                while Instant::now() < deadline {
                    if let Ok(Some(_)) = c.try_wait() {
                        return;
                    }
                    thread::sleep(Duration::from_millis(50));
                }
                let _ = c.kill();
            }
        }
    });
}
