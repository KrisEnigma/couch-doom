"""Preview the website: python packaging/serve_site.py [port], then open the address it prints.

Only this computer can reach it. Nothing is cached, so a reload always shows the latest edit.
"""
from __future__ import annotations

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args) -> None:
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # the default 5 refuses some of the images a browser asks for at once


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8140
    with Server(("127.0.0.1", port), partial(Handler, directory=str(SITE))) as server:
        print(f"http://127.0.0.1:{port}  (Ctrl+C stops it)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
