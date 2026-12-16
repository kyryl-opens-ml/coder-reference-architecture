# LibreChat on Modal Sandboxes — the public demo template.
#
# Control plane (Railway): Coder, and the AI gateway (coder-gateway, LiteLLM),
#   each with its own Postgres. The gateway is the only holder of the you.com
#   router key, and traces every call to Langfuse (the trace store), where
#   traces are read across all workspaces: by owner, workspace, harness, ticket.
# A workspace (Modal): one Sandbox per workspace, with LibreChat (the legacy
#   codebase) pre-built into the image and six harnesses installed:
#   Claude Code, Codex, OpenCode, Qwen Code, Pi, Prime Agent.
# Intelligence (you.com router): reached only through the gateway, with a key
#   per workspace: a daily budget, an owner cap, a model allowlist, a spend log.
#
# Nothing secret is in this template. The Coder service's environment carries
# MODAL_TOKEN_ID / MODAL_TOKEN_SECRET and GATEWAY_URL / GATEWAY_MASTER_KEY,
# which the local-exec provisioners below inherit.

terraform {
  required_version = ">= 1.9"
  # A push takes the newest provider inside these ranges: a new minor version, never a new major one.
  required_providers {
    coder = {
      source  = "coder/coder"
      version = "~> 2.20"
    }
    null = {
      source  = "hashicorp/null"
      version = "~> 3.2"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }
}

data "coder_workspace" "me" {}
data "coder_workspace_owner" "me" {}

# The model every harness starts on. Mutable: change it and restart.
data "coder_parameter" "agent_model" {
  name         = "agent_model"
  display_name = "Agent model"
  description  = "The you.com router model the harnesses default to"
  type         = "string"
  default      = "kimi-k3.1-pro"
  mutable      = true
  order        = 1

  option {
    name  = "Kimi K3.1 Pro"
    value = "kimi-k3.1-pro"
  }
  option {
    name  = "DeepSeek V4 Pro"
    value = "deepseek-v4-pro"
  }
  option {
    name  = "Qwen3.8 Max"
    value = "qwen3.8-max"
  }
  option {
    name  = "GLM 5.3 Flash"
    value = "glm-5.3-flash"
  }
}

# The daily LLM budget of this workspace's gateway key: past it, the gateway
# refuses the workspace's calls. Mutable: change it and restart.
data "coder_parameter" "budget" {
  name         = "budget"
  display_name = "LLM budget per day (USD)"
  description  = "The AI gateway refuses this workspace's calls once its daily spend passes this"
  type         = "number"
  default      = 25
  mutable      = true
  order        = 2
}

# Who drives. Autonomous: on start the workspace checks its own walls and
# delivers its ticketed plan with nobody attached; you review the result.
data "coder_parameter" "run_mode" {
  name         = "run_mode"
  display_name = "Run mode"
  description  = "Interactive: you drive the agents. Autonomous: the workspace delivers its ticketed plan on start, unattended."
  type         = "string"
  default      = "interactive"
  mutable      = true
  order        = 3

  option {
    name  = "Interactive"
    value = "interactive"
  }
  option {
    name  = "Autonomous"
    value = "autonomous"
  }
}

# What the workspace starts with: a set of tickets, each with an acceptance check.
data "coder_parameter" "plan" {
  name         = "plan"
  display_name = "Plan"
  description  = "The tickets this workspace starts with. Each has an acceptance check the workspace runs."
  type         = "string"
  default      = "baseline"
  mutable      = true
  order        = 4

  option {
    name  = "Baseline: trace a code path, add a smoke test, document the stack"
    value = "baseline"
  }
  option {
    name  = "Whitelabel: the product under your brand (name, logo, welcome banner)"
    value = "whitelabel"
  }
  option {
    name  = "Features: three small backend features"
    value = "features"
  }
  option {
    name  = "Frontend: a change that needs the client rebuilt"
    value = "frontend"
  }
  option {
    name  = "No plan: only what you ask for below"
    value = "none"
  }
}

# The name the whitelabel and frontend tickets give the product.
data "coder_parameter" "brand" {
  name         = "brand"
  display_name = "Brand"
  description  = "The name the whitelabel tickets give the product"
  type         = "string"
  default      = "Northwind Chat"
  mutable      = true
  order        = 5

  validation {
    regex = "^[A-Za-z0-9 ]{2,30}$"
    error = "2 to 30 letters, digits or spaces"
  }
}

# Which harnesses deliver tickets. With more than one, they take turns.
data "coder_parameter" "harnesses" {
  name         = "harnesses"
  display_name = "Harnesses"
  description  = "Which harnesses deliver tickets. With more than one, they take turns."
  type         = "string"
  default      = "claude,codex,opencode"
  mutable      = true
  order        = 6

  option {
    name  = "Claude Code, Codex and OpenCode, in turn"
    value = "claude,codex,opencode"
  }
  option {
    name  = "All six, in turn"
    value = "claude,codex,opencode,qwen,pi,prime-agent"
  }
  option {
    name  = "Claude Code"
    value = "claude"
  }
  option {
    name  = "Codex"
    value = "codex"
  }
  option {
    name  = "OpenCode"
    value = "opencode"
  }
  option {
    name  = "Qwen Code"
    value = "qwen"
  }
  option {
    name  = "Pi"
    value = "pi"
  }
  option {
    name  = "Prime Agent"
    value = "prime-agent"
  }
}

# Model routing. Some tickets are marked small in their plan (the ones a small
# model has been measured to pass). With routing on, those go to the small
# model and everything else stays on the workspace's model.
data "coder_parameter" "routing" {
  name         = "routing"
  display_name = "Model routing"
  description  = "Send tickets their plan marks as small to the small model (GLM 5.3 Flash)"
  type         = "string"
  default      = "off"
  mutable      = true
  order        = 8

  option {
    name  = "Off: every ticket on the agent model"
    value = "off"
  }
  option {
    name  = "On: small tickets on the small model"
    value = "on"
  }
}

# A change asked for in plain words. It joins the plan as a request; more can
# be asked later from the workspace's Report.
data "coder_parameter" "request" {
  name         = "request"
  display_name = "A change to make"
  description  = "Optional. Say in plain words what you want changed in the product; an agent delivers it."
  type         = "string"
  default      = ""
  mutable      = true
  order        = 7
}

locals {
  model = data.coder_parameter.agent_model.value
  # The template's model allowlist: what this team's workspaces may call.
  # The gateway serves more than this; anything else is refused per key.
  models = ["kimi-k3.1-pro", "deepseek-v4-pro", "qwen3.8-max", "glm-5.3-flash"]
  # One owner's cap across all of their workspaces, per day (USD).
  owner_daily_cap = 100

  owner = data.coder_workspace_owner.me.name
  # The workspace's own gateway key: generated once, kept in the workspace's
  # state, so one workspace keeps one key (and one line of spend) across
  # stop and start.
  gateway_key   = "sk-ws-${random_password.gateway_key.result}"
  gateway_alias = "ws-${local.owner}-${data.coder_workspace.me.name}-${substr(data.coder_workspace.me.id, 0, 8)}"

  # Where a person opens the product: behind Coder's proxy and sign-in. The
  # product is told this address, so its pages work under that path.
  product_url = "${data.coder_workspace.me.access_url}/@${local.owner}/${data.coder_workspace.me.name}.main/apps/librechat"

  # Coder ships icons for four of the six harnesses. The other two, OpenHands
  # and the product carry their makers' own logos: the public image of each
  # maker's organisation. Two things ruled out the obvious alternatives: an
  # app icon is a URL of at most 256 characters, so it cannot be inlined; and
  # served from inside the workspace it is a broken image for everyone but
  # the workspace's owner, an admin included.
  icon_qwen      = "https://github.com/QwenLM.png?size=64"
  icon_prime     = "https://github.com/PrimeIntellect-ai.png?size=64"
  icon_openhands = "https://github.com/All-Hands-AI.png?size=64"
  icon_product   = "https://github.com/LibreChat-AI.png?size=64"

  # slug = [display name, icon, order, command]
  harnesses = {
    claude      = ["Claude Code", "/icon/claude.svg", 10, "claude"]
    codex       = ["Codex", "/icon/openai.svg", 11, "codex"]
    opencode    = ["OpenCode", "/icon/opencode.svg", 12, "opencode"]
    qwen        = ["Qwen Code", local.icon_qwen, 13, "qwen"]
    pi          = ["Pi", "/icon/pi.svg", 14, "pi --provider youcom --model ${data.coder_parameter.agent_model.value}"]
    prime-agent = ["Prime Agent", local.icon_prime, 15, "prime-agent --provider youcom --model ${data.coder_parameter.agent_model.value}"]
  }
}

resource "coder_agent" "main" {
  os   = "linux"
  arch = "amd64"
  dir  = "/opt/LibreChat"

  env = {
    # Every harness goes through the workspace's gateway proxy on localhost,
    # which attaches the workspace's gateway key on the way to the AI gateway
    # (the Agent Vault pattern): this env only ever carries placeholders.
    # Each harness reaches the proxy under its own label (/_h/<harness>),
    # which is what names it in the control plane's traces.
    # Claude Code: Anthropic Messages API
    ANTHROPIC_BASE_URL         = "http://127.0.0.1:8099/_h/claude"
    ANTHROPIC_AUTH_TOKEN       = "vault-managed"
    ANTHROPIC_MODEL            = local.model
    ANTHROPIC_SMALL_FAST_MODEL = "glm-5.3-flash"
    # Qwen Code: OpenAI Chat Completions
    OPENAI_BASE_URL = "http://127.0.0.1:8099/_h/qwen/v1"
    OPENAI_API_KEY  = "vault-managed"
    OPENAI_MODEL    = local.model
    # Codex / OpenCode read this name from their config files
    YDC_API_KEY = "vault-managed"
    AGENT_MODEL = local.model
    RUN_MODE    = data.coder_parameter.run_mode.value
  }

  metadata {
    display_name = "LibreChat"
    key          = "librechat"
    script       = "curl -fsS -o /dev/null -w '%%{http_code}' http://localhost:3080/ 2>/dev/null || echo starting"
    interval     = 15
    timeout      = 5
  }
  metadata {
    display_name = "MongoDB"
    key          = "mongo"
    script       = "pgrep -x mongod >/dev/null && echo up || echo down"
    interval     = 15
    timeout      = 5
  }
  metadata {
    display_name = "Memory"
    key          = "ram"
    script       = "free -h | awk '/Mem/{print $3\" / \"$2}'"
    interval     = 15
    timeout      = 5
  }
  metadata {
    display_name = "Uncommitted"
    key          = "dirty"
    script       = "cd /opt/LibreChat && git status --porcelain 2>/dev/null | wc -l"
    interval     = 30
    timeout      = 10
  }
  metadata {
    display_name = "Agent terminals"
    key          = "agents"
    script       = "tmux ls 2>/dev/null | wc -l"
    interval     = 30
    timeout      = 5
  }
  # Spend against the daily budget, as the AI gateway sees it for this
  # workspace's key (not a local tally).
  metadata {
    display_name = "LLM spend"
    key          = "spend"
    script       = "session-spend 2>/dev/null || echo booting"
    interval     = 30
    timeout      = 15
  }
  metadata {
    display_name = "Stack containers"
    key          = "stack"
    script       = "docker ps -q 2>/dev/null | wc -l"
    interval     = 30
    timeout      = 5
  }
  metadata {
    display_name = "Plan verdict"
    key          = "verdict"
    script       = "session-plan verdict 2>/dev/null || echo booting"
    interval     = 30
    timeout      = 15
  }
  metadata {
    display_name = "Plan progress"
    key          = "progress"
    script       = "session-plan progress 2>/dev/null || echo booting"
    interval     = 30
    timeout      = 15
  }
  # The workspace's checks of its own walls (session-check): product, gateway
  # key, model allowlist, egress boundary, no provider route, no key in any env.
  metadata {
    display_name = "Live checks"
    key          = "checks"
    script       = "session-check last 2>/dev/null || echo booting"
    interval     = 30
    timeout      = 10
  }
  metadata {
    display_name = "Egress denied"
    key          = "denied"
    script       = "cat /tmp/egress.log 2>/dev/null | grep -c 'msg=DENY' || true"
    interval     = 30
    timeout      = 5
  }
  metadata {
    display_name = "Load"
    key          = "load"
    script       = "awk '{print $1}' /proc/loadavg"
    interval     = 15
    timeout      = 5
  }
  metadata {
    display_name = "Disk"
    key          = "disk"
    script       = "df -h / | awk 'NR==2{print $5}'"
    interval     = 60
    timeout      = 5
  }
  metadata {
    display_name = "Model"
    key          = "model"
    script       = "echo $AGENT_MODEL"
    interval     = 3600
    timeout      = 5
  }
  metadata {
    display_name = "Run mode"
    key          = "mode"
    script       = "echo $RUN_MODE"
    interval     = 3600
    timeout      = 5
  }
}

# The product. It is served under this app's path (the sandbox tells LibreChat
# its address, local.product_url), so it opens behind Coder's sign-in with no
# public address of its own. The sign-in for the product itself is on the Report.
resource "coder_app" "librechat" {
  agent_id     = coder_agent.main.id
  slug         = "librechat"
  display_name = "LibreChat"
  icon         = local.icon_product
  url          = "http://localhost:3080"
  subdomain    = false
  share        = "owner"
  order        = 1
  open_in      = "tab"
  healthcheck {
    url       = "http://localhost:3080/health"
    interval  = 10
    threshold = 60
  }
}

# The session report: plan, deliveries, live checks, spend, egress, logs.
resource "coder_app" "report" {
  agent_id     = coder_agent.main.id
  slug         = "report"
  display_name = "Report"
  icon         = "/icon/widgets.svg"
  url          = "http://localhost:8100"
  subdomain    = false
  share        = "owner"
  order        = 2
}

# OpenHands Agent Canvas: a browser UI for agent sessions. Its first
# boot pulls the agent server through uv, so the button shows "starting"
# until the UI serves.
resource "coder_app" "openhands" {
  agent_id     = coder_agent.main.id
  slug         = "openhands"
  display_name = "OpenHands"
  icon         = local.icon_openhands
  # Via the report server's redirect to the sandbox's public per-port URL:
  # the SPA needs root-path serving, which the path-based proxy cannot give.
  url       = "http://localhost:8100/openhands"
  subdomain = false
  share     = "owner"
  order     = 4
  open_in   = "tab"
  healthcheck {
    url       = "http://localhost:8000/"
    interval  = 10
    threshold = 90
  }
}

# The vault view: where the keys are (the provider key: not in the workspace;
# the workspace's gateway key: held by the gateway proxy), the budget and
# allowlist the gateway enforces, and what a process here actually sees.
resource "coder_app" "vault" {
  agent_id     = coder_agent.main.id
  slug         = "vault"
  display_name = "Agent Vault"
  icon         = "/emojis/1f510.png"
  url          = "http://localhost:8100/vault"
  subdomain    = false
  share        = "owner"
  order        = 3
}

# One terminal per harness, each in its own tmux session so work survives the
# tab, behind the egress boundary (the allowlist proxy on :8098).
resource "coder_app" "harness" {
  for_each     = local.harnesses
  agent_id     = coder_agent.main.id
  slug         = each.key
  display_name = each.value[0]
  icon         = each.value[1]
  order        = each.value[2]
  command      = "tmux new-session -A -s ${each.key} -c /opt/LibreChat 'HTTPS_PROXY=http://127.0.0.1:8098 HTTP_PROXY=http://127.0.0.1:8098 NO_PROXY=localhost,127.0.0.1 ${each.value[3]}; exec bash'"
}

# The workspace's gateway key. The value lives for the life of the workspace;
# the key itself is registered (or refreshed) at the gateway on every start,
# below, and revoked when the workspace is deleted.
resource "random_password" "gateway_key" {
  length  = 40
  special = false
}

resource "null_resource" "gateway_key" {
  triggers = {
    alias = local.gateway_alias
  }

  provisioner "local-exec" {
    when    = destroy
    command = "python3 ${path.module}/gateway_key.py delete"
    environment = {
      KEY_ALIAS = self.triggers.alias
    }
  }
}

# The sandbox: created on workspace start, terminated on stop or delete.
resource "null_resource" "modal_sandbox" {
  count = data.coder_workspace.me.start_count

  triggers = {
    workspace_id = data.coder_workspace.me.id
  }

  # The key first (today's budget and allowlist), then the sandbox that uses it.
  provisioner "local-exec" {
    command = "python3 ${path.module}/gateway_key.py ensure && python3 ${path.module}/modal_sandbox.py create"
    environment = {
      CODER_AGENT_TOKEN = coder_agent.main.token
      CODER_ACCESS_URL  = data.coder_workspace.me.access_url
      WORKSPACE_ID      = data.coder_workspace.me.id
      WORKSPACE_NAME    = data.coder_workspace.me.name
      OWNER             = local.owner
      AGENT_MODEL       = local.model
      RUN_MODE          = data.coder_parameter.run_mode.value
      SESSION_PLAN      = data.coder_parameter.plan.value
      SESSION_BRAND     = data.coder_parameter.brand.value
      SESSION_HARNESSES = data.coder_parameter.harnesses.value
      SESSION_REQUEST   = data.coder_parameter.request.value
      SESSION_ROUTING   = data.coder_parameter.routing.value
      PRODUCT_URL       = local.product_url
      GATEWAY_KEY       = local.gateway_key
      KEY_ALIAS         = local.gateway_alias
      DAILY_BUDGET      = data.coder_parameter.budget.value
      MODELS            = join(",", local.models)
      OWNER_DAILY_CAP   = local.owner_daily_cap
    }
  }

  provisioner "local-exec" {
    when    = destroy
    command = "python3 ${path.module}/modal_sandbox.py delete"
    environment = {
      WORKSPACE_ID = self.triggers.workspace_id
    }
  }

  depends_on = [null_resource.gateway_key]
}
