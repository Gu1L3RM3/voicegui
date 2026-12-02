from pathlib import Path

from voicegui.settings import Settings


def test_defaults_generate_a_token_and_use_xdg():
    s = Settings.from_env({"XDG_DATA_HOME": "/x"})
    assert s.data_dir == Path("/x/voicegui/data")
    assert len(s.token) >= 32 and not s.fake and s.port == 0
    assert s.worker_python == s.worker_dir / ".venv/bin/python"


def test_env_and_overrides():
    env = {"VOICEGUI_DATA_DIR": "/d", "VOICEGUI_FAKE": "1", "VOICEGUI_TOKEN": "abc", "VOICEGUI_ALLOWED_ORIGINS": "http://a,http://b"}
    s = Settings.from_env(env, data_dir=Path("/o"), port=8123, fake=None)
    assert (s.data_dir, s.port, s.fake, s.token) == (Path("/o"), 8123, True, "abc")
    assert s.allowed_origins == ("http://a", "http://b")
