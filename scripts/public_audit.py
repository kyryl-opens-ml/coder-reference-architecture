#!/usr/bin/env python3
"""Before a Railway project is made public: can a viewer read anything secret?

Railway shows a public project read-only, to anyone with the link. Variables
stay private. Railway's documentation says services and deployment logs are
public, so this treats everything that is not a variable as readable, and
searches all of it for every secret the project holds:

  settings    each service's start command, image, health check path, domains
  build logs  and deploy logs of each service's last five deployments
  the stream  the environment's log stream, back --days days, each line with
              the structured fields a program attached to it
  HTTP logs   of each public service's current deployment: request paths
              (a query string can carry a token) and upstream errors

A secret is the value of any variable whose name says so (key, secret,
password, token, salt, auth, credential, private, dsn, cookie, webhook: a
webhook's address counts, other addresses do not), the password inside any
variable that is a URL, and any value that has the shape of a key whatever
its variable is called. Each one is searched for as it is,
URL-encoded, and base64-encoded.

It also looks for key-shaped text that matches no variable (a program
printing a key it was handed), and counts lines that carry an email address
or a public IP address: not a secret of the project, but somebody's.

Nothing secret is printed: a finding names the variable and where it was
seen. The run ends with what it did not cover.

usage: public_audit.py [--days N] [--json FILE] [--accept-personal-data]
exit:  0  nothing secret found, and no personal data (or it was accepted)
       1  a secret, a key-shaped value, or personal data that was not accepted
       2  the audit could not do its job (it found no secrets to look for, or
          read no log lines): that is not a pass

Env:   RAILWAY_TOKEN (a project token)
"""

import argparse
import base64
import datetime
import ipaddress
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import railway_api  # noqa: E402

SECRET_NAME = re.compile(r"KEY|SECRET|PASS|TOKEN|SALT|AUTH|CREDENTIAL|PRIVATE|DSN|COOKIE|WEBHOOK|SIGNING|LICEN[CS]E", re.I)
# Railway's own identifiers and public names: long, but not secret.
NOT_SECRET = re.compile(r"^RAILWAY_|_ID$|_URL$|_DOMAIN$|_HOST$|_ENDPOINT$|PUBLIC_KEY$|ACCESS_KEY_ID$|DISABLE|ENABLE", re.I)
# A webhook's address is the secret itself, though its variable is named like an address.
ALWAYS_SECRET = re.compile(r"WEBHOOK", re.I)
KEY_SHAPED = [
    ("a key starting sk-", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("a router key", re.compile(r"\bydc-sk-[A-Za-z0-9_-]{16,}")),
    ("a Modal token", re.compile(r"\ba[ks]-[A-Za-z0-9]{20,}\b")),
    ("a Railway token", re.compile(r"\brlwy_[a-z]+_[A-Za-z0-9]{20,}")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}")),
    ("a signed token (JWT)", re.compile(r"\beyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{8,}")),
    ("a database URL with a password", re.compile(r"\b[a-z]+(?:ql)?://[^\s:/@]+:[^\s:/@]{6,}@")),
    ("a Coder session token", re.compile(r"\b[A-Za-z0-9]{10}-[A-Za-z0-9]{22}\b")),
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]{2,}")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
PAGE = 5000
PAGES = 400  # of the log stream: two million lines
DEPLOYMENTS = 5
MIN_LENGTH = 8  # a shorter value would match ordinary words and numbers


def forms(value: str) -> dict[str, str]:
    """A secret as a program might print it: as it is, URL-encoded, base64-encoded."""
    out = {value: ""}
    quoted = urllib.parse.quote(value, safe="")
    if quoted != value:
        out[quoted] = " (URL-encoded)"
    for encode in (base64.b64encode, base64.urlsafe_b64encode):
        encoded = encode(value.encode()).decode().rstrip("=")
        # Without the last character, which also depends on what follows the secret in a longer string.
        out.setdefault(encoded[:-1] if len(value) % 3 else encoded, " (base64)")
    return out


def secret_by_name(name: str) -> bool:
    return bool(ALWAYS_SECRET.search(name) or (SECRET_NAME.search(name) and not NOT_SECRET.search(name)))


def secrets_of(services: list[dict], skipped: list[str] | None = None) -> dict[str, set[str]]:
    """Every form of every secret value in the project, and the variables that hold it.
    Names of variables that look secret but are too short to search for go to `skipped`."""
    found: dict[str, set[str]] = {}

    def add(value: str, where: str) -> None:
        if len(value) < MIN_LENGTH:
            if skipped is not None:
                skipped.append(where)
            return
        for form, note in forms(value).items():
            found.setdefault(form, set()).add(where + note)

    for row in services:
        for name, value in railway_api.variables(row["name"]).items():
            value = str(value)
            where = f"{row['name']}.{name}"
            password = None
            if "://" in value and "@" in value:
                try:
                    password = urllib.parse.urlparse(value).password
                except ValueError:
                    password = None
            if password:
                add(urllib.parse.unquote(password), where + " (the password in it)")
                add(password, where + " (the password in it)")
            elif secret_by_name(name) or any(p.search(value) for _, p in KEY_SHAPED):
                add(value, where)
    return found


def is_public_ip(text: str) -> bool:
    """A routable address: somebody's, not a container's or a version number's."""
    try:
        return ipaddress.ip_address(text).is_global
    except ValueError:
        return False


def line_text(row: dict) -> str:
    """A log line as a viewer reads it: the message and the fields attached to it."""
    fields = " ".join("%s=%s" % (a.get("key"), a.get("value")) for a in row.get("attributes") or [])
    return (row.get("message") or "") + (" " + fields if fields else "")


class Scan:
    def __init__(self, secrets: dict[str, set[str]]):
        self.secrets = secrets
        self.any_secret = re.compile("|".join(re.escape(s) for s in sorted(secrets, key=len, reverse=True))) if secrets else None
        self.findings: dict[tuple, int] = {}
        self.personal: dict[tuple, int] = {}
        self.lines = 0  # everything searched
        self.log_lines = 0  # the part of it that is a log: an audit that read none has shown nothing

    def text(self, service: str, source: str, text: str, log: bool = True) -> None:
        if not text:
            return
        self.lines += 1
        self.log_lines += log
        if self.any_secret:
            for match in self.any_secret.finditer(text):
                for variable in sorted(self.secrets[match.group(0)]):
                    key = ("secret", service, source, variable)
                    self.findings[key] = self.findings.get(key, 0) + 1
        rest = self.any_secret.sub("", text) if self.any_secret else text
        for label, pattern in KEY_SHAPED:
            for match in pattern.finditer(rest):
                shape = "%s (%d characters)" % (label, len(match.group(0)))  # none of the text itself
                key = ("key-shaped", service, source, shape)
                self.findings[key] = self.findings.get(key, 0) + 1
        if EMAIL.search(text):
            self.personal[(service, source, "an email address")] = self.personal.get((service, source, "an email address"), 0) + 1
        if any(is_public_ip(m.group(0)) for m in IPV4.finditer(text)):
            self.personal[(service, source, "a public IP address")] = self.personal.get((service, source, "a public IP address"), 0) + 1


def stream(environment_id: str, days: float, scan: Scan, names: dict[str, str]) -> tuple[int, str, bool]:
    """Walk the environment's log stream backwards, a page before each anchor.
    Returns the lines read, the oldest timestamp reached, and whether the walk
    got as far back as asked (or to the start of the stream)."""
    oldest_wanted = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days)).isoformat()
    query = (
        "query($e: String!, $a: String, $n: Int) { environmentLogs(environmentId: $e, anchorDate: $a, beforeLimit: $n, afterLimit: 0) "
        "{ message timestamp attributes { key value } tags { serviceId } } }"
    )
    anchor, read, oldest = None, 0, ""
    at_anchor: set[tuple] = set()  # lines already read that carry the anchor's own timestamp
    for _ in range(PAGES):
        rows = railway_api.gql(query, {"e": environment_id, "a": anchor, "n": PAGE})["environmentLogs"]
        if anchor is not None:
            rows = [r for r in rows if r["timestamp"] <= anchor and (r["timestamp"], r["message"]) not in at_anchor]
        if not rows:
            return read, oldest, True
        for row in rows:
            scan.text(names.get((row.get("tags") or {}).get("serviceId"), "?"), "log stream", line_text(row))
        read += len(rows)
        first = min(r["timestamp"] for r in rows)
        if first != anchor:
            at_anchor = set()
        at_anchor |= {(r["timestamp"], r["message"]) for r in rows if r["timestamp"] == first}
        oldest = anchor = first
        if oldest < oldest_wanted:
            return read, oldest, True
    return read, oldest, False


def verdict(scan: Scan, secrets: dict, accept_personal: bool) -> tuple[int, str]:
    """The exit code and the line that explains it."""
    if not secrets:
        return 2, "NOT A PASS: no secret was found among the variables, so there was nothing to look for. Is this the right token?"
    if not scan.log_lines:
        return 2, "NOT A PASS: no log line was read. An audit that read no logs has shown nothing. Can this token read them?"
    if scan.findings:
        return 1, "FOUND: something secret is readable outside the variables. Fix it before the project is public."
    if scan.personal and not accept_personal:
        return 1, (
            "Nothing secret found, but the logs carry other people's data (above). Keep the project private, "
            "or decide that viewers may see it and run this again with --accept-personal-data."
        )
    return 0, "Nothing secret found outside the variables."


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=30, help="how far back to read the log stream (default 30)")
    ap.add_argument("--json", help="also write the result to this file")
    ap.add_argument("--accept-personal-data", action="store_true", help="email and IP addresses in the logs do not fail the run")
    args = ap.parse_args()

    ids, services = railway_api.services()
    skipped: list[str] = []
    secrets = secrets_of(services, skipped)
    scan = Scan(secrets)
    names = {row["id"]: row["name"] for row in services}
    held = {where.split(" (")[0] for places in secrets.values() for where in places}
    print(
        f"Project {ids['projectName']}: {'PUBLIC' if ids['isPublic'] else 'private'} now, {len(services)} services, "
        f"{len(held)} variables that hold a secret"
    )

    not_covered = [
        f"Deployments older than each service's last {DEPLOYMENTS}: their build and deploy logs were not read one by one.",
        "A variable Railway has sealed: its value is not given to this script, so it cannot be searched for.",
        "A secret changed before it was printed in a way other than URL-encoding or base64 (a hash, a slice, a pair joined with a colon).",
        "Any environment of the project other than the one this token belongs to.",
        "What a viewer sees: check the project in a private browser window after switching it.",
    ]
    if skipped:
        not_covered.append(
            "Values shorter than %d characters, too short to search for without false alarms: %s."
            % (MIN_LENGTH, ", ".join(sorted(skipped)))
        )
    for row in services:
        for source, value in (("start command", row["start_command"]), ("image", row["image"]), ("health check", row["healthcheck"])):
            scan.text(row["name"], source, value or "", log=False)
        for domain in row["domains"]:
            scan.text(row["name"], "domain", domain, log=False)
        for deployment in railway_api.deployments(ids, row["id"], DEPLOYMENTS):
            for kind, source in (("buildLogs", "build log"), ("deploymentLogs", "deploy log")):
                rows = railway_api.log_rows(deployment["id"], kind, PAGE)
                for line in rows:
                    scan.text(row["name"], source, line_text(line))
                if len(rows) >= PAGE:
                    not_covered.append(
                        f"{row['name']}: a {source} longer than {PAGE} lines was read only in part (the log stream covers the rest)."
                    )
        if row["domains"] and row["deployment"]:
            query = "query($d: String!, $n: Int) { httpLogs(deploymentId: $d, limit: $n) { path srcIp upstreamErrors responseDetails } }"
            http = railway_api.gql(query, {"d": row["deployment"], "n": PAGE})["httpLogs"]
            for entry in http:
                for field in ("path", "upstreamErrors", "responseDetails"):
                    scan.text(row["name"], "HTTP log", str(entry.get(field) or ""))
            if any(entry.get("srcIp") for entry in http):
                scan.personal[(row["name"], "HTTP log", "client IP addresses")] = len(http)
            if len(http) >= PAGE:
                not_covered.append(f"{row['name']}: HTTP log entries beyond the latest {PAGE}, and those of earlier deployments.")
    read, oldest, complete = stream(ids["environmentId"], args.days, scan, names)
    if not complete:
        not_covered.append(f"The log stream before {oldest[:10]}: the walk stopped after {PAGES * PAGE} lines without reaching --days.")
    print(
        f"Read {scan.log_lines} log lines and {scan.lines - scan.log_lines} settings; "
        f"the log stream goes back to {oldest[:10] or 'nothing'} ({read} lines)"
    )

    print()
    if scan.findings:
        print("Readable outside the variables:")
        for (kind, service, source, what), count in sorted(scan.findings.items()):
            print(f"  {service:<20} {source:<14} {kind}: {what}  x{count}")
        print()
    if scan.personal:
        print("Other people's data in the logs:")
        for (service, source, what), count in sorted(scan.personal.items()):
            print(f"  {service:<20} {source:<14} {what}  x{count}")
        print()
    not_covered = list(dict.fromkeys(not_covered))  # two long logs of one service read the same
    code, line = verdict(scan, secrets, args.accept_personal_data)
    print(line)
    print("\nNot covered by this run:")
    for item in not_covered:
        print("  - " + item)

    if args.json:
        with open(args.json, "w") as f:
            json.dump(
                {
                    "project": ids["projectName"],
                    "public": ids["isPublic"],
                    "exit": code,
                    "verdict": line,
                    "lines": scan.lines,
                    "log_lines": scan.log_lines,
                    "stream_back_to": oldest,
                    "secret_variables": sorted(held),
                    "findings": [
                        dict(zip(("kind", "service", "source", "what"), k, strict=True), count=v) for k, v in sorted(scan.findings.items())
                    ],
                    "personal": [
                        dict(zip(("service", "source", "what"), k, strict=True), count=v) for k, v in sorted(scan.personal.items())
                    ],
                    "not_covered": not_covered,
                },
                f,
                indent=1,
            )
    sys.exit(code)


if __name__ == "__main__":
    main()
