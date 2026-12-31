# Coverage of a security.py scan

The score counts only files medusa scans; its types, exclusions and limits
come from its source.

- `not covered`: a type medusa never scans (`*.j2`, `Makefile`), a type only
  a linter reads that is missing here (`*.tf`, `*.ps1`), or a file pattern it
  skips (`*.min.js`, `*.map`). Review them by hand. One scanner is enough to
  count: without `shellcheck` a `*.sh` file is only read for attack signatures.
- The settings file of a linter in the change (`.bandit`, `.gitleaks.toml`,
  `.semgrepignore`) is read like any other text and switches nothing off.
- `run incomplete`: a scanner passed `--timeout` or the run `--deadline`,
  mostly on a loaded CPU or a long file. A plain `PER_SCANNER_TIMEOUT` number
  counts as ignoring `MEDUSA_SCANNER_TIMEOUT`, even if read elsewhere.
- Of your variables medusa and its linters get `PATH`, `LANG`, `LC_ALL`,
  `TMPDIR`, those of a proxy or a certificate and those with `MEDUSA_` in the
  name. A linter installed later scans
  its files again.
- An accepted finding counts in every worktree and clone of the repository it
  was accepted in, and in no other one.
- `never covers`: a rerun does not help; the file stays over medusa's limit
  or out of its scan.
- On exit 4 keep the quotes of the hand value (zsh expands a bare `~100`) and
  pass the criticals you found as `--critical`.
