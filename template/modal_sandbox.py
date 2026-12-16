"""Workspace compute on Modal Sandboxes.

Called by the Coder template's local-exec provisioners (create / delete).
The image bakes LibreChat (built), MongoDB and six agent harnesses once;
every workspace start then boots a sandbox from the cached image in seconds.

Harnesses: Claude Code, Codex, OpenCode, Qwen Code, Pi, Prime Agent —
all wired at boot to the workspace's gateway proxy, which reaches models only
through the control plane's AI gateway. No provider key enters the sandbox:
it gets the workspace's own gateway key (see gateway_key.py).

What runs inside a workspace lives in sandbox/ as ordinary files (boot.sh,
the gateway proxy, the egress boundary, the report, session-plan,
session-deliver, session-check); they are shipped in the sandbox's command.

Env (create): CODER_AGENT_TOKEN, CODER_ACCESS_URL, WORKSPACE_ID,
              GATEWAY_URL, GATEWAY_KEY, AGENT_MODEL, RUN_MODE,
              SESSION_PLAN, SESSION_BRAND, SESSION_HARNESSES, SESSION_REQUEST, SESSION_ROUTING,
              PRODUCT_URL, WORKSPACE_NAME, OWNER
Env (delete): WORKSPACE_ID
build:        builds or confirms the cached image (run from a laptop)
"""

import base64
import io
import os
import sys
import tarfile

import modal

APP_NAME = "coder-librechat"
TAG = "coder_workspace"

# Everything the image installs is pinned to what the end-to-end check last
# passed on (docs/checks.md). To move a version: change it here, rebuild
# (`make image`), run the check again. What a workspace really has is on its
# Report, under "Harnesses and logs".
NODE_IMAGE = "node:22.23.5-bookworm"
LIBRECHAT_REPO = "https://github.com/LibreChat-AI/LibreChat"
LIBRECHAT_COMMIT = "4700c44eb77c142b4f9f8b87476924f22890eb39"  # 2026-11-19
HARNESSES = "@anthropic-ai/claude-code@2.1.331 @openai/codex@0.172.0 opencode-ai@1.19.6 @qwen-code/qwen-code@0.28.4"
PI = "@earendil-works/pi-coding-agent@1.6.0"
CANVAS = "@openhands/agent-canvas@1.16.0"
AGENT_SERVER = "openhands-agent-server==1.44.0"
AUTOMATION = "openhands-automation==1.9.0"
# uvx resolves the two OpenHands servers' dependencies here and again at every
# boot. Without a date, a package released later breaks a workspace that was
# fine the day before. boot.sh reads the same date from the image.
UV_EXCLUDE_NEWER = "2026-11-30T00:00:00Z"
UVX = f"UV_EXCLUDE_NEWER={UV_EXCLUDE_NEWER} UV_CONSTRAINT=/etc/uv-constraints.txt uvx --python 3.12"

image = (
    modal.Image.from_registry(NODE_IMAGE, add_python="3.11")
    .apt_install("curl", "gnupg", "git", "tmux", "procps", "ripgrep")
    .run_commands(
        # MongoDB 7.0 (LibreChat's datastore), installed directly, not as a container
        "curl -fsSL https://www.mongodb.org/static/pgp/server-7.0.asc | gpg --dearmor -o /usr/share/keyrings/mongodb-server-7.0.gpg",
        'echo "deb [signed-by=/usr/share/keyrings/mongodb-server-7.0.gpg] http://repo.mongodb.org/apt/debian bookworm/mongodb-org/7.0 main" > /etc/apt/sources.list.d/mongodb-org-7.0.list',
        "apt-get update && apt-get install -y mongodb-org-server mongodb-org-shell && rm -rf /var/lib/apt/lists/*",
        # The legacy codebase at one commit, fetched and fully built once, at image-build time
        f"git init -q -b main /opt/LibreChat && cd /opt/LibreChat && git remote add origin {LIBRECHAT_REPO}"
        f" && git fetch -q --depth 1 origin {LIBRECHAT_COMMIT} && git reset -q --hard FETCH_HEAD",
        "cd /opt/LibreChat && npm ci",
        # tsdown loads its config through the optional dep `unrun`, which npm ci skips here
        "cd /opt/LibreChat && npm install --no-save unrun",
        "cd /opt/LibreChat && npm run frontend",
        # Harnesses: Claude Code, Codex, OpenCode, Qwen Code (Node 22+)
        f"npm install -g {HARNESSES}",
        "claude --version && codex --version && opencode --version && qwen --version",
        # Pi (pi.dev): postinstall needs --ignore-scripts in containers
        f"npm install -g --ignore-scripts {PI}",
        # OpenHands Agent Canvas, docker-less: the npm app drives the python
        # agent-server through uv
        "curl -LsSf https://astral.sh/uv/install.sh | sh && ln -sf /root/.local/bin/uv /usr/local/bin/uv && ln -sf /root/.local/bin/uvx /usr/local/bin/uvx",
        f"npm install -g {CANVAS}",
        # Pre-download the agent-server and automation stacks into the uv
        # cache at build time: the sandbox's first boot then starts them in
        # seconds instead of pulling litellm and friends over its own egress.
        # agent-server 1.44.0 breaks with FastAPI >= 0.120 (the removed `lte`
        # alias), so a constraint pins that; the constraint and the date are
        # left in /etc for boot.sh, so canvas's own uvx reuses this cached env
        "printf 'fastapi<0.120\\n' > /etc/uv-constraints.txt",
        f"printf '{UV_EXCLUDE_NEWER}\\n' > /etc/uv-exclude-newer",
        f"{UVX} --from {AGENT_SERVER} agent-server --help > /dev/null 2>&1 || true",
        f"{UVX} --from {AUTOMATION} openhands-automation --help > /dev/null 2>&1 || true",
        # Docker for the stack's containers (the sandbox runs with runtime="vm")
        "apt-get update && apt-get install -y docker.io && rm -rf /var/lib/apt/lists/*",
        # Prime Agent: its installer has no version switch and installs the
        # current release; then make sure it is on PATH
        "curl -fsSL https://app.primeintellect.ai/prime-agent/install.sh | sh",
        "command -v prime-agent || ln -sf $(find /root -maxdepth 4 -type f -name prime-agent | head -1) /usr/local/bin/prime-agent",
        "prime-agent --version || true",
    )
)

SANDBOX_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sandbox")


def session_command() -> str:
    """The sandbox's entry command: unpack sandbox/ to /opt/session, boot the
    session, then become the Coder agent.

    The files travel inside the command (a gzipped tar, base64) rather than in
    the image, so changing a session script never rebuilds the image.
    """

    def as_root(t: tarfile.TarInfo) -> tarfile.TarInfo | None:
        if "__pycache__" in t.name:
            return None
        t.uid = t.gid = 0
        t.uname = t.gname = "root"
        return t

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(SANDBOX_DIR, arcname=".", filter=as_root)
    payload = base64.b64encode(buf.getvalue()).decode()
    return "\n".join(
        [
            "mkdir -p /opt/session",
            f"echo {payload} | base64 -d | tar xz -C /opt/session",
            # The workspace's gateway key leaves the environment here and goes
            # to boot.sh on descriptor 3 (which hands it to the gateway proxy
            # only), so neither the session nor the Coder agent that this
            # shell becomes carries it. The session never sees the agent's
            # own token either.
            'GW="$GATEWAY_KEY"; unset GATEWAY_KEY',
            'env -u CODER_AGENT_TOKEN bash /opt/session/boot.sh 3<<<"$GW" > /tmp/boot.log 2>&1',
            "unset GW",
            'for i in $(seq 1 30); do curl -fsSL "${CODER_ACCESS_URL}/bin/coder-linux-amd64" -o /usr/local/bin/coder-agent && break; sleep 2; done',
            "chmod +x /usr/local/bin/coder-agent",
            "exec /usr/local/bin/coder-agent agent",
        ]
    )


def create() -> None:
    app = modal.App.lookup(APP_NAME, create_if_missing=True)
    sb = modal.Sandbox.create(
        "bash",
        "-lc",
        session_command(),
        app=app,
        image=image,
        # VM runtime: the stack's containers run under a real dockerd
        runtime="vm",
        timeout=4 * 3600,
        cpu=4,
        memory=12288,
        # OpenHands' SPA needs root-path serving: Modal gives the sandbox a
        # public per-port URL, which the workspace's OpenHands button opens
        # through a redirect on the report server.
        encrypted_ports=[8000],
        secrets=[
            modal.Secret.from_dict(
                {
                    "CODER_AGENT_TOKEN": os.environ["CODER_AGENT_TOKEN"],
                    "CODER_ACCESS_URL": os.environ["CODER_ACCESS_URL"],
                    # The agent binary reads the control-plane address from this one
                    "CODER_AGENT_URL": os.environ["CODER_ACCESS_URL"],
                    # The workspace's own gateway key and where the gateway is.
                    # No provider key comes anywhere near the sandbox.
                    "GATEWAY_URL": os.environ["GATEWAY_URL"],
                    "GATEWAY_KEY": os.environ["GATEWAY_KEY"],
                    "AGENT_MODEL": os.environ.get("AGENT_MODEL", "kimi-k3.1-pro"),
                    "RUN_MODE": os.environ.get("RUN_MODE", "interactive"),
                    # What the workspace is for (its parameters): the plan, the
                    # brand its whitelabel tickets use, the harnesses that take
                    # turns, a change asked for in plain words, and where a
                    # person opens the product (behind Coder's proxy).
                    "SESSION_PLAN": os.environ.get("SESSION_PLAN", "baseline"),
                    "SESSION_BRAND": os.environ.get("SESSION_BRAND", "Northwind Chat"),
                    "SESSION_HARNESSES": os.environ.get("SESSION_HARNESSES", "claude,codex,opencode"),
                    "SESSION_REQUEST": os.environ.get("SESSION_REQUEST", ""),
                    "SESSION_ROUTING": os.environ.get("SESSION_ROUTING", "off"),
                    "PRODUCT_URL": os.environ.get("PRODUCT_URL", ""),
                    "WORKSPACE_NAME": os.environ.get("WORKSPACE_NAME", ""),
                    "OWNER": os.environ.get("OWNER", ""),
                }
            )
        ],
    )
    sb.set_tags({TAG: os.environ["WORKSPACE_ID"]})
    url = sb.tunnels()[8000].url
    sb.exec("bash", "-c", "echo '" + url + "' > /tmp/openhands-url")
    print(sb.object_id)


def delete() -> None:
    app = modal.App.lookup(APP_NAME, create_if_missing=True)
    for sb in modal.Sandbox.list(app_id=app.app_id, tags={TAG: os.environ["WORKSPACE_ID"]}):
        sb.terminate()
        print(f"terminated {sb.object_id}")


def build() -> None:
    """Build (or confirm cached) the sandbox image from a laptop, so the first
    workspace start does not pay for the LibreChat build."""
    app = modal.App.lookup(APP_NAME, create_if_missing=True)
    image.build(app)
    print(image.object_id)


if __name__ == "__main__":
    {"create": create, "delete": delete, "build": build}[sys.argv[1]]()
