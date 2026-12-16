#!/usr/bin/env python3
"""Write the local environment file from the Railway project.

The project's service variables are the source of truth for every key and
login of a deployment. The checks and the operator scripts here read a local
file of KEY=VALUE lines; this builds that file from the project, so a lost
laptop or a new checkout costs one command, not a round of resetting keys.

It reads the public domains and the variables of the `coder`, `gateway` and
`langfuse-web` services and writes:

  CODER_URL  GATEWAY_URL  GATEWAY_MASTER_KEY
  LANGFUSE_URL  LANGFUSE_PUBLIC_KEY  LANGFUSE_SECRET_KEY

With --coder-token it also signs in to Coder as an owner and stores an API
token as CODER_SESSION_TOKEN (valid 30 days, or as long as the deployment
allows if that is less), then ends the password session.
The login comes from the environment or the file itself: CODER_OWNER_EMAIL and
CODER_OWNER_PASSWORD. Without it the rest is still written, and the script
says what is missing.

What the project cannot give back, because it never held it: RAILWAY_TOKEN,
the Modal token, and the owner's login. Lines already in the file that this
does not manage are kept. A value the shell would read differently (a space,
$, &, #, a quote) is written in single quotes, so the file means the same to
this script and to a shell that sources it. The file is written with mode
600. Nothing is printed but the names of the keys written.

usage: demo_env.py [--out work/demo.env] [--coder-token]

Env:   RAILWAY_TOKEN (a project token), or the same line in the file
"""

import argparse
import datetime
import json
import os
import shlex
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import railway_api  # noqa: E402

TOKEN_DAYS = 30


def read_env(path: str) -> dict[str, str]:
    """KEY=VALUE lines of a file, in order. Comments and blanks are dropped."""
    values: dict[str, str] = {}
    if not os.path.exists(path):
        return values
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = unquote(value.strip())
    return values


def unquote(value: str) -> str:
    """A value as a shell would read it, when it is one quoted word; else as written."""
    if value[:1] not in ("'", '"'):
        return value
    try:
        words = shlex.split(value)
    except ValueError:
        return value
    return words[0] if len(words) == 1 else value


def write_env(path: str, values: dict[str, str]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    body = "# Local copy of a deployment's keys and logins. Never commit this file.\n"
    body += "# Rebuild it from the Railway project with scripts/demo_env.py.\n"
    body += "".join(f"{key}={shlex.quote(value)}\n" for key, value in values.items())
    # Written beside the file and moved over it: a run that is interrupted leaves the old file
    # whole, and the keys are never in a file that others can read, not even for a moment.
    scratch = f"{path}.{os.getpid()}.tmp"
    fd = os.open(scratch, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(body)
        os.replace(scratch, path)
    except BaseException:
        if os.path.exists(scratch):
            os.unlink(scratch)
        raise


def post(url: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Coder-Session-Token"] = token
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode()
            return r.status, json.loads(text) if text else {}
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(text)
        except ValueError:
            return e.code, {"message": text[:200]}


def get(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={"Coder-Session-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except (urllib.error.HTTPError, ValueError):
        return {}


def coder_token(coder_url: str, email: str, password: str) -> str:
    """Sign in with a password once and come back with an API token."""
    status, out = post(coder_url + "/api/v2/users/login", {"email": email, "password": password})
    if status != 201:
        raise SystemExit(f"coder: sign-in as {email} failed: HTTP {status} {out.get('message', '')}")
    session = out["session_token"]
    # A deployment caps how long a token may live (CODER_MAX_TOKEN_LIFETIME).
    allowed_ns = get(coder_url + "/api/v2/users/me/keys/tokens/tokenconfig", session).get("max_token_lifetime")
    lifetime_ns = TOKEN_DAYS * 24 * 3600 * 1_000_000_000
    if allowed_ns:
        lifetime_ns = min(lifetime_ns, int(allowed_ns))
    name = "ops-" + datetime.datetime.now(datetime.UTC).strftime("%Y%m%d-%H%M%S")
    status, out = post(coder_url + "/api/v2/users/me/keys/tokens", {"token_name": name, "lifetime": lifetime_ns}, session)
    post(coder_url + "/api/v2/users/logout", {}, session)
    if status != 201:
        raise SystemExit(f"coder: creating an API token failed: HTTP {status} {out.get('message', '')} {out.get('detail', '')}")
    print(f"coder: API token {name}, valid {lifetime_ns / 86400e9:.0f} days")
    return out["key"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="work/demo.env", help="the file to write (default: work/demo.env)")
    ap.add_argument("--coder-token", action="store_true", help="also sign in to Coder and store an API token")
    args = ap.parse_args()

    values = read_env(args.out)
    if not os.environ.get("RAILWAY_TOKEN") and values.get("RAILWAY_TOKEN"):
        os.environ["RAILWAY_TOKEN"] = values["RAILWAY_TOKEN"]

    _, rows = railway_api.services()
    domain = {r["name"]: (r["domains"] or [None])[0] for r in rows}
    for name in ("coder", "gateway", "langfuse-web"):
        if not domain.get(name):
            raise SystemExit(f"railway: the service {name!r} has no public domain yet")
    gateway = railway_api.variables("gateway")
    langfuse = railway_api.variables("langfuse-web")

    written = {
        "CODER_URL": "https://" + domain["coder"],
        "GATEWAY_URL": "https://" + domain["gateway"],
        "GATEWAY_MASTER_KEY": gateway["LITELLM_MASTER_KEY"],
        "LANGFUSE_URL": "https://" + domain["langfuse-web"],
        "LANGFUSE_PUBLIC_KEY": langfuse["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"],
        "LANGFUSE_SECRET_KEY": langfuse["LANGFUSE_INIT_PROJECT_SECRET_KEY"],
    }
    # Written before the sign-in, so a wrong password does not cost the rest.
    values.update(written)
    write_env(args.out, values)
    print(f"wrote {args.out}: " + " ".join(written))

    if args.coder_token:
        email = os.environ.get("CODER_OWNER_EMAIL") or values.get("CODER_OWNER_EMAIL")
        password = os.environ.get("CODER_OWNER_PASSWORD") or values.get("CODER_OWNER_PASSWORD")
        if not (email and password):
            raise SystemExit(
                "no Coder token: put an owner's CODER_OWNER_EMAIL and CODER_OWNER_PASSWORD in "
                f"{args.out} (or the environment) and run this again. If the login is lost, see docs/deploy.md."
            )
        values["CODER_SESSION_TOKEN"] = coder_token(written["CODER_URL"], email, password)
        write_env(args.out, values)
        print(f"wrote {args.out}: CODER_SESSION_TOKEN")


if __name__ == "__main__":
    main()
