"""Output:
    private: the full result of scan.py, in FOLDER/security-<digest of the
        repository path>.json, mode 600.
    public: what public() returns, only what anybody may read; nothing in it
        comes from a scanned line.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib.util
import json
import os
import re
import shlex
import string
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import security

FOLDER = Path.home() / ".local" / "state" / "cloud-agent"
CHECK = Path("kvb-check-leaks") / "scripts" / "public_text.py"
SKILLS = (Path(__file__).resolve().parents[3], Path.home() / ".claude" / "skills")
QUOTE = 8
WORD = 4
GAPS = re.compile(r"[\s\"'`=]+")
SIGNS = re.compile(r"[\s\"'`=:,;/|()\[\]{}<>]+")
LETTERS = re.compile(r"[^\W\d_]+")
COMMON = re.compile(r"\d+|[^\W\d]+(?:[.-]+[^\W\d]+)*")
PLAIN = re.compile(r"[\w.@\[(][\w./@\[\]()+-]{0,99}")
WAY = "nothing is accepted, the pull request stays a draft"


def private(root: str) -> Path:
    return FOLDER / f"security-{security.digest(root)[:10]}.json"


@contextlib.contextmanager
def locked() -> Iterator[None]:
    # Exception: several readers may list their false alarms at once.
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = os.open(FOLDER, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def written(told: dict) -> None:
    """Args:
        told: replaces the last result; the caller holds locked().
    """
    target = private(told["root"])
    fresh = target.with_suffix(".new")
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", errors="backslashreplace") as out:
        json.dump(told, out, ensure_ascii=False, indent=1)
    fresh.replace(target)


def earlier(root: str) -> dict:
    """Returns:
        What the last scan wrote, empty without one.
    """
    try:
        told = json.loads(private(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return told if isinstance(told, dict) and isinstance(told.get("judged"), dict) else {}


def placed(text: str, line: int | None) -> tuple[int, str, str]:
    """Returns:
        The line number, that line and the lines up to security.REACH around
        it; 0 and twice the whole text for a finding without a line of the text.
    """
    # Exception: medusa counts LF alone, str.splitlines() also breaks at form feeds and more.
    rows = text.split("\n")
    if not line or not 1 <= line <= len(rows):
        return 0, text, text
    return line, rows[line - 1], "\n".join(row.strip() for row in rows[max(0, line - 1 - security.REACH):line + security.REACH])


def marked(finding: dict, line: str, around: str) -> str:
    """Returns:
        What stays the same while rule, file, line and neighbourhood do.
    """
    return security.digest(json.dumps([finding["rule"], finding["path"], line.strip(), around]))


def reported(facts: dict, findings: list[dict]) -> dict:
    """Args:
        facts: root, head, bases, base_name, state, files, stuck, not_covered
            and shown, as in Scope.

    Returns:
        The full, private result. A false alarm of the scan before stays one
        while its finding is there; a scan without a number forgets none.
    """
    counts = Counter(finding["severity"] for finding in findings)
    value = max(0, security.SAFE - sum(security.WEIGHTS[severity] * n for severity, n in counts.items()))
    before, marks = earlier(facts["root"]), {finding["mark"] for finding in findings}
    judged = before["judged"] if before else {}
    return {
        **facts, "security": None if facts["stuck"] else value, "counts": {severity: counts[severity] for severity in security.WEIGHTS},
        "judged": {mark: reason for mark, reason in judged.items() if facts["stuck"] or mark in marks}, "findings": findings,
    }


def nameable(told: dict, name: str) -> bool:
    """Returns:
        whether a public text may name the file: the last commit shows it
        anyway, and the name is no sentence somebody planted.
    """
    return name in told["shown"] and bool(PLAIN.fullmatch(name))


def uncovered(told: dict) -> list[str]:
    missed = told["not_covered"]
    shown = [name for name in missed if nameable(told, name)][:security.SHOWN]
    lines = [f"open: {security.plural(len(missed), 'file')} medusa does not cover; what helps: read by hand what changed there"]
    if shown:
        head = told["head"][:12]
        ranges = [*(f"{base[:12]} {head}" for base in told["bases"]), head]
        lines.append("  " + " && ".join(f"git -C {shlex.quote(told['root'])} diff {span} -- {shlex.join(shown)}" for span in ranges))
    if len(missed) > len(shown):
        lines.append(f"  {len(missed) - len(shown)} more, named in the private file")
    return lines if missed else []


def severities(told: dict) -> list[str]:
    """Returns:
        The count of each severity; of a scan without a number only what it found so far.
    """
    return [f"{severity} {n}" for severity, n in told["counts"].items() if n or not told["stuck"]]


def alarms(told: dict) -> list[dict]:
    return [finding for finding in told["findings"] if finding["mark"] in told["judged"]]


def counted(told: dict) -> str:
    """Returns:
        The counts as one line without a character a shell expands.
    """
    judged, missed = len(alarms(told)), len(told["not_covered"])
    head = f"no number: {told['stuck']['reason']}" if told["stuck"] else f"security {told['security']} %"
    extra = [f"{judged} judged a false alarm"] if judged else []
    extra += [f"{security.plural(missed, 'file')} not covered"] if missed else []
    return ", ".join([head, *severities(told), *extra])


def alarmed(told: dict) -> list[str]:
    """Returns:
        The public lines about the false alarms.
    """
    lines = []
    for finding in alarms(told):
        path = finding["path"] if nameable(told, finding["path"]) else "a file named in the private file"
        lines.append(f"  {finding['public_rule']} {path}:{finding['line']}: {told['judged'][finding['mark']]}")
    return ["judged a false alarm, counts until the owner decides:", *lines] if lines else []


def public(told: dict) -> list[str]:
    stuck, found = told["stuck"], told["findings"]
    since = f" since {' and '.join(base[:12] for base in told['bases'])}, base {told['base_name']}" if told["bases"] else ""
    value = "–" if stuck else f"{told['security']} % critical {told['counts']['critical']}"
    lines = [f"🛡️ security {value} (medusa: {', '.join([*severities(told), security.plural(told['files'], 'file')])}{since})"]
    if found:
        lines.append("rules: " + ", ".join(f"{rule} {n}" for rule, n in sorted(Counter(finding["public_rule"] for finding in found).items())))
    if stuck:
        lines.append(f"open: {stuck['reason']}" + (f"; what helps: {stuck['command']}" if stuck["command"] else ""))
    return [*lines, *alarmed(told), *behind(told), *uncovered(told), *following(told)]


def weighty(told: dict) -> list[dict]:
    return [finding for finding in told["findings"] if security.WEIGHTS[finding["severity"]]]


def behind(told: dict) -> list[str]:
    """Returns:
        What to do about a finding the files on disk do not hold any more.
    """
    held, lines = {finding["commit"] for finding in weighty(told)}, []
    if "" in held:
        lines.append("open: the index holds a finding your files do not: git add the fix, or a commit takes the finding in")
    if held - {None, ""}:
        lines.append("open: your last commit holds a finding your files do not: commit the fix; where git sees nothing to commit, `git ls-files -v` marks what it overlooks")
    return lines


def following(told: dict) -> list[str]:
    left, note, lines = len(weighty(told)), counted(told), []
    clean = not left and not told["stuck"] and not told["not_covered"]
    if not clean:
        lines.append(f"private, never quote it: ~/{private(told['root']).relative_to(Path.home())}")
    if left:
        question = f"kvb-check-security leaves {security.plural(left, 'finding')} open ({note}). Do you accept the risk?"
        lines.append(f'once, after you fixed what is true and judged the rest: cloud-agent ask --way "{WAY}" --operator risk "{question}"')
    return [*lines, f'cloud-agent skill kvb-check-security {"clean" if clean else "open"} "{note}"']


def ended(told: dict) -> int:
    if told["counts"]["critical"]:
        return 1
    if told["stuck"] or told["security"] == security.SAFE:
        return 4 if told["stuck"] or told["not_covered"] else 0
    return 3


def bare(text: str) -> str:
    return "".join(filter(str.isalnum, text.lower()))


def telling(text: str, apart: re.Pattern, common: re.Pattern) -> set[str]:
    """Args:
        apart: what stands between two words.
        common: the words that tell nothing.

    Returns:
        Its other words of WORD characters or more, in small letters.
    """
    words = {word.strip(string.punctuation) for word in apart.split(text.lower())}
    return {word for word in words if len(word) >= WORD and not common.fullmatch(word)}


def shares(reason: str, text: str, apart: re.Pattern, common: re.Pattern) -> bool:
    """Returns:
        whether one of the two holds a telling() word of the other.
    """
    return any(word in text.lower() for word in telling(reason, apart, common)) or any(word in reason.lower() for word in telling(text, apart, common))


def quoted(reason: str, around: str) -> bool:
    """Returns:
        whether the reason repeats of the lines around a finding a word that
        is more than letters, or QUOTE letters and digits in a row.
    """
    low, there = bare(reason), bare(around)
    return shares(reason, around, GAPS, LETTERS) or any(low[at:at + QUOTE] in there for at in range(len(low) - QUOTE + 1))


def repeated(reason: str, near: list[str], texts: set[str]) -> bool:
    """Args:
        near: what beside() returns for every finding.
        texts: their whole files.
    """
    return any(quoted(reason, around) for around in near) or any(shares(reason, text, apart, COMMON) for text in texts for apart in (SIGNS, GAPS))


def beside(text: str, finding: dict, marks: set[str]) -> str:
    """Args:
        marks: of the finding the reason is about.

    Returns:
        The lines around the finding; of another one without a line nothing,
        for a whole file shares ordinary words with every reason.
    """
    return placed(text, finding["line"])[2] if finding["line"] or finding["mark"] in marks else ""


def publishable(reason: str) -> None:
    """Ends the run when the reason holds what strangers may not read, or nobody can look for it."""
    there = [folder / CHECK for folder in SKILLS if (folder / CHECK).is_file()]
    if not there:
        security.fail(f"{SKILLS[1] / CHECK} is missing, so nobody can look for keys and personal data in --reason: load the skills first")
    spec = importlib.util.spec_from_file_location("kvb_security_public_text", there[0])
    known = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(known)
    if found := known.leaks(reason):
        security.fail(f"--reason is public and holds what strangers may not read: {'; '.join(found)}; leave it out")


def judged(told: dict, args: argparse.Namespace, texts: dict[int, str]) -> dict:
    """Args:
        told: the last result, of the files as they are now.
        texts: the text of the file of every finding, by its place in the list.

    Returns:
        The result with the finding listed as a false alarm.
    """
    reason = args.reason.strip()
    if not reason or not reason.isprintable():
        security.fail("--reason must be one non-empty line")
    publishable(reason)
    place = (args.rule, args.path, args.line)
    marks = {finding["mark"] for finding in told["findings"] if (finding["rule"] or "", finding["path"], finding["line"]) == place}
    if not marks:
        security.fail("the last scan holds no finding with this rule, path and line")
    if len(marks) > 1:
        security.fail("your files and what is committed or staged hold different findings there: commit, then scan again")
    near = [beside(texts[number], finding, marks) for number, finding in enumerate(told["findings"])]
    if repeated(reason, near, set(texts.values())):
        security.fail(f"--reason is public and repeats a word or {QUOTE} characters of a scanned file: say it in other words")
    return {**told, "judged": {**told["judged"], **dict.fromkeys(marks, reason)}}
