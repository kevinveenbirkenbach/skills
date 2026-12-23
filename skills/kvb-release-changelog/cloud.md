# Changelog entry in a cloud session

Nobody answers here, so nothing below ends in a question. Each section
replaces the step it names in `SKILL.md`; the others stay as they are.

## 0. Listen

Do not run the `kvb-think-listen` skill: the task text, or `listen.yml` from
the `kvb-release` skill, is the owner's answer. What it leaves open: the tag
is the base raised by your bump, the readers are the ones the README speaks
to, nothing is left out. Name each such assumption below the message.

## 1. Find the range

The clone is shallow, and then `git describe` misses the newest tag or finds
none: *no tag* in `special.md` counts only after this fetch.

```bash
test "$(git rev-parse --is-shallow-repository)" = false || git fetch --unshallow origin
git fetch --tags origin
```

- Commits you made for this task are no part of the range.
- When `gh run list` is refused:
  `gh api "repos/<owner>/<name>/actions/runs?head_sha=<sha>&per_page=100"`.

## 2. Unproven facts

- A price, a date, a promise or the name of a customer that only the task
  text gives stays out of the entry, which everybody can read. Ask once for
  each and go on; the question, public too, never holds the fact:

  ```bash
  cloud-agent ask --operator public-name --way "left out of the entry" \
    "v1.4.0: may the changelog name the customer the task gives for the restore fix?"
  ```

- A contributor without a URL in earlier entries: a commit address
  `<number>+<login>@users.noreply.github.com` gives
  `https://github.com/<login>`. Without that the line stays out:
  `cloud-agent ask --way "left the line out" "Which URL stands for <name> in the changelog?"`,
  the name alone, never the e-mail address.

## 5. Output

Print the message, the bump and the lint result as `SKILL.md` says. Then the
entry goes onto your branch, the one text of a release that does:

1. Put it into `CHANGELOG.md` above the newest version, below the line
   `## [Unreleased]`; an existing one is extended, a missing file starts with
   `# Changelog`. A version heading would tell pkgmgr that the version is out.
2. Lint the whole file as `lint.md` step 4 says.
3. Commit that file alone on your own branch and push it. The commit body
   says: `pkgmgr release` writes the entry itself, so whoever releases passes
   the message and first deletes the block below *Unreleased*.

Never touch a version file, set a tag or run `pkgmgr release` here.
