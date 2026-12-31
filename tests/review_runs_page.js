const node = (tag, attrs, ...children) => ({tag, drawn: 0, attrs: {...attrs}, dataset: {reviewCard: (attrs || {})["data-review-card"]}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false),
  replaceChildren(...drawn) {
    this.drawn += 1;
    this.children = drawn;
  }});
const flat = (one) => [one, ...one.children.filter((child) => typeof child === "object").flatMap(flat)];
const words = (one) => one.children.map((child) => (typeof child === "object" ? words(child) : String(child))).join(" ").replace(/\s+/g, " ").trim();
const all = (root, test) => flat(root).filter((one) => test(one.attrs || {}, one));
const holds = (one, name) => String((one.attrs || {}).class || "").split(" ").includes(name);
const page = (state, extra) => {
  const sandbox = {ReviewRuns: require(process.argv[1]), h: node, icon: (name) => node("svg", {name}), revealed: (text) => `<${text}>`, bytesText: (value) => `${value / 2 ** 30} GiB`, when: (at) => node("time", {"data-ts": at}, `at ${at}`),
    agentLink: (name) => node("button", {class: "agent-link"}, name), agentRowShown: () => true, shownQueueJobs: () => state.queue_jobs || [], state, slots: [], document: {querySelectorAll: () => sandbox.slots}, out: {}, ...extra};
  vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8") + "\nout.slot = reviewSlot; out.paint = paintReviews; out.group = drawReviewGroup;", sandbox);
  return Object.assign(sandbox.out, {sandbox});
};
