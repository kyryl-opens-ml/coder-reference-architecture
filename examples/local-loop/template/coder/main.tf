# librechat-session — the local loop as a Coder template, pushed to a local Coder OSS deployment.
# One workspace = one Docker container with the LibreChat checkout; the agents (Claude Code,
# Codex, OpenCode, OpenHands), the Agent Vault and the Main report are the workspace's apps.
terraform {
  required_version = ">= 1.9"
  required_providers {
    coder  = { source = "coder/coder", version = "~> 2.20" }
    docker = { source = "kreuzwerker/docker", version = "~> 4.7" }
  }
}

provider "docker" {}

data "coder_workspace" "me" {}
data "coder_workspace_owner" "me" {}

resource "coder_agent" "main" {
  arch           = "arm64"
  os             = "linux"
  startup_script = <<-EOT
    [ -d ~/LibreChat/.git ] || git clone --depth 1 https://github.com/LibreChat-AI/LibreChat.git ~/LibreChat
  EOT

  metadata {
    display_name = "Repo"
    key          = "repo"
    script       = "echo \"LibreChat @ $(git -C ~/LibreChat rev-parse --short HEAD 2>/dev/null || echo cloning…)\""
    interval     = 30
    timeout      = 5
  }
  metadata {
    display_name = "RAM"
    key          = "ram"
    script       = "coder stat mem"
    interval     = 10
    timeout      = 1
  }
  metadata {
    display_name = "CPU"
    key          = "cpu"
    script       = "coder stat cpu"
    interval     = 10
    timeout      = 1
  }
}

# ── The workspace's apps: the product, four harnesses, the vault, the proof ──
resource "coder_app" "librechat" {
  agent_id     = coder_agent.main.id
  slug         = "librechat"
  display_name = "LibreChat"
  icon         = "/icon/widgets.svg"
  url          = "http://localhost:3080"
  share        = "owner"
}
resource "coder_app" "claude" {
  agent_id     = coder_agent.main.id
  slug         = "claude"
  display_name = "Claude Code"
  icon         = "/icon/claude.svg"
  url          = "http://localhost:13371"
  share        = "owner"
}
resource "coder_app" "codex" {
  agent_id     = coder_agent.main.id
  slug         = "codex"
  display_name = "Codex"
  icon         = "/icon/openai.svg"
  url          = "http://localhost:13372"
  share        = "owner"
}
resource "coder_app" "opencode" {
  agent_id     = coder_agent.main.id
  slug         = "opencode"
  display_name = "OpenCode"
  icon         = "/icon/code.svg"
  url          = "http://localhost:13373"
  share        = "owner"
}
resource "coder_app" "openhands" {
  agent_id     = coder_agent.main.id
  slug         = "openhands"
  display_name = "OpenHands"
  icon         = "/icon/memory.svg"
  url          = "http://localhost:13374"
  share        = "owner"
}
resource "coder_app" "vault" {
  agent_id     = coder_agent.main.id
  slug         = "vault"
  display_name = "Agent Vault"
  icon         = "/icon/key.svg"
  url          = "http://localhost:13375"
  share        = "owner"
}
resource "coder_app" "report" {
  agent_id     = coder_agent.main.id
  slug         = "report"
  display_name = "Main report"
  icon         = "/icon/filebrowser.svg"
  url          = "http://localhost:8899"
  share        = "owner"
}

resource "docker_image" "base" {
  name = "codercom/enterprise-base:ubuntu"
}

resource "docker_container" "workspace" {
  count    = data.coder_workspace.me.start_count
  image    = docker_image.base.name
  name     = "coder-${data.coder_workspace_owner.me.name}-${lower(data.coder_workspace.me.name)}"
  hostname = data.coder_workspace.me.name
  command  = ["sh", "-c", coder_agent.main.init_script]
  env      = ["CODER_AGENT_TOKEN=${coder_agent.main.token}"]
  host {
    host = "host.docker.internal"
    ip   = "host-gateway"
  }
}
