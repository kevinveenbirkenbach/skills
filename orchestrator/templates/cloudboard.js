const CloudBoard = (() => {
  "use strict";
  const VACANT = "No chairman";
  const OPERATOR = "operator";
  const NEEDS = "needs you";
  const SILENT = "silent";
  const LIMIT = "at the limit";
  const UNREAD = "no answer from GitHub yet";
  const ICONS = {
    [NEEDS]: "bi-person-raised-hand", "needs an answer": "bi-chat-left-dots", "start failed": "bi-x-circle", failed: "bi-x-octagon", broken: "bi-file-earmark-x", "wrong user": "bi-person-x", [SILENT]: "bi-moon",
    [LIMIT]: "bi-battery", working: "bi-gear", answered: "bi-reply", "not started": "bi-clock", stopped: "bi-stop-circle", "handed over": "bi-box-seam", done: "bi-check2-circle", closed: "bi-slash-circle",
    merged: "bi-check2-all",
  };
  const ORDER = Object.keys(ICONS);
  const LOUD = [NEEDS, SILENT];
  const RUNS = [NEEDS, "needs an answer", "broken", SILENT, LIMIT, "working", "answered"];
  const UNDER_WAY = ["queued", "sent"];
  const CHECKS = {success: "checks green", failure: "checks red", error: "checks red", pending: "checks running", expected: "checks running", none: "no checks"};
  const MOST = 25;
  const STEPS = {one: "one agent at a time", five: "at most five agents at once", all: `at most ${MOST} agents at once`};
  const KINDS = {say: "message", answer: "answer", handover: "request to hand over", takeover: "take-over", stop: "stop", go: "go on"};
  const GAPS = [["open", "main is open in"], ["weaker", "the rule for main is too weak in"], ["unknown", "nobody could read the rule for main in"]];
  const PACKAGES = {
    asked: {sign: "bi-hourglass-split", words: "asked to hand over", tone: null}, "on-its-way": {sign: "bi-truck", words: "package on its way", tone: null}, checked: {sign: "bi-check2-square", words: "package checked", tone: "ok"},
    refused: {sign: "bi-exclamation-triangle", words: "package refused", tone: "warn"},
  };
  const count = (number, word) => `${number} ${word}${number === 1 ? "" : "s"}`;

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {string} one of ORDER: the lane's state, answered once each question to the operator has an answer under
   * way, until the next list without them.
   */
  function stateOf(lane) {
    const own = lane.questions.filter((one) => one.to === OPERATOR);
    return lane.state === NEEDS && own.length && own.every(({card}) => card && UNDER_WAY.includes(card.status)) ? "answered" : lane.state;
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {boolean|null} whether its agent is under way, null before its start.
   */
  const runs = (lane) => (lane.state === "not started" ? null : RUNS.includes(stateOf(lane)));

  /**
   * @param {number[]} ends where each sign of one lane wants to stand, in pixels.
   * @param {number} size the width of a sign.
   * @param {number} rows how many rows of signs the lane holds.
   * @returns {Object[]} {x, row} per sign in the order of ends: where it wants to stand, or as far to the left as no two
   * signs of a row overlap.
   */
  function slots(ends, size, rows) {
    const free = Array(rows).fill(Infinity);
    const placed = [];
    [...ends.keys()].sort((one, two) => ends[two] - ends[one]).forEach((at) => {
      const row = free.indexOf(Math.max(...free));
      const x = Math.min(ends[at], free[row]);
      free[row] = x - size;
      placed[at] = {x, row};
    });
    return placed;
  }

  /**
   * @param {number} since an epoch in seconds.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} the time between them, such as "3 min", "5 h" or "2 d".
   */
  function age(since, now) {
    const minutes = Math.max(0, Math.floor((now - since) / 60));
    return minutes < 120 ? `${minutes} min` : minutes < 2880 ? `${Math.floor(minutes / 60)} h` : `${Math.floor(minutes / 1440)} d`;
  }

  const epochOf = (time) => Date.parse(time) / 1000;

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} how long GitHub gives no answer for it, as old is what the board shows of it; "" while it does.
   */
  function silence(lane, now) {
    if (!lane.unread) {
      return "";
    }
    return lane.read === null ? UNREAD : `no answer from GitHub for ${age(lane.read, now)}`;
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} how old its last sign of life is: status, answer or push; "" before its start.
   */
  const life = (lane, now) => (lane.beat === null ? "" : lane.silent ? `silent for ${age(lane.beat, now)}` : `seen ${age(lane.beat, now)} ago`);

  /**
   * @param {Object} data the payload of /api/cloud-agents with a list.
   * @param {number} now the time now in epoch seconds.
   * @returns {Object} {alarms, rest, age}: {sign, words} of what the operator should look at, such as "2 need you" or
   * "main not closed in 1 repository"; the other states with their counts; and how old the list is, with the reason
   * when the last run brought none, else with how many lanes GitHub gave no answer for, and what is not listed.
   */
  function summary(data, now) {
    const states = data.lanes.map(stateOf);
    const counts = ORDER.map((state) => ({state, total: states.filter((one) => one === state).length})).filter(({total}) => total);
    const words = ({state, total}) => `${total} ${total > 1 ? state.replace(/^needs/, "need") : state}`;
    const open = data.rules ? data.rules.gaps.length : 0;
    const old = data.t === null ? UNREAD : `data ${age(data.t, now)} old`;
    const unread = data.lanes.filter((lane) => lane.unread).length;
    const told = data.error ? `${old}: ${data.error}` : unread ? `${old}, ${unread} without an answer from GitHub` : old;
    return {
      alarms: [...counts.filter(({state}) => LOUD.includes(state)).map((one) => ({sign: ICONS[one.state], words: words(one)})), ...(open ? [{sign: "bi-unlock", words: `main not closed in ${open} ${open > 1 ? "repositories" : "repository"}`}] : [])],
      rest: counts.filter(({state}) => !LOUD.includes(state)).map(words), age: data.more ? `${told}, ${count(data.more, "more pull request")} not listed` : told,
    };
  }

  /**
   * @param {Object|null} rules the rules of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {Object} {gaps, calm}: a sentence per kind of gap with the names of its repositories, and what the last
   * look at GitHub found else.
   */
  function rulesTold(rules, now) {
    if (rules === null) {
      return {gaps: [], calm: "nobody has looked at the rules on GitHub yet"};
    }
    const named = (main) => rules.gaps.filter((one) => one.main === main).map((one) => (one.note ? `${one.name} (${one.note})` : one.name));
    const looked = rules.at === null ? "never" : `${age(rules.at, now)} ago`;
    const closed = `main is closed in ${rules.closed} ${rules.closed === 1 ? "repository" : "repositories"}, looked ${looked}`;
    return {gaps: GAPS.filter(([main]) => named(main).length).map(([main, words]) => `${words} ${named(main).join(", ")}`), calm: rules.error ? `the last look at the rules failed: ${rules.error}; the one before: ${looked}` : closed};
  }

  /**
   * @param {Object} data the payload of /api/cloud-agents.
   * @returns {boolean} whether the board has nothing to show: no agent, no look at the rules and no postbox.
   */
  const isBare = (data) => !(data.lanes || []).length && !data.rules && !data.postbox;

  /**
   * @param {Object|null} postbox the sealed postbox of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {Object|null} {words, failed}: how far the agents are that were invited, and what went wrong in the last
   * run; null on a host without a postbox.
   */
  function postboxTold(postbox, now) {
    if (postbox === null) {
      return null;
    }
    const names = (some) => some.map((one) => one.topic).join(", ");
    const steps = [["not joined yet", (one) => !one.joined && !one.sent], ["waits for its order", (one) => one.joined && !one.sent], ["order sent", (one) => one.sent]];
    const told = steps.map(([words, holds]) => [words, postbox.agents.filter(holds)]).filter(([, some]) => some.length).map(([words, some]) => `${words}: ${names(some)}`);
    const looked = postbox.at === null ? "never looked" : `looked ${age(postbox.at, now)} ago`;
    return {words: ["sealed postbox", ...(told.length ? told : ["nobody invited"]), looked, postbox.error].filter(Boolean).join(" · "), failed: Boolean(postbox.error)};
  }

  /**
   * @param {Object} account an account of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} the share of its week its agents measured, with its age and the reset, never a guess, and with the
   * name of the only agent that says so.
   */
  function share({use, by}, now) {
    if (use === null) {
      return "not measured, so nobody asks it to hand over";
    }
    const resets = epochOf(use.resets);
    return resets <= now ? "not measured since its reset" : `${Math.round(use.week)} % of the week, measured ${age(epochOf(use.measured), now)} ago${by ? ` by ${by} alone` : ""}, resets in ${age(now, resets)}`;
  }

  const markOf = (message) => (message.answered ? {sign: "bi-reply", words: "answered"} : message.read ? {sign: "bi-envelope-open", words: "read"} : {sign: "bi-envelope", words: "sent, not read yet"});

  /**
   * @param {Object[]} messages those of a lane.
   * @returns {string} "3 messages, 1 not read yet", "" without any.
   */
  function talk(messages) {
    const waiting = messages.filter((one) => !one.read && !one.answered).length;
    const told = waiting ? `${waiting} not read yet` : messages.every((one) => one.answered) ? "answered" : "read";
    return messages.length ? `${count(messages.length, "message")}, ${told}` : "";
  }

  /**
   * @param {string} word the owner of a lane: a name from its brief or the first word of its topic.
   * @param {string[]} agents the names of the known agents, the present ones first.
   * @param {string} coordinator who holds the chair, "" while nobody does.
   * @returns {string} the agent of that name, else the first whose name starts with it, upper and lower case alike,
   * else the coordinator, else VACANT.
   */
  function ownerOf(word, agents, coordinator) {
    const wanted = word.toLowerCase();
    const named = (fits) => agents.filter((name) => wanted !== "" && fits(name.toLowerCase()));
    const [owner] = [...named((name) => name === wanted), ...named((name) => name.startsWith(wanted)), coordinator].filter(Boolean);
    return owner === undefined ? VACANT : owner;
  }

  /**
   * @param {Object[]} lanes the lanes of /api/cloud-agents.
   * @param {string[]} agents as ownerOf() takes them.
   * @param {string} coordinator as ownerOf() takes it.
   * @returns {Object[]} {owner, lanes} per agent, by its most urgent lane, then by name; the lanes of each by ORDER,
   * then by topic.
   */
  function groups(lanes, agents, coordinator) {
    const rank = (lane) => ORDER.indexOf(stateOf(lane));
    const held = new Map();
    for (const lane of [...lanes].sort((one, two) => rank(one) - rank(two) || one.topic.localeCompare(two.topic))) {
      const owner = ownerOf(lane.owner, agents, coordinator);
      held.set(owner, [...(held.get(owner) || []), lane]);
    }
    return [...held].map(([owner, own]) => ({owner, lanes: own})).sort((one, two) => rank(one.lanes[0]) - rank(two.lanes[0]) || one.owner.localeCompare(two.owner));
  }

  /**
   * @param {Object} pull the pull request of a lane.
   * @returns {string} "#44 draft, checks green".
   */
  const pullWords = (pull) => [`#${pull.number}${pull.draft ? " draft" : ""}`, CHECKS[pull.checks]].filter(Boolean).join(", ");

  return {ICONS, KINDS, LIMIT, LOUD, MOST, OPERATOR, PACKAGES, STEPS, UNDER_WAY, age, count, epochOf, groups, isBare, life, markOf, ownerOf, postboxTold, pullWords, rulesTold, runs, share, silence, slots, stateOf, summary, talk};
})();
if (typeof module === "object" && module.exports) {
  module.exports = CloudBoard;
}
