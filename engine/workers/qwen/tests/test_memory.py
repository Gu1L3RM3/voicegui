from qwen_worker.memory import mem_available_mb


def test_reads_mem_available(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 16000000 kB\nMemAvailable:    5120000 kB\n")
    assert mem_available_mb(meminfo) == 5000


def test_returns_none_when_unknown(tmp_path):
    assert mem_available_mb(tmp_path / "nao-existe") is None
    empty = tmp_path / "vazio"
    empty.write_text("")
    assert mem_available_mb(empty) is None
