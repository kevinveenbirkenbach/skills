# Release texts in a cloud session

Nobody answers here, so every step ends without a question. The sections
below replace the steps of the same number in `SKILL.md`.

## 1. Listen to the task text

The task text is the owner's one answer; do not run the `kvb-think-listen`
skill. Write `<drafts>/listen.yml` from it. A key it leaves open gets the
value below and a line under `assumptions`; the key is there even when empty.

| Key | When the task text is silent |
| --- | --- |
| `tag` | the newest tag raised by the bump of the changelog entry |
| `languages` | English |
| `audience` | the readers the README speaks to |
| `highlights` | every benefit, none left out |
| `leave_out` | nothing |
| `channels` | every channel a release skill of the project covers; without such skills every channel of the table in step 4, one `newsletter-<audience>` per audience |

```yaml
tag: v1.4.0
languages: [en]
audience: [customers]
highlights: all
leave_out: []
channels: [changelog, blog, mastodon]
assumptions:
  languages: the task names none, so English
open:
  - fact: "Example Ltd"
    about: the customer the task names for the restore benefit
```

## 2. Collect

The clone is shallow, and then `git describe` misses the newest tag or finds
none. Fetch before you ask it:

```bash
test "$(git rev-parse --is-shallow-repository)" = false || git fetch --unshallow origin
git fetch --tags origin
```

A changelog entry you write first goes onto your branch, as `cloud.md` of the
`kvb-release-changelog` skill says, and is committed before step 3.

## 3. Brief

- Each line of `brief.yml` with a number, a date included, ends with the
  place that proves it, read from the last commit. `version` is the tag of
  `listen.yml` and needs none; `date` is left out before the tag exists:

  ```yaml
  - "Restore: 40 s instead of 90 s"  # CHANGELOG.md:14
  - "Backup: 1,200 files a minute"  # docs/backup.md:8-9 3f2a9c1
  ```

- A price, a date, a promise or the name of a customer that no file of the
  repository proves stays out of the brief, every draft and the changelog.
  Put it under `open` in `listen.yml`, `fact` holding nothing but the name,
  price or date itself, and ask once for each, then go on:

  ```bash
  cloud-agent ask --operator public-name --way "left out of every text" \
    "v1.4.0: may the texts name the customer of the restore benefit? See open in listen.yml, line 11"
  ```

  Everybody can read the question on the pull request: it says where the fact
  stands, never the fact.

## 4. Hand each channel its slice

A method skill that is not installed: write that channel yourself from
`brief.yml` and say so in the hand-over.

## 5. Check

Run `scripts/drafts.py` next to this file with one argument per draft, its
path and the bounds of its channel (`w` words, `c` characters, `c23`
characters with a link counted as 23), until it exits 0:

```bash
python3 <this folder>/scripts/drafts.py --repo <root> --drafts <drafts> \
  blog/en.md=600-1200w mastodon/en.txt=1-500c23
```

A number it misses in the brief gets its place there or leaves the draft.

## 6. Hand over

- The drafts are words in the owner's name: no commit, pull request or
  comment holds one. Copy the whole `<drafts>` folder to
  `notes/release-<tag>/` of the package you give `cloud-agent handover`, a
  folder outside the repository.
- Only the changelog entry goes onto your branch.
- The pull request gets the table the check prints and the number of open
  facts, nothing from `listen.yml`.
- A cloud session sets no tag and does not release, publish, post or mail.
