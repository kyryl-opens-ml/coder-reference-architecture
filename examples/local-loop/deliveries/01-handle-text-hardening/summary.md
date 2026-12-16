## Summary
- Added virtual Jest mocks for `librechat-data-provider` and `@librechat/api`, preventing unrelated unavailable dependencies from breaking the test suite. The nullish handling and exports in `handleText.js` remain unchanged.
- Files touched: `api/server/utils/__tests__/handleText.spec.js`
- The spec covers `null`, `undefined`, empty strings, appended/preserved trailing spaces, and all module exports. I could not run Jest because this session has file tools only; the proof command remains `cd api && npx jest server/utils/__tests__/handleText.spec.js --silent`.
