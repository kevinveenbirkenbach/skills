# Handing in a package

A cloud agent pushes nothing. It commits in its session and hands in one
folder of a fixed shape; the line that owns the topic joins it. Where your
task names no place for it, hand it in as a private artifact and give its
link in your answer. `cloud-agent handover` packs the older shape, not this
one.

| File | When | Content |
| ---- | ---- | ------- |
| `HANDOVER.md` | always | done, open, decided, tried, setup, next three steps |
| `commits.patch` | once work exists | `git format-patch --stdout --binary BASE..HEAD`, unchanged |
| `EVIDENCE.md` | finished | commands with results, red ones too |
| `LESSONS.md` | finished | two or three sentences on what held you up |
| `PULL_REQUEST.md` | `ready`, `proposal` | title, text, labels |
| `QUESTIONS.md` | when you ask | one `##` heading per question: question, way taken, what it changes |
| `PRIVATE.md` | security finding | the finding, for the line only |
| `notes/` | as you like | anything else, but no `AGENTS.md`, `CLAUDE.md` or the like |

`ready` needs `commits.patch`. Finished means `ready`, `proposal` or
`abandoned`. Go on with your way while a question is open.

You write `package.json` yourself, all but `files`:

```json
{
 "norm": 1,
 "topic": "as in your order",
 "owner": "as in your order",
 "repository": "as in your order",
 "branch": "feature/own-postgres",
 "base": "40 hex digits of the commit your work starts from",
 "version": 1,
 "state": "working",
 "tests": {"passed": 0, "failed": 0, "failed_before": 0},
 "questions": 0,
 "private": false
}
```

Then, from the folder that holds `package` and `order.json`:

```bash
python3 <this skill>/scripts/package_norm.py seal package --order order.json
```

- `broken:` repair it and seal again. A sealed file that changes needs a new
  seal.
- `acts:` the change acts by itself, gives orders to agents or is no text, or
  a file holds characters nobody sees. Say in `HANDOVER.md` why it is needed,
  or leave it out.
- Each version is the whole package; leave no file of an older one in it.
- Where others can read the store, leave `PRIVATE.md` out, set `private` to
  true and give the finding in your last answer.
- No commit message starts a line with `Package:`; the line writes that one.
