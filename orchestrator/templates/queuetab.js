const QueueTab = (() => {
  "use strict";
  const SUBS = [["now", "Now", "bi-play-circle"], ["settings", "Settings", "bi-sliders"], ["learned", "Learned", "bi-mortarboard"]];
  const KEY = "kvb-orchestrator.queue-tab";
  const GROUPS = [
    {id: "band", label: "Load band", meaning: "The machine load the queue aims for: it grants more jobs below the band and holds them above it.",
      fields: [["load_limits.band_low", "Band low %", "Below this average load the queue grants more jobs"], ["load_limits.band_high", "Band high %", "Above this average load it grants no further job"],
        ["budget_percent.cpu", "CPU budget %", "The CPU share all granted jobs may book together"], ["budget_percent.ram", "RAM budget %", "The RAM share all granted jobs may book together"]],
      advanced: [["load_limits.cpu_percent", "Live guard CPU %", "A grant waits while the live CPU load reaches this"], ["load_limits.mem_percent", "Live guard RAM %", "A grant waits while the live RAM use reaches this"],
        ["load_limits.sample_seconds", "Load sample s", "How many seconds one load sample spans"]],
      kinds: [], kindsAdvanced: []},
    {id: "slots", label: "Slots", meaning: "How many jobs of one kind run at once and how much RAM one kind may take.", fields: [], advanced: [],
      kinds: [["slot_limits", "Slot cap", "jobs of this kind at once; empty takes the learned limit"]], kindsAdvanced: [["ram_cap_percent", "RAM cap %", "the RAM share this kind may book"]]},
    {id: "disk", label: "Disk", meaning: "A job starts only while its learned disk need leaves the floor free; the floor lives in the queue config (thresholds_gb) and no passkey change sets it here.",
      fields: [], advanced: [], kinds: [], kindsAdvanced: []},
  ];
  const REASONS = [
    [/^load .*band/, "The machine is busy: its load sits above the band"],
    [/^(?:override held by the live guard|CPU .* reaches the limit|RAM .* reach the limit)/, "The live load is too high right now"],
    [/^waits behind hotfix (\S+)/, "A hotfix goes first: $1"],
    [/^waits in line behind (\S+)/, "Waits its turn behind $1"],
    [/^drained for (\S+)/, "Held while $1 drains the machine"],
    [/slots? taken$|^its .* slot$| slots$/, "Every slot of its kind is taken"],
    [/^disk/, "Not enough free disk"],
    [/^settles/, "Waits a moment after the last grant"],
    [/reserv/, "A slot is reserved for another job"],
    [/^granted on its next poll$/, "Starts at its next poll"],
  ];

  /**
   * @param value - what the browser kept for the sub-tab.
   * @returns the id of a sub-tab of SUBS: value when it names one, else "now", the default.
   */
  function sub(value) {
    return SUBS.some(([id]) => id === value) ? value : SUBS[0][0];
  }

  const field = ([key, label, meaning]) => ({key, label, meaning});

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns per GROUPS entry {id, label, meaning, fields, advanced, disk}: fields and advanced as {key, label, meaning},
   * a per-kind setting once for every learned kind in alphabetical order; disk the learned signatures with a disk need as
   * {kind, signature, need_gb} for the Disk group, else [].
   */
  function groups(learned) {
    const kinds = learned ? Object.keys(learned.kinds).sort() : [];
    const perKind = (specs) => specs.flatMap(([section, label, meaning]) => kinds.map((kind) => ({key: `${section}.${kind}`, label: `${label} ${kind}`, meaning: `${kind}: ${meaning}`})));
    const needs = learned ? learned.signatures.filter((row) => typeof row.need_gb === "number" && row.need_gb > 0).map((row) => ({kind: row.kind, signature: row.signature, need_gb: row.need_gb})) : [];
    return GROUPS.map((group) => ({id: group.id, label: group.label, meaning: group.meaning, fields: [...group.fields.map(field), ...perKind(group.kinds)],
      advanced: [...group.advanced.map(field), ...perKind(group.kindsAdvanced)], disk: group.id === "disk" ? needs : []}));
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns {string} why it stands where it stands in plain words: "Runs now" for a granted job, for a waiting one the
   * plain sentence of the first REASONS pattern its reason matches, its own reason when none does, and "Waits for its
   * grant" without one.
   */
  function reason(job) {
    if (job.status === "active") {
      return "Runs now";
    }
    const text = String(job.reason || "").trim();
    if (!text) {
      return "Waits for its grant";
    }
    for (const [pattern, words] of REASONS) {
      const match = pattern.exec(text);
      if (match) {
        return words.replace("$1", match[1] || "");
      }
    }
    return text;
  }

  /**
   * @param seconds - a job's eta_s, or null.
   * @returns {string} "–" without one, "under 1 min" below a minute, else the whole minutes.
   */
  function eta(seconds) {
    if (typeof seconds !== "number") {
      return "–";
    }
    return seconds < 60 ? "under 1 min" : `${Math.round(seconds / 60)} min`;
  }

  /**
   * @param jobs - state.queue_jobs in grant order, or null.
   * @returns the cards of the Now sub-tab: every running job, then every waiting one, each in the order given, as
   * {id, kind, agent, task, status, eta, reason, detail, startable, headline, command}; detail the raw reason,
   * startable for a waiting job whose Start now (073) is not signed yet, headline and command as headline() gives them.
   */
  function cards(jobs) {
    const rows = jobs || [];
    const pick = (status) => rows.filter((job) => job.status === status);
    return [...pick("active"), ...pick("waiting")].map((job) => ({id: job.id, kind: job.kind, agent: job.agent, task: job.task || "", status: job.status, eta: eta(job.eta_s),
      reason: reason(job), detail: String(job.reason || ""), startable: job.status === "waiting" && !job.override, ...headline(job)}));
  }

  /**
   * @param job - a row of state.queue_jobs, or any {id, title, cmd}.
   * @returns {Object} {headline, command}: the job's title (130) as headline with its command below, or its id
   * as headline and no command for a job without a title, such as one started by hand.
   */
  function headline(job) {
    const title = job && typeof job.title === "string" ? job.title.trim() : "";
    return title ? {headline: title, command: typeof job.cmd === "string" ? job.cmd : ""} : {headline: String(job && job.id ? job.id : ""), command: ""};
  }

  /**
   * @param learned - what `queue.py learned --json` printed.
   * @returns {Object} the one-line summary of each fold of the Learned sub-tab: kinds, signatures and history.
   */
  function summaries(learned) {
    const kinds = Object.values(learned.kinds);
    const runs = kinds.reduce((sum, stats) => sum + (stats.runs || 0), 0);
    const slowest = learned.signatures.reduce((most, row) => Math.max(most, typeof row.minutes === "number" ? row.minutes : 0), 0);
    const failed = learned.history.filter((row) => row.exit !== 0).length;
    const overrides = learned.history.filter((row) => row.override).length;
    return {
      kinds: `${kinds.length} kinds · ${runs} runs learned`,
      signatures: `${learned.signatures.length} signatures · the slowest takes ${Math.round(slowest)} min`,
      history: `${learned.history.length} runs · ${failed} failed · ${overrides} started by override`,
    };
  }

  return {SUBS, KEY, GROUPS, REASONS, sub, groups, reason, eta, cards, headline, summaries};
})();
if (typeof module === "object" && module.exports) {
  module.exports = QueueTab;
}
