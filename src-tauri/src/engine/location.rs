//! Where the engine is installed and how to start it.

use std::ffi::OsString;
use std::path::{Path, PathBuf};

/// Origins accepted in development: the engine defaults plus the Tauri `devUrl`.
pub const DEV_ALLOWED_ORIGINS: &str =
    "tauri://localhost,http://tauri.localhost,http://localhost:1420,http://127.0.0.1:1420";

/// The engine command, regardless of how it will be run.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EngineSpec {
    pub program: PathBuf,
    pub args: Vec<OsString>,
    pub env: Vec<(OsString, OsString)>,
    pub env_remove: Vec<OsString>,
    pub cwd: Option<PathBuf>,
}

/// Environment variable lookup (injected for the tests).
pub type Environment<'a> = &'a dyn Fn(&str) -> Option<OsString>;

/// Where things go on each system. Both are testable on any machine.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Platform {
    /// `~/.local/share/voicegui/{app,data}`, venv interpreter in `bin/python`.
    Unix,
    /// `%LOCALAPPDATA%\VoiceGui\{app,data}`, venv interpreter in `Scripts\python.exe`.
    Windows,
}

impl Platform {
    pub const CURRENT: Self = if cfg!(windows) {
        Self::Windows
    } else {
        Self::Unix
    };

    fn venv_python(self) -> &'static str {
        match self {
            Self::Unix => "bin/python",
            Self::Windows => "Scripts/python.exe",
        }
    }
}

/// `$VOICEGUI_APP_DIR`, the repository root in development, or the installed location:
/// `~/.local/share/voicegui/app` (Unix) or `%LOCALAPPDATA%\VoiceGui\app` (Windows).
pub fn app_dir(env: Environment, dev_root: Option<&Path>) -> Result<PathBuf, String> {
    app_dir_on(Platform::CURRENT, env, dev_root)
}

/// `$VOICEGUI_DATA_DIR` or the same default as the engine (`default_data_dir` in `settings.py`).
pub fn data_dir(env: Environment) -> Result<PathBuf, String> {
    data_dir_on(Platform::CURRENT, env)
}

/// Builds the command `<app>/engine/.venv/bin/python -m voicegui` (`Scripts\python.exe` on Windows).
pub fn engine_spec(env: Environment, dev_root: Option<&Path>) -> Result<EngineSpec, String> {
    engine_spec_on(Platform::CURRENT, env, dev_root)
}

fn app_dir_on(
    platform: Platform,
    env: Environment,
    dev_root: Option<&Path>,
) -> Result<PathBuf, String> {
    if let Some(dir) = non_empty(env, "VOICEGUI_APP_DIR") {
        return absolute(PathBuf::from(dir));
    }
    match (dev_root, platform) {
        (Some(root), _) => absolute(root.to_path_buf()),
        (None, Platform::Unix) => Ok(home(env)?.join(".local/share/voicegui/app")),
        (None, Platform::Windows) => Ok(local_app_data(env)?.join("VoiceGui").join("app")),
    }
}

fn data_dir_on(platform: Platform, env: Environment) -> Result<PathBuf, String> {
    if let Some(dir) = non_empty(env, "VOICEGUI_DATA_DIR") {
        return absolute(PathBuf::from(dir));
    }
    if platform == Platform::Windows {
        return Ok(local_app_data(env)?.join("VoiceGui").join("data"));
    }
    let base = match non_empty(env, "XDG_DATA_HOME").map(PathBuf::from) {
        Some(base) if base.is_absolute() => base,
        _ => home(env)?.join(".local/share"),
    };
    Ok(base.join("voicegui/data"))
}

fn engine_spec_on(
    platform: Platform,
    env: Environment,
    dev_root: Option<&Path>,
) -> Result<EngineSpec, String> {
    let engine = app_dir_on(platform, env, dev_root)?.join("engine");
    let mut variables: Vec<(OsString, OsString)> = vec![
        // Normal mode never goes online: the models are downloaded at install time.
        ("HF_HUB_OFFLINE".into(), "1".into()),
        ("PYTHONUNBUFFERED".into(), "1".into()),
        ("VOICEGUI_DATA_DIR".into(), data_dir_on(platform, env)?.into()),
    ];
    if dev_root.is_some() && non_empty(env, "VOICEGUI_ALLOWED_ORIGINS").is_none() {
        variables.push((
            "VOICEGUI_ALLOWED_ORIGINS".into(),
            DEV_ALLOWED_ORIGINS.into(),
        ));
    }
    Ok(EngineSpec {
        // No `canonicalize`: the venv symlink is what activates the environment.
        program: engine.join(".venv").join(platform.venv_python()),
        args: vec!["-m".into(), "voicegui".into()],
        env: variables,
        // A PYTHONPATH from the user's terminal must not leak into the engine environment.
        env_remove: vec!["PYTHONHOME".into(), "PYTHONPATH".into()],
        // `python -m` puts the current directory on `sys.path`: it must be a known place.
        cwd: Some(engine),
    })
}

fn non_empty(env: Environment, key: &str) -> Option<OsString> {
    env(key).filter(|value| !value.is_empty())
}

fn home(env: Environment) -> Result<PathBuf, String> {
    non_empty(env, "HOME")
        .map(PathBuf::from)
        .filter(|home| home.is_absolute())
        .ok_or_else(|| "The HOME variable is not set to an absolute path.".to_owned())
}

/// `%LOCALAPPDATA%`, as Windows sets it for every user session.
fn local_app_data(env: Environment) -> Result<PathBuf, String> {
    non_empty(env, "LOCALAPPDATA")
        .map(PathBuf::from)
        .ok_or_else(|| "The LOCALAPPDATA variable is not set.".to_owned())
}

fn absolute(path: PathBuf) -> Result<PathBuf, String> {
    std::path::absolute(&path)
        .map_err(|error| format!("Invalid path ({}): {error}", path.display()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn env(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Option<OsString> {
        let map: HashMap<String, OsString> = pairs
            .iter()
            .map(|(k, v)| (k.to_string(), OsString::from(v)))
            .collect();
        move |key: &str| map.get(key).cloned()
    }

    fn value<'a>(spec: &'a EngineSpec, key: &str) -> Option<&'a str> {
        spec.env
            .iter()
            .find(|(k, _)| k == key)
            .and_then(|(_, v)| v.to_str())
    }

    #[test]
    fn installed_app_dir_is_under_home() {
        let env = env(&[("HOME", "/home/ana")]);
        assert_eq!(
            app_dir_on(Platform::Unix, &env, None).unwrap(),
            PathBuf::from("/home/ana/.local/share/voicegui/app")
        );
    }

    #[test]
    fn app_dir_ignores_xdg_data_home_as_the_contract_fixes_the_path() {
        let env = env(&[("HOME", "/home/ana"), ("XDG_DATA_HOME", "/dados")]);
        assert_eq!(
            app_dir_on(Platform::Unix, &env, None).unwrap(),
            PathBuf::from("/home/ana/.local/share/voicegui/app")
        );
    }

    #[test]
    fn variable_wins_over_development_root() {
        let env = env(&[("HOME", "/home/ana"), ("VOICEGUI_APP_DIR", "/opt/vg")]);
        assert_eq!(
            app_dir_on(Platform::Unix, &env, Some(Path::new("/repo"))).unwrap(),
            PathBuf::from("/opt/vg")
        );
    }

    #[test]
    fn empty_variable_is_ignored() {
        let env = env(&[("HOME", "/home/ana"), ("VOICEGUI_APP_DIR", "")]);
        assert_eq!(
            app_dir_on(Platform::Unix, &env, Some(Path::new("/repo"))).unwrap(),
            PathBuf::from("/repo")
        );
    }

    #[test]
    fn relative_app_dir_becomes_absolute() {
        let env = env(&[("VOICEGUI_APP_DIR", "algum/lugar")]);
        let dir = app_dir_on(Platform::Unix, &env, None).unwrap();
        assert!(dir.is_absolute(), "{dir:?}");
        assert!(dir.ends_with("algum/lugar"));
    }

    #[test]
    fn missing_or_relative_home_is_an_error() {
        assert!(app_dir_on(Platform::Unix, &env(&[]), None).is_err());
        assert!(app_dir_on(Platform::Unix, &env(&[("HOME", "")]), None).is_err());
        assert!(app_dir_on(Platform::Unix, &env(&[("HOME", "relativo")]), None).is_err());
        assert!(data_dir_on(Platform::Unix, &env(&[])).is_err());
    }

    #[test]
    fn data_dir_follows_the_engine_default() {
        assert_eq!(
            data_dir_on(Platform::Unix, &env(&[("HOME", "/home/ana")])).unwrap(),
            PathBuf::from("/home/ana/.local/share/voicegui/data")
        );
        assert_eq!(
            data_dir_on(Platform::Unix, &env(&[("HOME", "/home/ana"), ("XDG_DATA_HOME", "/dados")])).unwrap(),
            PathBuf::from("/dados/voicegui/data")
        );
        // XDG specification: a relative path is ignored.
        assert_eq!(
            data_dir_on(Platform::Unix, &env(&[("HOME", "/home/ana"), ("XDG_DATA_HOME", "rel")])).unwrap(),
            PathBuf::from("/home/ana/.local/share/voicegui/data")
        );
        assert_eq!(
            data_dir_on(Platform::Unix, &env(&[("HOME", "/home/ana"), ("VOICEGUI_DATA_DIR", "/x")])).unwrap(),
            PathBuf::from("/x")
        );
    }

    #[test]
    fn spec_runs_the_venv_python_by_absolute_path() {
        let spec = engine_spec_on(Platform::Unix, &env(&[("HOME", "/home/ana")]), None).unwrap();
        let app = Path::new("/home/ana/.local/share/voicegui/app");
        assert_eq!(spec.program, app.join("engine/.venv/bin/python"));
        assert_eq!(spec.args, ["-m", "voicegui"]);
        assert_eq!(spec.cwd, Some(app.join("engine")));
        assert_eq!(value(&spec, "HF_HUB_OFFLINE"), Some("1"));
        assert_eq!(
            value(&spec, "VOICEGUI_DATA_DIR"),
            Some("/home/ana/.local/share/voicegui/data")
        );
        assert_eq!(value(&spec, "PYTHONUNBUFFERED"), Some("1"));
        assert!(spec.env_remove.contains(&"PYTHONHOME".into()));
        assert!(spec.env_remove.contains(&"PYTHONPATH".into()));
        assert_eq!(value(&spec, "VOICEGUI_ALLOWED_ORIGINS"), None);
    }

    #[test]
    fn development_spec_accepts_the_dev_server_origin() {
        let spec = engine_spec_on(Platform::Unix, &env(&[("HOME", "/home/ana")]), Some(Path::new("/repo"))).unwrap();
        assert_eq!(spec.program, PathBuf::from("/repo/engine/.venv/bin/python"));
        assert_eq!(
            value(&spec, "VOICEGUI_ALLOWED_ORIGINS"),
            Some(DEV_ALLOWED_ORIGINS)
        );
    }

    #[test]
    fn development_keeps_origins_chosen_by_the_user() {
        let env = env(&[
            ("HOME", "/home/ana"),
            ("VOICEGUI_ALLOWED_ORIGINS", "http://x"),
        ]);
        let spec = engine_spec_on(Platform::Unix, &env, Some(Path::new("/repo"))).unwrap();
        // The variable is inherited by the process; we do not overwrite it.
        assert_eq!(value(&spec, "VOICEGUI_ALLOWED_ORIGINS"), None);
    }

    #[test]
    fn windows_installs_under_local_app_data() {
        let env = env(&[("LOCALAPPDATA", "/local"), ("HOME", "/ignored")]);
        let app = Path::new("/local/VoiceGui/app");
        assert_eq!(app_dir_on(Platform::Windows, &env, None).unwrap(), app);
        assert_eq!(
            data_dir_on(Platform::Windows, &env).unwrap(),
            PathBuf::from("/local/VoiceGui/data")
        );
        let spec = engine_spec_on(Platform::Windows, &env, None).unwrap();
        assert_eq!(spec.program, app.join("engine/.venv/Scripts/python.exe"));
        assert_eq!(spec.cwd, Some(app.join("engine")));
        assert_eq!(
            value(&spec, "VOICEGUI_DATA_DIR"),
            Some("/local/VoiceGui/data")
        );
    }

    #[test]
    fn windows_without_local_app_data_is_an_error() {
        assert!(app_dir_on(Platform::Windows, &env(&[("HOME", "/h")]), None).is_err());
        assert!(data_dir_on(Platform::Windows, &env(&[])).is_err());
    }
}
