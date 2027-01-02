  const AGENT_START = {preview: "/api/agent-start/preview", sign: "/api/agent-start/sign", start: "/api/agent-start", stop: "/api/agent-start/stop"};
  const agentStartView = {body: null, task: null, note: ""};

  /**
   * @param {Object} row a board row.
   * @returns {HTMLElement|null} the card menu's Start agent (324 decision 7), which opens the start dialog; null for a
   * row AgentStart.startable() refuses: a command or hotfix task, an ended task, one without a worktree.
   */
  function agentStartEntry(row) {
    if (AgentStart.startable(row)) {
      return null;
    }
    return h("button", {type: "button", class: "btn small ghost", "data-agent-start": row.task, ...named("Start agent", `Start an agent on ${row.task}: the dialog shows all your passkey signs`), on: {click: (event) => {
      event.currentTarget.closest("details").open = false;
      openAgentStart(row.task, null);
    }}}, icon("bi-robot"), "Start agent");
  }

  /**
   * @param {Object} running the preview's hub-started agent: {id, task, status, agent}.
   * @returns {HTMLElement} its line with Stop, which needs no passkey since stopping only takes rights away.
   */
  function agentRunningLine(running) {
    const stop = h("button", {type: "button", class: "btn small", "data-agent-stop": running.id, ...named("Stop", `Stop ${running.agent}: no passkey, it only takes rights away`), on: {click: async () => {
      stop.disabled = true;
      const result = await sendJson(AGENT_START.stop, {id: running.id});
      const agent = revealed(running.agent);
      const {title, lines} = result.ok && result.data ? AgentStart.stopped(agent, result.data) : {title: `${agent} not stopped`, lines: fail(result)};
      toast(title, lines, result.ok);
      await drawAgentStart();
    }}}, icon("bi-stop-circle"), "Stop");
    return h("p", {class: "agent-start-running", "data-running": running.id}, icon("bi-robot"), ` ${revealed(running.agent)} runs (${running.status}) `, stop);
  }

  /**
   * @param {Object} shown the preview route's answer.
   * @returns {HTMLElement} everything the passkey covers, before it opens (decision 4): task, agent, worktree, runtime,
   * profile, each cap and the whole prompt.
   */
  function agentStartFacts(shown) {
    const rows = [["Task", shown.task], ["Agent", shown.agent], ["Worktree", dash(shown.worktree)], ["Runtime", dash(shown.runtime)], ["Profile", dash(shown.profile)], ["Settings", shown.line],
      ...(shown.limits ? AgentStart.limitRows(shown) : [])];
    return h("dl", {class: "meta agent-start-facts"}, rows.map(([label, value]) => [h("dt", {}, label), h("dd", {"data-fact": label}, revealed(String(value)))]));
  }

  /**
   * @param {Object} shown the preview the dialog drew.
   * Signs the item the page builds from it, the prompt by the page's own digest, with one passkey, then starts it.
   */
  async function sendAgentStart(shown) {
    const fields = {task: shown.task, note: agentStartView.note};
    const expected = AgentStart.item(shown, await textDigest(shown.prompt));
    const label = `Start ${revealed(shown.agent)} on ${revealed(shown.task)}`;
    const signed = await signedProof(AGENT_START.sign, fields, label, undefined, [expected]);
    if (!signed) {
      return;
    }
    const result = await sendJson(AGENT_START.start, {...fields, proof: signed.proof});
    toast(result.ok ? `${label}: handed to the runner` : `${label}: not started`, result.ok ? ["It binds its session in the account popup's Agent sessions with one more passkey."] : fail(result), result.ok);
    if (result.ok) {
      closeSheet();
    }
  }

  async function drawAgentStart() {
    const body = agentStartView.body;
    if (!body || !agentStartView.task) {
      return;
    }
    const result = await sendJson(AGENT_START.preview, {task: agentStartView.task, note: agentStartView.note});
    if (agentStartView.body !== body) {
      return;
    }
    if (!result.ok || !result.data) {
      body.replaceChildren(h("p", {class: "muted", role: "alert"}, `Not possible: ${fail(result).join(" ")}`));
      return;
    }
    const shown = result.data;
    const note = h("input", {class: "field", type: "text", maxlength: 200, value: agentStartView.note, "data-agent-note": "", "data-history": "agent-note", ...named("Note", "One optional line for the agent; the prompt below shows it last"), on: {change: async () => {
      agentStartView.note = note.value;
      await drawAgentStart();
    }}});
    const start = h("button", {type: "button", class: "btn primary small", "data-agent-start-send": shown.task, disabled: Boolean(shown.reason), ...named("Start with passkey", "Your passkey signs the task, worktree, prompt digest, runtime, profile and caps shown here"),
      on: {click: () => sendAgentStart(shown)}}, "🔑 Start");
    body.replaceChildren(...[
      agentStartFacts(shown),
      h("label", {class: "stack"}, "Note", note),
      shown.prompt ? h("pre", {class: "notes agent-start-prompt", "data-agent-prompt": ""}, String(shown.prompt).split("\n").map(revealed).join("\n")) : null,
      shown.reason ? h("p", {class: "agent-start-reason", role: "alert", "data-reason": ""}, icon("bi-slash-circle"), ` ${revealed(shown.reason)}`) : null,
      shown.running ? agentRunningLine(shown.running) : null,
      h("div", {class: "actions"}, start)].filter(Boolean));
  }

  /**
   * @param {string|null} task the task to start an agent on; null lets the dialog offer the startable tasks of repo.
   * @param {string|null} repo the pier's repository a New workbench names, null for every repository.
   * Opens the start dialog of Row mode and the Harbour alike, so both send the same signed item for the same task.
   */
  function openAgentStart(task, repo) {
    const panel = h("div", {class: "stack"});
    agentStartView.body = panel;
    agentStartView.task = task;
    agentStartView.note = "";
    const offered = task ? [] : AgentStart.workbenchTasks(state.tasks, repo);
    const pick = h("select", {class: "field", "data-agent-task": "", ...named("Task", "The task the agent works on"), on: {change: () => {
      agentStartView.task = pick.value;
      agentStartView.note = "";
      drawAgentStart();
    }}}, h("option", {value: "", selected: true, disabled: true}, "Task…"), offered.map((row) => h("option", {value: row.task}, row.task)));
    const none = h("p", {class: "muted", role: "alert", "data-reason": ""}, `No task${repo ? ` of ${revealed(repo)}` : ""} can start an agent: it needs an open task outside operator/ and hotfix/ with a worktree.`);
    const head = task ? null : offered.length ? h("label", {class: "stack"}, "Task", pick) : none;
    openSheet(task ? `Start agent: ${task}` : "New workbench", h("div", {class: "stack agent-start", "data-agent-start-sheet": ""}, head, panel));
    drawAgentStart();
  }
