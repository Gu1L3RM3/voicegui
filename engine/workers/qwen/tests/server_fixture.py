"""Worker with a backend scripted by the request text, to test the protocol."""

import os
import subprocess
import sys
import time

from qwen_worker import server
from qwen_worker.errors import WorkerError


class ScriptedBackend:
    def load(self, cancelled):
        return {"loaded": True}

    def synthesize(self, params, cancelled):
        text = params["text"]
        if text == "barulho":
            print("library print")
            os.write(1, b"direct write to fd 1\n")
            subprocess.run(["echo", "subprocess talking"], check=True)
        elif text == "ler-stdin":
            return {"echo": f"stdin={sys.stdin.read()!r}"}
        elif text == "ruim":
            raise WorkerError("bad_output", "bad on purpose")
        elif text == "fatal":
            raise WorkerError("out_of_memory", fatal=True)
        elif text == "explode":
            raise ZeroDivisionError()
        elif text == "demorado":
            for _ in range(1000):
                if cancelled():
                    raise WorkerError("cancelled")
                time.sleep(0.02)
        elif text == "surdo":
            time.sleep(60)
        return {"echo": text}

    def close(self):
        print("backend closed")


def main():
    server.main(ScriptedBackend, eof_grace_s=1.0)
