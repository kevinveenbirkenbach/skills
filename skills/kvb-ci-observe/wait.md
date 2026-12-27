# Non-GitHub targets

`wait.py` reads fixed local probes, prints nothing while they stay as at the
start, and on the first change prints one `<probe>: <old> -> <new>` line per
changed probe and exits. Run it as a background task; its exit wakes you.

```bash
wait.py --interval <s> --timeout <s> PROBE...
```

| Probe | Value watched |
| --- | --- |
| `queue:<job id>` | the job's status in the queue, `absent` once it left |
| `row:<slug>` | the operator row's status, `absent` without it |
| `log:<path>:<regex>` | count of matching lines; a missing file is 0 |
| `ref:<repo dir>:<ref>` | the commit `git rev-parse` names |
| `mtime:<path>` | the file's mtime, `absent` without it |

Exit 10: a probe changed. Exit 0: the timeout passed, nothing printed. Exit 3:
a probe could not be read at the start. The docstring holds the full
contract.

- One call per wait, all probes at once; never start a second watcher on the
  same state.
- After an exit 10, act on the lines, then start a new wait: the next
  baseline is the new state.
- No radio unread count and no decision-card probe: neither has a read-only
  file source.
