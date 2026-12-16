# Ten people, five rounds: what the demo taught us

On 2026-11-29 the hosted demo was iterated ten times. The pressure came from a
simulation: ten people, each with their own Coder account, workspace, budgeted
gateway key and copy of the product, all working at once, four rounds in a
row. This file is what was seen, what was changed because of it, and what is
still open. Every number below was measured on the live deployment; the
last ten-person round's full record is [`runs/fleet-last-run.json`](runs/fleet-last-run.json),
and [`runs/fleet-board.html`](runs/fleet-board.html) is the same round as one page.

Two more iterations and a fifth, six-person round followed the same evening,
to close what the first write-up had left open: the plain-words follow-ups had
not been repeated on the final build, and nobody had held a conversation in
OpenHands. Both are below, marked as such.

## Who the ten were

Defined in [`fleet-personas.json`](../scripts/fleet-personas.json), driven by
[`fleet.py`](../scripts/fleet.py) through the same doors a person uses: Coder's API as
that user, and each workspace's Report behind Coder's proxy.

| Person | Role | What they wanted | Harness | Model |
|---|---|---|---|---|
| ava | Marketing lead | The product under the brand "Aurora Assist" (whitelabel plan), small tickets on the small model | Claude Code | Kimi K3.1 Pro, routing on |
| ben | Support engineer | Three backend features (features plan) | Codex | Kimi K3.1 Pro |
| chloe | Frontend developer | A sign-in page that says "Sign in to Helio Desk": a client change that needs a rebuild | OpenCode | Kimi K3.1 Pro |
| dan | Platform engineer | Notes, a smoke test and a stack document (baseline plan) | Qwen Code | Qwen3.8 Max |
| emma | Brand designer | The product under the brand "Verde Help" | Pi | DeepSeek V4 Pro |
| finn | Backend developer | The three backend features | Prime Agent | Kimi K3.1 Pro |
| gia | Founder on a budget | The product under the brand "Pico Chat", on the cheapest model | OpenCode | GLM 5.3 Flash |
| hugo | Operations | The three backend features, started by hand from the Report | Claude Code | DeepSeek V4 Pro |
| iris | Product manager, not an engineer | No plan: "Call the product Iris Notes everywhere a visitor can see its name, and greet every visitor with a banner" | Claude Code | Kimi K3.1 Pro |
| jack | Intern | The baseline plan on a $0.15 budget, to meet the wall | rotation | Kimi K3.1 Pro |

In round 2, five of them also asked for a follow-up change in plain words on
their Report (a banner text, a new endpoint, a document, a help link, a
privacy link). In round 5, six did: the same five and emma (a logo colour).

## The five rounds

| Round | Build | Plan tickets passing at the end | Deliveries | Spend | What it showed |
|---|---|---|---|---|---|
| 1 | iteration 2 | 12 of 25 | 26, 8 failed | $4.57 | Our restart helper killed the agent; the budget wall held but the run kept trying; one harness hung |
| 2 | iteration 3 | 20 of 25 | 27, 3 failed | $6.37 | The provider throttled one harness; the same harness hung again; requests now get a check first |
| 3 | iteration 6 | 14 of 22 (one person did not start theirs) | 20, 5 failed | $2.70 | Throttling got worse and the gateway's retries did not absorb it; routing cut a plan's cost by 86% |
| 4 | iteration 8 | 22 of 25: every ticket of everyone but the $0.15 intern | 24, 23 passed | $4.66 | 84 throttled calls retried in the workspaces, none lost; report, gateway and trace store agree for 10 of 10 workspaces |
| 5 | iteration 11, six people | 15 of 15 on delivery; 14 of 15 at the end, because a person's follow-up replaced the banner an earlier ticket had put there | 22, 21 passed | $6.89 | Six of seven plain-words requests passed, each judged by a check its harness wrote first; the seventh spent $1.34 against a check that could not pass |

The one delivery that did not pass in round 4 is the intern's: the gateway
refused his calls at $0.16 of $0.15, and the run stopped there and said why.
The one in round 5 is a request whose own check was wrong (lesson 3).

## The first ten iterations

Each is something seen on the live demo, the change it led to, and the proof
that the change held.

1. **A product you can open.** The LibreChat button showed a spinner for
   ever: the product assumes it sits at the root of a site, and Coder serves
   a workspace's apps under a path. The workspace now tells the product its
   own address, so it opens behind Coder's sign-in with no public address;
   each workspace creates one product account (shown on its Report) and
   closes registration; and the product's chat goes through the workspace's
   gateway key like every harness. In the same step the workspace gained a
   plan, a brand, a choice of harnesses and a plain-words request as
   parameters, and a new Report. Proof: signed in and chatted in a browser
   through Coder's proxy; the first whitelabel plan passed 3 of 3.
2. **A logo on every button, and a chat that answers.** Three harnesses had
   a generic terminal icon and three other buttons pointed at icons that do
   not exist. The first chat said "Unable to load this chat's model". And a
   ticket's cost showed up on the next ticket, because the gateway wrote a
   key's spend 16 to 24 seconds after the call. Now every button has an icon,
   a new chat starts on the workspace's model, and the gateway writes spend
   every few seconds.
3. **After round 1: stop killing the agent.** Two different harnesses failed
   the same ticket the same way and left the product down. The cause was
   ours: `session-restart` stopped every process whose command line mentioned
   the server's file, and a harness's command line holds its prompt, which
   mentioned that file. It now stops exactly the product. Also from round 1:
   a run stops at the budget wall (it had tried six more deliveries against a
   closed door), each delivery is one trace (a whole workspace had been
   landing in one), and a plain-words request gets an acceptance check
   written before anything is changed (see lesson 3). Proof: in round 2 both
   harnesses passed the ticket that had "failed".
4. **After round 2: a harness that waits for ever.** Pi sat on one ticket for
   the full time limit, twice: it had run a script that asks questions, and
   nobody answers. The prompt now says nobody is at the keyboard, the limit
   is ten minutes, and at the limit everything the harness started is stopped
   with it. Proof: Pi passed its whole plan in rounds 3 and 4.
5. **Logos anyone can load.** Served from inside the workspace, four logos
   were broken images for everyone but the workspace's owner: Coder does not
   let even an admin open another person's workspace app. They are now the
   makers' own public logo images.
6. **Routing by ticket.** The same three-ticket whitelabel plan cost 21 to 29
   cents on the default model and about 2 cents on the small one, first round
   either way. A plan can now mark tickets as small, and a workspace with
   routing on sends those to the small model. Proof: ava's plan went from
   $0.21 (round 2) to $0.03 (round 3) and $0.05 (round 4), still 3 of 3.
7. **The Report, read with real data on it.** A long check squeezed the
   numbers beside it. A ticket's record now opens in a row of its own, each
   table ends with totals, and the page says how many calls the provider
   throttled.
8. **After round 3: the provider throttles the fleet's one key.** Four
   deliveries failed on the two workspaces doing backend features; in the
   logs that were read, the router had answered 429 and the harness had
   given up after two or three quick tries. The gateway's built-in retries
   did not help. Each workspace's proxy now waits and retries a throttled call
   itself, up to about a minute, before the harness is told anything. A
   second fault hid behind this one: a throttled run was labelled "over
   budget" because its log held the word, and was stopped early; that is now
   decided by asking the gateway. Proof: round 4 had 84 throttled calls, all
   retried, no delivery lost.
9. **The check covers what was added.** `e2e.py` grew from 28 to 33 checks:
   the product opens behind Coder under the workspace's path, its account
   signs in, every button's icon loads, each delivery has a cost and a diff,
   and each trace names its owner, workspace, harness and ticket. Last run:
   33 of 33 in 196 s (34 since iteration 12).
10. **One page for the whole fleet.** `fleet.py board` turns a collected
    round into a single page: who asked for what, who delivered it, how long
    it took, what it cost, and the same deliveries by harness and by model.

## Two more, after the write-up

11. **A harness may not bend the product to its check.** In round 2 one
    harness changed the product's API so that the check it had written could
    pass. The request prompt now says to check only what the product already
    lets anyone observe, and the delivery prompt says never to change the
    product, or the check, only to make the check pass. Round 5 ran on this
    build: the request that was misread in round 2 ("change the welcome
    banner") got the right check this time (the public banner's exact text).
    That is one round, and a rule in a prompt, not a wall. One request, a new
    endpoint, touched seven files; why was not read before its workspace was
    deleted.
12. **OpenHands was never on the gateway.** Its button opened, and the
    README of the time said it used the workspace's proxy. Holding a
    conversation showed otherwise: its first screen asked for an OpenAI key.
    OpenHands takes its model from a saved profile, not from the environment
    variables the workspace was giving it. The workspace now saves a profile
    called `gateway` at boot, pointed at its own proxy, and makes it the
    active one. Proof: in a fresh workspace, with nothing typed, a
    conversation answered; its calls are in the trace store as `openhands`
    under the workspace's owner; and `e2e.py` checks the profile (34 of 34
    in 201 s).

## One more, from walking the try-it steps

13. **A ticket's hint has to be true.** On 2026-11-30 the "Try it" steps
    (now [try-it.md](try-it.md)) were walked as written, to check them before handing them over.
    The plan passed 3 of 3 for 3 cents, but the banner ticket took OpenCode
    two rounds and 653 seconds: the ticket said the product's banner script
    "can run without asking questions", and with no end date it asks for
    one. The harness waited at that prompt until the ten-minute limit, then
    piped it an empty line on the retry. The ticket now says so. Proof, one
    run: the same harness on the same model delivered the same ticket in 19
    seconds, first round, and the whole plan in 70. Our own text had cost
    ten minutes; the limit and the retry are what turned that into a slow
    pass instead of a failure.

## One more, from moving the code to its own repository

14. **A pin is not a pin until the resolver is pinned.** On 2026-12-16 the
    control plane was redeployed from this repository and the end-to-end
    check was run against it: 33 of 34. The one failure was the OpenHands
    profile, which could no longer be saved; the server failed while
    encrypting the profile's key. Nothing in the workspace image had been
    touched since November. But the canvas starts its two Python servers
    through `uvx`, which resolves their dependencies again at every boot. The
    two servers were pinned; what they depend on was not, and a release in
    between broke them. `UV_EXCLUDE_NEWER` now freezes that resolution at the
    day the stack was last tested: the image records the date and the boot
    script reads it. With that in, everything else in the image that floated
    was written down too: the Node base image, the product's commit, five of
    the harnesses and the canvas, each in one place at the top of
    `template/modal_sandbox.py`. Proof: on the rebuilt image, 34 of 34 in
    322 s. The check found this on a day when nothing had been changed, which
    is the reason to run it on such days.

## One more, from recording the demo

15. **Say which thing you mean.** The walk-through's request used to read
    "make the welcome banner say the office is closed on Friday". Recording
    the video, Claude Code on the large model took 836 seconds, two rounds
    and $1.34 over it. It passed, but only after working out which banner:
    LibreChat has a welcome line in its configuration file and a banner
    record in its database, and the plan's own ticket had set the second.
    The same wish, written as a person looking at the screen would say it
    ("The banner at the top says Welcome to Aurora Assist. Make it also say
    the office is closed on Friday."), went to the small model and was
    delivered in 56 to 126 seconds for two to five cents, four times out of
    four, and left the plan's banner ticket passing. Most of the cost of the
    first wording was the agent finding out what was meant. The Report's
    example and the walk-through now use the second.

## Three more, from a review before publishing

16. **A wall nobody tried is not a wall.** Three doors were open, and every
    check passed, because no check tried them. A workspace's gateway key
    could call the gateway's admin routes: it could mint itself a second key
    with no budget and no model list, and read everyone's spend. A caller
    could ask not to be logged, hide its prompt, or append to someone else's
    trace, by saying so in its request. And 38 old versions of the template
    were still usable by any member, with the walls they had when they were
    pushed: most were from before a person had a workspace limit, and the
    oldest 21 took the router's key as a template variable. All three are closed
    (`KEY_ROUTES` on every key; the gateway's hook removes what a caller
    says about its own trace; `make template` archives unused versions), and
    `make e2e` now tries each door instead of trusting it: 34 checks became
    38. One of the four failed as soon as it was strict, on two forgotten
    workspaces: see [checks.md](checks.md).

    And closing a door once is not knowing it is closed. A second review,
    after the fix, found two more ways into the same room: a request header
    that blanks the prompt in the trace, and tags in the request's body,
    which filed a call under another workspace's name. Both worked against
    the live gateway. The gateway's own setting against a caller's tags
    refuses them in a header and lets them through in the body. The check
    now sends one call that tries all of them at once.
17. **Taking access away must fail closed.** The first `revoke` asked the
    gateway for a person's keys and read any answer but 200 as "this person
    has no keys". A gateway that was down for a second would have left every
    key working and printed success. It now suspends the account first, sets
    the person's budget and workspace limit to zero so that a key that turns
    up later is worth nothing, tries every remaining step, and says which one
    failed. The same rule went into deleting a workspace: the delete stops
    if the gateway cannot confirm that the key is gone.
18. **Before a project is public, read its logs as a stranger.** Railway
    shows a public project's deploy logs to anyone with the link. `make
    audit` read 259,035 lines of them for each of the 39 secret values the
    project holds, as they are and encoded, and found none. It also found
    what is not a secret and is not ours either: in a month of the log
    stream, 787 lines with an email address and 204 with a visitor's IP
    address, written by Coder's own audit trail. So the audit fails on those
    too until someone decides that viewers may see them.

## What we learned

**About the platform**

1. **When two harnesses fail the same ticket the same way, suspect the
   platform.** It was our helper, not the agents.
2. **A verdict has to be computed, not remembered.** When the product went
   down, two tickets that had passed turned back to open on their own. That
   is the property working. Round 5 showed it between two requests: ava's
   plan put up a banner welcoming visitors to Aurora Assist, her follow-up
   asked for the banner to say the office is closed on Friday, and the
   earlier ticket went back to open the moment the follow-up passed. Nobody
   had to notice that the two wishes disagree; the Report shows it.
3. **A health check is not an acceptance check.** Asked to "change the
   welcome banner", a harness changed the welcome text instead; the product
   still ran, so the request "passed". Now the harness writes the check
   first and it must fail before the change. In round 2 this worked for four
   requests of five. It did not prevent the misreading (the same harness
   wrote a check for the welcome text), but it made it readable in one
   glance, before anyone trusted the result. Two things to know about it:
   one harness changed the product's API so that its own check could pass
   (three files and $1.14 for a one-line request), and the small model wrote
   no check at all. It is also dear: requests with a check written first
   cost $0.42 to $1.14 each on Kimi K3.1 Pro, where the same harness and
   model did each whitelabel ticket, whose check was given, for $0.06 to
   $0.08.

   Round 5 repeated it on the final build with seven requests. The six
   checks that were read had each been written by the harness, the small
   model's included; six requests passed first round, for $0.07 (GLM 5.3
   Flash) to $1.06. The seventh shows the limit of
   "it must fail first": Pi wrote a check that fails whatever the logo looks
   like (its last line returns failure when nothing is wrong), so it failed
   first, as required, and could never pass. Pi made the change, was judged
   by that check twice, and ran out its time: 23 minutes and $1.34 for a
   two-line edit. A check that fails before the change has not been shown
   able to pass after it.
4. **One provider key is one rate limit for everyone.** Ten workspaces
   starting together are throttled. Waiting and retrying close to the caller
   fixed the failures, at the price of time: the same ticket took 23 seconds
   in round 3 and 143 in round 4, when its calls were being held and
   retried.
5. **The budget wall holds, a little late.** The gateway counts a call after
   it lands, so the $0.15 budget ended between $0.15 and $0.20.
6. **Three numbers that must agree, do.** After the gateway began writing
   spend every few seconds, each workspace's Report, the gateway's key and
   the trace store showed the same spend: 10 of 10 workspaces in round 4,
   6 of 6 in round 5. In the trace store every delivery, check, chat and
   OpenHands call names its owner and workspace. The exception is a call the
   gateway refuses before routing it (a model that is not on the key's
   list): its trace carries the key's name but no owner. Each workspace
   makes such a call on purpose every time it tests its own wall.
7. **Coder, specifically.** An app icon is a URL of at most 256 characters.
   An admin cannot open another person's workspace app. A product that can
   be told its base path can be served under Coder's proxy, behind Coder's
   sign-in.

**About harnesses and models**

8. **All six harnesses deliver, hosted.** Qwen Code, Pi and Prime Agent had
   only been tried locally before; each now passed a whole plan, unattended.
   Round 4, per delivery: Claude Code 132 s and $0.11, OpenCode 101 s and
   $0.04, Codex 207 s and $0.31, Qwen Code 264 s and $0.35, Pi 184 s and
   $0.06, Prime Agent 206 s and $0.48. They had different tickets and
   models, so this is a record, not a ranking.
9. **The model is the biggest cost lever.** Per delivery in round 4: GLM 5.3
   Flash $0.011, DeepSeek V4 Pro $0.063, Kimi K3.1 Pro $0.35, Qwen3.8 Max
   $0.35.
10. **Harnesses differ in what they do when nobody is there.** One asks
    before reading a file and quits when nobody answers (OpenCode, found
    earlier); one waits for ever on a command that asks questions (Pi); one
    gives up on the second 429 (Codex). The platform has to absorb each.
11. **Qwen Code tries to call out far more than the others.** The egress
    boundary refused 75 of its connections in round 1 and 146 in round 4;
    the other harnesses' workspaces had 2 to 17.
12. **A client change with a rebuild went through first time.** Chloe's
    ticket (change a string, rebuild the client, restart) passed in 47 to
    105 seconds for $0.15 to $0.25, in all four rounds.

## What is still open

- Nobody approves a request's check before work starts, and nothing tests
  that a check can pass. A wrong check costs the whole retry budget (round
  5: $1.34). The rule against bending the product to the check is a line in
  a prompt.
- An OpenHands conversation starts in a new, empty folder, not in the
  product checkout, and a first visit still shows OpenHands' own first-run
  steps (skip them) and its question about usage data. Its page is reached
  at the sandbox's own public address, not behind Coder's sign-in.
- A call the gateway refuses outright is traced without its owner.
- There is no fair share between workspaces: one busy workspace can use up
  the provider's rate limit for the others. A limit per key at the gateway,
  or a second provider key, would be the next step.
- A stop still ends the sandbox; uncommitted work does not survive it.
- Two old versions of the template are still usable on the hosted demo: two
  stopped workspaces from before the move keep them, and open-source Coder
  cannot require the active version. `make e2e` fails on it until they are
  updated or deleted.
- The ten simulated users (`sim-…`) still exist in Coder, with no
  workspaces. The local file with their passwords was not carried over when
  the code moved here, so before another round an owner has to reset them,
  or delete the ten and let `fleet.py users` create them again.
- Not everything is pinned. In the workspace image: Prime Agent (its
  installer takes no version), MongoDB within its 7.0 series, `uv` itself,
  the build helper `unrun`, the distribution's packages, and Meilisearch
  within 1.12. In the control plane: Langfuse within its major version 3,
  ClickHouse within 24.12, Postgres within 17. The Report lists what a
  workspace really has, so a drift there shows on the day it happens.
- The image downloads the OpenHands servers' dependencies when it is built,
  but a boot still fetches them again: 24 wheels for each server, about four
  seconds. With the date frozen they are the same wheels every time.

## What it cost

The four ten-person rounds spent $18.30 at the router ($4.57, $6.37, $2.70,
$4.66) and the fifth, six-person round $6.89; with the single-workspace
tests and the end-to-end runs, about $27 for the day. The next day's
end-to-end run, try-it walk and its re-run added about a dollar.

## Run it again

```bash
set -a && . work/demo.env && set +a   # the seven values e2e.py needs
export FLEET_LOGINS=work/fleet-logins.json   # where the simulated users' passwords are kept; gitignored
python3 scripts/fleet.py users          # once
python3 scripts/fleet.py up             # ten workspaces
python3 scripts/fleet.py watch          # until every run is finished
python3 scripts/fleet.py deliver hugo   # the person who drives by hand
python3 scripts/fleet.py ask            # the plain-words follow-ups
python3 scripts/fleet.py collect --out docs/runs/fleet-last-run.json
python3 scripts/fleet.py board docs/runs/fleet-last-run.json --out docs/runs/fleet-board.html
python3 scripts/fleet.py down
```
