"""Flask backend for the first-run setup wizard.

Pipeline: verify Gemini API key -> upload resume & build profile -> review
config -> install (env file, desktop shortcut, Chromium) -> launch the app.
"""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, request, render_template
from werkzeug.utils import secure_filename

BASE_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
CONFIG_PATH = BASE_DIR / "config.json"
ENV_PATH = BASE_DIR / ".env"
PROFILE_PATH = BASE_DIR / "resume_profile.json"
UPLOAD_DIR = BASE_DIR / "resumes"

app = Flask(__name__)

state = {"api_key": None, "resume_path": None, "profile": None}


class Job:
    """Streams a background task's output to the /api/setup/status endpoint."""

    def __init__(self):
        self._lock = threading.Lock()
        self.logs = []
        self.running = False
        self.ok = None

    def start(self, fn):
        with self._lock:
            if self.running:
                return False
            self.logs = []
            self.running = True
            self.ok = None

        def run():
            try:
                ok = fn()
            except Exception as e:
                self.log(f"Error: {e}")
                ok = False
            with self._lock:
                self.running = False
                self.ok = ok

        threading.Thread(target=run, daemon=True).start()
        return True

    def log(self, line):
        with self._lock:
            self.logs.append(line)

    def status(self):
        with self._lock:
            return {"logs": self.logs[-200:], "running": self.running, "ok": self.ok}


job = Job()


def _model_name():
    for path in (CONFIG_PATH, BUNDLE_DIR / "config.example.json"):
        try:
            model = json.loads(path.read_text(encoding="utf-8")).get("gemini_model")
            if model:
                return model
        except Exception:
            continue
    from gemini_client import DEFAULT_MODEL
    return DEFAULT_MODEL


def _gemini():
    from gemini_client import Gemini
    return Gemini({"llm_provider": "gemini", "gemini_model": _model_name()})


def _app_target():
    return BASE_DIR / ("LinkedInApply.exe" if getattr(sys, "frozen", False) else "run.bat")


def _chromium_installed():
    pw_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
    return pw_dir.exists() and any(p.name.startswith("chromium") for p in pw_dir.iterdir())


@app.route("/")
def index():
    return render_template("setup.html")


@app.route("/api/setup/verify_key", methods=["POST"])
def verify_key():
    key = (request.get_json() or {}).get("key", "").strip()
    if not key:
        return jsonify({"ok": False, "error": "API key is empty."})
    model = _model_name()
    try:
        from google import genai
        client = genai.Client(api_key=key)
        client.models.generate_content(model=model, contents="Reply with exactly: ok")
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})
    state["api_key"] = key
    os.environ["GEMINI_API_KEY"] = key
    return jsonify({"ok": True, "model": model})


@app.route("/api/setup/resume", methods=["POST"])
def resume():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"ok": False, "error": "No file selected."})
    ext = Path(f.filename).suffix.lower()
    if ext not in (".pdf", ".txt", ".md"):
        return jsonify({"ok": False, "error": "Unsupported format. Use PDF or TXT."})

    UPLOAD_DIR.mkdir(exist_ok=True)
    dest = UPLOAD_DIR / secure_filename(f.filename)
    f.save(dest)

    try:
        from resume_profile import build_profile, save_profile
        profile = build_profile(str(dest), gemini=_gemini())
        save_profile(profile, str(PROFILE_PATH))
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

    state["resume_path"] = str(dest)
    state["profile"] = profile
    missing = [k for k in ("full_name", "email") if not profile.get(k)]
    return jsonify({
        "ok": True,
        "verified": not missing,
        "missing": missing,
        "path": str(dest),
        "summary": {
            "full_name": profile.get("full_name"),
            "email": profile.get("email"),
            "current_title": profile.get("current_title"),
            "total_years_experience": profile.get("total_years_experience"),
            "skills": (profile.get("skills") or [])[:12],
        },
    })


@app.route("/api/setup/config", methods=["GET", "POST"])
def config():
    if request.method == "POST":
        data = request.get_json()
        CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return jsonify({"ok": True})

    for path in (BUNDLE_DIR / "config.example.json", CONFIG_PATH):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            break
        except Exception:
            continue
    else:
        data = {}
    data.setdefault("role", "")
    data.setdefault("location", "")
    data.setdefault("applicants", 100)
    data.setdefault("max_applications", 10)
    data.setdefault("headless", False)
    data.setdefault("past_24_hours", True)
    data.setdefault("keywords_mode", "role")
    data["resume_path"] = state["resume_path"] or data.get("resume_path", "")
    return jsonify(data)


@app.route("/api/setup/finish", methods=["POST"])
def finish():
    job.start(_finish_job)
    return jsonify({"started": True})


def _finish_job():
    """Write .env, create the desktop shortcut, ensure Chromium is installed."""
    if state["api_key"]:
        lines = []
        if ENV_PATH.exists():
            lines = [l for l in ENV_PATH.read_text(encoding="utf-8").splitlines()
                     if not l.startswith("GEMINI_API_KEY=")]
        lines.append(f"GEMINI_API_KEY={state['api_key']}")
        ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
        job.log("Wrote GEMINI_API_KEY to .env")

    target = _app_target()
    try:
        desktop = Path(os.path.join(os.environ["USERPROFILE"], "Desktop"))
        ps = (
            "$s=(New-Object -ComObject WScript.Shell)"
            f".CreateShortcut('{desktop}\\LinkedIn Apply.lnk');"
            f"$s.TargetPath='{target}';$s.WorkingDirectory='{BASE_DIR}';"
            "$s.IconLocation='shell32.dll,14';$s.Save()"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, timeout=15)
        job.log("Created 'LinkedIn Apply' desktop shortcut")
    except Exception as e:
        job.log(f"Could not create desktop shortcut: {e}")

    if _chromium_installed():
        job.log("Playwright Chromium already installed")
    else:
        job.log("Downloading Playwright Chromium (first run only)...")
        if getattr(sys, "frozen", False):
            cmd = [str(BASE_DIR / "download_browsers.exe"), "install", "chromium"]
        else:
            cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
        try:
            proc = subprocess.Popen(cmd, cwd=str(BASE_DIR), stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                job.log(line.rstrip())
            if proc.wait() != 0:
                job.log("Chromium download failed; run it again from the app's Logs.")
                return False
        except Exception as e:
            job.log(f"Chromium download failed: {e}")
            return False

    job.log("Setup complete.")
    return True


@app.route("/api/setup/status")
def status():
    return jsonify(job.status())


@app.route("/api/setup/launch", methods=["POST"])
def launch():
    target = _app_target()
    if getattr(sys, "frozen", False):
        subprocess.Popen([str(target)], cwd=str(BASE_DIR))
    else:
        subprocess.Popen(["cmd", "/c", "start", "", str(target)], cwd=str(BASE_DIR))

    def quit_later():
        time.sleep(1)
        os._exit(0)

    threading.Thread(target=quit_later, daemon=True).start()
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5057, debug=False, use_reloader=False)
