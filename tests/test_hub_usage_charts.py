"""Exercise requirement 120: the Usage charts above the table, their hub settings and the overlap-free Resources layout."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import settings

TEMPLATES = HUB / "templates"
MODULE = TEMPLATES / "usagechart.js"
STYLE = TEMPLATES / "style-resources.css"
T = 1_759_996_800
FIXTURE = """
const T = Number(process.argv[process.argv.length - 1]);
const row = (key, total, cost) => ({key, input: total / 2, output: total / 4, cache_read: total / 8, cache_write: total / 8, total, share: 1, cost, hit_rate: null});
const keys = Array.from({length: 13}, (_, at) => `s${at + 1}`);
const rows = keys.map((key, at) => row(key, (13 - at) * 100, key === "s12" ? null : key === "s13" ? 5 : 0.001 * (at + 1)));
const parts = rows.map((entry) => (entry.cost === null ? null : entry.key === "s13" ? {input: 5, output: 0, cache_read: 0, cache_write: 0} : {input: entry.cost / 2, output: entry.cost / 2, cache_read: 0, cache_write: 0}));
const points = [[T, "s1", 100, 0.1], [T + 3600, "s1", 200, 0.2], [T, "s2", 50, null], [T + 7200, "s11", 30, 0.03], [T + 7200, "zzz", 20, 0.02], [T - 3600, "s1", 999, 9]];
const data = {group: "skill", since: T + 10, until: T + 7200 + 10, filters: {}, split: false, rows, parts, total: row(null, 9100, null), prices: {date: "d", source: "s"}, mail_turns: [{day: "2026-12-31", turns: 7}, {day: "2026-12-30", turns: 3}], context: [{day: T - (T % 86400), agent: "Skills", turns: 4, median: 30000, p90: 99000, compactions: 2}], timeline: {bucket: 3600, points}};
"""
PROBE = """
const U = require(process.argv[1]);
@FIXTURE@
const pick = (found) => found.bands.map((band) => [band.key, band.rest, band.values, band.lower, band.upper, band.total]);
const tokens = U.ranked(data, "tokens");
const dollars = U.ranked(data, "dollars");
const pie = U.slices(tokens.groups);
console.log(JSON.stringify({
  tokens: {keys: tokens.groups.map((group) => [group.key, group.rest, group.value, group.count]), total: tokens.total, first: tokens.groups[0].parts},
  dollars: {keys: dollars.groups.map((group) => group.key), rest: dollars.groups[10], first: dollars.groups[0]},
  unlimited: U.ranked(data, "tokens", 13).groups.some((group) => group.rest),
  few: U.ranked({rows: rows.slice(0, 3), parts: parts.slice(0, 3)}, "tokens").groups.map((group) => group.key),
  pie: {shares: pie.map((slice) => slice.share), sum: pie.reduce((sum, slice) => sum + slice.share, 0), from: pie[0].from, to: pie[pie.length - 1].to, rest: pie[10].share},
  silent: U.slices([{key: "a", value: 0}, {key: "b", value: 0}]).map((slice) => [slice.share, slice.from, slice.to]),
  timeline: (() => {
    const found = U.timeline(data, "tokens", ["s1", "s2"], () => false);
    return {times: found.times, bucket: found.bucket, top: found.top, bands: pick(found)};
  })(),
  hidden: pick(U.timeline(data, "tokens", ["s1", "s2"], (band) => band.key === "s1")),
  money: pick(U.timeline(data, "dollars", ["s1", "s2"], () => false)),
  covered: pick(U.timeline(data, "tokens", ["s1", "s2", "s11", "zzz"], () => false)).map((band) => band[0]),
  hourly: pick(U.timeline({...data, group: "hour", timeline: {bucket: 3600, points: [[T, T, 100, 1], [T + 3600, T + 3600, 50, null]]}}, "tokens", ["ignored"], () => false)),
  formats: [U.format(1500, "tokens"), U.format(0.5, "dollars"), U.format(0.0042, "dollars"), U.format(0, "dollars")],
}));
""".replace("@FIXTURE@", FIXTURE)
PAGE_PROBE = """
const fs = require("fs");
const vm = require("vm");
const path = require("path");
const dir = path.dirname(process.argv[1]);
const Resources = require(path.join(dir, "resources.js"));
const UsageChart = require(process.argv[1]);
@FIXTURE@
const code = ["view-store.js", "legend-chips.js", "page-resources.js", "page-usage.js"].map((name) => fs.readFileSync(path.join(dir, name), "utf8")).join("\\n");
const make = (tag, attrs, children) => {
  const node = {tag, attrs: {}, children: [], textContent: "", isConnected: true, listeners: {},
    set className(value) { this.attrs.class = value; }, set type(value) { this.attrs.type = value; },
    setAttribute(key, value) { this.attrs[key] = String(value); }, getAttribute(key) { return this.attrs[key]; },
    addEventListener(name, run) { this.listeners[name] = run; },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    getBoundingClientRect() { return {width: 800, height: 120}; }};
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "on") {
      Object.assign(node.listeners, value);
    } else if (value !== null && value !== undefined && value !== false) {
      node.attrs[key] = value === true ? "" : String(value);
    }
  }
  node.children = children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
  return node;
};
const h = (tag, attrs, ...children) => make(tag, attrs, children);
const fetched = [];
const saved = [];
const context = {
  Resources, UsageChart, h, s: h, icon: (name) => make("svg", {"data-icon": name}, []), DAY: 86400, ui: {offline: false},
  settings: {usage: {chart: "bars", unit: "tokens"}},
  saveSettings: async (next) => {
    saved.push(next.usage);
    context.settings = next;
    return true;
  },
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  FullText: {tip: (node, text) => { node.tip = text; }},
  fixed: (value) => value.toFixed(1), absolute: {format: () => "d"}, clock: {format: () => "c"}, stampOf: (t) => new Date(t * 1000),
  document: {createElement: (tag) => make(tag, {}, []), querySelectorAll: () => []},
  nowSeconds: () => T + 7200, homeFetch: () => null, setTimeout: () => 0, clearTimeout: () => null,
  fetch: async (url) => {
    fetched.push(url);
    return {ok: true, json: async () => data};
  },
};
vm.runInNewContext(`${code}\\nViewStore.start({resources: {hidden: []}});\\napi = {usageContent, usageView, usagePanel, drawUsage, ViewStore};`, context);
const {api} = context;
const walk = (node, found) => {
  if (node && typeof node === "object") {
    found.push(node);
    node.children.forEach((child) => walk(child, found));
  }
  return found;
};
const has = (node, name) => (node.attrs.class || "").split(" ").includes(name);
const textOf = (node) => node.children.map((child) => (typeof child === "object" ? textOf(child) : String(child))).join("");
const settle = async () => {
  for (let round = 0; round < 5; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const drawn = () => api.usageContent(data, 800).flatMap((node) => walk(node, []));
const pressed = (all, key) => all.filter((node) => node.attrs[`data-use-${key}`]).map((node) => [node.attrs[`data-use-${key}`], node.attrs["aria-pressed"]]);
(async () => {
  const bars = drawn();
  const barNodes = bars.filter((node) => has(node, "use-bar"));
  const fold = bars.find((node) => node.attrs["data-usage-fold"] !== undefined);
  barNodes[0].listeners.click();
  await settle();
  const drill = fetched.slice(-1)[0];
  api.usageView.filters = {};
  context.settings = {usage: {chart: "bars", unit: "dollars"}};
  const money = drawn().filter((node) => has(node, "use-bar")).map((node) => [node.attrs["data-key"] || "rest", textOf(node.children.find((child) => has(child, "use-value")))]);
  context.settings = {usage: {chart: "pie", unit: "tokens"}};
  const pie = drawn();
  context.settings = {usage: {chart: "timeline", unit: "tokens"}};
  const timeline = drawn();
  const bands = timeline.filter((node) => has(node, "use-band"));
  bands[0].listeners.click();
  await settle();
  const banded = fetched.slice(-1)[0];
  api.usageView.filters = {};
  api.ViewStore.update("resources.hidden", () => [bands[0].attrs["data-band"]]);
  const hidden = drawn();
  api.ViewStore.update("resources.hidden", () => []);
  const hourly = api.usageContent({...data, group: "hour", rows: [row(T, 100, 1), row(T + 3600, 50, 1)], parts: [null, null], timeline: {bucket: 3600, points: [[T, T, 100, 1], [T + 3600, T + 3600, 50, 1]]}}, 800).flatMap((node) => walk(node, []));
  const steps = hourly.filter((node) => has(node, "use-step"));
  api.usageView.group = "hour";
  steps[1].listeners.click();
  await settle();
  const stepped = api.usageView.span;
  api.usageView.span = null;
  api.usageView.group = "skill";
  const agents = {...data, group: "agent", rows: data.rows.map((entry) => ({...entry, key: `agent-${entry.key}`})), timeline: {bucket: 3600, points: data.timeline.points.map(([t, key, tokens, cost]) => [t, `agent-${key}`, tokens, cost])}};
  const byAgent = {};
  for (const [chart, mark] of [["bars", "use-bar"], ["pie", "use-slice"], ["timeline", "use-band"]]) {
    context.settings = {usage: {chart, unit: "tokens"}};
    const nodes = api.usageContent(agents, 800).flatMap((node) => walk(node, [])).filter((node) => has(node, mark));
    byAgent[chart] = [nodes.length, nodes[0].attrs["data-key"], nodes.filter((node) => node.attrs["data-rest"] === "").length];
  }
  context.settings = {usage: {chart: "table", unit: "tokens"}};
  const table = drawn();
  const pieButton = table.find((node) => node.attrs["data-use-chart"] === "pie");
  await pieButton.listeners.click();
  const unitButton = drawn().find((node) => node.attrs["data-use-unit"] === "dollars");
  await unitButton.listeners.click();
  console.log(JSON.stringify({
    bars: {
      keys: barNodes.map((node) => node.attrs["data-key"] || (node.attrs["data-rest"] === "" ? "rest" : "?")),
      rest: barNodes.filter((node) => node.attrs["data-rest"] === "").map((node) => [Boolean(node.listeners.click), node.attrs.role || null]),
      parts: barNodes[0].children.filter((child) => has(child, "use-part")).map((child) => child.attrs["data-part"]),
      key: bars.filter((node) => has(node, "use-parts")).length,
      pressed: [...pressed(bars, "chart"), ...pressed(bars, "unit")],
      order: bars.filter((node) => has(node, "use-chart") || node.attrs["data-usage-table"] !== undefined || node.attrs["data-usage-fold"] !== undefined).map((node) => (has(node, "use-chart") ? "chart" : node.tag)),
      inline: bars.filter((node) => node.attrs.style !== undefined).length,
    },
    drill, banded, stepped,
    fold: {tag: fold.tag, open: fold.attrs.open !== undefined, summary: textOf(fold.children[0])},
    money: money.slice(0, 2).concat(money.slice(-1)),
    pie: {
      slices: pie.filter((node) => has(node, "use-slice")).map((node) => [node.attrs["data-key"] || "rest", node.attrs["data-share"], Boolean(node.listeners.click)]).slice(-2),
      count: pie.filter((node) => has(node, "use-slice")).length,
      key: pie.filter((node) => node.tag === "li").map((node) => textOf(node)).slice(-1),
      labels: pie.filter((node) => has(node, "use-share")).length,
    },
    timeline: {
      bands: bands.length, chips: timeline.filter((node) => has(node, "legend-chip")).map((node) => [node.attrs["data-chip"], node.attrs["data-path"]]).slice(0, 1),
      axis: timeline.filter((node) => has(node, "res-chart")).map((node) => node.attrs["data-chart"]),
      rest: bands.filter((node) => node.attrs["data-rest"] === "").length,
      hidden: hidden.filter((node) => has(node, "use-band")).length,
      hiddenChips: hidden.filter((node) => has(node, "legend-chip")).length,
      steps: steps.map((node) => node.attrs["data-key"]), hourChips: hourly.filter((node) => has(node, "legend-chip")).length,
    },
    table: {charts: table.filter((node) => has(node, "use-chart")).length, pressed: pressed(table, "chart")},
    byAgent,
    saved,
    mail: [data, {...data, mail_turns: []}].map((served) => textOf(api.usageContent(served, 800).find((node) => node.attrs["data-mail-turns"] !== undefined))),
  }));
})();
""".replace("@FIXTURE@", FIXTURE)
SHRINKS = re.compile(r"flex:\s*\d+\s+[1-9]")


def shrinking(css: str, selectors: tuple[str, ...]) -> list[str]:
    """Returns:
        Each of selectors whose own rule in css lets the box shrink: a flex
        shrink factor above 0, or min-height 0 beside the flex shorthand.
    """
    found = []
    for selector in selectors:
        rule = re.search(rf"(?m)^{re.escape(selector)} \{{([^}}]*)\}}", css)
        body = rule.group(1) if rule else ""
        if not rule or SHRINKS.search(body) or "min-height: 0" in body:
            found.append(selector)
    return found


@unittest.skipUnless(shutil.which("node"), "no node")
class TestUsageChartModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(MODULE), str(T)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_the_top_ten_keep_a_place_of_their_own_and_one_rest_sums_the_others(self):
        found = self.found["tokens"]
        self.assertEqual([key for key, *_ in found["keys"]], [f"s{at}" for at in range(1, 11)] + [None])
        self.assertEqual(found["keys"][-1], [None, True, 600, 3])
        self.assertEqual(found["keys"][0], ["s1", False, 1300, 1])
        self.assertEqual(found["total"], 9100)
        self.assertEqual(found["first"], {"input": 650, "output": 325, "cache": 325})

    def test_dollars_rank_by_estimated_cost_and_an_unknown_price_counts_zero_in_an_unpriced_rest(self):
        found = self.found["dollars"]
        self.assertEqual(found["keys"][0], "s13")
        self.assertEqual(found["first"]["value"], 5)
        self.assertEqual(found["first"]["parts"], {"input": 5, "output": 0, "cache": 0})
        self.assertNotIn("s12", found["keys"])
        self.assertEqual((found["rest"]["rest"], found["rest"]["priced"], found["rest"]["count"]), (True, False, 3))

    def test_negative_control_without_surplus_rows_there_is_no_rest(self):
        self.assertFalse(self.found["unlimited"])
        self.assertEqual(self.found["few"], ["s1", "s2", "s3"])

    def test_pie_shares_sum_to_a_hundred_and_the_slices_cover_one_turn(self):
        found = self.found["pie"]
        self.assertEqual(found["shares"][:2], [14.3, 13.2])
        self.assertEqual(found["rest"], 6.6)
        self.assertAlmostEqual(found["sum"], 100, delta=0.6)
        self.assertEqual(found["from"], 0)
        self.assertAlmostEqual(found["to"], 1)
        self.assertEqual(self.found["silent"], [[0, 0, 0], [0, 0, 0]])

    def test_the_timeline_stacks_a_band_per_top_group_and_one_rest_over_every_step_of_the_period(self):
        found = self.found["timeline"]
        self.assertEqual((found["times"], found["bucket"], found["top"]), ([T, T + 3600, T + 7200], 3600, 200))
        self.assertEqual(found["bands"], [
            ["s1", False, [100, 200, 0], [0, 0, 0], [100, 200, 0], 300],
            ["s2", False, [50, 0, 0], [100, 200, 0], [150, 200, 0], 50],
            [None, True, [0, 0, 50], [150, 200, 0], [150, 200, 50], 50],
        ])

    def test_a_hidden_band_leaves_the_stack_and_dollars_count_an_unknown_price_as_zero(self):
        self.assertEqual(self.found["hidden"], [["s2", False, [50, 0, 0], [0, 0, 0], [50, 0, 0], 50], [None, True, [0, 0, 50], [50, 0, 0], [50, 0, 50], 50]])
        money = {band[0]: band[2] for band in self.found["money"]}
        self.assertEqual(money["s1"], [0.1, 0.2, 0])
        self.assertEqual(money["s2"], [0, 0, 0])
        self.assertAlmostEqual(money[None][2], 0.05)

    def test_negative_control_a_rest_without_tokens_draws_no_band_and_hour_groups_draw_one(self):
        self.assertEqual(self.found["covered"], ["s1", "s2", "s11", "zzz"])
        self.assertEqual(self.found["hourly"], [[None, False, [100, 50, 0], [0, 0, 0], [100, 50, 0], 150]])

    def test_values_read_as_compact_tokens_or_dollars(self):
        self.assertEqual(self.found["formats"], ["1.5k", "$0.50", "$0.0042", "$0.00"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestUsageChartPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PAGE_PROBE, str(MODULE), str(T)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_bars_sit_between_the_switches_and_the_table_ten_groups_and_a_rest_stacked_by_part(self):
        found = self.found["bars"]
        self.assertEqual(found["keys"], [f"s{at}" for at in range(1, 11)] + ["rest"])
        self.assertEqual(found["rest"], [[False, None]])
        self.assertEqual(found["parts"], ["input", "output", "cache"])
        self.assertEqual(found["key"], 1)
        self.assertEqual(found["pressed"], [["table", "false"], ["bars", "true"], ["pie", "false"], ["timeline", "false"], ["tokens", "true"], ["dollars", "false"]])
        self.assertEqual(found["order"], ["chart", "table", "details"])
        self.assertEqual(found["inline"], 0)

    def test_a_click_on_a_bar_a_band_or_a_step_drills_in_like_the_matching_table_row(self):
        self.assertIn("skill=s1", self.found["drill"])
        self.assertIn("skill=s1", self.found["banded"])
        self.assertEqual(self.found["stepped"], {"since": T + 3600, "until": T + 7200})

    def test_the_dollar_switch_shows_estimated_dollars_and_marks_an_unpriced_rest(self):
        self.assertEqual(self.found["money"], [["s13", "$5.00"], ["s11", "$0.01"], ["rest", "$0.0030*"]])

    def test_the_pie_labels_every_slice_with_its_share_and_the_rest_does_not_drill(self):
        found = self.found["pie"]
        self.assertEqual(found["count"], 11)
        self.assertEqual(found["slices"], [["s10", "4.4", True], ["rest", "6.6", False]])
        self.assertEqual(found["key"], ["rest (3)6.6 %"])
        self.assertGreater(found["labels"], 0)

    def test_the_timeline_draws_on_the_resources_axis_with_series_chips_that_hide_a_band(self):
        found = self.found["timeline"]
        self.assertEqual((found["bands"], found["rest"], found["axis"]), (11, 1, ["timeline"]))
        self.assertEqual(found["chips"], [["usage:skill:key:s1", "resources.hidden"]])
        self.assertEqual((found["hidden"], found["hiddenChips"]), (10, 11))
        self.assertEqual((found["steps"], found["hourChips"]), ([str(T), str(T + 3600)], 0))

    def test_the_agent_grouping_draws_the_same_ten_groups_and_rest_in_every_chart_type(self):
        self.assertEqual(self.found["byAgent"], {"bars": [11, "agent-s1", 1], "pie": [11, "agent-s1", 1], "timeline": [11, "agent-s1", 1]})

    def test_context_per_turn_starts_folded(self):
        self.assertEqual(self.found["fold"], {"tag": "details", "open": False, "summary": "Context per turn"})

    def test_the_turns_for_mail_alone_stand_below_the_table_by_day(self):
        self.assertEqual(self.found["mail"], ["Turns that only handled mail – 31 Dec 2026: 7 · 30 Dec 2026: 3", "No turn of this period only handled mail."])

    def test_table_only_draws_no_chart_and_both_picks_go_to_the_hub_settings(self):
        self.assertEqual(self.found["table"]["charts"], 0)
        self.assertEqual(self.found["table"]["pressed"][0], ["table", "true"])
        self.assertEqual(self.found["saved"], [{"chart": "pie", "unit": "tokens"}, {"chart": "pie", "unit": "dollars"}])


class TestUsageSettings(HubCase):
    def test_the_chart_and_the_unit_default_to_table_and_tokens_survive_a_reload_and_refuse_other_values(self):
        guard = self.guard(self.host)
        self.assertEqual(settings.SETTINGS["usage"], {"chart": "table", "unit": "tokens"})
        picked = {"chart": "timeline", "unit": "dollars"}
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "usage": picked}, guard)
        self.assertEqual((status, json.loads(body)["settings"]["usage"]), (200, picked), body)
        self.assertEqual(settings.Settings(self.state / "settings.json").get()["usage"], picked)
        older = {key: value for key, value in settings.SETTINGS.items() if key != "usage"}
        status, _, body = self.post_json("/api/settings", older, guard)
        self.assertEqual((status, json.loads(body)["settings"]["usage"]), (200, picked))
        for bad in ({"chart": "donut", "unit": "tokens"}, {"chart": "bars", "unit": "euro"}, {"chart": "bars"}, {**picked, "extra": 1}, "bars"):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "usage": bad}, guard)[0], 400)
        stored = self.state / "older-settings.json"
        stored.write_text(json.dumps(older), encoding="utf-8")
        self.assertEqual(settings.Settings(stored).get()["usage"], settings.SETTINGS["usage"])


class TestResourcesLayout(unittest.TestCase):
    PANELS = (".res-accounts", ".res-usage")

    def test_accounts_and_usage_never_shrink_below_their_content_and_the_page_scrolls_in_fit_mode(self):
        css = STYLE.read_text(encoding="utf-8")
        self.assertEqual(shrinking(css, self.PANELS), [])

    def test_negative_control_the_shrinking_rules_before_requirement_120_are_caught(self):
        before = ".res-accounts { flex: 0 1 auto; min-height: 0; overflow: visible; }\n.res-usage { flex: 0 1 auto; min-height: 0; overflow: visible; }\n"
        self.assertEqual(shrinking(before, self.PANELS), list(self.PANELS))
        self.assertEqual(shrinking(".res-accounts { flex: 0 0 auto; min-height: 0; }\n", (".res-accounts", ".res-usage")), [".res-accounts", ".res-usage"])


if __name__ == "__main__":
    unittest.main()
