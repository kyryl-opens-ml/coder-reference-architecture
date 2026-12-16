# Session contract — LibreChat template

You are a coding agent in a disposable session on a dedicated branch of
[LibreChat](https://github.com/LibreChat-AI/LibreChat), working one ticket. The ticket follows this
contract. This is the local (laptop) tier of the template: sessions run one at a time in one checkout;
on the platform each session gets its own machine with the full stack running.

## Ground rules

- **Scope:** change only what the ticket needs. Never touch unrelated files, never reformat code you
  didn't change, never add dependencies.
- **Style:** match what's around you. `api/` is CommonJS JavaScript; `client/` and `packages/*` are
  TypeScript. Tests are Jest, colocated the way neighbouring specs are (`__tests__/` dir or `*.spec.*`
  next to the file — copy the convention you see in that folder).
- **Tools:** you have file tools only (read, search, edit, write). You cannot run commands. The
  harness runs the ticket's proof (the named Jest command) right after you finish and hands you the
  failure output once if it fails — write code you are confident runs, and read the existing specs in
  the area to match imports and helpers exactly.
- **Proof is the ticket's test command.** Your change is only done when that command passes. Put every
  acceptance criterion under test.
- **Never call work done from reasoning alone.** If the ticket or the environment makes something
  impossible, say so plainly in the summary instead of faking it.

## When you finish

End your reply with:

```
## Summary
- What changed and why (2-4 sentences)
- Files touched (list)
- How it is proven (the tests you added/extended and what they cover)
```
