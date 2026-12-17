"""Run Hisaab locally: serves web/ and the same /api routes as the Lambdas, in memory.

    python scripts/dev_server.py            # http://127.0.0.1:5560

Uploads go to a temp folder and are deleted after reading, like in AWS.
/api/ask calls Amazon Bedrock with your local AWS credentials if you have them.
"""
from __future__ import annotations

import json
from email.parser import BytesParser
from email.policy import default
import os
import secrets
import sys
import tempfile
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hisaab.data import fund_pairs, nav_history  # noqa: E402
from hisaab.model import Portfolio  # noqa: E402
from hisaab.report import build_report  # noqa: E402

PORT = int(os.environ.get("PORT", "5560"))
REPORTS: dict[str, dict] = {}
UPLOADS = Path(tempfile.mkdtemp(prefix="hisaab-"))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT / "web"), **kw)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s\n" % (fmt % args))

    def _json(self, status: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> dict:
        n = int(self.headers.get("content-length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        if self.path.startswith("/api/report/"):
            rid = self.path.rsplit("/", 1)[-1]
            r = REPORTS.get(rid)
            return self._json(200, {"id": rid, "report": r}) if r else self._json(404, {"error": "Report not found."})
        if self.path == "/api/health":
            return self._json(200, {"ok": True})
        return super().do_GET()

    def do_POST(self):
        if self.path == "/api/upload":
            key = f"uploads/{uuid.uuid4()}.pdf"
            return self._json(200, {"key": key, "url": f"http://127.0.0.1:{PORT}/local-upload",
                                    "fields": {"key": key, "Content-Type": "application/pdf"}})
        if self.path == "/local-upload":
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            msg = BytesParser(policy=default).parsebytes(
                b"content-type: " + self.headers["content-type"].encode() + b"\r\n\r\n" + raw)
            parts = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
                     for p in msg.iter_parts()}
            key = parts["key"].decode()
            (UPLOADS / Path(key).name).write_bytes(parts["file"])
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/api/analyse":
            return self._analyse(self._body())
        if self.path == "/api/ask":
            return self._ask(self._body())
        return self._json(404, {"error": "Not found."})

    def _analyse(self, body: dict):
        try:
            if body.get("sample"):
                data = json.loads((ROOT / "samples" / f"{body['sample']}.json").read_text())
            else:
                path = UPLOADS / Path(str(body.get("key", ""))).name
                if not path.exists():
                    return self._json(400, {"error": "Upload the PDF first."})
                import casparser
                from casparser.exceptions import IncorrectPasswordError
                try:
                    data = casparser.read_cas_pdf(str(path), str(body.get("password", "")), output="dict")
                except IncorrectPasswordError:
                    return self._json(422, {"error": "That password did not open the PDF."})
                finally:
                    path.unlink(missing_ok=True)
                data = json.loads(json.dumps(data, default=str))
            report = build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())
        except ValueError as e:
            return self._json(422, {"error": str(e)})
        rid = f"sample-{body['sample']}" if body.get("sample") else secrets.token_urlsafe(9)
        REPORTS[rid] = report
        return self._json(200, {"id": rid, "report": report})

    def _ask(self, body: dict):
        report = REPORTS.get(str(body.get("id")))
        if not report:
            return self._json(404, {"error": "Report not found."})
        try:
            from hisaab.agent import ask
            out = ask(report, str(body.get("question", "")), body.get("history") or [])
        except Exception as e:  # noqa: BLE001
            return self._json(502, {"error": f"Assistant unavailable locally: {type(e).__name__}. "
                                             "Sign in to AWS (aws login) to use Bedrock."})
        out.pop("tool_results", None)
        return self._json(200, out)


if __name__ == "__main__":
    print(f"Hisaab dev server on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
