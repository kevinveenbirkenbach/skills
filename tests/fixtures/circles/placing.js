const Placing = require(process.argv[2]);
const jobs = [
  {id: "gate-1", status: "waiting", waited_s: 3700, waits_past_minutes: 60}, {id: "gate-2", status: "waiting", waited_s: 9000, waits_past_minutes: 60},
  {id: "gate-3", status: "waiting", waited_s: 9000}, {id: "gate-4", status: "waiting", waited_s: 9000, waits_past_minutes: 60, jump: true}, {id: "gate-5", status: "active", waited_s: 9000, waits_past_minutes: 60},
];
const late = Placing.late(jobs);
const order = ["a", "b", "c"];
process.stdout.write(JSON.stringify({
  words: [Placing.words({layer: "circle", text: "circle Core rank 1"}), Placing.words(null)], late: late.map((job) => job.id), title: [Placing.title(late), Placing.title(late.slice(1))],
  line: Placing.line(late[1], "the CPU"), order: Placing.order(order.map((id) => ({id})), ["c", "gone"]),
  moved: [Placing.moved(order, "a", 1), Placing.moved(order, "a", -1), Placing.moved(order, "c", 1), Placing.moved(order, "gone", 1)], same: order,
}));
