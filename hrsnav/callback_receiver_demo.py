#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Receive callbacks from  analyze/http_request blocks.

Run:
    python3 scripts/callback_receiver_demo.py --host 0.0.0.0 --port 8081

examples:
    Analyze block callback URL:
        http://127.0.0.1:8081/analyze-callback

    HTTP request block URL:
        http://127.0.0.1:8081/http-callback

"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


LAST_REQUESTS: list[dict[str, Any]] = []


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _safe_json_loads(text: str) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def _short(value: Any, limit: int = 500) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return text[:limit] + f"... <truncated {len(text) - limit} chars>"


def _summarize_data_url(data_url: str) -> dict[str, Any]:
    match = re.match(r"^data:([^;,]+)?(;base64)?,(.*)$", data_url, flags=re.S)
    if not match:
        return {"kind": "unknown", "length": len(data_url)}
    media_type = match.group(1) or "application/octet-stream"
    is_base64 = bool(match.group(2))
    payload = match.group(3) or ""
    size = 0
    if is_base64:
        size = max(0, (len(payload) * 3) // 4 - payload.count("="))
    else:
        size = len(payload.encode("utf-8"))
    return {"media_type": media_type, "base64": is_base64, "bytes": size}


def _summarize_media(media: Any) -> dict[str, Any]:
    if not isinstance(media, dict):
        return {}
    summary: dict[str, Any] = {}
    for key in ("images", "videos"):
        items = media.get(key)
        if not isinstance(items, list):
            continue
        brief_items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            data_url = str(item.get("data_url") or "")
            brief_items.append(
                {
                    "path": item.get("path"),
                    "data_url": _summarize_data_url(data_url) if data_url else None,
                }
            )
        summary[key] = brief_items
    return summary


def _save_data_url(data_url: str, out_dir: Path, prefix: str) -> str | None:
    match = re.match(r"^data:([^;,]+)?(;base64)?,(.*)$", data_url, flags=re.S)
    if not match or not match.group(2):
        return None
    media_type = match.group(1) or "application/octet-stream"
    payload = match.group(3) or ""
    try:
        raw = base64.b64decode(payload, validate=False)
    except Exception:
        return None
    suffix = mimetypes.guess_extension(media_type) or ".bin"
    out_dir.mkdir(parents=True, exist_ok=True)
    file_path = out_dir / f"{prefix}_{int(time.time() * 1000)}{suffix}"
    file_path.write_bytes(raw)
    return str(file_path)


def _save_callback_media(body: Any, out_dir: Path) -> list[str]:
    if not isinstance(body, dict):
        return []
    media = body.get("media")
    if not isinstance(media, dict):
        return []
    saved: list[str] = []
    for kind in ("images", "videos"):
        items = media.get(kind)
        if not isinstance(items, list):
            continue
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            data_url = str(item.get("data_url") or "")
            if not data_url:
                continue
            saved_path = _save_data_url(data_url, out_dir, f"{kind[:-1]}_{index}")
            if saved_path:
                saved.append(saved_path)
    return saved


class CallbackHandler(BaseHTTPRequestHandler):
    server_version = "BlocklyCallbackDemo/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stdout.write(f"[{_now_text()}] {self.address_string()} {fmt % args}\n")

    @property
    def demo_server(self) -> "CallbackHTTPServer":
        return self.server  # type: ignore[return-value]

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS")
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self) -> tuple[bytes, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except Exception:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        text = raw.decode("utf-8", errors="replace")
        parsed = _safe_json_loads(text)
        if parsed is None and "application/x-www-form-urlencoded" in self.headers.get("Content-Type", ""):
            parsed = parse_qs(text, keep_blank_values=True)
        return raw, parsed if parsed is not None else text

    def _handle_request(self) -> None:
        parsed_url = urlparse(self.path)
        raw_body, parsed_body = self._read_body()
        headers = {key: value for key, value in self.headers.items()}
        query = {key: values for key, values in parse_qs(parsed_url.query, keep_blank_values=True).items()}

        record = {
            "time": _now_text(),
            "client": self.client_address[0],
            "method": self.command,
            "path": parsed_url.path,
            "query": query,
            "headers": headers,
            "body": parsed_body,
            "body_bytes": len(raw_body),
        }
        LAST_REQUESTS.append(record)
        del LAST_REQUESTS[:-20]

        print("\n" + "=" * 80)
        print(f"[{record['time']}] {self.command} {parsed_url.path}")
        if query:
            print("query:")
            print(json.dumps(query, ensure_ascii=False, indent=2))
        print("headers:")
        print(json.dumps(headers, ensure_ascii=False, indent=2))

        if parsed_url.path == "/analyze-callback" and isinstance(parsed_body, dict):
            print("analyze callback:")
            print(json.dumps({
                "mode": parsed_body.get("mode"),
                "source": parsed_body.get("source"),
                "task_id": parsed_body.get("task_id"),
                "run_id": parsed_body.get("run_id"),
                "time": parsed_body.get("time"),
                "prompt": parsed_body.get("prompt"),
                "llm_result": parsed_body.get("llm_result"),
                "llm_results": parsed_body.get("llm_results"),
                "media": _summarize_media(parsed_body.get("media")),
            }, ensure_ascii=False, indent=2, default=str))
            saved = _save_callback_media(parsed_body, self.demo_server.save_media_dir) if self.demo_server.save_media_dir else []
            if saved:
                print("saved media:")
                for path in saved:
                    print(f"  {path}")
        else:
            print(f"body ({len(raw_body)} bytes):")
            print(_short(parsed_body))

        response = {
            "success": True,
            "message": "callback received",
            "method": self.command,
            "path": parsed_url.path,
            "received_at": _now_text(),
            "body_bytes": len(raw_body),
        }
        self._send_json(200, response)

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"success": True})

    def do_GET(self) -> None:
        if urlparse(self.path).path == "/health":
            self._send_json(200, {"success": True, "status": "ok", "time": _now_text()})
            return
        if urlparse(self.path).path == "/last":
            self._send_json(200, {"success": True, "requests": LAST_REQUESTS})
            return
        self._handle_request()

    def do_POST(self) -> None:
        self._handle_request()

    def do_PUT(self) -> None:
        self._handle_request()

    def do_DELETE(self) -> None:
        self._handle_request()


class CallbackHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], handler_class: type[BaseHTTPRequestHandler], save_media_dir: Path | None):
        super().__init__(server_address, handler_class)
        self.save_media_dir = save_media_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Receive Blockly analyze/http_request callbacks.")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host, default: 0.0.0.0")
    parser.add_argument("--port", type=int, default=8081, help="Bind port, default: 8081")
    parser.add_argument("--save-media", default="", help="Directory to save callback media data_url files.")
    args = parser.parse_args()

    save_media_dir = Path(args.save_media).expanduser().resolve() if args.save_media else None
    server = CallbackHTTPServer((args.host, args.port), CallbackHandler, save_media_dir)

    display_host = "127.0.0.1" if args.host in {"0.0.0.0", ""} else args.host
    print("Blockly callback receiver is running")
    print(f"  analyze callback URL: http://{display_host}:{args.port}/analyze-callback")
    print(f"  HTTP request URL:     http://{display_host}:{args.port}/http-callback")
    print(f"  health check:         http://{display_host}:{args.port}/health")
    if save_media_dir:
        os.makedirs(save_media_dir, exist_ok=True)
        print(f"  save media dir:       {save_media_dir}")
    print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping callback receiver.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
