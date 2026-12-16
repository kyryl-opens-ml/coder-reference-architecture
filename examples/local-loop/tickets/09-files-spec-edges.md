---
proof: cd api && npx jest server/utils/files.spec --silent
---
# Extend api files.spec with edge cases

Read `api/server/utils/files.js` and its sibling `files.spec.js`. Extend the spec with edge cases
the current tests do not cover (empty inputs, unexpected types, boundary values — whatever applies
to the real exports). Test observed behaviour; only change `files.js` if a new test exposes a real
bug, and keep any fix minimal. Do not weaken or delete existing tests.
