from __future__ import annotations

import hashlib
import importlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, hostkey
from kvb_orchestrator import bundles
from kvb_orchestrator.hub import environment
from test_hub_sso import SUBJECT, SsoCase, Tab
from test_page_scope import expanded

TEMPLATES = HUB / "templates"
INCLUDE = re.compile(r'\{% include "([^"]+)" %\}')
JINJA = re.compile(r'\{% include "[^"]+" %\}|\{#.*?#\}', re.DOTALL)
LINK = re.compile(r"<link\b[^>]*>")
SCRIPT = re.compile(r"<script\b([^>]*)>")
TAG_NONCE = re.compile(r'\bnonce="([^"]+)"')
STATIC = re.compile(r'(?:href|src)="/static/(app\.[0-9a-f]{12}\.(css|js))"')
ISLAND = re.compile(r'<script nonce="[^"]+" id="([a-z-]+)" type="application/json">(.*?)</script>', re.DOTALL)
CSP_NONCE = re.compile(r"script-src 'nonce-([^']+)'")
ISLANDS_JS = TEMPLATES / "islands.js"
ISLANDS_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [source, scenario] = process.argv.slice(1);
const islands = {state: {textContent: scenario === "embedded" ? '{"badges": {}}' : "null"}, view: {textContent: scenario === "embedded" ? "{}" : "null"}, "cloud-agents": {textContent: scenario === "embedded" ? "{}" : "null"}};
const fetched = [];
const assigned = [];
const context = {
  document: {getElementById: (id) => islands[id]},
  window: {location: {assign: (url) => assigned.push(url)}},
  fetch: async (url, options) => {
    fetched.push([url, options.cache]);
    const status = scenario === "signed-out" ? 401 : 200;
    return {status, ok: status === 200, text: async () => JSON.stringify({route: url})};
  },
};
vm.createContext(context);
vm.runInContext(`${fs.readFileSync(source, "utf8")}\\nglobalThis.Islands = Islands;`, context);
const settled = context.Islands.ready().then(() => "ready", (error) => `failed: ${error.message}`);
const waited = new Promise((resolve) => setTimeout(() => resolve("pending"), 200));
Promise.race([settled, waited]).then((outcome) => {
  console.log(JSON.stringify({outcome, fetched, assigned, state: islands.state.textContent, view: islands.view.textContent, cloud: islands["cloud-agents"].textContent}));
});
"""
host_client = importlib.import_module("connections")
CODE = "code-1234567890"
HOSTILE_STATE = 'st"><script>alert(1)</script>'
CALLBACK_PATH = "/api/connect/openproject/callback"
CODE_PATH = "/api/connect/openproject/code"
GIBBERLINK_RUN = """
const fs = require("fs");
const vm = require("vm");
const seen = {network: [], refused: [], listeners: 0, answers: []};
const fake = {
  ProtocolId: {GGWAVE_PROTOCOL_AUDIBLE_FAST: 1},
  getDefaultParameters: () => ({sampleRateOut: 48000}),
  init: () => 1,
  encode: () => new Int8Array(new Float32Array([0.25, -0.25]).buffer),
  free: () => null,
};
const parent = {postMessage: (data) => seen.answers.push({id: data.id, error: data.error || null, parts: data.samples ? data.samples.length : 0})};
const context = {
  parent,
  fetch: (url) => {
    seen.network.push(String(url));
    return Promise.resolve({ok: true});
  },
  addEventListener: (type, listener) => {
    seen.listeners += 1;
    context.heard = listener;
  },
  ggwave_factory: () => context.fetch("ggwave.wasm").then(() => fake, (error) => {
    seen.refused.push(error.name);
    return fake;
  }),
};
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
const asked = [
  {source: parent, data: {id: 1, protocol: "AUDIBLE_FAST", frames: ["a", "b"]}},
  {source: {}, data: {id: 2, protocol: "AUDIBLE_FAST", frames: ["c"]}},
  {source: parent, data: {id: 3, protocol: "NOPE", frames: ["d"]}},
];
asked.forEach((event) => context.heard(event));
const deadline = Date.now() + 10000;
const report = () => (seen.answers.length >= asked.filter((event) => event.source === parent).length || Date.now() > deadline ? console.log(JSON.stringify(seen)) : setImmediate(report));
report();
"""
CALLBACK_RUN = """
const fs = require("fs");
const vm = require("vm");
const [bundle, dataset, search, pathname, pin] = process.argv.slice(1);
const message = {textContent: ""};
const seen = {steps: [], posted: []};
const context = {
  document: {body: {dataset: JSON.parse(dataset)}, getElementById: (id) => (id === "callback-message" ? message : null)},
  window: {location: {search, pathname}, history: {replaceState: (state, title, url) => seen.steps.push(["replace", url])}},
  localStorage: {getItem: () => pin || null, setItem: () => null},
  fetch: async (route, init) => {
    seen.steps.push(["post", route]);
    seen.posted.push(JSON.parse(init.body));
    return {ok: true, status: 200, text: async () => JSON.stringify({message: "queued by the hub"})};
  },
  crypto: globalThis.crypto, TextEncoder, URLSearchParams, atob, btoa,
};
vm.createContext(context);
(async () => {
  await vm.runInContext(fs.readFileSync(bundle, "utf8"), context);
  console.log(JSON.stringify({message: message.textContent, ...seen}));
})();
"""


class PageScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts, self.body, self.inside = [], {}, None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.inside = [dict(attrs), ""]
            self.scripts.append(self.inside)
        elif tag == "body":
            self.body = dict(attrs)

    def handle_data(self, data):
        if self.inside is not None:
            self.inside[1] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.inside = None


def scripts_and_body(html: str) -> tuple[list[list], dict]:
    """Returns:
        Every script element of the page as [attributes, inline text] in
        document order, and the attributes of its body, as a browser parses
        them.
    """
    parsed = PageScripts()
    parsed.feed(html)
    return parsed.scripts, parsed.body


def nonced_sources(case: unittest.TestCase, html: str, csp: str) -> list[str]:
    """Returns:
        The src of every script element of the page in document order, after
        asserting that each loads a file under the CSP's script nonce, none
        runs inline code and the CSP allows no inline script.
    """
    nonce = CSP_NONCE.search(csp).group(1)
    case.assertNotIn("'unsafe-inline'", csp)
    scripts, _ = scripts_and_body(html)
    for attrs, inline in scripts:
        case.assertEqual((attrs.get("nonce"), bool(attrs.get("src")), inline.strip()), (nonce, True, ""), attrs)
    return [attrs["src"] for attrs, _ in scripts]


def csp_directives(csp: str) -> dict[str, set[str]]:
    """Returns:
        Every directive of the policy by its lower-cased name, with the set of
        its source tokens.
    """
    named = [part.split() for part in csp.split(";") if part.strip()]
    return {words[0].lower(): set(words[1:]) for words in named}


def node_on(probe: str, body: bytes, *args: str) -> dict:
    """Args:
        probe: a node script reading the bundle file as its first argument.
        body: the bundle as the hub serves it.
        args: the probe's further arguments.

    Returns:
        What the probe printed, parsed.
    """
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / "bundle.js"
        bundle.write_bytes(body)
        done = subprocess.run(["node", "-e", probe, str(bundle), *args], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def parts(templates: Path, source: str) -> list[str]:
    return INCLUDE.findall(expanded(templates, source))


def outside_parts(templates: Path, source: str) -> str:
    """Returns:
        The text of the bundle's source template, its nested templates
        expanded, outside its include tags and Jinja comments, whitespace
        removed: the wrapper it adds around the parts.
    """
    return re.sub(r"\s", "", JINJA.sub("", expanded(templates, source)))


def islands(scenario: str) -> dict:
    done = subprocess.run(["node", "-e", ISLANDS_PROBE, str(ISLANDS_JS), scenario], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestBuilder(unittest.TestCase):
    def setUp(self):
        self.built = bundles.built(environment(TEMPLATES))

    def test_each_bundle_holds_every_part_of_its_source_in_include_order_and_nothing_but_its_wrapper(self):
        for field, source in bundles.SOURCES.items():
            with self.subTest(bundle=field):
                body = getattr(self.built, field).body.decode("utf-8")
                names = parts(TEMPLATES, source)
                self.assertGreater(len(names), 1)
                rest, at = [], 0
                for name in names:
                    text = (TEMPLATES / name).read_text(encoding="utf-8").strip()
                    found = body.index(text, at)
                    rest.append(body[at:found])
                    at = found + len(text)
                rest.append(body[at:])
                self.assertEqual(re.sub(r"\s", "", "".join(rest)), outside_parts(TEMPLATES, source))

    def test_the_name_carries_the_first_12_hex_digits_of_the_bodys_sha256(self):
        served = {"css": "app.{}.css", "js": "app.{}.js", "gibberlink": "gibberlink.{}.js", "callback": "callback.{}.js"}
        for field, name in served.items():
            with self.subTest(bundle=field):
                bundle = getattr(self.built, field)
                self.assertEqual(bundle.name, name.format(hashlib.sha256(bundle.body).hexdigest()[:12]))
                self.assertIs(self.built.named(bundle.name), bundle)
        self.assertIsNone(self.built.named(f"app.{'0' * 12}.js"))
        self.assertIsNone(self.built.named(f"callback.{'0' * 12}.js"))

    def test_negative_control_a_page_bundle_without_its_start_part_changes_that_bundle_alone(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(TEMPLATES, copy, dirs_exist_ok=True)
            source = copy / bundles.SOURCES["gibberlink"]
            source.write_text(source.read_text(encoding="utf-8").replace('{% include "gibberlink-start.js" %}', "", 1), encoding="utf-8")
            dropped = bundles.built(environment(copy))
        self.assertNotEqual(dropped.gibberlink.name, self.built.gibberlink.name)
        self.assertNotIn((TEMPLATES / "gibberlink-start.js").read_text(encoding="utf-8").strip(), dropped.gibberlink.body.decode("utf-8"))
        self.assertEqual((dropped.css, dropped.js, dropped.callback), (self.built.css, self.built.js, self.built.callback))

    def test_negative_control_a_part_missing_from_the_order_or_a_changed_part_changes_its_bundle_and_name(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(TEMPLATES, copy, dirs_exist_ok=True)
            source = copy / bundles.SOURCES["js"]
            source.write_text(source.read_text(encoding="utf-8").replace('{% include "page-mic.js" %}\n', "", 1), encoding="utf-8")
            dropped = bundles.built(environment(copy))
            self.assertNotEqual(dropped.js.name, self.built.js.name)
            self.assertNotIn((TEMPLATES / "page-mic.js").read_text(encoding="utf-8").strip(), dropped.js.body.decode("utf-8"))
            self.assertEqual(dropped.css, self.built.css)
            style = copy / "style-ui.css"
            style.write_text(style.read_text(encoding="utf-8") + ".probe-238 { color: red; }\n", encoding="utf-8")
            changed = bundles.built(environment(copy))
            self.assertNotEqual(changed.css.name, self.built.css.name)
            self.assertEqual(changed.js, dropped.js)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestIslands(unittest.TestCase):
    def test_embedded_islands_are_kept_and_nothing_is_fetched(self):
        seen = islands("embedded")
        self.assertEqual((seen["outcome"], seen["fetched"], seen["state"]), ("ready", [], '{"badges": {}}'))

    def test_null_islands_are_filled_through_the_api_without_a_cache(self):
        seen = islands("signed-in")
        self.assertEqual(seen["outcome"], "ready")
        self.assertEqual(sorted(seen["fetched"]), [["/api/cloud-agents", "no-store"], ["/api/state", "no-store"], ["/api/view", "no-store"]])
        self.assertEqual([json.loads(seen[island]) for island in ("state", "view", "cloud")], [{"route": "/api/state"}, {"route": "/api/view"}, {"route": "/api/cloud-agents"}])

    def test_negative_control_a_tab_without_a_session_goes_to_the_sign_in_and_the_page_never_starts(self):
        seen = islands("signed-out")
        self.assertEqual(seen["outcome"], "pending")
        self.assertEqual(set(seen["assigned"]), {"/api/sso/login"})
        self.assertEqual((seen["state"], seen["view"], seen["cloud"]), ("null", "null", "null"))


def page_parts(case: unittest.TestCase, html: str, csp: str) -> dict:
    """Returns:
        {"nonce", "names", "islands"}: the CSP's nonce, the static file names
        the page's tags load by suffix, and its data islands; asserts the
        page carries one stylesheet link and one script src, both under the
        nonce, no style element and no other executable script.
    """
    nonce = CSP_NONCE.search(csp).group(1)
    links = LINK.findall(html)
    sources = [attrs for attrs in SCRIPT.findall(html) if " src=" in attrs]
    case.assertEqual(len(links), 1, links)
    case.assertEqual(len(sources), 1, sources)
    case.assertNotIn("<style", html)
    for tag in (links[0], sources[0]):
        case.assertEqual(TAG_NONCE.findall(tag), [nonce])
    for attrs in SCRIPT.findall(html):
        case.assertTrue(" src=" in attrs or 'type="application/json"' in attrs, attrs)
    names = {suffix: name for name, suffix in STATIC.findall(links[0] + sources[0])}
    case.assertEqual(sorted(names), ["css", "js"])
    return {"nonce": nonce, "names": names, "islands": dict(ISLAND.findall(html))}


class TestServedPage(HubCase):
    def page(self) -> dict:
        status, headers, body = self.get("/")
        self.assertEqual(status, 200, body)
        return {**page_parts(self, body.decode("utf-8"), headers["content-security-policy"]), "csp": headers["content-security-policy"]}

    def test_the_page_loads_both_bundles_under_its_nonce_and_keeps_its_data_islands_inline(self):
        seen = self.page()
        self.assertEqual(sorted(seen["islands"]), ["cloud-agents", "emoji-bases", "git-grants", "state", "view"])
        self.assertIn("badges", json.loads(seen["islands"]["state"]))
        self.assertIsInstance(json.loads(seen["islands"]["view"]), dict)
        built = bundles.built(environment(TEMPLATES))
        self.assertEqual(seen["names"], {"css": built.css.name, "js": built.js.name})

    def test_the_csp_allows_scripts_and_styles_by_the_nonce_alone(self):
        seen = self.page()
        directives = dict(part.strip().split(" ", 1) for part in seen["csp"].split(";"))
        for name in ("script-src", "style-src"):
            with self.subTest(directive=name):
                self.assertEqual(directives[name], f"'nonce-{seen['nonce']}'")

    def test_each_bundle_answers_its_body_immutable_and_nosniff(self):
        for suffix, name in self.page()["names"].items():
            with self.subTest(suffix=suffix):
                status, headers, body = self.get(f"/static/{name}")
                self.assertEqual(status, 200, body)
                self.assertEqual(headers["content-type"], bundles.TYPES[suffix])
                self.assertEqual(headers["cache-control"], "public, max-age=31536000, immutable")
                self.assertEqual(headers["x-content-type-options"], "nosniff")
                self.assertEqual(f"app.{hashlib.sha256(body).hexdigest()[:12]}.{suffix}", name)

    def test_negative_control_a_wrong_sha_or_another_name_under_static_is_404(self):
        names = self.page()["names"]
        flipped = names["js"].replace(names["js"][4], "0" if names["js"][4] != "0" else "1", 1)
        for path in (f"/static/{flipped}", "/static/app.js", "/static/app.js.j2", "/static/style-ui.css", "/static/index.html.j2", f"/static/{names['css']}/x", "/static/"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)


class TestSsoPage(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)

    def test_the_cookie_alone_loads_a_page_without_state_view_or_cloud_agents_and_the_tab_token_loads_them(self):
        tab = self.login()
        cookie_only = Tab(tab.cookie, "")
        status, headers, body = self.browse("GET", "/", cookie_only, {})
        self.assertEqual(status, 200, body)
        seen = page_parts(self, body.decode("utf-8"), headers["content-security-policy"])
        self.assertEqual([seen["islands"][island] for island in ("state", "view", "cloud-agents")], ["null"] * 3)
        self.assertIsInstance(json.loads(seen["islands"]["emoji-bases"]), list)
        for name in seen["names"].values():
            with self.subTest(name=name):
                self.assertEqual(self.browse("GET", f"/static/{name}", cookie_only, {})[0], 200)
        for route in ("/api/state", "/api/view", "/api/cloud-agents"):
            with self.subTest(route=route):
                self.assertEqual(self.read(route, cookie_only), 401)
                status, _, body = self.browse("GET", route, tab, {})
                self.assertEqual(status, 200, body)
                self.assertIsInstance(json.loads(body), dict)

    def test_the_encoder_and_callback_bundles_load_without_a_session_and_a_protected_route_does_not(self):
        built = bundles.built(environment(TEMPLATES))
        for bundle in (built.gibberlink, built.callback):
            with self.subTest(name=bundle.name):
                status, _, body = self.browse("GET", f"/static/{bundle.name}", None, {})
                self.assertEqual((status, body), (200, bundle.body))
        self.assertEqual(self.read("/api/state", None), 401)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestGibberlinkBundle(unittest.TestCase):
    def test_the_encoder_bundle_refuses_every_fetch_before_ggwave_starts_and_answers_its_parent_alone(self):
        seen = node_on(GIBBERLINK_RUN, bundles.built(environment(TEMPLATES)).gibberlink.body)
        self.assertEqual((seen["network"], seen["refused"], seen["listeners"]), ([], ["TypeError"], 1))
        answers = {answer["id"]: answer for answer in seen["answers"]}
        self.assertEqual(sorted(answers), [1, 3])
        self.assertEqual((answers[1]["error"], answers[1]["parts"]), (None, 2))
        self.assertIn("refused", answers[3]["error"])

    def test_negative_control_a_bundle_that_starts_ggwave_before_closing_the_network_lets_it_fetch(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(TEMPLATES, copy, dirs_exist_ok=True)
            start = copy / "gibberlink-start.js"
            start.write_text("".join(reversed(start.read_text(encoding="utf-8").splitlines(keepends=True))), encoding="utf-8")
            body = bundles.built(environment(copy)).gibberlink.body
        seen = node_on(GIBBERLINK_RUN, body)
        self.assertEqual((seen["network"], seen["refused"]), (["ggwave.wasm"], []))


class TestServedPageBundles(HubCase):
    def setUp(self):
        super().setUp()
        self.built = bundles.built(environment(TEMPLATES))

    def served(self, name: str) -> bytes:
        status, headers, body = self.get(f"/static/{name}")
        self.assertEqual(status, 200, body)
        self.assertIn("immutable", {part.split("=", 1)[0].strip().lower() for part in headers["cache-control"].split(",")}, headers["cache-control"])
        self.assertEqual(headers["content-type"].split(";", 1)[0].strip().lower(), "text/javascript")
        self.assertEqual(headers["x-content-type-options"], "nosniff")
        self.assertEqual(name.split(".")[1], hashlib.sha256(body).hexdigest()[:12])
        return body

    def callback(self, state: str) -> tuple[object, int, dict, str]:
        """Returns:
            (pair, status, headers, html): a host client key pair paired with
            the operator's passkey, and what the hub answers the OpenProject
            redirect of a live flow under state with CODE.
        """
        pair = self.pair_host(self.pin())
        self.httpd.hub.connects.flow(state, {"item": {"url": "https://op.example"}, "proof": None, "verifier": None, "redirect": ""}, time.time())
        status, headers, body = self.get(f"{CALLBACK_PATH}?{urllib.parse.urlencode({'state': state, 'code': CODE})}")
        return pair, status, headers, body.decode("utf-8")

    def run_callback(self, body: bytes, dataset: dict, pin: str) -> dict:
        """Args:
            body: the callback bundle as the hub serves it.
            dataset: the data attributes of the page's body without data-.
            pin: the host pin this browser stored, "" for none.

        Returns:
            {"message", "steps", "posted"}: what the page says, its history
            rewrite and posts in order, and the bodies it posted.
        """
        search = f"?{urllib.parse.urlencode({'state': HOSTILE_STATE, 'code': CODE})}"
        return node_on(CALLBACK_RUN, body, json.dumps(dataset), search, CALLBACK_PATH, pin)

    def test_the_encoder_page_loads_ggwave_then_its_bundle_under_the_nonce_and_runs_no_inline_script(self):
        status, headers, body = self.get("/gibberlink")
        self.assertEqual(status, 200, body)
        self.assertEqual(nonced_sources(self, body.decode("utf-8"), headers["content-security-policy"]), ["/vendor/ggwave.js", f"/static/{self.built.gibberlink.name}"])
        self.assertEqual(self.served(self.built.gibberlink.name), self.built.gibberlink.body)

    def test_the_callback_page_loads_only_its_bundle_and_hands_the_flow_over_in_escaped_data_attributes(self):
        pair, status, headers, html = self.callback(HOSTILE_STATE)
        self.assertEqual(status, 200, html)
        self.assertEqual(nonced_sources(self, html, headers["content-security-policy"]), [f"/static/{self.built.callback.name}"])
        public = hostkey.public_of(pair)
        body = scripts_and_body(html)[1]
        self.assertEqual((body["data-seal"], body["data-fingerprint"], body["data-purpose"]), (public["seal"], hostkey.fingerprint(public["sign"], public["seal"]), host_client.CODE_PURPOSE.format(HOSTILE_STATE)))
        self.assertNotIn(CODE, html)
        self.assertEqual(self.served(self.built.callback.name), self.built.callback.body)

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_served_callback_bundle_strips_the_query_then_seals_the_code_only_to_the_pinned_host_key(self):
        pair, _, _, html = self.callback(HOSTILE_STATE)
        dataset = {name.removeprefix("data-"): value for name, value in scripts_and_body(html)[1].items() if name.startswith("data-")}
        public = hostkey.public_of(pair)
        pin = {"seal": public["seal"], "fingerprint": hostkey.fingerprint(public["sign"], public["seal"])}
        body = self.served(self.built.callback.name)
        sealed = self.run_callback(body, dataset, json.dumps(pin))
        self.assertEqual(sealed["steps"], [["replace", CALLBACK_PATH], ["post", CODE_PATH]])
        [posted] = sealed["posted"]
        self.assertEqual(posted["state"], HOSTILE_STATE)
        self.assertEqual(hostkey.opened(pair, posted["sealed"], host_client.CODE_PURPOSE.format(HOSTILE_STATE)), CODE)
        self.assertEqual(sealed["message"], "queued by the hub")
        status, _, answer = self.post_json(CODE_PATH, posted, self.guard(self.host))
        self.assertEqual(status, 200, answer)
        with self.httpd.hub.connects.lock:
            self.assertEqual(len(self.httpd.hub.connects.jobs), 1)
        for stored in (json.dumps({**pin, "seal": hostkey.public_of(hostkey.generated())["seal"]}), ""):
            with self.subTest(pinned=bool(stored)):
                refused = self.run_callback(body, dataset, stored)
                self.assertEqual((refused["steps"], refused["posted"]), ([["replace", CALLBACK_PATH]], []))
                self.assertTrue(refused["message"].startswith("OpenProject not connected: "), refused["message"])


if __name__ == "__main__":
    unittest.main()
