#!/usr/bin/env python3
"""Tiny OpenAI-compatible judge proxy for Harbor MAT verifiers.

Listens on 0.0.0.0:18080 and forwards POST /v1/chat/completions to DeepSeek with
a key read from a private host file (recommended, ``--api-key-file``) or, for
backward compatibility, DEEPSEEK_API_KEY.  Task containers reach it at the
penguin-bench gateway (10.233.0.1:18080) with a dummy key; the real key never
enters Docker or a task container.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UPSTREAM = os.environ.get(
    "JUDGE_UPSTREAM", "https://api.deepseek.com/v1/chat/completions"
)
KEY = os.environ.get("DEEPSEEK_API_KEY", "")
PORT = int(os.environ.get("JUDGE_PORT", "18080"))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in {"/health", "/v1/health"}:
            self._send(200, b'{"ok":true}\n')
        else:
            self._send(404, b'{"error":"not found"}\n')

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.startswith("/v1/chat/completions"):
            self._send(404, b'{"error":"not found"}\n')
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            if not KEY:
                self._send(500, b'{"error":"DEEPSEEK_API_KEY missing on proxy"}\n')
                return
            req = urllib.request.Request(
                UPSTREAM,
                data=body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {KEY}",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    status = resp.status
                    data = resp.read()
            except urllib.error.HTTPError as exc:
                status = exc.code
                data = exc.read()
            self._send(status, data)
        except Exception as exc:  # noqa: BLE001
            self._send(500, json.dumps({"error": str(exc)}).encode())


def main() -> None:
    global KEY, UPSTREAM, PORT
    parser = argparse.ArgumentParser(description="Harbor MAT judge proxy")
    parser.add_argument("--host", default="0.0.0.0", help="bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=PORT, help="listen port (default: 18080)")
    parser.add_argument(
        "--api-key-file",
        default=os.environ.get("JUDGE_API_KEY_FILE", ""),
        help="private file holding the DeepSeek API key (preferred)",
    )
    parser.add_argument("--upstream", default=UPSTREAM, help="upstream Chat Completions URL")
    args = parser.parse_args()
    if args.api_key_file:
        KEY = Path(args.api_key_file).read_text(encoding="utf-8").strip()
    PORT = args.port
    UPSTREAM = args.upstream
    if not KEY:
        print("warning: no judge key; pass --api-key-file or set DEEPSEEK_API_KEY", flush=True)
    server = ThreadingHTTPServer((args.host, PORT), Handler)
    print(f"judge proxy on {args.host}:{PORT} -> {UPSTREAM}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
