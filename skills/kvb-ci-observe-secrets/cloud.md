# Alerts in a cloud session

Read `../kvb-ci-observe/cloud.md` first. Alerts are looked at, not watched:

```bash
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add alerts <owner/repo> --codeql --secrets
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py poll <target> <target>
```

- `add` prints one target per kind. `poll` both now, and a kind that answered
  once more before you finish; no `wait`. A kind that is `not readable` (exit
  3) stays refused for this session: the question is open, it never means that
  there is no alert.
- Everything you write is public: commits, branch names, comments, the radio
  and `cloud-agent ask`. None of them says that an alert exists, its kind,
  rule, path or count. What was printed, and what was refused with which
  reason, stays in your answer to the owner.
- Fix a code scanning alert only when your own branch wrote its line, with a
  neutral commit message:
  `git diff origin/<base of your pull request>...HEAD -- <path>` shows it. Any
  other hole and every leaked secret stays untouched: a public fix would show
  it. An ack stays in this session, so ack what you put into your answer.
- Before you finish write this neutral line once, also when nothing is open: a
  line that only came with an alert would say that there is one.
  `cloud-agent ask --way "changed nothing" --operator risk "Please look at the Security tab of this repository."`
