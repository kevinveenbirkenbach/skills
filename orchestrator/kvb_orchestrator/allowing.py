from __future__ import annotations

import fnmatch
import re
import time

from . import readonly
from .errors import Missing, ToolError
from .fields import decode, expect
from .firewall import PERMISSION_LISTS, entry_rule, tool_and_spec
from .requesting import COUNT_ID, MATCH_WINDOW, RECENT_DAYS, created_of, unsigned_rule
from .rules import EVERY_AGENT, rule_fields, rule_matches, with_env, with_syntax
from .signed import scopes, signing, suggester

SUGGEST_INPUT = ("ask", "picks", "tool", "scope", "agents")
NEW_LIMIT = 20
REFUSED_LIMIT = 2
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


def draft_of(ask: dict, payload: dict, roots: list[dict], drafted_env: dict) -> dict:
    """Args:
        ask: the stored ask the draft is for.
        payload: the suggest_rule() input; null tool and scope take the ask's
            tool and the default scope of roots, a missing env the drafted one.
        roots: rule_scopes.roots() of the ask.
        drafted_env: suggester.draft_env() of the ask's command.

    Returns:
        {"tool", "scope", "env"} of the draft rule.
    """
    default = next((entry["scope"] for entry in roots if entry["kind"] == scopes.DEFAULT), ask["cwd"])
    tool = ask["tool"] if payload["tool"] is None else payload["tool"]
    scope = default if payload["scope"] is None else payload["scope"]
    env = payload[signing.ENV] if signing.ENV in payload else drafted_env
    return {"tool": tool, "scope": scope, "env": env}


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
                word of its command as suggester.suggest() takes them, null
                for suggester.default_picks(), or readonly.PREFIX plus the id
                of a read-only catalogue entry the command fits (237), whose
                pattern the draft then takes; tool and scope, the draft's,
                null for the ask's tool and the repo scope of
                rule_scopes.roots(); agents, the draft's, null for every
                agent; optionally env, the draft's {name: value glob} as
                rules.with_env() takes it, without for the variables
                suggester.draft_env() drafts from the command.

        Returns:
            {"tool", "scope", "env", "command", "words", "picks", "pattern",
            "problem"}, "refused_env", the variables the command sets that
            suggester.draft_env() leaves out, each with its reason,
            "scopes", rule_scopes.roots() of the ask's directory and the
            repository its hook reported, "where", the draft scope in
            words, "never", the expiry of a rule that never ends, then
            "readonly", the read-only entries the command fits as
            readonly.shown() lists them, "form", the chosen one or null, and
            the count of the last MATCH_WINDOW asks the regex
            rule would allow, {"matched", "of", "fresh", "new", "refused"}
            with fresh those no stored rule allows, new the first NEW_LIMIT
            of them as {"command", "cwd"} and refused up to REFUSED_LIMIT
            near misses, the newest distinct commands among those asks with
            the same first word that the regex does not match (202); matched
            null while signing.regex_problem() refuses the regex. It reads
            only, stores nothing and grants nothing.
        """
        payload = decode(body)
        expect(payload, (*SUGGEST_INPUT, signing.ENV) if signing.ENV in payload else SUGGEST_INPUT)
        ask = self.asks.get(payload["ask"]) if isinstance(payload["ask"], str) else None
        if ask is None:
            raise Missing(str(payload["ask"])[:40])
        command = ask["command"]
        offered = readonly.matching(self.settings.get()["readonly"], ask["tool"], command)
        form = readonly.chosen(payload["picks"], offered)
        picks = suggester.default_picks(command) if payload["picks"] is None else payload["picks"]
        try:
            pattern = form["pattern"] if form else suggester.suggest(command, picks)
        except ValueError as error:
            raise ToolError(str(error)) from None
        roots = scopes.roots(ask["cwd"], ask.get("repo", ""))
        drafted_env, refused_env = suggester.draft_env(command)
        draft = draft_of(ask, payload, roots, drafted_env)
        forms = {"readonly": [readonly.shown(entry) for entry in offered], "form": readonly.shown(form) if form else None}
        places = {"scopes": roots, "where": scopes.described(draft["scope"]) if isinstance(draft["scope"], str) else "", "never": signing.NEVER}
        shown = {**draft, "refused_env": refused_env, "command": command, "words": suggester.word_rows(command), "picks": picks, "pattern": pattern, "problem": signing.regex_problem(pattern) or "", **forms, **places}
        if shown["problem"]:
            return {**shown, "matched": None, "of": None, "fresh": 0, "new": [], "refused": []}
        return {**shown, **self.allowed_count({**draft, "kind": "ask", "pattern": pattern}, EVERY_AGENT if payload["agents"] is None else payload["agents"], command.split()[:1])}

    def allowed_count(self, raw: dict, agents: object, first: list[str]) -> dict:
        """Args:
            raw: kind, tool, pattern, scope and env of the draft regex rule.
            agents: as rule_fields() takes them.
            first: the command's first word, [] for an empty command.

        Returns:
            {"matched", "of", "fresh", "new", "refused"} as suggest_rule()
            describes.
        """
        now = time.time()
        fields = with_syntax(with_env(rule_fields({**raw, "expires": now + RECENT_DAYS * 86400}, agents, now), raw[signing.ENV]), signing.REGEX)
        self.known_agents(fields["agents"])
        draft = unsigned_rule({**fields, "id": COUNT_ID})
        asks = sorted(self.kind_records("ask"), key=created_of)[-MATCH_WINDOW:]
        subjects = self.subjects_of("ask", asks)
        hits = [subject for subject in subjects if rule_matches(draft, "ask", subject, now)]
        misses = [subject["item"]["command"] for subject in reversed(subjects) if subject["item"]["command"].split()[:1] == first and not rule_matches(draft, "ask", subject, now)]
        stored = [rule for rule in self.rules.listed() if rule["kind"] == "ask"]
        fresh = [subject["item"] for subject in hits if not any(rule_matches(rule, "ask", subject, now) for rule in stored)]
        return {"matched": len(hits), "of": len(asks), "fresh": len(fresh), "new": [{"command": item["command"], "cwd": item["cwd"]} for item in fresh[:NEW_LIMIT]], "refused": list(dict.fromkeys(misses))[:REFUSED_LIMIT]}
