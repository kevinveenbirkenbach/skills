# 261 - Signed Rules Fire Where They Were Meant To

## User Story

As the operator, I want a rule I sign in the Allow similar commands dialog
to allow exactly the asks it says it allows, in every directory I chose,
until I turn it off, so that I stop answering the same ask by hand after
signing a rule for it.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-06 ~21:40, a rule signed for a
   `gh api graphql -f query='…' --jq '…'` ask that never fired. Live
   count over `~/.local/state/kvb-orchestrator`: 22 live ask rules allow
   13 of 4743 stored asks. Two causes in `pattern_allows()`
   (`orchestrator/client/signing.py`):
   - the scope is the exact cwd of the ask the rule was built from, so a
     rule for "All agents" never reaches another worktree (6583 regex hits
     lost);
   - `CHAINED` refuses any command holding `; & | $ < > ( )`, a backtick
     or a line break anywhere, even inside single quotes: 3196 of 4743
     asks (67 %) can never be allowed by any rule.

   The dialog let the operator sign the rule although its own ask showed
   as a ❌ near miss and "Would allow 0 of the last 200 asks".
2. **Scope by checkmark**: the dialog offers four nested scopes as
   checkmark chips, one picked at a time: Directory (the ask's cwd),
   Worktree (its worktree root and below), Repo (the repository and every
   worktree or clone of it) and Global (every directory). Default: Repo.
   The rule's sentence names the pick, for example "in skills and its
   worktrees". The Directory glob under For experts stays editable and
   follows the pick. Repo: the scope is a path prefix; worktrees inside
   the repository folder are covered, worktrees elsewhere are not and need
   their own rule (operator pick 2026-12-09).
3. **No end date by default**: a new rule never expires. A "Time-bound"
   switch shows the date field with its 1, 7 and 30 day chips; off again,
   the rule is open-ended.
4. **Quotes and segments**: one parser decides for the permission hook,
   the dialog's count and the wizard's ✅/❌ examples (SPOT).
   - Text inside single quotes is text: bash expands nothing there.
   - `<word>` never matches a word with a leading "-", nor one containing
     `*`, `?`, `[` or `~`, in old and new rules alike. Options are written
     out in the pattern (operator pick 2026-12-09).
   - A command chained by `|`, `&&`, `||` or `;` outside quotes passes
     only when every segment is allowed by some live rule.
   - Still never allowed by a rule: `>` or `<` redirections, `$(…)`,
     backticks, `$` outside single quotes (also inside double quotes), a
     trailing `&`, `( … )` subshells, line breaks, and every command
     `warnings()` flags.
   - Rejected: single quotes only without segments (keeps most real
     chains manual); keeping the block (the wizard would refuse two thirds
     of all asks).
5. **No dead rules**: Sign stays disabled while the drafted rule does not
   allow its own ask; the reason names the failing check: the scope, the
   tool, or the character and its position that blocks it.
6. **Existing rules**: their signatures stay valid as signed. The rules
   list shows per rule how many of the last 200 asks it allows; a rule
   with 0 is flagged and offers a re-sign with the new defaults, which
   needs the operator's signature like any rule.
7. **Glitch**: the stray "nullnull" line under the rule sentence is gone.
8. **Out of scope**: rule kinds other than ask, changing a stored rule
   without a new signature.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Cause measured: exact-cwd scope + CHAINED block"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔐 A · Matcher"]
        A1["🧩 One parser: single quotes as text, segments split on | && || ;"] --> A2["⛔ Redirects, $( ), backticks, $ outside single quotes stay blocked"]
        A2 --> A3{"🧪 Matcher table + negative controls green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🪪 B · Dialog"]
        B1["☑️ Scope chips Directory / Worktree / Repo / Global"] --> B2["♾️ Open-ended default, Time-bound switch"]
        B2 --> B3["🚫 Sign disabled while the own ask is not allowed, reason shown"]
        B3 --> B4["📋 Rules list: hits per rule, 0-hit flag, re-sign"]
        B4 --> B5{"🧪 Unit + E2E green?"}
        B5 -- "🔴 no: fix" --> B1
        B5 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Matcher

- [x] A rule built from `gh api graphql -f query='query{node(id:"X"){… on T{path}}}' --jq '.a | "\(.b)"'`
      allows that command and the same command with another id.
- [x] `ls 'a;b'` is allowed by a rule for `ls <word>`; `ls a; rm b` is
      not unless a live rule also allows `rm b`.
- [x] `git log | head -5` passes when rules allow both segments and is
      refused when only one segment is allowed.
- [x] `echo x > f`, `echo $(id)`, ``echo `id` ``, `echo "$HOME"`,
      `sleep 1 &`, `(cd a)` and a two-line command are refused by every
      rule.
- [x] A gh call is refused by every rule, also one signed before, when its
      jq program holds a word that may read more than the answer (`env`,
      `$ENV`, `input`, any word off the list), when it names another host
      than GitHub, or when it glues a short option to more letters, which
      may hide either (`rule_match.refusal()`, `gh_calls.problem()`,
      `tests/test_gh_calls.py`).
- [x] So is one with a `*`, `?` or `[` outside quotes that a file planted in
      the folder could turn into an option, a jq program, a field or another
      address, such as `--jq*` beside a file `--jq=env`. A glob behind a first
      folder that is spelled out stays allowed, such as
      `repos/x/y/actions/runs?per_page=5` (`gh_calls.expanding()`).
- [x] `gh api graphql` under a rule runs queries and, of all mutations, one
      `resolveReviewThread` call on its own. Any other mutation, a query or a
      body from a file and another spelling of that address ask the operator
      (`gh_calls.graphql_problem()`).
- [x] The permission hook, `/api/rules/suggest` and the dialog's examples
      call the same function (`rule_match.rules_problem()`, split out of
      `signing.py`).

### Scope and expiry

- [x] The dialog shows the chips Directory, Worktree, Repo and Global;
      Repo is preselected and the sentence names its directory.
- [x] A Repo rule drafted in one worktree of the skills repository allows
      the same command in another worktree or clone of it, and not in
      another repository.
- [x] A new rule's expiry is never unless the Time-bound switch is on;
      the switch shows the date and the 1, 7 and 30 day chips.

### Dialog

- [x] Sign is disabled while the draft does not allow its own ask, and
      the reason names scope, tool, or the blocking character with its
      position.
- [x] The rules list shows each ask rule's hits among the last 200 asks
      and flags a rule with 0, offering a re-sign.
- [x] No "nullnull" text appears in the dialog.

### Tests

- Unit:
  - [x] a matcher table covers every criterion of the Matcher group, with
        negative controls for each blocked form.
  - [x] the scope chips map to the expected globs for a repo root, a
        `.state/` clone and a `.worktrees/` checkout.
- Integration:
  - [x] `POST /api/rules/suggest` for the gh graphql ask returns
        `matched` ≥ 1 and leaves the ask out of `refused`.
- E2E:
  - [x] Chromium at 1366 and 390 px: sign a Repo rule for the gh graphql
        ask; a second ask of the same shape from another worktree is
        allowed without a card; a draft for `echo x > f` keeps Sign
        disabled with its reason; screenshots.
