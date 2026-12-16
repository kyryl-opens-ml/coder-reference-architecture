#!/usr/bin/env python3
"""The egress boundary: a CONNECT proxy with a domain allowlist.

Harness terminals and unattended deliveries run with HTTPS_PROXY pointing here.
Localhost stays open (NO_PROXY), which is how they reach the workspace's
gateway proxy; everything else is allowed or denied by this list, and every
decision is logged. Model providers are deliberately NOT on the list: the only
route to a model is through the gateway.

The "Egress denied" metadata and the report count the DENY lines.

Env: EGRESS_PORT (default 8098), EGRESS_LOG (default /tmp/egress.log)
"""

import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOW = ("github.com", "githubusercontent.com", "registry.npmjs.org", "pypi.org", "files.pythonhosted.org", "statsig.anthropic.com")
PORT = int(os.environ.get("EGRESS_PORT", "8098"))
LOG = os.environ.get("EGRESS_LOG", "/tmp/egress.log")
LOCK = threading.Lock()


def log(decision, host):
    with LOCK:
        with open(LOG, "a") as f:
            f.write(str(int(time.time())) + " msg=" + decision + " host=" + host + "\n")


def allowed(host):
    return any(host == a or host.endswith("." + a) for a in ALLOW)


class Boundary(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_CONNECT(self):
        host, _, port = self.path.partition(":")
        if not allowed(host):
            log("DENY", host)
            self.send_error(403, "egress denied by the workspace boundary")
            return
        try:
            up = socket.create_connection((host, int(port or 443)), timeout=30)
        except Exception:
            self.send_error(502)
            return
        log("ALLOW", host)
        self.send_response(200, "Connection Established")
        self.end_headers()

        def pump(a, b):
            try:
                while True:
                    d = a.recv(65536)
                    if not d:
                        break
                    b.sendall(d)
            except Exception:
                pass
            finally:
                try:
                    b.shutdown(socket.SHUT_WR)
                except Exception:
                    pass

        t = threading.Thread(target=pump, args=(self.connection, up), daemon=True)
        t.start()
        pump(up, self.connection)
        t.join(timeout=5)
        up.close()

    def _plain(self):
        # Plain-HTTP proxying is never allowed: nothing on the list needs it.
        host = self.headers.get("Host", self.path).split(":")[0]
        log("DENY", host)
        self.send_error(403, "egress denied by the workspace boundary")

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _plain

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    open(LOG, "a").close()
    ThreadingHTTPServer(("127.0.0.1", PORT), Boundary).serve_forever()
