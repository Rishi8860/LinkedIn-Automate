"""Launch the first-run setup wizard in a pywebview window."""

import threading

import webview
from setup_app import app

PORT = 5057


def run_flask():
    app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False)


def main():
    t = threading.Thread(target=run_flask, daemon=True)
    t.start()
    webview.create_window(
        "LinkedIn Apply - Setup",
        f"http://127.0.0.1:{PORT}",
        width=960,
        height=720,
        min_size=(800, 600),
    )
    webview.start()


if __name__ == "__main__":
    main()
