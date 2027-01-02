# Rows the hub runner runs

A step that must not run yet gets the gates `counts.md` lists. The hub
runner holds every command row in the shared queue: a light command (lint,
grep, `node --check`) runs as the light kind on its own; any other needs
`--kind`, the queue kind it books (`operator` for a push or an install,
`test` or `iteration` for a heavy run), and `add` refuses it without one.

`--need-gb` states the disk the row takes, in whole GB. Its card shows the
number, the approval signs it, and the queue books that instead of the
learned or default need. A row that states 0, such as a clean-up, starts on
a full disk; memory, processor, heat and its line still hold it. A changed
number needs a new approval; a decision, `--script` or terminal row takes
none.
State only what the command really takes: the queue page shows it.

A command naming a script this sandbox can change (`.sh`, `.py`, `.js`,
`.mjs` or executable, file or folder writable) needs `--pin <abs
path>=<sha256>`, its absolute path as the word; `add` refuses it without
one and prints the pin. The runner runs only those bytes: every pinned file
the command runs or reads is handed over as a private copy, under another
path. Only the files a `git add`, `git commit` or `git rm` names, also behind
`git -C <dir>`, keep their own path, since git takes them by it, but not the
file of an option such as `-F`; a changed one, in the folder or in the index,
still stops the row.

Eight rows run side by side. One that waits for something outside, such as
a green run on GitHub, prints `KVB-WAITS <what for>` on every look: while
that is its newest line its place is free for the next row. Its next other
line, such as `uploading`, takes the place back. With the address of an
Actions run or a pull request on github.com after it, `KVB-WAITS
https://github.com/<owner>/<repo>/actions/runs/<id>`, the queue page shows
how many of its jobs are green, run and are red, and how old that is.
