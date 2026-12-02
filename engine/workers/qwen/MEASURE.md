# Qwen worker: real-GPU smoke test

Measured on 2026-11-26 on an RTX 4050 Laptop (6 GB), with `qwen-tts==0.1.1`, SDPA and bf16.
The process was limited by systemd to 5.5 GB of RAM and 4 GB of swap.

The 16.4 s reference is **synthetic** (Kokoro-82M, pt-BR voice `pf_dora`). No real person's voice was used, and
similarity/accent were not evaluated. The texts were in Portuguese at the time (the smoke script now defaults to
English texts; pass `--language` to change it).

## Command

```sh
cd engine
systemd-run --user --scope -q -p MemoryMax=5500M -p MemorySwapMax=4G \
  uv run python workers/qwen/smoke.py \
  --ref /tmp/voicegui-ml-smoke-ref/ref.wav \
  --ref-text /tmp/voicegui-ml-smoke-ref/ref.txt \
  --out /tmp/voicegui-ml-smoke
```

## Result

The smoke test exited with code 0 and all 20 checks passed.

| Text | Characters | Audio | Wall time | Wall RTF | Board VRAM |
|---|---:|---:|---:|---:|---:|
| short (warm-up) | 18 | 1.36 s | 4.47 s | 3.29 | 3,004 MiB |
| medium | 67 | 3.76 s | 5.11 s | 1.36 | 3,520 MiB |
| long | 264 | 14.80 s | 19.78 s | 1.34 | 3,950 MiB |
| very long | 427 | 24.88 s | 32.90 s | 1.32 | 4,000 MiB |

- First load: 10.71 s (files 0.17 s; torch/CUDA 1.89 s; weights 8.51 s).
- Peak: 4,000 MiB of board VRAM, 2,813 MB allocated by torch and 2,753 MiB of RSS.
- The same seed produced an identical WAV; another seed changed the duration from 3.76 s to 3.92 s.
- Prompt reused from the cache; soft cancellation in 0.074 s and a new generation in the same process.
- Idleness unloaded the model after 10.7 s and brought VRAM back to the 138 MiB baseline; reloading worked.
- `close` during generation, cancellation during load and a busy GPU lock were exercised.
- No child process or GPU process was left at the end.

The raw artifacts (`results.json`, `engine.log` and WAVs) go to the folder passed in `--out` and are not
versioned.

Non-blocking library warnings: `flash-attn` and SoX are not installed. The exercised path uses
SDPA and does not depend on SoX.
