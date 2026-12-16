## Summary
- Updated the spec to import `buildTree` directly from the data-provider source, avoiding the unresolved package entry point while testing the real implementation.
- Files touched: `client/src/utils/__tests__/buildTree.spec.ts`
- Proven by `cd client && npx jest buildTree --silent`; the tests cover null/empty/undefined-entry lists, parent→child trees and depths, orphan messages as roots, and input-order preservation for children.
