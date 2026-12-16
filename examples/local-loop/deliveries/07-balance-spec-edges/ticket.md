---
proof: cd packages/data-provider && npx jest balance.spec --silent
---
# Extend data-provider balance.spec with edge cases

Read `packages/data-provider/src/balance.ts` and its `balance.spec.ts`. Extend the spec with edge
cases that are currently uncovered — zero, negative, very large, and non-finite inputs to the
exported helpers, whatever applies to their real signatures. Test observed behaviour; only change
`balance.ts` if a new test exposes a real bug (crash or clearly wrong result), and keep any fix
minimal. Do not weaken or delete existing tests.
