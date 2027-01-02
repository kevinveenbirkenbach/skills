const fs = require("fs");
const path = require("path");
const vm = require("vm");
const [templates, input] = process.argv.slice(2);
const given = JSON.parse(fs.readFileSync(input, "utf8"));
const QueueTab = require(path.join(templates, "queuetab.js"));
const MachinePanel = require(path.join(templates, "machine.js"));
const source = fs.readFileSync(path.join(templates, "queue", "waits.js"), "utf8");
const clock = {now: 1e9};
const page = {jobs: given.jobs, fetched: 0};
const box = {lines: [], replaceChildren(...lines) { this.lines = lines; }};
const queueTab = {data: given.learned, dom: {waits: box}};
const machineView = {data: null, at: 0};
const h = (tag, attrs, ...kids) => ({tag, attrs, kids});
const fetchMachine = async () => {
  page.fetched += 1;
  machineView.data = given.machine;
};
const when = (ts) => `time ${ts}`;
const state = {queue_jobs: []};
const signedOf = (awaitedOf, jobs) => jobs.map((job) => {
  state.queue_jobs = [job];
  return JSON.stringify(awaitedOf("operator/push"));
});
const {drawQueueWaits: draw, queueAwaited, queueFate, queueTip, queueDetails, awaitedOf} = vm.runInNewContext(`${source}\n({drawQueueWaits, queueAwaited, queueFate, queueTip, queueDetails, awaitedOf})`, {
  state,
  Placing: require(path.join(templates, "placing.js")), lateLines: () => null,
  QueueTab, MachinePanel, queueTab, machineView, h, fetchMachine, when, shownQueueJobs: () => page.jobs, nowSeconds: () => 0, queueTime: String, revealed: (text) => text, MACHINE_POLL: 15000, Date: {now: () => clock.now},
  document: {createTextNode: (text) => ({text})},
});

async function main() {
  const [counting] = given.awaited;
  const row = {...counting, task: "operator/push", free: 10, run_s: 5};
  const out = {signed: signedOf(awaitedOf, [row, {...row, free: 70, run_s: 65}, {...row, awaits: {...row.awaits, jobs: {...row.awaits.jobs, green: 13}}}, {...row, awaits: undefined}]), awaited: given.awaited.map((job) => [QueueTab.reason(job), queueAwaited(job)]),
    reasons: given.reasons.map((reason) => QueueTab.waitsForCpu([{status: "waiting", reason}])), late: given.lates.map((late) => QueueTab.late(late && {late_waits: late})),
    words: given.words.map((job) => QueueTab.reason(job)),
    fates: given.fates.map((job) => [queueFate(job), (queueDetails(job).find(([term]) => term === "Without its session") || [])[1] || null, queueTip(QueueTab.cards([job])[0], job, 1).split("\n").slice(-1)[0]]),
    needs: given.needs.map((job) => [QueueTab.details(job).find(([term]) => term === "Need")[1], QueueTab.tip(QueueTab.cards([job])[0], job, 0, 1, String).filter((line) => line.startsWith("Disk need"))]), draws: []};
  const step = async (ms) => {
    clock.now += ms;
    draw();
    await new Promise((resolve) => setImmediate(resolve));
    out.draws.push({fetched: page.fetched, lines: box.lines.map((line) => [line.attrs.class, line.kids])});
  };
  await step(0);
  await step(5000);
  await step(15000);
  page.jobs = given.calm;
  await step(60000);
  out.panel = MachinePanel.outsiders(given.machine);
  console.log(JSON.stringify(out));
}

main();
