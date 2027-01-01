const ViewStore = require(process.argv[2]);

const PATH = "kanban.backlog";
const MOVED = {first: ["issue:o/r:1"], next: []};
const bodies = [];
const stored = {kanban: {hidden: [], board: "merged"}};
const heard = [];

globalThis.fetch = async (route, asked) => {
  const body = JSON.parse(asked.body);
  bodies.push(body);
  const order = body.set[PATH];
  const {backlog, ...kanban} = stored.kanban;
  stored.kanban = order.first.length + order.next.length ? {...kanban, backlog: order} : kanban;
  return {ok: true, status: 200, json: async () => structuredClone(stored)};
};

function unknown() {
  try {
    return ViewStore.get("kanban.order");
  } catch (error) {
    return error.message;
  }
}

async function run() {
  ViewStore.start(stored);
  ViewStore.on(PATH, (order) => heard.push(order.first.length));
  const before = ViewStore.get(PATH);
  before.first.push("issue:o/r:9");
  const clean = ViewStore.get(PATH);
  const kept = await ViewStore.update(PATH, () => MOVED);
  const after = ViewStore.get(PATH);
  const back = await ViewStore.update(PATH, (order) => ({...order, first: []}));
  console.log(JSON.stringify({clean, kept, after, back, last: ViewStore.get(PATH), stored: Object.keys(stored.kanban), bodies, heard, unknown: unknown()}));
}

run();
