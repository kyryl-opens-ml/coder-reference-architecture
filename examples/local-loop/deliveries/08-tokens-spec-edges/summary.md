## Summary
- Fixed the suite-loading failure by using the real workspace TypeScript sources instead of unavailable package builds. The data-provider mock exposes only the actual exports required by the token helpers.
- The new edge-case tests remain unchanged and cover unknown/vendor-prefixed names, empty strings, and invalid input types without hard-coded token values.
- Files touched: `api/utils/tokens.spec.js`
- Proof: `cd api && npx jest utils/tokens.spec.js --silent` covers the existing token suite plus the new `matchModelName` and `getModelMaxTokens` edge cases. I could not execute it directly in this file-only session.
