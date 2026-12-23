# Coverage of a security.py scan

The score counts only files medusa scans; its types, exclusions and limits
come from its source.

- `not covered`: a type medusa never scans (`*.j2`, `Makefile`), a type only
  a linter reads that is missing (`*.tf`, `*.ps1`, `*.xml`), or a file pattern
  it skips (`*.min.js`, `*.map`). Review them by hand. One scanner is enough
  to count: without `shellcheck` a `*.sh` file is only read for attack
  signatures.
- `run incomplete`: a scanner passed `--timeout` or the run `--deadline`,
  mostly on a loaded CPU or a long file. A plain `PER_SCANNER_TIMEOUT` number
  counts as ignoring `MEDUSA_SCANNER_TIMEOUT`, even if read elsewhere.
- Linters: medusa runs without your `PATH`, so it uses only what it finds in
  its own Python environment. One it looks up on `PATH` alone (`modelscan`) or
  that starts other programs (`semgrep`) adds nothing there. Of your variables
  it sees `LANG`, `LC_ALL`, `TMPDIR` and those with `MEDUSA_` in the name, and
  it can import the Python packages installed for you alone.
- `never covers`: a rerun does not help; the file stays over medusa's limit
  or out of its scan.
- On exit 4 keep the quotes of the hand value (zsh expands a bare `~100`) and
  pass the criticals you found as `--critical`.
