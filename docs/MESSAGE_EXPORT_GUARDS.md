# Message export review guards

The Discord extension’s export action uses the same host save flow as other message exports. The picker is owned by the Lens window. Only one export can be pending at a time.

When the picker returns, Lens rechecks the conversation and exact selected observation records. A changed selection, deleted history, closed host or destroyed widget cancels the pending export rather than writing its old payload. Exports that include private notes also recheck related message history, notes, tags and optional crop evidence. Changes require a fresh review and export request. Identical ongoing observations do not invalidate the pinned selected versions.

The existing atomic file replacement and live-journal path protection remain in use. No capture, clipboard transmission, input permission or extension capability is added.

Quick inline synthetic checks covered success, changed conversation, selection removal, host close/deletion flags, changed private notes, reentry and picker cancellation. An actual offscreen Qt host with a temporary journal and a fake source verified successful JSON output, journal selection changes and closure during the picker. No live Discord, desktop input or capture was used; no routine suites or new test files were run or added.
