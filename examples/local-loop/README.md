# The loop on one laptop

The smallest version of what the rest of this repository runs at scale: a
ticket, an agent, a proof the agent does not control, and a delivery record.
No control plane, no gateway, no sandbox. One checkout of
[LibreChat](https://github.com/LibreChat-AI/LibreChat) (about 8,000 files,
none of them written for agents), ten tickets, sessions one at a time.

Read this first if the full platform looks like a lot. Everything it adds
(a workspace per task, a key per workspace, an egress boundary, a trace per
delivery) is this loop made safe for many people at once.

## The loop

```
ticket ─▶ agent (file tools only, no shell) ─▶ proof (the ticket's Jest command)
              ▲                                      │ fail: output fed back, one retry
              └──────────────────────────────────────┘
          pass ─▶ commit on session/<ticket> ─▶ delivery record (log · diff · proof · verdict)
```

- **Template** ([`template/template.yaml`](template/template.yaml),
  [`template/contract.md`](template/contract.md)): what a team writes once.
  The repo, the stack, the agents, the model, the proof, the rules. The
  YAML is the description; the script below reads the contract and carries
  the same settings at its top.
- **Tickets** ([`tickets/`](tickets/)): ten small, real backlog items.
  Hardening an untested utility, new tested utilities, edge cases for
  existing specs, one docs ticket. Each names its own proof command.
- **Sessions** ([`bin/session`](bin/session)): branch, agent, proof, one
  round of feedback on failure, commit, record. The agent gets file tools
  only; the script runs the proof, and the verdict records the commit it ran
  on.
- **Inference**: Claude Code as the harness, pointed at an inference router
  (`https://api.you.com`, `kimi-k3.1-pro`). Here the harness is handed the
  router's key directly, from your shell. The hosted demo puts a gateway in
  between, so a workspace never holds it.

## Run it

```sh
# needs: node 20+, git, Claude Code, a you.com API key
cd examples/local-loop
git clone --depth 1 https://github.com/LibreChat-AI/LibreChat.git work/LibreChat
(cd work/LibreChat && npm ci)
export YDC_API_KEY=…          # work/ and *.env are gitignored
bin/session 01-handle-text-hardening.md
bin/results                   # rewrites the table below from deliveries/ (needs jq)
```

Both write into the checkout: a session replaces that ticket's folder under
`deliveries/`, and `bin/results` rewrites the table in this file. `git diff`
then shows your run against the recorded one; `git checkout -- .` puts the
record back.

## Results

<!-- RESULTS -->
| # | Ticket | Verdict | Rounds | Files changed | Branch |
|---|--------|---------|--------|---------------|--------|
| 01 | handle text hardening | **PASS** | 2 | 2 | `session/01-handle-text-hardening` |
| 02 | mask secret util | **PASS** | 1 | 3 | `session/02-mask-secret-util` |
| 03 | truncate label data provider | **PASS** | 1 | 3 | `session/03-truncate-label-data-provider` |
| 04 | format latency client | **PASS** | 1 | 3 | `session/04-format-latency-client` |
| 05 | build tree spec | **PASS** | 2 | 1 | `session/05-build-tree-spec` |
| 06 | convos spec edges | **PASS** | 2 | 2 | `session/06-convos-spec-edges` |
| 07 | balance spec edges | **PASS** | 1 | 1 | `session/07-balance-spec-edges` |
| 08 | tokens spec edges | **PASS** | 2 | 1 | `session/08-tokens-spec-edges` |
| 09 | files spec edges | **PASS** | 1 | 1 | `session/09-files-spec-edges` |
| 10 | dev testing docs | **PASS** | 1 | 1 | `session/10-dev-testing-docs` |

Ten of ten pass: six in the first round, four after the one round of
feedback. Session 06 is the one to read. Its new edge-case test exposed a
real bug in `client/src/utils/convos.ts` (`parseISO` on an invalid date
returns `Invalid Date` and silently broke conversation grouping), and the
agent shipped the minimal guard with the test that proves it.

Each row can be checked in [`deliveries/<ticket>/`](deliveries/): the exact
prompt, the agent's full log, the proof's output, the diff, and the commit
the verdict is tied to. The records are kept as they were written; the only
edit is that absolute paths in three lint logs are shortened to
`work/LibreChat/`.

## The same template on Coder

[`template/coder/main.tf`](template/coder/main.tf) is the first step
towards the hosted demo, kept as a record and not as something to follow:
the same template as a Coder template for a local Coder (`coder server`, a
Postgres container, Docker Desktop on an arm64 Mac). It declares a workspace
whose buttons are the product, four harnesses, the Agent Vault, a report and
a terminal, and clones the checkout on boot. What answers behind each button
was started by hand for these screenshots; the template that starts
everything itself is [`template/`](../../template/) at the top of this
repository.

![Coder's Templates page with the session template](assets/coder-templates.png)

![A workspace: the Agent Vault and four harnesses as one-click apps](assets/coder-workspace.png)

The product runs too: MongoDB in Docker, `npm run frontend` once, `npm run
backend:dev`, and LibreChat serves on `:3080` with the router as a custom
endpoint, so the product the sessions change is answered by the same
inference the agents use.

![LibreChat running locally, answered through the router](assets/librechat-chat.png)

![The endpoint picker, with the router beside the built-in providers](assets/librechat-endpoints.png)

## What this shows, and what it leaves out

**Shows**: agents close the loop on a codebase they have never seen. They
find its conventions, write code and tests that pass the repository's own
suites, and recover from a failed proof when the failure is fed back.

**Leaves out**: everything that makes it safe to hand to many people. A
running copy of the product per workspace, live checks against it, a budget
per workspace, an egress log, attribution of every model call. That is the
[rest of this repository](../../README.md).

## Licences

LibreChat is MIT-licensed. The diffs in `deliveries/` are example changes
made on local branches, shown here as records; they are not upstream
contributions.
