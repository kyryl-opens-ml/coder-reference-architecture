## Summary
- Added `maskSecret` to mask secrets while preserving the last four characters only for strings longer than eight characters. Nullish, non-string, and empty inputs return `''`; the utility is exported through the utils index.
- Files touched:
  - `api/server/utils/maskSecret.js`
  - `api/server/utils/index.js`
  - `api/server/utils/__tests__/maskSecret.spec.js`
- Proof: the new Jest spec covers the exact long-secret output, short and eight-character masking, empty/nullish/non-string inputs, and the index export. Tests were not executed locally because this session provides file tools only.
