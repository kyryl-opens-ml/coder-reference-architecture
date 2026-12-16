# Coder reference architecture

A working reference for running coding agents across a team: a workspace per
task, a model key per workspace, and a bill per person.

It is the code behind [scoreinforce.com/coder-reference-architecture](https://scoreinforce.com/coder-reference-architecture/),
which draws the design. This repository is that design deployed once, with
one real product
([LibreChat](https://github.com/LibreChat-AI/LibreChat)) as the codebase the
agents work on.

[![The demo: a workspace's Report after three agents delivered its plan](docs/demo/poster.png)](docs/demo/demo.mp4)

*A minute and a half, recorded from the hosted demo: [`docs/demo/demo.mp4`](docs/demo/demo.mp4).
How it was recorded: [`docs/demo/`](docs/demo/README.md).*

## What it does

You pick a template and say what the workspace is for: a plan of tickets, a
brand, a daily budget. Coder builds a sandbox with the product running in it
and six coding agents installed (the docs call each one a *harness*: Claude
Code, Codex, OpenCode, Qwen Code, Pi, Prime Agent). With nobody attached,
the agents take a ticket each; the workspace, not the agent, runs each ticket's acceptance
check. You read the result on one page: who delivered what, on which model,
for how much, and what the egress boundary refused. Then you ask for the
next change in plain words.

Around that loop are the walls that make it safe to hand to many people:

- **A key per workspace.** Every model call goes through an AI gateway on
  the workspace's own key, with a daily budget, a model allowlist and a cap
  per person. The provider's key exists in one place, the gateway.
- **An egress boundary.** The agents' terminals reach an allowlist of hosts.
  A direct call to a model provider is refused and logged.
- **A trace per delivery.** Every call is in the trace store under its
  owner, its workspace, its harness and its ticket, and stays there after
  the workspace is deleted.
- **A gate.** Sign-up is closed. People are invited, each with a spend cap
  and a workspace limit of their own.

## How it is built

```mermaid
flowchart LR
  you["You<br>browser"]

  subgraph cp["Control plane · Railway"]
    coder["Coder<br>UI · API · app proxy<br>Terraform provisioner"]
    gateway["AI gateway · LiteLLM<br>a key per workspace<br>budget · allowlist · spend log"]
    traces["Trace store · Langfuse<br>every model call, with cost"]
  end

  subgraph ws["A workspace · one Modal Sandbox"]
    harnesses["Six harnesses<br>Claude Code · Codex · OpenCode<br>Qwen Code · Pi · Prime Agent"]
    product["The product<br>LibreChat · MongoDB · search"]
    walls["Gateway proxy · egress boundary"]
    report["Report<br>plan · deliveries · spend"]
  end

  router[("Inference router")]

  you --> coder
  coder -->|"create · stop"| ws
  harnesses --> walls
  walls -->|"model calls"| gateway
  gateway --> traces
  gateway --> router
```

Three clouds, on purpose: the control plane on [Railway](https://railway.com),
every workspace its own [Modal](https://modal.com) Sandbox, models from one
inference router ([you.com](https://api.you.com)) that only the gateway can
reach. [How it works](docs/how-it-works.md) follows one model call across all
three.

## The hosted demo

| | |
|---|---|
| Coder | <https://coder-production-482595f1.up.railway.app> |
| The control plane | [the Railway project](https://railway.com/project/573b31fa-3637-4b60-92db-b79ab515e993), read-only |
| A login | [ask for one](https://scoreinforce.com/#contact): it comes with $5 of model spend a day and two workspaces |

Sign-up is closed because every workspace spends real money on models.
Once you have a login, [try it](docs/try-it.md) takes ten minutes in a
browser: create a workspace, watch three agents deliver its plan, open the
product they changed, ask for one more change, read the bill.

## Run your own

You need a Railway project, a Modal account and a key for an inference
router. [Deploy your own](docs/deploy.md) is the whole path; day to day it is
four commands:

```bash
make env         # build the local env file from the Railway project
make deploy      # the control plane's two images
make template    # the Coder template
make e2e         # one workspace end to end, then delete it
```

[Operating a public demo](docs/operations.md) covers who gets in, what one
person can spend, and how to make the Railway project public without
showing a secret.

## What is in this repository

| Path | What it is |
|---|---|
| [`control-plane/coder/`](control-plane/coder/) | The Coder service's image: Coder, Terraform and the Modal client, each pinned, running as a user. |
| [`control-plane/gateway/`](control-plane/gateway/) | The AI gateway's image: LiteLLM pinned by digest, the models and their prices, and the hook that says whose each call is. |
| [`control-plane/langfuse/`](control-plane/langfuse/) | The trace store: Langfuse as six Railway services, deployed by one script. |
| [`template/`](template/) | The Coder template: `main.tf`, the workspace's gateway key (`gateway_key.py`), its sandbox and image (`modal_sandbox.py`). |
| [`template/sandbox/`](template/sandbox/) | What runs inside a workspace: boot, the gateway proxy, the egress boundary, the Report, the plans and the session tools. |
| [`scripts/`](scripts/) | For operators: the end-to-end check (`e2e.py`), ten simulated people (`fleet.py`), the gate (`access.py`), the local env file (`demo_env.py`), the public-project audit (`public_audit.py`). |
| [`tests/`](tests/) | Unit tests for the parts that decide something: limits, attribution, the allowlist, the audit. |
| [`examples/local-loop/`](examples/local-loop/) | The same loop on one laptop, with no platform at all: ten tickets, ten delivery records. Start here if the rest looks like a lot. |
| [`docs/`](docs/) | [Try it](docs/try-it.md) · [How it works](docs/how-it-works.md) · [Deploy](docs/deploy.md) · [Operate](docs/operations.md) · [Checks](docs/checks.md) · [Demo vs production](docs/demo-vs-production.md) · [Lessons](docs/lessons.md) |

## Is it checked?

`make check` lints and runs the unit tests; it needs only a checkout. `make
e2e` checks a deployment from outside, through public APIs: it creates a
workspace, lets three harnesses deliver a plan unattended, then verifies the
walls, the product, the bill in three places and the teardown.

**Last run: 2026-12-16, 37 of 38 checks in 310 seconds, $0.58 of model
spend**, after redeploying the control plane from this repository. The one
that failed is a finding, not a flake: two stopped workspaces from before
the move keep two old template versions usable. The record is
[`docs/runs/e2e-last-run.json`](docs/runs/e2e-last-run.json); what each
check means, and the honest edges of the result, are in
[Checks](docs/checks.md). Ten simulated people using it at once, and what
five rounds of that taught, are in [Lessons](docs/lessons.md).

## What this is not

A demo of a shape, not a product to install. It has one template, password
sign-in, path-based apps and an egress boundary that is a proxy, not a
network policy. [Demo vs production](docs/demo-vs-production.md) compares it
box by box with the architecture page and lists what a production build
adds. [Security](SECURITY.md) says what the walls here do and do not defend.

## Licence and credits

[Apache 2.0](LICENSE). Built on [Coder](https://github.com/coder/coder),
[LiteLLM](https://github.com/BerriAI/litellm),
[Langfuse](https://github.com/langfuse/langfuse), [Modal](https://modal.com)
and [Railway](https://railway.com); the product in the workspace is
[LibreChat](https://github.com/LibreChat-AI/LibreChat) (MIT). The design and
the practice behind it are [Scoreinforce](https://scoreinforce.com)'s.
[Contributions](CONTRIBUTING.md) are welcome.
