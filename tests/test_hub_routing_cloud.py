from __future__ import annotations

import copy
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator import routing
from kvb_orchestrator.errors import ToolError

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX = REPO_ROOT / "skills" / "kvb-org-route" / "matrix.json"
TEMPLATES = HUB / "templates"
URL = "https://claude.ai/code/session_01abc"
AUDIT_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const context = vm.createContext({});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + "\nthis.RoutingAudit = RoutingAudit;", context);
const audit = context.RoutingAudit;
const lines = JSON.parse(process.argv[2]);
const now = Date.parse("2026-12-13T12:00:00Z") / 1000;
console.log(JSON.stringify({
  day: audit.within(lines, "24h", now).map((line) => line.task),
  all: audit.within(lines, "all", now).map((line) => line.task),
  counts: audit.counts(audit.within(lines, "all", now)),
  rules: lines.map(audit.ruleOf),
  index: lines.map((line) => audit.ruleIndex(line, ["**/.env*", "inventories/**"])),
  why: lines.map(audit.explain),
  placed: JSON.parse(process.argv[3]).map(audit.explain),
}));
"""
PLATE_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [page, badge, cloud] = process.argv.slice(1);
const h = (tag, attrs, ...kids) => ({tag, attrs, kids: kids.flat()});
const context = vm.createContext({
  h, named: (label, hint) => ({title: hint || label, "aria-label": label}), icon: (name) => ({icon: name}), AvatarBadge: require(badge), Rank: {SHAPES: {detail: "shield", avatar: "rounded"}},
  rankBadge: () => ({tag: "span", attrs: {class: "rank-badge-slot"}, kids: []}), rankTip: (box) => box, build: () => null, rankBook: {waiting: new Set()},
  state: {cloud: JSON.parse(cloud), people: {s9: {name: "Scout", now: "Scout", names: ["Scout"]}}},
});
vm.runInContext(fs.readFileSync(page, "utf8") + "\nthis.badgedAvatar = badgedAvatar;", context);
const drawn = (who) => {
  const box = context.badgedAvatar(who, {tag: "span", attrs: {class: "avatar-rings"}, kids: []}, true, {badge: "detail"});
  const slot = box.kids[1];
  return {cloud: Object.hasOwn(box.attrs, "data-cloud"), slot: slot.attrs.class, href: slot.attrs.href || null, label: slot.attrs["aria-label"] || null};
};
console.log(JSON.stringify({remote: drawn("Scout"), session: drawn("s9"), local: drawn("Stage")}));
"""
LINES = [
    {"time": "2026-12-13T11:00:00+00:00", "task": "t1", "harness": "claude-code", "class": "lookup", "where": "local", "rule": "inventories/**", "file": "inventories/x.yml"},
    {"time": "2026-12-13T11:30:00+00:00", "task": "t2", "harness": "claude-code", "class": "lookup", "where": "cloud", "rule": "default"},
    {"time": "2026-12-13T11:40:00+00:00", "task": "t3", "harness": "claude-code", "class": "verify", "where": "local", "scan": "token-prefix", "file": "app/config.py"},
    {"time": "2026-12-10T11:00:00+00:00", "task": "t4", "harness": "codex", "class": "lookup", "where": "local", "rule": "smoke:codex"},
]
PLACED = [{"where": "local", "rule": "start:hub"}, {"where": "local", "rule": "branch"}, {"where": "local", "rule": "untracked", "file": "a.py"}, {"where": "local", "rule": "dirty", "file": "a.py"},
          {"where": "local", "rule": "unpushed"}, {"where": "local", "rule": "opt-in:me/demo"}]


def node(source: str, *args: str) -> dict:
    """Args:
        source: a node probe printing JSON.
        args: its arguments.

    Returns:
        What the probe printed.
    """
    done = subprocess.run(["node", "-e", source, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestCloudSetting(unittest.TestCase):
    def test_the_default_starts_by_operator_row_opts_no_repository_in_and_matches_the_shipped_matrix(self):
        self.assertEqual(routing.DEFAULTS["cloud"], json.loads(MATRIX.read_text(encoding="utf-8"))["cloud"])
        self.assertEqual((routing.DEFAULTS["cloud"]["start"], routing.DEFAULTS["cloud"]["repos"], routing.STARTS), ("operator-row", [], ("operator-row", "hub")))

    def test_a_setting_saved_before_the_cloud_funnel_reads_with_its_default(self):
        old = {key: value for key, value in copy.deepcopy(routing.DEFAULTS).items() if key != "cloud"}
        self.assertEqual(routing.routing_setting(old)["cloud"], routing.DEFAULTS["cloud"])

    def test_a_start_saved_as_agent_reads_as_operator_row_and_a_cloud_saved_without_repos_opts_none_in(self):
        kept = routing.routing_setting({**copy.deepcopy(routing.DEFAULTS), "cloud": {"start": "agent", "secrets": ["a"]}})
        self.assertEqual(kept["cloud"], {"start": "operator-row", "repos": [], "confirmed": {}, "secrets": ["a"]})

    def test_an_edited_rule_list_is_kept_and_a_bad_one_refused(self):
        kept = routing.routing_setting({**copy.deepcopy(routing.DEFAULTS), "cloud": {"start": "hub", "repos": ["me/demo"], "secrets": ["**/*.py", "~/.ssh/**"]}})
        self.assertEqual(kept["cloud"], {"start": "hub", "repos": ["me/demo"], "confirmed": {}, "secrets": ["**/*.py", "~/.ssh/**"]})
        row = "operator-row"
        for bad in ({"start": "robot", "secrets": []}, {"start": row, "secrets": ["a", "a"]}, {"start": row, "secrets": [""]}, {"start": row, "secrets": ["a\nb"]},
                    {"start": row, "secrets": [" a"]}, {"start": row, "secrets": ["x" * 201]}, {"start": row}, {"start": row, "secrets": ["a"] + [f"r{index}" for index in range(100)]},
                    {"start": row, "repos": ["demo"], "secrets": []}, {"start": row, "repos": ["me/demo", "me/demo"], "secrets": []}, {"start": row, "repos": "me/demo", "secrets": []},
                    {"start": row, "repos": [f"me/r{index}" for index in range(101)], "secrets": []}):
            with self.subTest(bad=bad), self.assertRaises(ToolError):
                routing.routing_setting({**copy.deepcopy(routing.DEFAULTS), "cloud": bad})


class TestRoutingLines(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_a_start_refused_by_a_usage_window_says_on_the_page_when_to_try_again(self):
        refused = {"kind": "decision", "time": "2026-12-13T11:00:00+00:00", "task": "t1", "where": "local", "rule": "usage:five_hour", "retry": "2026-12-13T15:00:00+00:00"}
        shown = routing.audit_rows(routing.routing_lines(json.dumps(refused)))
        why = node(AUDIT_PROBE, str(TEMPLATES / "routingaudit.js"), json.dumps(shown), "[]")["why"]
        self.assertEqual(why, ["Local: the 5-hour usage window is at its limit, retry after 2026-12-13T15:00:00+00:00."])

    def test_the_audit_keeps_decisions_only_and_cuts_each_to_its_names(self):
        text = "\n".join([json.dumps({**LINES[0], "kind": "decision", "extra": "x"}), "{broken", json.dumps({"kind": "session", "agent": "Scout", "url": URL, "open": True})])
        self.assertEqual(routing.audit_rows(routing.routing_lines(text)), [LINES[0]])

    def test_a_refused_cloud_start_keeps_the_time_after_which_it_may_try_again(self):
        line = {"time": "2026-12-13T11:00:00+00:00", "task": "t1", "harness": "claude-code", "class": "judgement", "where": "local", "rule": "usage:five_hour", "retry": "2026-12-13T14:00:00+00:00"}
        self.assertEqual(routing.audit_rows([{**line, "kind": "decision"}]), [line])

    def test_the_newest_open_claude_session_per_agent_is_shown_by_the_hubs_name_and_a_closed_or_foreign_one_is_not(self):
        lines = [{"kind": "session", "agent": "Scout session", "url": URL, "open": True}, {"kind": "session", "agent": "Docs", "url": URL, "open": True},
                 {"kind": "session", "agent": "Docs", "url": URL, "open": False}, {"kind": "session", "agent": "Evil", "url": "javascript:alert(1)", "open": True},
                 {"kind": "decision", "agent": "Other", "url": URL, "open": True}]
        self.assertEqual(routing.cloud_sessions(lines), {"Scout": URL})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAuditView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(AUDIT_PROBE, str(TEMPLATES / "routingaudit.js"), json.dumps(LINES), json.dumps(PLACED))

    def test_a_range_keeps_its_lines_and_all_keeps_every_line(self):
        self.assertEqual((self.data["day"], self.data["all"]), (["t1", "t2", "t3"], ["t1", "t2", "t3", "t4"]))

    def test_counts_per_where_and_per_rule(self):
        self.assertEqual(self.data["counts"], {"where": {"local": 3, "cloud": 1}, "rules": {"inventories/**": 1, "default": 1, "scan token-prefix": 1, "smoke:codex": 1}})

    def test_each_line_links_to_its_rule_and_explains_it_without_a_value(self):
        self.assertEqual(self.data["rules"], ["inventories/**", "default", "scan token-prefix", "smoke:codex"])
        self.assertEqual(self.data["index"], [1, -1, -1, -1])
        self.assertEqual(self.data["why"], ["Local: inventories/x.yml matches the secret rule inventories/**.", "Cloud: no secret rule matched and the leak scan found nothing.",
                                            "Local: the leak scan found token-prefix in app/config.py.", "Local: codex has no passing cloud smoke test."])

    def test_each_git_branch_and_start_check_of_the_router_is_explained_by_its_own_reason(self):
        self.assertEqual(self.data["placed"], ["Local: the harness has no hub start.", "Local: no branch was named for the result.",
                                               "Local: a.py is not tracked by git.", "Local: a.py has uncommitted changes.",
                                               "Local: no GitHub remote-tracking ref holds HEAD.", "Local: me/demo is not opted in to the cloud."])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestCloudPlate(unittest.TestCase):
    def test_a_remote_agent_wears_the_cloud_plate_linking_its_session_in_the_badges_place_and_a_local_one_its_rank(self):
        data = node(PLATE_PROBE, str(TEMPLATES / "page-badge.js"), str(TEMPLATES / "avatarbadge.js"), json.dumps({"Scout": URL}))
        self.assertEqual(data["remote"], {"cloud": True, "slot": "cloud-plate", "href": URL, "label": "Scout runs in a cloud session"})
        self.assertEqual(data["session"], data["remote"])
        self.assertEqual(data["local"], {"cloud": False, "slot": "rank-badge-slot", "href": None, "label": None})


if __name__ == "__main__":
    unittest.main()
