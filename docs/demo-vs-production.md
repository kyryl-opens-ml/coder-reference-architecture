# The demo and the production platform, box by box

The [reference architecture page](https://scoreinforce.com/coder-reference-architecture/)
draws a production platform. This repository is its smallest public
deployment: the same shape on three rented clouds, with one example product.
This page says, for every box of the drawing, what the demo has of it, so
nobody has to guess which parts are real here and which are a production
build's work.

Checked on 2026-12-16 against the drawing under "How it works, exactly".

| On the page's drawing | In this demo | Status |
|---|---|---|
| You, in a browser | The Coder dashboard at its public URL | matched (production is VPN only) |
| `coder-server`: UI, API, app proxy, Terraform provisioner | The `coder` service; its provisioner runs the template's Terraform | matched |
| `coder-gateway`: LiteLLM, a key per workspace, budget, allowlist, spend log | The `gateway` service, with all four | matched |
| Trace store: every model call, with cost, read across all workspaces | Langfuse on Railway (web, worker and their four stores); the gateway sends it every call, served or refused | matched |
| Postgres ×2: state | Two Postgres services, one for Coder and one for the gateway | matched |
| Models: Bedrock, you.com | The you.com router | partial: no Bedrock |
| A workspace, its own VM | One Modal Sandbox per workspace, on Modal's VM runtime | matched, with one difference: a stop ends the sandbox and a start makes a fresh one from the image, so uncommitted work does not survive a stop |
| Boot: mirrors, image, stack | Image, then stack. There are no mirrors: the checkout is built into the image | adapted |
| Session container | The sandbox is the session: the Coder agent, the harnesses, an inner Docker | matched in shape |
| Terminal agents, jailed: Claude Code, Codex, OpenCode | Harness terminals and unattended deliveries run behind an allowlist proxy that logs every ALLOW and DENY | adapted: production jails each process; here the harness is pointed at a proxy |
| Not jailed: OpenHands, VS Code, terminal | OpenHands, VS Code Desktop, Terminal | matched |
| Checkouts: every repo, cloned from the mirrors | One repo (LibreChat) | adapted |
| `session-plan`, report | `session-plan` (a plan chosen per workspace, each ticket with an acceptance check) and the Report app | matched in shape |
| Inner Docker: the product stack, hot reload | The inner Docker runs the stack's search service; LibreChat's backend and MongoDB run as processes beside it | partial |
| `agent-vault`: a vault per workspace, the owner's Git and Jira tokens, a request log | The Agent Vault page covers the model path only: the workspace's gateway key is held by a local proxy and attached per call | partial: no Git or Jira tokens, no vault service |
| `with-creds`, Git, Jira: branches and tickets | Nothing is pushed: the agents' work stays in the checkout for review | not in the demo |
| Record every 30 s to the S3 mirror bucket | The model calls: traced as they happen to Langfuse in the control plane, read there across all workspaces, and kept after a workspace is deleted. The rest of the record (agent logs, diffs, egress decisions, checks) is on the Report app while the sandbox lives | partial |
| ECR: one image per commit. CI: image, mirrors, deploy | Modal's image cache; deploys are the commands under [Redeploy](deploy.md#redeploy) | not in the demo |

The page's four layers: **Intelligence** and **Harness** are as described
(one gateway with a key, a budget and a spend log per workspace; six harnesses
side by side; the model is one template parameter), with the router as the only
provider configured. **Compute** shows one of the three runtimes, the Modal
Sandbox. **Self-improving** is "in the works" on the page and here too: the
model calls are recorded per workspace, with cost, and nothing yet tunes a
template from them.

The page's screenshots under "Running, not rendered" and "Ten people at once"
are this demo: its Templates page, a running workspace ("the product, the
harnesses, the vault and the report, one click each", with the plan's verdict
and LLM spend against a budget live), a harness terminal, the fleet's board,
a workspace's Report and the trace store.

## What a production build adds

On top of this shape, a production deployment still needs: SSO and a private
network in front of the control plane, the standalone vault service for Git
and Jira credentials, per-process egress jails, archiving the rest of the
session record (agent transcripts, egress and credential decisions, checks),
per-team product templates and MR-backed plan reports.

It resists mistakes, not a hostile agent: everything in a sandbox runs as root
in one container, so the workspace's own key is reachable by code that goes
looking for it. What that code would get is a budgeted, allowlisted, revocable
key for one workspace, not the provider key.
