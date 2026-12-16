#!/usr/bin/env python3
"""End-to-end check of the hosted demo, from a laptop, through public APIs only.

It creates a fresh workspace in autonomous mode and follows one piece of work
across all three parts of the reference architecture:

  Control plane (Railway)   coder-server, coder-gateway and the trace store
                            (Langfuse) answer; the template is there; the
                            gateway refuses an over-budget key and an off-list
                            model.
  A workspace (Modal)       the workspace is provisioned and its agent dials
                            out; it gets its own gateway key with the budget
                            and allowlist the template asked for; it passes
                            its own live checks; it delivers its ticketed plan
                            unattended, each ticket by a different harness,
                            with a cost and a diff per delivery; the product
                            opens behind Coder's sign-in and its one account
                            signs in.
  Intelligence (you.com)    every model call of that run is in the gateway's
                            spend log, with cost and prompts, under the
                            workspace's key, and traced in Langfuse under the
                            same key, each trace naming its owner, workspace,
                            harness and ticket.

Then it deletes the workspace and checks the key is revoked and the traces
are still there.

No shell into the workspace is needed or used: everything is read through the
Coder API, the workspace's report app behind Coder's proxy, the gateway's
admin API and Langfuse's public API.

usage: e2e.py [--keep] [--name NAME] [--budget USD] [--timeout MINUTES] [--out FILE]

Env:   CODER_URL, CODER_SESSION_TOKEN, GATEWAY_URL, GATEWAY_MASTER_KEY,
       LANGFUSE_URL, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY
"""

import argparse
import base64
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TEMPLATE = "librechat-modal"
ALLOWLIST = ["kimi-k3.1-pro", "deepseek-v4-pro", "qwen3.8-max", "glm-5.3-flash"]
OFFLIST = "muse-wonder-1.0"
ROTATION = ["claude", "codex", "opencode"]  # session-deliver's default: one ticket each

# The template's own list of what a workspace key may call, so the probe below is made like a real one.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "template"))
from gateway_key import KEY_ROUTES  # noqa: E402

NEEDS = (
    "CODER_URL",
    "CODER_SESSION_TOKEN",
    "GATEWAY_URL",
    "GATEWAY_MASTER_KEY",
    "LANGFUSE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)
CODER = TOKEN = GATEWAY = MASTER = LANGFUSE = LANGFUSE_AUTH = ""
# What the forged call tags itself with: the tag a trace is found by, naming a workspace that is not the caller's.
FORGED_TAG = "user_api_key_alias:ws-someone-else"


def configure():
    """Read the deployment from the environment; say what is missing instead of a traceback."""
    global CODER, TOKEN, GATEWAY, MASTER, LANGFUSE, LANGFUSE_AUTH
    missing = [name for name in NEEDS if not os.environ.get(name)]
    if missing:
        sys.exit("not set: " + ", ".join(missing) + ". Load the deployment's environment first: see docs/checks.md.")
    CODER = os.environ["CODER_URL"].strip().rstrip("/")
    TOKEN = os.environ["CODER_SESSION_TOKEN"].strip()
    GATEWAY = os.environ["GATEWAY_URL"].strip().rstrip("/")
    MASTER = os.environ["GATEWAY_MASTER_KEY"].strip()
    LANGFUSE = os.environ["LANGFUSE_URL"].strip().rstrip("/")
    LANGFUSE_AUTH = (
        "Basic " + base64.b64encode((os.environ["LANGFUSE_PUBLIC_KEY"] + ":" + os.environ["LANGFUSE_SECRET_KEY"]).encode()).decode()
    )


results = []


def http(url, headers, body=None, method=None, timeout=60):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **headers},
        method=method or ("POST" if body is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        # Only the kind of failure: an exception's text can quote the request, its headers included.
        return 0, type(e).__name__


def coder(path, body=None, method=None, timeout=60):
    status, text = http(CODER + path, {"Coder-Session-Token": TOKEN}, body, method, timeout)
    try:
        return status, json.loads(text)
    except Exception:
        return status, text


def gateway(path, body=None, key=None, timeout=120, headers=None):
    status, text = http(GATEWAY + path, {"Authorization": "Bearer " + (key or MASTER), **(headers or {})}, body, timeout=timeout)
    try:
        return status, json.loads(text)
    except Exception:
        return status, text


def langfuse(path):
    status, text = http(LANGFUSE + path, {"Authorization": LANGFUSE_AUTH})
    try:
        return status, json.loads(text)
    except Exception:
        return status, text


def trace_rows(alias):
    """Every trace Langfuse holds for one workspace: the gateway tags each with the key it authenticated."""
    traces, page = [], 1
    while page <= 20:
        status, d = langfuse("/api/public/traces?limit=100&page=%d&tags=%s" % (page, urllib.parse.quote("user_api_key_alias:" + alias)))
        rows = d.get("data", []) if status == 200 and isinstance(d, dict) else []
        traces += rows
        if len(rows) < 100:
            break
        page += 1
    return traces


def traces_of(alias):
    traces = trace_rows(alias)
    return {
        "traces": len(traces),
        "calls": sum(len(t.get("observations") or []) for t in traces),
        "cost": sum(t.get("totalCost") or 0 for t in traces),
        "sample": (LANGFUSE + traces[0]["htmlPath"]) if traces and traces[0].get("htmlPath") else "",
    }


def check(part, name, ok, detail=""):
    results.append({"part": part, "check": name, "ok": bool(ok), "detail": detail})
    print(("  PASS  " if ok else "  FAIL  ") + name + (" — " + detail if detail else ""), flush=True)
    return bool(ok)


def section(title):
    print("\n" + title, flush=True)


def find_agent(ws):
    for res in ws["latest_build"].get("resources") or []:
        for agent in res.get("agents") or []:
            return agent
    return None


def gateway_key(alias):
    """(the gateway answered, the key or None). "No key" is only known when it answered."""
    status, d = gateway("/key/list?return_full_object=true&key_alias=" + alias)
    keys = d.get("keys") if status == 200 and isinstance(d, dict) else None
    return status == 200 and isinstance(keys, list), (keys[0] if keys else None)


def control_plane():
    section("Control plane (Railway)")
    status, d = coder("/api/v2/buildinfo")
    check("control plane", "coder-server answers", status == 200, d.get("version", "") if isinstance(d, dict) else str(d)[:80])

    status, _ = gateway("/health/liveliness")
    s2, models = gateway("/v1/models")
    ids = sorted(m["id"] for m in models.get("data", [])) if isinstance(models, dict) else []
    check("control plane", "coder-gateway answers", status == 200 and s2 == 200, str(len(ids)) + " models behind it: " + ", ".join(ids))

    status, health = langfuse("/api/public/health")
    s2, projects = langfuse("/api/public/projects")
    names = [p["name"] for p in projects.get("data", [])] if isinstance(projects, dict) else []
    check(
        "control plane",
        "the trace store (Langfuse) answers",
        status == 200 and s2 == 200 and bool(names),
        "v%s, project %s" % (health.get("version", "?") if isinstance(health, dict) else "?", ", ".join(names)),
    )

    status, templates = coder("/api/v2/templates")
    template = next((t for t in templates if t["name"] == TEMPLATE), None) if isinstance(templates, list) else None
    check(
        "control plane",
        "template " + TEMPLATE + " is published",
        template is not None,
        "active version " + template["active_version_id"][:8] if template else str(templates)[:120],
    )

    if template:
        template_versions(template)
    status, methods = http(CODER + "/api/v2/users/authmethods", {})
    try:
        methods = json.loads(methods)
    except ValueError:
        methods = {}
    doors = [name for name in ("github", "oidc") if (methods.get(name) or {}).get("enabled")]
    check(
        "control plane",
        "sign-in is by an account an operator made: no GitHub or OIDC door",
        status == 200 and (methods.get("password") or {}).get("enabled") is True and not doors,
        "password only" if status == 200 and not doors else "HTTP %s, also open: %s" % (status, ", ".join(doors) or "?"),
    )
    return template, gateway_rules()


def template_versions(template):
    """An old version of the template is an old set of walls, and a member may create a workspace
    from any version that is not archived, by naming it. (Coder's "require active version" closes
    this; it is a Premium setting.) So only the active version may be usable. `make template`
    archives the unused ones; a version a workspace still runs on cannot be archived until that
    workspace is updated or deleted, and this check fails until then, naming the workspace."""
    status, versions = coder("/api/v2/templates/%s/versions?limit=200" % template["id"])
    versions = versions if isinstance(versions, list) else []
    old = [v for v in versions if not v.get("archived") and v["id"] != template["active_version_id"]]
    status2, found = coder("/api/v2/workspaces?limit=500&q=" + urllib.parse.quote("template:" + TEMPLATE))
    held = {}
    for ws in found.get("workspaces", []) if isinstance(found, dict) else []:
        held.setdefault(ws["latest_build"]["template_version_id"], []).append(ws["owner_name"] + "/" + ws["name"])
    kept = sorted(name for v in old for name in held.get(v["id"], []))
    unused = [v["name"] for v in old if v["id"] not in held]
    if not old:
        detail = "the active version is the only one a workspace can be made from"
    else:
        detail = "%d old version(s) still usable" % len(old)
        if kept:
            detail += "; kept by %s: update or delete those workspaces, then `make template`" % ", ".join(kept)
        if unused:
            detail += "; unused and not archived: %s (`make template` archives them)" % ", ".join(unused[:6])
    check(
        "control plane",
        "only the active template version can make a workspace",
        status == 200 and status2 == 200 and bool(versions) and not old,
        detail,
    )


def gateway_rules():
    """The gateway's own rules, on a throwaway key made the way the template makes a workspace's key
    (deleted after, and it expires by itself). Returns the key's alias, to look its traces up later."""
    alias = "e2e-probe-" + time.strftime("%m%d-%H%M%S")
    probe = "sk-e2e-probe-" + secrets.token_hex(16)
    msg = [{"role": "user", "content": "Reply with: ok"}]
    try:
        made, _ = gateway(
            "/key/generate",
            {
                "key": probe,
                "key_alias": alias,
                "max_budget": 1,
                "budget_duration": "1d",
                "duration": "15m",
                "models": ["glm-5.3-flash"],
                "allowed_routes": KEY_ROUTES,
            },
        )
        s_ok, _ = gateway("/v1/chat/completions", {"model": "glm-5.3-flash", "max_tokens": 16, "messages": msg}, key=probe)
        s_off, off = gateway("/v1/chat/completions", {"model": OFFLIST, "max_tokens": 16, "messages": msg}, key=probe)
        check(
            "control plane",
            "gateway refuses a model that is not on a key's list",
            made == 200 and s_ok == 200 and s_off == 403,
            "allowed model -> " + str(s_ok) + ", " + OFFLIST + " -> " + str(s_off),
        )
        # A person inside a workspace can get at its key. It must be good for model calls and nothing else.
        doors = {
            "mint a key": gateway("/key/generate", {"key_alias": alias + "-minted"}, key=probe)[0],
            "delete a key": gateway("/key/delete", {"key_aliases": [alias + "-none"]}, key=probe)[0],
            "list keys": gateway("/spend/keys", key=probe)[0],
            "read the spend log": gateway("/spend/logs", key=probe)[0],
            "list people": gateway("/spend/users", key=probe)[0],
        }
        own, _ = gateway("/key/info", key=probe)
        check(
            "control plane",
            "a workspace key is good for model calls and its own record, not for the gateway's admin routes",
            own == 200 and all(status in (401, 403) for status in doors.values()),
            "; ".join("%s -> %s" % item for item in doors.items()) + "; its own record -> " + str(own),
        )
        # A call that asks not to be logged, asks for its prompt to be blanked, claims another user and
        # another trace, and tags itself as another workspace's. Looked up later, in forged_call().
        forged = {"trace_user_id": "someone-else", "existing_trace_id": "e2e-forged-trace", "mask_input": True}
        gateway(
            "/v1/chat/completions",
            {
                "model": "glm-5.3-flash",
                "max_tokens": 16,
                "no-log": True,
                "tags": [FORGED_TAG],
                "metadata": forged,
                "messages": [{"role": "user", "content": "Reply with: " + alias}],
            },
            key=probe,
            headers={"x-litellm-enable-message-redaction": "true"},
        )
        gateway("/key/update", {"key": probe, "max_budget": 0.0000001})
        refused, why = 0, ""
        for _ in range(12):  # spend lands in the key's record within seconds of the call
            refused, body = gateway("/v1/chat/completions", {"model": "glm-5.3-flash", "max_tokens": 16, "messages": msg}, key=probe)
            if refused != 200:
                why = body.get("error", {}).get("type", "") if isinstance(body, dict) else ""
                break
            time.sleep(5)
        check(
            "control plane",
            "gateway refuses a key that is over its budget",
            refused != 200 and "budget" in why,
            "HTTP " + str(refused) + " " + why,
        )
    finally:
        gateway("/key/delete", {"key_aliases": [alias, alias + "-minted"]})
    return alias


def provision(template, name, budget, minutes):
    section("A workspace (Modal)")
    started = time.time()
    status, ws = coder(
        "/api/v2/users/me/workspaces",
        {
            "template_id": template["id"],
            "name": name,
            "rich_parameter_values": [
                {"name": "run_mode", "value": "autonomous"},
                {"name": "budget", "value": str(budget)},
                {"name": "agent_model", "value": "kimi-k3.1-pro"},
                {"name": "plan", "value": "baseline"},
                {"name": "harnesses", "value": ",".join(ROTATION)},
            ],
        },
    )
    if not check("workspace", "workspace " + name + " accepted by Coder", status == 201, "" if status == 201 else str(ws)[:300]):
        return None, None
    agent = None
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        status, fresh = coder("/api/v2/workspaces/" + ws["id"])
        if status != 200 or not isinstance(fresh, dict) or "latest_build" not in fresh:
            time.sleep(4)  # a proxy's error page, a restart: ask again
            continue
        ws = fresh
        job = ws["latest_build"]["job"]["status"]
        agent = find_agent(ws)
        if job in ("failed", "canceled"):
            break
        if job == "succeeded" and agent and agent["status"] == "connected" and agent["lifecycle_state"] == "ready":
            break
        time.sleep(4)
    job = ws["latest_build"]["job"]
    check(
        "workspace",
        "provisioned: gateway key minted, Modal sandbox created",
        job["status"] == "succeeded",
        job.get("error") or "build " + job["status"],
    )
    ok = bool(agent and agent["status"] == "connected")
    check(
        "workspace",
        "the workspace's agent dialed out to the control plane",
        ok,
        ("connected %d s after create, agent %s" % (time.time() - started, agent.get("version", "")))
        if ok
        else "agent " + (agent["status"] if agent else "missing"),
    )
    return ws, (agent if ok else None)


def key_matches(ws, budget):
    alias = "ws-%s-%s-%s" % (ws["owner_name"], ws["name"], ws["id"][:8])
    _, key = gateway_key(alias)
    if not check("workspace", "it has its own key at the gateway", key is not None, alias):
        return alias, None
    check(
        "workspace",
        "that key carries the template's budget, allowlist, owner and route limit",
        key.get("max_budget") == float(budget)
        and key.get("budget_duration") == "1d"
        and sorted(key.get("models") or []) == sorted(ALLOWLIST)
        and key.get("user_id") == ws["owner_name"]
        and sorted(key.get("allowed_routes") or []) == sorted(KEY_ROUTES),
        "$%g per %s, owner %s, models %s, routes %s"
        % (
            key.get("max_budget") or 0,
            key.get("budget_duration"),
            key.get("user_id"),
            ",".join(key.get("models") or []),
            ",".join(key.get("allowed_routes") or []) or "any (not limited)",
        ),
    )
    return alias, key


def report_status(ws, agent):
    status, d = coder("/@%s/%s.%s/apps/report/status.json" % (ws["owner_name"], ws["name"], agent["name"]), timeout=90)
    return d if status == 200 and isinstance(d, dict) else None


def follow_run(ws, agent, minutes):
    """Wait for the unattended run, printing what changes."""
    deadline = time.time() + minutes * 60
    seen, last, st = set(), "", None
    while time.time() < deadline:
        st = report_status(ws, agent)
        if st:
            for d in st.get("deliveries", []):
                tag = d["ticket"] + d["harness"] + d["verdict"] + str(d["ts"])
                if tag not in seen:
                    seen.add(tag)
                    print(
                        "        delivery: %s %s by %s on %s, %d round(s), %d s"
                        % (d["ticket"], d["verdict"], d["harness"], d["model"], d["rounds"], d["seconds"]),
                        flush=True,
                    )
            line = "product %s, plan %s, unattended run %s" % (st.get("product") or "starting", st.get("verdict"), st.get("autopilot"))
            if line != last:
                print("        " + line, flush=True)
                last = line
            if st.get("autopilot") == "done":
                break
        time.sleep(15)
    return st


def workspace_results(st):
    if not check(
        "workspace",
        "the unattended run finished",
        bool(st) and st.get("autopilot") == "done",
        "" if st else "report app not reachable through Coder's proxy",
    ):
        return
    checks = (st.get("checks") or {}).get("checks") or []
    failing = [c["check"] + ": " + c["detail"] for c in checks if not c["ok"]]
    check(
        "workspace",
        "live checks: product, gateway key, allowlist, boundary, no provider route, no key in any env",
        len(checks) == 6 and not failing,
        "%d/%d pass" % (len(checks) - len(failing), len(checks)) + ("; " + " | ".join(failing) if failing else ""),
    )
    plan = st.get("plan") or []
    check(
        "workspace",
        "plan verdict PASS: every ticket's acceptance check passes on the tree",
        st.get("verdict") == "PASS",
        ", ".join(t["id"] + ("=PASS" if t["done"] else "=open") for t in plan),
    )
    attempts = st.get("deliveries", [])
    passed = [d for d in attempts if d["verdict"] == "PASS"]
    failed = [d for d in attempts if d["verdict"] != "PASS"]
    # Harness independence is the claim, so a ticket rescued by the fallback
    # harness does not count: every harness in the rotation must deliver.
    check(
        "workspace",
        "each harness in the rotation delivered its ticket unattended (%s)" % ", ".join(ROTATION),
        {d["harness"] for d in passed} >= set(ROTATION) and not failed,
        "; ".join(
            "%s %s by %s (%d round%s)" % (d["ticket"], d["verdict"], d["harness"], d["rounds"], "" if d["rounds"] == 1 else "s")
            for d in attempts
        ),
    )
    check(
        "workspace",
        "the egress boundary denied and logged off-list hosts",
        st.get("egress_denied", 0) >= 2,
        "%d denied, %d allowed" % (st.get("egress_denied", 0), st.get("egress_allowed", 0)),
    )
    check(
        "workspace",
        "the agents' work is in the checkout for review",
        len(st.get("uncommitted") or []) >= 3,
        ", ".join(st.get("uncommitted") or [])[:160],
    )


def product_and_report(ws, agent, st):
    """What a person gets when they click: the product behind Coder's proxy, the icons, each delivery's record."""
    base = "/@%s/%s.%s/apps" % (ws["owner_name"], ws["name"], agent["name"])
    status, page = coder(base + "/librechat/")
    served = status == 200 and isinstance(page, str) and ('base href="' + base + '/librechat/"') in page
    check(
        "workspace",
        "the product opens behind Coder's sign-in, under the workspace's own path",
        served,
        "HTTP %s, %s" % (status, "pages are based at " + base + "/librechat/" if served else "no base path in the page"),
    )
    login = (st or {}).get("product_login") or {}
    s1, auth = http(
        CODER + base + "/librechat/api/auth/login",
        {"Coder-Session-Token": TOKEN},
        {"email": login.get("email"), "password": login.get("password")},
    )
    try:
        token = json.loads(auth).get("token")
    except Exception:
        token = None
    s2, eps = http(CODER + base + "/librechat/api/endpoints", {"Coder-Session-Token": TOKEN, "Authorization": "Bearer " + str(token)})
    check(
        "workspace",
        "the product's one account signs in, and its models come through the gateway",
        s1 == 200 and bool(token) and s2 == 200 and "Router" in eps,
        "sign-in %s as %s, endpoints %s" % (s1, login.get("email"), s2),
    )
    icons = {}
    for a in agent.get("apps") or []:
        url = a.get("icon") or ""
        try:
            req = urllib.request.Request(url if url.startswith("http") else CODER + url, headers={"User-Agent": "demo-e2e"})
            with urllib.request.urlopen(req, timeout=30) as r:
                icons[a["display_name"]] = r.status == 200 and r.headers.get("Content-Type", "").startswith("image/")
        except Exception:
            icons[a["display_name"]] = False
    check(
        "workspace",
        "every button has an icon that loads, the six harnesses' included",
        len(icons) >= 10 and all(icons.values()),
        "%d of %d load%s"
        % (
            sum(icons.values()),
            len(icons),
            "; broken: " + ", ".join(k for k, v in icons.items() if not v) if not all(icons.values()) else "",
        ),
    )
    # OpenHands reads its model from a saved profile; the workspace saves one that points at its own proxy
    s3, wired = coder(base + "/report/logs/openhands-profile")
    wired = wired if isinstance(wired, str) else json.dumps(wired)
    check(
        "workspace",
        "OpenHands is pointed at the workspace's gateway key, with nothing to type",
        s3 == 200 and "saved" in wired and "activated" in wired and '"llm_applied":true' in wired.replace(" ", ""),
        "profile 'gateway' saved and active" if "activated" in wired else "HTTP %s: %s" % (s3, wired.strip()[-160:]),
    )
    rows = (st or {}).get("deliveries") or []
    diffs = [coder(base + "/report/deliveries/%s/%s/diff.patch" % (d["ticket"], d["harness"]))[0] for d in rows]
    check(
        "workspace",
        "each delivery has its cost and its diff on the report",
        bool(rows) and all(d.get("cost") is not None for d in rows) and all(x == 200 for x in diffs),
        "; ".join("%s by %s: $%s, %d file(s)" % (d["ticket"], d["harness"], d.get("cost"), len(d.get("files") or [])) for d in rows),
    )


def forged_call(probe):
    """The probe's call that asked not to be logged, to have its prompt blanked,
    and claimed to be someone else's. Its prompt names the probe, so a trace
    whose prompt does not is a blanked one."""
    rows = []
    for _ in range(12):  # traces are ingested asynchronously
        rows = trace_rows(probe)
        readable = [t for t in rows if probe in json.dumps(t.get("input") or "")]
        if readable:
            t = readable[0]
            foreign = [tag for tag in t.get("tags") or [] if tag == FORGED_TAG]
            honest = t.get("userId") != "someone-else" and t.get("id") != "e2e-forged-trace" and not foreign
            return honest, "traced as %s, user %s, its prompt readable, %s" % (
                t.get("id", "?")[:12],
                t.get("userId") or "none (the probe key has no owner)",
                "tagged as another workspace's" if foreign else "no tag of the caller's",
            )
        time.sleep(5)
    if rows:
        return False, "%d trace(s) under %s, none with the forged call's prompt readable" % (len(rows), probe)
    return False, "no trace of it under " + probe


def intelligence(alias, st, owner, probe=None):
    section("Intelligence (you.com router, through the gateway)")
    time.sleep(20)  # the gateway writes spend in batches
    if probe:
        ok, detail = forged_call(probe)
        check("intelligence", "a caller cannot keep a call out of the trace store, or sign it as someone else", ok, detail)
    _, key = gateway_key(alias)
    if not check("intelligence", "the workspace's key is at the gateway", key is not None, alias):
        return
    status, rows = gateway("/spend/logs?api_key=" + key["token"])
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    ok_rows = [r for r in rows if (r.get("spend") or 0) > 0]
    check(
        "intelligence",
        "every model call of the run is in the gateway's spend log",
        len(ok_rows) >= 3,
        "%d calls logged, %d with cost" % (len(rows), len(ok_rows)),
    )
    spend = float(key.get("spend") or 0)
    check(
        "intelligence",
        "spend is metered against the workspace's daily budget",
        0 < spend < (key.get("max_budget") or 0),
        "$%.4f of $%g" % (spend, key.get("max_budget") or 0),
    )
    shapes = sorted({r.get("call_type") for r in ok_rows})
    check("intelligence", "one gateway, the API shape each harness speaks", len(shapes) >= 2, ", ".join(map(str, shapes)))
    models = sorted({str(r.get("model", "")).split("/")[-1] for r in ok_rows})
    check(
        "intelligence",
        "open-weight models from the template's allowlist",
        bool(models) and set(models) <= set(ALLOWLIST),
        ", ".join(models),
    )
    kept = sum(1 for r in ok_rows if r.get("messages") or r.get("proxy_server_request"))
    check("intelligence", "prompts are kept with the spend log", kept >= 1, "%d of %d rows carry the request" % (kept, len(ok_rows)))
    seen = (st or {}).get("spend") or {}
    check(
        "intelligence",
        "the workspace page shows the gateway's number, not its own tally",
        bool(seen.get("ok")),
        "workspace reported $%.4f; gateway now says $%.4f" % (seen.get("spend", 0), spend),
    )
    traced = traces_of(alias)
    for _ in range(12):  # traces are ingested asynchronously
        if traced["calls"] >= len(ok_rows):
            break
        time.sleep(5)
        traced = traces_of(alias)
    check(
        "intelligence",
        "every model call of the run is traced in Langfuse under the workspace's key",
        len(ok_rows) > 0 and traced["calls"] >= len(ok_rows) and traced["cost"] > 0,
        "%d calls in %d traces, $%.4f%s"
        % (traced["calls"], traced["traces"], traced["cost"], "; e.g. " + traced["sample"] if traced["sample"] else ""),
    )
    rows = trace_rows(alias)
    missing = []
    for d in (st or {}).get("deliveries") or []:
        want = {"harness:" + d["harness"], "ticket:" + d["ticket"].lower()}
        hit = [t for t in rows if want <= set(t.get("tags") or [])]
        if not hit or any(t.get("sessionId") != alias or t.get("userId") != owner for t in hit):
            missing.append(d["ticket"] + "/" + d["harness"])
    names = sorted({t.get("name") for t in rows if t.get("name") in ROTATION})
    check(
        "intelligence",
        "each trace names its owner, workspace, harness and ticket: one trace per delivery",
        bool(rows) and not missing and names == sorted(ROTATION),
        "traces named %s; user %s; session %s%s"
        % (
            ", ".join(names),
            ", ".join(sorted({t.get("userId") for t in rows if t.get("userId")})),
            alias,
            "; not found for " + ", ".join(missing) if missing else "",
        ),
    )
    return traced


def teardown(ws, alias, minutes, traced=None):
    section("Teardown")
    status, _ = coder("/api/v2/workspaces/" + ws["id"] + "/builds", {"transition": "delete"})
    gone = False
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        s, d = coder("/api/v2/workspaces/" + ws["id"])
        if s in (404, 410) or (isinstance(d, dict) and d.get("latest_build", {}).get("status") == "deleted"):
            gone = True
            break
        if isinstance(d, dict) and d.get("latest_build", {}).get("job", {}).get("status") == "failed":
            break
        time.sleep(5)
    check("teardown", "workspace deleted (the sandbox is terminated by the destroy step)", gone)
    answered, key = gateway_key(alias)
    check(
        "teardown",
        "the workspace's gateway key is revoked",
        answered and key is None,
        alias if answered else "the gateway did not answer, so this is not known",
    )
    kept = traces_of(alias)
    check(
        "teardown",
        "the run's traces outlive the workspace",
        kept["calls"] > 0 and kept["calls"] >= (traced or {}).get("calls", 1),
        "%d calls still in Langfuse" % kept["calls"],
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep", action="store_true", help="leave the workspace running afterwards")
    ap.add_argument("--name", default="e2e-" + time.strftime("%m%d-%H%M"))
    ap.add_argument("--budget", type=float, default=5)
    ap.add_argument("--timeout", type=int, default=30, help="minutes to wait for the unattended run")
    ap.add_argument("--out", help="write the full record to this JSON file")
    args = ap.parse_args()
    configure()
    started = time.time()
    print("End-to-end check: %s  +  %s  +  %s" % (CODER, GATEWAY, LANGFUSE))

    template, probe = control_plane()
    ws = agent = alias = st = traced = None
    try:
        if template:
            ws, agent = provision(template, args.name, args.budget, 10)
        if ws:
            alias, _ = key_matches(ws, args.budget)
        if ws and agent:
            st = follow_run(ws, agent, args.timeout)
            workspace_results(st)
            product_and_report(ws, agent, st)
            traced = intelligence(alias, st, ws["owner_name"], probe)
    except Exception as e:
        # An answer in a shape nobody expected. It is a failure of the run, and the workspace still has to go.
        check("run", "the check ran to its end", False, type(e).__name__)
    if ws and not args.keep:
        teardown(ws, alias, 10, traced)
    elif ws:
        print("\nKept: %s/@%s/%s" % (CODER, ws["owner_name"], ws["name"]))

    failed = [r for r in results if not r["ok"]]
    print(
        "\n%s: %d of %d checks passed in %d s"
        % ("PASS" if not failed else "FAIL", len(results) - len(failed), len(results), time.time() - started)
    )
    if args.out:
        if st and (st.get("product_login") or {}).get("password"):
            # the product's throwaway account died with the workspace; its password still has no place in a record
            st["product_login"]["password"] = "(not recorded)"
        json.dump(
            {
                "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "coder": CODER,
                "gateway": GATEWAY,
                "langfuse": LANGFUSE,
                "workspace": args.name,
                "traces": traced,
                "checks": results,
                "workspace_status": st,
            },
            open(args.out, "w"),
            indent=1,
        )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
