"""Runs the local engine: python -m voicegui."""

import argparse
import json
import logging
import socket
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from .api.app import create_app
from .composition import build_container
from .settings import Settings

_VERSION = "0.1.1"


def _arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="voicegui")
    parser.add_argument("--fake", action="store_true", default=None)
    parser.add_argument("--port", type=int)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--ui-dir", type=Path)
    parser.add_argument("--no-stdin-watch", action="store_true")
    return parser.parse_args(argv)


def _logging(data_dir: Path) -> None:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(
        logs / "engine.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    stderr = logging.StreamHandler(sys.stderr)
    stderr.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[stderr, file_handler], force=True)


def _watch_stdin(server: uvicorn.Server) -> None:
    try:
        while sys.stdin.buffer.read(8192):
            pass
    finally:
        server.should_exit = True


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    settings = Settings.from_env(
        fake=args.fake, port=args.port, data_dir=args.data_dir, ui_dir=args.ui_dir
    )
    _logging(settings.data_dir)
    container = build_container(settings)
    server = uvicorn.Server(
        uvicorn.Config(create_app(container, settings), host="127.0.0.1", log_config=None)
    )
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", settings.port))
    listener.listen(2048)
    port = listener.getsockname()[1]
    if not args.no_stdin_watch:
        threading.Thread(target=_watch_stdin, args=(server,), name="stdin", daemon=True).start()
    print(
        json.dumps(
            {"event": "ready", "port": port, "token": settings.token, "version": _VERSION},
            separators=(",", ":"),
        ),
        flush=True,
    )
    try:
        server.run(sockets=[listener])
    finally:
        listener.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
