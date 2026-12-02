mod app;

use voicegui::webkit::{dmabuf_override, DMABUF_VARIABLE};

fn main() {
    // Before any thread exists and before GTK starts.
    if let Some(value) = dmabuf_override(std::env::var_os(DMABUF_VARIABLE)) {
        std::env::set_var(DMABUF_VARIABLE, value);
    }
    app::run();
}
