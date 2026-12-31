#!/usr/bin/env python3
"""
Args:
    api graphql --input -: the only call it stands in for. It reads the
        question on stdin the way GitHub does and answers only what it asks
        for, so a field that does not exist, a list without first or last and
        one field with two sets of arguments end the script here and not on
        GitHub.
    FAKE_GH_ANSWERS: from the environment, a JSON file {topic: what GitHub
        holds of a lane, null for a repository the token may not read;
        "?pulls": every open pull request; "?silent": a text, and a question
        with it gets no answer}. A missing topic has no branch. Each question
        goes to the same name with the ending .asked.
    FAKE_GH_EXIT: from the environment, the exit code; anything but 0 with no
        answers file prints no JSON, as gh does without a network.
"""

import json
import os
import re
import sys
from pathlib import Path

EMPTY = {"defaultBranchRef": {"compare": None}, "refs": {"nodes": []}, "pullRequests": {"nodes": []}}
TOKENS = re.compile(r'\.\.\.|"(?:[^"\\]|\\.)*"|[A-Za-z_]\w*|-?\d+|[{}()\[\]:]')
CONCRETE = ("User", "PullRequest", "Commit", "IssueComment")
TYPES = {
    "Query": {"rateLimit": "RateLimit", "search": "SearchResultItemConnection", "repository": "Repository"},
    "RateLimit": dict.fromkeys(("limit", "cost", "remaining", "used", "resetAt")),
    "SearchResultItemConnection": {"issueCount": None, "nodes": "SearchResultItem"}, "SearchResultItem": {},
    "Repository": {"nameWithOwner": None, "defaultBranchRef": "Ref", "refs": "RefConnection", "pullRequests": "PullRequestConnection", "pullRequest": "PullRequest"},
    "RefConnection": {"nodes": "Ref"}, "Ref": {"name": None, "target": "GitObject", "compare": "Comparison", "associatedPullRequests": "PullRequestConnection"},
    "GitObject": {"oid": None}, "Comparison": {"commits": "ComparisonCommitConnection"}, "ComparisonCommitConnection": {"nodes": "Commit"}, "CommitHistoryConnection": {"nodes": "Commit"},
    "Commit": {"oid": None, "committedDate": None, "message": None, "history": "CommitHistoryConnection", "statusCheckRollup": "StatusCheckRollup"}, "StatusCheckRollup": {"state": None},
    "PullRequestConnection": {"totalCount": None, "nodes": "PullRequest"}, "PullRequestCommitConnection": {"nodes": "PullRequestCommit"}, "PullRequestCommit": {"commit": "Commit"},
    "PullRequest": {**dict.fromkeys(("number", "state", "isDraft", "url", "title", "body", "createdAt", "updatedAt", "closedAt", "headRefName", "headRefOid", "isCrossRepository")),
                    "author": "Actor", "repository": "Repository", "commits": "PullRequestCommitConnection", "comments": "IssueCommentConnection"},
    "IssueCommentConnection": {"totalCount": None, "nodes": "IssueComment"}, "IssueComment": {**dict.fromkeys(("databaseId", "createdAt", "updatedAt", "body")), "author": "Actor", "editor": "Actor"},
    "Actor": {"login": None}, "User": {"login": None, "databaseId": None}, "Bot": {"login": None, "databaseId": None},
}


class Question:
    def __init__(self, text: str) -> None:
        if TOKENS.sub("", text).strip(" \n,"):
            sys.exit(f"gh stand-in: cannot read {TOKENS.sub('', text).split()[0]}")
        self.words, self.fragments, self.used = TOKENS.findall(text)[::-1], {}, set()
        while self.words:
            kind = self.words.pop()
            if kind == "fragment":
                name = self.words.pop()
                self.expect("on")
                self.fragments[name] = (self.words.pop(), self.fields())
            else:
                self.root = self.fields()

    def expect(self, word: str) -> None:
        if self.words.pop() != word:
            sys.exit(f"gh stand-in: {word} expected before {self.words[-1:]}")

    def fields(self) -> list[tuple]:
        """Returns:
            (alias, name, arguments, fields) per field; a fragment as
            (None, type or name, None, its fields or None).
        """
        self.expect("{")
        found = []
        while self.words[-1] != "}":
            word = self.words.pop()
            if word == "...":
                name = self.words.pop()
                found.append((None, self.words.pop(), None, self.fields()) if name == "on" else (None, name, None, None))
                continue
            name = self.follow(word)
            arguments = self.value() if self.words[-1] == "(" else {}
            found.append((word, name, arguments, self.fields() if self.words[-1] == "{" else None))
        self.words.pop()
        return found

    def follow(self, word: str) -> str:
        if self.words[-1] != ":":
            return word
        self.words.pop()
        return self.words.pop()

    def value(self) -> object:
        word = self.words.pop()
        if word in "({":
            held = {}
            while self.words[-1] not in ")}":
                name = self.words.pop()
                self.expect(":")
                held[name] = self.value()
            self.words.pop()
            return held
        return json.loads(word) if word[0] in '"-0123456789' else word

    def opened(self, name: str, inner: list[tuple] | None) -> dict[str, tuple]:
        """Args:
            name: a fragment, or the type of an inline one.
            inner: the fields of an inline one, else None.

        Returns:
            asked() of its fields, {} for a type no value here has.
        """
        on, inside = self.fragments[name] if inner is None else (name, inner)
        self.used.add(name)
        return self.asked(on, inside) if on in CONCRETE else {}

    def asked(self, kind: str, fields: list[tuple]) -> dict[str, tuple]:
        """Returns:
            (name, arguments, type, fields) by alias of what fields ask of a
            value of type kind, its fragments opened.
        """
        found = {}
        for alias, name, arguments, inner in fields:
            if alias is None:
                more = self.opened(name, inner)
            elif name not in TYPES[kind]:
                sys.exit(f"gh stand-in: Field '{name}' doesn't exist on type '{kind}'")
            else:
                more = {alias: (name, arguments, TYPES[kind][name], inner or [])}
            for key, one in more.items():
                if key in found and found[key][:2] != one[:2]:
                    sys.exit(f"gh stand-in: Field '{key}' has an argument conflict")
                found[key] = (*one[:3], [*found[key][3], *one[3]]) if key in found else one
        return found

    def requests(self, kind: str, fields: list[tuple], parents: int) -> int:
        """Returns:
            How many lists GitHub counts for the question's price: one per
            parent, each parent list taken as full.
        """
        total = 0
        for name, arguments, inner, more in self.asked(kind, fields).values():
            size = next((arguments[word] for word in ("first", "last") if word in arguments), None)
            if inner and inner.endswith("Connection"):
                if size is None:
                    sys.exit(f"gh stand-in: You must provide a `first` or `last` value on the `{name}` connection")
                total += parents
            total += self.requests(inner, more, parents if size is None else parents * size) if inner else 0
        return total


def topic_of(fields: list[tuple]) -> str:
    texts = re.findall(r"'(?:cloud|fix|feature)/(?:[^'/]+/)*([^'/]+)'", repr(fields))
    return texts[0] if texts else ""


def found_by(terms: str, pulls: list[dict]) -> list[dict]:
    words = [term.split(":", 1) for term in terms.split() if term not in ("is:pr", "is:open")]
    owners = [value.lower() for name, value in words if name == "user"]
    fits = {
        "author": lambda pull, value: (pull["author"] or {}).get("login", "").lower() == value.lower(), "head": lambda pull, value: pull["headRefName"].startswith(value),
        "user": lambda pull, _value: pull["repository"]["nameWithOwner"].split("/")[0].lower() in owners,
    }
    return [pull for pull in pulls if all(fits[name](pull, value) for name, value in words)]


def held(question: Question, answers: dict) -> dict:
    """Returns:
        What GitHub holds for each alias of the question's top level.
    """
    pulls = answers.get("?pulls", [])
    price = max(1, round(question.requests("Query", question.root, 1) / 100))
    data = {}
    for alias, name, arguments, fields in question.root:
        if name == "rateLimit":
            data[alias] = {"cost": price, "remaining": 5000 - price, "limit": 5000}
        elif name == "search":
            nodes = found_by(arguments["query"], pulls)
            data[alias] = {"issueCount": len(nodes), "nodes": nodes}
        elif topic := topic_of(fields):
            data[alias] = {topic: EMPTY, **answers}[topic]
        else:
            repository, (number,) = f"{arguments['owner']}/{arguments['name']}", [inner[2]["number"] for inner in fields]
            data[alias] = {"pullRequest": next((pull for pull in pulls if (pull["repository"]["nameWithOwner"], pull["number"]) == (repository, number)), None)}
    return data


def cut(value: object, arguments: dict) -> object:
    """Returns:
        A list of GitHub in the order and at the length the arguments ask.
    """
    if not isinstance(value, dict) or "nodes" not in value:
        return value
    nodes = value["nodes"]
    if arguments.get("orderBy", {}).get("field") == "UPDATED_AT":
        nodes = sorted(nodes, key=lambda node: node["updatedAt"], reverse=True)
    return {"totalCount": len(value["nodes"]), **value, "nodes": nodes[-arguments["last"]:] if "last" in arguments else nodes[:arguments.get("first")]}


def told(question: Question, value: object, kind: str, fields: list[tuple]) -> object:
    if isinstance(value, list):
        return [told(question, one, kind, fields) for one in value]
    if value is None or not kind:
        return value
    return {alias: told(question, cut(value[name], arguments), inner, more) for alias, (name, arguments, inner, more) in question.asked(kind, fields).items()}


file = Path(os.environ["FAKE_GH_ANSWERS"])
text = json.load(sys.stdin)["query"]
with file.with_suffix(".asked").open("a", encoding="utf-8") as asked:
    asked.write(json.dumps(text) + "\n")
if file.is_file():
    answers = json.loads(file.read_text(encoding="utf-8"))
    if "?silent" in answers and answers["?silent"] in text:
        sys.exit(1)
    question = Question(text)
    data = held(question, answers)
    print(json.dumps({"data": {alias: told(question, cut(data[alias], arguments), TYPES["Query"][name], fields) for alias, name, arguments, fields in question.root}}))
    if set(question.fragments) - question.used:
        sys.exit("gh stand-in: a fragment is defined and never used")
sys.exit(int(os.environ["FAKE_GH_EXIT"]))
