from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLIENT = REPO_ROOT / "orchestrator" / "client"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "github"
SAMPLER = CLIENT / "github.py"
ALIAS = re.compile(r"^  (\w+): search\(", re.MULTILINE)
PROBE_ALIAS = re.compile(r"^  (p\d+): search\(", re.MULTILINE)
ALL_ON = {"owners": ["infinito-nexus", "kevinveenbirkenbach"], "waits": True, "admin_issues": True, "open_prs": True, "created": True, "scope": "owners", "mig": ""}
sys.path.insert(0, str(CLIENT))
SPEC = importlib.util.spec_from_file_location("kvb_github_sampler", SAMPLER)
sampler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sampler)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def answer(body: dict, searches: dict, nodes: dict, updated: int) -> dict:
    """Args:
        body: a request the sampler sent.
        searches: searches.json, the recorded page per alias and cursor.
        nodes: nodes.json, the recorded search nodes.
        updated: the issueCount a probe answers.

    Returns:
        The GraphQL answer GitHub gives that request, built from the
        recorded pages.
    """
    if "issueCount" in body["query"]:
        return {"data": {"rateLimit": {**searches["rateLimit"], "cost": 1}, **{alias: {"issueCount": updated} for alias in PROBE_ALIAS.findall(body["query"])}}}
    if is_detail(body):
        return {"data": {"rateLimit": searches["rateLimit"], "nodes": [{**copy.deepcopy(nodes[key]), "id": key} if key in nodes else None for key in body["variables"]["ids"]]}}
    data = {"viewer": searches["viewer"], "rateLimit": searches["rateLimit"]}
    for alias in ALIAS.findall(body["query"]):
        page = searches["pages"][alias][body["variables"][f"a_{alias}"] or ""]
        data[alias] = {"pageInfo": {"hasNextPage": page["next"] is not None, "endCursor": page["next"]}, "nodes": [{"__typename": nodes[key]["__typename"], "id": key, "updatedAt": nodes[key].get("updatedAt")} for key in page["nodes"]]}
    return {"data": data}


def is_detail(body: dict) -> bool:
    return "nodes(ids:" in body["query"]


def parts(body: dict) -> int:
    return len(body["variables"]["ids"]) if is_detail(body) else len(ALIAS.findall(body["query"]))


class Recorded:
    """Args:
        updated: the issueCount each probe answers.
        failure: the error line every request fails with, "" for none.
    """

    def __init__(self, updated: int, failure: str) -> None:
        self.searches, self.nodes = fixture("searches.json"), fixture("nodes.json")
        self.updated, self.failure = updated, failure
        self.calls: list[dict] = []

    def __call__(self, body: dict) -> tuple[dict | None, str]:
        self.calls.append(body)
        if self.failure:
            return None, self.failure
        return answer(body, self.searches, self.nodes, self.updated), ""

    def batches(self) -> list[dict]:
        return [call for call in self.calls if "issueCount" not in call["query"] and not is_detail(call)]

    def details(self) -> list[dict]:
        return [call for call in self.calls if is_detail(call)]

    def probes(self) -> list[dict]:
        return [call for call in self.calls if "issueCount" in call["query"]]


class Flaky(Recorded):
    """Args:
        largest: the most searches or ids a request may hold before GitHub
            answers it with HTTP 502, as a query too slow to finish.
    """

    def __init__(self, updated: int, largest: int) -> None:
        super().__init__(updated, "")
        self.largest = largest

    def __call__(self, body: dict) -> tuple[dict | None, str]:
        if parts(body) > self.largest:
            self.calls.append(body)
            return None, "gh: HTTP 502"
        return super().__call__(body)


def write_settings(path: Path, github: dict) -> None:
    """Args:
        path: the host sources file the sampler reads.
        github: the owners and sources; a mig key is left out, as the host
            file holds none.
    """
    path.write_text(json.dumps({key: value for key, value in github.items() if key != "mig"}), encoding="utf-8")
