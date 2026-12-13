from __future__ import annotations

import fnmatch
import re

import hub_limits
import rule_scopes
import shell_segments
import signing

RULES_LIMIT = 16
OPTION = re.compile(r"-.*|[^=]*=.*|[0-9.]+[smhd]?")
OLD_MARKS = re.compile(r"[;&|`$<>()]")
RUNS_INPUT = "pipes into a program that is no known filter"
OLD_FORM = "stops a rule whose scope has the old form"
COMMIT = "a commit ask runs only under the operator's own signature, never under a rule"
RAW = "a raw ask runs only under the operator's own signature for it alone, never under a rule"


def basename(word: str) -> str:
    return word.rsplit("/", 1)[-1]


def command_positions(values: tuple[str, ...]) -> list[int]:
    """Returns:
        The positions of the words a segment runs as programs: the first,
        and after each word of hub_limits.LAUNCHING or hub_limits.SHELLS the
        next word that is no option, assignment or number.
    """
    positions, index = [], 0
    while index < len(values):
        positions.append(index)
        if not hub_limits.named(values[index], *hub_limits.LAUNCHING, *hub_limits.SHELLS):
            break
        index += 1
        while index < len(values) and OPTION.fullmatch(values[index]):
            index += 1
    return positions


def fixed(part: shell_segments.Segment) -> frozenset[int]:
    """Returns:
        The positions of the segment's words every draft keeps literal: all
        of them when a command_positions() word names a program of
        hub_limits.CODE, else the command_positions().
    """
    positions = command_positions(part.values)
    if any(hub_limits.named(part.values[index], *hub_limits.CODE) for index in positions):
        return frozenset(range(len(part.values)))
    return frozenset(positions)


def unfiltered(part: shell_segments.Segment) -> bool:
    """Returns:
        Whether a | feeds the segment and its first word, as written after
        quote removal, is none of hub_limits.GIT_GRANTS filters.
    """
    return part.piped and part.values[0] not in hub_limits.GIT_GRANTS["filters"]


def flags(command: str) -> list[str]:
    """Returns:
        The labels of signing.WARNINGS the command matches as written and
        as bash reads each segment, its quotes and escapes removed and each
        program word by its base name, then RUNS_INPUT for a segment that
        is unfiltered().
    """
    found = list(signing.warnings(command))
    for part in shell_segments.parsed(command)[0]:
        positions = command_positions(part.values)
        found.extend(signing.warnings(" ".join(basename(value) if index in positions else value for index, value in enumerate(part.values))))
        if unfiltered(part):
            found.append(RUNS_INPUT)
    return list(dict.fromkeys(found))


def refusal(command: str) -> str:
    """Returns:
        Why no rule ever allows the command, whatever its pattern: a flags()
        label, or the shell_segments.blocked() text of what stops the parse;
        "" for a command some rule may allow.
    """
    flagged = flags(command)
    if flagged:
        return f"the command {flagged[0]}, which no rule allows"
    return shell_segments.parsed(command)[1]


def old_form_stop(command: str) -> str:
    """Returns:
        Why a rule of the glob scope form cannot allow the command even
        when its pattern matches it whole: the first of OLD_MARKS anywhere,
        quoted or not; "" when there is none.
    """
    mark = OLD_MARKS.search(command)
    return shell_segments.blocked(command, mark.start(), 1, OLD_FORM) if mark else ""


def never(command: str, scope: str) -> str:
    """Returns:
        refusal() of the command, for a scope of the glob form also
        old_form_stop(); "" when a rule of that scope may allow it.
    """
    return refusal(command) or ("" if rule_scopes.kind_of(scope) else old_form_stop(command))


def fitting_problem(rule: dict, item: dict, now: float) -> str | None:
    """Returns:
        Why the rule cannot allow the item whatever it runs: it has expired,
        names another kind or other agents, or its tool glob or scope
        (rule_scopes.allows()) misses the ask's tool or directory, its scope
        the review's worktree; None when it fits.
    """
    if rule["expires"] <= now:
        return "the rule has expired"
    if item["kind"] not in rule["kinds"]:
        return f"the rule allows no {item['kind']}"
    if not signing.reaches(rule, signing.item_sessions(item)):
        return "the rule applies to other agents"
    if item["kind"] == "review":
        return None if fnmatch.fnmatchcase(item["worktree"], rule["scope"]) else f"scope: {item['worktree']} lies outside {rule['scope']}"
    if item["kind"] != "ask":
        return f"no rule allows a {item['kind']}"
    if not fnmatch.fnmatchcase(item["tool"], rule["tool"]):
        return f"tool: {item['tool']} is no {rule['tool']}"
    if not rule_scopes.allows(rule["scope"], item["cwd"]):
        return f"scope: {item['cwd']} lies outside {rule['scope']}"
    return None


def command_problem(rules: list[dict], command: str) -> str | None:
    """Args:
        rules: ask rules that fit the ask, fitting_problem() None.
        command: its command.

    Returns:
        None when the rules allow the command, else why not: refusal()
        first. A rule of the glob scope form allows the command whole and
        only when old_form_stop() finds nothing. The rules with a typed
        scope allow it when each segment matches the pattern of one of them.
    """
    refused = refusal(command)
    if refused:
        return refused
    stop = old_form_stop(command)
    if not stop and any(signing.command_allowed(rule, command) for rule in rules if not rule_scopes.kind_of(rule["scope"])):
        return None
    typed = [rule for rule in rules if rule_scopes.kind_of(rule["scope"])]
    if not typed:
        return stop or "the pattern does not match the command"
    missed = next((part.text for part in shell_segments.parsed(command)[0] if not any(signing.command_allowed(rule, part.text) for rule in typed)), None)
    return None if missed is None else f"no pattern matches `{missed}`"


def signed_only(item: dict) -> str | None:
    """Returns:
        Why no rule allows item when only the operator's own signature
        decides it: RAW for a raw ask (signing.raw_ask()), COMMIT for a
        commit ask (signing.commit_ask()); None for any other item.
    """
    if signing.raw_ask(item):
        return RAW
    return COMMIT if signing.commit_ask(item) else None


def rules_problem(rules: list[dict], item: dict, gate: str, now: float) -> str | None:
    """Args:
        rules: checked rule payloads, one for the verdict of a single rule.
        item: what they should allow.
        gate: pass or fail as the executor saw it; a review rule allows on
            pass only.
        now: the current time in epoch seconds; an expired rule allows
            nothing.

    Returns:
        None when the rules allow the item, else why not: always for a
        raw ask (signing.raw_ask()) and a commit ask (signing.commit_ask());
        the first fitting_problem() while
        no rule fits; then for an ask command_problem() of the fitting
        rules, for a review the gate and the branch. The hook, the hub's
        grants and counts and the dialog's own-ask check all decide through
        it (261).
    """
    unruled = signed_only(item)
    if unruled:
        return unruled
    problems = [fitting_problem(rule, item, now) for rule in rules]
    fitting = [rule for rule, found in zip(rules, problems, strict=True) if found is None]
    if not fitting:
        return next(iter(problems), "no rule")
    if item["kind"] == "ask":
        return command_problem(fitting, item["command"])
    if gate == "pass" and any(fnmatch.fnmatchcase(item["branch"], rule["pattern"]) for rule in fitting):
        return None
    return "a review rule allows only a green gate of a branch its pattern names"


def rule_allows(rule: dict, item: dict, gate: str, now: float) -> bool:
    return rules_problem([rule], item, gate, now) is None


def covering(rules: list[dict], item: dict, gate: str, now: float) -> list[int] | None:
    """Args:
        rules: checked payloads of the live rules, in the order a grant
            tries them.

    Returns:
        The positions of the rules a grant of the item rests on: the first
        rule that allows it alone, else for an ask the first fitting rule of
        a typed scope per segment, each once; None when the rules together
        do not allow it (rules_problem()) or more than RULES_LIMIT, the most
        one proof carries (verifier.checked_rules()), would.
    """
    single = next((index for index, rule in enumerate(rules) if rule_allows(rule, item, gate, now)), None)
    if single is not None:
        return [single]
    if item["kind"] != "ask" or rules_problem(rules, item, gate, now) is not None:
        return None
    typed = [index for index, rule in enumerate(rules) if rule_scopes.kind_of(rule["scope"]) and fitting_problem(rule, item, now) is None]
    chosen = list(dict.fromkeys(next(index for index in typed if signing.command_allowed(rules[index], part.text)) for part in shell_segments.parsed(item["command"])[0]))
    return chosen if len(chosen) <= RULES_LIMIT else None
