use serde::Serialize;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindowBuilder};

const PREFERRED_PORT: u16 = 8765;

pub fn resolve_default_backend_dir(
    explicit_project_root: Option<&str>,
    compiled_default: Option<&str>,
    home_dir: Option<&Path>,
) -> PathBuf {
    if let Some(root) = explicit_project_root.map(|s| s.trim()).filter(|s| !s.is_empty()) {
        return PathBuf::from(root).join("backend");
    }
    if let Some(dir) = compiled_default.map(|s| s.trim()).filter(|s| !s.is_empty()) {
        return PathBuf::from(dir);
    }
    if let Some(h) = home_dir {
        return h.join("PatentPortfolioManager").join("backend");
    }
    PathBuf::from("backend")
}

pub fn default_backend_dir() -> PathBuf {
    let explicit_project_root = std::env::var("PPM_PROJECT_ROOT").ok();
    let home = std::env::var("HOME").ok().map(PathBuf::from);
    resolve_default_backend_dir(
        explicit_project_root.as_deref(),
        option_env!("PPM_DEFAULT_BACKEND_DIR"),
        home.as_deref(),
    )
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct LauncherStatus {
    pub state: String, // "starting" | "ready" | "external_drive_disconnected" | "startup_error"
    pub app_url: Option<String>,
    pub port: Option<u16>,
    pub port_warning: Option<String>,
    pub db_path: String,
    pub db_exists: bool,
    pub expected_backend_path: String,
    pub message: String,
    pub detail: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RuntimePaths {
    pub backend_dir: PathBuf,
    pub uvicorn_bin: PathBuf,
    pub frontend_dist: PathBuf,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RuntimeResolveError {
    ExternalDriveDisconnected {
        expected_path: PathBuf,
        message: String,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum NavigationDecision {
    AllowInApp,
    OpenSystemBrowser,
    Block,
}

struct BackendInner {
    status: LauncherStatus,
    child: Option<Child>,
    generation: u64,
}

#[derive(Clone)]
pub struct BackendState {
    inner: Arc<Mutex<BackendInner>>,
}

impl BackendState {
    pub fn new() -> Self {
        let (db_path, db_exists) = inspect_internal_db_path();
        Self {
            inner: Arc::new(Mutex::new(BackendInner {
                status: LauncherStatus {
                    state: "starting".to_string(),
                    app_url: None,
                    port: None,
                    port_warning: None,
                    db_path,
                    db_exists,
                    expected_backend_path: default_backend_dir().to_string_lossy().to_string(),
                    message: "Initializing local backend on 127.0.0.1...".to_string(),
                    detail: None,
                },
                child: None,
                generation: 0,
            })),
        }
    }

    pub fn snapshot(&self) -> LauncherStatus {
        let guard = self.inner.lock().expect("backend state poisoned");
        guard.status.clone()
    }

    pub fn shutdown_backend(&self) {
        let mut guard = self.inner.lock().expect("backend state poisoned");
        guard.generation += 1;
        if let Some(mut child) = guard.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

pub fn inspect_internal_db_path() -> (String, bool) {
    if let Ok(explicit) = std::env::var("PPM_DB_PATH") {
        let clean = explicit.trim();
        if !clean.is_empty() {
            let p = PathBuf::from(clean);
            let exists = p.is_file();
            return (p.to_string_lossy().to_string(), exists);
        }
    }
    let home = std::env::var("HOME").unwrap_or_else(|_| "/Users".to_string());
    let db = PathBuf::from(home)
        .join("Library")
        .join("Application Support")
        .join("PatentPortfolioManager")
        .join("db")
        .join("patents.db");
    let exists = db.is_file();
    (db.to_string_lossy().to_string(), exists)
}

pub fn resolve_runtime_paths_with_candidates(
    explicit_backend_dir: Option<&str>,
    app_support_backend_dir: Option<&Path>,
    external_backend_dir: &Path,
) -> Result<RuntimePaths, RuntimeResolveError> {
    let build_if_valid = |dir: &Path| -> Option<RuntimePaths> {
        let uvicorn = dir.join(".venv").join("bin").join("uvicorn");
        if dir.is_dir() && uvicorn.is_file() {
            let dist = std::env::var("PPM_FRONTEND_DIST")
                .ok()
                .filter(|v| !v.trim().is_empty())
                .map(PathBuf::from)
                .unwrap_or_else(|| {
                    dir.parent()
                        .map(|p| p.join("frontend").join("dist"))
                        .unwrap_or_else(|| PathBuf::from("frontend/dist"))
                });
            return Some(RuntimePaths {
                backend_dir: dir.to_path_buf(),
                uvicorn_bin: uvicorn,
                frontend_dist: dist,
            });
        }
        None
    };

    if let Some(raw) = explicit_backend_dir.map(|s| s.trim()).filter(|s| !s.is_empty()) {
        let candidate = Path::new(raw);
        return build_if_valid(candidate).ok_or_else(|| RuntimeResolveError::ExternalDriveDisconnected {
            expected_path: candidate.to_path_buf(),
            message: format!(
                "External backend runtime unavailable at '{}'. Your live SQLite database on the Mac internal SSD is untouched and safe.",
                candidate.display()
            ),
        });
    }

    if let Some(app_sup) = app_support_backend_dir {
        if let Some(paths) = build_if_valid(app_sup) {
            return Ok(paths);
        }
    }

    if let Some(paths) = build_if_valid(external_backend_dir) {
        return Ok(paths);
    }

    Err(RuntimeResolveError::ExternalDriveDisconnected {
        expected_path: external_backend_dir.to_path_buf(),
        message: format!(
            "External drive or backend runtime appears disconnected (runtime not found at '{}'). Your live SQLite database on the Mac internal SSD remains intact and safe. Reconnect your external drive (or set PPM_BACKEND_DIR) and click Retry Connection.",
            external_backend_dir.display()
        ),
    })
}

pub fn resolve_runtime_paths() -> Result<RuntimePaths, RuntimeResolveError> {
    let explicit = std::env::var("PPM_BACKEND_DIR").ok();
    let home = std::env::var("HOME").ok().map(PathBuf::from);
    let app_sup_backend = home.map(|h| {
        h.join("Library")
            .join("Application Support")
            .join("PatentPortfolioManager")
            .join("runtime")
            .join("backend")
    });
    let default_backend = default_backend_dir();
    resolve_runtime_paths_with_candidates(
        explicit.as_deref(),
        app_sup_backend.as_deref(),
        &default_backend,
    )
}

pub fn pick_loopback_port(preferred: u16) -> u16 {
    if preferred > 0 {
        if let Ok(listener) = TcpListener::bind(("127.0.0.1", preferred)) {
            drop(listener);
            return preferred;
        }
    }
    let listener = TcpListener::bind(("127.0.0.1", 0)).expect("failed to bind loopback ephemeral port");
    let port = listener.local_addr().expect("no local addr").port();
    drop(listener);
    port
}

pub fn probe_loopback_health(port: u16) -> bool {
    let addr = format!("127.0.0.1:{}", port);
    let Ok(sock_addr) = addr.parse() else {
        return false;
    };
    let Ok(mut stream) = TcpStream::connect_timeout(&sock_addr, Duration::from_millis(400)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let req = format!(
        "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",
        port
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 256];
    let Ok(n) = stream.read(&mut buf) else {
        return false;
    };
    let head = String::from_utf8_lossy(&buf[..n]);
    head.starts_with("HTTP/1.1 200") || head.starts_with("HTTP/1.0 200")
}

pub fn append_stderr_bounded(buf: &mut String, chunk: &str, max_bytes: usize) {
    buf.push_str(chunk);
    if buf.len() > max_bytes {
        let mut keep_from = buf.len() - max_bytes;
        while keep_from < buf.len() && !buf.is_char_boundary(keep_from) {
            keep_from += 1;
        }
        *buf = buf.split_off(keep_from);
    }
}

fn is_same_app_loopback_http(parsed: &Url, app_port: Option<u16>) -> bool {
    if !parsed.scheme().eq_ignore_ascii_case("http") {
        return false;
    }
    let host = parsed.host_str().unwrap_or("").to_ascii_lowercase();
    if !matches!(host.as_str(), "127.0.0.1" | "localhost" | "[::1]") {
        return false;
    }
    match app_port {
        Some(expected_port) => parsed.port_or_known_default() == Some(expected_port),
        None => false,
    }
}

pub fn build_port_fallback_warning(preferred: u16, active: u16) -> Option<String> {
    if active == preferred {
        return None;
    }
    Some(format!(
        "Port {} was already in use at launch (another copy of Patent Portfolio Manager may be running). Running on fallback port {} instead; Google Calendar sign-in expects http://127.0.0.1:{}/api/calendar/auth/callback and won't work until port {} is free and you relaunch.",
        preferred, active, preferred, preferred
    ))
}

pub fn is_navigation_allowed(raw_url: &str, app_port: Option<u16>) -> NavigationDecision {
    if raw_url == "about:blank" {
        return NavigationDecision::AllowInApp;
    }
    let Ok(parsed) = Url::parse(raw_url) else {
        return NavigationDecision::Block;
    };
    let scheme = parsed.scheme().to_ascii_lowercase();
    if scheme == "tauri" {
        return NavigationDecision::AllowInApp;
    }
    if scheme == "http" {
        let host = parsed.host_str().unwrap_or("").to_ascii_lowercase();
        if host == "tauri.localhost" || is_same_app_loopback_http(&parsed, app_port) {
            return NavigationDecision::AllowInApp;
        }
        return NavigationDecision::Block;
    }
    if scheme == "https" {
        let host = parsed.host_str().unwrap_or("").to_ascii_lowercase();
        if host == "accounts.google.com" && parsed.path().starts_with("/o/oauth2/v2/auth") {
            return NavigationDecision::OpenSystemBrowser;
        }
    }
    NavigationDecision::Block
}

pub fn classify_new_window_url(raw_url: &str, app_port: Option<u16>) -> NavigationDecision {
    let Ok(parsed) = Url::parse(raw_url) else {
        return NavigationDecision::Block;
    };
    let scheme = parsed.scheme().to_ascii_lowercase();
    if scheme == "https" {
        if let Some(host) = parsed.host_str() {
            if !host.is_empty() {
                return NavigationDecision::OpenSystemBrowser;
            }
        }
        return NavigationDecision::Block;
    }
    if scheme == "http" && is_same_app_loopback_http(&parsed, app_port) {
        return NavigationDecision::OpenSystemBrowser;
    }
    NavigationDecision::Block
}

fn open_in_system_browser(url: &str) {
    let _ = Command::new("/usr/bin/open").arg(url).spawn();
}

fn launch_backend_async(app_handle: AppHandle, state: BackendState) {
    state.shutdown_backend();

    let (db_path, db_exists) = inspect_internal_db_path();
    let generation = {
        let mut guard = state.inner.lock().expect("backend state poisoned");
        guard.generation += 1;
        guard.status = LauncherStatus {
            state: "starting".to_string(),
            app_url: None,
            port: None,
            port_warning: None,
            db_path: db_path.clone(),
            db_exists,
            expected_backend_path: std::env::var("PPM_BACKEND_DIR")
                .unwrap_or_else(|_| default_backend_dir().to_string_lossy().to_string()),
            message: "Starting local Python + SQLite engine on 127.0.0.1...".to_string(),
            detail: None,
        };
        guard.generation
    };

    let paths = match resolve_runtime_paths() {
        Ok(p) => p,
        Err(RuntimeResolveError::ExternalDriveDisconnected { expected_path, message }) => {
            let mut guard = state.inner.lock().expect("backend state poisoned");
            if guard.generation == generation {
                guard.status = LauncherStatus {
                    state: "external_drive_disconnected".to_string(),
                    app_url: None,
                    port: None,
                    port_warning: None,
                    db_path,
                    db_exists,
                    expected_backend_path: expected_path.to_string_lossy().to_string(),
                    message,
                    detail: None,
                };
            }
            return;
        }
    };

    let preferred = std::env::var("PPM_APP_PORT")
        .ok()
        .and_then(|v| v.parse::<u16>().ok())
        .unwrap_or(PREFERRED_PORT);
    let port = pick_loopback_port(preferred);
    let port_warning = build_port_fallback_warning(preferred, port);
    let app_url = format!("http://127.0.0.1:{}", port);

    let mut cmd = Command::new(&paths.uvicorn_bin);
    cmd.current_dir(&paths.backend_dir)
        .args([
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            &port.to_string(),
        ])
        .env("PPM_APP_PORT", port.to_string())
        .env("PPM_PREFERRED_PORT", preferred.to_string())
        .env("PPM_PARENT_PID", std::process::id().to_string())
        .env("PPM_FRONTEND_DIST", &paths.frontend_dist)
        .env("PPM_NO_BROWSER", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());

    if let Some(ref warning) = port_warning {
        cmd.env("PPM_PORT_FALLBACK_WARNING", warning);
    } else {
        cmd.env_remove("PPM_PORT_FALLBACK_WARNING");
    }

    if let Some(project_root) = paths.backend_dir.parent() {
        let ext_toolchains = project_root.join(".toolchains");
        let ext_tmp = ext_toolchains.join("tmp");
        if ext_tmp.is_dir() || ext_toolchains.is_dir() {
            let _ = std::fs::create_dir_all(&ext_tmp);
            cmd.env("TMPDIR", &ext_tmp)
                .env("TEMP", &ext_tmp)
                .env("TMP", &ext_tmp);
        }
    }

    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(err) => {
            let mut guard = state.inner.lock().expect("backend state poisoned");
            if guard.generation == generation {
                guard.status = LauncherStatus {
                    state: "startup_error".to_string(),
                    app_url: None,
                    port: None,
                    port_warning: None,
                    db_path,
                    db_exists,
                    expected_backend_path: paths.backend_dir.to_string_lossy().to_string(),
                    message: format!("Failed to spawn local backend server: {}", err),
                    detail: None,
                };
            }
            return;
        }
    };

    let stderr_ring = Arc::new(Mutex::new(String::new()));
    if let Some(mut pipe) = child.stderr.take() {
        let ring = Arc::clone(&stderr_ring);
        std::thread::spawn(move || {
            let mut buf = [0u8; 2048];
            while let Ok(n) = pipe.read(&mut buf) {
                if n == 0 {
                    break;
                }
                let text = String::from_utf8_lossy(&buf[..n]);
                if let Ok(mut g) = ring.lock() {
                    append_stderr_bounded(&mut g, &text, 4000);
                }
            }
        });
    }

    {
        let mut guard = state.inner.lock().expect("backend state poisoned");
        if guard.generation != generation {
            let _ = child.kill();
            let _ = child.wait();
            return;
        }
        guard.child = Some(child);
    }

    std::thread::spawn(move || {
        let deadline = Instant::now() + Duration::from_secs(20);
        loop {
            {
                let mut guard = state.inner.lock().expect("backend state poisoned");
                if guard.generation != generation {
                    return;
                }
                if let Some(child_ref) = guard.child.as_mut() {
                    if let Ok(Some(exit_status)) = child_ref.try_wait() {
                        let stderr_snippet = stderr_ring.lock().map(|s| s.trim().to_string()).unwrap_or_default();
                        guard.child = None;
                        guard.status = LauncherStatus {
                            state: "startup_error".to_string(),
                            app_url: None,
                            port: None,
                            port_warning: None,
                            db_path,
                            db_exists,
                            expected_backend_path: paths.backend_dir.to_string_lossy().to_string(),
                            message: format!(
                                "Local backend exited prematurely ({}). Verify internal-SSD database & dependencies.",
                                exit_status
                            ),
                            detail: if stderr_snippet.is_empty() {
                                None
                            } else {
                                Some(stderr_snippet)
                            },
                        };
                        return;
                    }
                }
            }

            if probe_loopback_health(port) {
                {
                    let mut guard = state.inner.lock().expect("backend state poisoned");
                    if guard.generation != generation {
                        return;
                    }
                    guard.status = LauncherStatus {
                        state: "ready".to_string(),
                        app_url: Some(app_url.clone()),
                        port: Some(port),
                        port_warning: port_warning.clone(),
                        db_path,
                        db_exists,
                        expected_backend_path: paths.backend_dir.to_string_lossy().to_string(),
                        message: format!("Local backend ready at {}", app_url),
                        detail: None,
                    };
                }
                if let Some(win) = app_handle.get_webview_window("main") {
                    if let Ok(parsed) = Url::parse(&app_url) {
                        let _ = win.navigate(parsed);
                    }
                }
                return;
            }

            if Instant::now() >= deadline {
                let stderr_snippet = stderr_ring.lock().map(|s| s.trim().to_string()).unwrap_or_default();
                let mut guard = state.inner.lock().expect("backend state poisoned");
                if guard.generation == generation {
                    if let Some(mut c) = guard.child.take() {
                        let _ = c.kill();
                        let _ = c.wait();
                    }
                    guard.status = LauncherStatus {
                        state: "startup_error".to_string(),
                        app_url: None,
                        port: None,
                        port_warning: None,
                        db_path,
                        db_exists,
                        expected_backend_path: paths.backend_dir.to_string_lossy().to_string(),
                        message: "Timed out waiting for local backend health check on 127.0.0.1.".to_string(),
                        detail: if stderr_snippet.is_empty() {
                            None
                        } else {
                            Some(stderr_snippet)
                        },
                    };
                }
                return;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
    });
}

#[tauri::command]
fn get_launcher_status(state: tauri::State<'_, BackendState>) -> LauncherStatus {
    state.snapshot()
}

#[tauri::command]
fn retry_backend_start(app: AppHandle, state: tauri::State<'_, BackendState>) -> LauncherStatus {
    launch_backend_async(app, state.inner().clone());
    state.snapshot()
}

#[tauri::command]
fn quit_app(app: AppHandle, state: tauri::State<'_, BackendState>) {
    state.shutdown_backend();
    app.exit(0);
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let backend_state = BackendState::new();
    let app = tauri::Builder::default()
        .manage(backend_state.clone())
        .invoke_handler(tauri::generate_handler![
            get_launcher_status,
            retry_backend_start,
            quit_app
        ])
        .setup(move |app| {
            let state_for_nav = app.state::<BackendState>().inner().clone();
            let state_for_popup = state_for_nav.clone();
            let app_handle = app.handle().clone();

            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Patent Portfolio Manager")
                .inner_size(1360.0, 880.0)
                .min_inner_size(1024.0, 680.0)
                .on_navigation(move |url| {
                    let port = state_for_nav.snapshot().port;
                    match is_navigation_allowed(url.as_str(), port) {
                        NavigationDecision::AllowInApp => true,
                        NavigationDecision::OpenSystemBrowser => {
                            open_in_system_browser(url.as_str());
                            false
                        }
                        NavigationDecision::Block => false,
                    }
                })
                .on_new_window(move |url, _features| {
                    let port = state_for_popup.snapshot().port;
                    if let NavigationDecision::OpenSystemBrowser = classify_new_window_url(url.as_str(), port) {
                        open_in_system_browser(url.as_str());
                    }
                    NewWindowResponse::Deny
                })
                .build()?;

            launch_backend_async(app_handle, app.state::<BackendState>().inner().clone());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Patent Portfolio Manager application");

    app.run(move |app_handle, event| {
        if let tauri::RunEvent::Exit = event {
            app_handle.state::<BackendState>().shutdown_backend();
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_dir(name: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let dir = std::env::temp_dir().join(format!("ppm_rust_test_{}_{}", name, nanos));
        fs::create_dir_all(&dir).expect("mkdir");
        dir
    }

    #[test]
    fn test_pick_loopback_port_falls_back_when_occupied() {
        let occupied = TcpListener::bind(("127.0.0.1", 0)).expect("bind occupied");
        let occupied_port = occupied.local_addr().unwrap().port();

        let chosen = pick_loopback_port(occupied_port);
        assert_ne!(chosen, occupied_port);
        assert!(chosen > 0);
        drop(occupied);
    }

    #[test]
    fn test_resolve_runtime_paths_reports_disconnected_external_drive_cleanly() {
        let tmp = make_temp_dir("disconnected");
        let missing_ext = tmp.join("Volumes").join("ExternalSSD").join("PatentPortfolioManager").join("backend");
        let missing_sup = tmp.join("AppSupport").join("runtime").join("backend");

        let res = resolve_runtime_paths_with_candidates(None, Some(&missing_sup), &missing_ext);
        assert!(matches!(
            res,
            Err(RuntimeResolveError::ExternalDriveDisconnected { .. })
        ));
        if let Err(RuntimeResolveError::ExternalDriveDisconnected { expected_path, message }) = res {
            assert_eq!(expected_path, missing_ext);
            assert!(message.contains("internal SSD"));
        }
        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn test_navigation_guard_allows_only_app_loopback_and_google_oauth() {
        assert_eq!(
            is_navigation_allowed("tauri://localhost/index.html", None),
            NavigationDecision::AllowInApp
        );
        assert_eq!(
            is_navigation_allowed("http://127.0.0.1:8765/api/health", Some(8765)),
            NavigationDecision::AllowInApp
        );
        assert_eq!(
            is_navigation_allowed("http://127.0.0.1:9999/", Some(8765)),
            NavigationDecision::Block
        );
        assert_eq!(
            is_navigation_allowed("https://accounts.google.com/o/oauth2/v2/auth?client_id=test", Some(8765)),
            NavigationDecision::OpenSystemBrowser
        );
        assert_eq!(
            is_navigation_allowed("https://evil.example/phish", Some(8765)),
            NavigationDecision::Block
        );
    }

    #[test]
    fn test_append_stderr_bounded_and_about_blank_navigation() {
        assert_eq!(
            is_navigation_allowed("about:blank", Some(8765)),
            NavigationDecision::AllowInApp
        );

        let mut buf = String::new();
        for _ in 0..10 {
            append_stderr_bounded(&mut buf, "⚠️ café — ", 32);
        }
        assert!(buf.len() <= 32);
        assert!(std::str::from_utf8(buf.as_bytes()).is_ok());
    }

    #[test]
    fn test_new_window_classifier_opens_https_and_same_app_loopback_and_blocks_others() {
        assert_eq!(
            classify_new_window_url("http://127.0.0.1:8765/api/documents/1/file", Some(8765)),
            NavigationDecision::OpenSystemBrowser
        );
        assert_eq!(
            classify_new_window_url("http://localhost:8765/api/documents/1/file", Some(8765)),
            NavigationDecision::OpenSystemBrowser
        );
        assert_eq!(
            classify_new_window_url("https://www.uspto.gov/patents/laws", Some(8765)),
            NavigationDecision::OpenSystemBrowser
        );
        assert_eq!(
            classify_new_window_url("http://127.0.0.1:9999/api/documents/1/file", Some(8765)),
            NavigationDecision::Block
        );
        assert_eq!(
            classify_new_window_url("http://127.0.0.1:8765/api/documents/1/file", None),
            NavigationDecision::Block
        );
        assert_eq!(
            classify_new_window_url("http://example.com/insecure", Some(8765)),
            NavigationDecision::Block
        );
        for blocked in [
            "file:///etc/passwd",
            "javascript:alert(1)",
            "data:text/html,hi",
            "ftp://example.com/a",
            "tauri://localhost/index.html",
            "http://tauri.localhost/index.html",
            "about:blank",
        ] {
            assert_eq!(
                classify_new_window_url(blocked, Some(8765)),
                NavigationDecision::Block,
                "Expected block for {}",
                blocked
            );
        }
    }

    #[test]
    fn test_port_fallback_warning_messages() {
        assert_eq!(build_port_fallback_warning(8765, 8765), None);
        let msg = build_port_fallback_warning(8765, 51234).expect("warning expected");
        assert!(msg.contains("another copy"));
        assert!(msg.contains("51234"));
        assert!(msg.contains("Google Calendar"));
    }

    #[test]
    fn test_resolve_default_backend_dir_env_and_neutral_fallback() {
        let home = Path::new("/tmp/test-home");
        assert_eq!(
            resolve_default_backend_dir(
                Some("/Volumes/MyDrive/PPM"),
                Some("/compiled/backend"),
                Some(home)
            ),
            PathBuf::from("/Volumes/MyDrive/PPM/backend")
        );
        assert_eq!(
            resolve_default_backend_dir(Some("   "), Some("/compiled/backend"), Some(home)),
            PathBuf::from("/compiled/backend")
        );
        assert_eq!(
            resolve_default_backend_dir(None, None, Some(home)),
            PathBuf::from("/tmp/test-home/PatentPortfolioManager/backend")
        );
    }
}
