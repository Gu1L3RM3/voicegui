<div align="center">

<img src="assets/voicegui.svg" width="96" alt="VoiceGui logo">

# VoiceGui

**A local voice cloning studio for Linux and Windows.**
Record or upload a few seconds of someone speaking, type any text, and hear it in that voice.
Everything runs on your own computer: no account, no cloud, no upload.

English · Português (switch inside the app)

</div>

![VoiceGui studio: voices on the left, the text to speak in the middle, and the original voice mirrored above the clone at the bottom](docs/screenshots/studio.png)

> [!IMPORTANT]
> Only clone your own voice or the voice of someone who gave you clear permission. VoiceGui asks you to
> confirm this every time you create a voice.

## What it does

- **Create a voice** from an audio file (WAV, MP3, M4A, OGG, Opus, FLAC, WebM, AIFF, WMA, MP4, MKV) or by
  recording from your microphone. VoiceGui suggests the best 3–30 s segment and transcribes it automatically.
- **Speak any text** (up to 10,000 characters) in 10 languages: English, Portuguese, Spanish, French, German,
  Italian, Japanese, Korean, Chinese and Russian. Long texts are split into natural chunks and stitched back
  together with pauses.
- **Compare** the original voice and the clone side by side: the reference waveform sits on top, the generated
  speech is mirrored below it.
- **Adjust the speed** (0.75×–1.5×) and **export** as WAV, MP3, FLAC, OGG (Opus) or M4A (AAC).
- **Keep a history** of everything you generated; reuse a text or regenerate it with another seed.
- **Share voices** as `.voicegui` files (the reference clip, its transcript and metadata) and import them on
  another machine.
- **Bilingual interface**: English and Portuguese, switchable at any time from the bottom-left corner. The
  first time, it follows your system language.
- **Works offline**: models are downloaded once at install time; after that the app never touches the network.

## Screenshots

| Generating speech | Playing the result |
|---|---|
| ![Speech being generated part by part, with the clone waveform filling in](docs/screenshots/generating.png) | ![The generated speech playing below the original voice](docs/screenshots/player.png) |

| Creating a voice: audio | Creating a voice: choosing the segment |
|---|---|
| ![The "Create a voice" dialog: upload a file or record from the microphone](docs/screenshots/new-voice-record.png) | ![Choosing a segment of the uploaded audio on its waveform](docs/screenshots/new-voice-segment.png) |

| First-run diagnostics | Portuguese interface |
|---|---|
| ![The diagnostics dialog checking GPU, model, ffmpeg, microphone and transcription](docs/screenshots/diagnostics.png) | ![The same studio with the interface in Portuguese](docs/screenshots/studio-pt.png) |

## How it works

```mermaid
flowchart LR
    UI["Interface<br/>React + TypeScript"] -- "HTTP on 127.0.0.1<br/>(token)" --> Engine
    Shell["Desktop shell<br/>Tauri (Rust)"] -- "starts and supervises" --> Engine
    Shell -. "hosts" .-> UI
    Engine["Engine<br/>Python + FastAPI"] -- "JSON lines<br/>stdin/stdout" --> Worker["TTS worker<br/>Qwen3-TTS 0.6B + PyTorch"]
    Engine --> Tools["ffmpeg · PipeWire / PortAudio<br/>faster-whisper"]
```

| Part | Folder | Role |
|---|---|---|
| Desktop shell | `src-tauri/` | Native window; starts the engine, watches it, and makes sure no process is left behind. |
| Interface | `ui/` | The studio: voices, text, player, history, the "Create a voice" flow and diagnostics. |
| Engine | `engine/` | Local HTTP API: audio conversion (ffmpeg), recording (PipeWire on Linux, PortAudio on Windows), transcription (faster-whisper), chunking, assembly, storage. |
| TTS worker | `engine/workers/qwen/` | Runs [Qwen3-TTS 0.6B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) in its own Python environment with PyTorch. Loaded on demand and unloaded after 5 idle minutes to free the GPU. |

The worker protocol is documented in [`engine/workers/qwen/PROTOCOL.md`](engine/workers/qwen/PROTOCOL.md) and
the contracts between the parts (process, HTTP API, data formats, environment variables) in
[`contracts/README.md`](contracts/README.md).

## Requirements

- **Linux** with **PipeWire** (`pw-record` and `pactl`) for microphone recording, or **Windows 10/11**.
- **An NVIDIA GPU with CUDA.** About 4 GB of VRAM at peak, 6 GB cards work (tested on an RTX 4050 Laptop
  GPU). See the [measurements](engine/workers/qwen/MEASURE.md).
- **About 3 GB of free RAM** while generating.
- `ffmpeg` and `ffprobe`.
- To build: [`uv`](https://docs.astral.sh/uv/), Node.js 20+ with `npm`, [Rust](https://rustup.rs/) and the
  [Tauri system libraries](https://v2.tauri.app/start/prerequisites/#linux).

On Debian/Ubuntu:

```sh
sudo apt install ffmpeg pipewire-bin pulseaudio-utils \
  libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev \
  libayatana-appindicator3-dev librsvg2-dev
```

## Installation

### From a release (Linux and Windows)

Download the package for your system from the [releases page](https://github.com/Gu1L3RM3/voicegui/releases).
It holds the app and the engine; its installer prepares the Python environments and downloads the models
(PyTorch with CUDA, the voice model and the transcription model: a few GB) once.

**Linux** (x86_64, Ubuntu 22.04 or newer):

```sh
sudo apt install libwebkit2gtk-4.1-0 ffmpeg pipewire-bin pulseaudio-utils
curl -LsSf https://astral.sh/uv/install.sh | sh   # if you do not have uv yet
tar -xzf VoiceGui-<version>-linux-x86_64.tar.gz
VoiceGui-<version>-linux-x86_64/install.sh
```

**Windows** (10/11, x86_64): extract `VoiceGui-<version>-windows-x86_64.zip` and double-click `install.cmd`.
It installs [uv](https://docs.astral.sh/uv/) and ffmpeg with `winget` when they are missing and adds VoiceGui
to the Start menu. Remove it from *Settings > Apps*.

| What | Linux | Windows |
|---|---|---|
| App | `~/.local/share/voicegui/app` | `%LOCALAPPDATA%\VoiceGui\app` |
| Voices, speech and logs | `~/.local/share/voicegui/data` | `%LOCALAPPDATA%\VoiceGui\data` |

### From source (Linux)

**1. Get the code**

```sh
git clone https://github.com/Gu1L3RM3/voicegui.git
cd voicegui
```

**2. Build and install**

```sh
make install
```

This builds the app, prepares both Python environments and downloads the models: the voice model
(Qwen3-TTS 0.6B, about 2.5 GB, into the Hugging Face cache) and the transcription model (faster-whisper
`small`, about 500 MB). From then on, VoiceGui works offline.

**3. Open it** from your application menu (**VoiceGui**) or run `~/.local/bin/voicegui`.
The first time, a diagnostics dialog checks the GPU, the models, ffmpeg and the microphone, and tells you how to
fix anything that is missing.

| What | Where |
|---|---|
| App | `~/.local/share/voicegui/app` |
| Voices, speech and logs | `~/.local/share/voicegui/data` |
| Launcher | `~/.local/bin/voicegui` |

To remove the app run `make uninstall`. Your voices and generated speech are kept.

## Usage

1. Click **New voice**. Upload a recording, or record 8–15 seconds in a quiet room (a sentence to read aloud is
   provided).
2. Pick the segment to use as the reference. VoiceGui suggests one that starts at the first word and ends at a
   pause.
3. Check the automatic transcript word by word: it tells the model exactly what is said in the clip.
4. Name the voice, confirm you are allowed to use it, and save.
5. Type your text, choose its language and press **Speak** (or `Ctrl+Enter`). The first generation loads the
   model, which takes a few seconds; the next ones start right away.
6. Listen, compare it with the original, change the speed, and **Export**.

Tips for a convincing clone:

- Use clean audio: one speaker, no music, little background noise or echo.
- 10–15 seconds of natural, continuous speech work better than a longer, noisy clip.
- Write the text in the language you select. The voice keeps its timbre across languages, but the accent
  follows the reference.

## Development

```sh
make setup       # Python and Node dependencies
make check       # engine, worker, interface and Tauri tests
make contracts   # regenerate the OpenAPI schema and the UI types
npx tauri dev    # run the app in development mode
```

**No GPU?** The engine has a demo mode with synthetic audio (`--fake` or `VOICEGUI_FAKE=1`), and the
interface has its own in-memory fake engine:

```sh
npm run dev -w ui
# then open http://127.0.0.1:1420/?demo
```

The screenshots above were taken in this demo mode.

### Translations

Interface texts live in [`ui/src/i18n/messages.ts`](ui/src/i18n/messages.ts); texts that come from the engine
(error messages, diagnostics, language names) live in [`engine/src/voicegui/i18n.py`](engine/src/voicegui/i18n.py)
and follow the `Accept-Language` header the interface sends. Tests check that both catalogs have the same keys in
every language.

## Privacy and security

- The engine only listens on `127.0.0.1`, and every request needs a random token generated at startup.
- Nothing is sent anywhere: the models run locally and are loaded with Hugging Face offline mode enforced.
- Your voices and generated speech stay in `~/.local/share/voicegui/data`.

## Acknowledgements

- [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) by the Qwen team (Apache-2.0), the model behind the voices.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for transcription.
- [Tauri](https://tauri.app/), [FastAPI](https://fastapi.tiangolo.com/), [React](https://react.dev/) and
  [ffmpeg](https://ffmpeg.org/).

## License

[MIT](LICENSE). The Qwen3-TTS model weights are distributed separately under their own license (Apache-2.0).
