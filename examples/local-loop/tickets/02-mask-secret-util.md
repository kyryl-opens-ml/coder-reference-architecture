---
proof: cd api && npx jest server/utils/__tests__/maskSecret.spec.js --silent
---
# New api util: maskSecret

Add `api/server/utils/maskSecret.js`: `maskSecret(value)` returns the value with every character
except the last 4 replaced by `*`. Nullish or non-string input returns `''`. Strings of 8
characters or fewer are fully masked (no tail revealed).

Acceptance criteria:
- `maskSecret('sk-abcdef1234')` → `'*********1234'` (same length, last 4 kept).
- `maskSecret('short')` → `'*****'`; `maskSecret('')` → `''`; `maskSecret(null)` → `''`;
  `maskSecret(42)` → `''`.
- Exported from `api/server/utils/index.js` like the module's neighbours.
- New spec `api/server/utils/__tests__/maskSecret.spec.js` covers all of the above.
