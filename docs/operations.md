# Operating a public demo

Three questions an open demo has to answer: who gets in, what one person can
spend, and what a stranger can see.

## Who gets in: access on request

Sign-up is closed. Coder's password sign-in is the only way in, its built-in
GitHub sign-in is switched off, and accounts exist because an operator made
them. Someone asks; you run one command and send them what it prints:

```bash
set -a && . work/demo.env && set +a
python3 scripts/access.py invite jane@example.com
```

```
You have a login for the Coder reference architecture demo.

  Open      https://coder-….up.railway.app
  Email     jane@example.com
  Password  ……

Your user name there is jane. Change the password after your first sign-in (your avatar, Account, Security).
You can have 2 workspaces at a time and $5 of model spend a day.
A workspace stops itself twenty minutes after you last used it.

A ten-minute walk through it: https://github.com/…/docs/try-it.md
```

The person is a Coder **member**: they create, run and see only their own
workspaces. They cannot edit the template, read another person's workspace,
or open the gateway's or the trace store's UI, which have logins of their own.

| Command | What it does |
|---|---|
| `access.py invite EMAIL [--username NAME] [--cap USD] [--workspaces N] [--alias-email]` | Creates the member with a generated password and prints the invitation. The password is shown once and stored nowhere. It checks the gateway first, and an account whose limits could not be written is removed again, so nobody is left in without a cap. |
| `access.py list` | Everyone: status, last seen, workspaces, today's spend against the cap. |
| `access.py limit USERNAME [--cap USD] [--workspaces N]` | Changes one person's limits. |
| `access.py revoke USERNAME` | Suspends the account, sets the person's budget and workspace limit to zero at the gateway, revokes their keys, and deletes their workspaces (which ends the sandboxes). Their traces and spend records stay. Refuses to touch an owner. |

`revoke` tries every step even when one fails or a service does not answer,
says which one failed, and exits 1; running it again is safe. A gateway that
does not answer is never read as "this person has no keys".

A person's limits are held at the gateway under their Coder username. A
member cannot change their own username (Coder 2.39 lets only an owner or a
user admin do it; checked on the hosted demo), so a cap cannot be left behind
by renaming. If you rename someone yourself, their limits stay with the old
name: run `access.py limit` for the new one.

Coder writes an account's email address into its audit log, which is part of
the service's output. With `--alias-email` the account is made under
`<username>@users.invalid` instead, the invitation tells the person to sign
in with that, and their real address is in no log of the deployment. (A
password reset by email, on a deployment that has one set up, will not reach
them: you make them a new login.)

Open-source Coder has no account expiry, so access ends when you revoke it.
`access.py list` shows who has not been seen for a while.

## What one person can spend

All spend limits sit at the gateway, where the router key is. A workspace
never holds that key, and a direct call to a model provider is refused at the
workspace's egress boundary, so there is no way around them.

| Limit | Default | Where it is set |
|---|---|---|
| A workspace's daily budget | $25; whoever creates the workspace can change it, and the person's cap below still holds | the template's `budget` parameter |
| A person's daily cap, across all their workspaces | $5 for an invited person; $100 for an account made any other way | `access.py invite --cap` / `access.py limit --cap`; `owner_daily_cap` in [`template/main.tf`](../template/main.tf) |
| Workspaces a person may have at once | 2 for an invited person; otherwise the deployment's `OWNER_MAX_WORKSPACES` | `access.py … --workspaces`; the variable on the `coder` service |
| Which models a workspace may call | four of the router's, without its most expensive | the allowlist in `main.tf` |
| How long an idle workspace lives | 20 minutes after the last activity, 4 hours at most | the template's TTL; the sandbox's own timeout |

A cap an operator set for a person is marked as theirs at the gateway
(`cap_source: operator`), and the template leaves it alone. Without the mark,
the template sets the cap from `owner_daily_cap` at every workspace start,
which is what keeps a change to `main.tf` effective for everyone else.

The worst case for one invited person on the defaults is $5 of model spend a
day and two sandboxes running for as long as they keep them active.

A limit is reached a little late. The gateway checks a budget before a call
and charges it after, writes spend in batches every two seconds, and
completes a call that was in flight when the budget ran out. One agent ends a
few cents over. Nothing limits how many calls a key makes at once, so many in
parallel end further over: there is no rate limit here, and a production
gateway would set one per key.

A workspace's key can call the model routes and read its own record, and
nothing else at the gateway (`KEY_ROUTES` in
[`template/gateway_key.py`](../template/gateway_key.py)). Without that list a
key could mint another key with no budget, which is why `make e2e` tries.

### After changing a wall

A change to the template reaches a workspace when it is next started on the
new version. Until then two things keep the old walls alive:

- **Old template versions.** A member can create a workspace from any version
  that is not archived, by naming it (Coder's "require active version" is a
  Premium setting). `make template` archives every unused version after a
  push. A version that a workspace still runs on cannot be archived: `make
  e2e` fails while one is usable and names the workspaces that keep it.
  Update or delete those (a stopped workspace holds nothing: its sandbox
  ended when it stopped), then run `make template` again.
- **Running workspaces.** They keep the key and the settings they started
  with. Restart them, or wait for the idle timeout.

### When a workspace will not delete

Deleting a workspace revokes its key first, and the delete stops if the
gateway cannot confirm it: a workspace must not disappear while its key still
works. Start the gateway and delete again. If the gateway is gone for good,
`coder delete <workspace> --orphan` removes the workspace without running the
template, and its sandbox ends at its own timeout (four hours at most).

## What a stranger can see

Three things here are public by design: this repository, the three
front doors (which all ask for a login), and, if you choose, the Railway
project itself.

### Making the Railway project public

Railway can show a project read-only to anyone with its link (Project,
Settings, Visibility). A visitor then sees the canvas: the ten services, how
they are wired, their settings and their deployments. **Variables are never
shown**, and nobody but a member can change anything.

What Railway's documentation says a visitor can also read is the part to
check first: **build and deploy logs**. So before switching a project to
public, run the audit, and run it again after any change to what a service
prints:

```bash
make audit       # python3 scripts/public_audit.py --days 30
```

It collects every secret the project holds (each variable whose name says
key, secret, password, token, salt, auth and the like, the password inside
any variable that is a URL, and any value shaped like a key whatever it is
called), then searches everything that is not a variable for them, as they
are and URL- or base64-encoded: each service's settings, the build and deploy
logs of its last five deployments, the environment's log stream with the
fields attached to each line, and the HTTP logs. It also looks for key-shaped
text that matches no variable. It prints the name of a variable and where it
was seen, never a value, and ends with what the run did not cover.

| Exit | Meaning |
|---|---|
| 0 | Nothing secret found, and no personal data (or you accepted it) |
| 1 | A secret or a key-shaped value is readable, or the logs carry email or IP addresses and you have not passed `--accept-personal-data` |
| 2 | The audit could not do its job: it found no secret to look for, or read no log line. That is not a pass |

Three more things the code here does so that the logs stay clean:

- The `coder` image's owner bootstrap discards the output of the command it
  runs and prints one line of its own.
- The gateway keeps prompts in its database and in the trace store, and runs
  without debug logging, which would print request bodies to its output.
- `scripts/demo_env.py` and `scripts/access.py list` print names, never values.

### What the audit cannot settle

- **Other people's data.** Coder writes an audit line for every sign-in,
  token and workspace build, with the account's email address and the
  caller's IP address. That is not a secret of the project, but it is
  somebody's. The audit counts such lines, says where they are, and fails
  until you pass `--accept-personal-data`. Nothing here switches those lines
  off: they are an audit trail, and whether to keep one is the owner's
  decision. Inviting people with `--alias-email` keeps their own addresses
  out of it; their IP addresses stay. On a project with invited guests the safe
  choices are to leave the project private, or to make it public only after
  confirming, in a private browser window, that a visitor cannot open the
  logs.
- **Railway's own behaviour.** Whether an anonymous visitor sees logs, HTTP
  logs and metrics, or only the canvas, has differed between Railway's
  documentation and what its staff have said. Look at your project in a
  private browser window after switching it, before sending anyone the link.
- **Variables added later.** The audit reads the variables that exist when it
  runs. A new secret is covered from the next run.

### Belt and braces

- **Seal the variables** that nobody needs to read back (Railway's "sealed"
  option on a variable): the router key, the Modal token secret. A sealed
  value is used at run time and cannot be displayed again, by a member or
  through the API. That has two costs. The audit cannot search for a value
  it is not given, so a sealed secret printed to a log is caught only if it
  is key-shaped. And `make env` reads the gateway's master key and the trace
  store's keys from the project, so seal those only if you keep them
  somewhere else.
- **Scope tokens.** A Railway project token reaches one project and one
  environment. The Modal token should belong to a workspace that holds
  nothing else.
- **Rotate after a mistake**, in this order: the router key (it is money),
  the gateway's master key (then set the same value on `coder`), the Modal
  token. `LITELLM_SALT_KEY` cannot be rotated without re-creating the
  stored keys.

### The same deployment as a template

A public project shows how the demo is built. To let someone *copy* it, turn
the project into a Railway template (Project, Settings, "Generate template
from project"): the services and their wiring are copied, variable values are
left blank for the new owner to fill, and generated secrets can be declared
as `${{secret(32)}}`. This repository does not ship that template: it has not
been tested, and the first deployment in [deploy.md](deploy.md) is the
supported path.
