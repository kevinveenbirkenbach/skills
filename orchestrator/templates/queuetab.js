const QueueTab = (() => {
  "use strict";
  const SUBS = [["now", "Now", "bi-play-circle"], ["settings", "Controls", "bi-sliders"]];
  const ACTIONS = [
    {verb: "jump", label: "Jump to position 1", icon: "bi-chevron-bar-up", hint: "Jump: moves ahead of every waiting job; it still waits for the band, the limits and its line"},
    {verb: "override", label: "Start now", icon: "bi-lightning-charge", hint: "Start now: starts at the next poll past the band, slots, reservations, rank and its line; the live guard, the memory stage and the disk still hold it"},
    {verb: "barrier", label: "Barrier", icon: "bi-sign-stop", hint: "Barrier: no job behind it starts first, not by backfill, rank, hotfix, agent order or aging; ends when it starts"},
  ];
  const DURATIONS = [["1h", "1 h", 1], ["4h", "4 h", 4], ["24h", "24 h", 24], ["7d", "7 d", 168], ["permanent", "permanent", null]];
  const DEFAULT_DURATION = "24h";
  const FIELDS = [["cpu", "CPU", "%", 100], ["ram", "RAM", "%", 100], ["disk", "Disk", "GB", null]];
  const CORE_FIELDS = [["cores_min", "Min cores"], ["cores_max", "Max cores"]];
  const TABLE_FIELDS = [["slots", "Slots"], ["ram", "RAM %"], ["cpu", "CPU %"]];
  const SLOT_MAX = 12;
  const SYMBOLS = {override: {icon: "bi-hand-index-thumb", label: "override"}, learned: {icon: "bi-mortarboard", label: "learned"}};
  const KEY = "kvb-orchestrator.queue-tab";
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
  const CAROUSEL = [["off", "Off"], ["slow", "Slow"], ["normal", "Normal"]];
  const CAROUSEL_KEY = "kvb-orchestrator.queue-carousel";
  const CAROUSEL_MS = {off: null, slow: 6000, normal: 3000};
  const RESOURCES = [["cpu_percent", "CPU"], ["ram_bytes", "RAM"], ["disk_bytes", "Disk"]];
  const CLOSE_SHARE = 0.05;
  const GIGA = 1e9;
  const EDGE_PX = 2;
  const REASON_MAX = 300;
  const TAIL_MS = 2000;
  const UNSAFE = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu;
  const REASONS = [
    [/^load .*band/, "The machine is busy: its load sits above the band"],
    [/^package (\d+) °C reaches the cap (\d+) °C/, "🌡️ CPU at $1 °C, cap $2 °C", true],
    [/^(?:override held by the live guard|CPU .* reaches the limit|RAM .* reach the limit)/, "The live load is too high right now", true],
    [/^waits behind absolute (\S+) \((.+)\)$/, "Absolute priority goes first: $1 ($2)"],
    [/^waits behind hotfix (\S+)/, "A hotfix goes first: $1"],
    [/^waits in line behind (\S+)/, "Waits its turn behind $1"],
    [/^drained for (\S+)/, "Held while $1 drains the machine", true],
    [/slots? taken$|^its .* slot$| slots$/, "Every slot of its kind is taken"],
    [/^disk/, "Not enough free disk"],
    [/^settles/, "Waits a moment after the last grant"],
    [/reserv/, "A slot is reserved for another job"],
    [/^granted on its next poll$/, "Starts at its next poll"],
    [/^held by barrier (\S+)/, "held by barrier $1", true],
  ];
  const ETA_SOURCES = {own: "the median of its own command's last 5 or more runs", "own-few": "the median of its own command's 1 to 4 runs",
    kind: "the median of its kind's runs", all: "the median of every finished job"};
  const BAR_WORDS = {waited: "Waited", wait: "Expected wait until start", ran: "Ran", left: "Remaining", over: "Past its ETA"};
  const MINI = ["face", "title", "dot", "bar", "reason", "start"];
  const DOTS = {running: "Running", waiting: "Waiting", done: "Finished"};
  const AREAS = {strip: "Queue strip", cards: "Queue cards"};
  const MOTION_MS = 900;
  const MOTION_STALE_MS = 60000;
  const ASK_TIMEOUT_MS = 60000;
  const ASK_POLL_MS = 2000;
  const STEPS = [
    [/^hotfix first$/, "hotfix", () => "It is a hotfix, and hotfixes go first; whether a task is a hotfix stays its agent's call."],
    [/^aged: waited past (\S+) h/, "aged", (m) => `It waited past ${m[1]} h, so it goes ahead of every ranked job.`],
    [/^rank (-?\d+)(?:, (\d+) h waited: (-?\d+))?$/, "rank", (m) => `Its task ranks ${m[1]}${m[2] ? `, less ${m[2]} h waited: ${m[3]}` : ""}; a lower number goes first.`],
    [/^unranked(?:, (\d+) h waited: (-?\d+))?$/, "rank", (m) => `Its task has no rank, so it comes after the ranked tasks${m[1] ? `, less ${m[1]} h waited: ${m[2]}` : ""}.`],
    [/^agent order (\d+)$/, "agent", (m, job) => `Its agent ${job.agent || "?"} stands at place ${Number(m[1]) + 1} of the agent order.`],
    [/^arrival (\d+)$/, "arrival", (m) => `It arrived as queue job ${m[1]}; among equals the earlier one goes first.`],
    [/^moved before (\S+)$/, "move", (m) => `A move pins it before ${m[1]}.`],
    [/^jumped to the front$/, "jump", () => "A jump put it at the front."],
    [/^line (\S+) behind (\S+)$/, "line", (m) => `Its worktree line ${m[1]} runs one job at a time: it waits behind ${m[2]}.`],
  ];
  const CONTROLS = {hotfix: "task", rank: "prio", agent: "agent", arrival: "move", move: "move", line: "job"};
  const PRIORITY = [
    {mode: "absolute", label: "Absolute", mark: "🔒", icon: "bi-lock", hint: "Absolute: every other job but a light one waits behind its jobs for their whole run"},
    {mode: "flexible", label: "Flexible", mark: "🔀", icon: "bi-shuffle", hint: "Flexible: its jobs lead the order and reserve their share; the others backfill while the band has room"},
    {mode: "normal", label: "Normal", mark: "", icon: "bi-dash-circle", hint: "Normal: no priority; its jobs keep their plain rank"},
  ];
  const PRIORITY_SCOPES = ["agent", "kind", "subkind"];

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

  const reasonOf = (text) => REASONS.map(([pattern, words, hold]) => [pattern.exec(text), words, Boolean(hold)]).find(([match]) => match) || null;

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
    const found = reasonOf(text);
    return found ? found[1].replace("$1", found[0][1] || "").replace("$2", found[0][2] || "") : text;
  }

  /** @returns {boolean} whether a waiting job is held: the REASONS entry its reason reads by marks a hold, for Row and Clock alike. */
  const held = (job) => job.status === "waiting" && Boolean((reasonOf(String(job.reason || "").trim()) || [])[2]);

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

  const placeOf =(job) => (typeof job.position === "number" ? job.position : Infinity);

  /**
   * @param jobs - state.queue_jobs in grant order, or null.
   * @returns the cards of the Now sub-tab in one row: every running job in the order given, then every waiting one by
   * its queue position (240), as {id, kind, agent, task, status, eta, reason, detail, startable, headline, command,
   * position, band, bars}; detail the raw reason, startable for a waiting job whose Start now (073) is not signed yet,
   * headline and command as headline() gives them, position the job's list position (null while it runs), band its
   * class, bars as bars() gives them.
   */
  function cards(jobs) {
    const rows = jobs || [];
    const running = rows.filter((job) => job.status === "active");
    const waiting = rows.filter((job) => job.status === "waiting").map((job, index) => [job, index]).sort(([a, i], [b, j]) => placeOf(a) - placeOf(b) || i - j).map(([job]) => job);
    return [...running, ...waiting].map((job) => ({id: job.id, kind: job.kind, agent: job.agent, task: job.task || "", status: job.status, eta: eta(job.eta_s),
      reason: reason(job), detail: String(job.reason || ""), startable: job.status === "waiting" && !job.override, ...headline(job),
      position: job.status === "waiting" && typeof job.position === "number" ? job.position : null, band: job.class || "", bars: bars(job)}));
  }

  /**
   * @param card - a card of cards().
   * @param job - its row of state.queue_jobs.
   * @param now - epoch seconds.
   * @param waiting - how many waiting cards the row holds.
   * @returns {Object} the six parts of a mini card (299), MINI in order: face the agent, title the headline, dot
   * {state, label, priority} with state running, waiting or done and label its place in words, bar bar(job, now),
   * reason {text, full} with full the plain and the raw reason, start whether Start now shows: only a waiting job's.
   */
  function mini(card, job, now, waiting) {
    const state = card.status === "active" ? "running" : card.status === "waiting" ? "waiting" : "done";
    const mark = priorityBadge(job);
    return {face: card.agent || "", title: card.headline, dot: {state, label: state === "waiting" ? `${DOTS[state]}: ${badge(card, waiting).title}` : DOTS[state], priority: mark ? mark.mode : ""},
      bar: bar(job, now), reason: {text: card.reason, full: card.detail && card.detail !== card.reason ? `${card.reason}: ${card.detail}` : card.reason}, start: state === "waiting"};
  }

  /**
   * @param card - a card of cards().
   * @param job - its row of state.queue_jobs.
   * @param now - epoch seconds.
   * @param waiting - how many waiting cards the row holds.
   * @param clockOf - (epoch seconds) => the local clock time it reads.
   * @returns {string[]} the lines of a mini card's tooltip (299): headline, command, place with priority and barrier,
   * kind, task and agent, queued, running since and ETA, each known need against free, the reason with its raw form;
   * empty lines left out.
   */
  function tip(card, job, now, waiting, clockOf) {
    const t = times(job, now);
    const mark = priorityBadge(job);
    const join = (parts) => parts.filter((part) => part).join(" · ");
    return [card.headline, card.command,
      join([badge(card, waiting).title, mark ? mark.title : "", job.barrier ? "Barrier: no job behind it starts first" : ""]),
      join([card.kind ? `Kind ${card.kind}` : "", card.task ? `Task ${card.task}` : "", card.agent ? `Agent ${card.agent}` : ""]),
      join([t.queued === null ? "" : `Queued ${clockOf(t.queued)}`, t.since === null ? "" : `Running since ${clockOf(t.since)}`, t.end === null ? "" : `${t.approx ? "≈ " : ""}ETA ${clockOf(t.end)}`]),
      ...card.bars.filter((entry) => entry.tone !== "unknown").map((entry) => entry.text), mini(card, job, now, waiting).reason.full].filter((line) => line);
  }

  /**
   * @param memo - the memo motion() gave at the strip's last render, or null before its first.
   * @param entries - this render's {id, ...} in order, such as {id, card, job}.
   * @param nowMs - epoch milliseconds.
   * @param calm - whether the hub runs with reduced motion.
   * @returns {Object} {memo, arrive, leave} of the strip's motion (300): memo for the next call; arrive maps the id of
   * each entry that came less than MOTION_MS ago to the ms its arrival has played; leave lists {entry, index, played}
   * for each entry that left less than MOTION_MS ago, index its place at its last render. Nothing moves at the first
   * render, after MOTION_STALE_MS without one, or while calm.
   */
  function motion(memo, entries, nowMs, calm) {
    if (!memo || calm || nowMs - memo.at > MOTION_STALE_MS) {
      return {memo: {at: nowMs, shown: entries, arrived: {}, left: []}, arrive: {}, leave: []};
    }
    const ids = new Set(entries.map((entry) => entry.id));
    const before = new Set(memo.shown.map((entry) => entry.id));
    const fresh = (at) => nowMs - at < MOTION_MS;
    const arrived = Object.fromEntries(entries.filter((entry) => !before.has(entry.id) || Object.hasOwn(memo.arrived, entry.id))
      .map((entry) => [entry.id, before.has(entry.id) ? memo.arrived[entry.id] : nowMs]).filter(([, at]) => fresh(at)));
    const left = [...memo.left.filter((gone) => !ids.has(gone.entry.id) && fresh(gone.at)),
      ...memo.shown.map((entry, index) => ({entry, index, at: nowMs})).filter((gone) => !ids.has(gone.entry.id))];
    return {memo: {at: nowMs, shown: entries, arrived, left}, arrive: Object.fromEntries(Object.entries(arrived).map(([id, at]) => [id, nowMs - at])),
      leave: left.map((gone) => ({entry: gone.entry, index: gone.index, played: nowMs - gone.at}))};
  }

  /**
   * @param card - a card of cards().
   * @param waiting - how many waiting cards the row holds.
   * @returns {Object} {text, title}: "▶" for a running job, "#n" for a waiting one at queue position n, "#–" without
   * one; title "Position n of m in the queue" for a waiting job.
   */
  function badge(card, waiting) {
    if (card.status === "active") {
      return {text: "▶", title: "Running now, ahead of every waiting job"};
    }
    const place = card.position === null ? "–" : String(card.position);
    return {text: `#${place}`, title: `Position ${place} of ${waiting} in the queue`};
  }

  /**
   * @param need - what a job books of one resource, or null.
   * @param free - what the host has free of it, or null.
   * @returns {Object} {delta, tone}: delta free less need; tone "short" when less is free than the job needs, "close"
   * while the headroom stays under CLOSE_SHARE of the need, "room" above it, "unknown" without both numbers.
   */
  function delta(need, free) {
    if (typeof need !== "number" || typeof free !== "number") {
      return {delta: null, tone: "unknown"};
    }
    const gap = free - need;
    return {delta: gap, tone: gap < 0 ? "short" : gap < CLOSE_SHARE * need ? "close" : "room"};
  }

  const finite = (value) => typeof value === "number" && Number.isFinite(value);

  /**
   * @param job - a row of state.queue_jobs with its times (248), or one without them.
   * @param now - epoch seconds.
   * @returns {Object} {queued, since, start, end, approx, tip}: queued its enqueued, since its granted while it runs,
   * start when it started or is expected to start (now plus start_eta_s), end start plus run_s, each epoch seconds or
   * null; approx for an ETA from a fallback source (≈, decision 3); tip names the ETA's source, "" without an ETA.
   */
  function times(job, now) {
    const running = job.status === "active";
    const since = running && finite(job.granted) ? job.granted : null;
    const start = running ? since : finite(job.start_eta_s) ? now + job.start_eta_s : null;
    const end = start !== null && finite(job.run_s) ? start + job.run_s : null;
    const source = Object.hasOwn(ETA_SOURCES, job.eta_source) ? job.eta_source : null;
    return {queued: finite(job.enqueued) ? job.enqueued : null, since, start, end, approx: end !== null && source !== "own",
      tip: end === null ? "" : `${source === "own" ? "ETA" : "≈ ETA"}: ${ETA_SOURCES[source] || "no source named"}`};
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @param now - epoch seconds.
   * @returns {Object} {parts, text}: the time bar on the card's own scale (248, decision 4), 0 % at queued, 100 % at the
   * expected end; parts [{part, share}] in order, share in percent with one decimal: a waiting job waited and wait (until
   * its expected start), the rest of the bar its run; a running one waited, ran and left; past its end waited, ran (until
   * the end) and over, scaled to now; without an expected end waited alone; [] without queued. text reads the parts out.
   */
  function bar(job, now) {
    const t = times(job, now);
    if (t.queued === null) {
      return {parts: [], text: "No times from the queue"};
    }
    const turned = job.status === "active" ? (t.since ?? now) : now;
    let spans = [["waited", turned - t.queued]];
    if (t.end !== null && job.status !== "active") {
      spans = [...spans, ["wait", t.start - now]];
    } else if (t.end !== null) {
      spans = [...spans, ...(now > t.end ? [["ran", t.end - turned], ["over", now - t.end]] : [["ran", now - turned], ["left", t.end - now]])];
    }
    const kept = spans.map(([part, seconds]) => [part, Math.max(0, seconds)]);
    const scale = job.status === "active" || t.end === null ? kept.reduce((sum, [, seconds]) => sum + seconds, 0) : t.end - t.queued;
    return {parts: kept.map(([part, seconds]) => ({part, share: scale > 0 ? Math.round((1000 * seconds) / scale) / 10 : part === "waited" ? 100 : 0})),
      text: kept.map(([part, seconds]) => `${BAR_WORDS[part]} ${eta(seconds)}`).join(", ")};
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @param now - epoch seconds.
   * @returns {Object|null} the ring of a running card's action slot (248, decision 5): {percent, over, spin}; percent
   * ran ÷ (ran + remaining), rounded; past the ETA 100 with over; without an ETA spin and percent null; null for a job
   * that does not run.
   */
  function ring(job, now) {
    if (job.status !== "active") {
      return null;
    }
    const t = times(job, now);
    if (t.since === null || t.end === null) {
      return {percent: null, over: false, spin: true};
    }
    if (now > t.end) {
      return {percent: 100, over: true, spin: false};
    }
    const ran = Math.max(0, now - t.since);
    const left = t.end - now;
    return {percent: ran + left > 0 ? Math.round((100 * ran) / (ran + left)) : 100, over: false, spin: false};
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns {Array} the sort keys of its trace as numbered plain sentences (249, decision 3), in the trace's order:
   * {n, key, text, raw, control, target}; key a STEPS key, control what a click opens (CONTROLS: task, prio, agent,
   * move, job, or null), target the agent, task or job it opens; [] without a trace. Steps that name no sort key,
   * such as the fit of the current pass, stay out.
   */
  function steps(job) {
    const found = [];
    for (const raw of Array.isArray(job.trace) ? job.trace : []) {
      const hit = STEPS.map(([pattern, key, words]) => [pattern.exec(String(raw)), key, words]).find(([match]) => match);
      if (hit) {
        const [match, key, words] = hit;
        const control = CONTROLS[key] || null;
        const target = {task: job.task, prio: job.task, agent: job.agent, move: job.id, job: key === "line" ? match[2] : null}[control] ?? null;
        found.push({n: found.length + 1, key, text: words(match, job), raw: String(raw), control, target});
      }
    }
    return found;
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns {Object} the keys its trace names: {hotfix, aged, jumped, score (task rank less hours waited, null
   * unranked), agent (index, null outside the agent order), arrival, moved (the id it is pinned before), line (the id
   * it waits behind in its worktree line)}, each null or false when the trace lacks it.
   */
  function keysOf(job) {
    const keys = {hotfix: false, aged: false, jumped: false, score: null, agent: null, arrival: null, moved: null, line: null};
    for (const raw of Array.isArray(job.trace) ? job.trace : []) {
      const step = String(raw);
      let match;
      if (step === "hotfix first") {
        keys.hotfix = true;
      } else if (step.startsWith("aged:")) {
        keys.aged = true;
      } else if (step === "jumped to the front") {
        keys.jumped = true;
      } else if ((match = /^(?:rank (-?\d+)|unranked)(?:, \d+ h waited: (-?\d+))?$/.exec(step))) {
        keys.score = match[2] !== undefined ? Number(match[2]) : match[1] !== undefined ? Number(match[1]) : null;
      } else if ((match = /^agent order (\d+)$/.exec(step))) {
        keys.agent = Number(match[1]);
      } else if ((match = /^arrival (\d+)$/.exec(step))) {
        keys.arrival = Number(match[1]);
      } else if ((match = /^moved before (\S+)$/.exec(step))) {
        keys.moved = match[1];
      } else if ((match = /^line \S+ behind (\S+)$/.exec(step))) {
        keys.line = match[1];
      }
    }
    return keys;
  }

  /**
   * @param ahead - a waiting row listed before job.
   * @param job - a waiting row of state.queue_jobs.
   * @returns {Object} {key, text}: the first sort key that puts ahead first, in the queue's order: jump, the worktree
   * line, a move pin, hotfix, aging, task rank less hours waited, agent order, arrival; else the grant order itself.
   */
  function deciding(ahead, job) {
    const a = keysOf(ahead);
    const b = keysOf(job);
    const earlier = (x, y) => x !== null && (y === null || x < y);
    const rules = [
      ["jump", a.jumped && !b.jumped, "it jumped to the front"],
      ["line", b.line === ahead.id, "it holds the worktree line this job waits in"],
      ["move", a.moved !== null, `a move pins it before ${a.moved}`],
      ["hotfix", a.hotfix && !b.hotfix, "it is a hotfix"],
      ["aged", a.aged && !b.aged, "it waited past the aging limit"],
      ["rank", earlier(a.score, b.score), `its task ranks ${a.score} against ${b.score === null ? "no rank" : b.score}`],
      ["agent", a.score === b.score && earlier(a.agent, b.agent), `its agent stands at place ${a.agent + 1} of the agent order`],
      ["arrival", a.score === b.score && a.agent === b.agent && earlier(a.arrival, b.arrival), `it arrived earlier, as queue job ${a.arrival}`],
    ];
    const hit = rules.find(([, holds]) => holds);
    return hit ? {key: hit[0], text: hit[2]} : {key: "order", text: "the queue's grant order puts it first"};
  }

  /**
   * @param job - a waiting row of state.queue_jobs.
   * @param jobs - state.queue_jobs in grant order.
   * @returns {Object} the sheet's Why here (249, decision 3): {steps, ahead, now}; steps as steps() gives them, ahead
   * each waiting job listed before it as {id, headline, position, key, text} with deciding()'s key, now {text, raw}: what
   * it waits for in plain words and as queue.py says it.
   */
  function why(job, jobs) {
    const rows = (jobs || []).filter((row) => row.status === "waiting");
    const at = rows.findIndex((row) => row.id === job.id);
    const ahead = at < 0 ? [] : rows.slice(0, at);
    return {steps: steps(job), ahead: ahead.map((row) => ({id: row.id, headline: headline(row).headline, position: typeof row.position === "number" ? row.position : null, ...deciding(row, job)})),
      now: {text: reason(job), raw: String(job.reason || "")}};
  }

  /**
   * @param nowMs - Date.now() when the passkey signed it.
   * @returns {Object} the record of a Start now the hub has not shown yet (249, decision 2): {at, jobs}, jobs the
   * runner job ids the hub answered with.
   */
  const ask = (nowMs) => ({at: nowMs, jobs: []});

  /**
   * @param record - ask() of the job, or null.
   * @param job - its row of state.queue_jobs, or null once it left the list.
   * @param nowMs - Date.now().
   * @returns {string|null} "asked" while the override neither shows nor timed out, "signed" once the row carries it,
   * "started" once it runs or left the list, "expired" past ASK_TIMEOUT_MS; null without a record.
   */
  function askState(record, job, nowMs) {
    if (!record) {
      return null;
    }
    if (!job || job.status !== "waiting") {
      return "started";
    }
    if (job.override) {
      return "signed";
    }
    return nowMs - record.at >= ASK_TIMEOUT_MS ? "expired" : "asked";
  }

  /**
   * @param record - an expired ask().
   * @param runnerJobs - state.jobs, the hub's runner jobs.
   * @param runnerDown - state.runner_down.
   * @returns {string} why no override showed within ASK_TIMEOUT_MS, for the toast: a refused or failed runner job with
   * the last line of its output, a runner that is down or has not picked it up, one that still runs it, or one that
   * ran it while the queue lists no override.
   */
  function askCause(record, runnerJobs, runnerDown) {
    const mine = (runnerJobs || []).filter((job) => record.jobs.includes(job.id));
    const broken = mine.find((job) => job.status === "refused" || job.status === "failed");
    if (broken) {
      const last = String(broken.output || "").trim().split("\n").pop();
      return `The runner ${broken.status} queue.py override${last ? `: ${last}` : ""}`;
    }
    if (!mine.length) {
      return "The hub holds no runner job for this Start now";
    }
    if (mine.some((job) => job.status === "queued")) {
      return runnerDown ? "The host runner is down: nobody picked up the signed override" : "The host runner has not picked up the signed override yet";
    }
    if (mine.some((job) => job.status === "running")) {
      return "queue.py override still runs on the host";
    }
    return "queue.py override ran, but the queue lists no override for the job";
  }

  /**
   * @param key - a RESOURCES key.
   * @param value - an amount of it, or null.
   * @returns {string} CPU in whole percent, RAM and disk in GB with one decimal, "–" without a number.
   */
  function amount(key, value) {
    if (typeof value !== "number") {
      return "–";
    }
    const shown = key === "cpu_percent" ? `${Math.round(Math.abs(value))} %` : `${(Math.abs(value) / GIGA).toFixed(1).replace(/\.0$/, "")} GB`;
    return value < 0 ? `−${shown}` : shown;
  }

  /**
   * @param job - a row of state.queue_jobs with needs and free (240), or without them.
   * @returns {Array} per RESOURCES entry {key, label, need, free, delta, tone, text}: the amounts as amount() shows
   * them and delta()'s tone; text the one line its bar reads out.
   */
  function bars(job) {
    const needs = (job && job.needs) || {};
    const free = (job && job.free) || {};
    return RESOURCES.map(([key, label]) => {
      const found = delta(needs[key], free[key]);
      const shown = {need: amount(key, needs[key]), free: amount(key, free[key]), delta: amount(key, found.delta)};
      return {key, label, ...shown, tone: found.tone, text: `${label}: needs ${shown.need}, ${shown.free} free, ${shown.delta} left`};
    });
  }

  /**
   * @param row - cards() of the row.
   * @returns {Object|null} the waiting card first in line, null while none waits.
   */
  const next = (row) => row.find((card) => card.status === "waiting") || null;

  /**
   * @param dragged - the card the operator drags.
   * @param target - the card it is dropped on.
   * @returns {string[]|null} the queue.py argv `move <id> --before <id>` for two different waiting cards of one band,
   * else null: a drop elsewhere signs nothing.
   */
  function moveArgv(dragged, target) {
    const fits = dragged && target && dragged.id !== target.id && dragged.status === "waiting" && target.status === "waiting" && dragged.band === target.band;
    return fits ? ["move", dragged.id, "--before", target.id] : null;
  }

  /**
   * @param id - a waiting job's id.
   * @param text - the reason the operator typed.
   * @returns {string[]|null} the queue.py argv `cancel <id> --operator --reason <reason>` with the reason on one line,
   * without control or direction marks and leading dashes, cut to REASON_MAX; null while nothing is left of it.
   */
  function cancelArgv(id, text) {
    const reason = String(text || "").replace(UNSAFE, " ").replace(/\s+/g, " ").replace(/^[\s-]+/, "").slice(0, REASON_MAX).trim();
    return reason ? ["cancel", id, "--operator", "--reason", reason] : null;
  }

  /**
   * @param value - what the browser kept for the carousel.
   * @returns {string} value when it names a CAROUSEL mode, else "off", the default.
   */
  const carousel = (value) => (CAROUSEL.some(([id]) => id === value) ? value : CAROUSEL[0][0]);

  /**
   * @param mode - a CAROUSEL mode.
   * @param hold - {hover, focus, sheet, reduced}: the pointer is over the row, a card has the focus, a sheet is open,
   * the browser asks for reduced motion.
   * @returns {number|null} the milliseconds until the row glides one card on, null while it stands still: off, or any
   * hold.
   */
  function glide(mode, hold) {
    const ms = CAROUSEL_MS[carousel(mode)];
    return ms && !hold.hover && !hold.focus && !hold.sheet && !hold.reduced ? ms : null;
  }

  /**
   * @param left - the row's scrollLeft.
   * @param view - its clientWidth.
   * @param total - its scrollWidth.
   * @param step - one card's width with its gap.
   * @returns {number} the scrollLeft one card on, or 0 from the end, so the row loops.
   */
  const nextLeft = (left, view, total, step) => (left + view >= total - EDGE_PX ? 0 : Math.min(left + step, total - view));

  /**
   * @param left - the row's scrollLeft.
   * @param view - its clientWidth.
   * @param total - its scrollWidth.
   * @returns {Object} {before, beyond}: whether cards lie left or right of the view, which shows the fade and button.
   */
  const edges = (left, view, total) => ({before: left > EDGE_PX, beyond: left + view < total - EDGE_PX});

  /**
   * @param top - the tail box's scrollTop.
   * @param view - its clientHeight.
   * @param total - its scrollHeight.
   * @returns {boolean} whether the box shows its end, so new lines keep it there; false once the operator scrolled up.
   */
  const following = (top, view, total) => top + view >= total - EDGE_PX;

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
   * @param job - a row of state.queue_jobs.
   * @returns {Array} the [term, value] rows of its detail sheet (215) in order: title, kind, agent, task, workdir, need,
   * waited, ETA, the reason in plain words and its raw form, and the log path only for a row that names one; "–" for a
   * field the row leaves empty.
   */
  function details(job) {
    const word = (value) => (value === null || value === undefined || value === "" ? "–" : String(value));
    return [["Title", headline(job).headline], ["Kind", word(job.kind)], ["Agent", word(job.agent)], ["Task", word(job.task)], ["Workdir", word(job.workdir)],
      ["Need", typeof job.need_gb === "number" ? `${job.need_gb} GB` : "–"], ["Waited", eta(job.waited_s)], ["ETA", eta(job.eta_s)], ["Reason", reason(job)],
      ["Raw reason", word(job.reason)], ...(job.log ? [["Log", String(job.log)]] : [])];
  }

  /**
   * @param jobs - state.queue_jobs, or null.
   * @returns {string} the head strip's line (259): "Outside the queue: <n> % CPU" with the first row's outside_cpu, the
   * host CPU the queue does not control; "" while no row carries one.
   */
  function outside(jobs) {
    const row = (jobs || []).find((job) => typeof job.outside_cpu === "number" && Number.isFinite(job.outside_cpu));
    return row ? `Outside the queue: ${Math.round(row.outside_cpu)} % CPU` : "";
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

  /**
   * @param verb - one of ACTIONS' verbs.
   * @param selected - the ids the operator ticked, in any order.
   * @param jobs - state.queue_jobs in grant order.
   * @param lift - for a barrier: lift it instead of setting it.
   * @returns {string[]|null} the queue.py argv of the batch (265): the verb, then every ticked id still waiting in grant
   * order, so the jobs keep their order; `--lift` last for a lifted barrier; null when none of them waits.
   */
  function batchArgv(verb, selected, jobs, lift) {
    const picked = new Set(selected);
    const ids = (jobs || []).filter((job) => job.status === "waiting" && picked.has(job.id)).map((job) => job.id);
    return ids.length ? [verb, ...ids, ...(verb === "barrier" && lift ? ["--lift"] : [])] : null;
  }

  /**
   * @param record - an override record of queue.py, or null.
   * @returns {string} "override" for a value an override sets, else "learned" (270, decision 9).
   */
  function symbol(record) {
    return record ? "override" : "learned";
  }

  /**
   * @param record - an override record, or null.
   * @param now - epoch seconds.
   * @returns {string} the hub tooltip of the value's symbol: scope, who set it and its expiry, or that the queue learned it.
   */
  function tooltip(record, now) {
    if (!record) {
      return "Learned: the queue sets this value from the jobs' own runs";
    }
    const scope = record.job ? `job ${record.job}` : record.repository ? `${record.scope} in ${record.repository}` : record.scope;
    return `Override of ${scope}, set by ${record.by || "?"}, ${expiry(record.expires, now)}`;
  }

  /**
   * @param expires - epoch seconds an override ends, or null.
   * @param now - epoch seconds.
   * @returns {string} "permanent", "expired", or "ends in <n> min|h|d".
   */
  function expiry(expires, now) {
    if (typeof expires !== "number") {
      return "permanent";
    }
    const left = expires - now;
    if (left <= 0) {
      return "expired";
    }
    const [size, unit] = left < 3600 ? [60, "min"] : left < 86400 ? [3600, "h"] : [86400, "d"];
    return `ends in ${Math.max(1, Math.round(left / size))} ${unit}`;
  }

  /**
   * @param values - numbers oldest first.
   * @param width - the sparkline's width.
   * @param height - its height.
   * @returns {string} the points of a polyline of the values scaled into width × height, "" for fewer than two.
   */
  function trend(values, width, height) {
    const found = (values || []).filter((value) => typeof value === "number" && Number.isFinite(value));
    if (found.length < 2) {
      return "";
    }
    const top = Math.max(...found, 1e-9);
    return found.map((value, at) => `${Math.round((at / (found.length - 1)) * width)},${Math.round(height - (value / top) * height)}`).join(" ");
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param now - epoch seconds.
   * @returns the rows of the one Controls table (270, decision 6), one per kind and subkind of its table:
   * {kind, base, runs, source, open, cells: {slots, ram, cpu: {learned, override, effective, symbol, tip, trend}}, history};
   * trend the per-run values of the row's own window (slots none), history the weighted runs newest first; [] without a table.
   */
  function controlRows(learned, now) {
    const rows = learned && Array.isArray(learned.table) ? learned.table : [];
    return rows.map((row) => ({kind: row.kind, base: row.base, runs: row.runs, source: row.source || "–",
      cells: Object.fromEntries(TABLE_FIELDS.map(([field]) => {
        const value = row[field] || {};
        return [field, {learned: value.learned ?? null, override: value.override || null, effective: value.effective ?? null, symbol: symbol(value.override), tip: tooltip(value.override, now),
          trend: field === "slots" ? [] : (row.history || []).map((run) => run[field])}];
      })),
      history: [...(row.history || [])].reverse()}));
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param now - epoch seconds.
   * @returns the Overrides section's rows (270, decision 9): {id, scope, field, value, learned, expiry, by}, [] without any.
   */
  function overrideRows(learned, now) {
    const rows = learned && Array.isArray(learned.overrides) ? learned.overrides : [];
    return rows.map((record) => ({id: record.id, scope: record.job ? `${record.scope} · job ${record.job}` : record.repository ? `${record.scope} · ${record.repository}` : record.scope,
      field: record.field, value: record.value, learned: record.learned ?? null, expiry: expiry(record.expires, now), by: record.by || "–"}));
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns {string} the scope a value of the job defaults to (270, decision 8): the layer that supplies it now, kind for
   * a kind-level value or none learned, subkind for every narrower layer once the job names a subkind.
   */
  function defaultScope(job) {
    const learning = job && job.learning;
    return learning && learning.subkind && learning.source && learning.source !== "kind" ? "subkind" : "kind";
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns the sliders of its card (270, decision 8): CPU, RAM, Disk, then the Kind's parallel slots, then the min
   * and max of its core span from 1 up to the online cores for a row with an effective span, each {field, label, unit, min, max, step, learned, effective,
   * override, symbol, scopes}; [] for a job without learning.
   */
  function sliders(job) {
    const values = job && job.learning ? job.learning.values : null;
    if (!values) {
      return [];
    }
    const one = (field, label, unit, max, scopes) => {
      const value = values[field] || {};
      const effective = value.effective ?? value.learned ?? 0;
      return {field, label, unit, max: max ?? Math.max(10, Math.ceil(effective * 2)), learned: value.learned ?? null, effective, override: value.override || null, symbol: symbol(value.override), scopes};
    };
    const stepped = (spec, step, min) => ({...spec, step, min});
    const spans = CORE_FIELDS.filter(([field]) => field in values && values[field].effective !== null)
      .map(([field, label]) => stepped(one(field, label, "cores", job.learning.cores.online, ["kind", "subkind", "job"]), 1, 1));
    return [...FIELDS.map(([field, label, unit, max]) => stepped(one(field, label, unit, max, ["kind", "subkind", "job"]), 0.5, 0)), stepped(one("slots", "Slots", "", SLOT_MAX, ["kind", "subkind"]), 1, 0), ...spans];
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns {string} the Cores row's head: the cores a running job holds of the online ones, "–" for a count queue.py
   * sends as null; "Cores –" for a row without learning or without its cores.
   */
  function coresText(job) {
    if (!job.learning || !job.learning.cores) {
      return "Cores –";
    }
    const shown = (count) => (count === null ? "–" : count);
    return `Cores ${shown(job.learning.cores.granted)} of ${shown(job.learning.cores.online)}`;
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @param scope - kind, subkind or job.
   * @returns {string} the override scope queue.py takes: the job's subkind for subkind (its kind without one), else its kind.
   */
  function scopeName(job, scope) {
    const sub = job.learning && job.learning.subkind;
    return scope === "subkind" && sub ? sub : job.kind;
  }

  /**
   * @param job - the row of state.queue_jobs the card shows.
   * @param staged - {field: {value, scope}} the card's dragged sliders.
   * @param duration - an id of DURATIONS.
   * @returns {string[][]} one `queue.py overrides set` argv per staged value, all with the one duration; slots never
   * per job, as parallel slots override the kind or subkind.
   */
  function stagedArgvs(job, staged, duration) {
    const [, , hours] = DURATIONS.find(([id]) => id === duration) || DURATIONS.find(([id]) => id === DEFAULT_DURATION);
    const time = hours === null ? ["--permanent"] : ["--hours", String(hours)];
    return Object.entries(staged || {}).map(([field, {value, scope}]) => {
      const own = scope === "job" && field !== "slots";
      return ["overrides", "set", scopeName(job, own ? "kind" : scope), ...(own ? ["--job", job.id] : []), `--${field.replace("_", "-")}`, String(value), ...time];
    });
  }

  /**
   * @param job - a row of state.queue_jobs.
   * @returns the CPU and RAM a queue list row shows (270, decision 9): {field, label, effective, override}, [] for a
   * job without learning.
   */
  function listValues(job) {
    const values = job && job.learning ? job.learning.values : null;
    return values ? FIELDS.filter(([field]) => field !== "disk").map(([field, label]) => ({field, label, effective: (values[field] || {}).effective ?? null, override: (values[field] || {}).override || null})) : [];
  }

  /**
   * @param mode - a priority mode, or anything else.
   * @returns the PRIORITY entry of mode (285), the normal one for anything else.
   */
  const priorityOf = (mode) => PRIORITY.find((entry) => entry.mode === mode) || PRIORITY[PRIORITY.length - 1];

  /**
   * @param job - a row of state.queue_jobs.
   * @returns {Object|null} the card's priority badge (285, decision 7): {mode, text, title}, 🔒 absolute or 🔀 flexible,
   * title naming the deciding rule ("job" for the job's own Start now); null for a normal job or one without priority.
   */
  function priorityBadge(job) {
    const found = job && job.priority;
    const spec = found ? priorityOf(found.mode) : null;
    if (!spec || !spec.mark) {
      return null;
    }
    const rule = found.rule === "job" ? "its own Start now" : found.rule ? `the rule ${found.rule}` : "no rule named";
    return {mode: spec.mode, text: spec.mark, title: `${spec.label} priority, decided by ${rule}`};
  }

  /**
   * @param scope - {agent?, kind?, subkind?}; a subkind as `<kind>/<sub>` names its kind, which it then sets.
   * @returns {string[]} the matcher options queue.py takes: --agent, --kind, --subkind with the part after `<kind>/`.
   */
  function scopeArgs(scope) {
    const named = Object.fromEntries(PRIORITY_SCOPES.filter((name) => scope && typeof scope[name] === "string" && scope[name]).map((name) => [name, scope[name]]));
    if (named.subkind && named.subkind.includes("/")) {
      [named.kind, named.subkind] = named.subkind.split("/", 2);
    }
    return PRIORITY_SCOPES.filter((name) => named[name]).flatMap((name) => [`--${name}`, named[name]]);
  }

  const LOOK_COLOUR = /^#[0-9a-f]{6}$/;
  const LOOK_STYLES = ["solid", "dashed", "dotted"];
  const listedProfiles = (learned) => (learned && Array.isArray(learned.priority_profiles) ? learned.priority_profiles : []).filter((p) => p && typeof p.name === "string" && p.name);

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {string[]} the priority cycle of the avatars (305, decision 9; 285, decision 11): every profile name in
   * queue.py's order, then normal; absolute, flexible, normal while it lists none.
   */
  function profileCycle(learned) {
    const names = listedProfiles(learned).map((p) => p.name).filter((name) => name !== "normal");
    return names.length ? [...names, "normal"] : PRIORITY.map((entry) => entry.mode);
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param mode - a profile name or normal.
   * @returns {Object|null} the ring look {colour, style} queue.py lists for that profile (305, decision 9), null for
   * normal, an unlisted name or a malformed ring.
   */
  function profileLook(learned, mode) {
    const found = listedProfiles(learned).find((p) => p.name === mode);
    const ring = found && found.ring;
    return ring && LOOK_COLOUR.test(ring.colour) && LOOK_STYLES.includes(ring.style) ? {colour: ring.colour, style: ring.style} : null;
  }

  /**
   * @param mode - a mode a rule or switch names.
   * @param [modes] - the profile names queue.py lists plus normal (QueueControls.cycle(), 285 decision 11); the PRIORITY
   * modes when not given.
   * @returns {boolean} whether mode is one of them.
   */
  const knownMode = (mode, modes) => (Array.isArray(modes) && modes.length ? modes.includes(mode) : PRIORITY.some((entry) => entry.mode === mode));

  /**
   * @param rules - what `queue.py priority list --json` printed through the hub, or null.
   * @param [modes] - the known modes as knownMode() takes them.
   * @returns the rules (285, decision 6) in their order as {agent, kind, subkind, mode, label}, a scope null where the
   * rule names none, label its scopes as `agent=A · kind=K`; rules without a scope or a known mode are left out.
   */
  function priorityRules(rules, modes) {
    return (Array.isArray(rules) ? rules : []).filter((rule) => rule && knownMode(rule.mode, modes) && scopeArgs(rule).length)
      .map((rule) => ({...Object.fromEntries(PRIORITY_SCOPES.map((name) => [name, typeof rule[name] === "string" && rule[name] ? rule[name] : null])), mode: rule.mode,
        label: PRIORITY_SCOPES.filter((name) => typeof rule[name] === "string" && rule[name]).map((name) => `${name}=${rule[name]}`).join(" · ")}));
  }

  /**
   * @param rules - the priority rules, or null.
   * @param name - an agent's name.
   * @param [modes] - the known modes as knownMode() takes them.
   * @returns {string} the mode of the rule naming the agent alone, "normal" without one.
   */
  function agentMode(rules, name, modes) {
    const own = priorityRules(rules, modes).find((rule) => rule.agent === name && !rule.kind && !rule.subkind);
    return own ? own.mode : "normal";
  }

  /**
   * @param scope - {agent?, kind?, subkind?} as scopeArgs() takes it.
   * @param mode - a known mode (knownMode()).
   * @param [modes] - the known modes as knownMode() takes them.
   * @returns {string[]|null} the argv `priority set --agent A --kind K --subkind S --mode M` with the scopes it names;
   * null without a scope or for another mode.
   */
  function priorityArgv(scope, mode, modes) {
    const args = scopeArgs(scope);
    return args.length && knownMode(mode, modes) ? ["priority", "set", ...args, "--mode", mode] : null;
  }

  /**
   * @param scope - {agent?, kind?, subkind?} of a rule.
   * @returns {string[]|null} the argv `priority rm` with the scopes it names, null without one.
   */
  function priorityRmArgv(scope) {
    const args = scopeArgs(scope);
    return args.length ? ["priority", "rm", ...args] : null;
  }

  /**
   * @param rules - the priority rules, or null.
   * @param name - an agent's name.
   * @param mode - the mode the operator picked.
   * @param [modes] - the known modes as knownMode() takes them.
   * @returns {string[]|null} what the agent switch signs (285, decision 7): `priority rm --agent A` for normal, else
   * `priority set --agent A --mode M`; null while the agent already stands at mode.
   */
  function agentArgv(rules, name, mode, modes) {
    if (agentMode(rules, name, modes) === mode) {
      return null;
    }
    return mode === "normal" ? priorityRmArgv({agent: name}) : priorityArgv({agent: name}, mode, modes);
  }

  /**
   * @param ids - the waiting job ids, in grant order.
   * @param mode - absolute for the arrow of Start now, anything else starts flexible (285, decision 5).
   * @returns {string[]|null} `override <id>... --mode absolute|flexible`, null without an id.
   */
  function startArgv(ids, mode) {
    const kept = (ids || []).filter(Boolean);
    return kept.length ? ["override", ...kept, "--mode", mode === "absolute" ? "absolute" : "flexible"] : null;
  }

  /**
   * @param verb - one of ACTIONS' verbs.
   * @param ids - the job ids its button names.
   * @param jobs - state.queue_jobs, or null.
   * @returns {string|null} why the button has nothing to send, for the toast: none of the jobs waits any more, or for
   * Start now every waiting one already holds a signed override; null while it has a job to act on.
   */
  function actRefusal(verb, ids, jobs) {
    const named = (ids || []).join(" ");
    const waiting = (jobs || []).filter((job) => job.status === "waiting" && (ids || []).includes(job.id));
    if (!waiting.length) {
      return `${named} no longer waits in the queue: it started, finished or left; nothing was sent`;
    }
    if (verb === "override" && waiting.every((job) => job.override)) {
      return `${named} already holds a signed Start now: it starts once the live guard and the disk allow; nothing was sent`;
    }
    return null;
  }

  /**
   * @param argv - an `override` argv.
   * @returns {string[]} its ids, without the --mode pair.
   */
  function startIds(argv) {
    const end = argv.indexOf("--mode");
    return argv.slice(1, end < 0 ? argv.length : end);
  }

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @param agents - the agents' names the hub knows, in order.
   * @param rules - the priority rules, or null.
   * @returns {Object} the pickers of the Priority section: {agents, kinds, subkinds}, each sorted and once; kinds are
   * the learned kinds and the plain table rows, subkinds the table rows `<kind>/<sub>`, each with the ones a rule names.
   */
  function priorityPickers(learned, agents, rules) {
    const table = learned && Array.isArray(learned.table) ? learned.table.map((row) => String(row.kind || "")).filter(Boolean) : [];
    const kinds = learned && learned.kinds ? Object.keys(learned.kinds) : [];
    const listed = priorityRules(rules);
    const set = (values) => [...new Set(values.filter(Boolean))].sort();
    return {agents: [...new Set([...(agents || []), ...listed.map((rule) => rule.agent)].filter(Boolean))], kinds: set([...kinds, ...table.filter((kind) => !kind.includes("/")), ...listed.map((rule) => rule.kind)]),
      subkinds: set([...table.filter((kind) => kind.includes("/")), ...listed.filter((rule) => rule.kind && rule.subkind).map((rule) => `${rule.kind}/${rule.subkind}`)])};
  }

  /**
   * @param jobs - state.queue_jobs, or null.
   * @param learned - what `queue.py learned --json` printed, or null: its load_limits.band_high caps the CPU room.
   * @returns {Object|null} the gauge of the queue head (285, decision 7): {cpu, ram, share, held, absolute, flexible, text};
   * cpu (percent) and ram (bytes) the room the priority jobs leave to the others: the host's free share up to the band's
   * top less what waiting flexible jobs reserve, 0 while an absolute job holds the queue, null without free figures;
   * share cpu as percent of the band; null while no job has priority.
   */
  function priorityRoom(jobs, learned) {
    const rows = jobs || [];
    const of = (mode) => rows.filter((job) => job.priority && job.priority.mode === mode);
    const absolute = of("absolute").length;
    const flexible = of("flexible");
    if (!absolute && !flexible.length) {
      return null;
    }
    const free = (rows.find((job) => job.free && finite(job.free.cpu_percent)) || {}).free || null;
    const high = learned && learned.load_limits && finite(learned.load_limits.band_high) ? learned.load_limits.band_high : 100;
    const reserved = (key) => flexible.filter((job) => job.status === "waiting" && job.needs && finite(job.needs[key])).reduce((sum, job) => sum + job.needs[key], 0);
    const left = (value) => (absolute ? 0 : Math.max(0, value));
    const cpu = free ? left(free.cpu_percent - (100 - high) - reserved("cpu_percent")) : null;
    const ram = free && finite(free.ram_bytes) ? left(free.ram_bytes - reserved("ram_bytes")) : null;
    const text = absolute ? `Absolute priority holds every other job but light ones: ${absolute} absolute`
      : `Flexible priority leaves ${amount("cpu_percent", cpu)} CPU and ${amount("ram_bytes", ram)} RAM to the other jobs`;
    return {cpu, ram, share: cpu === null ? null : Math.min(100, Math.round((100 * cpu) / high)), held: absolute > 0, absolute, flexible: flexible.length, text};
  }

  return {SUBS, KEY, GROUPS, REASONS, ACTIONS, DURATIONS, DEFAULT_DURATION, FIELDS, CORE_FIELDS, TABLE_FIELDS, SYMBOLS, ETA_SOURCES, MINI, AREAS, MOTION_MS, ASK_TIMEOUT_MS, ASK_POLL_MS, CAROUSEL, CAROUSEL_KEY,
    REASON_MAX, TAIL_MS, PRIORITY, PRIORITY_SCOPES, profileCycle, profileLook, sub, groups, reason, held, eta, times, bar, ring, badge, delta, bars, next, steps, deciding, why, ask, askState, askCause, moveArgv, cancelArgv,
    carousel, glide, nextLeft, edges, following, cards, mini, tip, motion, headline, details, outside, summaries, batchArgv, symbol, tooltip, expiry, trend, controlRows, overrideRows, defaultScope, sliders,
    coresText, scopeName, stagedArgvs, listValues, priorityOf, priorityBadge, priorityRules, agentMode, priorityArgv, priorityRmArgv, agentArgv, startArgv, startIds, actRefusal, priorityPickers, priorityRoom};
})();
if (typeof module === "object" && module.exports) {
  module.exports = QueueTab;
}
