# 339 - Portable Skills as a claude.ai Plugin

## User Story

As the operator, I want my portable skills available in Claude Code cloud
sessions and in other harnesses, so that their agents follow the same
thinking, checking and code rules as local ones, without the skills that
need my host.

## Decisions (operator-confirmed 2026-12-12; do not re-litigate)

1. **Why**: cloud sessions do not read `~/.claude/skills/`, and no consumer
   checkout tracks `.claude/skills` or `.agents/skills`; a cloud session on
   such a repository sees none of these skills today. Cloud sessions load
   skills enabled on the claude.ai account and plugins added at
   claude.ai/customize/plugins.
2. **Plugin, not repo copies**: this repository ships a plugin through a
   marketplace manifest; no skill is committed into consumer repositories.
3. **Portable set only**: the plugin carries skills without host
   dependencies (kvb-think-*, kvb-check-principles, kvb-code-clean,
   kvb-code-refactor, caveman, ponytail). A skill whose SKILL.md names
   `radio.py`, `queue.py`, `approval.py`, `agents-shared` or the
   kvb-orchestrator MCP stays out (35 of the installed skills on 12-12).
4. **Upload-safe frontmatter**: claude.ai accepts only `name`,
   `description`, `license`, `compatibility`, `metadata` and
   `allowed-tools`; the build refuses any other key.
5. **Own repository, serial**: the work runs serially in this repository,
   no funnels.
6. **Instructions and scripts only**: the plugin ships SKILL.md files and
   their own scripts, never hooks, MCP servers, `!` shell-injection lines or
   a network call in a script; the build refuses each. A plugin hook or MCP
   server would run code in every cloud session without a permission
   prompt.
7. **Pinned, not floating**: claude.ai adds the marketplace at a signed
   release tag (`#vX.Y.Z`), never a branch; auto-update stays off. A pushed
   commit therefore never reaches a cloud session before the operator moves
   the pin.
8. **Nothing host-specific leaks**: the build refuses a portable skill that
   names a home path, a hostname, a session id, an internal URL or a person;
   the plugin text is as public as this repository.
9. **One source, one package per harness**: SKILL.md under `skills/` stays
   the single source. The build emits per harness: a Claude Code plugin
   (`.claude-plugin/`), and for harnesses without plugins (Codex, Hermes,
   OpenClaw, Gemini) the same portable set installed by `install.sh` into
   `.agents/skills`, which those harnesses read. In any harness's cloud or
   remote environment the environment's setup script installs that pinned
   tag the same way. A harness whose skill loading is unverified gets no
   package until one smoke test shows its skills listed.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📦 A · Plugin build"]
        A1["🔎 Classify skills: portable or host-bound"] --> A2["🧾 plugin.json + marketplace.json from the portable set"]
        A2 --> A3["🚫 Gates: frontmatter, hooks/MCP/shell/network, host details, tag pin"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["☁️ B · Cloud and harness check"]
        B1["➕ Operator adds the marketplace on claude.ai at the tag"] --> B2["🧪 One cloud session lists the plugin skills"]
        B2 --> B3["🧪 One smoke test per further harness"]
        B3 --> BF{"💬 Operator check?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Build

- [ ] A build step writes `.claude-plugin/plugin.json` and
      `.claude-plugin/marketplace.json` listing exactly the portable set.
- [ ] The build refuses a skill whose SKILL.md names a host-bound tool or
      path from decision 3.
- [ ] The build refuses a SKILL.md frontmatter key outside decision 4.
- [ ] The build refuses a hook, an MCP server, a `!` shell line or a
      network call in a portable skill (decision 6).
- [ ] The build refuses a home path, hostname, session id, internal URL or
      person's name in a portable skill (decision 8).
- [ ] The marketplace manifest names a release tag; a branch ref fails.

### Cloud

- [ ] A cloud session started after the marketplace was added on claude.ai
      lists the plugin's skills under the plugin's name.
- [ ] No host-bound skill appears in that session.

### Harnesses

- [ ] `install.sh --portable` installs exactly the portable set into
      `.agents/skills` for a non-Claude harness.
- [ ] Each supported harness has one recorded smoke test listing the
      portable skills; a harness without one is not listed as supported.

### Tests

- Unit:
  - [ ] Classification rule, manifest rendering, every build gate, negative
        control with a host-bound reference.
- Integration:
  - [ ] `claude plugin install` from the local marketplace path installs
        the plugin and lists its skills.
- E2E:
  - [ ] One cloud session shows the plugin skills (operator check).
