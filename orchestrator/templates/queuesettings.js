const QueueSettings = (() => {
  "use strict";
  const GROUPS = [
    {id: "band", label: "Load band", meaning: "The machine load the queue aims for: it grants more jobs below the band and holds them above it.",
      fields: [["load_limits.band_low", "Band low %", "Below this average load the queue grants more jobs"], ["load_limits.band_high", "Band high %", "Above this average load it grants no further job"],
        ["budget_percent.cpu", "CPU budget %", "The CPU share all granted jobs may book together"], ["budget_percent.ram", "RAM budget %", "The RAM share all granted jobs may book together"]],
      advanced: [["load_limits.cpu_percent", "Live guard CPU %", "A grant waits while the live CPU load reaches this"], ["load_limits.mem_percent", "Live guard RAM %", "A grant waits while the live RAM use reaches this"],
        ["load_limits.sample_seconds", "Load sample s", "How many seconds one load sample spans"],
        ["load_limits.light_nice", "Light-run nice", "The nice level, 1 to 19, a light run starts at while the load sits inside the band"],
        ["load_limits.core_ceiling", "Core ceiling %", "The most of the cores a granted job gets, however much headroom the band has"],
        ["load_limits.core_floor", "Core floor", "The fewest cores a granted job gets, however busy the machine is"],
        ["load_limits.temp_cap_c", "Temperature cap °C", "While the CPU package sits at or above this, no further heavy job starts beside a running one"],
        ["load_limits.held_nice", "Jobs nachrangig", "1: held jobs run under nice and idle ionice and yield to your sessions; 0: they run plain"],
        ["load_limits.light_span_c", "Light step °C under cap", "From this many °C under the temperature cap only light kinds start; 0 turns the light step off"],
        ["load_limits.cpu_overbook_percent", "CPU overbooking %", "100 to 150: every CPU limit of the band is booked at this share; RAM keeps its limits"]],
      kinds: [], kindsAdvanced: []},
    {id: "order", label: "Order", meaning: "How the queue lines up jobs past a blocked one; the strategy above sets it with the rest.",
      fields: [["strategy.backfill", "Backfill", "1: a job that fits starts past a blocked one; 0: strict rank, nothing passes a blocked job"]], advanced: [], kinds: [], kindsAdvanced: []},
    {id: "times", label: "Times and logs", meaning: "How long the queue waits, ramps and keeps logs; a change takes effect at the next poll.", fields: [],
      advanced: [["policy.drain_after_minutes", "Drain after min", "How long a drained head lets shorter jobs backfill past it"], ["policy.idle_minutes", "Idle min", "A stall older than this starts its escalation anew"],
        ["policy.ramp_seconds", "Ramp s", "How long a young job's learned share still counts as coming load"], ["policy.admit_seconds", "Admit s", "How long a light run's admission books its RAM"],
        ["policy.log_cap_mb", "Log cap MB", "The most a job log keeps, the newest bytes"], ["policy.log_age_hours", "Log age h", "Job logs of finished jobs go after this"],
        ["policy.override_hours", "Override h", "How long an override holds when no duration is picked"]], kinds: [], kindsAdvanced: []},
    {id: "pause", label: "Pause", meaning: "Who may pause the queue and what still starts while it is paused; only your signed change sets these.",
      fields: [["pause.who", "Who may pause", "1: you alone; 2: you and the chair; 3: any agent"], ["pause.start_now", "Start now passes", "1: a Start now job starts while paused; 0: it waits"],
        ["pause.light", "Light jobs pass", "1: a light job starts while paused; 0: it waits"], ["pause.card_rows", "Card rows pass", "1: a hub card row starts while paused; 0: it waits"]],
      advanced: [], kinds: [], kindsAdvanced: []},
    {id: "slots", label: "Slots", meaning: "How many jobs of one kind run at once and how much RAM one kind may take.", fields: [], advanced: [],
      kinds: [["slot_limits", "Slot cap", "jobs of this kind at once; empty takes the learned limit"]], kindsAdvanced: [["ram_cap_percent", "RAM cap %", "the RAM share this kind may book"]]},
    {id: "disk", label: "Disk", meaning: "A job starts only while its learned disk need leaves the floor free; the floor lives in the queue config (thresholds_gb) and no passkey change sets it here.",
      fields: [], advanced: [], kinds: [], kindsAdvanced: []},
  ];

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

  return {GROUPS, groups};
})();
if (typeof module === "object" && module.exports) {
  module.exports = QueueSettings;
}
