# What counts as an operator step

Checked against the live settings and rules:

- **Denied or ask**: the command matches a `permissions.deny` rule, or an
  `ask` rule the operator has not confirmed in this conversation.
- **Outside the sandbox**: it needs a path under `denyRead` or outside
  `allowWrite` (for example `~/.ssh`, `~/.gnupg`, `~/.claude/settings.json`),
  a host outside `allowedDomains`, or root.
- **Reserved**: the project's agent rules leave it to the operator: pushes
  and the push wrapper, releases and tags, reboots, permission settings.
- **Human-bound**: a hardware key, a browser login, a second factor, a
  purchase, a decision only the operator may take.

A command that fails this test is not the operator's; run it or hand it to
the agent that owns it.

## Gates

A step that must not run yet gets gates instead of a reminder of your own:
`--not-before <ISO time>` or `--in 1h`, `--after-check <kind>:<arg>`,
`--after <slug>`, `--not-after <ISO time>`. The hub shows it greyed as
WAITING with its release time, and announces the release by a radio post to
Operator and to you.
