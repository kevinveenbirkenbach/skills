# Changelog entry in a cloud session

Nobody answers here, so no step waits for an answer. This file adds to the
steps of `SKILL.md`; where the two differ, this one counts.

## 0. Listen, then brainstorm

Do not run the `kvb-think-listen` skill: the task text, or `listen.yml` from
the `kvb-release` skill, is the owner's answer. Where it is silent, the tag
is the base raised by your bump, the readers are the ones the README speaks
to, and nothing is left out. A tag the task gives stands, also against your
bump. Name each assumption and such a difference below the message. Without
the `kvb-think-brainstorm` skill weigh the words of each line yourself.

## 1. Find the range

The clone is shallow, and then `git describe` misses the newest tag or finds
none: *no tag* in `special.md` counts only after this fetch.

```bash
test "$(git rev-parse --is-shallow-repository)" = false || git fetch --unshallow origin
git fetch --tags origin
```

- Commits you made for this task are no part of the range.
- When `gh run list` is refused, ask
  `gh api "repos/<owner>/<name>/actions/runs?head_sha=<sha>&per_page=100"`.
  When that fails too, write *workflows: not read* below the message.

## 2. Sort into sections

- A price, a date, a promise, a quote or the name of a customer or another
  person that only the task text gives stays out of the entry, which everybody
  can read. One statement of the task is one question, a price with
  `--operator money`; then go on. When `kvb-release` runs you, do step 3 of its
  `cloud.md` instead: one question for all texts. The question is public too
  and never holds the fact:

  ```bash
  cloud-agent ask --operator public-name --way "left out of the entry" \
    "<tag>: may the changelog name the customer the task gives for the restore fix?"
  ```

- A contributor without a URL in earlier entries: a commit address (`%aE`)
  `<number>+<login>@users.noreply.github.com` gives
  `https://github.com/<login>`. Without that the line stays out; name the
  person below the message and ask for the URL, never with the e-mail
  address: `cloud-agent ask --way "left the line out" "Which URL stands for
  <name> in the changelog?"`

## 5. Output

Print the message, the bump and the lint result as `SKILL.md` says. Then,
other than on the laptop, the entry goes into `CHANGELOG.md` on your branch:

1. It stands above the newest version, below the line `## [Unreleased]`. A
   block that is there gets your lines under its own labels; a missing file
   starts with `# Changelog`. A version heading would tell pkgmgr that the
   version is out.
2. Lint the changed `CHANGELOG.md` itself, as `lint.md` step 4 does with a
   copy, or by hand as `special.md` says.
3. Commit that file alone as `docs(changelog): entry for <tag>`. The commit
   body, and a line below the message, say: `pkgmgr release` writes the entry
   itself, so whoever releases passes the message and first deletes the
   *Unreleased* heading with its block.
4. Search the commit for each fact you left out (`git show | grep -inF
   "<fact>"`), then push your own branch; within `kvb-release` its step 5
   comes before the push.

Never touch a version file, set a tag or run `pkgmgr release` here.
