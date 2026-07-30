#!/usr/bin/env python3
"""Cross-platform local dev launcher for hagstrust.

Replaces dev-up.ps1 / dev-down.ps1 / dev-status.ps1 with one script that
works the same way on Windows, macOS, and Linux.

Usage:
    python dev.py up      [--no-docker] [--no-frontend]
    python dev.py down    [--keep-docker]
    python dev.py status

What "up" does:
    1. docker compose -f infra/docker-compose.yml up -d   (Postgres)
    2. uvicorn (backend) on 127.0.0.1:8000, logs -> .dev-logs/backend.log
    3. vite dev (frontend) on 127.0.0.1:5173, logs -> .dev-logs/frontend.log
    4. waits for GET /v1/health, then fires a background warmup POST to
       /v1/ml/audit so the first real request isn't the one paying for the
       lazy torch model load
    5. writes PIDs to .dev-pids.json so `down` can stop everything cleanly

Unlike the old PowerShell scripts this never opens separate console windows
(that's too OS-specific to do portably) - everything logs to .dev-logs/.
Tail the logs yourself, e.g. `tail -f .dev-logs/backend.log` or
`Get-Content .dev-logs\\backend.log -Wait` on Windows.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent
LOG_DIR = REPO / ".dev-logs"
PID_FILE = REPO / ".dev-pids.json"
ENV_FILE = REPO / "deploy" / ".env.deploy"
COMPOSE_FILE = REPO / "infra" / "docker-compose.yml"
IS_WINDOWS = os.name == "nt"


# --------------------------------------------------------------------------- helpers
def venv_python() -> Path:
    if IS_WINDOWS:
        return REPO / ".venv" / "Scripts" / "python.exe"
    return REPO / ".venv" / "bin" / "python"


def npm_argv(*args: str) -> list[str]:
    """Build an argv list that actually runs npm on this OS.

    On Windows, npm ships as npm.cmd (a batch file). subprocess's
    CreateProcess-based launch can't exec .cmd files directly without going
    through cmd.exe, so we route through `cmd /c` there. On POSIX, npm is a
    normal executable and needs no wrapping.
    """
    from shutil import which

    if IS_WINDOWS:
        npm_path = which("npm.cmd") or which("npm")
        if not npm_path:
            sys.exit(
                "npm not found on PATH. Install Node.js 20+ from https://nodejs.org "
                "(or via `winget install OpenJS.NodeJS.LTS`), open a new terminal, and retry."
            )
        return ["cmd", "/c", npm_path, *args]
    npm_path = which("npm")
    if not npm_path:
        sys.exit("npm not found on PATH. Install Node.js 20+ and retry.")
    return [npm_path, *args]


def load_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines (shell-style, '#' comments) into a dict."""
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        env[key] = value
    return env


def check_url(url: str, timeout: float = 2.0) -> int | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except Exception:
        return None


def start_detached(cmd: list[str], cwd: Path, log_path: Path, env: dict) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = open(log_path, "ab", buffering=0)
    kwargs: dict = dict(cwd=str(cwd), env=env, stdout=log_fh, stderr=subprocess.STDOUT)
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True  # own process group -> can killpg later
    return subprocess.Popen(cmd, **kwargs)


def kill_tree(pid: int) -> None:
    if pid is None:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(pid, signal.SIGTERM)
            time.sleep(1)
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            pass


def docker_available() -> bool:
    from shutil import which
    return which("docker") is not None


# --------------------------------------------------------------------------- up
def cmd_up(args: argparse.Namespace) -> None:
    # 1. Postgres
    docker_used = False
    if not args.no_docker:
        if not docker_available():
            print("[warn] docker not on PATH - skipping Postgres start (--no-docker to silence)")
        else:
            print("[postgres] docker compose up -d ...")
            subprocess.run(["docker", "compose", "-f", str(COMPOSE_FILE), "up", "-d"])
            docker_used = True

    # 2. venv check
    python = venv_python()
    if not python.exists():
        sys.exit(f"venv python not found at {python} - run 'uv sync' first.")

    # 3. npm install on first run
    if not args.no_frontend:
        node_modules = REPO / "frontend" / "node_modules"
        if not node_modules.exists():
            print("[frontend] npm install (first run) ...")
            subprocess.run(npm_argv("install"), cwd=str(REPO / "frontend"), check=True)

    LOG_DIR.mkdir(exist_ok=True)

    # 4. backend
    print("[backend] launching uvicorn on 127.0.0.1:8000 ...")
    backend_env = os.environ.copy()
    backend_env.update(load_env_file(ENV_FILE))
    backend_env.setdefault("HAGSTRUST_ENV", "dev")
    backend_env["PYTHONIOENCODING"] = "utf-8"
    backend_env["PYTHONPATH"] = str(REPO / "src")
    backend = start_detached(
        [str(python), "-m", "uvicorn", "hagstrust.api.fastapi_app:create_app",
         "--factory", "--host", "127.0.0.1", "--port", "8000"],
        cwd=REPO,
        log_path=LOG_DIR / "backend.log",
        env=backend_env,
    )

    # 5. frontend
    frontend = None
    if not args.no_frontend:
        print("[frontend] launching vite dev on 127.0.0.1:5173 ...")
        frontend = start_detached(
            npm_argv("run", "dev"),
            cwd=REPO / "frontend",
            log_path=LOG_DIR / "frontend.log",
            env=os.environ.copy(),
        )

    # 6. persist PIDs
    state = {
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "backend_pid": backend.pid,
        "frontend_pid": frontend.pid if frontend else None,
        "docker_compose": docker_used,
    }
    PID_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

    # 7. wait for health
    print("\nwaiting for backend health", end="", flush=True)
    ready = False
    for _ in range(60):
        time.sleep(1)
        if check_url("http://127.0.0.1:8000/v1/health") == 200:
            ready = True
            break
        print(".", end="", flush=True)
    print()
    if ready:
        print(f"backend: ready  (PID {backend.pid})")
    else:
        print("backend: not responding yet - check .dev-logs/backend.log for errors")

    # 8. warmup (best-effort, detached, never blocks)
    if ready:
        warmup_script = (
            "import json,time,urllib.request\n"
            "base='http://127.0.0.1:8000'\n"
            "body=json.dumps({'channels_keep':[0,1,2,3,4,5,6],"
            "'magnitude_removed':False,'ks':[5]}).encode()\n"
            "req=urllib.request.Request(base+'/v1/ml/audit',data=body,"
            "headers={'Content-Type':'application/json'})\n"
            "try:\n"
            "    urllib.request.urlopen(req, timeout=60)\n"
            "except Exception:\n"
            "    pass\n"
        )
        start_detached(
            [str(python), "-c", warmup_script],
            cwd=REPO,
            log_path=LOG_DIR / "warmup.log",
            env=os.environ.copy(),
        )

    if frontend:
        print(f"frontend: launching (PID {frontend.pid}) - see .dev-logs/frontend.log for the Vite URL banner")

    print("\n=== hagstrust local dev is up ===")
    print("  app:    http://127.0.0.1:5173")
    print("  api:    http://127.0.0.1:8000")
    print("  docs:   http://127.0.0.1:8000/docs")
    print("\n  embeddings atlas: http://127.0.0.1:5173/#embeddings")
    print("  neighbor search:  http://127.0.0.1:5173/#neighbors")
    print("  audit playground: http://127.0.0.1:5173/#audit")
    print("  round identifier: http://127.0.0.1:5173/#identify")
    print("\nlogs: .dev-logs/backend.log, .dev-logs/frontend.log")
    print("to stop everything: python dev.py down")


# --------------------------------------------------------------------------- down
def cmd_down(args: argparse.Namespace) -> None:
    if not PID_FILE.exists():
        print(f"no {PID_FILE.name} - nothing to stop.")
    else:
        state = json.loads(PID_FILE.read_text(encoding="utf-8"))
        for name, pid in (("backend", state.get("backend_pid")), ("frontend", state.get("frontend_pid"))):
            if pid is None:
                continue
            print(f"[{name}] stopping PID {pid}")
            kill_tree(pid)
        PID_FILE.unlink(missing_ok=True)

    if not args.keep_docker and docker_available():
        print("[postgres] docker compose down ...")
        subprocess.run(["docker", "compose", "-f", str(COMPOSE_FILE), "down"])

    print("\nstopped.")


# --------------------------------------------------------------------------- status
def cmd_status(_args: argparse.Namespace) -> None:
    print("=== hagstrust local dev status ===")
    for label, url in (
        ("backend", "http://127.0.0.1:8000/v1/health"),
        ("frontend", "http://127.0.0.1:5173/"),
        ("ml.atlas", "http://127.0.0.1:8000/v1/ml/atlas"),
    ):
        status = check_url(url)
        state = str(status) if status else "DOWN"
        print(f"  {label:<12} {state:>4}  {url}")

    if docker_available():
        print("\ndocker compose services:")
        subprocess.run(["docker", "compose", "-f", str(COMPOSE_FILE), "ps"])

    if PID_FILE.exists():
        state = json.loads(PID_FILE.read_text(encoding="utf-8"))
        print(f"\ntracked PIDs: backend={state.get('backend_pid')} frontend={state.get('frontend_pid')}")


# --------------------------------------------------------------------------- main
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_up = sub.add_parser("up", help="start Postgres + backend + frontend")
    p_up.add_argument("--no-docker", action="store_true", help="skip docker compose (Postgres already running)")
    p_up.add_argument("--no-frontend", action="store_true", help="backend only")
    p_up.set_defaults(func=cmd_up)

    p_down = sub.add_parser("down", help="stop backend + frontend (+ Postgres)")
    p_down.add_argument("--keep-docker", action="store_true", help="leave Postgres running")
    p_down.set_defaults(func=cmd_down)

    p_status = sub.add_parser("status", help="health snapshot of the stack")
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
