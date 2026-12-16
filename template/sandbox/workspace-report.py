#!/usr/bin/env python3
"""The workspace's report, served on :8100 (the "Report" and "Agent Vault" apps).

One page for what happened in this workspace and what it cost: the product and
how to sign in to it, the plan with each delivery (who delivered it, on which
model, in how many rounds, for how much, and the diff), requests made in plain
words, the live checks, spend as the gateway sees it, what the egress boundary
refused, and the session's logs. It is also where a person asks for a change
without opening a terminal.

  GET  /                 the page            GET  /status.json   the same facts, for scripts
  GET  /vault            where the keys are  GET  /logs/<name>   one of the session's logs
  GET  /deliveries/<ticket>/<harness>/<file> one delivery's record (prompt, agent log, check log, result)
  GET  /deliveries/<ticket>/<harness>/diff   that delivery's diff, as a page
  POST /request  {"text", "harness"?, "model"?}     ask for a change in plain words
  POST /deliver  {"tickets": "all" | [ids], "harness"?, "model"?}   deliver plan tickets now
  POST /check                                        run the live checks again

POSTs must carry the header X-Session-Report: 1 (a plain web form cannot send
it, so another site cannot post here on a signed-in person's behalf).

Must not hold any credential: it reads spend from the gateway proxy.
"""

import html
import json
import os
import re
import subprocess
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROXY = "http://127.0.0.1:" + os.environ.get("GATEWAY_PROXY_PORT", "8099")
REPO = os.environ.get("SESSION_REPO", "/opt/LibreChat")
DELIVERIES = os.environ.get("SESSION_DELIVERIES", "/tmp/deliveries")
CHECK_OUT = os.environ.get("SESSION_CHECK_OUT", "/tmp/session-check.json")
EGRESS_LOG = os.environ.get("EGRESS_LOG", "/tmp/egress.log")
PORT = int(os.environ.get("REPORT_PORT", "8100"))
SESSION_DIR = os.environ.get("SESSION_DIR", "/opt/session")
TMP = os.environ.get("SESSION_TMP", "/tmp")
HARNESSES = {
    "claude": "Claude Code",
    "codex": "Codex",
    "opencode": "OpenCode",
    "qwen": "Qwen Code",
    "pi": "Pi",
    "prime-agent": "Prime Agent",
}
MODELS = ["kimi-k3.1-pro", "deepseek-v4-pro", "qwen3.8-max", "glm-5.3-flash"]

# name -> file: the only files /logs/ will serve
LOGS = {
    "boot": "/tmp/boot.log",
    "autopilot": "/tmp/autopilot.log",
    "checks": "/tmp/session-check.log",
    "gateway-proxy": "/tmp/gateway-proxy.log",
    "llm-calls": os.environ.get("LLM_CALL_LOG", "/tmp/llm-calls.jsonl"),
    "egress": EGRESS_LOG,
    "librechat": "/tmp/librechat.log",
    "product-start": "/tmp/product-start.log",
    "product-user": "/tmp/product-user.log",
    "openhands": "/tmp/canvas.log",
    "openhands-profile": "/tmp/openhands-profile.log",
    "docker": "/tmp/dockerd.log",
    "deliveries": os.path.join(DELIVERIES, "log.jsonl"),
    "hand-started": "/tmp/session-deliver-manual.log",
}

CSS = """
:root{--bg:#0C0D0F;--surface:#14161A;--ink:#ECEDEF;--ink2:#B9BCC2;--muted:#878C95;--rule:#1E2126;--rule2:#30343B;
--line:#6A707A;--ok:#B9D3A6;--bad:#E8A29B;--mono:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
--sans:ui-sans-serif,system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink2);font:16px/1.5 var(--sans)}
main{max-width:1120px;margin:0 auto;padding:40px 32px 80px}
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
a:hover{text-decoration-color:var(--ink)}
h1{font-size:34px;font-weight:500;letter-spacing:-.03em;color:var(--ink);margin:6px 0 0;line-height:1.1}
h2{font-size:22px;font-weight:500;letter-spacing:-.02em;color:var(--ink);margin:0 0 4px}
.label,th{font:500 12.5px/1.4 var(--mono);color:var(--muted);letter-spacing:.01em}
.sub{color:var(--muted);font-size:15px;margin:0 0 16px}
section{margin-top:44px;padding-top:22px;border-top:1px solid var(--rule2)}
.facts{display:flex;flex-wrap:wrap;gap:6px 22px;margin-top:14px;font:500 13px/1.5 var(--mono);color:var(--ink2)}
.facts span b{font-weight:500;color:var(--muted)}
.tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:0;margin-top:28px;border:1px solid var(--rule2)}
.tile{padding:16px 18px;border-right:1px solid var(--rule2)}.tile:last-child{border-right:0}
.tile .v{font-size:24px;font-weight:500;letter-spacing:-.02em;color:var(--ink);margin-top:6px;line-height:1.15}
.tile .n{font-size:13px;color:var(--muted);margin-top:4px}
.ok{color:var(--ok)!important}.bad{color:var(--bad)!important}.dim{color:var(--muted)}
.bar{height:3px;background:var(--rule2);margin-top:10px}.bar i{display:block;height:3px;background:var(--ink)}
table{width:100%;border-collapse:collapse}th{text-align:left;padding:0 14px 8px 0;border-bottom:1px solid var(--rule2)}
td{padding:12px 14px 12px 0;border-bottom:1px solid var(--rule);vertical-align:top;font-size:15px}
tr.main td{border-bottom:0;padding-bottom:2px}tr.more td{padding-top:0}tr.more details{margin-top:0}
th.r,td.r{white-space:nowrap;padding-left:14px}
td.m,.m{font-family:var(--mono);font-size:13px}td.r,th.r{text-align:right;padding-right:0}
td .t{color:var(--ink)}
details{margin-top:6px}summary{cursor:pointer;color:var(--muted);font:500 12.5px/1.6 var(--mono)}
pre{background:var(--surface);border:1px solid var(--rule2);padding:12px 14px;overflow:auto;white-space:pre-wrap;
font:13px/1.6 var(--mono);color:var(--ink2);margin:8px 0 0}
.pill{display:inline-block;font:500 12px/1 var(--mono);padding:4px 7px;border:1px solid var(--line);color:var(--ink2)}
.pill.ok{border-color:var(--ok)}.pill.bad{border-color:var(--bad)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:40px}
.kv{display:grid;grid-template-columns:150px 1fr;gap:6px 14px;font-size:15px}.kv div:nth-child(odd){color:var(--muted)}
.kv code,.code{font:13.5px/1.5 var(--mono);color:var(--ink)}
form.ask{margin-top:16px;display:grid;gap:10px}
textarea,select{background:var(--surface);color:var(--ink);border:1px solid var(--line);padding:10px 12px;
font:15px/1.5 var(--sans);width:100%}textarea{min-height:84px;resize:vertical}
.row{display:flex;gap:10px;align-items:center}.row select{width:auto}
button{background:var(--ink);color:var(--bg);border:0;padding:0 18px;height:42px;font:600 14px/1 var(--sans);cursor:pointer}
button.sec{background:transparent;color:var(--ink);border:1px solid var(--line)}button:disabled{opacity:.55;cursor:default}
:focus-visible{outline:2px solid var(--ok);outline-offset:2px}
.now{margin-top:20px;padding:12px 16px;border:1px solid var(--line);font:500 13.5px/1.5 var(--mono);color:var(--ink)}
.diff .a{color:var(--ok)}.diff .d{color:var(--bad)}.diff .h{color:var(--muted)}.diff .f{color:var(--ink)}
@media (max-width:860px){.tiles{grid-template-columns:1fr 1fr}.tile{border-bottom:1px solid var(--rule2)}
.two{grid-template-columns:1fr}main{padding:28px 18px 60px}}
"""

JS = """
const post = async (path, body) => {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Session-Report': '1'},
                               body: JSON.stringify(body || {})});
  return r.json().catch(() => ({}));
};
document.querySelectorAll('[data-post]').forEach((b) => b.addEventListener('click', async (e) => {
  e.preventDefault(); b.disabled = true;
  let body = JSON.parse(b.dataset.body || '{}');
  const form = b.closest('form');
  if (form) {
    const text = form.querySelector('textarea').value.trim();
    if (text.length < 8) { b.disabled = false; form.querySelector('textarea').focus(); return; }
    body = {text, harness: form.querySelector('[name=harness]').value, model: form.querySelector('[name=model]').value};
  }
  await post(b.dataset.post, body);
  setTimeout(() => location.reload(), 1200);
}));
// The product's password stays covered until someone asks for it: a Report is
// often on a shared screen.
document.querySelectorAll('[data-reveal]').forEach((a) => a.addEventListener('click', (e) => {
  e.preventDefault();
  const code = a.previousElementSibling;
  const shown = a.textContent === 'hide';
  code.textContent = shown ? '••••••••••••' : code.dataset.secret;
  a.textContent = shown ? 'show' : 'hide';
}));
// One click into the product: sign in with the workspace's own account, then
// open it. The product is served from this page's origin (both sit behind
// Coder's proxy), so its session cookie lands where the product reads it.
document.querySelectorAll('[data-signin]').forEach((b) => b.addEventListener('click', async (e) => {
  e.preventDefault(); b.disabled = true;
  const url = b.dataset.signin;
  const tab = window.open('', '_blank');
  try {
    await fetch(url + '/api/auth/login', {method: 'POST', credentials: 'same-origin',
                                          headers: {'Content-Type': 'application/json'},
                                          body: JSON.stringify({email: b.dataset.email, password: b.dataset.password})});
  } catch (err) { /* the product's own sign-in page is the fallback */ }
  if (tab) tab.location = url + '/'; else location.href = url + '/';
  b.disabled = false;
}));
// Keep the page current while work is running, without eating a half-written request.
let seen = document.body.dataset.stamp;
setInterval(async () => {
  const ta = document.querySelector('textarea');
  if (ta && ta.value.trim()) return;
  try {
    const s = await (await fetch('status.json', {cache: 'no-store'})).json();
    if (s.stamp !== seen) location.reload();
  } catch (e) {}
}, 8000);
"""


def esc(x):
    return html.escape(str(x if x is not None else ""))


def sh(cmd, timeout=15):
    try:
        return subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def load(path, default=None):
    try:
        return json.load(open(path))
    except Exception:
        return default


def spend():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(PROXY + "/_workspace/spend", timeout=10) as r:
            return json.loads(r.read())
    except Exception as e:
        return {"ok": False, "error": repr(e)}


def deliveries():
    rows = []
    try:
        for line in open(os.path.join(DELIVERIES, "log.jsonl")):
            rows.append(json.loads(line))
    except Exception:
        pass
    return rows


def tail(path, n):
    try:
        return "\n".join(open(path, errors="replace").read().splitlines()[-n:])
    except Exception:
        return ""


def autopilot():
    """off (interactive mode), running, or done: read from the unattended run's own log."""
    log = tail(LOGS["autopilot"], 4000)
    if not log:
        return "off"
    return "done" if "== done" in log else "running"


def egress():
    """Hosts the boundary refused, with how often."""
    seen = {}
    try:
        for line in open(EGRESS_LOG, errors="replace"):
            if "msg=DENY" in line:
                m = re.search(r"host=(\S+)", line)
                host = m.group(1) if m else "?"
                seen[host] = seen.get(host, 0) + 1
    except Exception:
        pass
    return sorted(seen.items(), key=lambda kv: -kv[1])


def facts():
    """Everything the page and status.json show, gathered once."""
    session = load(SESSION_DIR + "/session.json", {}) or {}
    try:
        plan = json.loads(sh("session-plan json", 90) or "[]")
    except Exception:
        plan = []
    tickets = [t for t in plan if t.get("kind") != "request"]
    rows = deliveries()
    login = load(TMP + "/product-login.json", {}) or {}
    current = load(TMP + "/session-current.json")
    checks = load(CHECK_OUT)
    denied = egress()
    product = sh("curl -s -o /dev/null -w '%{http_code}' -m 5 http://localhost:3080/api/config || true")
    verdict = "no plan" if not tickets else ("PASS" if all(t["done"] for t in tickets) else "open")
    stamp = "%d-%d-%s-%s-%s" % (len(rows), len(plan), (current or {}).get("ticket", "-"), verdict, (checks or {}).get("ts", 0))
    return {
        "session": session,
        "plan": plan,
        "verdict": verdict,
        "deliveries": rows,
        "current": current,
        "checks": checks,
        "spend": spend(),
        "egress_denied": sum(n for _, n in denied),
        "egress_denied_hosts": denied[:12],
        "egress_allowed": int(sh("grep -c 'msg=ALLOW' " + EGRESS_LOG + " 2>/dev/null || true") or 0),
        "uncommitted": [re.sub(r"^\s*\S+\s+", "", line) for line in sh("cd " + REPO + " && git status --porcelain").splitlines()][:80],
        "product": product,
        "product_url": session.get("product_url", ""),
        "product_login": login,
        "autopilot": autopilot(),
        "harnesses": tail(TMP + "/harness-versions.txt", 10).splitlines(),
        "stamp": stamp,
    }


def money(x):
    return "n/a" if x is None else "$" + format(x, ".2f") if x >= 0.995 else "$" + format(x, ".3f")


def last_delivery(rows, ticket_id):
    """The attempt to show for a ticket: its last passing one, else its last."""
    mine = [r for r in rows if r.get("ticket") == ticket_id]
    passed = [r for r in mine if r.get("verdict") == "PASS"]
    return (passed or mine or [None])[-1], mine


def delivery_links(r):
    base = "deliveries/%s/%s/" % (esc(r.get("ticket")), esc(r.get("harness")))
    links = ['<a href="%sdiff">diff</a>' % base]
    if r.get("kind") == "request" and r.get("check_by") != "health only" or r.get("check_note"):
        links += ['<a href="%sprompt-0.txt">check prompt</a>' % base, '<a href="%sagent-0.log">check log</a>' % base]
    for n in range(1, int(r.get("rounds") or 1) + 1):
        links += [
            '<a href="%sprompt-%d.txt">prompt %d</a>' % (base, n, n),
            '<a href="%sagent-%d.log">agent log %d</a>' % (base, n, n),
            '<a href="%scheck-%d.log">check %d</a>' % (base, n, n),
        ]
    return " · ".join(links)


def ticket_row(t, rows):
    r, attempts = last_delivery(rows, t["id"])
    request = t.get("kind") == "request"
    if request and t.get("check_by"):
        state = (
            '<span class="pill ok">PASS</span>'
            if t.get("done")
            else '<span class="pill bad">failed</span>'
            if r
            else '<span class="pill">waiting</span>'
        )
    elif request:
        state = (
            '<span class="pill ok">delivered</span><br><span class="dim m">health only</span>'
            if r and r.get("verdict") == "PASS"
            else '<span class="pill bad">failed</span>'
            if r
            else '<span class="pill">waiting</span>'
        )
    else:
        state = (
            '<span class="pill ok">PASS</span>'
            if t.get("done")
            else '<span class="pill">open</span>'
            + ("<br><span class='dim m'>last try failed</span>" if r and r.get("verdict") != "PASS" else "")
        )
    who = "—"
    if r:
        who = "%s<br><span class='dim m'>%s</span>" % (esc(HARNESSES.get(r.get("harness"), r.get("harness"))), esc(r.get("model")))
    files = r.get("files") if r else None
    detail = [
        "<details><summary>the ticket, the check and the record</summary>",
        "<pre>" + esc(t.get("task", "")) + "</pre>",
        "<p class='label' style='margin:10px 0 0'>"
        + (
            "Acceptance check, written by the harness before it changed anything. Read it: it says what was understood."
            if t.get("check_by")
            else "Checked automatically: the product's health only"
            if request
            else "Acceptance check"
        )
        + "</p>",
        "<pre>"
        + esc(t.get("check_text") or t.get("check", ""))
        + "</pre>"
        + ("<p class='dim m' style='margin:6px 0 0'>" + esc(t["check_note"]) + "</p>" if t.get("check_note") else ""),
    ]
    for a in attempts:
        head = "%s on %s: %s in %d round%s, %d s, %s" % (
            HARNESSES.get(a.get("harness"), a.get("harness")),
            a.get("model"),
            a.get("verdict"),
            a.get("rounds") or 0,
            "" if a.get("rounds") == 1 else "s",
            a.get("seconds") or 0,
            money(a.get("cost")),
        )
        detail.append(
            "<p class='label' style='margin:14px 0 0'>" + esc(head) + (" — " + esc(a["reason"]) if a.get("reason") else "") + "</p>"
        )
        if a.get("summary"):
            detail.append("<pre>" + esc(a["summary"]) + "</pre>")
        if a.get("files"):
            detail.append(
                "<pre>" + esc("\n".join("%s  +%s −%s" % (f["file"], f["added"], f["removed"]) for f in a["files"][:30])) + "</pre>"
            )
        detail.append("<p class='m' style='margin:8px 0 0'>" + delivery_links(a) + "</p>")
    detail.append("</details>")
    return (
        "<tr class='main'><td class='m'>%s</td><td><span class='t'>%s</span></td><td>%s</td><td>%s</td>"
        "<td class='m r'>%s</td><td class='m r'>%s</td><td class='m r'>%s</td><td class='m r'>%s</td></tr>"
        "<tr class='more'><td></td><td colspan='7'>%s</td></tr>"
    ) % (
        esc(t["id"]),
        esc(t["title"]),
        state,
        who,
        (str(r.get("rounds")) if r else "—"),
        (str(r.get("seconds")) + " s" if r else "—"),
        (money(r.get("cost")) if r else "—"),
        (str(len(files)) if files is not None else "—"),
        "".join(detail),
    )


def totals(tickets, rows):
    """One line under a table: how many deliveries it took, how long, how much."""
    ids = {t["id"] for t in tickets}
    mine = [r for r in rows if r.get("ticket") in ids]
    if not mine:
        return ""
    cost = sum(r.get("cost") or 0 for r in mine)
    failed = sum(1 for r in mine if r.get("verdict") != "PASS")
    return "<p class='dim m' style='margin:12px 0 0'>%d deliver%s%s, %d s of agent time, %s</p>" % (
        len(mine),
        "y" if len(mine) == 1 else "ies",
        ", %d failed" % failed if failed else "",
        sum(r.get("seconds") or 0 for r in mine),
        esc(money(cost)),
    )


def options(values, chosen, labels=None):
    return "".join(
        '<option value="%s"%s>%s</option>' % (esc(v), " selected" if v == chosen else "", esc((labels or {}).get(v, v))) for v in values
    )


class Report(BaseHTTPRequestHandler):
    def _send(self, status, body, ctype="text/html; charset=utf-8", headers=()):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _page(self, title, body, stamp="", script=True, base=""):
        self._send(
            200,
            "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport "
            "content='width=device-width,initial-scale=1'><title>"
            + esc(title)
            + "</title>"
            + ("<base href='" + base + "'>" if base else "")
            + "<style>"
            + CSS
            + "</style>"
            "<body data-stamp='"
            + esc(stamp)
            + "'><main>"
            + body
            + "</main>"
            + ("<script>" + JS + "</script>" if script else "")
            + "</body></html>",
        )

    # ---- reading ---------------------------------------------------------------
    def do_GET(self):
        path = self.path.split("?")[0]
        if path.startswith("/openhands"):
            url = tail("/tmp/openhands-url", 1).strip()
            if url:
                self._send(302, "", headers=[("Location", url)])
            else:
                self._send(503, "OpenHands URL not published yet; try again in a minute.", "text/plain")
        elif path.startswith("/logs/"):
            name = path[len("/logs/") :].strip("/")
            if name not in LOGS:
                self._send(404, "no such log; known: " + ", ".join(sorted(LOGS)), "text/plain")
            else:
                self._send(200, tail(LOGS[name], 600) or "(empty)", "text/plain; charset=utf-8")
        elif path.startswith("/deliveries/"):
            self.delivery_file(path)
        elif path.startswith("/status.json"):
            self._send(200, json.dumps(facts()), "application/json")
        elif path.startswith("/vault"):
            self.vault()
        else:
            self.report()

    def delivery_file(self, path):
        # /deliveries/<ticket>/<harness>/<file>: one attempt's own record
        parts = path[len("/deliveries/") :].strip("/").split("/")
        ok = (
            len(parts) == 3
            and all(re.fullmatch(r"[A-Za-z0-9_-]{1,40}", p) for p in parts[:2])
            and re.fullmatch(r"(prompt|agent|check)-\d\.(txt|log)|result\.json|diff\.patch|diff", parts[2])
        )
        if not ok:
            self._send(
                404,
                "usage: /deliveries/<ticket>/<harness>/{prompt-N.txt,agent-N.log,check-N.log,result.json,diff.patch,diff}",
                "text/plain",
            )
            return
        if parts[2] != "diff":
            self._send(200, tail(os.path.join(DELIVERIES, *parts), 1200) or "(empty)", "text/plain; charset=utf-8")
            return
        patch = tail(os.path.join(DELIVERIES, parts[0], parts[1], "diff.patch"), 6000)
        lines = []
        for line in patch.splitlines():
            cls = (
                "f"
                if line.startswith(("diff --git", "--- ", "+++ "))
                else "h"
                if line.startswith("@@")
                else "a"
                if line.startswith("+")
                else "d"
                if line.startswith("-")
                else ""
            )
            lines.append("<span class='%s'>%s</span>" % (cls, esc(line)) if cls else esc(line))
        self._page(
            "Diff: %s by %s" % (parts[0], parts[1]),
            "<p class='label'><a href='../../../'>Workspace report</a> / delivery</p>"
            "<h1>What %s changed for %s</h1><p class='sub'>The checkout and the product's config files, before "
            "and after this delivery. Values of secrets in config files are hidden.</p>"
            "<pre class='diff'>%s</pre>" % (esc(HARNESSES.get(parts[1], parts[1])), esc(parts[0]), "\n".join(lines) or "(no change)"),
            script=False,
        )

    # ---- acting ----------------------------------------------------------------
    def do_POST(self):
        if self.headers.get("X-Session-Report") != "1":
            self._send(403, json.dumps({"error": "missing X-Session-Report header"}), "application/json")
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
        except Exception:
            body = {}
        path = self.path.split("?")[0].rstrip("/")
        harness = body.get("harness") if body.get("harness") in HARNESSES else None
        model = body.get("model") if body.get("model") in MODELS else None
        extra = (["--harness", harness] if harness else []) + (["--model", model] if model else [])
        if path.endswith("/request"):
            text = str(body.get("text") or "").strip()
            if len(text) < 8:
                self._send(400, json.dumps({"error": "say what to change (8 characters or more)"}), "application/json")
                return
            out = subprocess.run(["session-request"] + extra + [text], capture_output=True, text=True, timeout=30)
            self._send(
                202 if out.returncode == 0 else 500, out.stdout.strip() or json.dumps({"error": out.stderr[-300:]}), "application/json"
            )
        elif path.endswith("/deliver"):
            ids = body.get("tickets")
            which = ["--all"] if ids in (None, "all") else [str(i) for i in ids if re.fullmatch(r"[A-Za-z0-9]{1,8}", str(i))]
            if not which:
                self._send(400, json.dumps({"error": "no tickets"}), "application/json")
                return
            log = open("/tmp/session-deliver-manual.log", "a")
            subprocess.Popen(
                ["session-deliver"] + which + ["--queue"] + extra,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
            self._send(202, json.dumps({"started": which}), "application/json")
        elif path.endswith("/check"):
            subprocess.Popen(
                ["bash", "-lc", "session-check > /tmp/session-check.log 2>&1"], stdin=subprocess.DEVNULL, start_new_session=True
            )
            self._send(202, json.dumps({"started": "live checks"}), "application/json")
        else:
            self._send(404, json.dumps({"error": "unknown action"}), "application/json")

    # ---- pages -----------------------------------------------------------------
    def vault(self):
        d = spend()
        env_view = "\n".join(
            k + "=" + esc(os.environ.get(k, "(unset)")) for k in ("ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "YDC_API_KEY", "GATEWAY_KEY")
        )
        budget = d.get("budget")
        self._page(
            "Agent Vault",
            "".join(
                [
                    "<p class='label'>Agent Vault</p><h1>Where the keys are</h1>",
                    "<p class='sub' style='max-width:720px;margin-top:12px'>No model-provider key exists in this workspace. "
                    "The provider key lives only in the control plane's AI gateway. This workspace has its own gateway key: "
                    "budgeted, limited to a model list, revocable. A local proxy holds it and attaches it to each call on "
                    "the way out, so the agents' environment carries placeholders only.</p>",
                    "<section><h2>Keys</h2><div class='kv' style='margin-top:14px'>"
                    "<div>Model provider key</div><div><span class='ok'>not in this workspace</span> (control plane only)</div>"
                    "<div>Workspace gateway key</div><div><span class='ok'>held by the gateway proxy</span>, alias <code>"
                    + esc(d.get("key_alias"))
                    + "</code>, owner <code>"
                    + esc(d.get("owner"))
                    + "</code></div>"
                    "<div>AI gateway</div><div><code>" + esc(d.get("gateway")) + "</code></div></div></section>",
                    "<section><h2>Budget and model list</h2><p class='sub'>Enforced at the gateway, not here.</p>"
                    "<div class='kv'><div>Spent</div><div>"
                    + (
                        esc(money(d.get("spend")))
                        + " of $"
                        + esc(format(budget, "g") if budget is not None else "unlimited")
                        + " per "
                        + esc(d.get("budget_duration"))
                        if d.get("ok")
                        else "<span class='bad'>gateway not reachable</span>"
                    )
                    + "</div><div>Resets</div><div class='m'>"
                    + esc(d.get("budget_reset_at"))
                    + "</div>"
                    "<div>Models allowed</div><div class='m'>" + esc(", ".join(d.get("models") or [])) + "</div>"
                    "<div>Calls signed</div><div>"
                    + esc(d.get("calls", 0))
                    + ", "
                    + esc(d.get("refused_or_failed", 0))
                    + " refused or failed</div></div></section>",
                    "<section><h2>What a process in this workspace sees</h2><pre>" + env_view + "</pre></section>",
                ]
            ),
            script=False,
        )

    def report(self):
        f = facts()
        s, d, rows = f["session"], f["spend"], f["deliveries"]
        plan = [t for t in f["plan"] if t.get("kind") != "request"]
        requests = [t for t in f["plan"] if t.get("kind") == "request"]
        checks = (f["checks"] or {}).get("checks") or []
        failing = [c for c in checks if not c["ok"]]
        budget = d.get("budget")
        spent = d.get("spend") or 0
        share = min(100, int(100 * spent / budget)) if d.get("ok") and budget else 0
        login = f["product_login"]
        up = f["product"] == "200"
        rotation = [h for h in (s.get("harnesses") or "").split(",") if h]

        out = [
            "<p class='label'>Workspace report</p>",
            "<h1>" + esc(s.get("workspace") or "This workspace") + "</h1>",
            "<div class='facts'>"
            + "".join(
                "<span><b>%s</b> %s</span>" % (k, esc(v))
                for k, v in (
                    ("owner", s.get("owner")),
                    ("plan", s.get("plan")),
                    ("brand", s.get("brand")),
                    ("mode", s.get("run_mode")),
                    ("model", s.get("model")),
                    ("routing", "small tickets on glm-5.3-flash" if s.get("routing") == "on" else ""),
                    ("harnesses", ", ".join(HARNESSES.get(h, h) for h in rotation)),
                )
                if v
            )
            + "</div>",
        ]

        cur = f["current"]
        if cur:
            out.append(
                "<div class='now'>Delivering %s with %s, %d s so far. This page updates itself.</div>"
                % (
                    esc(cur.get("ticket")),
                    esc(HARNESSES.get(cur.get("harness"), cur.get("harness"))),
                    max(0, int(time.time()) - int(cur.get("since") or time.time())),
                )
            )
        elif f["autopilot"] == "running":
            out.append("<div class='now'>The unattended run is in progress. This page updates itself.</div>")

        verdict_cls = "ok" if f["verdict"] == "PASS" else ""
        out.append(
            "<div class='tiles'>"
            "<div class='tile'><div class='label'>Plan verdict</div><div class='v %s'>%s</div>"
            "<div class='n'>%d of %d tickets pass now</div></div>"
            % (verdict_cls, esc(f["verdict"]), sum(1 for t in plan if t.get("done")), len(plan))
            + "<div class='tile'><div class='label'>Live checks</div><div class='v %s'>%s</div>"
            "<div class='n'>%s</div></div>"
            % (
                "ok" if checks and not failing else "bad" if failing else "",
                ("%d/%d" % (len(checks) - len(failing), len(checks))) if checks else "not run",
                "the workspace's own walls" if not failing else esc("failing: " + ", ".join(c["check"] for c in failing)),
            )
            + "<div class='tile'><div class='label'>LLM spend</div><div class='v'>%s</div>"
            "<div class='n'>of $%s per %s</div><div class='bar'><i style='width:%d%%'></i></div></div>"
            % (
                esc(money(spent)) if d.get("ok") else "n/a",
                esc(format(budget, "g") if budget is not None else "∞"),
                esc(d.get("budget_duration") or "day"),
                share,
            )
            + "<div class='tile'><div class='label'>Egress denied</div><div class='v'>%d</div>"
            "<div class='n'>%d allowed</div></div>"
            % (f["egress_denied"], f["egress_allowed"])
            + "<div class='tile'><div class='label'>Product</div><div class='v %s'>%s</div><div class='n'>%s</div></div>"
            % (
                "ok" if up else "bad",
                "up" if up else "down",
                ("<a href='" + esc(f["product_url"]) + "/' target='_blank' rel='noopener'>open it</a>")
                if f["product_url"]
                else "LibreChat on :3080",
            )
            + "</div>"
        )

        # The product
        out.append(
            "<section><div class='two'><div><h2>The product</h2><p class='sub'>A running copy of LibreChat that "
            "belongs to this workspace. The agents change this copy; you look at the result here.</p>"
            "<div class='kv'><div>Open</div><div>"
            + (
                "<a href='"
                + esc(f["product_url"])
                + "/' target='_blank' rel='noopener'>"
                + esc(s.get("brand") or "the product")
                + "</a> (behind your Coder sign-in)"
                if f["product_url"]
                else "the LibreChat button on the workspace page"
            )
            + "</div><div>Sign in as</div><div><code>"
            + esc(login.get("email") or "being created…")
            + "</code></div>"
            "<div>Password</div><div>"
            + (
                "<code data-secret='" + esc(login.get("password")) + "'>••••••••••••</code> <a href='#' data-reveal>show</a>"
                if login.get("password")
                else "<code>…</code>"
            )
            + "</div>"
            + (
                "<div></div><div><button class='sec' data-signin='"
                + esc(f["product_url"])
                + "' data-email='"
                + esc(login.get("email"))
                + "' data-password='"
                + esc(login.get("password"))
                + "'>Open it signed in</button></div>"
                if f["product_url"] and login.get("password")
                else ""
            )
            + "<div>Models</div><div>the workspace's own key, through the gateway</div></div></div>"
            "<div><h2>Ask for a change</h2><p class='sub'>Say what you want in plain words, and which thing you mean. "
            "One harness delivers it in this workspace; the result and its diff appear below.</p>"
            # The example names the thing as the person sees it. "Make the welcome banner say ..." took a
            # harness fourteen minutes to place; this wording takes about one (docs/lessons.md).
            "<form class='ask'><textarea name='text' placeholder='For example: The banner at the top says Welcome to "
            + esc(s.get("brand") or "LibreChat")
            + ". Make it also say the office is closed on Friday.'></textarea><div class='row'>"
            "<select name='harness' aria-label='Harness'>"
            + options(list(HARNESSES), rotation[0] if rotation else "claude", HARNESSES)
            + "</select><select name='model' aria-label='Model'>"
            + options(MODELS, s.get("model"))
            + "</select>"
            "<button data-post='request'>Ask</button></div></form></div></div></section>"
        )

        # The plan
        head = (
            "<table><thead><tr><th>Ticket</th><th>What</th><th>Now</th><th>Delivered by</th><th class='r'>Rounds</th>"
            "<th class='r'>Time</th><th class='r'>Cost</th><th class='r'>Files</th></tr></thead><tbody>"
        )
        out.append(
            "<section><h2>The plan</h2><p class='sub'>A ticket passes only while its acceptance check passes on the "
            "checkout and the running product as they are now. The workspace runs the check, not the agent.</p>"
        )
        if plan:
            out.append(head + "".join(ticket_row(t, rows) for t in plan) + "</tbody></table>" + totals(plan, rows))
            if any(not t.get("done") for t in plan) and not cur:
                out.append(
                    "<p style='margin-top:16px'><button class='sec' data-post='deliver' data-body='{\"tickets\":\"all\"}'>"
                    "Deliver the open tickets now</button></p>"
                )
        else:
            out.append("<p class='dim'>This workspace was created without a plan.</p>")
        out.append("</section>")

        if requests:
            out.append(
                "<section><h2>Requests</h2><p class='sub'>Asked for in plain words. The harness writes the "
                "acceptance check first, and it has to fail before the change. Read the check and the diff: "
                "together they say what was understood and what was done.</p>"
                + head
                + "".join(ticket_row(t, rows) for t in requests)
                + "</tbody></table>"
                + totals(requests, rows)
                + "</section>"
            )

        # Walls
        out.append(
            "<section><div class='two'><div><h2>Live checks</h2><p class='sub'>What the workspace last found when it "
            "tested its own walls.</p>"
        )
        if checks:
            out.append(
                "<table><tbody>"
                + "".join(
                    "<tr><td style='width:76px'><span class='pill %s'>%s</span></td><td><span class='t'>%s</span><br>"
                    "<span class='dim m'>%s</span></td></tr>"
                    % ("ok" if c["ok"] else "bad", "PASS" if c["ok"] else "FAIL", esc(c["check"]), esc(c["detail"]))
                    for c in checks
                )
                + "</tbody></table>"
            )
        else:
            out.append("<p class='dim'>Not run yet.</p>")
        out.append(
            "<p style='margin-top:14px'><button class='sec' data-post='check'>Run them again</button></p></div><div>"
            "<h2>Spend and egress</h2><p class='sub'>Spend is the gateway's number for this workspace's key. "
            "Each call's trace is kept in the control plane, with every other workspace's.</p><div class='kv'>"
            "<div>Spent</div><div>"
            + (
                esc(money(spent)) + " of $" + esc(format(budget, "g") if budget is not None else "∞")
                if d.get("ok")
                else "<span class='bad'>gateway not reachable</span>"
            )
            + "</div>"
            "<div>Model calls</div><div>"
            + esc(d.get("calls", 0))
            + ", "
            + esc(d.get("refused_or_failed", 0))
            + " refused or failed"
            + (", " + esc(d.get("throttled_retries")) + " retried after the provider throttled them" if d.get("throttled_retries") else "")
            + "</div><div>Key</div><div class='m'>"
            + esc(d.get("key_alias"))
            + "</div>"
            "<div>Egress refused</div><div class='m'>"
            + (esc(", ".join("%s ×%d" % (h, n) for h, n in f["egress_denied_hosts"])) or "nothing yet")
            + "</div></div></div></div></section>"
        )

        # The checkout, harnesses, logs
        un = f["uncommitted"]
        out.append(
            "<section><div class='two'><div><h2>Changed in the checkout</h2><p class='sub'>%d file%s differ from the "
            "commit this workspace started on. Nothing is pushed.</p><pre>%s</pre></div>"
            % (len(un), "" if len(un) == 1 else "s", esc("\n".join(un[:40])) or "clean")
            + "<div><h2>Harnesses and logs</h2><p class='sub'>What is installed here, and the session's own logs.</p><pre>"
            + esc("\n".join(f["harnesses"]) or "…")
            + "</pre><p class='m' style='margin-top:12px'>"
            + " · ".join('<a href="logs/%s">%s</a>' % (n, n) for n in sorted(LOGS))
            + " · <a href='vault'>agent vault</a> · <a href='status.json'>status.json</a></p></div></div></section>"
        )
        self._page("Workspace report: " + str(s.get("workspace") or ""), "".join(out), stamp=f["stamp"])

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Report).serve_forever()
