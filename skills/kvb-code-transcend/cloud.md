# Carrying tests over in a cloud session

This machine and its scratch files are gone after the session, and nobody
confirms a pick. So you pick, write and commit yourself, in a form that one
`git revert` takes back. Every step of `SKILL.md` stays, except where a point
below replaces it.

## Step 1: what this session wrote

There are no peers, and nobody remembers an earlier decision, so neither
`transcend.py scan` nor its `mark` is needed. List the files yourself; set
`scratch` to the folders outside the repository you wrote to:

```bash
find ${scratch:?} -type f -size -1000k \( -name '*.py' -o -name '*.sh' -o -name '*.js' -o -name '*.mjs' -o -name '*.ts' -o -perm -u+x \) \
  -not -path '*/.git/*' -not -path '*/node_modules/*' -not -path '*/__pycache__/*' -not -path '*/site-packages/*'
git ls-files --others --exclude-standard
```

Add by hand what stands in no script: the checks you ran inline and the numbers
you noted.

## Step 3: pick by rule, ask nobody

- **Carry** what guards a line this branch changed, or a cause the task names,
  and fits the test tree and framework that are there.
- **Drop** what you did not write yourself, without running it; what a test of
  the repository already guards; what only printed something and measures no
  kept optimization; what needs a key, a host or a file of this machine.
- **Leave out and ask** what needs a new framework, dependency or language, or
  fits no rule here, in one question:
  `cloud-agent ask --way "left it out" "<one plain sentence on all of them>"`.
  Without that command the sentence goes into the description of the pull
  request.

## Step 4: write and commit

- Before the commit read each file for keys, hosts, paths of this machine and
  personal data: a probe often holds one. Everybody can read the commit: a
  probe that proves an unfixed security hole goes only into `PRIVATE.md`, the
  file of the hand-over package that never reaches GitHub.
- Show the negative control: break the guarded line, see the test fail, restore
  it.
- One commit per candidate, with its path named, pushed to your own branch at
  once. Give each test its own place or file: neighbours cannot be reverted
  alone.

## At most three rounds

A round is steps 1 to 4. Its numbers come from this machine: how many
candidates are open, that is neither carried, dropped nor asked about, how many
tests of the repository pass and how many seconds they take, each before and
after. For a carried benchmark also its number before and after. Stop after the
third round, and earlier when no candidate is open or a round carried less than
five percent of the open ones.

## Output

The table goes into the description of the pull request, below what stands
there, one row per candidate, dropped ones too, and below it one line per round:

`Round <n>: open <before> -> <after>, tests <before> -> <after>, seconds <before> -> <after>`
