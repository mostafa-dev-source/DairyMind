
"""Start DairyMind on loopback from PowerShell, cmd, or Git Bash."""
import argparse
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

HOST = "127.0.0.1"


def check_port(port):
    try:
        connection = socket.create_connection((HOST, port), timeout=.3)
    except ConnectionRefusedError:
        return
    with connection:
        raise OSError(f"Port {port} is already in use. Stop the running server before rebuilding, or choose a different --port.")


def prepare_python():
    environment = Path(".venv").resolve()
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print("Creating the local Python environment...", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True)
    subprocess.run([
        str(python), "-m", "pip", "--disable-pip-version-check", "install",
        "--quiet", "-r", "requirements.txt",
    ], check=True)
    return python

def serve(python, port):
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    command = [str(python), "-m", "uvicorn", "dairymind.api:app", "--host", HOST, "--port", str(port)]
    with subprocess.Popen(command) as server:
        try:
            return server.wait()
        except KeyboardInterrupt:
            # Uvicorn receives Ctrl+C from the same terminal and can close cleanly.
            try:
                server.wait(timeout=5)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                server.terminate()
            return 130

def prepare_frontend():
    npm = "npm.cmd" if os.name == "nt" else "npm"
    manifest = json.loads(Path("package.json").read_text(encoding="utf-8"))
    packages = manifest["dependencies"].keys() | manifest["devDependencies"].keys()
    if any(not Path("node_modules", name, "package.json").is_file() for name in packages):
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], check=True)
    subprocess.run([npm, "run", "build"], check=True)

def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port between 1 and 65535.")
    if args.skip_build and not Path("dist/index.html").is_file():
        parser.error("Run python start.py to build the frontend first.")
    try:
        check_port(args.port)
        python = prepare_python()
        if not args.skip_build:
            prepare_frontend()
        return serve(python, args.port)
    except KeyboardInterrupt:
        return 130
    except subprocess.CalledProcessError as error:
        executable = Path(error.cmd[0]).name
        print(f"DairyMind setup failed during {executable} (exit code {error.returncode}).", file=sys.stderr)
        return error.returncode
    except OSError as error:
        print(f"DairyMind could not start. {error}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
