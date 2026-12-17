from __future__ import annotations

import sys
import threading
import time
import urllib.request
import webbrowser

from app.config import HOST, PORT


def _open_browser() -> None:
    """Open only after the local HTTP server actually answers."""
    url = f"http://{HOST}:{PORT}"
    deadline = time.time() + 25
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1):
                break
        except Exception:
            time.sleep(0.4)
    try:
        webbrowser.open(url)
    except Exception:
        pass


if __name__ == "__main__":
    # --no-browser is used by the default launcher so starting the local service
    # does not surprise the user with a new tab. The "start and open" shortcut
    # intentionally opens the interface.
    if "--no-browser" not in sys.argv:
        threading.Thread(target=_open_browser, daemon=True).start()
    from app.main import run

    run()
