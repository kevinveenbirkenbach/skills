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

Eight rows run side by side. One that waits for something outside, such as
a green run on GitHub, prints `KVB-WAITS <what for>` on every look: while
that is its newest line its place is free for the next row. Its next other
line, such as `uploading`, takes the place back.
