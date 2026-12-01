# 133 - Match Card Pull Request Links

## User Story

As the operator, I want every Match card that names a pull request to link
to it, so that I can open the PR from the card before I decide.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Any PR reference**: a card links every PR its command or reason names:
   `gh pr <verb> <number>` with `--repo`/`-R <owner>/<repo>`, a
   `https://github.com/<owner>/<repo>/pull/<number>` URL, and
   `<owner>/<repo>#<number>`. Rejected: only `gh pr` commands (misses PRs
   named in the reason).
2. **Repo from the directory**: a `gh pr <verb> <number>` without `--repo`
   takes owner and repo from the card's directory when it reads
   `.../github.com/<owner>/<repo>[/...]`; otherwise it gets no link.
3. **One chip per PR**: next to the card's pills, `bi-github` icon and
   `<owner>/<repo>#<number>`, opening `https://github.com/<owner>/<repo>/pull/<number>`
   in a new tab with `rel="noopener noreferrer"`; duplicates collapse, at
   most 3 chips.
4. **Strict parts**: owner and repo match `[A-Za-z0-9_.-]{1,100}`, the number
   `[1-9][0-9]{0,6}`; anything else yields no link, so a card never links a
   host other than github.com.
5. **GitHub cards unchanged**: GitHub PR and issue cards (req 125) keep their
   own links and get no extra chip.
6. **Focus mode and plain links** (operator pick 2026-11-30): the focus-mode
   head shows the same chips, and `http://` and `www.github.com` URLs count
   too; the chip always opens `https://github.com/...`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔗 A · Links"]
        A1["🔎 Parse PR references from command, reason and directory"] --> A2["🧩 Chip next to the pills"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Parsing

- [ ] `gh pr merge 108 --repo infinito-nexus/gui --disable-auto` yields
      `infinito-nexus/gui#108`.
- [ ] `gh pr view 7 -R a/b`, `https://github.com/a/b/pull/7` and `a/b#7`
      each yield `a/b#7`; all three together yield one chip.
- [ ] `gh pr merge 108` with directory
      `/home/x/Repositories/github.com/infinito-nexus/gui` yields
      `infinito-nexus/gui#108`; with directory `/tmp/x` it yields none.
- [ ] `https://evil.example/a/b/pull/7`, `a/b#0`, `a/b#12345678` and an owner
      with a space yield none.
- [ ] Five distinct references yield three chips.

### Card

- [ ] A command card naming a PR shows one `a.match-pr-link` per PR in the
      pill row, `target="_blank"`, `rel="noopener noreferrer"`, with an
      accessible name.
- [ ] A GitHub PR card shows no `a.match-pr-link`.
- [ ] The focus-mode head of an agent card shows the same chips; a GitHub
      card's focus head shows none.
- [ ] `http://github.com/a/b/pull/7` and `http://www.github.com/a/b/pull/7`
      each yield `a/b#7`.

### Tests

- Unit:
  - [ ] Parser cases above, run in node.
  - [ ] The chip renders inside the card head with its href and rel.
- Integration:
  - n/a: no server change; the hub serves command, reason and directory
    already.
- E2E:
  - [ ] A Match spec shows the chip on a seeded `gh pr merge` command card
        at 1920, 1366 and 390 without horizontal overflow, and its href is
        the PR URL.
