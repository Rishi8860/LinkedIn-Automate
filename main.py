"""Launch the LinkedIn Apply desktop dashboard in a pywebview window."""

import sys

PORT = 5000


def main():
    import threading

    import webview
    from app import app

    t = threading.Thread(
        target=app.run,
        kwargs={"host": "127.0.0.1", "port": PORT, "debug": False, "use_reloader": False},
        daemon=True,
    )
    t.start()
    webview.create_window(
        "LinkedIn Apply",
        f"http://127.0.0.1:{PORT}",
        width=1280,
        height=800,
        min_size=(900, 600),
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
