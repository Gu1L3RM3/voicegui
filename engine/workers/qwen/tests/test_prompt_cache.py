from qwen_worker.prompt_cache import PromptCache, prompt_key


def test_key_depends_on_audio_bytes_and_transcript():
    base = prompt_key(b"audio", "texto")
    assert base == prompt_key(b"audio", "texto")
    assert base != prompt_key(b"audio2", "texto")
    assert base != prompt_key(b"audio", "other text")


def test_key_does_not_confuse_the_boundary_between_audio_and_text():
    assert prompt_key(b"ab", "c") != prompt_key(b"a", "bc")


def test_builds_once_per_key():
    calls = []
    cache = PromptCache()
    for _ in range(3):
        value = cache.get("k", lambda: calls.append(1) or ["item"])
    assert value == ["item"] and len(calls) == 1


def test_evicts_the_least_recently_used_entry():
    cache = PromptCache(max_entries=2)
    built = []

    def get(key):
        return cache.get(key, lambda: built.append(key) or key)

    get("a"), get("b"), get("a"), get("c")  # "b" is the least recently used
    get("a"), get("b")
    assert built == ["a", "b", "c", "b"]


def test_failed_build_is_not_cached():
    cache = PromptCache()

    def boom():
        raise ValueError("x")

    try:
        cache.get("k", boom)
    except ValueError:
        pass
    assert cache.get("k", lambda: "ok") == "ok"
