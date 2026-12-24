from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from unittest import TestCase, main, mock, skipUnless

import hub_support
import inotify_usage
import resources as sampler
from kvb_orchestrator import machine
from kvb_orchestrator.signed import opscripts
from test_hub_tab_flyout import DOM_STUB
from test_resources_thermal import Panel

SOURCE = hub_support.HUB.parent / "operator-scripts"
SCRIPT = SOURCE / "inotify_limit.sh"
TEMPLATES = hub_support.HUB / "templates"
WATCH_LIMITS = opscripts.read_manifest(SOURCE)["set_inotify"].params["watches"]["enum"]
LINE = "inotify wd:{} ino:2a sdev:fd00001 mask:fce ignored_mask:0 fhandle-bytes:8 fhandle-type:1 f_handle:2a00000000000000\n"


def task(proc: Path, pid: int, comm: str, fds: dict[int, tuple[str, int | None]]) -> Path:
    """Args:
        proc: the fake /proc.
        pid: the process id.
        comm: its name.
        fds: {fd: (link target, inotify lines of its fdinfo or None for no fdinfo file)}.
    """
    base = proc / str(pid)
    (base / "fd").mkdir(parents=True)
    (base / "fdinfo").mkdir()
    (base / "comm").write_text(f"{comm}\n", encoding="utf-8")
    for fd, (link, watches) in fds.items():
        os.symlink(link, base / "fd" / str(fd))
        if watches is not None:
            (base / "fdinfo" / str(fd)).write_text("pos:\t0\nflags:\t02004000\nmnt_id:\t16\n" + "".join(LINE.format(index) for index in range(watches)), encoding="utf-8")
    return base


def fake_proc(root: Path) -> Path:
    proc = root / "proc"
    limits = proc / inotify_usage.LIMITS
    limits.mkdir(parents=True)
    (limits / inotify_usage.WATCHES_MAX).write_text("524288\n", encoding="utf-8")
    (limits / inotify_usage.INSTANCES_MAX).write_text("1024\n", encoding="utf-8")
    task(proc, 101, "code", {3: (inotify_usage.LINK, 3), 4: ("pipe:[77]", 7)})
    task(proc, 202, "claude", {5: (inotify_usage.LINK, 5)})
    broken = task(proc, 303, "broken", {6: (inotify_usage.LINK, None), 7: (inotify_usage.LINK, 4)})
    (broken / "fdinfo" / "7").chmod(0)
    return proc


class TestSampler(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = fake_proc(self.root)

    def test_two_processes_with_3_and_5_watches_in_two_inotify_fds_give_8_watches_and_2_instances(self):
        if os.geteuid() == 0:
            self.skipTest("root reads the mode 0 fdinfo")
        found = inotify_usage.usage(self.proc, os.getuid())
        self.assertEqual((found["inotify_watches"], found["inotify_instances"]), (8, 2))
        self.assertEqual((found["inotify_watches_max"], found["inotify_instances_max"]), (524288, 1024))
        self.assertEqual(found["inotify_holders"], [{"name": "claude", "watches": 5}, {"name": "code", "watches": 3}])

    def test_negative_control_another_users_processes_and_a_missing_proc_count_nothing(self):
        other = inotify_usage.usage(self.proc, os.getuid() + 1)
        self.assertEqual((other["inotify_watches"], other["inotify_instances"], other["inotify_holders"]), (0, 0, []))
        bare = inotify_usage.usage(self.root / "none", os.getuid())
        self.assertEqual((bare["inotify_watches"], bare["inotify_watches_max"], bare["inotify_instances_max"]), (0, None, None))

    def test_an_unreadable_fdinfo_entry_is_skipped_and_the_sample_is_still_written_with_integer_fields(self):
        row = sampler.sample(self.proc, self.root / "sys", dict, lambda _argv: None, lambda _argv: (None, ""), self.root, sampler.unsensed, self.root / "no-scripts")
        fields = [row[key] for key in machine.INOTIFY_FIELDS]
        self.assertTrue(all(isinstance(value, int) and not isinstance(value, bool) for value in fields), fields)
        self.assertEqual(row["inotify_instances"], 2 if os.geteuid() else 3)
        self.assertEqual(json.loads(json.dumps(row))["inotify_holders"][0]["name"], "claude")


class TestHub(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "resources"
        folder.mkdir()
        row = {"t": int(time.time()), "epp": "default", "inotify_watches": 1004083, "inotify_watches_max": 4194304, "inotify_instances": 105, "inotify_instances_max": 8192,
               "inotify_holders": [{"name": "code-oss", "watches": 605112}, {"name": "claude", "watches": 231411}, {"name": "node", "watches": 9}]}
        (folder / "samples.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.installed = self.root / "installed"
        self.installed.mkdir()
        self.enterContext(mock.patch.dict(os.environ, {opscripts.INSTALLED_ENV: str(self.installed)}))

    def install(self) -> None:
        shutil.copyfile(SOURCE / opscripts.MANIFEST, self.installed / opscripts.MANIFEST)

    def save(self, watches: object) -> tuple[Panel, dict | str]:
        panel = Panel(self.root)
        try:
            return panel, panel.save_machine(json.dumps({"limits": None, "base": None, "config": {}, "epp": None, "inotify": watches, "proof": None}).encode())
        except machine.ToolError as error:
            return panel, str(error)

    def test_the_machine_payload_serves_the_four_fields_and_the_holders_of_the_newest_sample(self):
        self.install()
        view = Panel(self.root).machine_view()
        self.assertEqual([view[key] for key in machine.INOTIFY_FIELDS], [1004083, 4194304, 105, 8192])
        self.assertEqual(view["inotify_holders"][0], {"name": "code-oss", "watches": 605112})
        self.assertEqual((view["inotify_ready"], view["inotify_choices"]), (True, WATCH_LIMITS))

    def test_an_installed_set_inotify_takes_a_listed_limit_as_its_script_card(self):
        self.install()
        panel, view = self.save(2097152)
        self.assertEqual(panel.scripts.calls, [(machine.OPERATOR_SCRIPT, ["add", "machine-inotify", "--script", "set_inotify", "--param", "watches=2097152", "--reason", machine.INOTIFY_REASON, "--session", "Machine panel"])])
        self.assertEqual(view["inotify_watches_max"], 4194304)

    def test_negative_control_no_card_for_a_limit_outside_the_enum_a_boolean_or_while_not_installed(self):
        self.install()
        for watches in (1000, True, "2097152"):
            with self.subTest(watches=watches):
                panel, refused = self.save(watches)
                self.assertEqual(panel.scripts.calls, [])
                self.assertIn("no watch limit", refused)
        (self.installed / opscripts.MANIFEST).unlink()
        panel, refused = self.save(2097152)
        self.assertEqual(panel.scripts.calls, [])
        self.assertIn("not installed yet", refused)


class TestScript(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls.log"
        for name in ("sysctl", "systemctl"):
            stub = self.bin / name
            stub.write_text(f'#!/bin/sh\necho "{name} $*" >>"{self.log}"\n', encoding="utf-8")
            stub.chmod(0o755)
        self.settings = self.root / "settings.json"
        self.settings.write_text(json.dumps({"origin": "http://localhost:8737", "source": "/repo", "user": "op"}), encoding="utf-8")
        self.conf = self.root / "90-inotify-instances.conf"
        text = SCRIPT.read_text(encoding="utf-8")
        moved = text.replace("conf=/etc/sysctl.d/90-inotify-instances.conf\n", f"conf={self.conf}\n").replace("settings=/etc/kvb-operator-scripts/settings.json\n", f"settings={self.settings}\n")
        self.assertEqual(len(moved.splitlines()), len(text.splitlines()))
        self.assertNotIn("/etc/", moved)
        self.script = self.root / SCRIPT.name
        self.script.write_text(moved, encoding="utf-8")

    def run_script(self, value: str) -> subprocess.CompletedProcess:
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "LANG": "C.UTF-8"}
        return subprocess.run(["bash", str(self.script), value], env=env, capture_output=True, text=True, timeout=30, check=False)

    def test_the_manifest_pins_the_script_and_offers_exactly_the_limits_it_takes(self):
        script = opscripts.read_manifest(SOURCE)["set_inotify"]
        self.assertEqual(script.sha256, hashlib.sha256(SCRIPT.read_bytes()).hexdigest())
        allowed = re.search(r"^([0-9 |]+)\) ;;$", SCRIPT.read_text(encoding="utf-8"), re.MULTILINE).group(1)
        self.assertEqual([int(value) for value in allowed.split("|")], script.params["watches"]["enum"])

    def test_a_listed_limit_writes_both_keys_loads_them_and_restarts_the_hubs_path_units(self):
        done = self.run_script("2097152")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.conf.read_text(encoding="utf-8"), "fs.inotify.max_user_watches = 2097152\nfs.inotify.max_user_instances = 8192\n")
        self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(), [
            f"sysctl --load {self.conf}", "systemctl --user --machine op@.host reset-failed kvb-*.path", "systemctl --user --machine op@.host start kvb-*.path"])

    def test_negative_control_a_value_outside_the_enum_is_refused_and_writes_nothing(self):
        for value in ("1000", "2097152 ", "-1"):
            with self.subTest(value=value):
                done = self.run_script(value)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertFalse(self.conf.exists())
                self.assertFalse(self.log.exists())


PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const [dir, raw] = process.argv.slice(1);
const data = JSON.parse(raw);
El.prototype.removeAttribute = function remove(name) { delete this.attrs[name]; };
Object.defineProperty(El.prototype, "textContent", {...Object.getOwnPropertyDescriptor(El.prototype, "textContent"), set(value) { this.replaceChildren(String(value)); }});
Object.defineProperty(El.prototype, "classList", {configurable: true, get() { const node = this; return {contains: () => false, toggle: () => {}}; }});
const calls = {signed: [], sent: []};
const context = vm.createContext({
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Map, Set, Date,
  Nav: require(`${dir}/nav.js`), MachinePanel: require(`${dir}/machine.js`), h, s: h, icon, named, document: doc, ui: {offline: false},
  window: {setInterval: () => 1, setTimeout: () => 0, addEventListener: () => {}}, PageBar: {tools: (screen, node) => node}, SlowRequests: {section: () => null},
  boxHead: (label, cls, ...kids) => h("div", {"aria-label": label}, ...kids), homeFetch: () => null, keep: () => {}, toast: () => {}, fail: () => [],
  fetch: async () => ({ok: false}), Limits: {loosened: () => []}, limitsReplaced: () => false,
  signedProof: async (path, payload) => { calls.signed.push({path, payload}); return {proof: "page-proof"}; },
  sendJson: async (path, body) => { calls.sent.push({path, body}); return {ok: true, data}; },
});
vm.runInContext(["page-machine.js", "page-machine-controls.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n"), context);
const view = vm.runInContext("machineView", context);
const Panel = context.MachinePanel;
(async () => {
  const screen = context.machineScreen();
  view.data = data;
  context.drawMachine();
  const gauges = view.dom.limits.map((one) => [one.limit.id, one.root.attrs["aria-valuetext"], one.root.attrs["aria-valuenow"], one.root.attrs["aria-valuemax"], one.root.attrs["data-tip"], one.fill.style.width]);
  const shown = screen.all().filter((one) => one.attrs["data-gauge"]).map((one) => one.attrs["data-gauge"]);
  const panel = context.machineControls("energy");
  panel.connected = true;
  view.now = null;
  context.drawMachine();
  const steer = view.steer;
  const select = steer.controls.all().find((one) => one.tag === "select" && one.attrs["aria-label"] === Panel.INOTIFY.name);
  const options = select.children.map((one) => one.attrs.value);
  const before = [select.value, select.disabled, steer.save.hidden];
  select.fire("change", {target: {value: "2097152"}});
  const staged = !steer.save.hidden;
  steer.save.click();
  for (let at = 0; at < 6; at += 1) { await new Promise((resolve) => setImmediate(resolve)); }
  const missing = Panel.limitReading(Panel.LIMITS[0], {});
  const unready = {...data, inotify_ready: false, inotify_choices: []};
  console.log(JSON.stringify({gauges, shown, options, before, staged, signed: calls.signed, sent: calls.sent, missing,
    busiest: view.dom.busiest.textContent, live: Panel.live(data).busiest,
    choices: Panel.watchChoices({inotify_choices: [524288, 8388608], inotify_watches_max: 4194304}), unchanged: Panel.changes(data, Panel.initial(data)),
    instancesTip: Panel.limitReading(Panel.LIMITS[1], data).tip, unready: Panel.watchChoices(unready)}));
})();
"""
DATA = {"t": 1_800_000_000, "inotify_watches": 1004083, "inotify_watches_max": 4194304, "inotify_instances": 105, "inotify_instances_max": 8192, "inotify_ready": True, "inotify_choices": WATCH_LIMITS,
        "inotify_holders": [{"name": "code-oss", "watches": 605112}, {"name": "claude", "watches": 231411}, {"name": "node", "watches": 9}], "epp": "default", "epp_choices": ["default"], "epp_ready": True,
        "busiest": [{"name": "claude", "cpu": 12.4}, {"name": "<b>x</b>", "cpu": 5}]}


@skipUnless(shutil.which("node"), "no node")
class TestPanel(TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(DATA)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_resources_machine_shows_a_watch_and_an_instance_gauge_with_used_max_and_percent(self):
        (watches, instances) = self.data["gauges"]
        self.assertEqual(watches[:4], ["watches", "1004083 / 4194304 · 24 %", "1004083", "4194304"])
        self.assertEqual(instances[:4], ["instances", "105 / 8192 · 1 %", "105", "8192"])
        self.assertEqual((watches[5], instances[5]), ("24%", "1%"))
        self.assertEqual(self.data["shown"][-2:], ["watches", "instances"])

    def test_the_watch_gauges_tooltip_names_the_top_three_holders_by_process_name(self):
        self.assertTrue(self.data["gauges"][0][4].endswith("top holders: code-oss 605112, claude 231411, node 9"), self.data["gauges"][0][4])
        self.assertNotIn("top holders", self.data["instancesTip"])

    def test_the_panel_names_the_busiest_programs_outside_the_queue_also_while_a_control_stages_a_change(self):
        self.assertEqual(self.data["busiest"], "Outside the queue: claude 12 %, <b>x</b> 5 %")
        self.assertEqual(self.data["live"], DATA["busiest"])

    def test_negative_control_a_sample_without_the_fields_shows_a_dash_and_no_fill(self):
        self.assertEqual(self.data["missing"], {"used": None, "max": None, "share": 0, "text": "–", "tip": machine_tip()})
        self.assertIsNone(self.data["unchanged"])

    def test_the_dropdown_offers_exactly_the_five_limits_and_save_sends_the_pick_as_inotify(self):
        self.assertEqual(self.data["options"], [str(value) for value in WATCH_LIMITS])
        self.assertEqual(self.data["before"], ["4194304", False, True])
        self.assertTrue(self.data["staged"])
        change = {"limits": None, "base": None, "config": {}, "epp": None, "inotify": 2097152}
        self.assertEqual(self.data["signed"], [{"path": "/api/machine/sign", "payload": change}])
        self.assertEqual(self.data["sent"], [{"path": "/api/machine", "body": {**change, "proof": "page-proof"}}])

    def test_a_limit_in_force_outside_the_schema_still_shows_in_order(self):
        self.assertEqual(self.data["choices"], [524288, 4194304, 8388608])
        self.assertEqual(self.data["unready"], [4194304])


def machine_tip() -> str:
    done = subprocess.run(["node", "-e", "console.log(require(process.argv[1]).LIMITS[0].tip)", str(TEMPLATES / "machine.js")], capture_output=True, text=True, timeout=60, check=True)
    return done.stdout.strip()


if __name__ == "__main__":
    main()
