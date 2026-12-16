# Coder reference architecture

[![ci](https://github.com/kyryl-opens-ml/coder-reference-architecture/actions/workflows/ci.yml/badge.svg)](https://github.com/kyryl-opens-ml/coder-reference-architecture/actions/workflows/ci.yml)

Coding agents for a whole team: a workspace per task, a model key per
workspace, a bill per person. This is the working code behind
[scoreinforce.com/coder-reference-architecture](https://scoreinforce.com/coder-reference-architecture/).

[![The hosted demo: create a workspace, three agents deliver its plan, read the bill](docs/demo/preview.gif)](docs/demo/demo.mp4)

**[Watch the 90-second video](docs/demo/demo.mp4)** · **[Try the hosted demo](#the-hosted-demo)** · **[Run your own](#run-your-own)**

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

The control plane runs on [Railway](https://railway.com), every workspace is
its own [Modal](https://modal.com) Sandbox, and the models come from one
inference router that only the gateway can reach.
[How it works](docs/how-it-works.md) follows one model call across all three.

## What you see

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/getting-started/shots/02-workspace.jpg"><img src="docs/getting-started/shots/02-workspace.jpg" alt="A Coder workspace page: one button per agent and tool, and a live row of plan progress, spend and denied egress"></a>
      <br><b>A workspace.</b> Six agents and the product, one click each.
    </td>
    <td width="50%" valign="top">
      <a href="docs/getting-started/shots/05-product-chat.jpg"><img src="docs/getting-started/shots/05-product-chat.jpg" alt="LibreChat running in the workspace under the brand the agents gave it, answering through the gateway"></a>
      <br><b>The product.</b> A running copy that the agents change.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <a href="docs/getting-started/shots/03-report-top.jpg"><img src="docs/getting-started/shots/03-report-top.jpg" alt="The workspace Report: plan verdict PASS, six of six live checks, model spend against the budget, four egress attempts denied"></a>
      <br><b>The Report.</b> Verdict, spend and refused egress on one page.
    </td>
    <td valign="top">
      <a href="docs/getting-started/shots/04-report-plan.jpg"><img src="docs/getting-started/shots/04-report-plan.jpg" alt="The plan in the Report: three tickets, each with PASS, the agent and model that delivered it, its time and its cost"></a>
      <br><b>The plan.</b> Who delivered each ticket, on which model, for how much.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <a href="docs/getting-started/shots/09-gateway-keys.jpg"><img src="docs/getting-started/shots/09-gateway-keys.jpg" alt="The AI gateway's key list: one key per workspace, each with its owner and its spend against a daily budget"></a>
      <br><b>The gateway.</b> A key and a daily budget per workspace.
    </td>
    <td valign="top">
      <a href="docs/getting-started/shots/11-traces.jpg"><img src="docs/getting-started/shots/11-traces.jpg" alt="The trace store: every model call listed with the agent that made it, its input and its output"></a>
      <br><b>The traces.</b> Every model call, kept after the workspace is gone.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <a href="docs/getting-started/shots/08-workspaces.jpg"><img src="docs/getting-started/shots/08-workspaces.jpg" alt="Coder's workspace list: one running workspace per person, all from the same template"></a>
      <br><b>The team.</b> One template, a sandbox per person.
    </td>
    <td valign="top">
      <a href="docs/getting-started/shots/13-fleet-board.jpg"><img src="docs/getting-started/shots/13-fleet-board.jpg" alt="The fleet board: ten simulated people, their deliveries, agent time and model spend, with a verdict per person"></a>
      <br><b>The fleet.</b> Ten simulated people at once: deliveries, time, spend.
    </td>
  </tr>
</table>

| More to open | |
|---|---|
| [The video](docs/demo/demo.mp4) | 90 seconds from the hosted demo ([how it is recorded](docs/demo/README.md)). |
| [The walk as slides](docs/getting-started/index.html) | A [screenshot](docs/getting-started/shots/) of every step. Open the file in a browser. |
| [An end-to-end record](docs/runs/e2e-last-run.json) | 38 checks on one workspace, each with what it saw. |
| [The fleet board](docs/runs/fleet-board.html) | Ten simulated people on one page. Open the file in a browser. |
| [Ten delivery records](examples/local-loop/deliveries/) | The loop on one laptop: a ticket, a diff and a proof each. |

## What makes it safe to share

| | |
|---|---|
| **A key per workspace** | A daily budget, a model allowlist and a cap per person. The provider's key lives only in the gateway. |
| **An egress boundary** | Agents reach an allowlist of hosts. A direct call to a model provider is refused and logged. |
| **A check the agent does not run** | The workspace runs each ticket's acceptance check, not the agent. |
| **A gate** | Invitation only, with a spend cap and a workspace limit per person. |

## The hosted demo

| | |
|---|---|
| Coder | <https://coder-production-482595f1.up.railway.app> |
| The control plane | [the Railway project](https://railway.com/project/573b31fa-3637-4b60-92db-b79ab515e993), read-only |
| A login | [ask for one](https://scoreinforce.com/#contact): $5 of model spend a day and two workspaces |

With a login, [Try it](docs/try-it.md) is ten minutes in a browser.

## Run your own

You need a Railway project, a Modal account and a key for an inference
router. [Deploy your own](docs/deploy.md) is the whole path. Day to day:

```bash
make env         # build the local env file from the Railway project
make deploy      # the control plane's two images
make template    # the Coder template
make e2e         # one workspace end to end, then delete it
make check       # lint and unit tests, from a checkout alone
```

## In this repository

| Path | What it is |
|---|---|
| [`control-plane/`](control-plane/) | What runs on Railway: [Coder](control-plane/coder/), the [AI gateway](control-plane/gateway/), the [trace store](control-plane/langfuse/). |
| [`template/`](template/) | The Coder template, and [what runs inside a workspace](template/sandbox/). |
| [`scripts/`](scripts/) | The end-to-end check, the simulated fleet, the gate, the public-project audit. |
| [`tests/`](tests/) | Unit tests for the parts that decide something: limits, attribution, the allowlist. |
| [`examples/local-loop/`](examples/local-loop/) | The loop on one laptop, with no platform. Start here. |
| [`docs/`](docs/) | [Try it](docs/try-it.md) · [How it works](docs/how-it-works.md) · [Deploy](docs/deploy.md) · [Operate](docs/operations.md) · [Checks](docs/checks.md) · [Demo vs production](docs/demo-vs-production.md) · [Lessons](docs/lessons.md) |

## Scope

A demo of a shape, not a product to install.
[Demo vs production](docs/demo-vs-production.md) lists what a production
build adds, and [Security](SECURITY.md) says what the walls here do and do
not defend.

## Licence

[Apache 2.0](LICENSE). Built on [Coder](https://github.com/coder/coder),
[LiteLLM](https://github.com/BerriAI/litellm),
[Langfuse](https://github.com/langfuse/langfuse), [Modal](https://modal.com)
and [Railway](https://railway.com); the product in the workspace is
[LibreChat](https://github.com/LibreChat-AI/LibreChat) (MIT). The design and
the practice behind it are [Scoreinforce](https://scoreinforce.com)'s.
[Contributions](CONTRIBUTING.md) are welcome.
