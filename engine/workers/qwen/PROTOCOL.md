# Voice worker protocol (version 1)

The adapter `voicegui.adapters.tts.QwenWorkerEngine` starts `<worker_python> -u <worker_dir>/worker.py`, with
`cwd = worker_dir`, and talks over **JSON lines** (one object per line, ASCII with `\\uXXXX` escapes) on stdin/stdout.

- The protocol descriptor is a copy of the original stdout. fd 1 and `sys.stdout` point to stderr, and fd 0
  to `/dev/null`: libraries and subprocesses can neither pollute the output nor consume the input.
- stderr is free-form logging (the adapter forwards it to the `voicegui.tts.worker` log).
- One request runs at a time, in arrival order. A separate thread reads stdin, so `cancel` and the end of
  stdin are seen during generation.
- End of stdin (EOF) or `shutdown`: the running request is cancelled and the process exits with code 0, at most
  2 s later, even if generation or loading does not react.
- Invalid lines, or lines without an integer `id`, are ignored (with a warning on stderr).

## Worker → engine

First line, before importing torch:

```json
{"event":"hello","protocol":1,"pid":1234}
```

One response per request, with the same `id`:

```json
{"id":1,"ok":true, "...": "fields of the request"}
{"id":1,"ok":false,"code":"bad_output","detail":"text for the log","fatal":false}
```

`code` is an `ErrorCode` value. `fatal:true` means the process is no longer trustworthy: it exits with
code 1 after answering, and the adapter starts another one on the next request.

## Engine → worker

### `load`

```json
{"op":"load","id":1}
```

Runs the checks (MemAvailable >= 3000 MB, model files in the cache, GPU lock, CUDA, free VRAM
>= 3800 MB), caps the VRAM fraction at 0.85 and loads the model (sdpa; bf16, else fp16, else fp32; running out of
memory does not try the next one). Does nothing if already loaded.

Result: `device`, `dtype`, `load_s`, `timings_s` (`model_files`, `torch_and_cuda`, `weights`),
`mem_available_mb`, `vram_free_mb`.

### `synthesize`

```json
{"op":"synthesize","id":2,"text":"Hello!","language":"english","reference_wav":"/abs/ref.wav",
 "reference_text":"Transcript of the reference.","seed":42,"output":"/abs/output.wav"}
```

`language` is `Language.model_name`. Loads the model if needed. Result: `sample_rate`, `duration_s` and
`stats` (`seconds`, `rtf`, `new_tokens`, `max_new_tokens`, `prompt_cached`, `vram_peak_alloc_mb`,
`vram_peak_reserved_mb`, `rss_peak_mb`). The output is a 16-bit PCM mono WAV at the model rate, written
atomically; on error it is neither created nor changed.

- The cloning prompt (ICL mode) is cached by a hash of the reference bytes + transcript (up to 8 entries).
- `max_new_tokens` is proportional to the text, at most 900 (72 s). Hitting the cap, an implausible duration,
  silence or degenerate sampling give `bad_output`. The worker does not retry.

### `cancel`

```json
{"op":"cancel","id":2}
```

No response of its own: request `id` (running or queued) answers `cancelled`. Generation is stopped by a
forward pre-hook on `model.model.talker`, at the next step; the model stays loaded and usable. Loading the
weights and the final decoding cannot be interrupted: if there is no answer within the grace period, the
adapter kills the process.

### `shutdown`

```json
{"op":"shutdown"}
```

## Error codes

| Code | When | fatal |
|---|---|---|
| `low_memory` | MemAvailable < 3000 MB on load; `MemoryError` | only for a `MemoryError` during generation |
| `model_missing` | model missing or incomplete in the Hugging Face cache | no |
| `gpu_unavailable` | no CUDA | no |
| `gpu_busy` | GPU lock taken or not enough free VRAM | no |
| `out_of_memory` | out of VRAM (or GPU too small) | yes |
| `invalid_audio` | reference missing or unreadable | no |
| `empty_text`, `empty_transcript` | empty text | no |
| `bad_output` | broken audio (worth trying another seed) | no |
| `cancelled` | request cancelled | no |
| `worker_failed` | any other failure | yes, if the exception came from the library or was unexpected |

The adapter terminates the process after any **load** failure, to free VRAM and the lock.

## GPU lock

An optional file lock shared with other GPU-heavy programs: `VOICEGUI_GPU_LOCK`, by default
`~/.cache/callboring/heavy.lock`. It only applies if the file exists; it is never created or changed.
It is held (exclusive flock) while the model is loaded.
