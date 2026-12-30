---
name: kvb-skill-cleanup
metadata:
  cloud: false
description: >
  Delete legacy skills that renamed or removed skills left in Claude, Codex,
  agent and project dirs.
---

`${CLAUDE_SKILL_DIR}/scripts/legacy.py` reads the skills repository's git
history, where every rename and deletion of a skill is recorded, and
classifies each installed skill directory:

```bash
legacy.py --skills-repo <skills repo> --root <dir> [--root <dir> ...] [--json]
```

| Verdict | Meaning | Action |
| --- | --- | --- |
| `current` | shipped by the skills repository or its lock | keep |
| `project` | tracked in the git repository that holds the root | keep |
| `legacy` | renamed; the successor column names the current skill | delete |
| `removed` | deleted from the skills repository without a successor | delete |
| `unknown` | none of the above, for example the operator's own | keep, report |

## Step 1: roots

Every one that exists: `~/.claude/skills`, `~/.agents/skills`,
`~/.codex/skills`, and `.claude/skills` and `.agents/skills` of the current
repository and of every project the operator names.

## Step 2: scan and confirm

Run `legacy.py` over all roots. Show the `legacy` and `removed` rows in one
table (`| Root | Skill | Successor |`) and the `unknown` rows below it; the
`kvb-transcend` skill can carry an unknown one over. Then `AskUserQuestion`:
`Delete all legacy and removed` / `Pick per root` / `Delete nothing`.

## Step 3: delete

- Every root, the home folders too: the scan's command once more, with one
  `--delete <path>` per confirmed row in place of `--json`. No installer
  does it: `make install` replaces only the folders it copies and leaves a
  renamed skill's old one in place.
- A path it reports as `kept` holds a file, a link or an empty folder that
  this repository never shipped under that name, so somebody else made it, or
  something nobody may read: name it with the reason and leave it. It goes
  only when the operator asks for that path.
- Where the sandbox does not let the agent write, the same command goes to
  the `kvb-org-operator` skill as an operator command.
- A settings file whose hook command still points into a deleted skill
  directory is reported with its line; settings files stay the operator's.

## Step 4: verify

Run `legacy.py` again: no `legacy` or `removed` row may remain in a cleaned
root. Report the before and after counts per root.
