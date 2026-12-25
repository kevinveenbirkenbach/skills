  const COUNTED = {ask: "asks", review: "reviews", decision: "decisions"};

  function ruleRequestBody(item) {
    const rule = item.rule;
    const dry = item.dry_run;
    const pairs = [["Kind", RULE_KINDS[rule.kind]], rule.kind === "ask" ? ["Tool (glob)", rule.tool] : null, ["Pattern (glob)", rule.pattern], rule.kind === "decision" ? null : ["Scope", rule.scope], rule.kind === "decision" ? null : ["Where", rule.where], ["Applies to", targetLabel(rule.agents)], ["Expires on", rule.expires >= NEVER_FROM ? "never" : absolute.format(stampOf(rule.expires))]];
    return h("div", {class: "rule-request"},
      item.detail ? h("p", {class: "text"}, revealed(item.detail)) : null,
      meta(pairs.filter(Boolean)),
      h("p", {class: "muted dry-run-count"}, "Dry run: the rule would have granted ", h("strong", {}, `${dry.matched} of ${dry.total}`), ` ${COUNTED[rule.kind]} from the last ${dry.days} days.`),
      h("p", {class: "muted"}, RULE_HINTS[rule.kind]));
  }

  /**
   * @param {Object} item a rule request.
   * @param {string} label the toast and passkey prompt label.
   * @param {function(Object): boolean} gone whether an answer of the hub says the request is gone; it then tells the operator.
   * @returns {Promise<Object|null>} the accept body with the rule and its passkey assertion, null when the server refused or the operator cancelled.
   */
  function signRule(item, label, gone) {
    const shown = {kind: item.rule.kind, tool: item.rule.tool, pattern: item.rule.pattern, scope: item.rule.scope, expires: item.rule.expires};
    return signedRule(`/api/rule-requests/${encodeURIComponent(item.id)}/sign`, shown, label, shown, gone);
  }

  /**
   * @param {Object} item a rule request.
   * @returns {Promise<boolean>} whether the rule was created or needs no answer any more, so the next request may be
   * asked (432).
   */
  async function acceptRule(item) {
    const label = `Rule: ${short(item.title)}`;
    let closed = false;
    const gone = (answer) => {
      closed = closeGone(answer, [keyOf(item)], label);
      return closed;
    };
    ui.busy = true;
    const body = await signRule(item, label, gone);
    const result = body ? await sendJson(`/api/rule-requests/${encodeURIComponent(item.id)}/accept`, body) : null;
    ui.busy = false;
    if (result && !gone(result)) {
      toast(result.ok ? `Created: ${short(item.title)}` : `${label}: not created`, result.ok ? [] : fail(result), result.ok);
    }
    await load();
    return closed || Boolean(result && result.ok);
  }
