"""Launch the first-run setup wizard in a pywebview window."""

import sys

PORT = 5057


def main():
    import threading

    import webview
    from setup_app import app

    t = threading.Thread(
        target=app.run,
        kwargs={"host": "127.0.0.1", "port": PORT, "debug": False, "use_reloader": False},
        daemon=True,
    )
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
    try:
        main()
    except BaseException:
        import traceback
        from pathlib import Path

        base = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent
        )
        log = base / "crash.log"
        log.write_text(traceback.format_exc())
        traceback.print_exc()
        print(f"\nCrash log written to: {log}")
        if sys.stdin and sys.stdin.isatty():
            input("Press Enter to close...")
        sys.exit(1)
