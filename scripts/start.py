"""Start both local development servers from the repository root."""
import shutil
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

FRONTEND_URL = "http://127.0.0.1:3000/"


def port_in_use(port):
    with socket.socket() as connection:
        connection.settimeout(0.5)
        return connection.connect_ex(("127.0.0.1", port)) == 0


def frontend_is_ready():
    connection = HTTPConnection("127.0.0.1", 3000, timeout=5)
    try:
        connection.request("GET", "/")
        homepage = connection.getresponse()
        if homepage.status != 200 or b"<title>ModernizeAI" not in homepage.read(65536):
            return False
        connection.close()
        connection.request("GET", "/api/health")
        health = connection.getresponse()
        return health.status == 200 and health.read(1024) == b'{"status":"ok"}'
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


occupied = [port for port in (3000, 8000) if port_in_use(port)]
if occupied:
    if len(occupied) == 2 and frontend_is_ready():
        print(f"ModernizeAI is already running. Open {FRONTEND_URL}")
        sys.exit(0)
    ports = ", ".join(str(port) for port in occupied)
    raise SystemExit(f"Local port in use: {ports}. Close the existing service on that port, then run this command again.")

root = Path(__file__).resolve().parents[1]
frontend = root / "frontend"
node = shutil.which("node")
next_cli = frontend / "node_modules" / "next" / "dist" / "bin" / "next"

if not node or not next_cli.is_file():
    raise SystemExit("Install Node.js and run npm ci inside frontend before starting.")
subprocess.run([node, "scripts/prepare-editor.mjs"], cwd=frontend, check=True)
print(f"ModernizeAI is starting. Open {FRONTEND_URL} when Next.js says Ready.", flush=True)
print("Keep this terminal open while using the app.", flush=True)
backend_command = [sys.executable, "-m", "uvicorn", "backend.modernize.main:app",
                   "--host", "127.0.0.1", "--port", "8000"]
if (root / ".env").is_file():
    backend_command.extend(["--env-file", ".env"])
backend = subprocess.Popen(backend_command, cwd=root)
ui = subprocess.Popen([node, str(next_cli), "dev", "--hostname", "127.0.0.1", "--port", "3000"], cwd=frontend)
exit_code = 0
try:
    while backend.poll() is None and ui.poll() is None:
        time.sleep(0.3)
    exit_code = backend.poll() or ui.poll() or 0
except KeyboardInterrupt:
    pass
finally:
    for process in (ui, backend):
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
sys.exit(exit_code)
