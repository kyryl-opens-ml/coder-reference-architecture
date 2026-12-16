## Summary
- Added `formatLatency` with millisecond, one-decimal-second, and minute/second formatting, including an em dash for negative, `NaN`, and non-finite inputs.
- Exported it through the existing utilities barrel; `client/src/utils/files.ts` was not modified.
- Files touched:
  - `client/src/utils/formatLatency.ts`
  - `client/src/utils/__tests__/formatLatency.spec.ts`
  - `client/src/utils/index.ts`
- Added parameterized Jest tests covering rounding, range boundaries, minute/second formatting, and invalid inputs. The file-only environment prevents running the test command locally; the harness must execute the proof.
