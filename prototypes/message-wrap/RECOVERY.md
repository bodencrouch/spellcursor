# Approved message-wrap prototype

Recovered on 2026-09-20 after `/tmp` was cleared. These are the original prototype assets, not a native implementation or a new design.

Recovery source: task-owned rollout `rollout-2026-09-20T02-39-27-01a0bdc1-767c-7d43-8fcf-af1ba479fa19.jsonl`. Complete `index.html` and `selection-check.cjs` command outputs at 07:39:44 and 07:39:45 UTC were restored, then the five recorded file mutations at 07:41:54, 07:42:24, 07:42:48, 07:45:53, and 07:46:25 were replayed in chronological order. Those mutations create `journal.js`, add observed-message history, and apply archive partition/import fixes. No later prototype asset mutations were found in the task or its same-day child rollouts. No missing code was invented.

Validation: `node selection-check.cjs` passes every original assertion; the complete inline browser script compiles with `vm.Script`. HTTP responses were compared byte-for-byte with all three recovered local assets. Browser storage and previous in-memory selections are not part of file recovery.

Run from this directory:

```sh
python3 -m http.server 33287 --bind 127.0.0.1
node selection-check.cjs
```

Recovered SHA-256:

- `index.html`: `934349685e1b02bebe4a101639e168c30512b4b60c4c26774272ee3732d496a0`
- `journal.js`: `1df5b98169dc08e3e6eba4d72c84fa4882f4ad1501da6b23a47c5405b9ed71a6`
- `selection-check.cjs`: `f65db8b3570efdb2c345262d025f01fca990f7144ef98355d00931d0b25059c0`

## Continued development

The hashes above identify the recovered September 20 baseline. October 2 changes
add shared live-head resolution and regression checks so imported history cannot
override current observations. The original wrapping design remains the reference.
