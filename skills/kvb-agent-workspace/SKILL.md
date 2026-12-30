---
name: kvb-agent-workspace
metadata:
  cloud: false
description: >
  Code OSS write access to a repository: workspace folder,
  additionalDirectories, restart. Trigger on "darf nicht schreiben", "Ordner hinzufügen".
---

Claude Code in Code OSS writes only to the folders of the open workspace,
read once when a session starts, and to the
`permissions.additionalDirectories` of `~/.claude/settings.json`, which a
running session reloads at once. `${CLAUDE_SKILL_DIR}/scripts/workspace.py`
adds a directory to both, so the editor shows it and the session writes
there without a restart, and checks the result deterministically:

```bash
workspace.py locate --folder <dir> --root <dir>
workspace.py add <dir> --workspace <file> [--settings <file>] [--dry-run]
workspace.py check <dir> [--workspace <file>] [--settings <file>]
```

## Step 1: the workspace file

`workspace.py locate --folder <current project root> --root ~/Workspaces`
lists the workspace files that already hold the current project. Pass the
path as the editor opened it: through a linked folder, `../` entries mean
what the editor reads. More than one: `AskUserQuestion` which one is open;
none: ask for the file.

## Step 2: add

`workspace.py add <dir> --workspace <file> --dry-run` shows what changes.
Both files lie outside the sandbox and stay the operator's, so the add
itself goes to the `kvb-org-operator` skill as an operator row with the same
command without `--dry-run`. A repository not cloned yet gets its clone row
first; `add` refuses a directory that does not exist.

## Step 3: restart check

After the row ran, `workspace.py check <dir> --workspace <file>`:

| Last line | Meaning | Next |
| --- | --- | --- |
| `writable: yes` | the session writes there | done |
| `restart: needed` | in the settings file, yet the session did not reload it | the operator restarts the session (`claude --resume <session id>` or reload the Code OSS window) |
| `restart: not enough, add it first` | not in the settings file; the workspace file alone takes a restart | back to step 2 |
