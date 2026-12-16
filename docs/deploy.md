# Deploy your own

The hosted demo is this repository deployed once: a control plane on Railway,
workspaces on Modal, models from one inference router. This page is how to
stand up the same thing in accounts of your own, and how to redeploy it.

> **What has been rehearsed.** Redeploying into the existing project (the
> second half of this page) is what `make deploy`, `make template`, `make
> image` and `make e2e` do, and it was last run end to end on 2026-12-16. The
> first deployment into an empty project is written from how the demo was
> built, one piece at a time; it has not been replayed from zero as one
> sequence. Expect to adjust a step.

## What you need

| | Why |
|---|---|
| A Railway project and a **project token** (Project, Settings, Tokens) | The control plane. The token names one project and one environment; it is all the scripts need. |
| A Modal account and a token (`modal token new`) | One sandbox per workspace. |
| A key for an inference router | The models. The demo uses [you.com](https://api.you.com). Another provider that LiteLLM speaks to works by editing [`control-plane/gateway/config.yaml`](../control-plane/gateway/config.yaml), as long as the four model names stay as aliases. New names, or another host, are a wider change: the names are also in `template/main.tf` and the workspace's scripts, and the router's host is in the egress checks (search for `kimi-k3.1-pro` and `api.you.com`). |
| On your laptop: the [Railway CLI](https://docs.railway.com/guides/cli), the [Coder CLI](https://coder.com/docs/install) at the server's version (2.39.4), Python 3.11+, [uv](https://docs.astral.sh/uv/) | `make` targets call them. |

## The services

Ten Railway services. Only three have a public domain.

| Service | Built from | Public | Holds |
|---|---|---|---|
| `coder` | [`control-plane/coder/`](../control-plane/coder/) | yes | Coder's UI, API and app proxy; runs the template's Terraform, which calls Modal and the gateway |
| `Postgres` | Railway's Postgres | no | Coder's state |
| `gateway` | [`control-plane/gateway/`](../control-plane/gateway/) | yes | LiteLLM: the router key, a key per workspace, budgets, the spend log |
| `Postgres-_Jn8` | Railway's Postgres | no | The gateway's keys and spend |
| `langfuse-web` | `langfuse/langfuse:3` | yes | The trace store's UI and API |
| `langfuse-worker`, `langfuse-db`, `langfuse-clickhouse`, `Redis`, `langfuse-minio` | images, and [`control-plane/langfuse/minio/`](../control-plane/langfuse/minio/) | no | Ingestion, users and keys, the traces, the queue, raw events |

The second Postgres has the name Railway gave it. If yours differs, change
the reference in the `gateway` service's `DATABASE_URL`.

## Environment

Every secret lives in a Railway service variable. None is in this repository,
and the template takes no secret variable.

**`coder`**

| Variable | Value |
|---|---|
| `CODER_ACCESS_URL` | the service's public URL |
| `CODER_HTTP_ADDRESS` | `0.0.0.0:8080` |
| `CODER_PG_CONNECTION_URL` | `${{Postgres.DATABASE_URL}}` |
| `CODER_TELEMETRY_ENABLE` | `false` |
| `CODER_OAUTH2_GITHUB_DEFAULT_PROVIDER_ENABLE` | `false`: without it Coder offers its built-in GitHub sign-in. The image sets it too; the variable says so where an operator looks |
| `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET` | the Modal token |
| `GATEWAY_URL` | the `gateway` service's public URL |
| `GATEWAY_MASTER_KEY` | the same value as the gateway's `LITELLM_MASTER_KEY` |
| `OWNER_MAX_WORKSPACES` | how many workspaces one person may have at once (the demo: `3`); unset means no limit |

The template's provisioners inherit the Modal token, the gateway's URL and
its master key from this service. That is how a workspace gets a sandbox and a
key without the template holding a secret.

**`gateway`**

| Variable | Value |
|---|---|
| `YDC_API_KEY` | the router key. This is its only home |
| `LITELLM_MASTER_KEY` | generate: `openssl rand -hex 24`, prefixed `sk-` |
| `LITELLM_SALT_KEY` | generate once and never change: it encrypts the stored keys |
| `DATABASE_URL` | `${{Postgres-_Jn8.DATABASE_URL}}` |
| `PORT` | `4000` |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | set by `control-plane/langfuse/deploy.sh`; the host is `langfuse-web` on Railway's private network |
| `UI_USERNAME`, `UI_PASSWORD` | the admin UI's own login, so signing in there does not take the master key |

**Langfuse's six services**: everything
[`control-plane/langfuse/deploy.sh`](../control-plane/langfuse/deploy.sh)
sets from the values you hand it. Sign-up is closed; the first user, the
project and its API keys are created on first start.

## First deployment

1. **Create the project**: in Railway, a new project with two Postgres
   databases and two empty services named `coder` and `gateway`. Give
   `coder` and `gateway` a public domain each (`coder` listens on 8080,
   `gateway` on 4000). Create a project token.
2. **Set the variables** above on `coder` and `gateway`.
3. **Deploy the two images**:

   ```bash
   export RAILWAY_TOKEN=…            # the project token
   railway up control-plane/coder   --path-as-root --service coder   --detach
   railway up control-plane/gateway --path-as-root --service gateway --detach
   ```

4. **Create the first user straight away.** Until one exists, Coder shows
   its setup page to whoever opens the URL, and that person becomes the owner.

   ```bash
   coder login https://<your coder domain>     # asks for a username, an email, a password
   ```

5. **Deploy the trace store** and point the gateway at it. Generate each
   secret once and keep it:

   ```bash
   export LANGFUSE_DB_PASSWORD=$(openssl rand -hex 16)
   export LANGFUSE_CLICKHOUSE_PASSWORD=$(openssl rand -hex 16)
   export LANGFUSE_MINIO_PASSWORD=$(openssl rand -hex 16)
   export LANGFUSE_NEXTAUTH_SECRET=$(openssl rand -hex 32)
   export LANGFUSE_SALT=$(openssl rand -hex 16)
   export LANGFUSE_ENCRYPTION_KEY=$(openssl rand -hex 32)
   export LANGFUSE_PUBLIC_KEY=pk-lf-$(uuidgen | tr A-Z a-z)
   export LANGFUSE_SECRET_KEY=sk-lf-$(uuidgen | tr A-Z a-z)
   export LANGFUSE_USER_EMAIL=you@example.com LANGFUSE_USER_PASSWORD=$(openssl rand -hex 12)
   control-plane/langfuse/deploy.sh
   ```

   The script is safe to run again: a service that exists is left as it is.

6. **Write the local environment file.** Copy [`.env.example`](../.env.example)
   to `work/demo.env` (gitignored), fill in the Railway token, the Modal token
   and the owner's login, then:

   ```bash
   make env        # reads the rest from the Railway project, mints a Coder API token
   ```

7. **Build the workspace image and push the template**:

   ```bash
   make image      # about ten minutes the first time; cached afterwards
   make template
   ```

   Then set what Coder keeps outside the template's files:

   ```bash
   coder templates edit librechat-modal --default-ttl 20m --activity-bump 20m --yes
   coder templates edit librechat-modal --icon "https://github.com/LibreChat-AI.png?size=64" --yes \
     --description "LibreChat in one workspace: the product, six coding agents, the Agent Vault and a ticketed plan, on a Modal Sandbox"
   ```

8. **Check it**: `make e2e` creates a workspace, has three harnesses deliver
   a plan, checks every wall and the bill, and deletes what it made. See
   [checks.md](checks.md).

## Redeploy

```bash
make deploy      # coder and gateway: sets their health checks, uploads, waits for each to be live
make template    # the Coder template, then archives its unused old versions; running workspaces keep their build until Update
make image       # only when template/modal_sandbox.py changed what the image installs
make e2e         # afterwards, always
```

`make deploy` replaces a running service only when its new deployment
answers the health check (`/healthz` on `coder`, `/health/liveliness` on
`gateway`), so a broken image leaves the old one serving. Running
workspaces keep running through a redeploy of `coder`: their agents dial
back in when it is up.

The trace store is redeployed by running `control-plane/langfuse/deploy.sh`
again with the same values.

### Moving a version

The versions that matter are each written down in one place:

| What | Where |
|---|---|
| Coder, Terraform, the Modal client | `ARG`s at the top of [`control-plane/coder/Dockerfile`](../control-plane/coder/Dockerfile). Coder and Terraform each have two checksums beside them (one per architecture, from the release's own checksum file): move them with the version, or the build stops. `make image` reads the Modal client's version from there; CI repeats Terraform's in [`ci.yml`](../.github/workflows/ci.yml) |
| The Terraform providers of the template | version ranges in [`template/main.tf`](../template/main.tf): a push takes the newest minor version inside them |
| The linters and the test runner | `RUFF`, `PYTEST` and `SHELLCHECK` at the top of the [`Makefile`](../Makefile) |
| LiteLLM, MinIO | the digests in [`control-plane/gateway/Dockerfile`](../control-plane/gateway/Dockerfile) and [`control-plane/langfuse/minio/Dockerfile`](../control-plane/langfuse/minio/Dockerfile) |
| The product's commit, Node, five of the six harnesses, OpenHands | the constants at the top of [`template/modal_sandbox.py`](../template/modal_sandbox.py) |
| Models and their prices | [`control-plane/gateway/config.yaml`](../control-plane/gateway/config.yaml) (the router's list prices; update them when the router's change) |

Change it there, redeploy that piece, run `make e2e`. A workspace's Report
lists what it really has, under "Harnesses and logs".

Not pinned, and so able to move under you: Prime Agent (its installer takes
no version), MongoDB within 7.0, `uv`, the build helper `unrun`, the
distribution's packages and Meilisearch within 1.12 in the workspace image;
Langfuse within its major version 3, ClickHouse within 24.12 and Postgres
within 17 in the control plane; and in the `coder` image, Ubuntu 24.04's
packages and the Modal client's own dependencies.

One of these is a date, not a version. OpenHands starts its two Python
servers through `uvx`, which resolves their dependencies again at every boot;
`UV_EXCLUDE_NEWER` in `modal_sandbox.py` freezes that resolution at the day the
stack was last tested. Without it a package released later breaks workspaces
that were fine the day before. It did once: see [lessons.md](lessons.md).

## The local environment file

`work/demo.env` is a convenience, not a source of truth: the Railway
project's variables are. `make env` rebuilds from the project everything the
project holds: the three addresses, the gateway's master key and the trace
store's keys. Three things the project never held, so a lost file means
putting them back by hand first: `RAILWAY_TOKEN` (a new project token),
the two `MODAL_TOKEN_*` lines (`modal token new`), and an owner's
`CODER_OWNER_EMAIL` and `CODER_OWNER_PASSWORD` (if that login is lost too,
see [Getting back in as owner](#getting-back-in-as-owner)). With the owner's login in the file, `make
env` also signs in and stores a fresh Coder API token; they are short-lived
here (the deployment's maximum is seven days), so this is the command to
run when one expires.

The Makefile sources the file with a shell and the scripts read it
themselves. `make env` writes values so that both read the same thing; in a
line you add by hand, put a value with a space, `$`, `&`, `#` or a quote in
single quotes.

Load it for a one-off command with `set -a && . work/demo.env && set +a`.

## Getting back in as owner

If the owner's password is lost there is no shell to fall back on: Railway's
`ssh` does not accept a project token. The image has a way in instead. Set
three variables on the `coder` service, let it redeploy once, sign in, then
delete them:

```
CODER_BOOTSTRAP_OWNER_USERNAME   default: owner
CODER_BOOTSTRAP_OWNER_EMAIL
CODER_BOOTSTRAP_OWNER_PASSWORD
```

[`control-plane/coder/entrypoint.sh`](../control-plane/coder/entrypoint.sh)
creates that owner before the server starts, and prints one line saying
whether it did. It adds an account; it never changes an existing one. Leaving
the variables set is harmless to Coder but keeps a password in the project
for no reason.

## Things worth knowing

- **Workspace apps are path-based**: Railway has no wildcard DNS. The product
  works under its path because the workspace tells it its address. OpenHands
  takes no base path, so its button goes to the sandbox's own public URL.
- **Path-based apps share the dashboard's origin**, which Coder warns about:
  a workspace app's page could call Coder's API as the person looking at it.
  A production deployment uses wildcard subdomains.
- **A sandbox ends after four hours** even if someone forgets the workspace,
  and twenty minutes after the last activity once the template's TTL is set.
- **The image runs as a user, not as root.** Coder's provisioner runs
  whatever a template's Terraform says, so the server's own account should
  not own the container.
