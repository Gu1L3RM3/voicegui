//! Glue with Tauri. The logic lives in the library (`voicegui::engine`).

use std::path::PathBuf;
use std::sync::Arc;
use std::thread;

use tauri::{AppHandle, Emitter, Manager, RunEvent, State};
use voicegui::engine::location::engine_spec;
use voicegui::engine::{Config, EngineError, EngineInfo, Supervisor};
use voicegui::exit::{ExitDecision, ExitGate};

const MAIN_WINDOW: &str = "main";
const ENGINE_EXITED: &str = "engine-exited";

struct Engine(Arc<Supervisor>);

#[tauri::command]
async fn engine_info(engine: State<'_, Engine>) -> Result<EngineInfo, EngineError> {
    off_the_ui_thread(&engine, Supervisor::info).await
}

#[tauri::command]
async fn restart_engine(engine: State<'_, Engine>) -> Result<EngineInfo, EngineError> {
    off_the_ui_thread(&engine, Supervisor::restart).await
}

/// Supervisor calls block for up to 30 s: they go to the blocking thread pool.
async fn off_the_ui_thread(
    engine: &Engine,
    call: fn(&Supervisor) -> Result<EngineInfo, EngineError>,
) -> Result<EngineInfo, EngineError> {
    let supervisor = Arc::clone(&engine.0);
    tauri::async_runtime::spawn_blocking(move || call(&supervisor))
        .await
        .unwrap_or_else(|error| {
            Err(EngineError::new(format!(
                "Internal failure while talking to the engine: {error}"
            )))
        })
}

fn start_engine(app: &AppHandle) -> Supervisor {
    // Under `tauri dev` the engine is the one in the repository.
    let dev_root =
        tauri::is_dev().then(|| PathBuf::from(concat!(env!("CARGO_MANIFEST_DIR"), "/..")));
    let app = app.clone();
    let supervisor = Supervisor::new(
        Config::default(),
        move || engine_spec(&|key| std::env::var_os(key), dev_root.as_deref()),
        move |error| {
            eprintln!("{}", error.message);
            if let Err(failure) = app.emit(ENGINE_EXITED, error) {
                eprintln!("Could not notify the interface: {failure}");
            }
        },
    );
    supervisor.start();
    supervisor
}

fn stop_engine(app: &AppHandle) {
    if let Some(engine) = app.try_state::<Engine>() {
        engine.0.shutdown();
    }
}

fn focus_main_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW) {
        // Best effort: on Wayland the compositor decides whether the window comes to the front.
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

pub fn run() {
    let app = tauri::Builder::default()
        // Must be the first plugin: a second instance exits before starting another engine.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            focus_main_window(app)
        }))
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![engine_info, restart_engine])
        .setup(|app| {
            let supervisor = start_engine(app.handle());
            app.manage(Engine(Arc::new(supervisor)));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("could not start VoiceGui");

    let gate = Arc::new(ExitGate::default());
    app.run(move |app, event| match event {
        RunEvent::ExitRequested { code, api, .. } => match gate.request() {
            ExitDecision::Exit => {}
            ExitDecision::KeepWaiting => api.prevent_exit(),
            ExitDecision::StartShutdown => {
                api.prevent_exit();
                // Reopening while the engine is still shutting down must open a new instance.
                tauri_plugin_single_instance::destroy(app);
                let app = app.clone();
                let gate = Arc::clone(&gate);
                thread::spawn(move || {
                    stop_engine(&app);
                    gate.finished();
                    app.exit(code.unwrap_or(0));
                });
            }
        },
        // Safety net for exits that do not go through the request above.
        RunEvent::Exit => stop_engine(app),
        _ => {}
    });
}
