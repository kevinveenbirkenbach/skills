---
name: kvb-org-coordinate
metadata:
  cloud: true
description: >
  Coordinate a failure or fix with related-branch agents through merges:
  claim, ask, report. Trigger when a fix touches shared code.
---

In a cloud session (`CLAUDE_CODE_REMOTE=true`) follow `cloud.md` beside this
file instead: the others are the open pull requests of `cloud/*`.

Run the `kvb-org-organize` skill's **Peer protocol**, its `lineage.md`
included, for the failure or fix at hand. They hold the whole procedure,
including the entries in the `kvb-org-rasci` register: look first, `hotfix.py
match` of the `kvb-git-hotfix` skill included; ask by `radio.py send call
--to <name>`; report by `radio.py post` (both `kvb-org-radio`). A
hotfix is recorded with `hotfix.py add` and `update`, never reported by
message or radio post. This skill only keeps its command working.
