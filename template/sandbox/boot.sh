#!/bin/bash
# Boot of a workspace's session: the LLM path, the product stack, the walls,
# the harness wiring, the plan, the workspace's own live checks, and (in
# autonomous mode) the unattended delivery run.
#
# The sandbox command unpacks this directory to /opt/session, runs this script,
# then starts the Coder agent (see ../modal_sandbox.py). No step here may stop
# the boot: whatever fails is in /tmp/boot.log and on the report's log pages,
# and the agent still connects so the workspace can be inspected.
#
# In: file descriptor 3 carries this workspace's own gateway key (one line).
# Env in, from the workspace's parameters:
#   GATEWAY_URL, AGENT_MODEL, RUN_MODE (interactive|autonomous),
#   SESSION_PLAN (baseline|whitelabel|features|frontend|none), SESSION_BRAND,
#   SESSION_HARNESSES (the rotation, comma separated), SESSION_REQUEST (a change
#   asked for in plain words, may be empty), SESSION_ROUTING (on|off: small
#   tickets on the small model), PRODUCT_URL (where a person opens the
#   product: behind Coder's proxy), WORKSPACE_NAME, OWNER

S=/opt/session
export AGENT_MODEL="${AGENT_MODEL:-kimi-k3.1-pro}"
TOOLS="session-plan session-deliver session-check session-spend session-restart session-request"
for t in $TOOLS; do chmod +x "$S/$t"; ln -sf "$S/$t" "/usr/local/bin/$t"; done
P=http://127.0.0.1:8099   # the gateway proxy; each caller uses its own label under /_h/

# --- The LLM path: workspace -> gateway proxy -> AI gateway (control plane) ----
# The workspace's gateway key never sits in an environment. It arrives on
# descriptor 3; the gateway proxy reads it, and the descriptor is closed before
# anything else starts. The proxy attaches the key per call; the provider key
# exists only at the gateway.
if [ -n "${GATEWAY_KEY:-}" ]; then   # run by hand with the key in the env: same path
  exec 3<<<"$GATEWAY_KEY"
  unset GATEWAY_KEY
fi
nohup python3 $S/gateway-proxy.py <&3 > /tmp/gateway-proxy.log 2>&1 &
exec 3<&-

# Placeholders only from here on: everything this script starts sees the same
# stand-in credentials a harness terminal does.
export YDC_API_KEY=vault-managed ANTHROPIC_AUTH_TOKEN=vault-managed OPENAI_API_KEY=vault-managed

# --- The session's facts and its plan ------------------------------------------
# session.json is what the session tools and the report read. The plan is the
# chosen set of tickets with the workspace's brand filled in; a change asked
# for in plain words at creation is added to it as a request.
python3 - <<'PY'
import json, os, re
S = "/opt/session"
brand = re.sub(r"[^A-Za-z0-9 ]", "", os.environ.get("SESSION_BRAND") or "Northwind Chat").strip()[:30] or "Northwind Chat"
plan = os.environ.get("SESSION_PLAN") or "baseline"
facts = {
    "plan": plan, "brand": brand,
    "harnesses": os.environ.get("SESSION_HARNESSES") or "claude,codex,opencode",
    "model": os.environ.get("AGENT_MODEL") or "kimi-k3.1-pro",
    "run_mode": os.environ.get("RUN_MODE") or "interactive",
    "routing": os.environ.get("SESSION_ROUTING") or "off",
    "product_url": os.environ.get("PRODUCT_URL") or "",
    "workspace": os.environ.get("WORKSPACE_NAME") or "", "owner": os.environ.get("OWNER") or "",
}
json.dump(facts, open(S + "/session.json", "w"), indent=1)
try:
    tickets = json.loads(open("%s/plans/%s.json" % (S, plan)).read().replace("{brand}", brand))
except Exception:
    tickets = []
json.dump(tickets, open(S + "/session-tickets.json", "w"), indent=1)
PY
if [ -n "${SESSION_REQUEST:-}" ]; then
  # Recorded now; delivered below in autonomous mode, or from the report.
  python3 - <<'PY'
import json, os
p = "/opt/session/session-tickets.json"
t = json.load(open(p))
text = os.environ["SESSION_REQUEST"].strip()[:4000]
title = " ".join(text.split())
t.append({"id": "R1", "title": title if len(title) <= 70 else title[:67] + "...", "kind": "request",
          "task": text + "\n\nIf the change touches the product's settings, backend code or built client, run "
                  "`session-restart` afterwards and wait for it to say the product is up.",
          "check": "curl -fsS -m 10 http://localhost:3080/api/config > /dev/null"})
json.dump(t, open(p, "w"), indent=1)
PY
fi

# --- The product stack --------------------------------------------------------
dockerd > /tmp/dockerd.log 2>&1 &
mkdir -p /data/mongo
mongod --dbpath /data/mongo --fork --logpath /data/mongo/mongod.log
cd /opt/LibreChat || echo "boot: /opt/LibreChat is missing from the image"
cp -n .env.example .env
setenv() {   # setenv KEY VALUE: set it in the product's .env, whether or not the line exists
  if grep -q "^$1=" .env; then sed -i "s#^$1=.*#$1=$2#" .env; else printf '%s=%s\n' "$1" "$2" >> .env; fi
}
setenv MONGO_URI mongodb://127.0.0.1:27017/LibreChat
# One sign-in, made below; nobody can register. People reach the product only
# behind Coder's proxy, at PRODUCT_URL: the product is told that address so
# its pages and cookies work under that path.
setenv ALLOW_REGISTRATION false
setenv BAN_VIOLATIONS false
if [ -n "${PRODUCT_URL:-}" ]; then
  setenv DOMAIN_CLIENT "$PRODUCT_URL"
  setenv DOMAIN_SERVER "$PRODUCT_URL"
fi
# The product's own model providers stay off: it talks to models the way the
# harnesses do, through the workspace's gateway proxy (librechat.yaml below).
sed -i -E 's/^(ANTHROPIC_API_KEY|GOOGLE_KEY|OPENAI_API_KEY|ASSISTANTS_API_KEY)=user_provided/# \1=/' .env
cat > librechat.yaml <<EOF
# Written at workspace boot. The product's models come from the workspace's
# gateway proxy: one budgeted key per workspace, held by the proxy, not here.
version: 1.3.19
cache: true
endpoints:
  allowedAddresses:
    - '127.0.0.1:8099'
  custom:
    - name: 'Router'
      apiKey: 'vault-managed'
      baseURL: '$P/_h/librechat/v1'
      models:
        default: ['${AGENT_MODEL}', 'kimi-k3.1-pro', 'deepseek-v4-pro', 'qwen3.8-max', 'glm-5.3-flash']
        fetch: false
      titleConvo: true
      titleModel: 'glm-5.3-flash'
      modelDisplayLabel: 'Router'
# What a new chat starts on: the workspace's model, through the gateway. Without
# this the product opens on its empty "agents" mode and cannot answer.
modelSpecs:
  prioritize: true
  list:
EOF
for m in "${AGENT_MODEL}" kimi-k3.1-pro deepseek-v4-pro qwen3.8-max glm-5.3-flash; do
  grep -q "name: '$m'" librechat.yaml && continue
  printf "    - name: '%s'\n      label: '%s'\n" "$m" "$m" >> librechat.yaml
  [ "$m" = "${AGENT_MODEL}" ] && printf "      default: true\n" >> librechat.yaml
  printf "      preset:\n        endpoint: 'Router'\n        model: '%s'\n" "$m" >> librechat.yaml
done
# Files the product writes or reads that must never show up as an agent's change
printf '.env\n.env.temp\nlibrechat.yaml\n' >> .git/info/exclude

# The stack's search service runs as a container (LibreChat's native search)
MEILI_KEY=$(head -c16 /dev/urandom | od -An -tx1 | tr -d ' \n')
printf 'SEARCH=true\nMEILI_HOST=http://127.0.0.1:7700\nMEILI_MASTER_KEY=%s\nMEILI_NO_ANALYTICS=true\n' "$MEILI_KEY" >> .env
(
  for _ in $(seq 1 90); do docker info > /dev/null 2>&1 && break; sleep 2; done
  docker run -d --name meilisearch --restart unless-stopped \
    -p 127.0.0.1:7700:7700 \
    -e MEILI_MASTER_KEY="$MEILI_KEY" -e MEILI_NO_ANALYTICS=true \
    getmeili/meilisearch:v1.12 > /tmp/meili-container.log 2>&1
) &

# The product itself, and the one account people sign in with (shown on the
# workspace's report, which sits behind Coder's sign-in).
(
  session-restart > /tmp/product-start.log 2>&1
  PASS=$(head -c12 /dev/urandom | od -An -tx1 | tr -d ' \n')
  if npm run create-user -- demo@librechat.local "Demo User" demo "$PASS" --email-verified=true > /tmp/product-user.log 2>&1; then
    printf '{"email": "demo@librechat.local", "password": "%s"}\n' "$PASS" > /tmp/product-login.json
  fi
) &

# --- The egress boundary: harness terminals and deliveries run behind it -------
nohup python3 $S/egress-boundary.py > /tmp/boundary.log 2>&1 &

# --- The report (:8100): plan, deliveries, checks, spend, logs -----------------
nohup python3 $S/workspace-report.py > /tmp/report.log 2>&1 &

# --- Harness wiring: every harness talks to the gateway proxy on localhost -----
mkdir -p /root/.codex /root/.config/opencode /root/.pi/agent /root/.prime/agent /root/.qwen

# Codex: Responses API, which the gateway translates for the router
cat > /root/.codex/config.toml <<EOF
model = "${AGENT_MODEL}"
model_provider = "youcom"
web_search = "disabled"

[model_providers.youcom]
name = "you.com router"
base_url = "$P/_h/codex/v1"
env_key = "YDC_API_KEY"
wire_api = "responses"
EOF

# OpenCode: openai-compatible provider via the AI SDK
cat > /root/.config/opencode/opencode.json <<EOF
{
  "\$schema": "https://opencode.ai/config.json",
  "provider": {
    "youcom": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "you.com router",
      "options": { "baseURL": "$P/_h/opencode/v1", "apiKey": "{env:YDC_API_KEY}" },
      "models": {
        "kimi-k3.1-pro": { "name": "Kimi K3.1 Pro" },
        "deepseek-v4-pro": { "name": "DeepSeek V4 Pro" },
        "qwen3.8-max": { "name": "Qwen3.8 Max" },
        "glm-5.3-flash": { "name": "GLM 5.3 Flash" }
      }
    }
  },
  "model": "youcom/${AGENT_MODEL}"
}
EOF

# Pi and Prime Agent (a Pi fork): the same custom provider in models.json
for h in pi prime-agent; do
d=/root/.pi/agent; [ $h = prime-agent ] && d=/root/.prime/agent
cat > $d/models.json <<EOF
{
  "providers": {
    "youcom": {
      "baseUrl": "$P/_h/$h/v1",
      "api": "openai-completions",
      "apiKey": "vault-managed",
      "models": [
        { "id": "kimi-k3.1-pro" },
        { "id": "deepseek-v4-pro" },
        { "id": "qwen3.8-max" },
        { "id": "glm-5.3-flash" }
      ]
    }
  }
}
EOF
done

# Qwen Code: OpenAI auth from env (OPENAI_BASE_URL / OPENAI_API_KEY / OPENAI_MODEL)
cat > /root/.qwen/settings.json <<EOF
{ "selectedAuthType": "openai", "security": { "auth": { "selectedType": "openai" } } }
EOF

# What is installed, for the record (the report shows it)
(
  {
    for h in claude codex opencode qwen pi prime-agent; do
      printf '%s: %s\n' "$h" "$(timeout 30 "$h" --version 2>/dev/null < /dev/null | tail -1)"
    done
    printf 'agent-canvas: %s\n' "$(npm ls -g --depth=0 2>/dev/null | sed -n 's|.*@openhands/agent-canvas@||p')"
    printf 'librechat: %s\n' "$(git -C /opt/LibreChat log -1 --format='%h, %cs' 2>/dev/null)"
    printf 'node: %s\n' "$(node --version 2>/dev/null)"
    printf 'mongod: %s\n' "$(mongod --version 2>/dev/null | sed -n 's/^db version //p')"
  } > /tmp/harness-versions.txt 2>&1
) &

# --- OpenHands Agent Canvas (UI on :8000), over the product checkout -----------
cd /opt/LibreChat || echo "boot: /opt/LibreChat is missing from the image"
export UV_CONSTRAINT=/etc/uv-constraints.txt
# The canvas starts its Python servers through uvx, which resolves their
# dependencies again at every boot. Without a date, a package released after
# the image was built can break a workspace that was fine yesterday (it did:
# a newer SDK changed how secrets are encrypted, and saving the profile below
# failed). So the resolution is frozen at the day the stack was last tested.
# The image names that day (/etc/uv-exclude-newer); an image built before the
# date was recorded gets the default.
UV_EXCLUDE_NEWER="$(cat /etc/uv-exclude-newer 2>/dev/null || echo 2026-11-30T00:00:00Z)" \
  nohup agent-canvas > /tmp/canvas.log 2>&1 &

# OpenHands takes its model from a saved profile, not from the environment
# (LLM_MODEL and friends are ignored, and its first screen asks for an OpenAI
# key). So once its server answers, save a profile that points at this
# workspace's proxy and make it the active one: a conversation then works
# without anyone typing a key, on the workspace's budget, traced as `openhands`.
(
  keyfile="${HOME:-/root}/.openhands/agent-canvas/api-key.txt"
  oh=http://127.0.0.1:8000
  ready=no
  for _ in $(seq 1 120); do
    if [ -s "$keyfile" ] && [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' -m 5 \
         -H "X-Session-API-Key: $(cat "$keyfile")" "$oh/api/profiles")" = "200" ]; then ready=yes; break; fi
    sleep 2
  done
  echo "openhands server ready: $ready"
  [ "$ready" = yes ] || exit 0
  key="$(cat "$keyfile")"
  body=$(printf '{"llm":{"model":"openai/%s","base_url":"%s/_h/openhands/v1","api_key":"vault-managed"}}' "$AGENT_MODEL" "$P")
  curl -s --noproxy '*' -m 30 -X POST -H "X-Session-API-Key: $key" -H 'Content-Type: application/json' \
    -d "$body" "$oh/api/profiles/gateway"; echo
  curl -s --noproxy '*' -m 30 -X POST -H "X-Session-API-Key: $key" -H 'Content-Type: application/json' \
    -d '{}' "$oh/api/profiles/gateway/activate"; echo
) > /tmp/openhands-profile.log 2>&1 &

# --- Once the product is up: live checks, and in autonomous mode, the plan ------
# Every workspace checks its own walls (session-check) as soon as the product
# answers. In autonomous mode it then delivers every open ticket and every
# request with nobody attached, and checks the walls again.
(
  deadline=$(( $(date +%s) + ${SESSION_PRODUCT_WAIT:-900} ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    [ "$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://localhost:3080/api/config)" = "200" ] && break
    sleep 5
  done
  if [ "${RUN_MODE:-interactive}" = "autonomous" ]; then
    {
      echo "== live checks, before"; session-check
      echo "== delivery"
      python3 -c "import json,sys; sys.exit(0 if [t for t in json.load(open('$S/session-tickets.json')) if t.get('kind') != 'request'] else 1)" \
        && session-deliver --all
      for r in $(python3 -c "import json; print(' '.join(t['id'] for t in json.load(open('$S/session-tickets.json')) if t.get('kind') == 'request'))"); do
        session-deliver "$r" --queue
      done
      echo "== live checks, after"; session-check
      echo "== done"
    } > /tmp/autopilot.log 2>&1
  else
    session-check > /tmp/session-check.log 2>&1
  fi
) &
