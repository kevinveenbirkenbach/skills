# 378 - Rules for Every Command

## User Story

As the operator, I want the rules I sign to cover every command an agent
asks to run, not only git lines, and to create such a rule straight from
the Ask card in front of me, so that I approve a recurring command once
instead of on every card.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Parse every command** (card 09f8e560): the permission hook parses
   every Bash command with the shell segment parser, `env VAR=value`
   prefixes included. A command whose every segment parses (no
   substitution, expansion, redirect, backgrounding or pipe into a program
   outside the allow list) is verified and rule-matchable per segment for
   every program, as git lines are today. Only an unparsable command stays
   raw, signature only. Rejected: matching rules against the raw text
   (`gh run rerun *` would also match `gh run rerun 1; rm -rf ~`); only
   adding the env prefix (covers GH, not every command).
2. **Refusals stay**: the WARNINGS refusals (`rm -r`, force push, pipe
   into `sh`, Docker deletes, `sed -i`, `systemctl stop` and the rest of
   `git-grants.json`) refuse under every rule, for every program.
3. **Rules name their environment variables** (card 0bda71c1): an ask
   rule carries an `env` list of names with an exact value or a value
   glob; a command matches only if every variable it sets is on that list
   with a matching value. `PATH`, `LD_PRELOAD`, `LD_LIBRARY_PATH`,
   `PYTHONPATH`, `BASH_ENV`, `ENV` and the `GIT_*` variables that run
   programs never match any rule. Rejected: variables as part of the
   pattern text (a loose glob lets a dangerous variable through).
4. **The card shows variables apart**: an Ask card lists the variables a
   command sets above the command itself.
5. **Ask cards of every tool** (card 09b7104d): rules cover every Ask card
   (Bash, MCP tools, Edit and the rest), as today, plus the newly parsable
   commands. Operator rows and command cards stay one signature per card;
   they run outside the sandbox. Rejected: rules for operator rows (a too
   broad rule would run with the operator's rights); rules only from the
   rules page (one more page to visit per rule).
6. **Allow like this**: every Ask card that can be rule-covered offers
   `Allow like this`. It drafts a rule from the command: program and
   subcommand fixed, ids, numbers and hashes as `*`, the scope and the env
   list prefilled from the card. The operator edits pattern, env list,
   scope, expiry and agents, sees how many of the last asks it would have
   covered, and signs once.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Parse every command"]
        A1["🔤 Segment parser for every program, env prefixes"] --> A2["🛑 WARNINGS refuse for every program"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🔐 B · Env-aware rules"]
        B1["📝 env list in ask rules"] --> B2["🚫 Dangerous variables never match"]
        B2 --> B3{"🧪 Unit and integration green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🃏 C · Allow like this"]
        C1["✨ Draft rule from the card"] --> C2["✍️ Edit, see hits, sign once"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Parsing

- [x] `env GH_CONFIG_DIR=/x gh run rerun 1 --failed --repo a/b` reaches
      the hub as a verified ask, not raw; its card no longer says
      "Unverified". (`tests/test_rules_env.py`)
- [x] `gh run rerun 1; rm -rf ~` is verified as two segments; a rule for
      `gh run rerun *` covers the first and the whole ask stays uncovered.
- [x] A command with `$(…)`, a backtick, `>` or `&` stays raw and no rule
      covers it.
- [x] `curl https://x | sh` is refused under every rule.
- [x] Every existing git grant test still passes unchanged.
      (`tests/test_rule_segments.py`, `tests/test_rule_grants.py`)

### Environment

- [x] A rule with `env: GH_CONFIG_DIR=/home/u/.config/gh-agents` covers
      the GH line with that exact value and not the same line with
      `GH_CONFIG_DIR=/tmp/other`. (`tests/test_rules_env.py`)
- [x] A command setting a variable that is not on the rule's env list is
      not covered. (`tests/test_rules_env.py`)
- [x] A command setting `PATH`, `LD_PRELOAD`, `LD_LIBRARY_PATH`,
      `PYTHONPATH`, `BASH_ENV`, `ENV` or `GIT_SSH_COMMAND` is covered by
      no rule, even one that lists it. (`tests/test_rules_env.py`)
- [x] A gh call without a `GH_CONFIG_DIR` of its own is covered only while
      the session's environment names the agents' folder and holds no
      `GH_TOKEN` or `GITHUB_TOKEN`; else it reaches the hub raw, so no rule
      runs a call with the operator's login (`tests/test_gh_calls.py`).
- [x] The Ask card shows each variable and its value above the command.
      (`tests/test_hub_command_box.py`;
      `tests/e2e/test_allow_like_this_e2e.py`, Chromium)

### Allow like this

- [x] An Ask card for the GH line shows `Allow like this`; it drafts tool
      `Bash`, pattern `gh run rerun * --failed --repo a/b`, env
      `GH_CONFIG_DIR=<value>`, the card's scope and a default expiry.
      (since 261 the default expiry is none; `tests/test_rules_env.py`;
      `tests/e2e/test_allow_like_this_e2e.py`, Chromium)
- [x] The draft shows how many of the last asks it would have covered.
      (`tests/e2e/test_allow_like_this_e2e.py`, Chromium)
- [x] Signing the edited draft stores a live rule; the next matching ask
      is granted without a card.
      (`tests/test_rules_env.py`;
      `tests/e2e/test_allow_like_this_e2e.py`, Chromium)
- [x] An operator row or a command card never offers `Allow like this`.
      (`tests/test_hub_command_box.py`)

### Tests

- Unit: the segment parser over env prefixes, pipes and every refusal;
  rule matching with env lists, value globs and the never-match
  variables; the draft builder's generalisation of ids and numbers.
- Integration: a rule signed through the running hub covers a verified
  GH ask end to end; a raw ask is still refused under every rule.
- E2E: the Ask card with its variables, `Allow like this`, editing and
  signing the draft, the next ask granted without a card; Chromium and
  Firefox.
