# Security

## Reporting a problem

Please do not open a public issue for a vulnerability. Use GitHub's private
reporting: on this repository, **Security**, then **Report a vulnerability**.
If that is not available to you, write through the contact form at
<https://scoreinforce.com/#contact> and say only that you have a security
report; you will get an address to send the details to.

Useful in a report: what you did, what you expected, what happened, and
whether it concerns the code here or the hosted demo.

## What is in scope

- The code in this repository.
- The hosted demo: its three public front doors (Coder, the gateway, the
  trace store) and what a workspace can reach.

Especially welcome: a way for one workspace to read another's key, spend or
traces; a way to reach a model provider around the gateway; a way past a
budget or a workspace limit; a secret readable in a public log.

Out of scope: denial of service, anything that needs an owner's login, and
findings in Coder, LiteLLM, Langfuse, Modal or Railway themselves, which
belong with those projects.

## What this deployment does and does not defend

It is a demo of an architecture, not a hardened product. Read
[docs/demo-vs-production.md](docs/demo-vs-production.md) before relying on
any wall here. In particular:

- Workspace apps are served under paths of the dashboard's own origin, which
  Coder warns about: a page an agent wrote runs in the same origin as the
  dashboard, with the session of whoever opens it. So an owner does not open
  workspace apps, their own included; they do the walk as a member (one
  `access.py invite`) and keep the owner account for operating. A production
  deployment uses wildcard subdomains.
- OpenHands is the one app that is not behind Coder's sign-in. Its UI needs
  to be served from the root of an address, so the workspace's button
  redirects to the sandbox's own public address at Modal. That address is
  long and random and is shown only to the workspace's owner, but whoever
  has it needs no login, for as long as the sandbox runs.
- The egress boundary is an allowlist proxy inside the sandbox. It stops an
  agent that plays by the environment it is given; it is not a network
  policy enforced from outside the sandbox.
- A workspace's gateway key is inside its sandbox, held by the workspace's
  proxy and kept out of the harnesses' environment. A person or an agent
  that goes looking for it there can find it. What limits the damage is the
  key itself: its budget, its list of models, and the routes it may call
  (model calls and its own record; none of the gateway's admin routes).
- A budget is checked before a call and charged after it. Calls in flight
  when it runs out are completed, and nothing limits how many run at once:
  there is no rate limit per key. The overshoot is small for one agent and
  grows with the number of calls made in parallel.
- An old version of the template is an old set of walls, and a member can
  create a workspace from any version that is not archived, by naming it.
  Coder's "require active version" closes this, and it is a Premium setting.
  Here `make template` archives the unused versions after every push, and
  `make e2e` fails while any old version is still usable. A version that a
  workspace still runs on cannot be archived until that workspace is updated
  or deleted.
- Sign-in is by password, for invited people only. There is no SSO.

## Keys

No secret is stored in this repository. Each one lives in a service
variable of the Railway project. If you find one anywhere else (a file, a
commit, a log, a screenshot), that is a vulnerability: please report it.
