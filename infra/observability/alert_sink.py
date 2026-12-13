#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RECEIVED: deque[dict] = deque(maxlen=100)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self.send_error(400, "expected JSON")
            return

        route = self.path.strip("/") or "alerts"
        for alert in body.get("alerts", [{}]):
            labels = alert.get("labels", {})
            record = {
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "route": route,
                "status": alert.get("status", body.get("status", "?")),
                "alert": labels.get("alertname", "?"),
                "severity": labels.get("severity", "?"),
                "summary": alert.get("annotations", {}).get("summary", ""),
                "runbook": alert.get("annotations", {}).get("runbook", ""),
            }
            RECEIVED.appendleft(record)
            print(
                f"[{record['at']}] {route:<6} {record['status']:<8} "
                f"{record['severity']:<8} {record['alert']}: {record['summary']}",
                flush=True,
            )

        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def do_GET(self) -> None:  # noqa: N802
        payload = json.dumps(list(RECEIVED), indent=2).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args) -> None:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Receive Alertmanager webhooks and print them"
    )
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    print(f"alert sink listening on :{args.port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
