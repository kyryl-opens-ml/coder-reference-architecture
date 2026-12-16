#!/usr/bin/env python3
"""The gate on a hosted demo: who gets in, and how much each person may use.

Sign-up is closed on the demo. A person asks for access; an operator runs one
command here and sends them what it prints. Each person is a Coder member (they
can create and run only their own workspaces) with two limits of their own,
held at the AI gateway and enforced by the template on every workspace start:

  a daily cap    model spend across all of their workspaces, in USD per day
  workspaces     how many workspaces they may have at once

  access.py invite EMAIL [--username NAME] [--cap USD] [--workspaces N] [--alias-email]
        create the member and print the invitation, the password included.
        It is shown once and stored nowhere. With --alias-email the account
        is made under <username>@users.invalid, so the person's own address
        is in no log of the deployment (Coder writes addresses to its log).
  access.py list
        every person: status, last seen, workspaces, spend today against the cap
  access.py limit USERNAME [--cap USD] [--workspaces N]
        change a person's limits
  access.py revoke USERNAME
        suspend the account, set their budget and workspace limit to zero,
        revoke their gateway keys and delete their workspaces (which ends the
        sandboxes). Every step is tried; if one fails the command says which
        and exits 1, and running it again is safe. Their traces and spend stay.

Env:   CODER_URL, CODER_SESSION_TOKEN (an owner's API token),
       GATEWAY_URL, GATEWAY_MASTER_KEY
"""

import argparse
import json
import os
import re
import secrets
import string
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_CAP = 5.0
DEFAULT_WORKSPACES = 2
OPERATOR = "operator"  # the mark the template reads: this person's cap was set here, keep it
TRY_IT = os.environ.get("DEMO_GUIDE_URL", "https://github.com/kyryl-opens-ml/coder-reference-architecture/blob/main/docs/try-it.md")
NEEDS = ("CODER_URL", "CODER_SESSION_TOKEN", "GATEWAY_URL", "GATEWAY_MASTER_KEY")


def env(name: str) -> str:
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise SystemExit(f"{name} is not set (see the Env section of --help)")
    if name.endswith("_URL"):
        host = urllib.parse.urlsplit(value).hostname or ""
        if not value.startswith("https://") and host not in ("localhost", "127.0.0.1", "::1"):
            # Over plain http the keys travel in the clear, and a redirect to https turns a POST into a GET.
            raise SystemExit(f"{name} must be an https:// address")
        return value.rstrip("/")
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirected POST would be sent again as a GET and answered 200: report the redirect instead."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def http(url: str, headers: dict, body: dict | None = None, method: str | None = None) -> tuple[int, dict | list]:
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", **headers},
            method=method or ("POST" if body is not None else "GET"),
        )
        with _opener.open(req, timeout=60) as r:
            text = r.read().decode("utf-8", "replace")
            status = r.status
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        status = e.code
    except Exception as e:
        # Only the kind of failure: an exception's text can quote the request, its headers included.
        raise SystemExit(f"could not reach {urllib.parse.urlsplit(url).hostname}: {type(e).__name__}") from None
    try:
        return status, json.loads(text) if text else {}
    except ValueError:
        return status, {"message": text[:300]}


def coder(path: str, body: dict | None = None, method: str | None = None) -> tuple[int, dict | list]:
    return http(env("CODER_URL") + "/api/v2" + path, {"Coder-Session-Token": env("CODER_SESSION_TOKEN")}, body, method)


def gateway(path: str, body: dict | None = None) -> tuple[int, dict | list]:
    return http(env("GATEWAY_URL") + path, {"Authorization": "Bearer " + env("GATEWAY_MASTER_KEY")}, body)


# A gateway's refusal quotes the key it was given, shortened, and that key's hash.
_KEYISH = re.compile(r"sk-[A-Za-z0-9._-]+|\b[0-9a-f]{32,}\b")


def why(out: dict | list) -> str:
    """What a failed answer says, with the field-by-field reasons Coder gives
    and nothing of a key."""
    return _KEYISH.sub("(removed)", _why(out))


def _why(out: dict | list) -> str:
    if not isinstance(out, dict):
        return str(out)[:300]
    error = out.get("error")
    parts = [str(out.get("message") or (error.get("message") if isinstance(error, dict) else error) or out.get("detail") or out)]
    if out.get("message") and out.get("detail"):
        parts.append(str(out["detail"]))
    parts += ["%s: %s" % (v.get("field"), v.get("detail")) for v in out.get("validations") or [] if isinstance(v, dict)]
    return "; ".join(parts)[:400]


def must(what: str, status: int, out: dict | list, ok: tuple[int, ...] = (200,)) -> None:
    if status not in ok:
        raise SystemExit(f"{what} failed: HTTP {status} {why(out)}")


def username_from_email(email: str) -> str:
    """A Coder username from an email's local part: lower-case letters, digits
    and single hyphens, at most 32 characters."""
    name = re.sub(r"[^a-z0-9]+", "-", email.split("@")[0].lower()).strip("-")[:32].strip("-")
    if not name:
        raise SystemExit(f"cannot make a username from {email!r}; pass --username")
    return name


def new_password() -> str:
    """Twenty random characters with at least one of each kind Coder asks for."""
    alphabet = string.ascii_letters + string.digits
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(20))
        if any(c.islower() for c in password) and any(c.isupper() for c in password) and any(c.isdigit() for c in password):
            return password


def invitation(coder_url: str, email: str, username: str, password: str, cap: float, workspaces: int) -> str:
    return "\n".join(
        [
            "You have a login for the Coder reference architecture demo.",
            "",
            f"  Open      {coder_url}",
            f"  Email     {email}",
            f"  Password  {password}",
            "",
            f"Your user name there is {username}. Change the password after your first sign-in (your avatar, Account, Security).",
            f"You can have {workspaces} workspace{'' if workspaces == 1 else 's'} at a time and ${cap:g} of model spend a day.",
            "A workspace stops itself twenty minutes after you last used it.",
            "",
            f"A ten-minute walk through it: {TRY_IT}",
        ]
    )


def person_at_gateway(username: str) -> dict | None:
    """The gateway's record of a person and their keys; None if it has never seen them."""
    status, info = gateway("/user/info?user_id=" + urllib.parse.quote(username))
    if status == 404:
        return None
    must("gateway: reading the person", status, info)
    return info if isinstance(info, dict) else {}


def set_limits(username: str, cap: float | None, workspaces: int | None) -> dict:
    """Write a person's limits at the gateway; a limit that is None is left as
    it is. A cap written here carries the operator mark, which tells the
    template to keep it instead of resetting it to its own default. A person
    whose workspace limit alone is set stays on the template's cap."""
    info = person_at_gateway(username)
    if info is None:
        metadata: dict = {}
        body: dict = {"user_id": username, "budget_duration": "1d", "auto_create_key": False, "metadata": metadata}
        if cap is not None:
            body["max_budget"] = cap
            metadata["cap_source"] = OPERATOR
        if workspaces is not None:
            metadata["max_workspaces"] = workspaces
        status, out = gateway("/user/new", body)
        must("gateway: creating the person", status, out)
        return {"cap": cap, "workspaces": workspaces, "cap_source": metadata.get("cap_source")}
    current = info.get("user_info") or {}
    metadata = dict(current.get("metadata") or {})
    body = {"user_id": username, "metadata": metadata}
    if cap is not None:
        body["max_budget"] = cap
        metadata["cap_source"] = OPERATOR
    if workspaces is not None:
        metadata["max_workspaces"] = workspaces
    status, out = gateway("/user/update", body)
    must("gateway: updating the person", status, out)
    return {
        "cap": cap if cap is not None else current.get("max_budget"),
        "workspaces": metadata.get("max_workspaces"),
        "cap_source": metadata.get("cap_source"),
    }


def describe(limits: dict) -> str:
    cap = "the template's cap" if limits["cap"] is None else "$%g a day" % limits["cap"]
    if limits["cap"] is not None and limits.get("cap_source") != OPERATOR:
        cap += " (the template's)"
    workspaces = "the deployment's workspace limit" if limits["workspaces"] is None else "%d workspace(s)" % limits["workspaces"]
    return f"{cap}, {workspaces}"


def find_user(username: str) -> dict:
    if username == "me":
        raise SystemExit("name the person: 'me' is whoever holds the token")
    status, out = coder("/users/" + urllib.parse.quote(username, safe=""))
    must(f"coder: looking up {username}", status, out)
    return out


def pages(path: str, key: str) -> list[dict]:
    """Every row of one of Coder's paged lists."""
    rows: list[dict] = []
    while True:
        status, out = coder(path + ("&" if "?" in path else "?") + "limit=100&offset=%d" % len(rows))
        must("coder: listing " + key, status, out)
        got = out.get(key) or []
        rows += got
        if not got or len(rows) >= (out.get("count") or 0):
            return rows


def cmd_invite(args: argparse.Namespace) -> None:
    username = args.username or username_from_email(args.email)
    email = f"{username}@users.invalid" if args.alias_email else args.email
    cap = DEFAULT_CAP if args.cap is None else args.cap
    workspaces = DEFAULT_WORKSPACES if args.workspaces is None else args.workspaces
    # Everything that can refuse, before anything is made: an account without its limits would run on the template's.
    for name in NEEDS:
        env(name)
    person_at_gateway(username)  # proves the gateway answers this key
    status, out = coder("/users/" + urllib.parse.quote(username, safe=""))
    if status == 200:
        raise SystemExit(f"{username} exists already. Change their limits with `limit`, or pick another name with --username.")
    must(f"coder: checking that {username} is free", status, out, ok=(404,))
    status, orgs = coder("/organizations")
    must("coder: reading organizations", status, orgs)
    default = next((o for o in orgs if o.get("is_default")), orgs[0])
    password = new_password()
    status, created = coder(
        "/users",
        {"email": email, "username": username, "password": password, "login_type": "password", "organization_ids": [default["id"]]},
    )
    must(f"coder: creating {username}", status, created, ok=(201,))
    try:
        limits = set_limits(username, cap, workspaces)
    except SystemExit as stop:
        # Without its limits the account must not stay: take it back, so the command can be run again.
        status, out = coder("/users/" + created["id"], method="DELETE")
        undone = "and was removed again" if status in (200, 204) else f"and could NOT be removed (HTTP {status}): suspend it in Coder"
        raise SystemExit(f"{stop}\nThe account {username} was made {undone}. Nothing was printed to send.") from None
    print(invitation(env("CODER_URL"), email, username, password, limits["cap"], limits["workspaces"]))


def cmd_list(_: argparse.Namespace) -> None:
    users = pages("/users", "users")
    count: dict[str, int] = {}
    for w in pages("/workspaces", "workspaces"):
        count[w["owner_name"]] = count.get(w["owner_name"], 0) + 1
    print("%-16s %-10s %-7s %-11s %-10s %s" % ("person", "status", "role", "workspaces", "last seen", "spend today"))
    for user in sorted(users, key=lambda u: u["username"]):
        name = user["username"]
        status, info = gateway("/user/info?user_id=" + urllib.parse.quote(name))
        at_gateway = (info.get("user_info") or {}) if status == 200 and isinstance(info, dict) else {}
        metadata = at_gateway.get("metadata") or {}
        limit = metadata.get("max_workspaces")
        cap = at_gateway.get("max_budget")
        if status == 404:
            spend = "-"  # never started a workspace
        elif status != 200:
            spend = "gateway: HTTP %d" % status
        elif cap is None:
            spend = "$%.2f, no cap" % (at_gateway.get("spend") or 0)
        else:
            spend = "$%.2f of $%g%s" % (
                at_gateway.get("spend") or 0,
                cap,
                "" if metadata.get("cap_source") == OPERATOR else " (template default)",
            )
        role = "owner" if any(r["name"] == "owner" for r in user.get("roles", [])) else "member"
        seen = (user.get("last_seen_at") or "")[:10]
        print(
            "%-16s %-10s %-7s %-11s %-10s %s"
            % (
                name,
                user["status"],
                role,
                "%d of %s" % (count.get(name, 0), limit) if limit is not None else str(count.get(name, 0)),
                seen if seen > "0002" else "never",
                spend,
            )
        )


def cmd_limit(args: argparse.Namespace) -> None:
    if args.cap is None and args.workspaces is None:
        raise SystemExit("nothing to change: pass --cap and/or --workspaces")
    username = find_user(args.username)["username"]  # the name as Coder has it, which is the gateway's name too
    print(f"{username}: {describe(set_limits(username, args.cap, args.workspaces))}")


def cmd_revoke(args: argparse.Namespace) -> None:
    user = find_user(args.username)
    username = user["username"]
    if any(r["name"] == "owner" for r in user.get("roles", [])):
        raise SystemExit(f"{username} is an owner; this command is for invited members")
    failed: list[str] = []

    def reach(call, *args, **kwargs) -> tuple[int, dict | list]:
        """A call that cannot end the revoke: a service that does not answer
        is one failed step, and the steps after it are still tried."""
        try:
            return call(*args, **kwargs)
        except SystemExit as stop:
            return 0, {"message": str(stop)}

    def step(what: str, status: int, out: dict | list, ok: tuple[int, ...] = (200,)) -> bool:
        if status not in ok:
            failed.append(f"{what}: " + (f"HTTP {status} " if status else "") + why(out))
        return status in ok

    done: list[str] = []  # what is true now, for the line printed at the end

    # 1. The account: no sign-in and no new workspace from now on.
    suspended = user.get("status") == "suspended"
    if not suspended:
        status, out = reach(coder, "/users/%s/status/suspend" % user["id"], method="PUT")
        suspended = step("coder: suspending the account", status, out)
    if suspended:
        done.append("account suspended")

    # 2. The gateway: no budget and no workspace, whatever key turns up later; then the keys themselves.
    revoked = 0
    status, info = reach(gateway, "/user/info?user_id=" + urllib.parse.quote(username))
    if status == 404:
        done.append("nothing held at the gateway")  # never started a workspace
    elif step("gateway: reading the person", status, info):
        metadata = {**((info.get("user_info") or {}).get("metadata") or {}), "cap_source": OPERATOR, "max_workspaces": 0}
        status, out = reach(gateway, "/user/update", {"user_id": username, "max_budget": 0, "metadata": metadata})
        if step("gateway: setting the budget and the workspace limit to zero", status, out):
            done.append("budget and workspace limit zero")
        keys = info.get("keys") or []
        named = [k["key_alias"] for k in keys if k.get("key_alias")]
        unnamed = [k["token"] for k in keys if not k.get("key_alias") and k.get("token")]
        for what, field, ids in (("by name", "key_aliases", named), ("unnamed", "keys", unnamed)):
            if ids:
                status, out = reach(gateway, "/key/delete", {field: ids})
                if step(f"gateway: revoking keys ({what})", status, out, ok=(200, 404)):  # 404: gone in the meantime
                    revoked += len(ids)
        done.append(f"{revoked} of {len(named) + len(unnamed)} key(s) revoked")

    # 3. Their workspaces, which ends the sandboxes.
    deleting = 0
    try:
        theirs: list[dict] | None = pages("/workspaces?q=" + urllib.parse.quote("owner:" + username), "workspaces")
    except SystemExit as stop:
        failed.append(str(stop))
        theirs = None
    if theirs is not None:
        for w in theirs:
            build = w.get("latest_build") or {}
            if build.get("transition") == "delete" and build.get("status") in ("pending", "running", "deleting"):
                deleting += 1  # on its way out already
                continue
            status, out = reach(coder, "/workspaces/%s/builds" % w["id"], {"transition": "delete"})
            if status == 409 and build.get("id"):
                # A build is in flight (a start, most likely). Cancel it and ask once more.
                reach(coder, "/workspacebuilds/%s/cancel" % build["id"], method="PATCH")
                time.sleep(5)
                status, out = reach(coder, "/workspaces/%s/builds" % w["id"], {"transition": "delete"})
            if step(f"coder: deleting workspace {w['name']}", status, out, ok=(201,)):
                deleting += 1
        done.append(f"{deleting} of {len(theirs)} workspace(s) being deleted")

    print(f"{username}: " + (", ".join(done) or "nothing was done"))
    if failed:
        print("NOT FINISHED. These steps failed:\n  " + "\n  ".join(failed), file=sys.stderr)
        raise SystemExit("Run the command again; every step is safe to repeat.")
    print("To let them back in: activate the account in Coder (Users), then `access.py limit` with a cap and a workspace count.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("invite", help="create a member and print the invitation")
    p.add_argument("email")
    p.add_argument("--username", help="default: made from the email")
    p.add_argument("--cap", type=float, help=f"USD of model spend a day (default {DEFAULT_CAP:g})")
    p.add_argument("--workspaces", type=int, help=f"workspaces at a time (default {DEFAULT_WORKSPACES})")
    p.add_argument("--alias-email", action="store_true", help="make the account under <username>@users.invalid, not the person's address")
    p.set_defaults(run=cmd_invite)
    p = sub.add_parser("list", help="every person and what they have used")
    p.set_defaults(run=cmd_list)
    p = sub.add_parser("limit", help="change a person's limits")
    p.add_argument("username")
    p.add_argument("--cap", type=float)
    p.add_argument("--workspaces", type=int)
    p.set_defaults(run=cmd_limit)
    p = sub.add_parser("revoke", help="end a person's access")
    p.add_argument("username")
    p.set_defaults(run=cmd_revoke)
    args = ap.parse_args()
    args.run(args)


if __name__ == "__main__":
    sys.exit(main())
