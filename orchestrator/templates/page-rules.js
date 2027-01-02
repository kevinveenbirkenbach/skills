  const RULE_KINDS = {ask: "Ask: tool + command pattern", review: "Review: branch pattern + gate green", decision: "Decision: take the recommendation"};
  const RULE_HINTS = Glossary.RULE_HINTS;
  const RULE_GROUPS = [["ask", "Ask"], ["review", "Review"], ["decision", "Decision"]];
  const RECORD_WORDS = {ask: "asks", review: "reviews", decision: "decisions"};
  const EXPIRY_WARN_DAYS = 2;
  const DRAFT_DELAY = 300;
  const rulesView = {open: {}};
  const CLAUDE_TONES = {allow: "ok", ask: "warn", deny: "bad"};
  const CLAUDE_FRESH = 2000;
  const claudeView = {data: null, sig: "", at: 0};
  const SYNTAX_LABELS = {glob: "Pattern (glob)", regex: "Pattern (regex, whole command)"};

  /**
   * @param {Object} rule the stored rule to turn on again, which widens what agents may do.
   * @returns {Promise<Object|null>} the hub's answer, null when the operator did not sign.
   */
  async function turnOn(rule) {
    const signed = await proofFor([{kind: "enable", rule: rule.id}], "Turn on rule", undefined, [SignItems.items.enable(SignItems.storedRule(rule))]);
    return signed ? sendJson(`/api/rules/${encodeURIComponent(rule.id)}/enable`, {proof: signed.proof}) : null;
  }

  /**
   * @param {Object} rule the stored rule.
   * @param {string} verb enable, disable or delete.
   */
  async function changeRule(rule, verb) {
    const result = verb === "enable" ? await turnOn(rule) : await send(`/api/rules/${encodeURIComponent(rule.id)}/${verb}`, "", "application/json");
    if (result && !result.ok) {
      toast("Rule not changed", fail(result), false);
    }
    await load();
  }

  /**
   * @param {string} id the key rulesView keeps the section's open state under across redraws.
   * @param {boolean} fallback whether the section starts open before the operator toggles it.
   * @param {Array} head the summary's nodes.
   * @param {HTMLElement} body what the section folds.
   * @returns {HTMLDetailsElement} the collapsible section.
   */
  function foldSection(id, fallback, head, body) {
    const open = Object.hasOwn(rulesView.open, id) ? rulesView.open[id] : fallback;
    const section = h("details", {class: "rule-fold", "data-fold": id, open}, h("summary", {title: "Show or hide"}, icon("bi-chevron-right", "rule-fold-mark"), head), body);
    section.addEventListener("toggle", () => {
      rulesView.open[id] = section.open;
    });
    return section;
  }

  /**
   * @param {Object} rule a stored rule with expires in epoch seconds.
   * @returns {HTMLElement} the chip with the days left, red under EXPIRY_WARN_DAYS days and once expired;
   * "never expires" from NEVER_FROM on.
   */
  function expiryChip(rule) {
    if (rule.expires >= NEVER_FROM) return h("span", {class: "pill", "data-tone": "neutral", "data-expiry": "never"}, "never expires");
    const days = (rule.expires - nowSeconds()) / DAY;
    const whole = Math.floor(days);
    const text = days <= 0 ? "expired" : whole < 1 ? "under a day left" : `${whole} ${whole === 1 ? "day" : "days"} left`;
    return h("span", {class: "pill", "data-tone": days < EXPIRY_WARN_DAYS ? "bad" : "neutral", "data-expiry": "", title: `until ${absolute.format(stampOf(rule.expires))}`}, text);
  }

  /**
   * @param {Object} counted matched and of, as the hub counts a rule or a draft.
   * @param {string} kind the rule kind, which names the records counted.
   * @returns {string} N of the last M asks, reviews or decisions.
   */
  const matchWords = (counted, kind) => `${counted.matched} of the last ${counted.of} ${RECORD_WORDS[kind]}`;

  function ruleSwitch(rule) {
    return h("input", {type: "checkbox", role: "switch", class: "switch", checked: rule.enabled, "aria-label": revealed(`Rule ${rule.pattern}: on`), on: {change: async (event) => {
      await changeRule(rule, rule.enabled ? "disable" : "enable");
      event.target.checked = rule.enabled;
    }}});
  }

  /**
   * @param {Object} rule a stored rule of state.rules.
   * @returns {HTMLElement|null} the warning naming the first Claude deny or ask entry that contradicts the rule, each
   * one with its settings file in the tooltip; null without one.
   */
  function clashPill(rule) {
    const found = claudeView.data ? claudeView.data.clashes[rule.id] : null;
    if (!found) {
      return null;
    }
    const lines = found.map((clash) => `Claude ${clash.list}: ${clash.entry} (${clash.file})`);
    return h("span", {class: "pill", "data-tone": "warn", "data-clash": "", title: revealed(lines.join("\n"))}, icon("bi-exclamation-triangle"), revealed(`clashes with ${lines[0]}`));
  }

  /**
   * @param {Object} rule a stored rule of state.rules.
   * @returns {?Array<HTMLElement>} for an ask rule that allows none of the asks it is counted against (261), the flag
   * and, while the hub offers its renewal for an old glob scope of one directory or of *, the re-sign button: it signs
   * the rule anew with the renewal's typed scope and expiry, and deletes the old rule once the hub stored the new one;
   * null for every other rule.
   */
  function deadRule(rule) {
    if (rule.kind !== "ask" || rule.matched !== 0) {
      return null;
    }
    const renewal = rule.renewal;
    const hint = `Allows none of the last ${rule.of} asks`;
    const resign = async () => {
      if (await createRule({kind: "ask", tool: rule.tool, pattern: rule.pattern, scope: renewal.scope, expires: renewal.expires, agents: rule.agents, env: rule.env || {}, syntax: rule.syntax || "glob"}, rule.enabled)) {
        await changeRule(rule, "delete");
      }
    };
    return [
      h("span", {class: "pill", "data-tone": "warn", "data-dead": "", "data-tip": hint}, icon("bi-exclamation-octagon"), "0 hits"),
      renewal ? h("button", {type: "button", class: "btn small icon-only", "data-resign": "", "aria-label": "Re-sign", "data-tip": revealed(`Re-sign with the new defaults: ${renewal.scope}, never expires; your passkey signs it`), on: {click: resign}}, icon("bi-fingerprint")) : null,
    ];
  }

  /**
   * @param {Object} rule a stored rule of state.rules.
   * @returns {HTMLLIElement} the row: switch, tool for an ask rule, the variables it allows, pattern, directory,
   * applies-to, expiry chip, match count, deadRule() and delete.
   */
  function hubRuleRow(rule) {
    const remove = () => {
      if (window.confirm("Delete rule?")) {
        changeRule(rule, "delete");
      }
    };
    return h("li", {class: "hub-rule", "data-rule": rule.id, "data-kind": rule.kind, "data-on": String(rule.enabled)},
      ruleSwitch(rule), rule.kind === "ask" ? h("code", {class: "hub-rule-tool", title: "Tool"}, revealed(rule.tool)) : null,
      Object.entries(rule.env || {}).map(([name, value]) => h("code", {class: "hub-rule-env", "aria-label": "Variable"}, revealed(`${name}=${JSON.stringify(value)}`))),
      commandChip(rule.pattern, "hub-rule-pattern"), rule.syntax === "regex" ? pill("regex", "neutral") : null, h("code", {class: "hub-rule-scope", title: "Directory"}, revealed(rule.scope)),
      targetPill(rule.agents), rule.signed ? null : pill("unsigned: has no effect", "warn"), clashPill(rule), expiryChip(rule),
      h("span", {class: "hub-rule-count", "data-matched": rule.matched, title: "Counted with the matcher that applies the rule, on or off, expired or not"}, matchWords(rule, rule.kind)), deadRule(rule),
      h("span", {class: "spacer"}), iconBtn("bi-trash3", "Delete rule", "btn small danger", remove, revealed(`Delete rule ${rule.pattern}`)));
  }

  function redrawRules() {
    const section = document.querySelector("#main .hub-rule-list");
    if (section) {
      section.replaceWith(rulesList());
    }
  }

  function ruleGroups() {
    return RULE_GROUPS.map(([kind, label]) => {
      const rows = state.rules.filter((rule) => rule.kind === kind);
      const paged = pagedRows(`operator:${kind}`, rows, redrawRules);
      const body = rows.length ? h("div", {class: "stack-tight"}, h("ul", {class: "hub-rules"}, paged.shown.map(hubRuleRow)), paged.pager) : h("p", {class: "muted"}, `No ${label.toLowerCase()} rule yet.`);
      return foldSection(kind, true, [h("strong", {}, label), counter(rows.length)], body);
    });
  }

  /**
   * @param {string} path the settings file the entry came from.
   * @param {Object} entry {list, entry}: allow, ask or deny and the permission rule.
   * @returns {HTMLLIElement} the read-only row of one Claude permission entry.
   */
  function claudeEntryRow(path, entry) {
    return h("li", {class: "claude-rule", "data-list": entry.list}, pill(entry.list, CLAUDE_TONES[entry.list]),
      h("code", {class: "claude-rule-entry", title: "Permission entry"}, revealed(entry.entry)), h("code", {class: "claude-rule-file", title: "Settings file"}, revealed(path)));
  }

  function claudeRules() {
    const data = claudeView.data;
    if (!data || data.error) {
      return h("p", {class: "muted"}, data ? revealed(data.error) : "Reading the Claude settings …");
    }
    const rows = data.files.flatMap((file) => [...(file.error ? [h("li", {class: "claude-rule"}, pill("unreadable", "bad"), h("code", {class: "claude-rule-file", title: "Settings file"}, revealed(file.path)), revealed(file.error))] : []),
      ...file.entries.map((entry) => claudeEntryRow(file.path, entry))]);
    const paged = pagedRows("claude", rows, redrawRules);
    return rows.length ? h("div", {class: "stack-tight"}, h("ul", {class: "claude-rules"}, paged.shown), paged.pager) : h("p", {class: "muted"}, "No Claude permission entry.");
  }

  /**
   * @param {HTMLElement} section the rules list; it is drawn anew once the Claude entries or clashes changed.
   */
  async function fetchClaude(section) {
    if (Date.now() - claudeView.at < CLAUDE_FRESH) {
      return;
    }
    claudeView.at = Date.now();
    try {
      const response = await fetch("/api/rules/claude", {cache: "no-store"});
      const data = response.ok ? await response.json() : {error: `Claude settings not read: ${response.status}`, files: [], clashes: {}};
      const sig = JSON.stringify([data.files, data.clashes, data.error]);
      if (sig !== claudeView.sig) {
        Object.assign(claudeView, {data, sig});
        if (section.isConnected) {
          section.replaceWith(rulesList());
        }
      }
    } catch {
      ui.offline = true;
    }
  }

  function rulesList() {
    const add = h("button", {type: "button", class: "btn primary", "data-new-rule": "", ...keyAttrs("rules-new", named("New rule", "New rule: draft a rule and sign it with your passkey")), on: {click: openRuleSheet}}, icon("bi-plus-lg"), "New rule");
    const entries = claudeView.data && !claudeView.data.error ? claudeView.data.files.reduce((sum, file) => sum + file.entries.length, 0) : 0;
    const claude = foldSection("claude", true, [h("strong", {}, "Claude"), counter(entries), h("span", {class: "muted"}, "read-only")],
      h("div", {class: "stack-tight"}, h("p", {class: "muted"}, "Claude Code's own permissions from ~/.claude/settings.json and each project's .claude/settings.json, as the host writer last read them; the hub never writes them."), claudeRules()));
    const operator = foldSection("operator", true, [h("strong", {}, "Operator"), counter(state.rules.length), h("span", {class: "muted"}, "signed")],
      h("div", {class: "stack-tight"}, h("p", {class: "muted"}, "Rules the hub applies by itself once your passkey signed them. Each counts how many of the last asks, reviews or decisions of its kind it would have granted."), ruleGroups()));
    const section = h("section", {class: "card stack-tight hub-rule-list", "aria-label": "Hub rules"}, h("div", {class: "row"}, h("h3", {}, "Hub rules"), h("span", {class: "spacer"}), add),
      pagedBlocks("rules/signed", h("div", {class: "stack-tight"}), [operator, claude], [], {first: true}));
    fetchClaude(section);
    return section;
  }

  /**
   * @param {Function} read returns the draft as POST /api/rules/match takes it.
   * @param {HTMLElement} out where the live count shows.
   * @returns {Function} what schedules a count DRAFT_DELAY ms after the last change; only the newest answer shows.
   */
  function draftCounter(read, out) {
    let timer = 0;
    let ticket = 0;
    return () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        ticket += 1;
        const mine = ticket;
        const fields = read();
        const result = await sendJson("/api/rules/match", fields);
        if (mine === ticket) {
          out.dataset.matched = result.ok && result.data ? String(result.data.matched) : "";
          out.textContent = result.ok && result.data ? `Would grant ${matchWords(result.data, fields.kind)}` : `Not counted: ${result.text}`.trim();
        }
      }, DRAFT_DELAY);
    };
  }

  /**
   * @param {Object} fields the draft as ruleDraft() reads it.
   * @param {boolean} enabled whether the rule starts on.
   * @returns {Promise<boolean>} whether the hub stored the signed rule.
   */
  async function createRule(fields, enabled) {
    const signed = await signedRule("/api/rules/sign", fields, "Rule", fields, (prepared) => {
      toast("Rule not created", fail(prepared), false);
      return true;
    });
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/rules", {...signed, enabled});
    toast(result.ok ? "Rule created" : "Rule not created", result.ok ? [] : fail(result), result.ok);
    return result.ok;
  }

  function ruleForm() {
    const kind = h("select", {class: "field", "aria-label": "Kind"}, Object.entries(RULE_KINDS).map(([value, label]) => h("option", {value}, label)));
    const target = targetSelect("Applies to", null);
    const targetField = h("label", {}, "Applies to", target);
    const tool = h("input", {class: "field", type: "text", placeholder: "Bash", value: "Bash", "data-history": "rule-tool"});
    const pattern = h("input", {class: "field", type: "text", placeholder: "make test*", "aria-label": "Pattern", "data-history": "rule-pattern"});
    const syntax = h("select", {class: "field", "aria-label": "Pattern type"}, h("option", {value: "glob"}, "Glob"), h("option", {value: "regex"}, "Regex: matches the whole command"));
    const syntaxField = h("label", {}, "Pattern type", syntax);
    const patternLabel = h("span", {}, SYNTAX_LABELS.glob);
    const scope = h("input", {class: "field", type: "text", value: "*", placeholder: "/home/…/Repositories/*", "data-history": "rule-scope"});
    const expiry = new Date(Date.now() + 7 * DAY * 1000);
    const expires = h("input", {class: "field", type: "date", value: localInput(expiry.getTime() / 1000).slice(0, 10), required: true});
    const enabled = h("input", {type: "checkbox", checked: true});
    const toolField = h("label", {}, "Tool (glob)", tool);
    const scopeField = h("label", {}, "Directory (glob)", scope);
    const hint = h("p", {class: "muted"});
    const live = h("p", {class: "muted", "data-live-count": "", "aria-live": "polite"}, "Counting …");
    const sync = () => {
      toolField.hidden = kind.value !== "ask";
      scopeField.hidden = kind.value === "decision";
      targetField.hidden = kind.value === "review";
      target.disabled = targetField.hidden;
      fillTargets(target);
      syntaxField.hidden = kind.value !== "ask";
      const regex = kind.value === "ask" && syntax.value === "regex";
      patternLabel.textContent = SYNTAX_LABELS[regex ? "regex" : "glob"];
      pattern.placeholder = regex ? "^make test [0-9]+$" : {ask: "make test*", review: "feature/*", decision: "* (agent pattern)"}[kind.value];
      hint.textContent = RULE_HINTS[kind.value];
    };
    kind.addEventListener("change", sync);
    syntax.addEventListener("change", sync);
    sync();
    const read = () => {
      const end = Date.parse(`${expires.value}T23:59:59`) / 1000;
      return {
        kind: kind.value,
        tool: kind.value === "ask" ? tool.value.trim() : "",
        pattern: pattern.value.trim() || (kind.value === "decision" ? "*" : ""),
        scope: kind.value === "decision" ? "*" : scope.value.trim(),
        expires: Number.isFinite(end) ? end : 0,
        agents: ruleAgents(kind.value, target.value),
        syntax: kind.value === "ask" ? syntax.value : "glob",
      };
    };
    const form = h("form", {class: "rule-form", "aria-label": "New rule"}, h("label", {}, "Kind", kind), targetField, toolField, syntaxField, h("label", {}, patternLabel, pattern), scopeField, h("label", {}, "Expires on", expires), h("label", {class: "check"}, enabled, "active"), h("button", {type: "submit", class: "btn primary", "data-sign": ""}, "Create rule"));
    const recount = draftCounter(read, live);
    form.addEventListener("input", recount);
    form.addEventListener("change", recount);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (await createRule(read(), enabled.checked)) {
        closeSheet();
      }
      await load();
    });
    recount();
    return [hint, live, form];
  }

  function openRuleSheet() {
    openSheet("New rule", ruleForm(), false);
  }

  /**
   * @param {string} label the section's name.
   * @param {HTMLElement} body what the section holds.
   * @returns {HTMLElement} the section as a card of its own leaf page.
   */
  const leafCard = (label, body) => h("section", {class: "card stack-tight", "aria-label": label}, h("h3", {}, label), body);

  /**
   * @returns {HTMLElement} the Controls screen with one builder per leaf of Nav.leaves("rules"); controlsPage() runs
   * only the builder of the leaf it shows, so every Rules section (Hub rules, GitHub skip rules, undo and dialogs,
   * Settings files, Never granted, Agent groups, Limits, Rule sets) is a leaf page of its own, and Machine steers the
   * energy preference (313; band, cap and Jobs nachrangig moved to Controls › Queue by 334 decision 3).
   */
  function rulesScreen() {
    const dom = firewallSections();
    return controlsPage({
      overview: () => [controlsOverview()],
      tools: () => [dom.tools],
      "rules/signed": () => [rulesList()],
      "rules/skips": () => [leafCard("GitHub skip rules", githubSkipsSection())],
      "rules/dialogs": () => [leafCard("Hub rules: undo, Claude dialogs, card pages, code review", hubRulesForm())],
      "rules/settings": () => [dom.settings],
      "rules/patterns": () => [dom.patterns],
      "rules/groups": () => [dom.groups],
      "rules/limits": () => [limitsLeaf()],
      "rules/sets": () => [dom.sets],
      "rules/routing": () => [routingPanel()],
      schedules: () => [schedulesPanel()],
      models: () => [modelsPanel()],
      agents: () => [agentLinesPanel()],
      notes: () => [notesPanel()],
      circles: () => [circlesPanel()],
      diffs: () => [diffsPanel()],
      keys: () => [keysPanel()],
      machine: () => [machineControls()],
      strip: () => [stripControls()],
    }, dom.bar);
  }
