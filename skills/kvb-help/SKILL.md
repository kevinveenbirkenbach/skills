---
name: kvb-help
metadata:
  cloud: true
description: >
  List and explain every session skill. Trigger on "welche skills gibt es",
  "skill übersicht", or what skills exist or do.
---

Produce a one-shot overview of every skill the session can invoke. In a cloud
session (`CLAUDE_CODE_REMOTE=true`) the last section replaces steps 1 and 4.

1. Sources, in this order: the session's available-skills listing, the
   project's own skills (`skills/` and `.claude/skills/` in the repo), the
   user-global skills (`~/.claude/skills/`), and plugin-provided skills.
   Deduplicate by name; note when a project skill shadows a global one.
2. Output one table per origin (project, global, plugin): skill name,
   trigger (slash command or phrasing), one-line purpose in your own words,
   compressing the description instead of pasting it.
3. When the operator names a specific skill or topic, explain only the
   matching skills in more depth: what they do, when they fire on their
   own, and how they compose (e.g. kvb-git-commit-next →
   kvb-git-commit-no-verify → kvb-code-clean).
4. End with the activation hint: project installers or `make install` in
   the skills repository refresh the live copies; a restart loads renamed
   or new skills.

## In a cloud session

Name only what is really installed:

- A skill counts when the session's listing holds it, plugins included, or
  when `find -L ~/.agents/skills ~/.claude/skills .claude/skills -maxdepth 4
  -name SKILL.md`, run at the top of the repository, finds it and the `metadata` of its head does
  not say `cloud: false`. One that only the search finds has no slash command: it
  works by reading its `SKILL.md`, and the table says so.
- The `skills/` folder of a repository is source text, not an installed
  skill, unless a link in those folders leads to it. A folder without a
  `SKILL.md` holds stand-ins for tools of the laptop, no skill.
- When a question names a skill that is not installed, say so first, tell what
  its source text says if there is one, and name an installed skill that does
  a similar job, if any does.
- End with this hint: the setup of the environment installs the skills, so a
  newer version comes with the next session.
