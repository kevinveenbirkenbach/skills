# Rows the hub runner runs

A step that must not run yet gets the gates `counts.md` lists. The hub
runner holds every command row in the shared queue: a light command (lint,
grep, `node --check`) runs as the light kind on its own; any other needs
`--kind`, the queue kind it books (`operator` for a push or an install,
`test` or `iteration` for a heavy run), and `add` refuses it without one.

A command naming a script this sandbox can change (`.sh`, `.py`, `.js`,
`.mjs` or executable, file or folder writable) needs `--pin <abs
path>=<sha256>`, its absolute path as the word; `add` refuses it without
one and prints the pin. The runner runs only those bytes.
