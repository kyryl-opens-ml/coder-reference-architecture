---
proof: cd api && npx jest utils/tokens.spec.js --silent
---
# Extend api tokens.spec with model-matching edge cases

`api/utils/tokens.spec.js` tests the token/model helpers it imports. Read the spec and the module
it imports from, then extend the spec with uncovered edge cases for `matchModelName` and
`getModelMaxTokens`: an unknown model name; a vendor-prefixed name; empty string; wrong input type.
Honour the note at the top of the file: no hard-coded token values — derive expectations from the
exported maps. Only change implementation if a new test exposes a crash, and keep any fix minimal.
Do not weaken or delete existing tests.
