---
proof: cd client && npx jest buildTree --silent
---
# Unit-test buildTree

`client/src/utils/buildTree.ts` has no spec. Read the implementation and add
`client/src/utils/__tests__/buildTree.spec.ts` covering at least: an empty/undefined message list;
a flat list becoming a parent→children tree; an orphan message (parentMessageId that matches no
message); and that children order follows input order. Test observed behaviour — do not change
the implementation unless a test exposes a crash on these cases, and keep any fix minimal.
