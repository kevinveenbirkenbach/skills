# Release texts in a cloud session

Nobody answers here, so no step waits for an answer. This file adds to the
steps of `SKILL.md`; where the two differ, this one counts. `<version>` is
the tag without its `v`, also for `councilroot.py release <version>`. Without
the `kvb-think-brainstorm` skill write down three options and keep the
strongest.

## 1. Listen to the task text

The clone is shallow, and then `git describe` misses the newest tag or finds
none. Fetch first:

```bash
test "$(git rev-parse --is-shallow-repository)" = false || git fetch --unshallow origin
git fetch --tags origin
```

The task text is the owner's one answer; do not run the `kvb-think-listen`
skill. Write `<drafts>/listen.yml` from it. A key it leaves open gets the
value below and a line under `assumptions`; no key is left away.

| Key | When the task text is silent |
| --- | --- |
| `tag` | the newest tag raised by the bump of the changelog entry (step 2) |
| `languages` | English |
| `audience` | the readers the README speaks to |
| `highlights` | every benefit, none left out |
| `leave_out` | nothing |
| `channels` | every channel a release skill of the project covers; without such skills every channel of the table in step 4, one `newsletter-<audience>` per audience |

A tag the task gives stands, also against the bump: name the difference in
the hand-over. Channels are written in small letters with dashes, as their
folders are.

```yaml
tag: v1.4.0
languages: [en]
audience: [customers]
highlights: all
leave_out: []
channels: [changelog, blog, linkedin-post]
assumptions:
  languages: the task names none, so English
open:
  - fact: "Example Ltd"
    about: the customer the task names for the restore benefit
```

## 2. Collect

- An `Unreleased` block counts as the entry of this release. A change it
  misses goes into the hand-over; the entry others wrote stays.
- An entry you write goes onto your branch, as `cloud.md` of the
  `kvb-release-changelog` skill says, before step 3. It is the whole
  `changelog` channel: no draft, one language, the one of `CHANGELOG.md`.

## 3. Brief

- Each line of `brief.yml` with a number, a date or a link ends with the
  place that proves it, read from the last commit. `version` is the tag of
  `listen.yml` and needs none; `date` waits until the tag exists. Write
  numbers as digits, else the check does not see them:

  ```yaml
  - "Restore: 40 s instead of 90 s, 10 GB on one laptop"  # CHANGELOG.md:14 docs/speed.md:3-9
  - "Folders that start with a dot are kept"  # 3f2a9c1
  ```

- A measured number keeps its conditions: on what, with how much.
- A price, a date, a promise or the name of a customer or another person
  that no file of the repository proves stays out of the brief, every draft
  and the changelog, and so does a quote whose words the task does not give.
  Add it at the end of `open` in `listen.yml`: one `fact` for each piece that
  would give it away, the short form of a name too. One statement of the
  task is one question; then go on:

  ```bash
  cloud-agent ask --operator public-name --way "left out of every text" \
    "v1.4.0: may the texts name the customer of the restore benefit? Fact 1 under open in listen.yml of the package"
  ```

  Everybody can read the question on the pull request: it says where the fact
  stands, never the fact.

## 4. Hand each channel its slice

A method skill that is not installed: write that channel yourself from
`brief.yml` and say so in the hand-over.

## 5. Check

Run `scripts/drafts.py` next to this file with one argument per draft, its
path and the bounds of its channel (`w` words, `c` characters, `c23`
characters with a link counted as 23; a mere maximum starts at 1), until it
exits 0:

```bash
python3 <this folder>/scripts/drafts.py --repo <root> --drafts <drafts> \
  blog/en.md=600-1200w mastodon/en.txt=1-500c23
```

A number or link it misses gets its place in the brief or leaves the draft.
It sees digits, not sense: read once more that each number says what its
place says, and that no sentence promises more.

## 6. Hand over

- The drafts are words in the owner's name: no commit, pull request or
  comment holds one. Copy the whole `<drafts>` folder, `listen.yml` included,
  to `notes/release-<version>/` of the package you give
  `cloud-agent handover`, a folder outside the repository.
- Only the changelog entry goes onto your branch. Without a new entry the
  branch stays empty.
- The pull request gets the table the check prints and how many questions
  are open, nothing from `listen.yml`.
- A cloud session sets no tag and does not release, publish, post or mail.
