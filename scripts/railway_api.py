#!/usr/bin/env python3
"""The Railway project, through Railway's GraphQL API and a project token.

A project token names one project and one environment, and it is all this
needs. The Railway CLI does most of a deploy; this covers what the CLI cannot
do with a project token, and what the other scripts here read from the project.

  railway_api.py services                      every service: deployment status, volumes, domain
  railway_api.py status <service>              latest deployment status, or "missing"
  railway_api.py up <service> <dir>            upload a directory as the service's next deployment;
                                               returns once Railway has registered it (needs the CLI)
  railway_api.py wait <service> [minutes]      wait until the latest deployment succeeds or fails
  railway_api.py volume <service> <mountPath>  create and attach a volume (skips one already mounted)
  railway_api.py deploy <service>              start a deployment (an image service created with
                                               `railway add --image` is not started by the CLI)
  railway_api.py healthcheck <service> <path>  the path a new deployment must answer before it takes over

Env: RAILWAY_TOKEN (a project token).
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

API = "https://backboard.railway.com/graphql/v2"
DONE = {"SUCCESS", "FAILED", "CRASHED", "REMOVED", "SKIPPED"}


def gql(query: str, variables: dict | None = None) -> dict:
    """One GraphQL call. Exits with the API's message on an error."""
    token = (os.environ.get("RAILWAY_TOKEN") or "").strip()
    if not token:
        raise SystemExit("RAILWAY_TOKEN is not set (a Railway project token)")
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={
            "Content-Type": "application/json",
            "Project-Access-Token": token,
            "User-Agent": "coder-reference-architecture",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"railway: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}") from None
    except Exception as e:
        # Only the kind of failure: an exception's text can quote the request, the token included.
        raise SystemExit(f"railway: could not reach the API: {type(e).__name__}") from None
    if out.get("errors"):
        raise SystemExit("railway: " + json.dumps(out["errors"])[:600])
    return out["data"]


def project_ids() -> dict:
    """The project and environment the token belongs to."""
    return gql("query { projectToken { projectId environmentId } }")["projectToken"]


def services() -> tuple[dict, list[dict]]:
    """The token's ids, and one row per service in its environment."""
    ids = project_ids()
    project = gql(
        """query($id: String!) { project(id: $id) {
             name isPublic
             services { edges { node { id name
               serviceInstances { edges { node { environmentId startCommand healthcheckPath
                 source { image repo }
                 latestDeployment { id status createdAt }
                 domains { serviceDomains { domain } } } } } } } }
             volumes { edges { node { name
               volumeInstances { edges { node { serviceId mountPath } } } } } } } }""",
        {"id": ids["projectId"]},
    )["project"]
    ids["projectName"] = project["name"]
    ids["isPublic"] = project["isPublic"]
    mounts: dict[str, list[str]] = {}
    for volume in project["volumes"]["edges"]:
        for instance in volume["node"]["volumeInstances"]["edges"]:
            mounts.setdefault(instance["node"]["serviceId"], []).append(instance["node"]["mountPath"])
    rows = []
    for edge in project["services"]["edges"]:
        node = edge["node"]
        here = [i["node"] for i in node["serviceInstances"]["edges"] if i["node"]["environmentId"] == ids["environmentId"]]
        instance = here[0] if here else {}
        deployment = instance.get("latestDeployment") or {}
        domains = (instance.get("domains") or {}).get("serviceDomains") or []
        rows.append(
            {
                "name": node["name"],
                "id": node["id"],
                "status": deployment.get("status"),
                "deployment": deployment.get("id"),
                "deployed_at": deployment.get("createdAt"),
                "volumes": mounts.get(node["id"], []),
                "domains": [d["domain"] for d in domains],
                "start_command": instance.get("startCommand"),
                "healthcheck": instance.get("healthcheckPath"),
                "image": (instance.get("source") or {}).get("image"),
            }
        )
    return ids, rows


def service(name: str) -> tuple[dict, dict]:
    ids, rows = services()
    for row in rows:
        if row["name"] == name:
            return ids, row
    raise SystemExit(f"railway: no service named {name!r} (have: {', '.join(sorted(r['name'] for r in rows))})")


def variables(name: str) -> dict[str, str]:
    """A service's variables, references resolved: what its container sees."""
    ids, row = service(name)
    return gql(
        "query($p: String!, $e: String!, $s: String) { variables(projectId: $p, environmentId: $e, serviceId: $s) }",
        {"p": ids["projectId"], "e": ids["environmentId"], "s": row["id"]},
    )["variables"]


def deployments(ids: dict, service_id: str, first: int = 3) -> list[dict]:
    out = gql(
        "query($i: DeploymentListInput!, $n: Int) { deployments(input: $i, first: $n) { edges { node { id status createdAt } } } }",
        {"i": {"projectId": ids["projectId"], "environmentId": ids["environmentId"], "serviceId": service_id}, "n": first},
    )
    return [e["node"] for e in out["deployments"]["edges"]]


def log_rows(deployment_id: str, kind: str = "deploymentLogs", limit: int = 2000) -> list[dict]:
    """A deployment's log lines with the fields attached to them; kind is deploymentLogs or buildLogs."""
    query = "query($d: String!, $n: Int) { %s(deploymentId: $d, limit: $n) { message attributes { key value } } }" % kind
    return gql(query, {"d": deployment_id, "n": limit})[kind]


def logs(deployment_id: str, kind: str = "deploymentLogs", limit: int = 2000) -> list[str]:
    """A deployment's log messages; kind is deploymentLogs or buildLogs."""
    return [line["message"] for line in log_rows(deployment_id, kind, limit)]


def up(name: str, directory: str, minutes: float = 3) -> str:
    """Upload a directory as the service's next deployment and return that
    deployment's id. `railway up --detach` can come back before Railway shows
    the new deployment as the latest one, and a `wait` started in that gap
    would report the old deployment's SUCCESS."""
    before = service(name)[1]["deployment"]
    subprocess.run(["railway", "up", directory, "--path-as-root", "--service", name, "--detach"], check=True)
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        latest = service(name)[1]["deployment"]
        if latest and latest != before:
            return latest
        time.sleep(5)
    raise SystemExit(f"railway: no new deployment of {name} appeared within {minutes:g} minutes of the upload")


def wait(name: str, minutes: float = 15) -> str:
    """Poll until the service's latest deployment reaches an end state."""
    deadline = time.time() + minutes * 60
    status = None
    while time.time() < deadline:
        status = service(name)[1]["status"]
        if status in DONE:
            return status
        time.sleep(10)
    return f"TIMEOUT (last: {status})"


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "services":
        _, rows = services()
        for r in sorted(rows, key=lambda r: r["name"].lower()):
            print("%-22s %-10s vol=%-26s %s" % (r["name"], r["status"], ",".join(r["volumes"]) or "-", " ".join(r["domains"])))
    elif cmd == "status":
        _, rows = services()
        print(next((r["status"] for r in rows if r["name"] == args[0]), "missing"))
    elif cmd == "up":
        print("deployment", up(args[0], args[1]), "registered for", args[0])
    elif cmd == "wait":
        status = wait(args[0], float(args[1]) if len(args) > 1 else 15)
        print(status)
        sys.exit(0 if status == "SUCCESS" else 1)
    elif cmd == "volume":
        name, mount = args
        ids, row = service(name)
        if mount in row["volumes"]:
            print("volume already mounted at", mount)
            return
        out = gql(
            "mutation($input: VolumeCreateInput!) { volumeCreate(input: $input) { name } }",
            {"input": {"projectId": ids["projectId"], "environmentId": ids["environmentId"], "serviceId": row["id"], "mountPath": mount}},
        )
        print("created volume", out["volumeCreate"]["name"], "for", name, "at", mount)
    elif cmd == "deploy":
        ids, row = service(args[0])
        gql(
            "mutation($s: String!, $e: String!) { serviceInstanceDeployV2(serviceId: $s, environmentId: $e) }",
            {"s": row["id"], "e": ids["environmentId"]},
        )
        print("deployment started for", args[0])
    elif cmd == "healthcheck":
        name, path = args
        ids, row = service(name)
        gql(
            "mutation($s: String!, $e: String, $i: ServiceInstanceUpdateInput!) { serviceInstanceUpdate(serviceId: $s, environmentId: $e, input: $i) }",
            {"s": row["id"], "e": ids["environmentId"], "i": {"healthcheckPath": path, "healthcheckTimeout": 300}},
        )
        print("healthcheck for", name, "is", path, "(applies from the next deployment)")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
