# Try it: ten minutes in a browser

A walk through one workspace, from an empty form to a delivered plan, a
change asked for in plain words, and the bill. On the hosted demo you need a
login ([ask for one](../README.md#the-hosted-demo)); on your own deployment
you are the owner. Walked as written on 2026-11-30: the plan cost 3 cents at
the router and the request in step 6 cost 29.

1. **Sign in to Coder** and go to Templates, `librechat-modal`, Create
   Workspace.
2. **Say what the workspace is for.** A name, then for a first look:
   Plan *Whitelabel*, Brand anything you like ("Aurora Assist"), Run mode
   *Autonomous*, Model routing *On*, budget 3. Leave the rest: Claude
   Code, Codex and OpenCode then take one ticket each. Create.
3. **Watch the workspace page.** The agent connects in about ten seconds.
   Every button has its maker's logo; the row under them is live: Plan
   progress, Plan verdict, LLM spend against the budget, Egress denied. With
   nobody attached, each ticket takes about half a minute on the small
   model; the plan is done about two minutes after the workspace starts.
4. **Open Report.** The plan, and for each ticket who delivered it, on which
   model, how long, for how much, the check that judged it and the diff.
5. **Open the product.** On the Report, under "The product", press *Open it
   signed in*: LibreChat opens under your brand's name, with its logo and a
   welcome banner. Chat; the answer comes through the workspace's own gateway
   key. (The product's own email and password are on the Report too, the
   password behind a *show* link, if you would rather type them.)
6. **Ask for a change in plain words**, in the Report's box: "The banner at
   the top says Welcome to Aurora Assist. Make it also say the office is
   closed on Friday." Pick a harness and the small model (`glm-5.3-flash`),
   press Ask. A minute or two later, under Requests: the check the harness
   wrote before changing anything, and the verdict. Say which thing you
   mean: the shorter "make the welcome banner say the office is closed on
   Friday" was delivered too, but the harness had to work out which of the
   product's banners was meant, and it took fourteen minutes and $1.34
   instead of a minute or two and under five cents ([lessons.md](lessons.md), 15).
7. **Take over by hand.** Any harness button is a terminal in the product
   checkout; OpenHands opens with the workspace's model already set (skip
   its first-run steps).
8. **Read it from the platform's side** (operators only: these two have
   their own logins). In Langfuse, Tracing: every workspace's calls, yours
   under your user name, each delivery one trace named by its harness with
   its ticket in the tags. In the gateway's UI, Virtual Keys:
   `ws-<you>-<name>-…`, its spend against its budget.
9. **Stop or delete** the workspace. It also stops itself twenty minutes
   after the last activity. A stop ends the sandbox: what the agents changed
   is gone with it, the traces are not.

A workspace created before the template's last push keeps its old build
until you press Update on its page (or create a new one).

## The same walk, other ways

- **As a video**: [`demo/`](demo/README.md), recorded from the hosted demo.
- **As slides**: [`getting-started/`](getting-started/index.html), with a
  screenshot of every step (open the file in a browser; arrow keys).
- **From a laptop**: `make e2e` walks the same path through public APIs in
  five to six minutes and deletes what it made; `scripts/fleet.py` plays ten
  people at once. Both are described in [checks.md](checks.md).
