---
proof: cd packages/data-provider && npx jest truncateLabel --silent
---
# New data-provider util: truncateLabel

Add `packages/data-provider/src/truncateLabel.ts`: `truncateLabel(label: string, max = 30): string`
returns the label unchanged when its length is <= max, otherwise the first `max - 1` characters
followed by `…` (single ellipsis character, result length exactly `max`). `max < 2` returns `…`.
Nullish input returns `''` (type the parameter honestly for that).

Acceptance criteria covered by a new `packages/data-provider/src/truncateLabel.spec.ts`
(copy the style of a neighbouring spec such as `balance.spec.ts`), and the util re-exported
from `packages/data-provider/src/index.ts` alongside the other exports.
