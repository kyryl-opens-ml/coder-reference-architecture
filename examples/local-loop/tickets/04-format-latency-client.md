---
proof: cd client && npx jest formatLatency --silent
---
# New client util: formatLatency

Add `client/src/utils/formatLatency.ts`: `formatLatency(ms: number): string` for showing request
latency. Below 1000 → `'NNN ms'` (integer). 1000 to <60000 → seconds with one decimal, `'1.2 s'`.
60000 and above → `'N min N s'` (whole seconds). Negative, NaN or non-finite input → `'—'`.

Note: a byte formatter already exists in `client/src/utils/files.ts` — do not duplicate or touch it.

Acceptance criteria covered by a new `client/src/utils/__tests__/formatLatency.spec.ts`
(see that folder's existing specs for style). Export the util from `client/src/utils/index.ts`
if and only if that barrel file exists and neighbouring utils are exported there.
