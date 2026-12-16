---
proof: cd api && npx jest server/utils/__tests__/handleText.spec.js --silent
---
# Harden addSpaceIfNeeded in api/server/utils/handleText.js

`addSpaceIfNeeded` at the top of `api/server/utils/handleText.js` throws on `null`/`undefined`
input (`text.length`). Make it return `''` for nullish input, keep existing behaviour otherwise,
and export it alongside the module's other exports.

Acceptance criteria:
- `addSpaceIfNeeded(null)` and `addSpaceIfNeeded(undefined)` return `''`.
- `''` stays `''`; `'a'` becomes `'a '`; `'a '` stays `'a '`.
- The function is exported; existing exports are untouched.
- New spec `api/server/utils/__tests__/handleText.spec.js` covers all of the above.
  Look at `api/server/utils/__tests__/staticCache.spec.js` for the house spec style.
