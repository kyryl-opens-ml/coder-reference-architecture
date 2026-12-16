## Summary
- Added a scoped virtual mock for `librechat-data-provider`, which is unavailable as a built package in this checkout and previously prevented the suite from loading. The mock supplies only the constants and `getTokenHeader` helper used by `convos.ts` and its tests.
- Retained the grouping edge cases and minimal invalid-date fallback fix.
- Files touched: `client/src/utils/convos.spec.ts`, `client/src/utils/convos.ts`.
- Proof: `cd client && npx jest convos.spec --silent`; the new tests cover midnight grouping, descending order within groups, invalid/missing `updatedAt`, and fallback to `createdAt` or today. Execution is deferred to the harness; I cannot run commands in this session.
