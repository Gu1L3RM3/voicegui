use std::path::Path;

fn main() {
    ensure_frontend_dist();
    tauri_build::build()
}

/// `generate_context!` requires `frontendDist` to exist. In debug builds (`cargo test`
/// on a fresh clone) we create a placeholder page; `tauri build` always builds the interface first,
/// and a release build without the interface still fails.
fn ensure_frontend_dist() {
    let dist = Path::new("../ui/dist");
    println!("cargo:rerun-if-changed=../ui/dist");
    let debug = std::env::var("PROFILE").is_ok_and(|p| p == "debug");
    if debug && !dist.join("index.html").exists() {
        std::fs::create_dir_all(dist).expect("could not create ../ui/dist");
        std::fs::write(
            dist.join("index.html"),
            "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>VoiceGui</title>\
             <p>Interface not built yet: run <code>npm run build -w ui</code>.</p></html>\n",
        )
        .expect("could not create the placeholder page");
    }
}
