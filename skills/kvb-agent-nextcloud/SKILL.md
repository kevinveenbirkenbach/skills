---
name: kvb-agent-nextcloud
description: >
  Mirror private Nextcloud folders locally; share a file with one account.
---

Work on files from Nextcloud without a browser login each time. The script
decides, checks and reads back; its docstring names every command and flag.

```bash
N="python3 ${CLAUDE_SKILL_DIR}/scripts/nextcloud.py"
```

## Credential

`sync`, `upload` and `share` read an app password from the first line of
standard input. The credential provider the operator approved for exactly this
purpose writes it there:

```bash
<provider> | $N sync ...
```

- No approved provider, or no app password in it: say so and stop. Never take
  the login of a password vault, a browser cookie or a password from a chat
  instead, and never create an app password unasked.
- Never put the password into an argument, a variable, a file or a log, and
  never print what the provider writes.
- An app password opens the whole account. Only the script keeps to the rules
  below, so give the pipe to nothing else.

## Mirror

Look into the local copy first; `verify` checks it offline.

```bash
<provider> | $N sync --server https://<cloud> --user <account> \
  --remote "<folder>" --folder-id <id> --root <private folder> \
  --max-entries 5000 --max-file-mib 2048 --max-total-gib 2 --keep-free-gib 15
```

- `--root` has mode 700 and lies outside every repository. The files land in
  `<root>/<folder>/`, the index beside it in `<root>/index-<id>.json`. An
  index of this form that is already there is taken over.
- `--folder-id` is the number in the address of the folder. It guards against
  another folder under the same name.
- Set the limits from `df` and from what the operator wants to keep free. The
  script fetches a file only when all of them hold afterwards.
- Only new and changed files are fetched. What vanished on the server stays in
  the local copy and is counted under `not_listed_any_more`. A file changed
  locally is never overwritten, it is a `conflict`.
- Names that look like credentials are left out, with everything below such a
  folder. The report names them by file id only.
- Exit code 1 with `"complete": false` means that something is missing: name
  the reasons, do not raise a limit on your own.
- It is a copy to work with, no backup: a new version replaces the old one.
  Results go back through `upload`, never by syncing the folder upwards.

## Upload and share

Each needs the operator's order for this file and this receiver. A mirror run
never leads to one by itself.

1. `$N upload --file <local> --to "<folder>/<name>" [--receiver <account>]`
   creates the file, or replaces the version of `--replace-etag`. It compares
   the stored bytes and prints file id and SHA-256.
2. `$N share --path "<folder>/<name>" --file-id <id> --sha256 <hash>
   --receiver <account>` with the values of step 1. Look the account up, never
   guess it.
3. Send the printed link only after exit code 0.

- Both refuse when the file or a folder above it is open to anybody but the
  receiver, when his access is more than reading, and inside a folder that
  somebody else shared. Choose a private folder then; never remove a share to
  get through.
- There is no public link, no group and no folder share here.
- After an interruption run the same command again: it finds what is already
  there and makes no second file or share.
