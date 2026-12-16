# Checks: one workspace end to end, and ten people at once

Two scripts check a deployment from a laptop, through public APIs only. Both
read their environment from `work/demo.env`, which `make env` builds from the
Railway project ([deploy.md](deploy.md#the-local-environment-file)).

## End-to-end check

[`scripts/e2e.py`](../scripts/e2e.py) follows one piece of work across all three parts, from a laptop,
through public APIs only (the Coder API, the workspace's report app behind
Coder's proxy, the gateway's admin API, Langfuse's public API):

```bash
make e2e                                   # creates a workspace, checks, deletes it
# or, to leave the workspace up afterwards:
set -a && . work/demo.env && set +a && python3 scripts/e2e.py --keep
```

It needs `CODER_URL`, `CODER_SESSION_TOKEN`, `GATEWAY_URL`,
`GATEWAY_MASTER_KEY`, `LANGFUSE_URL`, `LANGFUSE_PUBLIC_KEY` and
`LANGFUSE_SECRET_KEY`. A run takes five to six minutes and spends under a
dollar at the router. Its record goes to `work/e2e-last-run.json`, which is
not tracked; the published record of the hosted demo below is replaced only
on purpose, with `make e2e E2E_RECORD=docs/runs/e2e-last-run.json`.

It creates a workspace in **autonomous** run mode, which on start checks its
own walls (`session-check`), delivers its ticketed plan with nobody attached
(`session-deliver --all`: each ticket to a different harness, the script — not
the agent — runs the acceptance check, one retry with the failure fed back),
then checks the walls again. The script then reads the result from the
workspace's report, the matching spend from the gateway and the matching
traces from Langfuse, opens the product through Coder's proxy and signs in to
it, deletes the workspace, and checks that its key is gone and its traces are
not.

The same walk, as slides with screenshots of a run: [`getting-started/`](getting-started/index.html).

**Last run: 2026-12-16, 37 of 38 checks passed in 331 s** (record:
[`runs/e2e-last-run.json`](runs/e2e-last-run.json)), after the control plane
was redeployed from this repository, the workspace image rebuilt with its
versions pinned ([what is and what is not](deploy.md#moving-a-version)), and
four checks added that each try a door a review had found open:

| Part | What the run showed |
|---|---|
| Control plane | Coder v2.39.4, the gateway and Langfuse v3.227.1 answer. Sign-in is by password only: no GitHub or OIDC door. The gateway refuses an off-list model (403) and an over-budget key (`budget_exceeded`). A key made the way a workspace's is gets 403 on minting a key, deleting one, listing keys, reading the spend log and listing people, and can read its own record. **Failed: only the active template version can make a workspace.** Two old versions are still usable, kept by two stopped workspaces from before the move (`admin/lc-demo`, `demo/test`); 40 unused ones are archived. |
| A workspace | Agent connected 46 s after create. Its own key at the gateway: $5 per day, owner `deploy`, the template's four models, the route limit. Live checks 6/6: product, gateway key, allowlist, boundary, no provider route, no model key in any process's environment. |
| The plan, unattended | T1 by Claude Code (91 s, $0.25), T2 by Codex (27 s, $0.04), T3 by OpenCode (135 s, $0.22): each first round, on the real LibreChat checkout, each with its diff on the Report. Plan verdict PASS. 8 egress attempts denied and logged, 17 allowed. |
| The product and the page | LibreChat opens behind Coder's sign-in under the workspace's own path; its one account signs in and its models come through the gateway; all 10 buttons' icons load; OpenHands has a saved, active model profile that points at the workspace's proxy. |
| Intelligence | A call that asked not to be logged, asked by a header for its prompt to be blanked, claimed another user, named another trace to append to and tagged itself as another workspace's is in the trace store all the same, under its own key and no other, with its prompt readable. 33 calls in the gateway's spend log for the workspace's key, 31 of them with cost and all 31 with the prompt kept, in all three API shapes (Messages, Responses, Chat Completions). The workspace's Report, the gateway and Langfuse agree on $0.515 (to a hundredth of a cent). In Langfuse the 33 calls are 7 traces, the three deliveries' named claude, codex and opencode, each with its ticket, its owner and its workspace. |
| Teardown | Workspace deleted; its key revoked; its 33 traced calls still in Langfuse. |

The failed check is the reason the check exists. An old version of the
template is an old set of walls (those two reset a person's cap to the
template's default and know no workspace limit), and open-source Coder lets a
member create a workspace from any version that is not archived. A version
that a workspace still runs on cannot be archived. The fix is the owner's:
update or delete the two workspaces, run `make template`, run the check
again ([operations.md](operations.md#after-changing-a-wall)).

The first run on that day (34 checks then) failed one for another reason,
also worth knowing: [lessons.md](lessons.md#one-more-from-moving-the-code-to-its-own-repository).

Honest edges of that result:

- The check is driven without a shell in the workspace, so what it knows comes
  from the workspace's own report, the gateway's records and the trace store.
- The check's own rotation is Claude Code, Codex and OpenCode. Qwen Code, Pi
  and Prime Agent each delivered a whole plan unattended in the ten-person
  rounds below, not in this check.
- OpenHands: the docs used to say it was wired to the gateway. It was not.
  It takes its model from a saved profile, not from the environment, and its
  first screen asked for an OpenAI key. The workspace now saves that profile
  at boot and the check above verifies it. A conversation was held by hand in
  two workspaces (answered, traced as `openhands` under the owner); the check
  itself does not hold one. A conversation starts in a new, empty folder, not
  in the product checkout, and a first visit shows OpenHands' own first-run
  steps and its question about usage data.
- A call the gateway refuses before routing it (a model not on the key's
  list) is traced with the key's name but without its owner.
- Four of the buttons' logos are the makers' public images, loaded from
  another site; if that site is unreachable, those four fall back to
  initials.

## Ten people at once

[`scripts/fleet.py`](../scripts/fleet.py) plays ten people ([`scripts/fleet-personas.json`](../scripts/fleet-personas.json)):
each is a Coder user with a role, a brand, a plan, a harness, a model and a
budget, and each does what that person would do, through Coder's API as
themselves and their workspace's Report. The last round (2026-11-29, before
this repository was split out; record: [`runs/fleet-last-run.json`](runs/fleet-last-run.json); as a page:
[`runs/fleet-board.html`](runs/fleet-board.html)). It has not been run
again since: a round is ten workspaces and about five dollars.

| Person | Plan | Harness | Model | Tickets passing | Agent time | Spend |
|---|---|---|---|---|---|---|
| ava, marketing lead | whitelabel as "Aurora Assist", routing on | Claude Code | GLM 5.3 Flash for its small tickets | 3 of 3 | 369 s | $0.05 |
| ben, support engineer | features | Codex | Kimi K3.1 Pro | 3 of 3 | 622 s | $0.92 |
| chloe, frontend developer | frontend as "Helio Desk" | OpenCode | Kimi K3.1 Pro | 1 of 1 | 80 s | $0.15 |
| dan, platform engineer | baseline | Qwen Code | Qwen3.8 Max | 3 of 3 | 793 s | $1.04 |
| emma, brand designer | whitelabel as "Verde Help" | Pi | DeepSeek V4 Pro | 3 of 3 | 552 s | $0.18 |
| finn, backend developer | features | Prime Agent | Kimi K3.1 Pro | 3 of 3 | 618 s | $1.44 |
| gia, founder on a budget | whitelabel as "Pico Chat" | OpenCode | GLM 5.3 Flash | 3 of 3 | 324 s | $0.01 |
| hugo, operations | features, started by hand from the Report | Claude Code | DeepSeek V4 Pro | 3 of 3 | 243 s | $0.20 |
| iris, product manager | no plan; asked in plain words to rename the product and greet visitors | Claude Code | Kimi K3.1 Pro | request delivered, by a check written first | 368 s | $0.49 |
| jack, intern | baseline on a $0.15 budget | rotation | Kimi K3.1 Pro | 0 of 3: stopped at the budget wall | 81 s | $0.16 |

24 deliveries, 23 passed; $4.66 at the gateway; 76 traces; the workspace's
Report, the gateway's key and the trace store agree on spend for all ten. 84
calls were throttled by the provider and retried in the workspaces; none
cost a delivery.

It took four rounds and ten iterations to get there. A fifth round, six
people, then repeated the plain-words follow-ups on the final build: all 15
plan tickets passed, and six of seven requests passed, each judged by a check
its harness wrote before changing anything. The seventh spent $1.34 against a
check that could not pass. What broke, what was changed, and what is still
open: [lessons.md](lessons.md).
