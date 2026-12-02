//! The single readiness line the engine prints to stdout.

use serde::Serialize;
use serde_json::Value;
use std::fmt;

/// What the interface needs to talk to the engine.
#[derive(Clone, PartialEq, Eq, Serialize)]
pub struct EngineInfo {
    pub base_url: String,
    pub token: String,
}

/// The token never goes to a log, not even through `{:?}`.
impl fmt::Debug for EngineInfo {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("EngineInfo")
            .field("base_url", &self.base_url)
            .field("token", &"<oculto>")
            .finish()
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Line {
    Ready(EngineInfo),
    /// A line that is not the readiness line (noise from some library).
    Other,
    /// A malformed readiness line. The reason never repeats the line (it may hold the token).
    Invalid(&'static str),
}

pub fn parse_line(line: &str) -> Line {
    let Ok(value) = serde_json::from_str::<Value>(line.trim()) else {
        return Line::Other;
    };
    if value.get("event").and_then(Value::as_str) != Some("ready") {
        return Line::Other;
    }
    let port = value
        .get("port")
        .and_then(Value::as_u64)
        .and_then(|port| u16::try_from(port).ok())
        .filter(|&port| port != 0);
    let Some(port) = port else {
        return Line::Invalid("missing or invalid port");
    };
    match value.get("token").and_then(Value::as_str) {
        Some(token) if !token.is_empty() => Line::Ready(EngineInfo {
            base_url: format!("http://127.0.0.1:{port}"),
            token: token.to_owned(),
        }),
        _ => Line::Invalid("token ausente"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_the_ready_line() {
        let line = r#"{"event":"ready","port":43121,"token":"s3gr3d0","version":"0.1.0"}"#;
        assert_eq!(
            parse_line(line),
            Line::Ready(EngineInfo {
                base_url: "http://127.0.0.1:43121".into(),
                token: "s3gr3d0".into(),
            })
        );
    }

    #[test]
    fn tolerates_surrounding_whitespace_and_extra_fields() {
        let line = "  {\"event\":\"ready\",\"port\":1,\"token\":\"t\",\"novo\":true}\r\n";
        assert!(matches!(parse_line(line), Line::Ready(_)));
    }

    #[test]
    fn ignores_other_output() {
        for line in [
            "",
            "Loading weights…",
            "{\"event\":\"progress\"}",
            "[1,2]",
            "{quebrado",
        ] {
            assert_eq!(parse_line(line), Line::Other, "{line:?}");
        }
    }

    #[test]
    fn rejects_malformed_ready_lines_without_echoing_them() {
        for line in [
            r#"{"event":"ready","token":"secret"}"#,
            r#"{"event":"ready","port":0,"token":"secret"}"#,
            r#"{"event":"ready","port":70000,"token":"secret"}"#,
            r#"{"event":"ready","port":"80","token":"secret"}"#,
            r#"{"event":"ready","port":80}"#,
            r#"{"event":"ready","port":80,"token":""}"#,
        ] {
            match parse_line(line) {
                Line::Invalid(reason) => assert!(!reason.contains("secret")),
                other => panic!("{line} should be invalid: {other:?}"),
            }
        }
    }

    #[test]
    fn serializes_as_the_contract_and_hides_the_token_in_debug() {
        let info = EngineInfo {
            base_url: "http://127.0.0.1:5".into(),
            token: "secret".into(),
        };
        assert_eq!(
            serde_json::to_value(&info).unwrap(),
            serde_json::json!({"base_url": "http://127.0.0.1:5", "token": "secret"})
        );
        assert!(!format!("{info:?}").contains("secret"));
    }
}
