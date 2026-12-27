"""Start the app and open it in the browser."""

import argparse
import ctypes
import logging
import os
import socket
import subprocess
import sys
import threading
import webbrowser

PORT = 8765


def stay_awake():
    """Keep the computer from falling asleep while the app runs. The screen may still turn off."""
    if sys.platform == "darwin":
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    elif sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED


def main():
    parser = argparse.ArgumentParser(prog="audiocurs", description="Turn documents into MP3 lessons")
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser")
    parser.add_argument("--port", type=int, default=PORT)
    options = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    address = f"http://127.0.0.1:{options.port}"

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", options.port)) == 0:
            print(f"AudioCurs is already running: {address}")
            if not options.no_browser:
                webbrowser.open(address)
            return

    import uvicorn

    from .server import app

    stay_awake()
    print(f"AudioCurs is running at {address}\nKeep this window open. Press Ctrl+C to stop.")
    if not options.no_browser:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
