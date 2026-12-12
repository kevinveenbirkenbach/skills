  const NEEDS_ANSWER = "/api/needs-you/answer";
  const NEEDS_ANSWER_SIGN = "/api/needs-you/answer/sign";

  /**
   * @param {string} task an operator row's task.
   * @returns {Object|null} the NeedsYou.byTask() row of its running job, null while it waits for nothing.
   */
  const needsOf = (task) => NeedsYou.byTask(state).get(task) || null;

  /**
   * @returns {HTMLElement} the gently moving hand of every ✋ Needs you stamp; reduced motion keeps it still.
   */
  const needsHand = () => h("span", {class: "needs-you-hand", "aria-hidden": "true"}, NeedsYou.STAMP.symbol);

  /**
   * @param {Object} row a NeedsYou.byTask() row.
   * @param {string} [cls] the class of its place, such as match-stamp.
   * @returns {HTMLElement} the ✋ Needs you stamp (277, decision 5): a button whose click opens needsSheet(); the click
   * stops at the stamp, so a card around it does not open.
   */
  function needsStamp(row, cls) {
    const words = NeedsYou.words(row, nowSeconds());
    return h("button", {type: "button", class: `needs-you-stamp${cls ? ` ${cls}` : ""}`, "data-needs": row.kind, "data-job": row.job, ...named(words), on: {click: (event) => {
      event.stopPropagation();
      needsSheet(row);
    }}}, needsHand(), h("span", {class: "needs-you-label"}, NeedsYou.STAMP.label));
  }

  /**
   * @param {string} task an operator row's task.
   * @returns {HTMLElement|null} needsStamp() of its job while it waits for the operator, else null.
   */
  function needsStampFor(task) {
    const row = needsOf(task);
    return row ? needsStamp(row) : null;
  }

  /**
   * @param {Object} row a NeedsYou.byTask() row.
   * @param {string} answer yes, no or enter.
   * Hands the answer, signed with the passkey for exactly this job and answer, to the hub, which the runner writes to
   * the job's input at its next report.
   */
  async function answerNeeds(row, answer) {
    const label = `Answer ${answer} to ${row.task}`;
    const signed = await signedProof(NEEDS_ANSWER_SIGN, {id: row.job, answer}, label, undefined, [SignItems.items.needsAnswer(row.job, answer)]);
    if (!signed) {
      return;
    }
    const result = await sendJson(NEEDS_ANSWER, {id: row.job, answer, proof: signed.proof});
    toast(result.ok ? "Answer sent" : "No answer sent", result.ok ? [`The job gets ${answer} at the runner's next beat.`] : fail(result), result.ok);
    if (result.ok) {
      closeSheet();
    }
  }

  /**
   * @param {Object} row a NeedsYou.byTask() row.
   * Opens exactly what the prompt needs (277, decision 3): a device prompt's one-time code with Copy and an Open link
   * to its URL in a new tab, which also sends Enter when the prompt asks for it; Yes and No for a yes/no question;
   * Press Enter for an Enter prompt; for a password, why the hub never takes it and the command to copy, as the runner
   * hands the job to the CLI.
   */
  function needsSheet(row) {
    const found = NeedsYou.sheet(row);
    const open = found.url ? h("a", {class: "btn accept needs-you-open", href: found.url, target: "_blank", rel: "noopener noreferrer", on: {click: () => {
      if (found.enter) {
        answerNeeds(row, "enter");
      }
    }}}, icon("bi-box-arrow-up-right"), "Open") : null;
    const code = found.code ? h("div", {class: "needs-you-code"}, h("code", {class: "needs-you-code-value"}, found.code), copyButton(found.code)) : null;
    const answers = found.answers.length ? h("div", {class: "actions needs-you-answers"}, found.answers.map(([answer, label]) => h("button", {type: "button", class: `btn ${answer === "no" ? "danger" : "accept"}`, "data-answer": answer, on: {click: () => answerNeeds(row, answer)}}, label))) : null;
    const cli = found.cli ? [h("p", {class: "text"}, "It asks for a password or passphrase, which never goes through the hub. The runner cancels it and puts its row back as a CLI row: copy its command and run it with operator.py run in your terminal."),
      commandChip(row.command, "job-cmd")] : null;
    openSheet(found.title, h("div", {class: "stack needs-you-sheet", "data-needs": row.kind, "data-job": row.job},
      found.prompt ? h("pre", {class: "needs-you-prompt"}, found.prompt) : null,
      h("p", {class: "muted"}, NeedsYou.words(row, nowSeconds())),
      code, open ? h("div", {class: "actions"}, open) : null, answers, cli));
  }

  function drawNeedsBadge() {
    const badge = document.getElementById("needs-you-badge");
    const count = NeedsYou.count(state);
    badge.hidden = count === 0;
    badge.href = Nav.hashOf("match", null);
    badge.replaceChildren(...(count ? [needsHand(), h("span", {class: "needs-you-count"}, String(count))] : []));
    Object.entries(named(`${count} ${count === 1 ? "job needs" : "jobs need"} you: open Match`)).forEach(([key, value]) => badge.setAttribute(key, value));
  }
