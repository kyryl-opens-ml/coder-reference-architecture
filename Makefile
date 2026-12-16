# Everything an operator runs, in one place. `make help` lists the targets.
#
# Targets that touch a deployment read work/demo.env (gitignored). Build it
# from the Railway project with `make env`; see docs/deploy.md.

ENV_FILE ?= work/demo.env
TEMPLATE ?= librechat-modal
# Where `make e2e` writes its record. The published one is docs/runs/e2e-last-run.json:
# `make e2e E2E_RECORD=docs/runs/e2e-last-run.json` replaces it on purpose.
E2E_RECORD ?= work/e2e-last-run.json
# The Modal client's version is written down once, in the control plane's image.
MODAL_VERSION := $(shell sed -n 's/^ARG MODAL_VERSION=//p' control-plane/coder/Dockerfile)
SHELL_SCRIPTS = control-plane/coder/entrypoint.sh control-plane/langfuse/deploy.sh \
                template/sandbox/boot.sh template/sandbox/session-restart \
                examples/local-loop/bin/session examples/local-loop/bin/results
# The tools that check the code, at the versions CI runs. A new release of a linter changes
# what it reports, so these move on purpose.
RUFF = uvx ruff@0.17.7
PYTEST = uvx pytest@9.2.0
SHELLCHECK = uvx --from shellcheck-py==0.12.0.1 shellcheck
# Run a command with the deployment's environment loaded (ENV_FILE may be relative or absolute).
WITH_ENV = set -a && . "$(abspath $(ENV_FILE))" && set +a &&

.DEFAULT_GOAL := help
.PHONY: help lint format test validate check env deploy template image e2e audit access-list demo-take demo-render

help: ## List the targets
	@grep -hE '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-13s %s\n", $$1, $$2}'

# --- checks that need nothing but a checkout ----------------------------------

lint: ## Lint Python, shell and Terraform (what CI runs)
	$(RUFF) check .
	$(RUFF) format --check .
	$(SHELLCHECK) $(SHELL_SCRIPTS)
	terraform fmt -check -recursive template examples/local-loop/template

format: ## Format Python and Terraform in place
	$(RUFF) check --fix .
	$(RUFF) format .
	terraform fmt -recursive template examples/local-loop/template

test: ## Run the unit tests
	$(PYTEST) -q

validate: ## Check both templates are valid Terraform (downloads the Coder provider)
	@for d in template examples/local-loop/template/coder; do \
	  terraform -chdir=$$d init -backend=false -input=false > /dev/null && terraform -chdir=$$d validate || exit 1; \
	done

check: lint test ## Lint and test

# --- a deployment --------------------------------------------------------------

env: ## Build work/demo.env from the Railway project (needs RAILWAY_TOKEN; adds a Coder token if the owner's login is in the file)
	python3 scripts/demo_env.py --out $(ENV_FILE) --coder-token

deploy: ## Redeploy the control plane's two images (coder, gateway) to Railway
	$(WITH_ENV) python3 scripts/railway_api.py healthcheck coder /healthz
	$(WITH_ENV) python3 scripts/railway_api.py healthcheck gateway /health/liveliness
	$(WITH_ENV) railway up control-plane/coder --path-as-root --service coder --detach
	$(WITH_ENV) railway up control-plane/gateway --path-as-root --service gateway --detach
	$(WITH_ENV) python3 scripts/railway_api.py wait coder
	$(WITH_ENV) python3 scripts/railway_api.py wait gateway

template: ## Push the Coder template and retire its old versions (needs the Coder CLI)
	$(WITH_ENV) coder templates push $(TEMPLATE) -d template --yes
	@# An old version is an old set of walls, and a member may create a workspace from any version
	@# that is not archived. Versions a workspace still uses are kept; `make e2e` names them.
	$(WITH_ENV) coder templates archive $(TEMPLATE) --all --yes

image: ## Build, or confirm cached, the workspace image on Modal
	$(WITH_ENV) uv run --with modal==$(MODAL_VERSION) python template/modal_sandbox.py build

e2e: ## One workspace end to end: create, deliver a plan, check, delete (about six minutes, under $1)
	$(WITH_ENV) python3 scripts/e2e.py --out $(E2E_RECORD)

audit: ## Before making the Railway project public: is anything secret readable outside its variables?
	$(WITH_ENV) python3 scripts/public_audit.py

access-list: ## Who can sign in to the demo, and what each has used
	$(WITH_ENV) python3 scripts/access.py list

# --- the demo video --------------------------------------------------------------

demo-take: ## Record the demo from the live deployment (needs DEMO_SESSION_TOKEN and DEMO_USERNAME; about eight minutes)
	$(WITH_ENV) uv run docs/demo/record.py take

demo-render: ## Turn the last take into docs/demo/demo.mp4, poster.png and preview.gif (needs ffmpeg)
	uv run docs/demo/record.py render
