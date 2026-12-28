const {load, page, clock, settle} = require("./dom.js");

const copy = (value) => JSON.parse(JSON.stringify(value));
let stored = {home: {pins: ["radio", "tasks"]}};
let gets = 0;

/**
 * @param {string} type how the browser came to the page, as the navigation entry names it.
 * @returns {Object} one page load: its store over the document the hub rendered before the page before it left, its
 * events by name and its clock.
 */
function visit(type) {
  const time = clock();
  const events = {};
  const given = {
    document: page(), setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, performance: {getEntriesByType: () => [{type}]}, addEventListener: (name, run) => {
      events[name] = run;
    },
    fetch: async (url, {method, body}) => {
      if (method === "GET") {
        gets += 1;
      } else {
        Object.entries(JSON.parse(body).set).forEach(([path, value]) => {
          const [section, key] = path.split(".");
          stored = {...stored, [section]: {...stored[section], [key]: value}};
        });
      }
      const answer = copy(stored);
      return {ok: true, status: 200, json: async () => answer};
    },
  };
  const {ViewStore} = load(["view-store.js"], given, ["ViewStore"]);
  ViewStore.start(copy(stored));
  return {store: ViewStore, events, time};
}

(async () => {
  const before = visit("navigate");
  await before.events.pageshow({persisted: false});
  const fresh = gets;
  before.store.update("home.pins", (pins) => [...pins].reverse());
  before.time.run(100);
  const after = visit("reload");
  let drawn = 0;
  after.store.on("home.pins", () => {
    drawn += 1;
  });
  before.events.pagehide();
  await settle();
  await after.events.pageshow({persisted: false});
  const shown = after.store.get("home.pins");
  const moved = copy(stored.home.pins);
  const again = visit("reload");
  let idle = 0;
  again.store.on("home.pins", () => {
    idle += 1;
  });
  await again.events.pageshow({persisted: false});
  const busy = visit("reload");
  const reading = busy.events.pageshow({persisted: false});
  busy.store.update("home.pins", (pins) => [...pins].reverse());
  const wanted = busy.store.get("home.pins");
  busy.time.run(300);
  await reading;
  await settle();
  console.log(JSON.stringify({fresh, stored: moved, shown, drawn, idle, busy: [wanted, busy.store.get("home.pins"), stored.home.pins]}));
})();
