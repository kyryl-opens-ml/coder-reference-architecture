#!/usr/bin/env python3
"""Ten people using the demo at once: the fleet simulation.

Each persona in fleet-personas.json is a Coder user with a role, a brand, a
plan, a harness, a model and a budget. The script does what those people
would do, through the same doors they would use (Coder's API, each
workspace's Report behind Coder's proxy), and then reads what happened from
three places that do not depend on each other: the workspaces' reports, the
gateway's key records, and the trace store.

  fleet.py users                 create the simulated users (members), keep their logins
  fleet.py up [name ...]         each user creates their workspace from their persona
  fleet.py watch [name ...]      follow the workspaces until their runs are finished
  fleet.py ask [name ...]        each user asks for their follow-up change, in plain words, on their Report
  fleet.py deliver [name ...]    users in interactive mode press "deliver the open tickets"
  fleet.py collect --out FILE    gather the results (reports, gateway, traces, the product itself)
  fleet.py board FILE --out HTML one page for the whole fleet, made from a collected FILE
  fleet.py down [name ...]       delete the workspaces

Names are persona users with or without the "sim-" prefix. No names: everyone.

Env:   CODER_URL, CODER_SESSION_TOKEN (an owner's, to create users), GATEWAY_URL,
       GATEWAY_MASTER_KEY, LANGFUSE_URL, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY,
       FLEET_LOGINS (a file for the simulated users' passwords; keep it out of git)
"""

import base64
import concurrent.futures
import html
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = "librechat-modal"
NEEDS = (
    "CODER_URL",
    "CODER_SESSION_TOKEN",
    "GATEWAY_URL",
    "GATEWAY_MASTER_KEY",
    "LANGFUSE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)
CODER = ADMIN = GATEWAY = MASTER = LANGFUSE = LANGFUSE_AUTH = ""


def configure():
    """Read the deployment from the environment; say what is missing instead of a traceback."""
    global CODER, ADMIN, GATEWAY, MASTER, LANGFUSE, LANGFUSE_AUTH
    missing = [name for name in NEEDS if not os.environ.get(name)]
    if missing:
        sys.exit("not set: " + ", ".join(missing) + ". Load the deployment's environment first: see docs/checks.md.")
    CODER = os.environ["CODER_URL"].rstrip("/")
    ADMIN = os.environ["CODER_SESSION_TOKEN"]
    GATEWAY = os.environ["GATEWAY_URL"].rstrip("/")
    MASTER = os.environ["GATEWAY_MASTER_KEY"]
    LANGFUSE = os.environ["LANGFUSE_URL"].rstrip("/")
    LANGFUSE_AUTH = (
        "Basic " + base64.b64encode((os.environ["LANGFUSE_PUBLIC_KEY"] + ":" + os.environ["LANGFUSE_SECRET_KEY"]).encode()).decode()
    )


LOGINS = os.environ.get("FLEET_LOGINS", os.path.join(HERE, "fleet-logins.json"))
PERSONAS = json.load(open(os.path.join(HERE, "fleet-personas.json")))
_tokens = {}


def http(url, headers=None, body=None, method=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method=method or ("POST" if body is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, text = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)
    try:
        return status, json.loads(text)
    except Exception:
        return status, text


def coder(path, token, body=None, method=None, timeout=60):
    return http(CODER + path, {"Coder-Session-Token": token}, body, method, timeout)


def gateway(path, body=None):
    return http(GATEWAY + path, {"Authorization": "Bearer " + MASTER}, body, timeout=120)


def langfuse(path):
    return http(LANGFUSE + path, {"Authorization": LANGFUSE_AUTH})


def chosen(names):
    want = {n if n.startswith("sim-") else "sim-" + n for n in names}
    return [p for p in PERSONAS if not want or p["user"] in want]


def logins():
    try:
        return json.load(open(LOGINS))
    except Exception:
        return {}


def token(p):
    """The persona's own Coder session: everything they do, they do as themselves."""
    if p["user"] not in _tokens:
        status, out = http(CODER + "/api/v2/users/login", body={"email": p["user"] + "@fleet.local", "password": logins()[p["user"]]})
        if status != 201:
            raise SystemExit("cannot sign in as %s: %s %s" % (p["user"], status, str(out)[:200]))
        _tokens[p["user"]] = out["session_token"]
    return _tokens[p["user"]]


def app(p, name):
    return "/@%s/%s.main/apps/%s" % (p["user"], p["workspace"], name)


def report(p, path="status.json", body=None):
    return (
        coder(app(p, "report") + "/" + path, token(p), body, timeout=120)
        if body is None
        else http(CODER + app(p, "report") + "/" + path, {"Coder-Session-Token": token(p), "X-Session-Report": "1"}, body, timeout=120)
    )


def alias(ws):
    return "ws-%s-%s-%s" % (ws["owner_name"], ws["name"], ws["id"][:8])


def workspace(p):
    status, ws = coder("/api/v2/users/%s/workspace/%s" % (p["user"], p["workspace"]), token(p))
    return ws if status == 200 else None


# --- users ---------------------------------------------------------------------
def cmd_users(names):
    saved = logins()
    status, orgs = coder("/api/v2/users/me/organizations", ADMIN)
    org = orgs[0]["id"]
    for p in chosen(names):
        status, found = coder("/api/v2/users?q=" + p["user"], ADMIN)
        exists = status == 200 and any(u["username"] == p["user"] for u in found.get("users", []))
        if exists and p["user"] in saved:
            print("%-10s exists" % p["user"])
            continue
        if exists:
            print("%-10s exists, but its password is not in %s" % (p["user"], LOGINS))
            continue
        saved[p["user"]] = secrets.token_urlsafe(15).replace("-", "a").replace("_", "b")
        status, out = coder(
            "/api/v2/users",
            ADMIN,
            {
                "email": p["user"] + "@fleet.local",
                "username": p["user"],
                "name": p["role"],
                "password": saved[p["user"]],
                "login_type": "password",
                "organization_ids": [org],
            },
        )
        print("%-10s %s" % (p["user"], "created" if status == 201 else "FAILED %s %s" % (status, str(out)[:160])))
        # Passwords: never readable by anyone else, not even for the moment of writing.
        with os.fdopen(os.open(LOGINS, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(saved, f, indent=1)
        os.chmod(LOGINS, 0o600)


# --- workspaces ----------------------------------------------------------------
def cmd_up(names):
    status, templates = coder("/api/v2/templates", ADMIN)
    template = next(t for t in templates if t["name"] == TEMPLATE)
    for p in chosen(names):
        if workspace(p):
            print("%-10s %s already exists" % (p["user"], p["workspace"]))
            continue
        params = {
            "run_mode": p["run_mode"],
            "budget": str(p["budget"]),
            "agent_model": p["model"],
            "plan": p["plan"],
            "brand": p["brand"],
            "harnesses": p["harnesses"],
            "request": p.get("request", ""),
            "routing": p.get("routing", "off"),
        }
        status, ws = coder(
            "/api/v2/users/me/workspaces",
            token(p),
            {
                "template_id": template["id"],
                "name": p["workspace"],
                "rich_parameter_values": [{"name": k, "value": v} for k, v in params.items()],
            },
        )
        print(
            "%-10s %-14s %s"
            % (
                p["user"],
                p["workspace"],
                "created (%s, %s, %s on %s)" % (p["plan"], p["run_mode"], p["harnesses"], p["model"])
                if status == 201
                else "FAILED %s %s" % (status, str(ws)[:200]),
            )
        )


def cmd_down(names):
    for p in chosen(names):
        ws = workspace(p)
        if not ws:
            print("%-10s no workspace" % p["user"])
            continue
        status, _ = coder("/api/v2/workspaces/" + ws["id"] + "/builds", token(p), {"transition": "delete"})
        print("%-10s %s delete %s" % (p["user"], p["workspace"], "started" if status == 201 else "FAILED %s" % status))


def snapshot(p):
    """One line of truth about a persona's workspace right now."""
    ws = workspace(p)
    if not ws:
        return {"user": p["user"], "state": "no workspace"}
    build = ws["latest_build"]
    agent = next((a for r in build.get("resources") or [] for a in r.get("agents") or []), None)
    out = {
        "user": p["user"],
        "workspace": p["workspace"],
        "build": build["job"]["status"],
        "agent": agent["status"] if agent else "none",
        "alias": alias(ws),
    }
    if out["agent"] != "connected":
        out["state"] = "starting" if out["build"] in ("pending", "running", "succeeded") else "build " + out["build"]
        return out
    status, st = report(p)
    if status != 200 or not isinstance(st, dict):
        out["state"] = "report not answering (%s)" % status
        return out
    out["status"] = st
    busy = st.get("current") or st.get("autopilot") == "running"
    out["state"] = "working" if busy else "idle"
    return out


def line(snap):
    st = snap.get("status")
    if not st:
        return "%-10s %s" % (snap["user"], snap["state"])
    plan = [t for t in st["plan"] if t.get("kind") != "request"]
    requests = [t for t in st["plan"] if t.get("kind") == "request"]
    cur = st.get("current") or {}
    spend = st.get("spend") or {}
    last = {}
    for d in st["deliveries"]:
        last[d["ticket"]] = d
    marks = " ".join(
        "%s:%s" % (t["id"], "pass" if t.get("done") else ("FAIL" if last.get(t["id"], {}).get("verdict") == "FAIL" else "open"))
        for t in plan
    )
    asked = " ".join(
        "%s:%s" % (t["id"], {"PASS": "done", "FAIL": "FAIL"}.get(last.get(t["id"], {}).get("verdict"), "wait")) for t in requests
    )
    return "%-10s %-8s product %s | checks %s | %s %s| $%.3f of $%s | %s" % (
        snap["user"],
        snap["state"],
        st.get("product") or "-",
        "%d/%d" % (sum(c["ok"] for c in (st.get("checks") or {}).get("checks", [])), len((st.get("checks") or {}).get("checks", []))),
        marks or "no plan",
        asked + " " if asked else "",
        spend.get("spend") or 0,
        spend.get("budget"),
        ("delivering %s with %s" % (cur.get("ticket"), cur.get("harness"))) if cur else st.get("autopilot"),
    )


def cmd_watch(names, minutes=40, until=None):
    people = chosen(names)
    deadline = time.time() + minutes * 60
    shown = {}
    while True:
        with concurrent.futures.ThreadPoolExecutor(10) as pool:
            snaps = list(pool.map(snapshot, people))
        for s in snaps:
            text = line(s)
            if shown.get(s["user"]) != text:
                print(time.strftime("%H:%M:%S ") + text, flush=True)
                shown[s["user"]] = text
        finished = [
            s
            for s in snaps
            if s.get("status") and s["state"] == "idle" and (until(s) if until else True) and (s["status"].get("checks") is not None)
        ]
        if len(finished) == len(snaps) or time.time() > deadline:
            return snaps
        time.sleep(20)


def cmd_ask(names):
    asked = []
    for p in chosen(names):
        if not p.get("ask"):
            continue
        status, out = report(p, "request", {"text": p["ask"]})
        print("%-10s asked: %s -> %s %s" % (p["user"], p["ask"][:70], status, str(out)[:80]))
        if status == 202:
            asked.append(p["user"])
    return asked


def cmd_deliver(names):
    for p in chosen(names):
        if not p.get("deliver") and not names:
            continue
        status, out = report(p, "deliver", {"tickets": "all"})
        print("%-10s pressed deliver -> %s %s" % (p["user"], status, str(out)[:80]))


# --- results -------------------------------------------------------------------
def traces(key_alias):
    rows, page = [], 1
    while page <= 30:
        status, d = langfuse("/api/public/traces?limit=100&page=%d&tags=%s" % (page, urllib.parse.quote("user_api_key_alias:" + key_alias)))
        got = d.get("data", []) if status == 200 and isinstance(d, dict) else []
        rows += got
        if len(got) < 100:
            break
        page += 1
    return rows


def tag(trace, prefix):
    return next((t[len(prefix) :] for t in trace.get("tags") or [] if t.startswith(prefix)), "")


def product_view(p, st):
    """What a visitor to this persona's product would get, fetched through Coder's proxy as that persona."""
    base = app(p, "librechat")
    out = {}
    status, cfg = coder(base + "/api/config", token(p))
    out["config"] = status
    out["app_title"] = cfg.get("appTitle") if isinstance(cfg, dict) else None
    status, banner = coder(base + "/api/banner", token(p))
    out["banner"] = (banner.get("message") if isinstance(banner, dict) else None) or ""
    status, page = coder(base + "/", token(p))
    out["page"] = status
    out["base_href"] = ('base href="' + base + '/"') in page if isinstance(page, str) else False
    login = (st or {}).get("product_login") or {}
    if login.get("email"):
        status, auth = http(
            CODER + base + "/api/auth/login", {"Coder-Session-Token": token(p)}, {"email": login["email"], "password": login["password"]}
        )
        out["sign_in"] = status
        if status == 200 and isinstance(auth, dict) and auth.get("token"):
            status, eps = http(
                CODER + base + "/api/endpoints", {"Coder-Session-Token": token(p), "Authorization": "Bearer " + auth["token"]}
            )
            out["endpoints"] = sorted(eps.keys()) if isinstance(eps, dict) else status
    return out


def collect_one(p):
    snap = snapshot(p)
    st = snap.get("status")
    row = {
        "user": p["user"],
        "role": p["role"],
        "workspace": p["workspace"],
        "plan": p["plan"],
        "brand": p["brand"],
        "harnesses": p["harnesses"],
        "model": p["model"],
        "run_mode": p["run_mode"],
        "budget": p["budget"],
        "state": snap["state"],
    }
    if not st:
        return row
    row["alias"] = snap["alias"]
    row["verdict"] = st["verdict"]
    row["tickets"] = [{"id": t["id"], "title": t["title"], "kind": t.get("kind"), "done": t.get("done")} for t in st["plan"]]
    row["deliveries"] = [
        {k: d.get(k) for k in ("ticket", "kind", "harness", "model", "verdict", "rounds", "seconds", "cost", "calls", "reason", "files")}
        for d in st["deliveries"]
    ]
    for d in row["deliveries"]:
        d["files"] = len(d.get("files") or [])
    row["checks"] = {c["check"]: c["ok"] for c in (st.get("checks") or {}).get("checks", [])}
    row["egress_denied"] = st.get("egress_denied")
    row["report_spend"] = (st.get("spend") or {}).get("spend")
    status, keys = gateway("/key/list?return_full_object=true&key_alias=" + snap["alias"])
    key = (keys.get("keys") or [None])[0] if isinstance(keys, dict) else None
    row["gateway"] = {"spend": key.get("spend"), "budget": key.get("max_budget"), "owner": key.get("user_id")} if key else None
    by = {}
    rows = traces(snap["alias"])
    for t in rows:
        k = (t.get("name") or "?", tag(t, "ticket:") or "-", tag(t, "model:") or "?")
        agg = by.setdefault(k, {"calls": 0, "cost": 0.0, "errors": 0})
        agg["calls"] += max(1, len(t.get("observations") or []))
        agg["cost"] += t.get("totalCost") or 0
    row["traces"] = {
        "count": len(rows),
        "cost": round(sum(t.get("totalCost") or 0 for t in rows), 4),
        "users": sorted({t.get("userId") or "" for t in rows}),
        "sessions": sorted({t.get("sessionId") or "" for t in rows}),
        "by": [
            {"harness": k[0], "ticket": k[1], "model": k[2], "calls": v["calls"], "cost": round(v["cost"], 4)}
            for k, v in sorted(by.items())
        ],
    }
    row["product"] = product_view(p, st)
    return row


def cmd_collect(names, out_path=None):
    people = chosen(names)
    with concurrent.futures.ThreadPoolExecutor(10) as pool:
        rows = list(pool.map(collect_one, people))
    print(
        "%-10s %-10s %-12s %-16s %-8s %-22s %-9s %-9s %s"
        % ("user", "plan", "harness", "model", "verdict", "deliveries", "gateway$", "traces$", "product")
    )
    for r in rows:
        if "verdict" not in r:
            print("%-10s %s" % (r["user"], r["state"]))
            continue
        d = " ".join(
            "%s:%s%s" % (x["ticket"], "ok" if x["verdict"] == "PASS" else "FAIL", "" if x["rounds"] == 1 else "(2)")
            for x in r["deliveries"]
        )
        pv = r.get("product") or {}
        print(
            "%-10s %-10s %-12s %-16s %-8s %-22s %-9s %-9s %s"
            % (
                r["user"],
                r["plan"],
                r["harnesses"][:12],
                r["model"],
                r["verdict"],
                d[:22],
                "%.3f" % ((r.get("gateway") or {}).get("spend") or 0),
                "%.3f" % r["traces"]["cost"],
                "%s title=%r sign-in=%s" % (pv.get("page"), pv.get("app_title"), pv.get("sign_in")),
            )
        )
    if out_path:
        json.dump({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "coder": CODER, "people": rows}, open(out_path, "w"), indent=1)
        print("written:", out_path)
    return rows


BOARD_CSS = """
:root{--bg:#0C0D0F;--surface:#14161A;--ink:#ECEDEF;--ink2:#B9BCC2;--muted:#878C95;--rule:#1E2126;--rule2:#30343B;
--line:#6A707A;--ok:#B9D3A6;--bad:#E8A29B;--mono:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
--sans:ui-sans-serif,system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink2);font:16px/1.5 var(--sans)}
main{max-width:1200px;margin:0 auto;padding:44px 32px 80px}
h1{font-size:36px;font-weight:500;letter-spacing:-.03em;color:var(--ink);margin:6px 0 0;line-height:1.1}
h2{font-size:22px;font-weight:500;letter-spacing:-.02em;color:var(--ink);margin:0 0 4px}
.label,th{font:500 12.5px/1.4 var(--mono);color:var(--muted);letter-spacing:.01em}
.sub{color:var(--muted);font-size:15px;margin:6px 0 16px;max-width:760px}
section{margin-top:44px;padding-top:22px;border-top:1px solid var(--rule2)}
.tiles{display:grid;grid-template-columns:repeat(5,1fr);margin-top:28px;border:1px solid var(--rule2)}
.tile{padding:16px 18px;border-right:1px solid var(--rule2)}.tile:last-child{border-right:0}
.tile .v{font-size:26px;font-weight:500;letter-spacing:-.02em;color:var(--ink);margin-top:6px;line-height:1.15}
.tile .n{font-size:13px;color:var(--muted);margin-top:4px}.ok{color:var(--ok)!important}.bad{color:var(--bad)!important}
table{width:100%;border-collapse:collapse}th{text-align:left;padding:0 14px 8px 0;border-bottom:1px solid var(--rule2)}
td{padding:11px 14px 11px 0;border-bottom:1px solid var(--rule);vertical-align:top;font-size:15px}
td.m,.m{font-family:var(--mono);font-size:13px}td.r,th.r{text-align:right;padding-right:0;padding-left:22px;white-space:nowrap}
td.last,th.last{padding-left:26px}td b{font-weight:500;color:var(--ink)}.dim{color:var(--muted)}
.pill{display:inline-block;font:500 12px/1 var(--mono);padding:4px 7px;border:1px solid var(--line);color:var(--ink2)}
.pill.ok{border-color:var(--ok)}.pill.bad{border-color:var(--bad)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:44px}.bar{height:3px;background:var(--rule2);margin-top:7px}
.bar i{display:block;height:3px;background:var(--ink)}
"""
HARNESS = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "qwen": "Qwen Code", "pi": "Pi", "prime-agent": "Prime Agent"}


def cmd_board(src, out_path):
    """A static page for the whole fleet, from a collected file: every person, what they asked for, who
    delivered it, how long it took, what it cost; then the same deliveries by harness and by model."""
    data = json.load(open(src))
    people = data["people"]
    esc = html.escape

    def money(x):
        return "$%.2f" % x if x >= 0.995 else "$%.3f" % x

    rows, by_h, by_m = [], {}, {}
    deliveries = passed = seconds = 0
    spend = 0.0
    for r in people:
        ds = r.get("deliveries") or []
        plan = [t for t in r.get("tickets") or [] if t.get("kind") != "request"]
        asked = [t for t in r.get("tickets") or [] if t.get("kind") == "request"]
        cost = (r.get("gateway") or {}).get("spend") or 0
        spend += cost
        deliveries += len(ds)
        passed += sum(1 for d in ds if d["verdict"] == "PASS")
        seconds += sum(d["seconds"] for d in ds)
        for d in ds:
            for key, table in ((d["harness"], by_h), (d["model"], by_m)):
                a = table.setdefault(key, {"n": 0, "ok": 0, "s": 0, "c": 0.0, "first": 0})
                a["n"] += 1
                a["ok"] += d["verdict"] == "PASS"
                a["first"] += d["verdict"] == "PASS" and d["rounds"] == 1
                a["s"] += d["seconds"]
                a["c"] += d.get("cost") or 0
        verdict = r.get("verdict") or r.get("state")
        why = next((d["reason"] for d in ds if d.get("reason")), "")
        done = "%d of %d" % (sum(1 for t in plan if t.get("done")), len(plan)) if plan else "—"
        pv = r.get("product") or {}
        rows.append(
            "<tr><td><b>%s</b><br><span class='dim'>%s</span></td><td>%s%s</td><td>%s<br><span class='dim m'>%s</span></td>"
            "<td><span class='pill %s'>%s</span>%s</td><td class='m r'>%s</td><td class='m r'>%s</td>"
            "<td class='m r'>%d s</td><td class='m r'>%s<div class='bar'><i style='width:%d%%'></i></div></td>"
            "<td class='m last'>%s</td></tr>"
            % (
                esc(r["user"].replace("sim-", "")),
                esc(r["role"]),
                esc(r["plan"]) + (" · " + esc(r["brand"]) if r["plan"] in ("whitelabel", "frontend", "none") else ""),
                "<br><span class='dim'>asked: " + esc(asked[0]["title"]) + "</span>" if asked else "",
                esc(", ".join(HARNESS.get(h, h) for h in r["harnesses"].split(","))),
                esc(r["model"]),
                "ok" if verdict == "PASS" else "bad" if why else "",
                esc(str(verdict)),
                "<br><span class='dim'>" + esc(why) + "</span>" if why else "",
                done,
                "%d / %d" % (sum(1 for d in ds if d["verdict"] == "PASS"), len(ds)),
                sum(d["seconds"] for d in ds),
                esc(money(cost)),
                min(100, int(100 * cost / r["budget"])) if r.get("budget") else 0,
                esc(str(pv.get("app_title") or "—")),
            )
        )

    def breakdown(table, names=None):
        out = []
        for key, a in sorted(table.items(), key=lambda kv: -kv[1]["n"]):
            out.append(
                "<tr><td><b>%s</b></td><td class='m r'>%d</td><td class='m r'>%d</td><td class='m r'>%d</td>"
                "<td class='m r'>%d s</td><td class='m r'>%s</td></tr>"
                % (
                    esc((names or {}).get(key, key)),
                    a["n"],
                    a["ok"],
                    a["first"],
                    a["s"] // max(1, a["n"]),
                    esc(money(a["c"] / max(1, a["n"]))),
                )
            )
        return (
            "<table><thead><tr><th></th><th class='r'>Deliveries</th><th class='r'>Passed</th><th class='r'>First round</th>"
            "<th class='r'>Time each</th><th class='r'>Cost each</th></tr></thead><tbody>" + "".join(out) + "</tbody></table>"
        )

    traces = sum((r.get("traces") or {}).get("count", 0) for r in people)
    matched = sum(
        1 for r in people if r.get("gateway") and abs((r["gateway"].get("spend") or 0) - (r.get("traces") or {}).get("cost", -1)) < 0.002
    )
    page = "".join(
        [
            "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>",
            "<meta name=robots content=noindex><title>The fleet: ten people, one round</title><style>",
            BOARD_CSS,
            "</style><main>",
            "<p class='label'>Coder reference architecture demo · the fleet · ",
            esc(data.get("at", "")[:10]),
            "</p>",
            "<h1>Ten people, one round.</h1><p class='sub' style='margin-top:14px'>Every row is a simulated person with their own Coder "
            "account, workspace, budgeted gateway key and copy of the product. The numbers come from three places that do not depend "
            "on each other: each workspace's report, the gateway's key records, and the trace store.</p>",
            "<div class='tiles'><div class='tile'><div class='label'>People</div><div class='v'>%d</div><div class='n'>workspaces, at once</div></div>"
            % len(people),
            "<div class='tile'><div class='label'>Deliveries</div><div class='v'>%d</div><div class='n'>%d passed their check</div></div>"
            % (deliveries, passed),
            "<div class='tile'><div class='label'>Agent time</div><div class='v'>%d min</div><div class='n'>across the fleet</div></div>"
            % round(seconds / 60),
            "<div class='tile'><div class='label'>Model spend</div><div class='v'>%s</div><div class='n'>at the gateway</div></div>"
            % esc(money(spend)),
            "<div class='tile'><div class='label'>Traces</div><div class='v'>%d</div><div class='n'>%d of %d workspaces match the gateway's spend</div></div></div>"
            % (traces, matched, len(people)),
            "<section><h2>Who did what</h2><p class='sub'>The plan is what the workspace started with; a request is what the person asked for "
            "in plain words. The verdict is the plan's, checked on the product as it stands.</p>"
            "<table><thead><tr><th>Person</th><th>Plan</th><th>Harness, model</th><th>Verdict</th><th class='r'>Tickets</th>"
            "<th class='r'>Deliveries</th><th class='r'>Agent time</th><th class='r'>Spend</th><th class='last'>Product says</th></tr></thead><tbody>",
            "".join(rows),
            "</tbody></table></section>",
            "<section><div class='two'><div><h2>By harness</h2><p class='sub'>The same deliveries, grouped by who did them.</p>",
            breakdown(by_h, HARNESS),
            "</div><div><h2>By model</h2><p class='sub'>And by the model they ran on.</p>",
            breakdown(by_m),
            "</div></div></section>",
            "</main></html>",
        ]
    )
    open(out_path, "w").write(page)
    print("written:", out_path)


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        raise SystemExit(__doc__)
    cmd, rest = args[0], args[1:]
    if cmd != "board":  # the board is drawn from a collected file and needs no deployment
        configure()
    out = None
    if "--out" in rest:
        i = rest.index("--out")
        out = rest[i + 1]
        del rest[i : i + 2]
    if cmd == "users":
        cmd_users(rest)
    elif cmd == "up":
        cmd_up(rest)
    elif cmd == "watch":
        cmd_watch(rest)
    elif cmd == "ask":
        cmd_ask(rest)
    elif cmd == "deliver":
        cmd_deliver(rest)
    elif cmd == "collect":
        cmd_collect(rest, out)
    elif cmd == "down":
        cmd_down(rest)
    elif cmd == "board":
        cmd_board(rest[0], out or "fleet-board.html")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
