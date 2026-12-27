from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK, verifier
from test_settings_writer import ORIGINAL
from test_settings_writer import host as writer_host

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "firewall-shots")))
SECRET = ORIGINAL["env"]["EXAMPLE_FLAG"]
ASKED = ["Bash(make deploy:*)", "Bash(make clean:*)", "Bash(git push:*)"]
SHOW = """(async () => {@HELPERS@
  await screenShown(8000);
  const tabs = () => all("#main .controls-leaf").map((node) => node.dataset.leaf);
  const first = tabs();
  await controlsTab("rules/settings");
  const ready = await until(() => all("#main table.fw-table tbody[data-source]").length > 0, 10000);
  if (!ready) {
    return {error: text(document.getElementById("main"))};
  }
  const owned = (svg) => svg.closest("button, a, label, [title]");
  const rows = () => all("#main table.fw-table tr[data-filter]");
  const chip = (id) => document.querySelector(`#main [aria-label="Show rules"] button[data-filter="${id}"]`);
  const sources = all("#main tbody[data-source]").map((node) => node.dataset.source);
  const folded = {expanded: all("#main .fw-fold").map((node) => node.getAttribute("aria-expanded")), rows: rows().length};
  for (const source of sources) {
    all("#main tbody[data-source]").find((node) => node.dataset.source === source).querySelector(".fw-fold").click();
  }
  const opened = all("#main .fw-fold").map((node) => node.getAttribute("aria-expanded"));
  const shown = rows().map((node) => [node.dataset.filter, node.dataset.list || null, node.dataset.entry || null, text(node.querySelector(".fw-hits")), node.hasAttribute("data-unused")]);
  chip("deny").click();
  const withoutDeny = {pressed: chip("deny").getAttribute("aria-pressed"), deny: rows().filter((node) => node.dataset.filter === "deny").length, rows: rows().length};
  chip("deny").click();
  const picked = tabs();
  const restored = rows().length;
  const heads = all('#main table.fw-table[aria-label="Firewall rules"] thead th').map(text);
  const chips = all('#main [aria-label="Show rules"] button').map((node) => [node.dataset.filter, node.getAttribute("aria-pressed")]);
  await controlsTab("rules/patterns");
  const patterns = (await until(() => all('#main [aria-label="Never granted"] li').length, 8000)) ? (await pagedAll(() => all('#main [aria-label="Never granted"] li').map(text))).length : 0;
  await controlsTab("rules/signed");
  (await until(() => document.querySelector("#main [data-new-rule]"), 8000)).click();
  const sheet = await until(() => document.querySelector("#sheet .rule-form"), 4000);
  const targets = sheet ? all('select[aria-label="Applies to"] option', sheet).map(text) : null;
  document.querySelector("#sheet .sheet-head button").click();
  await controlsTab("rules/settings");
  const wrap = await until(() => document.querySelector("#main .fw-table-wrap"), 8000);
  wrap.scrollIntoView({block: "start"});
  await sleep(100);
  return {
    title: text(document.querySelector("#page-tools .box-head h2.box-title")),
    tabs: {first, picked},
    subs: all("#tabs .tab-flyout:not([hidden]) button").map(name),
    sources,
    folded,
    opened,
    rows: shown,
    withoutDeny,
    restored,
    heads,
    chips,
    patterns,
    targets,
    unlabelled: all("#main svg.bi").filter((svg) => {
      const owner = owned(svg);
      return !owner || (!text(owner) && !((owner.getAttribute("title") || owner.getAttribute("data-tip")) && owner.getAttribute("aria-label")));
    }).map((svg) => (owned(svg) || svg.parentElement).outerHTML.slice(0, 160)),
    secret: document.documentElement.innerHTML.includes("@SECRET@"),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
    scrolls: wrap.scrollWidth > wrap.clientWidth,
    widths: (() => {
      const chain = [];
      for (let node = wrap; node && node !== document.body; node = node.parentElement) {
        chain.push([node.tagName, node.className, node.getAttribute("role"), node.clientWidth, node.scrollWidth, getComputedStyle(node).overflowX]);
      }
      return chain;
    })(),
  };
})()"""
SIGN = """(async () => {@HELPERS@
  const entryNode = (entry) => all("#main tr[data-entry]").find((node) => node.dataset.entry === entry);
  if (@REMOVE@) {
    entryNode("Bash(git status:*)").querySelector('button[aria-label="Remove"]').click();
    await sleep(100);
  }
  const form = document.querySelector('#main form[aria-label="Stage a settings change"]');
  form.querySelector('select[aria-label="Settings file"]').value = "@FILE@";
  form.querySelector('select[aria-label="List"]').value = "permissions.allow";
  form.querySelector('input[aria-label="Entry"]').value = "@ENTRY@";
  form.requestSubmit();
  await sleep(100);
  const staged = all('#main [aria-label="Staged changes"] li').map((node) => node.dataset.staged);
  document.querySelector("#main .apply-bar button[data-apply]").click();
  const diff = await until(() => document.querySelector('.sheet-box [aria-label="Diff"] pre.fw-diff'), 8000);
  if (!diff) {
    return {error: "no diff", toasts: all("#toasts .toast").map(text)};
  }
  const lines = (cls) => all(`span.${cls}`, diff).map((node) => node.textContent.trim());
  const shown = {added: lines("add"), removed: lines("del"), staged, labelled: all(".sheet-box button").every((button) => text(button) || (button.title && button.getAttribute("aria-label")))};
  document.querySelector('.sheet-box button[aria-label="Sign and apply"]').click();
  const done = await until(() => document.querySelector(".sheet-box [data-result]"), 30000);
  shown.result = done ? done.dataset.result : null;
  shown.text = text(done);
  shown.toasts = all("#toasts .toast").map(text);
  shown.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return shown;
})()"""
TOOLS = """(async () => {@HELPERS@
  await screenShown(8000);
  await controlsTab("tools");
  const rowOf = (name) => document.querySelector(`#main .tool-row[data-tool="${name}"]`);
  const flip = async (name, staged) => {
    (await untilPaged(() => rowOf(name), 4000)).querySelector("input.switch").click();
    return until(() => rowOf(name) && rowOf(name).hasAttribute("data-staged") === staged, 4000);
  };
  if (!await until(() => rowOf("blender"), 10000)) {
    return {error: text(document.getElementById("main"))};
  }
  const key = (row) => JSON.stringify(row);
  const rows = async () => (await pagedAll(() => all("#main .tool-row").map((node) => [node.closest("[data-list]").dataset.list, node.dataset.tool, node.dataset.on, node.hasAttribute("data-staged")]))).sort((one, two) => (key(one) < key(two) ? -1 : 1));
  const bar = () => document.querySelector('#main .apply-bar[aria-label="Apply changes"]');
  const found = {before: await rows(), hidden: bar().hidden};
  await flip("blender", true);
  await flip("caveman@caveman", true);
  await flip("caveman@caveman", false);
  await flip("enableArtifact", true);
  found.staged = {rows: await rows(), apply: text(bar().querySelector("button[data-apply]")), hidden: bar().hidden, list: all("li code", bar()).map(text)};
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  found.unlabelled = all("#main input.switch").filter((node) => !node.getAttribute("aria-label")).length;
  if (!@SIGN@) {
    bar().querySelector('button[aria-label="Discard"]').click();
    found.discarded = {hidden: bar().hidden, rows: await rows()};
    return found;
  }
  bar().querySelector("button[data-apply]").click();
  const diff = await until(() => document.querySelector('.sheet-box [aria-label="Diff"] pre.fw-diff'), 8000);
  if (!diff) {
    return {...found, error: "no diff", toasts: all("#toasts .toast").map(text)};
  }
  const lines = (cls) => all(`span.${cls}`, diff).map((node) => node.textContent.trim());
  found.added = lines("add");
  found.removed = lines("del");
  document.querySelector('.sheet-box button[aria-label="Sign and apply"]').click();
  const done = await until(() => document.querySelector(".sheet-box [data-result]"), 30000);
  found.result = done ? done.dataset.result : null;
  found.after = (await until(() => rowOf("blender") && rowOf("blender").dataset.on === "false" && !rowOf("blender").hasAttribute("data-staged"), 15000)) ? await rows() : null;
  found.barAfter = bar().hidden;
  found.secret = document.documentElement.innerHTML.includes("fixture-secret");
  return found;
})()"""
GROUP_RULE = """(async () => {@HELPERS@
  const prompts = [];
  new MutationObserver((records) => records.forEach((record) => record.addedNodes.forEach((node) => {
    if (node.id === "passkey-prompt") {
      prompts.push(text(node));
    }
  }))).observe(document.body, {childList: true});
  const choose = (select, value) => {
    select.value = value;
    select.dispatchEvent(new Event("change"));
  };
  const groupValue = (select) => [...select.options].map((option) => option.value).find((value) => value.startsWith("group:"));
  const setRow = () => document.querySelector('#main [data-set="ci"]');
  const setTarget = () => setRow().querySelector("select");
  const setTake = () => setRow().querySelector('button[aria-label="Take over"]');
  const setState = () => ({label: text(setTarget().selectedOptions[0]), value: setTarget().value.split(":")[0], blocked: setTake().disabled, valid: setTarget().checkValidity()});
  const stage = async (entry) => {
    await controlsTab("rules/settings");
    const form = await until(() => document.querySelector('#main form[aria-label="Stage a settings change"]'), 8000);
    form.querySelector('input[aria-label="Entry"]').value = entry;
    form.requestSubmit();
    return until(() => all('#main [aria-label="Staged changes"] li').find((node) => node.dataset.staged === `add ${entry}`), 8000);
  };
  const unfold = () => all("#main details[data-fold]").forEach((fold) => {
    fold.open = true;
  });
  const openForm = async () => {
    await controlsTab("rules/signed");
    (await until(() => document.querySelector("#main [data-new-rule]"), 8000)).click();
    return until(() => document.querySelector("#sheet .rule-form"), 8000);
  };
  const setsLeaf = async () => {
    await controlsTab("rules/sets");
    return until(setRow, 8000);
  };
  await screenShown(8000);
  const landed = location.hash;
  await controlsTab("rules/groups");
  await until(() => document.querySelector('#main form[aria-label="New agent group"]'), 10000);
  const group = document.querySelector('#main form[aria-label="New agent group"]');
  group.querySelector('input[aria-label="Group name"]').value = "builders";
  for (const box of group.querySelectorAll('[aria-label="Members"] input[type="checkbox"]')) {
    box.checked = true;
  }
  group.requestSubmit();
  const row = await until(() => document.querySelector('#main [data-group="builders"]'), 8000);
  const named = {group: text(document.querySelector('#main [data-group="builders"] strong')), members: text(document.querySelector('#main [data-group="builders"] .muted'))};
  const rules = await openForm();
  const target = rules.querySelector('select[aria-label="Applies to"]');
  const choice = await until(() => [...target.options].find((option) => option.value.startsWith("group:")), 8000);
  if (!row || !choice) {
    return {error: "no group", toasts: all("#toasts .toast").map(text)};
  }
  target.value = choice.value;
  rules.querySelector('input[placeholder="make test*"]').value = "make e2e";
  rules.requestSubmit();
  const ruleRow = () => all("#main li.hub-rule").find((node) => all("code", node).some((code) => text(code) === "make e2e"));
  const pill = await until(() => all("#main li.hub-rule [data-agents]").find((node) => text(node) === "group builders"), 15000);
  unfold();
  const hits = await until(() => ruleRow() && text(ruleRow().querySelector(".hub-rule-count")), 8000);
  const closed = await until(() => !document.querySelector("#sheet .rule-form"), 2000);
  const found = {landed, ...named, pills: all("#main li.hub-rule [data-agents]").map(text), found: Boolean(pill), hits, sheet: !closed, toasts: all("#toasts .toast").map(text)};
  await controlsTab("rules/sets");
  const sets = await until(() => document.querySelector('#main form[aria-label="New rule set"]'), 8000);
  sets.querySelector('input[aria-label="Set name"]').value = "ci";
  for (const box of sets.querySelectorAll('[aria-label="Rules"] input[type="checkbox"]')) {
    box.checked = box.closest("label").textContent.includes("make e2e");
  }
  sets.requestSubmit();
  if (!await until(setRow, 8000)) {
    return {...found, error: "no rule set", toasts: all("#toasts .toast").map(text)};
  }
  found.fresh = setState();
  choose(setTarget(), groupValue(setTarget()));
  await stage("Bash(make e2e:*)");
  await setsLeaf();
  found.kept = setState();
  setTake().click();
  found.taken = await until(() => all("#toasts .toast").map(text).find((line) => line.startsWith("ci:")), 15000);
  found.reloaded = await until(() => setRow() && setTarget().value.startsWith("group:") && setState(), 8000);
  const form = await openForm();
  const picker = form.querySelector('select[aria-label="Applies to"]');
  const sign = form.querySelector("[data-sign]");
  choose(picker, groupValue(picker));
  found.picked = {value: picker.value.split(":")[0], blocked: sign.disabled};
  const sent = [];
  const fetched = window.fetch;
  window.fetch = (url, options) => {
    sent.push(String(url));
    return fetched(url, options);
  };
  await controlsTab("rules/groups");
  (await until(() => document.querySelector('#main [data-group="builders"] button[aria-label="Delete group"]'), 8000)).click();
  await until(() => picker.value === "gone" || !picker.isConnected, 8000);
  found.gone = {connected: picker.isConnected, value: picker.value, label: text(picker.selectedOptions[0]), valid: picker.checkValidity(), blocked: sign.disabled, groups: [...picker.options].filter((option) => option.value.startsWith("group:")).length};
  await stage("Bash(make e2e-again:*)");
  await setsLeaf();
  found.setGone = setState();
  setTake().click();
  await sleep(500);
  found.sent = sent.filter((url) => url.startsWith("/api/rules") && !["/api/rules/match", "/api/rules/claude"].includes(url));
  choose(picker, "all");
  found.again = {value: picker.value, valid: picker.checkValidity(), blocked: sign.disabled, options: [...picker.options].map((option) => option.value).includes("gone")};
  await controlsTab("rules/signed");
  await until(ruleRow, 8000);
  const toggle = () => ruleRow().querySelector("input.switch");
  toggle().click();
  found.off = Boolean(await until(() => ruleRow() && ruleRow().dataset.on === "false" && !toggle().checked, 8000));
  toggle().click();
  found.on = Boolean(await until(() => ruleRow() && ruleRow().dataset.on === "true" && toggle().checked, 15000));
  found.prompts = prompts;
  return found;
})()"""


def signed_lines(rule: dict) -> list[str]:
    """Returns:
        The lines the passkey prompt shows for a stored make e2e rule before
        its target, its lifetime in days as N.
    """
    return ["ask Bash: make e2e", "in *", f"until {time.strftime('%Y-%m-%d %H:%M', time.gmtime(rule['expires']))} UTC, in N days"]


def probe(template: str, values: dict[str, str]) -> str:
    text = template.replace("@HELPERS@", base.HELPERS)
    for name, value in values.items():
        text = text.replace(f"@{name}@", value)
    return text


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFirewallE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    beside = base.OrchestratorE2ECase.beside
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.claim("s2", "Stage")
        self.snapshot()
        home = self.outside / "home"
        self.settings = home / ".claude" / "settings.json"
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({**ORIGINAL, "permissions": {**ORIGINAL["permissions"], "ask": ASKED}}, indent=2) + "\n", encoding="utf-8")
        self.settings.chmod(0o640)
        tree = self.outside / "writer-tree.json"
        tree.write_text(json.dumps({"repos": [{"path": str(self.outside / "demo"), "known": True, "default": "main"}]}), encoding="utf-8")
        trust = verifier.Trust(approvers=self.approvers, replay=self.replay / "firewall.json", origin=self.origin)
        self.writer = writer_host.Writer(trust, home, tree)
        self.spool = self.state / "firewall"
        verifier.write_private(self.spool / "view.json", self.writer.view())
        self.page_url = f"http://localhost:{self.port}/"

    def host_unit(self) -> None:
        if any((self.spool / "jobs").iterdir()):
            writer_host.cycle(self.spool / "jobs", self.spool / "results", self.writer)
            verifier.write_private(self.spool / "view.json", self.writer.view())

    def test_chromium_shows_the_settings_and_signs_a_settings_diff_at_three_widths(self):
        authenticator = self.authenticator()
        for command in ("make deploy", "make deploy --dry", "git push origin main"):
            self.create_ask({**ASK, "command": command})
        self.beside(self.host_unit)
        steps = []
        for index, (width, height) in enumerate(base.WIDTHS):
            values = {"SECRET": SECRET, "FILE": str(self.settings), "ENTRY": f"Bash(make lint-{width}:*)", "REMOVE": "true" if index == 0 else "false"}
            steps.append({"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "wait": 1500, "probe": probe(SHOW, values), "shot": str(OUT / f"chromium-{width}-firewall.png")})
            steps.append({"width": width, "height": height, "url": None, "wait": 0, "probe": probe(SIGN, values), "shot": str(OUT / f"chromium-{width}-firewall-signed.png")})
        data = self.drive(steps, authenticator)
        (OUT / "chromium-firewall.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        for index, (width, _) in enumerate(base.WIDTHS):
            shown, signed = data["results"][2 * index : 2 * index + 2]
            with self.subTest(width=width):
                self.assertNotIn("error", shown, shown)
                self.assertEqual((shown["title"], shown["subs"]), ("Controls", base.SUBS))
                self.assertEqual(shown["tabs"], {"first": ["overview"], "picked": ["rules/settings"]})
                self.assertEqual(shown["sources"], [str(self.settings)])
                self.assertEqual(shown["folded"], {"expanded": ["false"], "rows": 0})
                self.assertEqual(shown["opened"], ["true"])
                self.assertEqual(shown["heads"], ["Action", "Tool", "Pattern", "Scope", "Source", "Hits (7 days)", ""])
                self.assertEqual(shown["chips"], [[chip, "true"] for chip in ("allow", "ask", "deny", "sandbox")])
                rows = shown["rows"]
                self.assertEqual([row[0] for row in rows], sorted((row[0] for row in rows), key=["deny", "ask", "allow", "sandbox"].index))
                for row in (
                    ["deny", "permissions.deny", "Read(~/.ssh/**)", "not seen", False],
                    ["ask", "permissions.ask", "Bash(make deploy:*)", "2", False],
                    ["ask", "permissions.ask", "Bash(make clean:*)", "0 unused", True],
                    ["ask", "permissions.ask", "Bash(git push:*)", "never granted: pushes", False],
                    ["allow", "permissions.allow", "Bash(make test:*)", "not seen", False],
                    ["sandbox", "sandbox.filesystem.allowWrite", "/tmp", "not seen", False],
                    ["sandbox", "sandbox.enabled", None, "not seen", False],
                ):
                    self.assertIn(row, rows)
                self.assertEqual(sum(1 for row in rows if row[0] == "allow" and row[2].startswith("Bash(make")), 1 + index)
                self.assertEqual(shown["withoutDeny"], {"pressed": "false", "deny": 0, "rows": len(rows) - 1})
                self.assertEqual(shown["restored"], len(rows))
                self.assertGreater(shown["patterns"], 5)
                self.assertEqual(shown["targets"], ["All agents", "Agent Skills", "Agent Stage"])
                self.assertEqual((shown["unlabelled"], shown["secret"], shown["wide"]), ([], False, False))
                self.assertEqual(shown["scrolls"], width < 600, shown["widths"])
                self.assertNotIn("error", signed, signed)
                self.assertTrue(any(line.startswith("+") and f'"Bash(make lint-{width}:*)"' in line for line in signed["added"]), signed["added"])
                self.assertEqual(any("git status" in line for line in signed["removed"]), index == 0)
                self.assertEqual((signed["result"], signed["labelled"], signed["wide"]), ("done", True, False), signed)
                self.assertIn("Settings: written", " ".join(signed["toasts"]))
        written = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(written["permissions"]["allow"], ["Bash(make test:*)", *(f"Bash(make lint-{width}:*)" for width, _ in base.WIDTHS)])
        self.assertEqual({key: written[key] for key in ("model", "env", "hooks", "sandbox")}, {key: ORIGINAL[key] for key in ("model", "env", "hooks", "sandbox")})
        backups = sorted(self.settings.parent.glob("settings.json.before-firewall-*"))
        self.assertEqual((len(backups), self.settings.stat().st_mode & 0o777), (3, 0o640))

    def test_chromium_switches_tools_stages_them_in_the_apply_bar_and_signs_them_at_three_widths(self):
        home = self.settings.parent.parent
        (home / ".claude.json").write_text(json.dumps({"mcpServers": {"blender": {"command": "fixture-secret-command"}}, "claudeAiMcpEverConnected": ["claude.ai Google Drive"]}), encoding="utf-8")
        (home / ".claude" / "plugins").mkdir()
        (home / ".claude" / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {"caveman@caveman": []}}), encoding="utf-8")
        self.settings.write_text(json.dumps({**ORIGINAL, "enabledPlugins": {"caveman@caveman": True}}, indent=2) + "\n", encoding="utf-8")
        verifier.write_private(self.spool / "view.json", self.writer.view())
        authenticator = self.authenticator()
        self.beside(self.host_unit)
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "wait": 1500, "probe": probe(TOOLS, {"SIGN": "true" if width == 390 else "false"}), "shot": str(OUT / f"chromium-{width}-controls-tools.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, authenticator)
        (OUT / "chromium-controls-tools.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        before = [["deniedMcpServers", "blender", "true", False], ["deniedMcpServers", "claude.ai Google Drive", "true", False], ["enabledPlugins", "caveman@caveman", "true", False], ["switches", "enableArtifact", "true", False]]
        staged = [["deniedMcpServers", "blender", "false", True], before[1], before[2], ["switches", "enableArtifact", "false", True]]
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["before"], found["hidden"]), (before, True))
                self.assertEqual(found["staged"], {"rows": staged, "apply": "Apply (2)", "hidden": False, "list": ["Block server blender", "Turn off Artifacts"]})
                self.assertEqual((found["wide"], found["unlabelled"]), (False, 0))
                if width != 390:
                    self.assertEqual(found["discarded"], {"hidden": True, "rows": before})
        signed = data["results"][-1]
        self.assertTrue(any('"serverName": "blender"' in line for line in signed["added"]), signed["added"])
        self.assertTrue(any('"enableArtifact": false' in line for line in signed["added"]), signed["added"])
        self.assertEqual((signed["result"], signed["after"], signed["barAfter"], signed["secret"]), ("done", [[*row[:3], False] for row in staged], True, False), signed)
        written = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(written, {**ORIGINAL, "enabledPlugins": {"caveman@caveman": True}, "deniedMcpServers": [{"serverName": "blender"}], "enableArtifact": False})

    def test_chromium_names_a_group_and_signs_a_rule_for_it(self):
        authenticator = self.authenticator()
        steps = [{"width": 1366, "height": 768, "url": f"{self.page_url}#rules/rules", "wait": 1500, "probe": probe(GROUP_RULE, {}), "shot": str(OUT / "chromium-1366-firewall-group-rule.png")}]
        data = self.drive(steps, authenticator)
        (OUT / "chromium-firewall-group.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["landed"], "#rules/rules/signed")
        self.assertEqual((found["group"], found["members"], found["found"], found["hits"], found["sheet"]), ("builders", "Skills, Stage", True, "0 of the last 0 asks", False), found)
        stored = [rule for rule in self.httpd.hub.rules.listed() if rule["pattern"] == "make e2e"]
        self.assertEqual([(rule["agents"], rule["proof"]["payload"]["agents"]) for rule in stored], [(["s1", "s2"], ["s1", "s2"])] * 2)
        for rule in stored:
            self.assertLess(abs(rule["expires"] - (time.time() + 7 * 86400)), 2 * 86400)
        self.assertEqual(found["fresh"], {"label": "Pick a target", "value": "", "blocked": True, "valid": False}, found)
        self.assertEqual(found["kept"], {"label": "Group builders", "value": "group", "blocked": False, "valid": True}, found)
        self.assertEqual(found["taken"], "ci: 1 of 1 rules signed for group builders")
        self.assertEqual(found["reloaded"], found["kept"])
        self.assertEqual(found["setGone"], {"label": "Target gone: pick again", "value": "gone", "blocked": True, "valid": False}, found)
        self.assertEqual(found["sent"], [])
        members = "Skills (s1), Stage (s2)"
        shown = [re.sub(r"in \d+\.\d days$", "in N days", prompt.removeprefix("Passkey signs"), flags=re.MULTILINE).split("\n") for prompt in found["prompts"]]
        made = sorted(stored, key=lambda rule: rule["created_ts"])
        self.assertEqual(shown[:2], [["Rule", *signed_lines(made[0]), f"for group builders: {members}"], ["Rule set ci", *signed_lines(made[1]), f"for group builders: {members}"]], found)
        self.assertIn(shown[2:], [[["Turn on rule", *signed_lines(rule), f"for agents {members}"]] for rule in made], found)
        self.assertTrue(found["prompts"][1].split("\n")[3].endswith("in 7.0 days"), found["prompts"])
        self.assertEqual((found["off"], found["on"], [rule["enabled"] for rule in self.httpd.hub.rules.listed() if rule["pattern"] == "make e2e"]), (True, True, [True, True]))
        self.assertEqual(found["picked"], {"value": "group", "blocked": False})
        self.assertEqual(found["gone"], {"connected": True, "value": "gone", "label": "Target gone: pick again", "valid": False, "blocked": True, "groups": 0}, found)
        self.assertEqual(found["again"], {"value": "all", "valid": True, "blocked": False, "options": False}, found)
        self.assertEqual(self.httpd.hub.groups.listed(), [])


if __name__ == "__main__":
    unittest.main()
