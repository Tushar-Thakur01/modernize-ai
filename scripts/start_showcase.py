"""Run the public showcase in an isolated, disposable data directory."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    frontend = root / "frontend"
    stopping = False

    def stop(_signal, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    with tempfile.TemporaryDirectory(prefix="modernize-showcase-") as data:
        backend_env = {**os.environ, "MODERNIZE_DATA": data, "MODERNIZE_SHOWCASE": "1"}
        children = []
        try:
            children.append(subprocess.Popen([
                sys.executable, "-m", "uvicorn", "backend.modernize.main:app",
                "--host", "127.0.0.1", "--port", "8000",
            ], cwd=root, env=backend_env))
            children.append(subprocess.Popen([
                "node", "node_modules/next/dist/bin/next", "start", "--hostname", "0.0.0.0",
                "--port", os.getenv("PORT", "10000"),
            ], cwd=frontend))
            while not stopping:
                for child in children:
                    if child.poll() is not None:
                        return child.returncode or 1
                time.sleep(0.2)
            return 0
        finally:
            for child in reversed(children):
                if child.poll() is None:
                    child.terminate()
            for child in children:
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    sys.exit(main())
