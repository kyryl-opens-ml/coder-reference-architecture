# Contributing

This repository is a reference: one deployment, written to be read and
copied. Fixes, clearer docs and well-argued changes to the design are
welcome. A second product, another cloud or a new harness is a good
discussion to open as an issue before writing the code.

## Before you open a pull request

```bash
make check       # ruff, shellcheck, terraform fmt, the unit tests
make validate    # both templates are valid Terraform
```

Both need only a checkout, [uv](https://docs.astral.sh/uv/) and Terraform.
CI runs the same targets, builds the Coder image, and scans the history for
secrets.

A change to `control-plane/`, `template/` or `scripts/e2e.py` is not checked
until it has run against a deployment:

```bash
make e2e         # about six minutes and under a dollar of model spend
```

That needs a deployment of your own ([docs/deploy.md](docs/deploy.md)). If
you do not have one, say so in the pull request and a maintainer will run it.
The run's record lands in `work/`, which is not tracked; the one in
`docs/runs/` is the hosted demo's and is not yours to replace.

## How the code is written

- **Standard library only** in `scripts/` and `template/`. They run on a
  laptop, inside Coder's provisioner and inside a sandbox, and none of those
  should need an install step. The one exception is the Modal client in
  `template/modal_sandbox.py`.
- **A version is pinned in one place**, at the top of the file that installs
  it ([docs/deploy.md](docs/deploy.md#moving-a-version) lists them, and what
  still floats). A change of version comes with an end-to-end run.
- **A check that cannot fail is not a check.** `scripts/e2e.py` asserts on
  what the deployment answers, from outside, through public APIs. When you
  add a behaviour, add the line that would have caught its absence.
- **Comments say why.** What a line does is in the line.
- **Nothing prints a secret.** Scripts print the names of the keys they
  handle. Service logs may be public (see
  [docs/operations.md](docs/operations.md#what-a-stranger-can-see)).

## Secrets

Never commit a key, a token, a password or a login, in a file, a log or a
screenshot. `work/` and `*.env` are gitignored for that reason: keep local
state there. If one slips into a commit, treat it as leaked: rotate it first,
then remove it.

## Reporting a security problem

Not in a public issue. See [SECURITY.md](SECURITY.md).

## Licence

By contributing you agree that your contribution is licensed under the
[Apache License 2.0](LICENSE), as the rest of the repository is.
