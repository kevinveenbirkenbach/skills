from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
WHOLE = ("page-agentlife.js", "page-expiry.js", "queue/row.js", "page-stale.js", "page-stream.js")
PIECES = {
    "page-match.js": ("SHARED_CARD_KEYS", "MATCH_QUERY", "sharedShown", "shownCard"),
    "page-tasks.js": ("shownTasks",),
    "page-tasks-filter.js": ("TASK_QUERY", "QUEUE_QUERY"),
    "page-radiolog.js": ("drawLogPart",),
    "page-funnel.js": ("QUERY_READS", "keyUnion", "viewKeys", "sectionOfHash", "tileKeys", "keysHere", "unusedTokens"),
}
MATCH_KEYS = "TaskQuery.appliedQuery(taskView.q, SHARED_CARD_KEYS)"
ROW_PICK = " && agentPicked(keys.filter(Boolean));"
NODE_PICK = ' && (node.kind === "operator" || agentPicked([node.id]))'
PICKED = "const text = pickedQuery();"
UNUSED = "!used.has(item.start)"
GUARD = "    if (drawn === pickView.drawn) {\n      return;\n    }\n"
PROBE = r"""
const vm = require("vm");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const need = (name) => require(`${input.templates}/${name}`);
const GitHubInbox = need("github.js");
const TaskQuery = need("taskquery.js");
class El {
  constructor() {
    this.textContent = "";
    this.kids = [];
  }
  replaceChildren(...kids) {
    this.kids = kids;
  }
}
const NOW = 864000;
const context = {me: "Operator", viewer: "", now: 0, stale: () => false, running: () => false, waits: () => false, subagents: false};
const sandbox = {
  TaskQuery, GitHubInbox, Nav: need("nav.js"), AgentLife: need("agentlife.js"), Expiry: need("expiry.js"), RadioSet: need("radioset.js"), El, NOW, FROM: Object.keys(GitHubInbox.FROM), probeContext: context, out: {},
  HUMAN: "Operator", taskView: {q: ""}, taskQueryContext: () => context, stored: () => null, keep: () => null,
  state: {tasks: [], queue_jobs: [], radio: [], messages: [], inbox: [], now: NOW, graph: {nodes: []}},
  ui: {screen: "stream", preset: 0, offline: false, views: {agents: "orbit"}},
  stream: {key: null, events: [], entries: [], last: 0, sessions: {}, busy: false, again: false, dom: {count: new El(), list: new El(), box: {name: "all"}, footer: null, footing: ""}, error: "", tag: ""},
  STREAM_KEEP: 2000, STREAM_WAIT: 20, filter: {view: "all"}, drawRowBox: () => true, syncRows: () => null, repaintConsoles: () => null, live: () => false, nowSeconds: () => NOW, activeWaiting: () => false,
  emptyState: () => new El(), h: () => new El(), keepTyping: (_, fn) => fn(), keepScroll: (_, fn) => fn(),
  fadeSwap: (box, nodes) => box.replaceChildren(...nodes), queueJobShown: () => true, showState: () => "", GitHubMatch: {sourceShown: () => true},
  setAttr: () => null, setText: () => null, fillChip: () => null, document: {activeElement: null}, logLine: (row) => ({row}),
  patchList: (list, nodes) => {
    list.lines = nodes.filter((node) => node.row).length;
  },
  Panels: {lookup: (kind, id) => (kind === "panel" ? {origin: `#${id}`} : null)},
};
vm.runInNewContext(`${input.code}\neventRow = () => new El();\n${process.argv[1]}`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
SCENARIO = r"""
const ROW = {task: "probe/one", worker: "Probe", kind: "task", repo: "probe/repo", status: "running", title: "Probe task", roles: {}, open_work: [], ended: false};
const CARD = {id: "commit:probe", agent: "Probe", repo: "probe/repo", title: "Probe card", kind: "commit"};
const JOB = {id: "job-1", session: "s-probe", agent: "Probe", class: "gate"};
const ENTRY = {id: "radio:1", ts: 100, kind: "radio", waiting: false, text: "probe", session: "s-probe", agent: "Probe"};
const CALL = {ts: 100, from: "Probe", from_now: "Probe", source: "Probe", to: ["Operator"], to_now: ["Operator"], class: "call", text: "probe"};
const LOG = {tabs: {children: []}, chips: {children: []}, search: {value: ""}, list: {lines: 0}};
const session = (name) => ({id: `s-${name.toLowerCase()}`, kind: "session", label: name, names: [name], seen: NOW, subagent: false, parent: null});
state.graph = {nodes: [{id: "Operator", kind: "operator", label: "Operator", names: [], seen: NOW, subagent: false, parent: null}, session("Probe")]};
const VALUES = ["zz-probe", "true", "green", "operator", ">7d", ...FROM];
const probeOf = (key) => VALUES.map((value) => `${key}:${value}`).find((token) => !TaskQuery.tokens(token)[0].error && !TaskQuery.matches(TaskQuery.parse(token), ROW, probeContext)) || null;
const PROBES = TaskQuery.KEYS.map((key) => [key, probeOf(key)]);
const LIVE = PROBES.filter(([, token]) => token !== null);
const SHOWS = {
  task: () => {
    state.tasks = [ROW];
    return shownTasks().length === 1;
  },
  card: () => shownCard(CARD, new Set()),
  queue: () => {
    state.queue_jobs = [JOB];
    return shownQueueJobs().length === 1;
  },
  stream: () => {
    stream.entries = [ENTRY];
    drawStream();
    return stream.dom.count.textContent.startsWith("1 ");
  },
  radio: () => {
    state.radio = [CALL];
    drawLogPart(LOG, {...RadioSet.DEFAULTS.log, tab: "all"});
    return LOG.list.lines === 1;
  },
  agents: () => lifeNodes().some((node) => node.id === "s-probe"),
};
const SCREEN_RUNS = {tasks: "queue", match: "card", stream: "stream", radio: "radio", agents: "agents"};
const declaredViews = [...new Set(QUERY_READS.flatMap((read) => read.views()))];
const runOf = (section) => {
  if (!declaredViews.includes(section)) {
    return null;
  }
  return TASK_QUERY.views().includes(section) ? "task" : SCREEN_RUNS[section.split("/")[0]] || "none";
};
const under = (text, show) => {
  taskView.q = text;
  return show();
};
const hashes = Nav.TABS.flatMap(([tab]) => {
  const below = Nav.leaves(tab);
  return below.length ? below.map((leaf) => (tab === "stream" ? `#stream/${leaf}` : Nav.hashOf(tab, leaf))) : [`#${tab}`];
});
const sections = [...new Set([...hashes, ...Object.keys(Nav.PANES).map((pane) => Nav.hashOf(pane, null))].map(sectionOfHash))];
const keyed = (found) => (found === null ? [...TaskQuery.KEYS, ...TaskQuery.registered()] : [...found]).sort();
const raws = (text, keys) => unusedTokens(text, keys).map((item) => item.raw);
out.keys = [...TaskQuery.KEYS].sort();
out.unprobed = PROBES.filter(([, token]) => token === null).map(([key]) => key);
out.runs = Object.keys(SHOWS).sort();
out.stray = declaredViews.filter((section) => !sections.includes(section));
out.views = sections.map((section) => {
  const run = runOf(section);
  const shows = Object.hasOwn(SHOWS, run) ? SHOWS[run] : null;
  return {
    section,
    run,
    declared: keyed(viewKeys(section)),
    plain: shows ? under("", shows) : null,
    applies: shows ? LIVE.filter(([, token]) => !under(token, shows)).map(([key]) => key).sort() : null,
    reports: LIVE.filter(([, token]) => unusedTokens(token, viewKeys(section)).length > 0).map(([key]) => key).sort(),
  };
});
out.picks = Object.fromEntries(["queue", "stream", "radio", "agents"].map((run) => [run, {
  none: under("", SHOWS[run]),
  own: under("agent:Probe", SHOWS[run]),
  either: under("agent:zz-other,Probe", SHOWS[run]),
  other: under("agent:zz-other", SHOWS[run]),
}]));
out.picks.session = under("agent:Probe", () => {
  state.queue_jobs = [{...JOB, agent: ""}];
  return shownQueueJobs().length === 1;
});
out.picks.operator = under("agent:zz-other", () => lifeNodes().map((node) => node.id));
out.match = {kept: under("agent:Probe kind:queue", SHOWS.card), cut: under("agent:zz-probe kind:queue", SHOWS.card), unused: raws("agent:Probe kind:queue -agent:Other", viewKeys("match"))};
const STILL = {ask: {kind: "ask"}, choice: {kind: "decision"}, bind: {kind: "bind"}, cli: {kind: "command", blocked_kind: "terminal"}, claude: {kind: "decision", blocked_kind: "claude"}, input: {kind: "command", blocked_kind: "needs_you"}};
const SEEN = {...STILL, commit: {}, rule: {kind: "rule"}, row: {kind: "command"}, running: {kind: "command", blocked_kind: "running"}};
out.still = Object.keys(SEEN).filter((name) => under("agent:zz-other repo:zz-other", () => shownCard({...CARD, ...SEEN[name]}, new Set())));
out.shut = Object.keys(STILL).filter((name) => under("agent:zz-other", () => shownCard({...CARD, ...STILL[name]}, new Set(["ask", "bind", "command", "decision"]))));
const heard = {graph: state.graph, preset: ui.preset};
ui.preset = 86400;
state.graph = {nodes: heard.graph.nodes.map((node) => (node.kind === "session" ? {...node, seen: 0} : node))};
out.silent = Object.keys(SEEN).filter((name) => under("", () => shownCard({...CARD, ...SEEN[name]}, new Set())));
state.graph = heard.graph;
ui.preset = heard.preset;
out.or = {shown: under("agent:Probe OR repo:zz-probe", SHOWS.card), unused: raws("agent:Probe OR repo:zz-probe", viewKeys("match")), whole: raws("agent:Probe OR repo:zz-probe", viewKeys("tasks/list"))};
out.home = {
  list: raws("agent:Probe kind:queue", keysHere("home", ["panel:tasks/list"])),
  match: raws("agent:Probe kind:queue", keysHere("home", ["panel:tasks/match"])),
  queue: raws("agent:Probe kind:queue", keysHere("home", ["panel:tasks/queue"])),
  bare: raws("agent:Probe kind:queue", keysHere("home", [])),
};
const PAIR = ["Alpha", "Beta"];
state.graph = {nodes: [...state.graph.nodes, ...PAIR.map(session)]};
const COUNTS = {
  tasks: () => {
    state.tasks = PAIR.map((name) => ({...ROW, task: `pair/${name}`, worker: name}));
    return shownTasks().length;
  },
  match: () => PAIR.filter((name) => shownCard({...CARD, id: `commit:${name}`, agent: name}, new Set())).length,
  queue: () => {
    state.queue_jobs = PAIR.map((name) => ({...JOB, id: `job-${name}`, session: session(name).id, agent: name}));
    return shownQueueJobs().length;
  },
  stream: () => {
    stream.entries = PAIR.map((name) => ({...ENTRY, id: `radio:${name}`, session: session(name).id, agent: name}));
    drawStream();
    return Number.parseInt(stream.dom.count.textContent, 10);
  },
  radio: () => {
    state.radio = PAIR.map((name) => ({...CALL, from: name, source: name}));
    drawLogPart(LOG, {...RadioSet.DEFAULTS.log, tab: "all"});
    return LOG.list.lines;
  },
  agents: () => lifeNodes().filter((node) => PAIR.includes(node.label)).length,
};
const QUERIES = ["", "agent:Alpha", "agent:Alpha,Beta", "agent:Alpha agent:Beta"];
out.grammar = Object.fromEntries(Object.entries(COUNTS).map(([view, count]) => [view, Object.fromEntries(QUERIES.map((text) => [text, under(text, count)]))]));
"""
REDRAW_PROBE = r"""
const vm = require("vm");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const need = (name) => require(`${input.templates}/${name}`);
const sandbox = {
  TaskQuery: need("taskquery.js"), AgentLife: need("agentlife.js"), HUMAN: "Operator", SHARED_FILTER: "filter.query", stored: () => null, keep: () => null, out: {},
  taskView: {q: "kind:queue"}, state: {graph: {nodes: []}, now: 864000}, ui: {preset: 0, views: {agents: "orbit"}},
  listeners: [], draws: {stage: 0, stream: 0, queue: 0, log: 0},
};
sandbox.ViewStore = {on: (path, run) => sandbox.listeners.push([path, run])};
sandbox.stage = () => {
  sandbox.draws.stage += 1;
};
sandbox.drawStream = () => {
  sandbox.draws.stream += 1;
};
sandbox.drawQueueJobs = () => {
  sandbox.draws.queue += 1;
};
sandbox.drawLog = () => {
  sandbox.draws.log += 1;
};
vm.runInNewContext(`${input.code}\n${process.argv[1]}`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
REDRAW_STEPS = r"""
pickBoot();
const fire = (text) => {
  taskView.q = text;
  listeners.forEach(([, run]) => run(text));
  return draws.stream;
};
out.paths = listeners.map(([path]) => path);
out.steps = ["kind:queue", "agent:A kind:queue", "agent:A kind:task", "agent:A kind:task", "agent:A agent:B kind:task", "agent:A,B", "agent:A,B status:open", ""].map(fire);
out.draws = draws;
"""


def piece(source: str, name: str) -> str:
    """Args:
        source: a page template.
        name: a top-level function or const of it.

    Returns:
        Its definition, a const turned into a var so the probe can share it.
    """
    found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"{name} not found")
    return found.group(0).replace(f"const {name} = ", f"var {name} = ")


def sources(changes: tuple[tuple[str, str, str], ...]) -> dict[str, str]:
    """Args:
        changes: (template, old, new) replacements, one each, for the negative controls.

    Returns:
        Template name to its text with the changes applied.
    """
    found = {name: (TEMPLATES / name).read_text(encoding="utf-8") for name in (*WHOLE, *PIECES)}
    for name, old, new in changes:
        if old not in found[name]:
            raise AssertionError(f"{name} lost {old!r}")
        found[name] = found[name].replace(old, new, 1)
    return found


def run_node(probe: str, steps: str, code: str) -> dict:
    """Args:
        probe: the node script that builds the sandbox.
        steps: the script run inside it.
        code: the template code loaded before the steps.

    Returns:
        The out object the steps filled.
    """
    done = subprocess.run(["node", "-e", probe, steps], input=json.dumps({"templates": str(TEMPLATES), "code": code}), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def probed(changes: tuple[tuple[str, str, str], ...] = ()) -> dict:
    """Args:
        changes: (template, old, new) replacements, one each, for the negative controls.

    Returns:
        What SCENARIO found: per view of the navigation the keys it declares, applies with its real code and reports,
        the agent: cuts, Match, a top-level OR, Home tiles and the rows each view keeps per agent: grammar.
    """
    found = sources(changes)
    code = "\n".join([*(found[name] for name in WHOLE), *(piece(found[name], one) for name, names in PIECES.items() for one in names)])
    return run_node(PROBE, SCENARIO, code)


def redraws(changes: tuple[tuple[str, str, str], ...] = ()) -> dict:
    """Args:
        changes: (template, old, new) replacements, one each, for the negative controls.

    Returns:
        What REDRAW_STEPS found: the paths redrawPicked() listens on, the Stream redraws after each shared filter
        change and every redraw counted.
    """
    return run_node(REDRAW_PROBE, REDRAW_STEPS, sources(changes)["page-agentlife.js"])


def drift(views: list[dict]) -> dict[str, dict[str, list[str]]]:
    """Args:
        views: the views SCENARIO measured.

    Returns:
        Per view run with its real code whose applied keys differ from the declared ones: the keys it applies without
        declaring them (extra) and those it declares without applying them (missing).
    """
    return {
        view["section"]: {"extra": sorted(set(view["applies"]) - set(view["declared"])), "missing": sorted(set(view["declared"]) - set(view["applies"]))}
        for view in views
        if view["applies"] is not None and view["applies"] != view["declared"]
    }


def misreported(views: list[dict], keys: list[str]) -> list[str]:
    """Args:
        views: the views SCENARIO measured.
        keys: every key of the shared filter.

    Returns:
        The views that do not report exactly the keys they do not declare as not used here.
    """
    return [view["section"] for view in views if view["reports"] != sorted(set(keys) - set(view["declared"]))]


GRAMMAR = {"": 2, "agent:Alpha": 1, "agent:Alpha,Beta": 2, "agent:Alpha agent:Beta": 0}


class TestViewKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_every_key_of_the_shared_filter_gets_a_probe_its_row_does_not_hold(self):
        self.assertEqual(self.data["unprobed"], [])

    def test_every_declared_view_is_a_view_of_the_navigation(self):
        self.assertEqual(self.data["stray"], [])

    def test_every_run_shows_its_probe_item_under_an_empty_filter(self):
        self.assertEqual([view["section"] for view in self.data["views"] if view["applies"] is not None and not view["plain"]], [])

    def test_every_reader_runs_on_a_view_of_the_navigation(self):
        self.assertEqual(sorted({view["run"] for view in self.data["views"] if view["applies"] is not None}), self.data["runs"])

    def test_every_view_declaring_a_key_is_measured_with_its_real_code(self):
        self.assertEqual([view["section"] for view in self.data["views"] if view["declared"] and view["applies"] is None], [])

    def test_every_measured_view_applies_exactly_the_keys_its_reader_declares(self):
        self.assertEqual(drift(self.data["views"]), {})

    def test_every_view_reports_each_key_it_does_not_declare_and_no_other(self):
        self.assertEqual(misreported(self.data["views"], self.data["keys"]), [])

    def test_agent_cuts_the_queue_the_stream_the_radio_log_and_the_agents_charts(self):
        for run in ("queue", "stream", "radio", "agents"):
            with self.subTest(run=run):
                self.assertEqual(self.data["picks"][run], {"none": True, "own": True, "either": True, "other": False})

    def test_agent_finds_a_queue_job_by_its_session_through_the_graph(self):
        self.assertTrue(self.data["picks"]["session"])

    def test_the_agents_charts_keep_the_operator_in_the_middle(self):
        self.assertEqual(self.data["picks"]["operator"], ["Operator"])

    def test_a_repeated_agent_key_is_and_and_a_comma_or_on_every_view(self):
        for view, counts in self.data["grammar"].items():
            with self.subTest(view=view):
                self.assertEqual(counts, GRAMMAR)

    def test_match_applies_agent_and_leaves_kind_and_a_negated_agent_unused(self):
        self.assertEqual(self.data["match"], {"kept": True, "cut": False, "unused": ["kind:queue", "-agent:Other"]})

    def test_the_agent_filter_hides_no_card_that_stands_still_until_the_operator_acts_but_the_show_filter_does(self):
        self.assertEqual(self.data["still"], ["ask", "choice", "bind", "cli", "claude", "input"])
        self.assertEqual(self.data["silent"], [*self.data["still"], "commit", "rule", "row", "running"])
        self.assertEqual(self.data["shut"], [])

    def test_a_top_level_or_on_a_keyed_page_is_reported_unused(self):
        self.assertEqual(self.data["or"], {"shown": False, "unused": ["OR"], "whole": []})

    def test_a_home_tile_brings_the_keys_of_the_page_it_shows(self):
        self.assertEqual(self.data["home"], {"list": [], "match": ["kind:queue"], "queue": [], "bare": ["agent:Probe", "kind:queue"]})

    def test_negative_control_match_reading_the_whole_query_applies_keys_it_does_not_declare(self):
        found = probed((("page-match.js", f"const text = {MATCH_KEYS};", "const text = taskView.q;"),))
        self.assertFalse(found["match"]["kept"])
        self.assertLessEqual({"kind", "title"}, set(drift(found["views"])["match"]["extra"]))

    def test_negative_control_match_reading_an_undeclared_key_shows_as_drift(self):
        found = probed((("page-match.js", MATCH_KEYS, 'TaskQuery.appliedQuery(taskView.q, [...SHARED_CARD_KEYS, "title"])'),))
        self.assertEqual(drift(found["views"]), {"match": {"extra": ["title"], "missing": []}})

    def test_negative_control_the_row_filter_without_the_agent_pick_shows_as_drift(self):
        found = probed((("page-agentlife.js", ROW_PICK, ";"),))
        self.assertEqual(drift(found["views"]), {section: {"extra": [], "missing": ["agent"]} for section in ("radio", "stream", "tasks/queue")})
        self.assertTrue(found["picks"]["queue"]["other"])

    def test_negative_control_the_chart_nodes_without_the_agent_pick_show_as_drift(self):
        found = probed((("page-agentlife.js", NODE_PICK, ""),))
        self.assertEqual(drift(found["views"]), {f"agents/{view}": {"extra": [], "missing": ["agent"]} for view in ("chord", "orbit", "swimlane")})

    def test_negative_control_agent_values_merged_into_one_token_make_a_repeated_key_or(self):
        found = probed((("page-agentlife.js", PICKED, "const text = TaskQuery.withValues(\"\", PICK_KEY, TaskQuery.valuesOf(taskView.q, PICK_KEY));"),))
        self.assertEqual(found["grammar"]["tasks"]["agent:Alpha agent:Beta"], 0)
        self.assertEqual({view: counts["agent:Alpha agent:Beta"] for view, counts in found["grammar"].items() if view not in ("tasks", "match")}, {"queue": 2, "stream": 2, "radio": 2, "agents": 2})

    def test_negative_control_a_top_level_or_left_out_of_the_report_goes_unseen(self):
        found = probed((("page-funnel.js", UNUSED, f'item.kind !== "or" && {UNUSED}'),))
        self.assertEqual(found["or"]["unused"], [])

    def test_negative_control_a_page_reporting_its_applied_keys_instead_is_misreported(self):
        found = probed((("page-funnel.js", UNUSED, "used.has(item.start)"),))
        self.assertIn("match", misreported(found["views"], found["keys"]))


class TestPickedRedraw(unittest.TestCase):
    def test_the_agent_views_redraw_only_when_the_agent_tokens_change(self):
        found = redraws()
        self.assertEqual(found["paths"], ["filter.query"])
        self.assertEqual(found["steps"], [0, 1, 1, 1, 2, 3, 3, 4])
        self.assertEqual(found["draws"], {"stage": 4, "stream": 4, "queue": 4, "log": 4})

    def test_negative_control_without_the_guard_another_key_redraws_too(self):
        found = redraws((("page-agentlife.js", GUARD, ""),))
        self.assertEqual(found["steps"], [1, 2, 3, 4, 5, 6, 7, 8])


if __name__ == "__main__":
    unittest.main()
