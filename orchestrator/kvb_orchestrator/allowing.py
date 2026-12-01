from __future__ import annotations

import fnmatch
import re
import time

from .errors import Missing, ToolError
from .fields import decode, expect
from .firewall import PERMISSION_LISTS, entry_rule, tool_and_spec
from .requesting import COUNT_ID, RECENT_DAYS, created_of, unsigned_rule
from .rules import EVERY_AGENT, rule_fields, rule_matches, with_syntax
from .signed import signing, suggester

SUGGEST_INPUT = ("ask", "picks", "tool", "scope", "agents")
ASK_WINDOW = 200
NEW_LIMIT = 20
CLASHING = ("deny", "ask")
GLOB_WILD = "*?["
REGEX_HEAD = re.compile(r"\^?((?:\\[^A-Za-z0-9]|[^\\.^$*+?{}\[\]|()])*)")
ESCAPED = re.compile(r"\\.|.", re.DOTALL)
QUANTIFIERS = ("*", "?", "{")


def permission_entries(permissions: object) -> list[dict]:
    """Returns:
        The allow, ask and deny entries of a permissions section in that
        order, each {"list", "entry"}; an entry that is no text is left out.
    """
    lists = permissions if isinstance(permissions, dict) else {}
    found = []
    for name in PERMISSION_LISTS:
        values = lists.get(name)
        found += [{"list": name, "entry": entry} for entry in (values if isinstance(values, list) else []) if isinstance(entry, str)]
    return found


def glob_head(glob: str) -> tuple[str, bool]:
    """Returns:
        The literal text a glob starts with up to its first wildcard, and
        whether the glob is that text alone.
    """
    cut = min((glob.index(char) for char in GLOB_WILD if char in glob), default=len(glob))
    return glob[:cut], cut == len(glob)


def regex_head(pattern: str) -> tuple[str, bool]:
    """Returns:
        The literal text every command a regex matches starts with, and
        whether the regex matches that text alone; empty for a regex with an
        alternation, which may start anywhere.
    """
    if "|" in pattern:
        return "", False
    found = REGEX_HEAD.match(pattern)
    atoms, rest = ESCAPED.findall(found.group(1)), pattern[found.end():]
    if rest[:1] in QUANTIFIERS:
        atoms = atoms[:-1]
    return "".join(atom[-1] for atom in atoms), rest in ("", "$")


def overlaps(rule: dict, glob: str) -> bool:
    """Args:
        rule: an ask rule record, its pattern a glob or, with syntax regex,
            a regex.
        glob: the command pattern of a Claude permission entry, as
            firewall.entry_rule() reads it.

    Returns:
        Whether a command could match both: exactly when either side names
        one command, else when the literal start of one begins the other's.
    """
    head, exact = glob_head(glob)
    if exact:
        return signing.command_allowed(rule, head)
    own, alone = regex_head(rule["pattern"]) if rule.get(signing.SYNTAX) == signing.REGEX else glob_head(rule["pattern"])
    if alone:
        return fnmatch.fnmatchcase(own, glob)
    return own.startswith(head) or head.startswith(own)


def clashes_of(rule: dict, files: list[dict]) -> list[dict]:
    """Args:
        rule: an ask rule record.
        files: the Claude settings files as claude_rules() lists them.

    Returns:
        Every deny or ask entry whose tool the rule's tool glob names and
        whose command overlaps() the rule's, as {"file", "list", "entry"}.
    """
    return [
        {"file": entry_file["path"], "list": entry["list"], "entry": entry["entry"]}
        for entry_file in files
        for entry in entry_file["entries"]
        if entry["list"] in CLASHING and fnmatch.fnmatchcase(tool_and_spec(entry["entry"])[0], rule["tool"]) and overlaps(rule, entry_rule(entry["entry"])["pattern"])
    ]


class Allowing:
    def claude_rules(self) -> dict:
        """Returns:
            {"written", "error", "files", "clashes"}: the view's written
            time and error as settings_files() reads them; files, each
            ~/.claude/settings.json or project .claude/settings.json the
            host writer last read, as {"path", "error", "entries"} with
            permission_entries(); clashes, per stored ask rule that a Claude
            deny or ask entry contradicts, clashes_of(). It reads the host
            writer's view only and never a settings file.
        """
        files, meta = self.settings_files()
        listed = [{"path": entry["path"], "error": entry["error"], "entries": permission_entries(entry["settings"].get("permissions"))} for entry in files]
        stored = [rule for rule in self.rules.listed() if rule["kind"] == "ask"]
        clashes = {rule["id"]: found for rule in stored if (found := clashes_of(rule, listed))}
        return {"written": meta["written"], "error": meta["error"], "files": listed, "clashes": clashes}

    def suggest_rule(self, body: bytes) -> dict:
        """Args:
            body: SUGGEST_INPUT: ask, the id of a stored ask; picks, one per
                word of its command as suggester.suggest() takes them, or
                null for suggester.default_picks(); tool and scope, the
                draft's globs, null for the ask's tool and directory;
                agents, the draft's, null for every agent.

        Returns:
            {"tool", "scope", "command", "words", "picks", "pattern",
            "problem"} and the count of the last ASK_WINDOW asks the regex
            rule would allow, {"matched", "of", "fresh", "new"} with fresh
            those no stored rule allows and new the first NEW_LIMIT of them
            as {"command", "cwd"}; matched null while signing.regex_problem()
            refuses the regex. It reads only, stores nothing and grants
            nothing.
        """
        payload = decode(body)
        expect(payload, SUGGEST_INPUT)
        ask = self.asks.get(payload["ask"]) if isinstance(payload["ask"], str) else None
        if ask is None:
            raise Missing(str(payload["ask"])[:40])
        command = ask["command"]
        picks = suggester.default_picks(command) if payload["picks"] is None else payload["picks"]
        try:
            pattern = suggester.suggest(command, picks)
        except ValueError as error:
            raise ToolError(str(error)) from None
        draft = {"tool": ask["tool"] if payload["tool"] is None else payload["tool"], "scope": ask["cwd"] if payload["scope"] is None else payload["scope"]}
        shown = {**draft, "command": command, "words": suggester.word_rows(command), "picks": picks, "pattern": pattern, "problem": signing.regex_problem(pattern) or ""}
        if shown["problem"]:
            return {**shown, "matched": None, "of": None, "fresh": 0, "new": []}
        return {**shown, **self.allowed_count({**draft, "kind": "ask", "pattern": pattern}, EVERY_AGENT if payload["agents"] is None else payload["agents"])}

    def allowed_count(self, raw: dict, agents: object) -> dict:
        """Args:
            raw: kind, tool, pattern and scope of the draft regex rule.
            agents: as rule_fields() takes them.

        Returns:
            {"matched", "of", "fresh", "new"} as suggest_rule() describes.
        """
        now = time.time()
        fields = with_syntax(rule_fields({**raw, "expires": now + RECENT_DAYS * 86400}, agents, now), signing.REGEX)
        self.known_agents(fields["agents"])
        draft = unsigned_rule({**fields, "id": COUNT_ID})
        asks = sorted(self.kind_records("ask"), key=created_of)[-ASK_WINDOW:]
        hits = [subject for subject in self.subjects_of("ask", asks) if rule_matches(draft, "ask", subject, now)]
        stored = [rule for rule in self.rules.listed() if rule["kind"] == "ask"]
        fresh = [subject["item"] for subject in hits if not any(rule_matches(rule, "ask", subject, now) for rule in stored)]
        return {"matched": len(hits), "of": len(asks), "fresh": len(fresh), "new": [{"command": item["command"], "cwd": item["cwd"]} for item in fresh[:NEW_LIMIT]]}
