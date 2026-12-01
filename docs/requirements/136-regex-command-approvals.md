# 136 - Regex Command Approvals Under Rules

## User Story

As the operator, I want to allow recurring commands by regex from an Ask
card, with a deterministic helper and every rule (Claude's and mine) listed
under Rules, so that safe repeats run without me and I see at a glance who
allows what.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Regex as second pattern type**: an Ask rule matches by glob (today) or
   by an anchored full-match regex. Safe subset only: no backreferences, no
   lookarounds, at most 300 characters, compiled once. Chained (`&&`, `;`,
   `|`) and warned commands never auto-run, whatever the pattern. Rejected:
   replacing glob (breaks the signed rules in force); glob only (cannot say
   "digits only").
2. **Wizard and CLI on one core**: right-click on an Ask card, or its
   tooltip action, "Allow similar commands…" opens a wizard. The command is
   split into words; each word is ticked literal, any number, any sha, any
   word or any path below a directory. The wizard builds the regex and
   live-counts which of the last 200 asks it would have allowed, listing
   those it would newly allow. A CLI `rules.py suggest "<command>"` uses the
   same Python generator. No AI anywhere. The rule is saved signed with the
   passkey, as today. Rejected: wizard only; CLI only.
3. **Claude rules read-only, with clash flags**: Rules shows two labelled
   groups, "Claude" (permissions allow, ask and deny from
   `~/.claude/settings.json` and the project `.claude/settings.json`, each
   with the file it came from) and "Operator" (hub, signed). A hub rule
   that a Claude deny or ask entry contradicts gets a warning naming that
   entry. The hub never writes `settings.json`. Rejected: a copy-as-Claude
   button; two-way sync.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · Regex rules"]
        A1["🔣 Safe-subset regex type next to glob"] --> A2["🧰 Shared generator and rules.py suggest"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖱️ B · Wizard and overview"]
        B1["🪄 Right-click wizard with live count"] --> B2["📚 Claude and Operator groups, clash flags"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Where It Lives

- **Regex type**: a signed rule payload carries the optional field
  `"syntax": "regex"` (`signing.regex_rule()`); a payload without it is a
  glob rule of the shape signed before, so its signature verifies
  unchanged. `signing.regex_problem()` holds the safe subset,
  `signing.command_allowed()` matches with `fullmatch` after the chained
  and warned guards of `pattern_allows()`. Only an ask rule takes a regex.
- **Generator**: `orchestrator/client/rules.py`, the CLI
  `rules.py suggest "<command>" [--pick <n>=<class>]` and the module the hub
  loads as `signed.suggester`. Word classes: `literal`, `number`
  (`[0-9]+`), `sha` (`[0-9a-f]{7,40}`), `word` (any unquoted word, or any
  text inside the word's quotes) and `path` or `path:<directory>` (any path
  below the directory whose segments start with no dot, so neither `..`
  nor a hidden entry passes). Defaults: digits are a number, 7 to 40 hex
  digits a sha, everything else literal.
- **Hub**: `POST /api/rules/suggest` (`allowing.Allowing.suggest_rule`)
  answers the wizard with the words, the regex and the count of the last 200
  asks; `GET /api/rules/claude` lists the Claude permission entries per
  settings file from the host writer's `firewall/view.json`, read-only, and
  the clashes. The hub reads no `settings.json` itself and writes none.
- **Page**: `page-allow.js` (wizard, Ask card button, opened by the
  context menu entry in `page-context.js`), `page-rules.js` (Claude and
  Operator groups, clash pill, pattern type in the New rule form).

## Acceptance Criteria

### Regex rules

- [x] A regex rule `^gh api graphql -f query='[^']*' --jq '[^']*'$`
      auto-accepts that ask; the same command with `&& rm -rf x` stays an
      Ask card.
- [x] A regex with a backreference, a lookaround or over 300 characters is
      refused at save, with the reason.
- [x] Glob rules in force keep matching exactly as before (unchanged
      signatures verify).

### Helper

- [ ] Right-click on an Ask card shows "Allow similar commands…"; the
      tooltip offers the same action; the wizard opens pre-filled with the
      card's tool, command and directory.
- [ ] Ticking a sha word as "any sha" puts `[0-9a-f]{7,40}` in its place;
      the live count of the last 200 asks updates within 1 s.
- [x] `rules.py suggest` prints the same regex as the wizard for the same
      picks.

### Overview

- [ ] Rules shows the groups "Claude" and "Operator"; every Claude entry
      names its settings file.
- [ ] A hub allow rule covering a command a Claude deny or ask entry names
      shows the clash warning with that entry.

### Tests

- Unit:
  - [x] Generator per word class, safe-subset check, regex matcher with the
        chained and warned guards, clash detection.
  - [x] Wizard and CLI give the same regex for the same picks.
- Integration:
  - [x] Saving a signed regex rule makes a matching Ask card auto-accepted;
        a non-matching one stays.
- E2E:
  - [ ] Right-click, wizard, save, and a matching ask runs; the Rules
        groups render at 1920, 1366 and 390 without horizontal overflow.
