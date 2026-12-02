//! WebKitGTK tweaks that must apply before GTK starts.

use std::ffi::OsString;

pub const DMABUF_VARIABLE: &str = "WEBKIT_DISABLE_DMABUF_RENDERER";

/// Value to set in [`DMABUF_VARIABLE`], or `None` if the user already chose one.
pub fn dmabuf_override(current: Option<OsString>) -> Option<&'static str> {
    // The DMA-BUF renderer leaves the window blank on many NVIDIA machines under Wayland.
    current.is_none().then_some("1")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn disables_dmabuf_renderer_when_unset() {
        assert_eq!(dmabuf_override(None), Some("1"));
    }

    #[test]
    fn respects_user_choice_even_when_zero_or_empty() {
        assert_eq!(dmabuf_override(Some("0".into())), None);
        assert_eq!(dmabuf_override(Some("".into())), None);
    }
}
