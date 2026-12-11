"""Self-updater for LinkedIn Apply.

Pulls the latest code from the git remote and refreshes dependencies when
requirements.txt changed. The dashboard's "Update app" button runs this
through app.py, so every line printed here shows up in the Logs tab.
"""

import hashlib
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PYTHON = sys.executable


def sh(cmd):
    print(f"$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=BASE_DIR, text=True, capture_output=True)
    if proc.stdout:
        print(proc.stdout.strip(), flush=True)
    if proc.stderr:
        print(proc.stderr.strip(), flush=True)
    return proc


def sha(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def main():
    if getattr(sys, "frozen", False):
        print("This portable build cannot self-update via git.")
        print("Download the latest release from the repo's Releases page instead.")
        sys.exit(1)

    if not (BASE_DIR / ".git").exists():
        print("This installation is not a git checkout, so it cannot self-update.")
        print("Install it by cloning the repo and running install.ps1 inside it.")
        sys.exit(1)

    req = BASE_DIR / "requirements.txt"
    req_hash_before = sha(req)

    print("Checking for updates...", flush=True)
    if sh(["git", "fetch", "--all", "--prune"]).returncode != 0:
        print("git fetch failed. Check your network connection and remote credentials.")
        sys.exit(1)

    probe = sh(["git", "rev-list", "--count", "HEAD..@{u}"])
    if probe.returncode != 0:
        print("Could not compare with the upstream branch. Is a remote tracking branch set?")
        sys.exit(1)
    try:
        behind = int(probe.stdout.strip())
    except ValueError:
        behind = 0

    if behind == 0:
        print("Already up to date.")
    else:
        print(f"{behind} update(s) available. Pulling...")
        if sh(["git", "pull", "--ff-only"]).returncode != 0:
            print("Pull failed. Local files were probably modified; commit or revert them, then update again.")
            sys.exit(1)

    if sha(req) != req_hash_before:
        print("Dependencies changed; reinstalling...", flush=True)
        if sh([PYTHON, "-m", "pip", "install", "-r", str(req)]).returncode != 0:
            print("Dependency install failed. Fix the error above and run the update again.")
            sys.exit(1)
        print("Refreshing Playwright Chromium...", flush=True)
        if sh([PYTHON, "-m", "playwright", "install", "chromium"]).returncode != 0:
            print("Chromium download failed. Run: venv\\Scripts\\python.exe -m playwright install chromium")
            sys.exit(1)

    print(flush=True)
    print("UPDATE COMPLETE. Restart the app to use the new version.", flush=True)


if __name__ == "__main__":
    main()
