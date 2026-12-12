from __future__ import annotations

import json
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import OPTIONS
from kvb_orchestrator import batches, modelmap
from kvb_orchestrator.optionscores import METRICS

PICK = OPTIONS[0]["label"]


def entries(metrics: list[str]) -> dict:
    return {metric: {"value": 90, "reason": f"{metric} reason"} for metric in metrics}


class TestHubAudit(HubCase):
    def scored_decision(self, scores: dict) -> str:
        result = self.tool("decision_request", {"question": "Merge the hub?", "options": OPTIONS, "agent": "Skills", "recommended": PICK, "scores": scores})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def audit_rows(self, query: str = "") -> dict:
        status, _, body = self.get(f"/api/audit{query}")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def fill_jobs(self) -> list[dict]:
        return [job for job in self.httpd.hub.jobs.listed() if job.get("decision")]

    def journal_for_skills(self, values: dict, author: str) -> None:
        """Args:
            values: the journal row's values.
            author: the journal row's author, at the worktree and branch of
                Skills' own register task.
        """
        worktree = "/agents/skills/worktree"
        task = {"status": "running", "worker": "Skills session", "roles": {"Skills session": "RA"}, "workdir": worktree, "branch": "feature/hub", "start": "2025-10-01T00:00:00+00:00"}
        row = {"time": 1_760_000_000, "remote": "example.org/skills", "path": worktree, "branch": "feature/hub", "sha": None, "values": values, "digest": "0" * 64, "author": author}
        self.write_council({"rasci.json": {"work/hub": task}, "scores.jsonl": self.jsonl([row])})

    def test_creating_scoring_and_deciding_append_three_rows_in_order_and_the_api_pages_them(self):
        decision_id = self.scored_decision({PICK: entries(["fix"])})
        signer = self.pin()
        batch = [self.entry("decision", decision_id, PICK, "")]
        proof = signer.proof(self.prepare(batch)["payload"], self.origin)
        with mock.patch.object(batches, "UNDO", 0.2):
            self.assertEqual(self.approve(batch, proof)[0], 202)
            self.settle(lambda: self.choice(decision_id) == PICK)
        found = self.audit_rows()
        mine = [row for row in reversed(found["rows"]) if decision_id in row["item"] or decision_id in row["payload"]]
        self.assertEqual([row["kind"] for row in mine], ["decision.created", "score.set", "approval"])
        self.assertEqual(json.loads(mine[1]["payload"]), {"option": PICK, "metric": "fix", "value": 90.0, "reason": "fix reason", "source": "agent"})
        self.assertIsNone(found["broken"])
        self.assertEqual(self.audit_rows("?kind=score.set")["rows"][0]["seq"], mine[1]["seq"])
        self.assertEqual(self.get("/api/audit?before=x")[0], 400)

    def test_bad_scores_are_refused_and_without_scores_nothing_is_scored(self):
        result = self.tool("decision_request", {"question": "Q?", "options": OPTIONS, "agent": "Skills", "recommended": PICK, "scores": {PICK: entries(["beauty"])}})
        self.assertTrue(result["isError"])
        plain = self.decision(PICK)
        self.assertNotIn("scores", self.httpd.hub.decisions.get(plain)["options"][0])
        self.assertEqual(self.fill_jobs(), [])

    def test_the_model_fill_runs_once_for_a_gap_never_when_complete_and_merges_at_its_end(self):
        hub = self.httpd.hub
        hub.runner_seen.harnesses = ["claude-code"]
        complete = {option["label"]: entries(list(METRICS)) for option in OPTIONS}
        self.scored_decision(complete)
        self.assertEqual(self.fill_jobs(), [])
        decision_id = self.scored_decision({PICK: entries(["fix"])})
        [job] = self.fill_jobs()
        self.assertEqual((job["decision"], job["model"]), (decision_id, modelmap.cheapest(hub.prices())))
        self.assertEqual(hub.decisions.get(decision_id)["fill_job"], job["id"])
        reply = {PICK: {"security": {"value": 100, "reason": "no new input"}, "fix": {"value": 1, "reason": "must not win"}}}
        ended = hub.jobs.change(job["id"], {"status": "done", "code": 0, "output": json.dumps({"result": json.dumps(reply)})})
        hub.ended(ended, False)
        scores = hub.decisions.get(decision_id)["options"][0]["scores"]
        self.assertEqual((scores["fix"]["source"], scores["fix"]["value"]), ("agent", 90.0))
        self.assertEqual((scores["security"]["source"], scores["security"]["value"]), ("model", 100.0))
        model_rows = [row for row in self.audit_rows("?actor=model")["rows"] if decision_id in row["item"]]
        self.assertEqual([json.loads(row["payload"])["metric"] for row in model_rows], ["security"])

    def test_a_score_fill_after_the_card_is_shown_keeps_its_hash_so_an_accept_made_before_it_stands(self):
        hub = self.httpd.hub
        hub.runner_seen.harnesses = ["claude-code"]
        decision_id = self.scored_decision({PICK: entries(["fix"])})
        [job] = self.fill_jobs()
        before = self.match_hash(decision_id)
        reply = {PICK: {"security": {"value": 100, "reason": "no new input"}}}
        hub.ended(hub.jobs.change(job["id"], {"status": "done", "code": 0, "output": json.dumps({"result": json.dumps(reply)})}), False)
        self.assertIn("security", hub.decisions.get(decision_id)["options"][0]["scores"])
        self.assertEqual(self.match_hash(decision_id), before)

    def match_hash(self, decision_id: str) -> str:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return next(card["hash"] for card in json.loads(body)["cards"] if card["ref"] == decision_id)

    def test_the_journal_fills_its_metrics_first_and_the_model_is_asked_only_for_what_stays_empty(self):
        hub = self.httpd.hub
        hub.runner_seen.harnesses = ["claude-code"]
        self.journal_for_skills({"fix": 88, "break": 2, "tokens": 70, "velocity": 60, "security": 100, "score": 75}, "Skills")
        covered = self.scored_decision({option["label"]: entries(["coverage", "legal"]) for option in OPTIONS})
        self.assertEqual(self.fill_jobs(), [])
        scores = hub.decisions.get(covered)["options"][1]["scores"]
        self.assertEqual({metric: (entry["source"], entry["value"]) for metric, entry in scores.items()}, {
            "fix": ("journal", 88.0), "break": ("journal", 2.0), "tokens": ("journal", 70.0), "speed": ("journal", 60.0), "security": ("journal", 100.0),
            "coverage": ("agent", 90.0), "legal": ("agent", 90.0)})
        payloads = [json.loads(row["payload"]) for row in self.audit_rows("?actor=journal")["rows"] if covered in row["item"]]
        self.assertEqual({(payload["option"], payload["metric"], payload["source"]) for payload in payloads},
                         {(option["label"], metric, "journal") for option in OPTIONS for metric in ("fix", "break", "tokens", "speed", "security")})
        gap = self.scored_decision({PICK: entries(["fix"])})
        [job] = self.fill_jobs()
        self.assertEqual(job["gaps"], {option["label"]: ["coverage", "legal"] for option in OPTIONS})
        self.assertEqual(hub.decisions.get(gap)["options"][0]["scores"]["fix"]["source"], "agent")

    def test_another_agents_row_at_the_same_worktree_and_branch_fills_nothing_and_the_model_is_asked(self):
        hub = self.httpd.hub
        hub.runner_seen.harnesses = ["claude-code"]
        self.journal_for_skills({"fix": 88, "break": 2, "tokens": 70, "velocity": 60, "security": 100, "score": 75}, "Stage")
        covered = self.scored_decision({option["label"]: entries(["coverage", "legal"]) for option in OPTIONS})
        [job] = self.fill_jobs()
        self.assertEqual(job["gaps"], {option["label"]: ["fix", "break", "security", "tokens", "speed"] for option in OPTIONS})
        self.assertEqual({entry["source"] for option in hub.decisions.get(covered)["options"] for entry in option["scores"].values()}, {"agent"})
        self.assertEqual([row for row in self.audit_rows("?actor=journal")["rows"] if covered in row["item"]], [])


if __name__ == "__main__":
    unittest.main()
