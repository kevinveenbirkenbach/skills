const vm = require("vm");
const [source, order, page] = process.argv.slice(1);
const asked = [];
const timers = new Map();
const sandbox = {
  state: {agent_order: JSON.parse(order)}, PRIORITY_SETTLE: 1500, drawAgent: () => null, drawAgentOrder: () => null, answer: true,
  window: {setTimeout: (run, wait) => timers.set(timers.size + 1, {run, wait}) && timers.size, clearTimeout: (id) => id && Object.assign(timers.get(id), {off: true})},
  signAgentOrder: async (label, agents) => {
    asked.push([label, [...agents]]);
    if (sandbox.answer) {
      sandbox.state.agent_order = agents;
    }
    return sandbox.answer;
  },
};
vm.runInNewContext(`${source}\nvar shown = (name) => rankShown(state.agent_order, rankOrder(), name);`, sandbox);
const settle = async () => {
  const due = [...timers.values()].filter((timer) => !timer.off && !timer.ran);
  for (const timer of due) {
    timer.ran = true;
    await timer.run();
  }
  return due.map((timer) => timer.wait);
};
(async () => {
  const out = [];
  for (const [answer, ...steps] of JSON.parse(page)) {
    sandbox.answer = answer;
    const from = asked.length;
    const shown = steps.map(([name, step]) => {
      sandbox.agentRankStep(name, step);
      return sandbox.shown(name);
    });
    const waits = await settle();
    out.push({shown, waits, asked: asked.slice(from), after: sandbox.shown(steps[0][0]), order: [...sandbox.state.agent_order]});
  }
  console.log(JSON.stringify(out));
})();
