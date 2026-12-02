// No console window next to the app on Windows (release builds only, so `tauri dev` keeps its logs).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod app;

fn main() {
    #[cfg(target_os = "linux")]
    {
        use voicegui::webkit::{dmabuf_override, DMABUF_VARIABLE};
        // Before any thread exists and before GTK starts.
        if let Some(value) = dmabuf_override(std::env::var_os(DMABUF_VARIABLE)) {
            std::env::set_var(DMABUF_VARIABLE, value);
        }
    }
    app::run();
}
