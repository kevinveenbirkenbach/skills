const QueueControls = (() => {
  "use strict";
  const STRATEGIES = [
    {id: "balanced", label: "Balanced", hint: "Balanced: today's values, first in first out"},
    {id: "throughput", label: "Throughput", hint: "Throughput: shortest jobs first, backfill on, a high band and 120 % CPU overbooking"},
    {id: "fair", label: "Fair", hint: "Fair: round robin over the agents"},
    {id: "hotfix", label: "Hotfix", hint: "Hotfix: strict rank, nothing starts past a blocked job"},
    {id: "cool", label: "Cool", hint: "Cool: a low band, a temperature cap of 80 °C, held jobs niced and no CPU overbooking"},
  ];
  const ORDER_RULES = [["fifo", "FIFO"], ["lifo", "LIFO"], ["shortest", "Shortest first"], ["fair", "Fair per agent"], ["wsjf", "WSJF"], ["smallest_ram", "Smallest RAM"]];
  const ORDERS = [["leads", "leads", "Leads the queue"], ["keeps_rank", "keeps rank", "Keeps its rank"]];
  const ADMITS = [["past_band", "past band", "starts past band and slots"], ["reserve", "reserve", "reserves its footprint as a head"], ["queue", "queue", "reserves nothing and starts within the band"]];
  const OTHERS = [["beside", "beside", "others start beside it within the band."], ["alone", "alone", "every job without a profile waits for it."]];
  const STYLES = ["solid", "dashed", "dotted"];
  const WIDTHS = [1, 4];
  const PRESETS = ["absolute", "flexible"];
  const NAME = /^(?![- ])[A-Za-z0-9 _-]{1,32}(?<! )$/;
  const COLOUR = /^#[0-9a-f]{6}$/;
  const DASHES = {solid: "", dashed: "6 4", dotted: "1 4"};
  const STEPS = ["guards", "start_now", "barrier", "jump", "move", "hotfix", "profile", "rank", "agent", "order", "line", "backfill"];
  const LOCKED = ["guards", "start_now", "barrier", "line", "backfill"];
  const SOFT = STEPS.filter((step) => !LOCKED.includes(step));
  const MEANINGS = {
    guards: "Safety guards: live load guard, memory stage, disk floor, radio silence, temperature cap.", start_now: "Start now: the operator's override.",
    barrier: "Barrier: nothing behind it starts first.", jump: "Jump: pinned ahead of every waiting job.", move: "Move: pinned right before another job.",
    hotfix: "Hotfix: 🚑 jobs first.", profile: "Profile: jobs whose profile leads.", rank: "Operator rank: the manual order.", agent: "Agent order: the agents' order.",
    order: "Order rule: FIFO, LIFO, shortest, fair, WSJF, smallest RAM.", line: "Line: FIFO within one worktree and task.", backfill: "Backfill and drain: free room is filled, a blocked head drains.",
  };
  const WHO = [[1, "Operator only"], [2, "Operator and the chair"], [3, "Any agent"]];
  const SWITCHES = [["start_now", "Start now passes"], ["light", "Light jobs pass"], ["card_rows", "Hub card rows pass"]];

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param staged - the staged settings by key.
   * @returns per STRATEGIES entry {id, label, hint, active, staged}: active for the strategy queue.py names, staged for
   * the one the apply bar would pick (334, decision 3).
   */
  function strategies(learned, staged) {
    const name = learned && learned.strategy ? learned.strategy.name : null;
    return STRATEGIES.map((spec) => ({...spec, active: spec.id === name, staged: staged && staged.strategy === spec.id}));
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {string} the strategy line: its label (`Custom (from <name>)` once a value left its preset) and the keys
   * that left it; "Strategy unknown" while queue.py names none.
   */
  function strategyLine(learned) {
    const held = learned && learned.strategy;
    if (!held || typeof held.label !== "string") {
      return "Strategy unknown: the installed queue.py lists none";
    }
    const changed = Array.isArray(held.changed) && held.changed.length ? ` · own: ${held.changed.join(", ")}` : "";
    return `Strategy ${held.label}${changed}`;
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param key - a setting as `<section>.<name>`.
   * @returns {string|null} where its value comes from and its bounds (334, decision 3): `strategy <name>` or `own` for
   * a value a strategy presets, `<low> to <high>` for a policy key; null for a key of neither.
   */
  function origin(learned, key) {
    const held = learned && learned.strategy;
    const preset = held && held.presets && held.presets[held.name];
    const source = preset && Object.hasOwn(preset, key) ? (Array.isArray(held.changed) && held.changed.includes(key) ? "own" : `strategy ${held.name}`) : null;
    const [section, name] = key.split(".");
    const bounds = section === "policy" && learned && learned.policy_bounds && Array.isArray(learned.policy_bounds[name]) ? `${learned.policy_bounds[name][0]} to ${learned.policy_bounds[name][1]}` : null;
    return [source, bounds].filter(Boolean).join(" · ") || null;
  }

  const words = (list, id) => (list.find(([key]) => key === id) || [null, null, ""])[2];

  /**
   * @param profile - {order, admit, others}.
   * @returns {string} what the profile does in one line, as queue.py's priority.sentence() words it (285, decision 11).
   */
  const sentence = (profile) => `${words(ORDERS, profile.order)}, ${words(ADMITS, profile.admit)}; ${words(OTHERS, profile.others)}`;

  /**
   * @param ring - {colour, style, width}.
   * @returns {Object} the SVG stroke of the ring preview: {stroke, "stroke-width", "stroke-dasharray"}.
   */
  const stroke = (ring) => ({stroke: COLOUR.test(ring.colour) ? ring.colour : "#888888", "stroke-width": String(Math.min(WIDTHS[1], Math.max(WIDTHS[0], ring.width || 1))),
    ...(DASHES[ring.style] ? {"stroke-dasharray": DASHES[ring.style]} : {})});

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {Object[]} the profiles queue.py lists, each {name, order, admit, others, ring, sentence, preset}; the two
   * presets alone while it lists none.
   */
  function profiles(learned) {
    const listed = learned && Array.isArray(learned.priority_profiles) ? learned.priority_profiles : [];
    return listed.filter((p) => p && typeof p.name === "string").map((p) => ({...p, sentence: sentence(p), preset: PRESETS.includes(p.name)}));
  }

  /**
   * @param draft - the drawer's {name, order, admit, others, ring}.
   * @param original - the name of the profile the drawer opened, null for a new one.
   * @param names - every profile name queue.py lists.
   * @param [listed] - the profiles() queue.py lists; another one wearing the draft's ring colour and line style refuses
   * it (305, decision 9), as queue.py's priority.look_clash() does.
   * @returns {string|null} why the draft cannot be saved, null when it can.
   */
  function draftProblem(draft, original, names, listed = []) {
    if (!NAME.test(draft.name) || draft.name === "normal") {
      return "A name is 1 to 32 letters, digits, space, _ or -, never normal";
    }
    if (draft.name !== original && names.includes(draft.name)) {
      return `A profile ${draft.name} exists already`;
    }
    if (original && PRESETS.includes(original) && draft.name !== original) {
      return "A preset keeps its name";
    }
    if (!COLOUR.test(draft.ring.colour) || !STYLES.includes(draft.ring.style) || !(draft.ring.width >= WIDTHS[0] && draft.ring.width <= WIDTHS[1])) {
      return "The ring needs a #rrggbb colour, a style and a width of 1 to 4 px";
    }
    const clash = listed.find((p) => p.name !== original && p.name !== draft.name && p.ring && p.ring.colour === draft.ring.colour && p.ring.style === draft.ring.style);
    return clash ? `${clash.name} already wears a ${draft.ring.style} ${draft.ring.colour} ring; pick another colour or line style` : null;
  }

  /**
   * @param draft - the drawer's profile.
   * @param original - the name the drawer opened, null for a new profile.
   * @returns {string[]} the `queue.py priority profile set` argv, `--rename` when the name changed.
   */
  function profileArgv(draft, original) {
    const rename = original && draft.name !== original;
    return ["priority", "profile", "set", rename ? original : draft.name, "--order", draft.order, "--admit", draft.admit, "--others", draft.others,
      "--colour", draft.ring.colour, "--style", draft.ring.style, "--width", String(draft.ring.width), ...(rename ? ["--rename", draft.name] : [])];
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {Object[]} the twelve ladder steps in effect order, each {step, on, locked, meaning} (335); today's order
   * while queue.py lists none.
   */
  function ladder(learned) {
    const listed = learned && Array.isArray(learned.priority_ladder) && learned.priority_ladder.length === STEPS.length ? learned.priority_ladder : null;
    return listed || STEPS.map((step) => ({step, on: true, locked: LOCKED.includes(step), meaning: MEANINGS[step]}));
  }

  /**
   * @param rows - ladder() rows.
   * @param from - the soft step dragged.
   * @param to - the soft step it is dropped on.
   * @returns {Object[]} rows with from moved to to's place among the soft steps; locked steps keep their places.
   */
  function moved(rows, from, to) {
    const soft = rows.filter((row) => !row.locked);
    const picked = soft.find((row) => row.step === from);
    if (!picked || from === to || !soft.some((row) => row.step === to)) {
      return rows;
    }
    const rest = soft.filter((row) => row !== picked);
    rest.splice(rest.findIndex((row) => row.step === to) + (soft.indexOf(picked) < soft.findIndex((row) => row.step === to) ? 1 : 0), 0, picked);
    const queue = [...rest];
    return rows.map((row) => (row.locked ? row : queue.shift()));
  }

  const switched = (rows, step) => rows.map((row) => (row.step === step && !row.locked ? {...row, on: !row.on} : row));

  /**
   * @param rows - ladder() rows.
   * @returns {string} the `config set priority_ladder` value: the soft steps in order, `<step>:off` for a switched-off one.
   */
  const ladderText = (rows) => rows.filter((row) => !row.locked).map((row) => (row.on ? row.step : `${row.step}:off`)).join(",");

  const resetText = () => SOFT.join(",");

  /**
   * @param jobs - the waiting rows of state.queue_jobs in queue.py's order.
   * @param rows - ladder() rows, maybe dragged.
   * @param agents - the agent order.
   * @returns {string[]} the ids of jobs in the order the ladder would put them, for the preview before the save: each
   * soft step switched on sorts by its part (jump, move kept by place, hotfix, a leading profile, rank, agent order,
   * queue.py's own place as the order rule), in ladder order.
   */
  function preview(jobs, rows, agents) {
    const place = new Map(jobs.map((job, at) => [job.id, at]));
    const parts = {
      jump: (job) => (job.jump ? 0 : 1), move: (job) => (job.moved ? 0 : 1), hotfix: (job) => (job.class === "hotfix" ? 0 : 1),
      profile: (job) => (job.priority && job.priority.mode !== "normal" ? 0 : 1), rank: (job) => (Number.isFinite(job.prio) ? job.prio : Number.MAX_SAFE_INTEGER),
      agent: (job) => (agents.includes(job.agent) ? agents.indexOf(job.agent) : agents.length), order: (job) => place.get(job.id),
    };
    const on = rows.filter((row) => !row.locked && row.on).map((row) => row.step);
    const key = (job) => [...on.map((step) => parts[step](job)), place.get(job.id)];
    const compare = (a, b) => {
      const left = key(a);
      const right = key(b);
      const at = left.findIndex((value, index) => value !== right[index]);
      return at < 0 ? 0 : left[at] - right[at];
    };
    return [...jobs].sort(compare).map((job) => job.id);
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param now - epoch seconds.
   * @returns {Object|null} the pause mark of the queue head (322): {text, title, until}, ⏸ with the minutes since and
   * the end time of a duration pause; null while the queue runs.
   */
  function pauseMark(learned, now) {
    const held = learned ? learned.paused : null;
    if (!held || typeof held !== "object") {
      return null;
    }
    if (held.malformed) {
      return {text: "⏸ ?", title: "The queue reads as paused: its pause record is malformed; Resume clears it", until: null};
    }
    const minutes = Math.max(0, Math.round((now - held.since) / 60));
    const clock = (epoch) => new Date(epoch * 1000).toTimeString().slice(0, 5);
    const until = typeof held.until === "number" ? held.until : null;
    return {text: `⏸ ${minutes} min${until ? ` · until ${clock(until)}` : ""}`, title: `Paused by ${held.by} since ${clock(held.since)}; Resume lifts it`, until};
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {Object} the pause settings {who, start_now, light, card_rows}, the defaults (1, 0, 0, 0) where unlisted.
   */
  function pauseSettings(learned) {
    const held = learned && learned.pause && typeof learned.pause === "object" ? learned.pause : {};
    return {who: [1, 2, 3].includes(held.who) ? held.who : 1, ...Object.fromEntries(SWITCHES.map(([key]) => [key, held[key] === 1 ? 1 : 0]))};
  }

  /**
   * @param paused - whether the queue is paused.
   * @param hours - the "Pause for…" hours, null for a pause without end.
   * @returns {string[]} the argv the pause control signs: resume while paused, else pause (with --for for a duration).
   */
  const pauseArgv = (paused, hours) => (paused ? ["resume"] : hours ? ["pause", "--for", String(hours)] : ["pause"]);

  const COMMAND_TASK = /^(operator|hotfix)\//;
  const WORKER = /^(?![-\s])[^;\n\r\t]{1,64}$/;

  /**
   * @param {Array<Object>} claims state.claims.
   * @param {Array<string>} order state.agent_order.
   * @param {string} current the task's worker now.
   * @returns {Array<string>} the hub's agent list (323 decision 6): the agent order first, then every claim's agent,
   * each once, without the current worker and without a name the signed shape refuses.
   */
  function assignTargets(claims, order, current) {
    const names = [...(order || []), ...(claims || []).map((claim) => claim.agent)];
    return [...new Set(names.filter((name) => typeof name === "string" && WORKER.test(name) && name !== current))];
  }

  /**
   * @param {string} task the queue job's register task (`queue.parent`), "" for none.
   * @returns {string|null} why the job's task cannot be assigned: none, or a command or hotfix task; null when it can.
   */
  function assignRefusal(task) {
    if (!task) {
      return "the job has no register task";
    }
    return COMMAND_TASK.test(task) ? `${task} is an operator or hotfix task, which keeps its worker` : null;
  }

  const assignChange = (task, worker) => ({task, argv: ["set", task, "--worker", worker]});

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {Object|null} the swap line of Controls (327 decision 5): {line, holding}; line names swap used and the
   * swap-out rate against their lines and the editor against editor_gb, holding the reason that holds every grant ("" below
   * both lines); null while the installed queue.py lists no swap.
   */
  function swapLine(learned) {
    const swap = learned && learned.swap && typeof learned.swap === "object" && learned.swap.lines ? learned.swap : null;
    if (!swap) {
      return null;
    }
    const number = (value, unit) => (typeof value === "number" ? `${value} ${unit}` : "unmeasured");
    const editor = swap.editor ? ` · editor ${swap.editor.gb} GB of ${swap.lines.editor_gb} GB` : "";
    const line = `Swap used ${number(swap.used, "%")} (line ${swap.lines.swap_used_percent} %) · swap-out ${number(swap.rate, "MB/min")} `
      + `(line ${swap.lines.swap_out_mb_min} MB/min, ${swap.lines.swap_out_samples} readings)${editor}`;
    const holding = Array.isArray(swap.holding) && swap.holding.length ? `Holds every new grant: ${swap.holding.join("; ")}; running jobs go on` : "";
    return {line, holding};
  }

  return {STRATEGIES, ORDER_RULES, ORDERS, ADMITS, OTHERS, STYLES, WIDTHS, PRESETS, STEPS, LOCKED, SOFT, MEANINGS, WHO, SWITCHES,
    strategies, strategyLine, origin, sentence, stroke, profiles, draftProblem, profileArgv, ladder, moved, switched, ladderText, resetText, preview, pauseMark, pauseSettings, pauseArgv,
    assignTargets, assignRefusal, assignChange, swapLine};
})();
if (typeof module === "object" && module.exports) {
  module.exports = QueueControls;
}
