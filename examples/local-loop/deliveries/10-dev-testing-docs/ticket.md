---
proof: bash -c 'test -s docs/dev-testing.md && grep -q "test:api" docs/dev-testing.md && grep -q "npx jest" docs/dev-testing.md'
---
# Docs: how to run the tests

Add `docs/dev-testing.md`: a short, accurate guide to running LibreChat's test suites. Ground every
command in the real `package.json` scripts (root and workspaces): the per-workspace suites
(`test:api`, `test:client`, `test:packages:*`), and how to run a single spec file fast with
`npx jest <path>` from inside a workspace. Include one short section on where tests live
(colocated `*.spec.*` / `__tests__/`). Keep it under ~80 lines, plain Markdown, no screenshots.
Do not touch any other file.
