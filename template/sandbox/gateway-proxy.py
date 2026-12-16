#!/usr/bin/env python3
"""The workspace's LLM path: a credential-injecting proxy to the AI gateway.

Harnesses in this workspace call http://127.0.0.1:8099 with placeholder
credentials. This proxy attaches the workspace's own gateway key and forwards
the call to the control plane's AI gateway (coder-gateway: LiteLLM on Railway).

The gateway is the only place the provider key lives. It enforces this
workspace's daily budget and model allowlist and writes the spend log. So:

- what a harness can read in its env is a placeholder (`vault-managed`);
- what leaves the workspace is a budgeted, revocable, per-workspace key;
- the provider key never enters the workspace at all.

GET /_workspace/spend answers with the workspace's spend as the gateway sees it
(the "LLM spend" metadata, the report and the Agent Vault page read it).

Each caller reaches this proxy under its own label: /_h/<label>/v1/... is the
same API as /v1/..., and the label travels on as the x-workspace-harness
header (with x-workspace-ticket while that harness is delivering a ticket).
The control plane uses the two to name traces by harness and ticket. They are
labels for reading cost, not identity: who and which workspace a call belongs
to is decided at the gateway from the key.

The workspace's key is read from stdin (one line), so it is in no process's
environment, this one included. GATEWAY_KEY in the env is accepted for running
the proxy by hand.

Env: GATEWAY_URL (https://...),
     GATEWAY_PROXY_PORT (default 8099), LLM_CALL_LOG (default /tmp/llm-calls.jsonl)
"""

import http.client
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

GATEWAY = urlsplit(os.environ["GATEWAY_URL"].rstrip("/"))
KEY = os.environ.get("GATEWAY_KEY") or sys.stdin.readline().strip()
PORT = int(os.environ.get("GATEWAY_PROXY_PORT", "8099"))
LOG = os.environ.get("LLM_CALL_LOG", "/tmp/llm-calls.jsonl")
LOCK = threading.Lock()
SPEND_TTL = 10
_spend = {"at": 0.0, "body": None}

# Never forwarded: the harness's placeholder credentials and hop-by-hop headers.
DROP_REQUEST = {
    "host",
    "content-length",
    "accept-encoding",
    "connection",
    "authorization",
    "x-api-key",
    "proxy-connection",
    "proxy-authorization",
}
# Never forwarded either: anything a caller could use to label its own traces.
DROP_PREFIX = ("x-workspace-", "x-litellm-", "langfuse_")
DROP_RESPONSE = {"transfer-encoding", "content-length", "connection", "content-encoding"}
LABELLED = re.compile(r"^/_h/([a-z0-9-]{1,32})(/.*)$")
# Every workspace reaches the provider through the gateway's one key, and the
# provider throttles that key in bursts (429). A throttled call is retried here,
# after these waits in seconds, before the harness is told anything. Harnesses
# give up after two or three quick tries of their own; ten workspaces starting
# at once need longer than that.
RETRY_AFTER = [float(x) for x in os.environ.get("GATEWAY_RETRY_AFTER", "3,6,12,20,30").split(",") if x]
CURRENT = "/tmp/session-current.json"  # written by session-deliver while a ticket is being delivered


def upstream():
    cls = http.client.HTTPSConnection if GATEWAY.scheme == "https" else http.client.HTTPConnection
    return cls(GATEWAY.netloc, timeout=600)


def record(method, path, status, label="", retries=0):
    row = {"ts": int(time.time()), "method": method, "path": path.split("?")[0], "status": status, "harness": label}
    if retries:
        row["throttled_retries"] = retries
    with LOCK:
        with open(LOG, "a") as f:
            f.write(json.dumps(row) + "\n")


def current_ticket(label):
    """The ticket this caller is delivering right now and when that delivery
    began, if it is the delivering harness."""
    try:
        cur = json.load(open(CURRENT))
        return (cur["ticket"], str(cur.get("since") or "")) if cur.get("harness") == label else ("", "")
    except Exception:
        return "", ""


def workspace_spend(fresh=False):
    """This workspace's key as the gateway reports it, cached briefly."""
    now = time.time()
    with LOCK:
        if not fresh and _spend["body"] is not None and now - _spend["at"] < SPEND_TTL:
            return _spend["body"]
    out = {"ok": False}
    try:
        c = upstream()
        c.request("GET", GATEWAY.path + "/key/info", headers={"Authorization": "Bearer " + KEY})
        r = c.getresponse()
        data = json.loads(r.read() or b"{}")
        c.close()
        info = data.get("info") or {}
        if r.status == 200:
            out = {
                "ok": True,
                "spend": float(info.get("spend") or 0),
                "budget": info.get("max_budget"),
                "budget_duration": info.get("budget_duration"),
                "budget_reset_at": info.get("budget_reset_at"),
                "models": info.get("models") or [],
                "key_alias": info.get("key_alias"),
                "owner": info.get("user_id"),
            }
        else:
            out = {"ok": False, "status": r.status, "error": str(data)[:300]}
    except Exception as e:  # the gateway being away must not break the page
        out = {"ok": False, "error": repr(e)[:300]}
    calls = errors = throttled = 0
    try:
        for line in open(LOG):
            d = json.loads(line)
            if d.get("method") == "POST":
                calls += 1
                errors += d.get("status", 0) >= 400
                throttled += d.get("throttled_retries", 0)
    except Exception:
        pass
    out.update({"calls": calls, "refused_or_failed": errors, "throttled_retries": throttled, "gateway": GATEWAY.netloc})
    with LOCK:
        _spend.update({"at": now, "body": out})
    return out


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _json(self, status, obj):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _forward(self, body=None):
        headers = {k: v for k, v in self.headers.items() if k.lower() not in DROP_REQUEST and not k.lower().startswith(DROP_PREFIX)}
        # The vault step: the workspace's key is attached here, per call.
        headers["Authorization"] = "Bearer " + KEY
        headers["x-workspace-harness"] = self.label
        ticket, since = current_ticket(self.label)
        if ticket:
            headers["x-workspace-ticket"] = ticket
            headers["x-workspace-run"] = since
        if body is not None:
            headers["Content-Length"] = str(len(body))
        retries = 0
        while True:
            try:
                c = upstream()
                c.request(self.command, GATEWAY.path + self.path, body=body, headers=headers)
                r = c.getresponse()
            except Exception as e:
                record(self.command, self.path, 502, self.label, retries)
                self._json(502, {"error": {"message": "AI gateway unreachable: " + repr(e)[:200], "type": "gateway_unreachable"}})
                return
            if r.status != 429 or retries >= len(RETRY_AFTER):
                break
            # Throttled. A refusal for any other reason (budget, model list) is not a 429 and is never retried.
            refused = r.read()
            c.close()
            if b"budget" in refused.lower():
                record(self.command, self.path, r.status, self.label, retries)
                self.send_response(r.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(refused)))
                self.end_headers()
                self.wfile.write(refused)
                return
            time.sleep(RETRY_AFTER[retries])
            retries += 1
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in DROP_RESPONSE:
                self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                chunk = r.read1(65536)  # as it arrives: SSE must not be batched
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            c.close()
            record(self.command, self.path, r.status, self.label, retries)

    def _model_api(self):
        """Only model API calls are forwarded: the workspace's key is not lent
        to the gateway's other endpoints (its UI, key and user management).
        A caller's label (/_h/<label>) is taken off the path here."""
        self.label = "unlabelled"
        m = LABELLED.match(self.path)
        if m:
            self.label, self.path = m.group(1), m.group(2)
        if self.path.startswith("/v1/"):
            return True
        record(self.command, self.path, 404, self.label)
        self._json(404, {"error": {"message": "this proxy forwards model API calls only (/v1/...)", "type": "not_forwarded"}})
        return False

    def do_GET(self):
        if self.path.split("?")[0] == "/_workspace/spend":
            self._json(200, workspace_spend(fresh="fresh=1" in self.path))
        elif self._model_api():
            self._forward()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n)
        if self._model_api():
            self._forward(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    open(LOG, "a").close()
    ThreadingHTTPServer(("127.0.0.1", PORT), Proxy).serve_forever()
