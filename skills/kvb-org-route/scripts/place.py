from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path
from types import ModuleType

SCRIPTS = Path(__file__).resolve().parent
LEAKS = SCRIPTS.parents[1] / "kvb-check-leaks" / "scripts"
CLOUD, LOCAL, AUTO = "cloud", "local", "auto"
RETIRED_START, ROW_START, HUB_START = "agent", "operator-row", "hub"
STARTS = {ROW_START: "operator-cli", HUB_START: "hub"}
PASSED = "passed"
BRANCH = re.compile(r"(?!chore/(?:lifecycle-wave-|i18n-autotranslate))(?:feature|fix|chore|documentation|agent)(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*(?<!\.lock))+")


def load(folder: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_place_{name}", folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REFS = load(SCRIPTS, "refs")
VISIBILITY = load(SCRIPTS, "visibility")
LIMITS = load(SCRIPTS, "limits")


def cloud_setting(matrix: dict, routing: dict | None) -> dict:
    """Returns:
        {start, repos, secrets}: the hub's cloud setting of Rules › Routing
        where it sets one, else the matrix's; a start saved as agent before
        348 reads as operator-row.
    """
    found = {**matrix["cloud"], **((routing or {}).get("cloud") or {})}
    return {**found, "start": ROW_START if found["start"] == RETIRED_START else found["start"]}


def rule_pattern(rule: str) -> re.Pattern[str]:
    """Args:
        rule: a secret rule, a glob in which ** spans folders and * and ?
            stay inside one; a rule starting with ~/ or / is anchored at the
            home or root folder, any other matches at any depth.

    Returns:
        The pattern a path's full text must match.
    """
    anchored = rule.startswith(("~/", "/"))
    text = os.path.expanduser(rule) if anchored else rule
    parts, at = [], 0
    while at < len(text):
        step = next((item for item in (("**/", "(?:.*/)?"), ("**", ".*"), ("*", "[^/]*"), ("?", "[^/]")) if text.startswith(item[0], at)), None)
        parts.append(step[1] if step else re.escape(text[at]))
        at += len(step[0]) if step else 1
    body = "".join(parts)
    return re.compile(body if anchored else f"(?:.*/)?{body}")


def secret_rule(path: str, rules: list[str]) -> str | None:
    """Returns:
        The first rule of rules that path matches, as given or resolved, None
        when none does.
    """
    given = path.removeprefix("./")
    seen = (given, str(Path(path).expanduser().resolve()))
    return next((rule for rule in rules if any(rule_pattern(rule).fullmatch(text) for text in seen)), None)


def place(matrix: dict, task: tuple[str, str], harness: str, ask: object, cloud: dict) -> dict:
    """Args:
        matrix: the routing matrix.
        task: the task class and its effective agent place; auto checks as
            cloud does.
        harness: the harness the spawn runs on.
        ask: the spawn's Ask, whose files and branch count.
        cloud: cloud_setting() plus hub, the hub folder: start, opted-in and
            confirmed repos and secret rules count.

    Returns:
        {where, rule[, file]} or {where, scan, file}: cloud (rule default)
        only when every check holds, else local naming the first that
        fails, in this order: the harness adapter has no cloud entry whose
        smoke test passed (smoke:HARNESS) or no start for the start mode
        (start:MODE), the class's agent place is neither cloud nor auto
        (class:NAME), no file is named (no-files), a file matches a secret
        rule (that rule and file), leaks.py scan finds a secret (its name
        and file, never the value) or is missing (no-scan), no --branch
        takes the result (branch), refs.py refused() fails
        (untracked or dirty with the file, unpushed, opt-in:OWNER/NAME,
        confirm:KEY:OWNER/NAME), limits.py refusal() fails (usage:*, ci:*,
        with retry for a usage window). The
        secret checks come before the git ones, so no reason line asks to
        commit or push a file that holds a secret.
    """
    kept = unsuited(matrix, task, harness, ask, cloud) or secret_hit(ask.files, cloud["secrets"]) or scan_hit(ask.files)
    if kept:
        return {"where": LOCAL, **kept}
    if not BRANCH.fullmatch(ask.branch or ""):
        return {"where": LOCAL, "rule": "branch"}
    kept = REFS.refused(ask.files, cloud, lambda repo: VISIBILITY.public(repo, cloud["hub"] / VISIBILITY.FILE)) or LIMITS.refusal(cloud["hub"], ask.jobs)
    return {"where": LOCAL, **kept} if kept else {"where": CLOUD, "rule": "default"}


def unsuited(matrix: dict, task: tuple[str, str], harness: str, ask: object, cloud: dict) -> dict | None:
    """Returns:
        The rule that keeps the task local before any file is read: smoke,
        start, class or no-files; None when none does.
    """
    name, agent = task
    adapter = matrix["adapters"][harness].get("cloud") or {}
    if adapter.get("smoke") != PASSED:
        return {"rule": f"smoke:{harness}"}
    if not (adapter.get("starts") or {}).get(STARTS.get(cloud["start"], "")):
        return {"rule": f"start:{cloud['start']}"}
    if agent not in (CLOUD, AUTO):
        return {"rule": f"class:{name}"}
    return None if ask.files else {"rule": "no-files"}


def secret_hit(files: list[str], rules: list[str]) -> dict | None:
    """Returns:
        {rule, file} of the first file a secret rule matches, else None.
    """
    matched = next(((rule, path) for path in files if (rule := secret_rule(path, rules))), None)
    return {"rule": matched[0], "file": matched[1]} if matched else None


def scan_hit(files: list[str]) -> dict | None:
    """Returns:
        {scan, file} of the first leaks.py finding, {rule: no-scan} when the
        scanner is missing, else None.
    """
    try:
        found = load(LEAKS, "leaks").findings([Path(path).expanduser() for path in files])
    except (OSError, ImportError, AttributeError):
        return {"rule": "no-scan"}
    return {"scan": found[0]["name"], "file": found[0]["file"]} if found else None


def placed_why(spot: dict) -> str:
    """Args:
        spot: what place() decided.

    Returns:
        The rule or the finding that decided, with the time to try again
        where a limit names one.
    """
    if "scan" in spot:
        return f"scan {spot['scan']} in {spot['file']}"
    return f"rule {spot['rule']}, retry after {spot['retry']}" if "retry" in spot else f"rule {spot['rule']}"
