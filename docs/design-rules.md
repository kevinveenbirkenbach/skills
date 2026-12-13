# Hub Design Rules

The Orchestrator hub follows these rules everywhere. A requirement that
needs an exception names the rule and why.

## Symbols over text

Controls show an icon; their meaning sits in the tooltip and the
`aria-label`. Text labels stay only where an icon would be ambiguous
(requirements 182, 184, 185, 189).

## One-line commands

Every command renders through the command chip of
[215](requirements/215-command-chips-and-queue-cards.md): one line in
monospace, cut with an ellipsis, never wrapped. Hover shows the whole command;
a click opens a highlight with the whole command and Copy. No other place
draws a command.

Exception: a command waiting for the operator's approval (grant confirm, ask
rows, operator rows) renders whole, wrapped, through the same chip in its
approval form, so a dangerous tail never hides behind the ellipsis.

## One control height

Every control of a bar shares `--control-h`; a segmented group, not its
buttons, takes that height, and every button stays inside its group's frame
([197](requirements/197-artifacts-toolbar-icon-groups.md)).
