from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import main, mock, skipUnless

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_support import REPO_ROOT
from kvb_orchestrator.galaxy import orders
from kvb_orchestrator.jobs import AGENT_JOB
from kvb_orchestrator.register import REGISTER, read_register, status_of
from kvb_orchestrator.skill_scripts import RASCI, Scripts
from test_hub_galaxy_model import bare
from test_hub_galaxy_view import COSMOS, FEED, GALAXY, MINE, MOON, SKILLS, THEIRS

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-394-harbour-galaxy-shots")
MANIFEST = GALAXY / "assets" / "models.json"
ORDER = {"title": "Dock for the cargo ships", "intent": "Ships need a dock.\nOne more line."}
SURFACE = {
    "readme": {"length": 3000}, "ci": "green", "requirements": [{"title": "394 harbour galaxy", "open": 3, "total": 9}], "issues": [], "tags": [{"name": "v1.6.0"}, {"name": "v1.5.0"}],
    "release": "green", "checkout": True, "workshop": [{"branch": "feature/394-harbour-galaxy", "ci": "pending", "pr": True}],
    "sites": [{"id": "site:394", "title": "Harbour galaxy", "stage": "scaffold", "ticked": 3, "total": 9}, {"id": "site:395", "title": "Strategy view", "stage": "blueprint"},
              {"id": "site:390", "title": "Hub weather", "stage": "launched"}],
}
BUILDINGS = ["ci-lighthouse", "issue-market", "readme-tower", "release-harbour", "requirement-library", "workshop"]
INIT = """() => {
  window.localStorage.setItem("kvb-orchestrator.galaxy-quality", JSON.stringify("low"));
  const feed = @FEED@;
  const surface = @SURFACE@;
  window.galaxyRequests = [];
  const pass = window.fetch.bind(window);
  const answer = (body, status) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    if (!url.startsWith("/api/galaxy")) {
      return pass(input, init);
    }
    window.galaxyRequests.push(url);
    if (url === "/api/galaxy") {
      return answer(feed, 200);
    }
    return url.startsWith("/api/galaxy/surface?") ? answer(surface, 200) : answer({error: "not served"}, 404);
  };
  @EXTRA@
}"""
NO_WEBGL = """
  const plain = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
    return /webgl/.test(String(kind)) ? null : plain.call(this, kind, ...rest);
  };
"""
SLICE = """(async () => {@HELPERS@
  const MINE = @MINE@;
  const SKILLS = @SKILLS@;
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const stage = () => document.querySelector("#main .galaxy-stage");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  const key = (name, target) => (target || stage()).dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const centre = (node) => {
    const box = node.getBoundingClientRect();
    const frame = stage().getBoundingClientRect();
    return [box.left + box.width / 2 - frame.left, box.top + box.height / 2 - frame.top];
  };
  await screenShown(8000);
  const ready = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
  if (ready !== "true") {
    return {error: `galaxy not ready: ${ready}`};
  }
  await until(() => spot(MINE), 15000);
  const z0 = {level: screen().dataset.level, quality: screen().dataset.quality, spots: all("#main .galaxy-spot").map((node) => [node.dataset.id, node.getAttribute("aria-label")])};
  spot(MINE).click();
  const z1 = await until(() => screen().dataset.level === "z1" && screen().dataset.sun, 8000);
  await until(() => spot(SKILLS), 8000);
  await rest();
  const system = all("#main .galaxy-spot").map((node) => node.dataset.id);
  const named = all("#main .galaxy-spot").map((node) => node.getAttribute("aria-label") || "");
  const globe = spot(SKILLS).getBoundingClientRect();
  spot(SKILLS).dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: globe.left + globe.width / 2, clientY: globe.top + globe.height / 2}));
  await until(() => document.querySelector(".ctx-menu .ctx-item"), 4000);
  const offered = all(".ctx-menu .ctx-item").map((node) => node.textContent);
  all(".ctx-menu .ctx-item").find((node) => node.textContent.includes("Build order")).click();
  const opened = await until(() => document.querySelector("#main .galaxy-order"), 4000);
  const uncovered = () => {
    const now = spot(SKILLS).getBoundingClientRect();
    return spot(SKILLS).contains(document.elementFromPoint(now.left + now.width / 2, now.top + now.height / 2));
  };
  const own = opened && {reach: Boolean(await until(uncovered, 4000)), head: opened.querySelector(".galaxy-order-head strong").textContent,
    talks: ["title", "intent"].map((field) => all("button.mic", opened).filter((mic) => mic.getAttribute("aria-controls") === opened.querySelector(`.galaxy-order-${field}`).id).length)};
  key("Escape", opened);
  await until(() => !document.querySelector("#main .galaxy-order"), 4000);
  spot(SKILLS).dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
  const z2 = await until(() => screen().dataset.level === "z2" && screen().dataset.planet, 10000);
  await need("the building sites of the surface", () => all('#main .galaxy-spot[data-kind="site"]').length && spot("requirement-library"));
  await rest();
  const sites = all('#main .galaxy-spot[data-kind="site"]').map((node) => node.getAttribute("aria-label"));
  const buildings = all('#main .galaxy-spot[data-kind="building"]').map((node) => node.dataset.id).sort();
  const frame = stage().getBoundingClientRect();
  const library = spot("requirement-library");
  const shelf = library.getBoundingClientRect();
  library.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: shelf.left + shelf.width / 2, clientY: shelf.top + shelf.height / 2}));
  const item = await until(() => all(".ctx-menu .ctx-item").find((node) => node.textContent.includes("Build order")), 4000);
  if (!item) {
    return {error: "no Build order entry", z0, z1, z2, sites, buildings};
  }
  item.click();
  const form = await until(() => document.querySelector("#main .galaxy-order"), 4000);
  if (!form) {
    return {error: "no build order form", z0, z1, z2, sites, buildings};
  }
  await rest();
  const title = form.querySelector(".galaxy-order-title");
  const accept = form.querySelector(".galaxy-order-accept");
  const fields = {title: Boolean(title), intent: Boolean(form.querySelector(".galaxy-order-intent")), mics: all("button.mic", form).length, focused: document.activeElement === title};
  const before = {disabled: accept.disabled, why: form.querySelector(".galaxy-order-why").textContent};
  const building = spot("release-harbour");
  const parked = building.style.transform;
  for (const name of ["w", "a", "s", "d", "q", "e", "v"]) {
    key(name);
  }
  await rest();
  const still = {moved: building.style.transform !== parked, level: screen().dataset.level, hash: location.hash};
  title.value = "Harbour galaxy slice";
  title.dispatchEvent(new Event("input", {bubbles: true}));
  const titled = {disabled: accept.disabled, why: form.querySelector(".galaxy-order-why").textContent};
  const intent = form.querySelector(".galaxy-order-intent");
  intent.value = "Walk from the galaxy to a build order on the skills planet.";
  intent.dispatchEvent(new Event("input", {bubbles: true}));
  const after = {disabled: accept.disabled};
  accept.click();
  const told = await until(() => all(".notice.toast .notice-title").map((node) => node.textContent).find((text) => text.startsWith("Build order")), 6000);
  await until(() => !accept.disabled, 4000);
  const asked = window.galaxyRequests.slice();
  const kept = {open: Boolean(document.querySelector("#main .galaxy-order")), accept: !accept.disabled};
  key("Escape", document.querySelector("#main .galaxy-order"));
  await rest();
  const closed = !document.querySelector("#main .galaxy-order");
  key("h");
  const home = await until(() => screen().dataset.level === "z0" && screen().dataset.planet === "" && "z0", 8000);
  await need("the end of the flight home", async () => {
    const at = !spot("citadel").hidden && centre(spot("citadel")).join();
    await painted(6);
    return at && centre(spot("citadel")).join() === at;
  });
  const middle = spot("citadel") ? centre(spot("citadel")) : null;
  const three = performance.getEntriesByType("resource").filter((entry) => entry.name.includes("three.module.js")).length;
  return {z0, z1, system, named, offered, own, z2, sites, buildings, fields, before, still, titled, after, told, asked, kept, closed, home, middle, size: [frame.width, frame.height], three};
})()"""
HOME = """(async () => {@HELPERS@
  await screenShown(8000);
  await rest();
  const asked = performance.getEntriesByType("resource").map((entry) => entry.name);
  return {three: asked.filter((name) => name.includes("three.module.js")).length, models: asked.filter((name) => name.endsWith(".glb")).length, canvas: all(".galaxy-canvas").length};
})()"""
FALLBACK = """(async () => {@HELPERS@
  await screenShown(8000);
  const landed = await until(() => location.hash === "#harbour/bay" && document.querySelector("#main .harbour-screen:not(.harbour-galaxy)") && location.hash, 15000);
  await rest();
  const notices = all(".notice.toast").map((node) => [node.querySelector(".notice-title").textContent, (node.querySelector(".notice-lines") || {textContent: ""}).textContent]);
  return {landed, notices: notices.filter(([title]) => title.includes("3D galaxy"))};
})()"""
LIVE = """
  const stubbed = window.fetch;
  window.answered = [];
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    const live = url.startsWith("/api/galaxy/order");
    const answer = await (live ? pass : stubbed)(input, init);
    if (live || url.endsWith(".glb")) {
      window.answered.push({url, status: answer.status, body: live ? await answer.clone().json().catch(() => null) : null});
    }
    return answer;
  };
"""
LAND = """
  const MINE = @MINE@;
  const SKILLS = @SKILLS@;
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  const land = async () => {
    await screenShown(8000);
    const ready = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
    if (ready !== "true" || !(await until(() => spot(MINE), 15000))) {
      return `galaxy not ready: ${ready}`;
    }
    spot(MINE).click();
    if (!(await until(() => screen().dataset.level === "z1" && spot(SKILLS), 10000))) {
      return `no planet at ${screen().dataset.level}`;
    }
    await rest();
    spot(SKILLS).dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
    return (await until(() => screen().dataset.level === "z2" && screen().dataset.planet === SKILLS, 10000)) ? "" : `not landed: ${screen().dataset.level}`;
  };"""
SIGNED = """(async () => {@HELPERS@@LAND@
  const ORDER = @ORDER@;
  let asked = 0;
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    asked += 1;
    return get(options);
  };
  const missed = await land();
  if (missed) {
    return {error: missed};
  }
  const library = await until(() => spot("requirement-library"), 8000);
  if (!library) {
    return {error: "no requirement library"};
  }
  library.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true}));
  const item = await until(() => all(".ctx-menu .ctx-item").find((node) => node.textContent.includes("Build order")), 4000);
  if (!item) {
    return {error: "no Build order entry"};
  }
  item.click();
  const form = await until(() => document.querySelector("#main .galaxy-order"), 4000);
  if (!form) {
    return {error: "no build order form"};
  }
  for (const field of ["title", "intent"]) {
    const node = form.querySelector(`.galaxy-order-${field}`);
    node.value = ORDER[field];
    node.dispatchEvent(new Event("input", {bubbles: true}));
  }
  form.querySelector(".galaxy-order-accept").click();
  const closed = await until(() => !document.querySelector("#main .galaxy-order"), 30000);
  return {closed: Boolean(closed), asked, answered: window.answered.filter((entry) => !entry.url.endsWith(".glb")), why: text(form.querySelector(".galaxy-order-why")),
    notices: all(".notice.toast").map(text)};
})()"""
TOWN = """(async () => {@HELPERS@@LAND@
  await screenShown(8000);
  const towns = [];
  const made = HarbourGalaxyTown.create;
  HarbourGalaxyTown.create = (...args) => {
    const town = made(...args);
    towns.push(town);
    return town;
  };
  location.hash = "#harbour/galaxy";
  const missed = await land();
  if (missed || !towns.length) {
    return {error: missed || "no town made through HarbourGalaxyTown"};
  }
  await until(() => window.galaxyRequests.some((url) => url.startsWith("/api/galaxy/surface?")), 8000);
  await rest();
  const names = new Set(HarbourGalaxyLoader.names());
  const town = towns[towns.length - 1];
  const holders = () => town.group.children.filter((child) => child.name !== "plate");
  const models = (holder) => holder.children.filter((child) => names.has(child.name));
  await e2eWaits.until(() => holders().length && holders().every((holder) => models(holder).length), 60000);
  const triangles = (model) => {
    let count = 0;
    model.traverse((node) => {
      count += node.isMesh ? (node.geometry.index || node.geometry.attributes.position).count / 3 : 0;
    });
    return count;
  };
  return {shown: town.group.visible, answered: window.answered,
    drawn: holders().map((holder) => ({models: models(holder).map((model) => [model.name, triangles(model)]), standIns: holder.children.filter((child) => child.name === "stand-in").length}))};
})()"""


def init(extra: str) -> str:
    return INIT.replace("@FEED@", json.dumps(FEED)).replace("@SURFACE@", json.dumps(SURFACE)).replace("@EXTRA@", extra)


def walk(template: str) -> str:
    landing = LAND.replace("@MINE@", json.dumps(MINE)).replace("@SKILLS@", json.dumps(SKILLS))
    return template.replace("@HELPERS@", base.HELPERS).replace("@LAND@", landing).replace("@ORDER@", json.dumps(ORDER))


def drawn_models(found: dict) -> dict[str, int]:
    return {name: triangles for holder in found["drawn"] for name, triangles in holder["models"]}


@skipUnless(shutil.which("chromium") or "CHROMIUM" in os.environ, "no Chromium")
class TestHarbourGalaxySlice(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def test_chromium_walks_from_the_galaxy_to_the_build_order_on_the_skills_planet(self):
        probe = SLICE.replace("@HELPERS@", base.HELPERS).replace("@MINE@", json.dumps(MINE)).replace("@SKILLS@", json.dumps(SKILLS))
        step = {"width": 1366, "height": 768, "url": f"{self.base}?394-galaxy#harbour/galaxy", "probe": probe, "shot": str(OUT / "chromium-galaxy.png")}
        home = {"width": 1366, "height": 768, "url": f"{self.base}?394-home#home", "probe": HOME.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-home.png")}
        data = self.drive([step, home], None, init=init(""))
        (OUT / "chromium-galaxy.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found, left = data["results"]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["z0"]["level"], found["z0"]["quality"]), ("z0", "low"), found)
        self.assertEqual(sorted(spot for spot, _ in found["z0"]["spots"]), sorted(["citadel", MINE, THEIRS]), found)
        self.assertEqual(found["z1"], MINE, found)
        self.assertEqual(set(found["system"]), {MINE, SKILLS, COSMOS, MOON, f"{SKILLS}@main", f"{SKILLS}@feature/far", f"{COSMOS}@main", "host:example", f"pr:{SKILLS}#1"}, found)
        self.assertTrue(all(name.split(" ", 1)[0] in ("Sun", "Planet", "Moon", "Station", "Ship") for name in found["named"]), found)
        self.assertEqual(sum(label.startswith("Build order") for label in found["offered"]), 1, found["offered"])
        self.assertEqual(found["own"], {"reach": True, "head": f"Build order · {SKILLS.rsplit('/', 1)[-1]}", "talks": [1, 1]}, found)
        self.assertEqual(found["z2"], SKILLS, found)
        self.assertEqual(found["buildings"], BUILDINGS, found)
        self.assertEqual(found["sites"], ["Building site Harbour galaxy · scaffold · 3 of 9", "Building site Strategy view · blueprint"], found)
        self.assertEqual(found["fields"], {"title": True, "intent": True, "mics": 2, "focused": True}, found)
        self.assertEqual(found["before"], {"disabled": True, "why": "A build order needs a title."}, found)
        self.assertEqual(found["still"], {"moved": False, "level": "z2", "hash": "#harbour/galaxy"}, found)
        self.assertEqual(found["titled"], {"disabled": True, "why": "A build order needs its intent."}, found)
        self.assertEqual(found["after"], {"disabled": False}, found)
        self.assertEqual(found["told"], "Build order: not possible", found)
        self.assertIn("/api/galaxy/order/sign", found["asked"], found)
        self.assertNotIn("/api/galaxy/order", found["asked"], found)
        self.assertEqual(found["kept"], {"open": True, "accept": True}, found)
        self.assertTrue(found["closed"], found)
        self.assertEqual(found["home"], "z0", found)
        self.assertLess(abs(found["middle"][0] - found["size"][0] / 2), 2, found)
        self.assertLess(abs(found["middle"][1] - found["size"][1] / 2), 2, found)
        self.assertGreaterEqual(found["three"], 1, found)
        self.assertEqual(left, {"three": 0, "models": 0, "canvas": 0}, left)

    def test_chromium_without_webgl_opens_the_map_with_one_notice_naming_the_reason(self):
        step = {"width": 1366, "height": 768, "url": f"{self.base}?394-nowebgl#harbour/galaxy", "probe": FALLBACK.replace("@HELPERS@", base.HELPERS),
                "shot": str(OUT / "chromium-no-webgl.png")}
        data = self.drive([step], None, init=init(NO_WEBGL))
        found = data["results"][0]
        self.assertEqual(found["landed"], "#harbour/bay", found)
        self.assertEqual(len(found["notices"]), 1, found)
        self.assertIn("WebGL", found["notices"][0][1], found)

    def test_the_signed_build_order_card_adds_one_requirement_task(self):
        tree = json.loads(self.tree_file.read_text(encoding="utf-8"))
        self.tree_file.write_text(json.dumps({**tree, "repos": [*tree["repos"], bare(self.root / SKILLS, ["main"])]}), encoding="utf-8")
        patch = mock.patch.object(self.scripts, "run", side_effect=Scripts(skills=REPO_ROOT / "skills", council=self.council, home=self.outside).run)
        runs = patch.start()
        self.addCleanup(patch.stop)
        before = set(read_register(self.council / REGISTER))
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?394-order#harbour/galaxy", "probe": walk(SIGNED), "shot": str(OUT / "chromium-galaxy-order.png")}
        data = self.drive([step], self.authenticator(), init=init(LIVE))
        (OUT / "chromium-galaxy-order.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual([(entry["url"], entry["status"]) for entry in found["answered"]], [(orders.SIGN_ROUTE, 200), (orders.ORDER_ROUTE, 200)], found)
        self.assertEqual((found["asked"], found["closed"]), (1, True), found)
        answer = found["answered"][-1]["body"]
        self.assertEqual(list(answer), ["task"], answer)
        rows = read_register(self.council / REGISTER)
        self.assertEqual(set(rows), before | {answer["task"]}, rows)
        self.assertEqual([task for task, row in rows.items() if row.get("kind") == orders.REQUIREMENT], [answer["task"]], rows)
        row = rows[answer["task"]]
        self.assertEqual((row["title"], row["description"], row["repo"], status_of(row), row.get("worker")), (ORDER["title"], ORDER["intent"], SKILLS, "queued", None), row)
        self.assertEqual([(call.args[0], call.args[1][:2]) for call in runs.call_args_list], [(RASCI, ["set", answer["task"]])])
        self.assertEqual([job for job in self.httpd.hub.jobs.listed() if job.get("kind") == AGENT_JOB], [])

    def test_the_town_draws_the_models_of_407(self):
        listed = {model["name"]: model for model in json.loads(MANIFEST.read_text(encoding="utf-8"))["models"]}
        step = {"width": 1366, "height": 768, "url": f"{self.base}?394-town#home", "probe": walk(TOWN), "shot": str(OUT / "chromium-galaxy-town.png")}
        data = self.drive([step], None, init=init(LIVE))
        (OUT / "chromium-galaxy-town.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["shown"], found)
        self.assertEqual([(len(holder["models"]), holder["standIns"]) for holder in found["drawn"]], [(1, 0)] * len(found["drawn"]), found)
        drawn = drawn_models(found)
        self.assertLessEqual({f"town-{building}" for building in BUILDINGS}, set(drawn), drawn)
        self.assertEqual(drawn, {name: listed[name]["triangles"] for name in drawn}, found)
        fetched = {(entry["url"], entry["status"]) for entry in found["answered"]}
        self.assertLessEqual({(f"/harbour/models/{listed[name]['digest']}/{name}.glb", 200) for name in drawn}, fetched, found)


if __name__ == "__main__":
    main()
