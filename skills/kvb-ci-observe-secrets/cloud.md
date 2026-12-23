# Alerts in a cloud session

Read `../kvb-ci-observe/cloud.md` first. Alerts are looked at, not watched, with
the `track.py` whose path `SKILL.md` shows:

- `add alerts <owner/repo> --codeql --secrets` prints one target per kind.
  `poll <target> <target>` now, and a kind that answered once more before you
  finish; no `wait`. A kind that is `not readable` (exit 3) stays refused for
  this session: the question is open, it never means that there is no alert.
- Everything you write is public: commits, branch names, comments, the radio
  and `cloud-agent ask`. None of them says that an alert exists, its kind,
  rule, path or count. What was printed stays in your answer to the owner, as
  its first lines, with what each alert needs.
- Fix a code scanning alert only when your own branch wrote its line, with a
  neutral commit message:
  `git diff origin/<base of your pull request>...HEAD -- <path>` shows it. Any
  other hole and every leaked secret stays untouched: a public fix would show
  it. An ack stays in this session, so ack what you put into your answer.
- When a kind was refused, and only then, write once for both:
  `cloud-agent ask --way "changed nothing" --operator access "This session may not read the alerts of this repository. Please look at the Security tab."`
