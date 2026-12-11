"""Flask backend for the LinkedIn Apply desktop dashboard."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, request, render_template

# When frozen by PyInstaller, __file__ points inside the bundled _internal
# folder; user files should live next to the exe instead.
BASE_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
CONFIG_PATH = BASE_DIR / "config.json"
ENV_PATH = BASE_DIR / ".env"
RESUME_PROFILE_PATH = BASE_DIR / "resume_profile.json"
QA_CACHE_PATH = BASE_DIR / "qa_cache.json"
STATE_PATH = BASE_DIR / "linkedin_state.json"
LOGIN_DONE_FLAG = BASE_DIR / "login_done.flag"

app = Flask(__name__)


# First run of a portable build: seed the example config files next to the exe.
for _name in ("config.json", "resume_profile.json", ".env"):
    _target = BASE_DIR / _name
    _example = BUNDLE_DIR / (_name.replace(".json", ".example.json") if _name.endswith(".json") else ".env.example")
    if not _target.exists() and _example.exists():
        _target.write_bytes(_example.read_bytes())


def _task_cmd(script):
    """Build a task command: companion .exe in frozen builds, python script otherwise."""
    if getattr(sys, "frozen", False):
        companion = BASE_DIR / f"{Path(script).stem}.exe"
        return [str(companion)]
    return [sys.executable, script]


class Runner:
    def __init__(self):
        self._lock = threading.Lock()
        self.process = None
        self.current = None
        self.logs = []
        self._last_returncode = None
        self._error = False

    def start(self, task, cmd):
        with self._lock:
            if self.process is not None and self.process.poll() is None:
                return False
            self.current = task
            self.logs = []
            self._last_returncode = None
            self._error = False

        def run():
            try:
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    cwd=str(BASE_DIR),
                )
            except Exception as e:
                with self._lock:
                    self.logs.append(f"Failed to start {task}: {e}")
                    self._error = True
                    self.current = None
                return
            with self._lock:
                self.process = process
            for line in process.stdout:
                with self._lock:
                    self.logs.append(line.rstrip())
            process.wait()
            with self._lock:
                self.process = None
                self._last_returncode = process.returncode
                self._error = process.returncode != 0
                self.current = None

        threading.Thread(target=run, daemon=True).start()
        return True

    def status(self):
        with self._lock:
            running = self.process is not None and self.process.poll() is None
            return {
                "task": self.current,
                "running": running,
                "logs": self.logs[-200:],
                "returncode": self._last_returncode,
                "error": self._error,
            }


runner = Runner()


def _read_text(path):
    if not path.exists():
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _read_json(path):
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/login/status")
def login_status():
    return jsonify({"logged_in": STATE_PATH.exists()})


@app.route("/api/config", methods=["GET", "POST"])
def config_route():
    if request.method == "POST":
        data = request.get_json()
        _write_json(CONFIG_PATH, data)
        return jsonify({"ok": True})
    return jsonify(_read_json(CONFIG_PATH))


@app.route("/api/env", methods=["GET", "POST"])
def env_route():
    if request.method == "POST":
        _write_text(ENV_PATH, request.get_json().get("value", ""))
        return jsonify({"ok": True})
    return jsonify({"value": _read_text(ENV_PATH)})


@app.route("/api/resume_profile", methods=["GET", "POST"])
def resume_profile_route():
    if request.method == "POST":
        data = request.get_json()
        _write_json(RESUME_PROFILE_PATH, data)
        return jsonify({"ok": True})
    return jsonify(_read_json(RESUME_PROFILE_PATH))


@app.route("/api/qa_cache", methods=["GET", "POST"])
def qa_cache_route():
    if request.method == "POST":
        data = request.get_json()
        _write_json(QA_CACHE_PATH, data)
        return jsonify({"ok": True})
    return jsonify(_read_json(QA_CACHE_PATH))


@app.route("/api/status")
def status():
    return jsonify(runner.status())


@app.route("/api/login", methods=["POST"])
def start_login():
    if LOGIN_DONE_FLAG.exists():
        LOGIN_DONE_FLAG.unlink()
    ok = runner.start("login", _task_cmd("linkedin_login.py"))
    return jsonify({"started": ok, "running": not ok})


@app.route("/api/login/confirm", methods=["POST"])
def confirm_login():
    LOGIN_DONE_FLAG.touch(exist_ok=True)
    return jsonify({"ok": True})


@app.route("/api/search", methods=["POST"])
def start_search():
    ok = runner.start("search", _task_cmd("linkedin_search.py"))
    return jsonify({"started": ok, "running": not ok})


@app.route("/api/update/check")
def update_check():
    """How many commits the local checkout is behind the upstream branch."""
    if not (BASE_DIR / ".git").exists():
        return jsonify({"git": False, "behind": 0})
    try:
        subprocess.run(["git", "fetch", "--quiet"], cwd=BASE_DIR, timeout=30,
                       capture_output=True)
        probe = subprocess.run(
            ["git", "rev-list", "--count", "HEAD..@{u}"],
            cwd=BASE_DIR, capture_output=True, text=True, timeout=10,
        )
        behind = int(probe.stdout.strip()) if probe.returncode == 0 else 0
        return jsonify({"git": True, "behind": behind})
    except Exception as e:
        return jsonify({"git": True, "behind": 0, "error": str(e)})


@app.route("/api/update", methods=["POST"])
def start_update():
    ok = runner.start("update", _task_cmd("updater.py"))
    return jsonify({"started": ok, "running": not ok})


@app.route("/api/restart", methods=["POST"])
def restart():
    """Relaunch the app after an update, then shut this process down."""
    def go():
        time.sleep(1)
        if getattr(sys, "frozen", False):
            subprocess.Popen([sys.executable], cwd=str(BASE_DIR))
        else:
            subprocess.Popen(["cmd", "/c", "start", "", str(BASE_DIR / "run.bat")],
                             cwd=str(BASE_DIR))
        os._exit(0)

    threading.Thread(target=go, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/ollama/logs", methods=["GET"])
def ollama_logs():
    try:
        result = subprocess.run(
            ["docker", "logs", "ollama", "--tail", "100"],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        return jsonify({"logs": (result.stdout or "") + (result.stderr or "")})
    except subprocess.CalledProcessError as e:
        return jsonify({"error": (e.stdout or "") + (e.stderr or "")}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
