---
name: kvb-agent-memory
description: Persist memory across sessions.
---

# Cross-session memory

Use this skill to turn durable, verified knowledge into small files that the next session can load. It is portable: use the host runtime’s file tools, not a runtime-specific memory command. Do not store credentials, access tokens, biometric data, private third-party data, or unverified claims.

## When to use

- At session start, before work that may depend on earlier decisions.
- After the operator corrects you, states a stable preference, or confirms an environment fact.
- Before handover, suspension, or ending a multi-step task.
- Do not use for transient progress; keep that in the task’s handover or session log.

## Procedure

1. **Find the canonical store.** Prefer the project’s documented memory directory for project facts; otherwise use the active agent profile’s configured memory store. Never create a competing `MEMORY.md`. Record the resolved path in the handover, not in this skill.
2. **Read the index first.** Load `MEMORY.md` and only the linked topic files relevant to the task. Keep the index short: durable rules and one-line links, not a diary.
3. **Classify the candidate.** Save only durable identity, preference, environment, procedure, or lesson facts. Keep task status, secrets, raw transcripts, and guesses out. A correction outranks an older conflicting entry only when its scope and evidence are clear.
4. **Capture evidence.** Write the fact in plain language with an absolute date, scope, and brief source or reason when it changes future behaviour. Mark uncertainty instead of converting it into a fact.
5. **Update in place.** Add or patch the smallest relevant topic entry, then update the index link. Preserve unrelated content and remove superseded wording so two rules cannot conflict.
6. **Verify the write.** Re-read the exact changed files, check that every index link exists, and confirm no secret or third-party private data was written. If the store is versioned, inspect the diff; do not commit or publish without authorization.

## Format

```markdown
## Topic

- **Fact:** <durable statement>
- **Scope:** <project, profile, or household>
- **Evidence:** <date>; <short source or correction>
- **Confidence:** confirmed | provisional
```

Prefer one fact per bullet. Put detailed evidence in the topic file; keep `MEMORY.md` to pointers and rules that matter every session. When a fact expires, patch or delete it rather than appending a contradiction.

## Verification

A run is complete only when the next-session simulation succeeds: starting from `MEMORY.md`, another session can find the relevant fact without reading the whole store, the files parse as Markdown, all links resolve, and the diff contains only intentional durable knowledge.
