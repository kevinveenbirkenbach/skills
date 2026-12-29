const HarbourSteer = (() => {
  "use strict";
  const STEP = 6;
  const JOB_KINDS = ["crate", "boom"];
  const LEVER_LEAN = 0.35;

  const jobId = (entity) => (entity && JOB_KINDS.includes(entity.kind) ? entity.id.slice(entity.id.indexOf(":") + 1) : null);

  /**
   * @param {Object} entity a scene entity.
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {Object|null} the QueueTab.cards() card of a crate or a boom, else null.
   */
  function cardOf(entity, jobs) {
    const id = jobId(entity);
    return id === null ? null : QueueTab.cards(jobs || []).find((card) => card.id === id) || null;
  }

  function waitingCard(entity, jobs) {
    const card = cardOf(entity, jobs);
    return card && card.status === "waiting" ? card : null;
  }

  /**
   * @param {Object} entity a scene entity.
   * @returns {Object|null} {kind, name} of a standing pier ("piers", its repository) or a hall ("halls", its sprite), the
   * things an operator moves; else null.
   */
  function movable(entity) {
    if (entity && entity.kind === "pier" && !entity.building && entity.repo) {
      return {kind: "piers", name: entity.repo};
    }
    return entity && entity.kind === "station" && entity.hall ? {kind: "halls", name: entity.hall} : null;
  }

  /**
   * @param {Object} entity a scene entity.
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {boolean} whether a press on it starts a steering drag instead of a pan: a waiting crate, a pier or hall
   * to move, and the crane queue, whose drag pulls the lever (322).
   */
  const draggable = (entity, jobs) => Boolean((entity && entity.kind === "crate" && waitingCard(entity, jobs)) || movable(entity) || (entity && entity.kind === "railway"));

  /**
   * @param {boolean} paused whether the queue is paused.
   * @returns {Object} the lever's entry (322 decision 8): {key, label, hint, run: "queue", argv}, argv exactly what the
   * Row-mode pause button signs, pause while the queue runs and resume while it is paused.
   */
  const lever = (paused) => ({key: paused ? "resume" : "pause", label: paused ? "Release the lever: resume the queue" : "Pull the lever: pause the queue",
    hint: paused ? "Resume: waiting jobs start at their next poll; one passkey" : "Pause: nothing new starts, running jobs finish; one passkey", run: "queue", argv: QueueControls.pauseArgv(paused, null)});

  /**
   * @param {Object} sprite a scene sprite.
   * @param {boolean} paused whether the queue is paused.
   * @returns {Object|null} the tween step that draws the lever pulled while paused (322 decision 7), null otherwise.
   */
  const leverTilt = (sprite, paused) => (paused && sprite && sprite.sprite === "lever" ? {skew: LEVER_LEAN, still: true} : null);

  /**
   * @param {Object} dragged the entity a drag started on.
   * @param {Object} target the entity it ends on.
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {Object|null} {verb: "move", card, target, argv} for a waiting crate on another waiting crate of its band;
   * {verb: "assign", job, task, worker, refusal, change} for one on an entity offering HarbourLayout.ASSIGN (323): worker
   * the agent name the worker figure carries, change QueueControls.assignChange() of the crate's register task, the
   * item the Row-mode Assign to… sends, null with refusal naming why when the task cannot be assigned; null for any
   * other drop.
   */
  function drop(dragged, target, jobs) {
    const card = dragged && dragged.kind === "crate" ? waitingCard(dragged, jobs) : null;
    if (!card || !target || target.id === dragged.id) {
      return null;
    }
    if (target.kind === "crate") {
      const other = cardOf(target, jobs);
      const argv = QueueTab.moveArgv(card, other);
      return argv ? {verb: "move", card, target: other, argv} : null;
    }
    if (!target.actions.includes(HarbourLayout.ASSIGN)) {
      return null;
    }
    const refusal = QueueControls.assignRefusal(card.task) || (target.label ? null : "the worker carries no agent name");
    return {verb: "assign", job: card.id, task: card.task || "", worker: target.label || "", refusal, change: refusal ? null : QueueControls.assignChange(card.task, target.label)};
  }

  /**
   * @param {Object} entity a crate.
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {Object} {earlier, later}: the [card, target] pair of the Row-mode drop one waiting card forward or back
   * inside the crate's band, each null at the band's edge.
   */
  function steps(entity, jobs) {
    const card = waitingCard(entity, jobs);
    const band = card ? QueueTab.cards(jobs || []).filter((one) => one.status === "waiting" && one.band === card.band) : [];
    const at = card ? band.findIndex((one) => one.id === card.id) : -1;
    return {earlier: at > 0 ? [card, band[at - 1]] : null, later: at >= 0 && at + 1 < band.length ? [band[at + 1], card] : null};
  }

  /**
   * @param {Object} entity a pier or a hall, its displaced the world units HarbourQuay.settle() put it beside its home
   * plus offset, 0 when it lacks one.
   * @param {Object} kept harbourView.stored.
   * @param {number} by world units to move it from where it stands.
   * @returns {Object} {kind, name, dx, expect}: the move route's body, dx its x where it stands plus by minus its home,
   * clamped to kept.shift, expect the stored offset or null.
   */
  function shift(entity, kept, by) {
    const {kind, name} = movable(entity);
    const now = ((kept && kept[kind]) || {})[name];
    const expect = typeof now === "number" ? now : null;
    const limit = (kept && kept.shift) || 0;
    const shown = (expect || 0) + (Number.isFinite(entity.displaced) ? entity.displaced : 0);
    return {kind, name, dx: Math.min(limit, Math.max(-limit, Math.round((shown + by) * 100) / 100)), expect};
  }

  /**
   * @param {string} name a pier's repository, the tree's repo name.
   * @param {Object|null} data the /api/tree answer.
   * @returns {Object[]} per gate action of the default branch one level up from its resolved level: {action, from, to,
   * argv}, argv the gates.py rule; none at the top level or without the repository or its default branch.
   */
  function upgrades(name, data) {
    const repo = ((data && data.repos) || []).find((one) => one.name === name);
    if (!repo || typeof repo.default !== "string" || !repo.default) {
      return [];
    }
    const found = ((data.gates || {})[repo.path] || {})[repo.default] || null;
    return Ancestry.gateMarks(repo.default, found).map((mark) => ({mark, to: Ancestry.LEVELS[Ancestry.LEVELS.indexOf(mark.level) + 1]})).filter(({to}) => to)
      .map(({mark, to}) => ({action: mark.action, from: mark.level, to, argv: Ancestry.ruleArgv(repo.path, repo.default, mark.action, to)}));
  }

  /**
   * @param {string|null} repo the repository whose tasks the start dialog offers, null for every startable task.
   * @returns {Object} the New workbench entry: the start dialog of 324, whose signed item is the Row-mode Start agent's.
   */
  const workbench = (repo) => ({key: "workbench", label: "New workbench", hint: "Start an agent on a task: the dialog shows all your passkey signs", run: "start", repo});

  function jobItems(entity, jobs) {
    const card = waitingCard(entity, jobs);
    if (!card) {
      return [];
    }
    const actionOf = (verb) => QueueTab.ACTIONS.find((action) => action.verb === verb);
    const act = (key, verb, label, hint, extra) => ({key, label, hint, run: "act", verb, ids: [card.id], lift: false, mode: "flexible", ...extra});
    const lift = act("lift", "barrier", "Lift the boom", "Lift barrier: jobs behind it may start first again", {lift: true});
    if (entity.kind === "boom") {
      return [lift];
    }
    const held = (jobs || []).some((job) => job.id === card.id && job.barrier === true);
    const moves = steps(entity, jobs);
    const step = (key, label, pair) => (pair ? [{key, label, hint: `queue.py move ${pair[0].id} --before ${pair[1].id}`, run: "drop", card: pair[0], target: pair[1]}] : []);
    return [
      act("jump", "jump", actionOf("jump").label, actionOf("jump").hint),
      act("start", "override", actionOf("override").label, actionOf("override").hint),
      act("start-absolute", "override", `${actionOf("override").label}, absolute`, `${actionOf("override").label}, absolute`, {mode: "absolute"}),
      held ? lift : act("hold", "barrier", "Lower a boom", actionOf("barrier").hint),
      ...step("earlier", "One slot earlier", moves.earlier),
      ...step("later", "One slot later", moves.later),
      {key: "assign", label: "Assign to…", hint: "The job sheet's Assign to…: its task to another agent, one passkey; the job stays with its holder", run: "sheet", id: card.id},
    ];
  }

  function moveItems(entity, kept) {
    const {kind, name} = movable(entity);
    const what = kind === "piers" ? "pier" : "hall";
    const moved = typeof ((kept && kept[kind]) || {})[name] === "number";
    const back = {...shift(entity, kept, 0), dx: null};
    const home = {key: "home", label: "Back to its slot", hint: `The ${what} returns to the spot the layout gives it`, run: "shift", body: back};
    return [
      {key: "left", label: `Move the ${what} left`, hint: `${STEP} units left, kept for you by this hub`, run: "shift", body: shift(entity, kept, -STEP)},
      {key: "right", label: `Move the ${what} right`, hint: `${STEP} units right, kept for you by this hub`, run: "shift", body: shift(entity, kept, STEP)},
      ...(moved ? [home] : []),
    ];
  }

  function upgradeItems(entity, data) {
    return upgrades(entity.repo, data).map((one) => ({key: `upgrade-${one.action}`, label: `Upgrade ${one.action}: ${one.from} → ${one.to}`, hint: `gates.py ${one.argv.join(" ")}`, run: "upgrade", ...one}));
  }

  /**
   * @param {Object} entity a scene entity.
   * @param {Object} context {jobs, tree, stored, paused}: state.queue_jobs, the /api/tree answer or null,
   * harbourView.stored, whether the queue is paused.
   * @returns {Object[]} the Harbour's entries for the entity, each {key, label, hint, run} with what run needs: act
   * {verb, ids, lift, mode} for queueAct(), drop {card, target} for queueDrop(), shift {body} for the move route,
   * upgrade {action, from, to, argv} for the staged gates.py rule, queue {argv} for signQueue() (the lever), sheet {id}
   * for the job sheet, start {repo} for the agent start dialog.
   */
  function items(entity, context) {
    if (!entity) {
      return [];
    }
    if (JOB_KINDS.includes(entity.kind)) {
      return jobItems(entity, context.jobs || []);
    }
    if (entity.kind === "railway") {
      return [lever(Boolean(context.paused))];
    }
    const pier = entity.kind === "pier" && movable(entity);
    return [...(movable(entity) ? moveItems(entity, context.stored) : []), ...(pier ? upgradeItems(entity, context.tree) : []), ...(pier ? [workbench(entity.repo || null)] : [])];
  }

  /**
   * @param {Object|null} focus the focused entity.
   * @param {Object} context as items() takes it.
   * @returns {Object[]} the build button's menu: a new pier, then the focused entity's entries, then a new workbench
   * unless they hold one.
   */
  function build(focus, context) {
    const own = items(focus, context);
    const bench = own.some((item) => item.key === "workbench") ? [] : [workbench(null)];
    return [{key: "new-pier", label: "New pier …", hint: "A new repository: one operator row your passkey grants", run: "new-pier"}, ...own, ...bench];
  }

  /**
   * @param {Object|null} read the /api/harbour answer.
   * @returns {Object} harbourView.stored: {order, piers, halls, shift}, the quay order (null for a freed slot), this
   * operator's offsets by pier repository and by hall, and the largest offset; empty before the hub names them.
   */
  function stored(read) {
    const piers = (read && read.piers) || {};
    const moved = piers.moved || {};
    return {order: Array.isArray(piers.order) ? piers.order : [], piers: moved.piers || {}, halls: moved.halls || {}, shift: typeof piers.shift === "number" ? piers.shift : 0};
  }

  /**
   * @param {Object} scene the drawn scene.
   * @param {Object} kept harbourView.stored.
   * @returns {Object} {repos, changed}: every repository the scene draws a pier or a construction site for, sorted, and
   * whether its set differs from the named slots of kept.order.
   */
  function quay(scene, kept) {
    const repos = [...new Set(scene.entities.filter((one) => one.kind === "pier" && one.repo).map((one) => one.repo))].sort();
    const named = new Set((kept.order || []).filter(Boolean));
    return {repos, changed: repos.length !== named.size || repos.some((repo) => !named.has(repo))};
  }

  /**
   * @param {string[]} repos the piers' repositories.
   * @returns {string} the "host/owner/" most of them share; "" without one.
   */
  function prefix(repos) {
    const counts = new Map();
    for (const repo of repos) {
      const parts = String(repo).split("/");
      if (parts.length === 3) {
        const head = `${parts[0]}/${parts[1]}/`;
        counts.set(head, (counts.get(head) || 0) + 1);
      }
    }
    const best = [...counts].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0];
    return best ? best[0] : "";
  }

  /**
   * @param {Object} row a request the page lists.
   * @param {Object} added the new pier route's answer: {task, sha256, directory} of the row the hub added.
   * @returns {boolean} whether row is that operator row still holding the command and directory the hub added
   * and stating no disk need, the only row the new pier's one gesture may approve.
   */
  const approvable = (row, added) => Boolean(row && added) && row.kind === "operator" && row.id === added.task && row.sha256 === added.sha256 && row.directory === added.directory && (row.need_gb ?? null) === null;

  return {STEP, LEVER_LEAN, cardOf, movable, draggable, lever, leverTilt, drop, steps, shift, upgrades, items, build, stored, quay, prefix, approvable};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourSteer;
}
