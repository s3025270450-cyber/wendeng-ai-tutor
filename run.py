"""Run the local trial and open its URL when ready."""

import argparse
import socket
import threading
import time
import webbrowser
from urllib.request import urlopen

import uvicorn

from app import app

HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}/"


def running():
    try:
        with urlopen(URL, timeout=1) as res:
            return "问灯" in res.read(2000).decode("utf-8")
    except (OSError, UnicodeError):
        return False


def open_when_ready():
    for _ in range(50):
        if running():
            webbrowser.open(URL)
            return
        time.sleep(0.2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with socket.socket() as sock:
        if sock.connect_ex((HOST, PORT)) == 0:
            if not running():
                raise SystemExit(f"Please free port {PORT} before starting Wendeng.")
            print(f"Wendeng is already running at {URL}")
            if not args.no_browser:
                webbrowser.open(URL)
            raise SystemExit(0)
    if not args.no_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, access_log=False)
