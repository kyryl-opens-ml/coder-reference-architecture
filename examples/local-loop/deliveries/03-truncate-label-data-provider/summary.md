## Summary
- Added `truncateLabel`, which preserves short labels, truncates longer labels with a single ellipsis, handles custom/default limits and limits below 2, and returns `''` for nullish input. Re-exported it from the data-provider package.
- Files touched:
  - `packages/data-provider/src/truncateLabel.ts`
  - `packages/data-provider/src/truncateLabel.spec.ts`
  - `packages/data-provider/src/index.ts`
- Proof: the new Jest spec covers unchanged boundary-length labels, default and custom truncation, exact output lengths, the single ellipsis character, `max < 2`, and `null`/`undefined`. Tests were not run locally because this session provides file tools only; the harness will run the ticket’s Jest proof.
