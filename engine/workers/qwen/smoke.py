"""Smoke test on a real GPU: the engine adapter driving the real worker.

Run it in the engine environment, with limited memory:

    cd engine && systemd-run --user --scope -q -p MemoryMax=5500M -p MemorySwapMax=4G \
        uv run python workers/qwen/smoke.py --ref REF.wav --ref-text REF.txt --out FOLDER

Covers loading, short/medium/long chunks, seed repeatability, soft cancellation and a new generation, a busy GPU,
idle unloading, reloading, `close` during generation and leftover processes. Writes `results.json`,
`engine.log` and the WAVs to --out. Exits with code 1 if any check fails.
"""

import argparse
import fcntl
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from voicegui.adapters.tts import QwenWorkerEngine
from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import EngineState, Language, SynthesisRequest

HERE = Path(__file__).resolve().parent
LOCK = Path(os.environ.get("VOICEGUI_GPU_LOCK") or Path.home() / ".cache/callboring/heavy.lock")

TEXTS = {
    "short": "Good morning, how are you?",
    "medium": "Tomorrow's meeting was moved to Thursday, at three in the afternoon.",
    "long": (
        "When the sun came up behind the mountains, the whole town began to move. "
        "The baker opened his doors, the children ran to school and the old newsagent arranged "
        "the magazines on the sidewalk, whistling an old song that hardly anyone remembered."
    ),
    "very_long": (
        "In 2026, many people started using voice tools on their own computers, without sending anything "
        "to the internet. The idea is simple: you record a few seconds of speech, write a text and hear the "
        "result within minutes. That helps people who narrate videos, who prepare lessons and who would rather "
        "listen than read. Even so, the usual rule applies: only use someone's voice with that person's "
        "clear permission, and keep a record of it."
    ),
}


class StatsCollector(logging.Handler):
    """Keeps the metrics the adapter logs for each chunk."""

    def __init__(self):
        super().__init__()
        self.stats: list[dict] = []
        self.loads: list[dict] = []

    def emit(self, record):
        if record.msg.startswith("chunk generated") and isinstance(record.args, tuple):
            self.stats.append(record.args[1])
        elif record.msg.startswith("model loaded"):
            self.loads.append(record.args[1])


class Monitor:
    """Samples the whole board's VRAM (nvidia-smi) and the available memory."""

    def __init__(self):
        self._smi = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-lms", "200"],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.now = 0
        self.peak = 0
        self.overall_peak = 0
        self.min_mem_available = 10**9
        threading.Thread(target=self._read, daemon=True).start()
        deadline = time.monotonic() + 10
        while not self.now and time.monotonic() < deadline:
            time.sleep(0.05)

    def _read(self):
        for line in self._smi.stdout:
            if not line.strip().isdigit():
                continue
            self.now = int(line)
            self.peak = max(self.peak, self.now)
            self.overall_peak = max(self.overall_peak, self.now)
            for entry in Path("/proc/meminfo").read_text().splitlines():
                if entry.startswith("MemAvailable"):
                    self.min_mem_available = min(self.min_mem_available, int(entry.split()[1]) // 1024)

    def reset_peak(self):
        self.peak = self.now

    def close(self):
        self._smi.kill()
        self._smi.wait()


SEEN_PIDS: set[int] = set()


def worker_pids() -> list[int]:
    """`worker.py` processes that are children of this process (zombies included)."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if int(fields[1]) == os.getpid():
            command = (entry / "cmdline").read_bytes()
            if b"worker.py" in command or not command:
                found.append(int(entry.name))
    SEEN_PIDS.update(found)
    return found


def gpu_pids() -> list[int]:
    output = subprocess.run(
        ["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [int(line) for line in output.stdout.split() if line.isdigit()]


def lock_is_held(path: Path) -> bool | None:
    if not path.exists():
        return None
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--ref", required=True, type=Path, help="reference voice WAV (use a synthetic voice)"
    )
    parser.add_argument(
        "--ref-text", required=True, type=Path, help="file with the transcript of the reference"
    )
    parser.add_argument("--out", type=Path, help="output folder (default: temporary)")
    parser.add_argument("--worker-python", type=Path, default=HERE / ".venv/bin/python")
    parser.add_argument("--worker-dir", type=Path, default=HERE)
    parser.add_argument("--idle-timeout", type=float, default=10.0)
    parser.add_argument("--language", type=Language, default=Language.EN, help="language of the texts")
    args = parser.parse_args()

    out = (args.out or Path(tempfile.mkdtemp(prefix="voicegui-smoke-"))).resolve()
    out.mkdir(parents=True, exist_ok=True)
    transcript = args.ref_text.read_text(encoding="utf-8").strip()

    collector = StatsCollector()
    to_file = logging.FileHandler(out / "engine.log", mode="w", encoding="utf-8")
    to_file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger = logging.getLogger("voicegui.tts")
    logger.setLevel(logging.INFO)
    logger.addHandler(collector)
    logger.addHandler(to_file)

    report: dict = {"checks": {}, "chunks": []}

    def check(name: str, passed: bool, detail="") -> None:
        report["checks"][name] = bool(passed)
        print(f"[{'ok' if passed else 'FAILED'}] {name} {detail}", flush=True)

    def request(text: str, name: str, seed: int = 1234) -> SynthesisRequest:
        return SynthesisRequest(text, args.language, args.ref, transcript, seed, out / f"{name}.wav")

    monitor = Monitor()
    report["vram_baseline_mib"] = monitor.now
    engine = QwenWorkerEngine(args.worker_python, args.worker_dir, idle_timeout_s=args.idle_timeout)

    def generate(text: str, name: str, seed: int = 1234) -> dict:
        monitor.reset_peak()
        started = time.monotonic()
        result = engine.synthesize(request(text, name, seed), CancelToken())
        wall = time.monotonic() - started
        row = {
            "name": name,
            "chars": len(text),
            "audio_s": round(result.duration_s, 2),
            "wall_s": round(wall, 2),
            "wall_rtf": round(wall / result.duration_s, 2),
            "sample_rate": result.sample_rate,
            "vram_board_peak_mib": monitor.peak,
            **collector.stats[-1],
        }
        report["chunks"].append(row)
        print("   ", json.dumps(row, ensure_ascii=False), flush=True)
        return row

    def background_synthesis(name: str):
        token, outcome = CancelToken(), {}

        def run():
            try:
                engine.synthesize(request(TEXTS["very_long"], name, 99), token)
                outcome["result"] = "ok"
            except DomainError as error:
                outcome["result"] = error.code
            outcome["finished"] = time.monotonic()

        thread = threading.Thread(target=run)
        thread.start()
        return token, outcome, thread

    try:
        check("building starts no process", not worker_pids() and engine.state() is EngineState.UNLOADED)

        print("== load", flush=True)
        monitor.reset_peak()
        started = time.monotonic()
        engine.load(CancelToken())
        report["load_wall_s"] = round(time.monotonic() - started, 2)
        report["load"] = collector.loads[-1]
        report["vram_after_load_mib"] = monitor.now
        pids = worker_pids()
        report["lock_path"] = str(LOCK)
        check("loading leaves the engine ready", engine.state() is EngineState.READY, f"{report['load_wall_s']} s")
        check("a single worker", len(pids) == 1, str(pids))
        check("GPU lock held while the model is loaded", lock_is_held(LOCK) in (True, None))

        print("== chunks", flush=True)
        for name, text in TEXTS.items():
            generate(text, name)

        print("== same seed", flush=True)
        repeat = generate(TEXTS["medium"], "medium_repeated")
        report["same_seed_identical"] = (out / "medium.wav").read_bytes() == (
            out / "medium_repeated.wav"
        ).read_bytes()
        check("voice prompt reused from the cache", repeat["prompt_cached"])
        generate(TEXTS["medium"], "medium_other_seed", seed=4321)

        print("== soft cancellation", flush=True)
        token, outcome, thread = background_synthesis("cancelled")
        time.sleep(4.0)
        state_during = engine.state()
        cancelled_at = time.monotonic()
        token.cancel()
        thread.join(60)
        report["soft_cancel_latency_s"] = round(outcome["finished"] - cancelled_at, 3)
        check("BUSY state during generation", state_during is EngineState.BUSY)
        check("cancellation returns CANCELLED", outcome["result"] == ErrorCode.CANCELLED, str(outcome))
        check(
            "soft cancellation (same process, model loaded)",
            worker_pids() == pids and engine.state() is EngineState.READY,
            f"{report['soft_cancel_latency_s']} s",
        )
        check("nothing written for the cancelled one", not (out / "cancelled.wav").exists())
        after = generate(TEXTS["medium"], "after_cancel")
        check("generates again after cancelling", after["audio_s"] > 1 and worker_pids() == pids)
        report["after_cancel_identical_to_first"] = (out / "medium.wav").read_bytes() == (
            out / "after_cancel.wav"
        ).read_bytes()

        print("== idleness", flush=True)
        idle_started = time.monotonic()
        while (engine.state() is not EngineState.UNLOADED or worker_pids()) and (
            time.monotonic() - idle_started < args.idle_timeout + 30
        ):
            time.sleep(0.2)
        report["idle_unload_after_s"] = round(time.monotonic() - idle_started, 1)
        time.sleep(1.5)
        report["vram_after_idle_mib"] = monitor.now
        check(
            "unloads when idle",
            engine.state() is EngineState.UNLOADED and not worker_pids(),
            f"{report['idle_unload_after_s']} s",
        )
        check("VRAM freed", monitor.now < report["vram_baseline_mib"] + 100, f"{monitor.now} MiB")
        check("GPU lock released", lock_is_held(LOCK) in (False, None))

        print("== reload on demand", flush=True)
        reloaded = generate(TEXTS["short"], "after_idle")
        report["reload_and_generate_wall_s"] = reloaded["wall_s"]
        report["reload"] = collector.loads[-1]
        new_pids = worker_pids()
        check("new worker after idleness", len(new_pids) == 1 and new_pids != pids)

        print("== close during generation", flush=True)
        token, outcome, thread = background_synthesis("closed")
        time.sleep(3.0)
        started = time.monotonic()
        engine.close()
        report["close_during_generation_s"] = round(time.monotonic() - started, 2)
        thread.join(30)
        check("close interrupts with CANCELLED", outcome.get("result") == ErrorCode.CANCELLED, str(outcome))
        check("close leaves no process", not worker_pids(), f"{report['close_during_generation_s']} s")

        print("== cancellation during load", flush=True)
        engine = QwenWorkerEngine(args.worker_python, args.worker_dir)
        token = CancelToken()
        threading.Timer(2.0, token.cancel).start()
        started = time.monotonic()
        try:
            engine.load(token)
            code = None
        except DomainError as error:
            code = error.code
        report["cancel_during_load_s"] = round(time.monotonic() - started - 2.0, 2)
        report["cancel_during_load_state"] = str(engine.state())
        check("cancel the load", code is ErrorCode.CANCELLED, f"{report['cancel_during_load_s']} s after")
        engine.close()
        check("no process after cancelling the load", not worker_pids())

        print("== busy GPU", flush=True)
        busy_lock = out / "busy.lock"
        busy_lock.touch()
        fd = os.open(busy_lock, os.O_RDONLY)
        previous = os.environ.get("VOICEGUI_GPU_LOCK")
        os.environ["VOICEGUI_GPU_LOCK"] = str(busy_lock)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            engine = QwenWorkerEngine(args.worker_python, args.worker_dir)
            try:
                engine.load(CancelToken())
                code = None
            except DomainError as error:
                code = error.code
            check("busy lock becomes GPU_BUSY", code is ErrorCode.GPU_BUSY and not worker_pids(), str(code))
        finally:
            os.close(fd)
            if previous is None:
                os.environ.pop("VOICEGUI_GPU_LOCK")
            else:
                os.environ["VOICEGUI_GPU_LOCK"] = previous
    finally:
        engine.close()
        time.sleep(1.5)
        report["vram_end_mib"] = monitor.now
        report["vram_board_peak_overall_mib"] = monitor.overall_peak
        report["min_mem_available_mib"] = monitor.min_mem_available
        monitor.close()
        left = worker_pids()
        on_gpu = sorted(SEEN_PIDS & set(gpu_pids()))
        alive = sorted(pid for pid in SEEN_PIDS if Path(f"/proc/{pid}").exists())
        report["worker_pids_seen"] = sorted(SEEN_PIDS)
        check(
            "no leftover process",
            not left and not on_gpu and not alive,
            f"children={left} alive={alive} on_gpu={on_gpu}",
        )
        (out / "results.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"results in {out}/results.json", flush=True)

    return 0 if report["checks"] and all(report["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
