---
proof: cd client && npx jest convos.spec --silent
---
# Extend convos.spec with grouping edge cases

`client/src/utils/convos.ts` groups conversations by date for the sidebar, tested in
`client/src/utils/convos.spec.ts`. Read both, then extend the existing spec file with edge cases
that are currently uncovered, for example: a conversation dated exactly at today's midnight; an
invalid/missing updatedAt; ordering within a group. Follow the existing spec's helpers and mock
style exactly. Only change `convos.ts` itself if a new test exposes a real bug, and keep any fix
minimal. Do not weaken or delete existing tests.
