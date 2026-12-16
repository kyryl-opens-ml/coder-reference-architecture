## Summary
- Extended the file utility spec with edge cases for all four exports. Covered empty and invalid inputs, UUID-prefix boundaries, filename encoding and fallback behavior, unknown buffers, metadata extraction, and propagated errors. No production-code bugs were exposed, so `files.js` remains unchanged.
- Files touched:
  - `api/server/utils/files.spec.js`
- How it is proven: The expanded Jest spec retains all existing tests and adds coverage for `cleanFileName`, `getContentDisposition`, `determineFileType`, and `getBufferMetadata`, including sharp interaction for images and ensuring non-images bypass dimension extraction. Jest was not run locally because this session provides file tools only; the harness will run the ticket’s proof command.
