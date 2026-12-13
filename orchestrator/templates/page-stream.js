  async function fetchEvents() {
    if (stream.busy) {
      stream.again = true;
      return;
    }
    const key = `${windowKey()}&${filterQuery()}`;
    if (stream.key !== key) {
      stream.key = key;
      stream.events = [];
      stream.entries = [];
      stream.last = 0;
      stream.tag = "";
    }
    stream.busy = true;
    try {
      const response = await fetch(`/api/events?${windowQuery()}&${filterQuery()}&after=${stream.last}`, {cache: "no-store", headers: stream.tag ? {"If-None-Match": stream.tag} : {}, signal: AbortSignal.timeout(STREAM_WAIT * 1000)});
      stream.quiet = response.status === 304;
      if (response.status === 304) {
        stream.error = "";
      } else if (response.ok) {
        const tag = response.headers.get("ETag") || "";
        const data = await response.json();
        if (stream.key === key) {
          const seen = new Set(stream.entries.map((entry) => entry.id));
          stream.events = data.events;
          stream.entries = [...stream.entries, ...data.entries.filter((entry) => !seen.has(entry.id))].sort((a, b) => a.ts - b.ts).slice(-STREAM_KEEP);
          stream.last = data.last;
          stream.sessions = data.sessions;
          stream.tag = tag;
          stream.error = "";
        }
      } else {
        stream.error = `${response.status} ${(await response.text()).trim()}`;
      }
    } catch (error) {
      if (error && error.name === "TimeoutError") {
        stream.error = `The hub did not answer within ${STREAM_WAIT} s; the next poll asks again.`;
      } else {
        ui.offline = true;
      }
    }
    stream.busy = false;
    drawStream(true);
    if (stream.again) {
      stream.again = false;
      fetchEvents();
    }
  }

  async function expand(entry, holder, button) {
    button.disabled = true;
    const response = await fetch(`/api/stream/${entry.ref.entry}`, {cache: "no-store"});
    if (response.ok) {
      const data = await response.json();
      entry.text = data.text;
      entry.ref.truncated = false;
      holder.textContent = data.text;
      vanish(button);
    } else {
      button.textContent = "No longer available";
    }
  }

  function focusSub(session, sub) {
    filter.view = "";
    filter.saved = "";
    filter.kinds = new Set(["transcript"]);
    filter.waiting = false;
    filter.session = session;
    filter.sub = sub;
    closePopup();
    if (ui.screen === "stream" && stream.dom) {
      refilter();
    } else {
      go("stream", null);
    }
  }

  function inboxOf(entry) {
    const id = entry.kind === "operator" ? entry.ref.task : entry.ref.id;
    return state.inbox.find((item) => item.kind === entry.kind && item.id === id) || null;
  }

  function kindPill(entry) {
    if (entry.kind === "radio") {
      return klass(entry.part);
    }
    if (entry.kind === "transcript") {
      return pill((PARTS.find(([id]) => id === entry.part) || [entry.part, entry.part])[1], PART_TONES[entry.part] || "neutral");
    }
    if (entry.kind === "operator" && entry.ref.check === "decision") {
      return pill("Decision", KIND_TONES.decision);
    }
    return pill((KINDS.find(([id]) => id === entry.kind) || [entry.kind, entry.kind])[1], KIND_TONES[entry.kind] || "neutral");
  }

  function extras(entry) {
    const ref = entry.ref;
    if (entry.kind === "review") {
      return [status(ref.status), ref.gate ? pill(ref.gate === "pass" ? "Gate green" : "Gate red", ref.gate === "pass" ? "ok" : "bad") : null];
    }
    if (entry.kind === "ask") {
      return [status(ref.status), ...ref.warnings.map((warning) => pill(warning, "bad"))];
    }
    if (entry.kind === "decision") {
      return [status(ref.status), ref.choice ? pill(ref.choice, "ok") : null];
    }
    if (entry.kind === "cron") {
      return [pill(ref.active ? "active" : "inactive", ref.active ? "ok" : "neutral")];
    }
    if (entry.kind === "operator" && ref.answered) {
      return [status("decided"), pill(ref.answered, "ok")];
    }
    if (entry.kind === "run" || entry.kind === "operator" || entry.kind === "register") {
      return [ref.status ? status(ref.status) : null];
    }
    if (entry.kind === "github") {
      return [pill(entry.part, entry.part === "merged" ? "ok" : entry.part === "closed" ? "neutral" : "info"),
        h("a", {class: "gh-event-link", href: ref.url, target: "_blank", rel: "noopener noreferrer", "data-github-event": ref.url}, `${ref.repo}#${ref.number}`)];
    }
    return [];
  }

  function body(entry) {
    if (entry.kind === "transcript") {
      const text = h("pre", {}, entry.text);
      const more = entry.ref.truncated ? h("button", {type: "button", class: "btn small ghost"}, "Show full text") : null;
      if (more) {
        more.addEventListener("click", () => expand(entry, text, more));
      }
      return [text, more];
    }
    if (entry.kind === "operator" && entry.ref.check === "decision") {
      return [h("p", {class: "text question"}, revealed(entry.title)), entry.text !== "-" ? h("p", {class: "text reason"}, revealed(entry.text)) : null];
    }
    if (entry.kind === "ask" || entry.kind === "operator") {
      return [entry.kind === "operator" && entry.text !== "-" ? h("p", {class: "text"}, entry.text) : null, entry.kind === "ask" && entry.ref.reason ? h("p", {class: "text reason"}, revealed(entry.ref.reason)) : null];
    }
    if (entry.kind === "review") {
      return [entry.ref.withdrawn_reason ? h("p", {class: "text reason"}, revealed(withdrawnWords(entry.ref.withdrawn_by, entry.ref.withdrawn_reason))) : null, entry.text ? h("pre", {class: "notes"}, entry.text) : null];
    }
    if (entry.kind === "cron") {
      const ref = entry.ref;
      const ended = ref.deleted ? [" · ended ", when(ref.deleted)] : [];
      return [entry.text ? h("pre", {}, entry.text) : null, h("span", {class: "muted"}, "created ", when(ref.created), ended)];
    }
    if (entry.kind === "run") {
      return [entry.text ? h("pre", {}, entry.text) : null];
    }
    const ledger = entry.kind === "radio" && entry.text ? RadioSet.ledgerOf(entry, state.messages, HUMAN) : null;
    return [entry.text ? h("p", {class: "text"}, mentionNodes(entry.text, ledger ? ledger.text : "")) : null];
  }

  /**
   * @param {Object} entry a stream entry.
   * @param {Object|null} item its waiting inbox item, or null.
   * @returns {HTMLElement|null} one code box with the entry's command and diff and the item's actions in its foot; a
   * review entry without a waiting item loads its diff on the eye's first click; null for an entry with neither.
   */
  function streamCode(entry, item) {
    const commanded = entry.kind === "ask" || (entry.kind === "operator" && entry.ref.check !== "decision");
    const late = entry.kind === "review" && !item;
    const key = `message:${entry.ts}/${entry.id}`;
    const opened = late && codeOpened(key, "preview");
    const diff = item ? diffBlocks(item) : opened ? diffBlocks({kind: "review", id: entry.ref.id, diff: 0}) : null;
    if (!commanded && !diff && !late) {
      return null;
    }
    const text = entry.kind === "ask" ? entry.text : entry.title;
    const where = entry.kind === "ask" ? entry.ref.cwd : entry.ref.directory;
    const missing = late ? h("p", {class: "muted"}, opened ? "No diff stored for this review." : "The eye loads the diff of this review.") : null;
    return codeBox(key, "preview", [commanded ? h("div", {class: "command", "data-path": where || "-"}, commandChip(text, item ? "approve" : "")) : null, commanded ? h("span", {class: "muted code-where"}, `in ${dash(where)}`) : null, diff || missing],
      commanded ? text : "", item ? actionsFor(item) : [], late ? drawStream : null);
  }

  function eventRow(entry) {
    const answered = entry.kind === "operator" && entry.ref.answered;
    const item = entry.waiting && !answered ? inboxOf(entry) : null;
    const code = streamCode(entry, item);
    const choice = item ? choiceOf(item, () => {}) : null;
    const alarm = entry.kind === "radio" && (entry.part === "mayday" || entry.part === "pan-pan");
    const renamed = entry.now && entry.now !== entry.agent ? h("span", {title: `now: ${entry.now}`}, agentLink(entry.agent)) : agentLink(entry.agent);
    const who = entry.agent ? renamed : entry.session ? h("strong", {title: entry.session}, entry.session.slice(0, 8)) : null;
    const headline = entry.kind === "transcript" || entry.kind === "ask" || entry.kind === "operator" ? null : h("span", {class: "headline"}, Receipts.headline(entry));
    const blocked = (item && item.blocked) || (entry.kind === "operator" && entry.ref.blocked) || (entry.ref && entry.ref.status === "claude" ? IN_CLAUDE_HINT : "") || "";
    const ledger = entry.kind === "radio" && entry.text ? RadioSet.ledgerOf(entry, state.messages, HUMAN) : null;
    return h("li", {class: `entry k-${entry.kind}${entry.waiting && !answered ? " waiting" : ""}${alarm ? " alarm" : ""}`, "data-ref": item ? keyOf(item) : null, "data-item": `message:${entry.ts}/${entry.id}`, "data-to": item && item.to ? item.to : null, "data-sent": ledger ? ledger.id : null,
      "data-blocked": blocked ? "" : null, "data-answered": answered ? "" : null, title: blocked || null},
      h("div", {class: "msg-meta"}, when(entry.ts), kindPill(entry), extras(entry), entry.kind === "operator" ? needsStampFor(entry.ref.task) : null),
      h("div", {},
        h("div", {class: "route"}, who, entry.sub ? h("button", {type: "button", class: "linkish muted", on: {click: () => focusSub(entry.session, entry.sub)}}, `› Subagent ${entry.sub.slice(0, 12)}`) : null, entry.kind === "ask" ? h("strong", {}, entry.title) : null, headline),
        entry.kind === "decision" && choice ? choice : [body(entry), choice],
        entry.kind === "radio" ? readerRow(entry.ref) : null,
        blocked ? h("p", {class: "item-blocked"}, icon("bi-slash-circle"), blocked) : null,
        code,
        item && item.job ? consoleOf(item.job) : null,
        item ? feedbackList(keyOf(item)) : null,
        item && !code ? h("div", {class: "line-actions"}, actionsFor(item)) : null));
  }

  const BEHIND_FOOTER = ["expired", "stale"];

  /**
   * @returns {Object[]} the expired and stale requests the Stream keeps behind its footer line, the newest first; one
   * open in Claude is open and stays inline with its "open in Claude" status.
   */
  const staleRequests = () => [...state.inbox, ...(state.lapsed || [])].filter((item) => BEHIND_FOOTER.includes(item.request)).sort((a, b) => b.ts - a.ts);

  /**
   * @param {Object} entry a stream entry.
   * @param {Set<string>} behind kind:id of every staleRequests() item.
   * @param {Set<string>} told the hub jobs of the failed rows whose operator entry the feed shows.
   * @returns {boolean} whether the feed leaves the entry out: an expired or stale request, which only the footer lists,
   * the runner's line of a failed row the feed already shows once, and a GitHub event of an owner or repository
   * GitHubInbox.hide() hides.
   */
  function streamHides(entry, behind, told) {
    const ref = entry.ref || {};
    return behind.has(`${entry.kind}:${entry.kind === "operator" ? ref.task : ref.id}`) || (entry.kind === "run" && told.has(ref.job)) || (entry.kind === "github" && !GitHubInbox.shownRepo(ref.repo));
  }

  /**
   * @param {Object[]} items staleRequests().
   * @returns {HTMLElement|null} one collapsed line naming how many stale requests wait and the count per kind; opened it
   * lists them in place with select all and Delete N. Null without any.
   */
  function staleFooter(items) {
    if (!items.length) {
      return null;
    }
    const words = BEHIND_FOOTER.map((kind) => [kind, items.filter((item) => item.request === kind).length]).filter(([, count]) => count).map(([kind, count]) => `${count} ${kind}`).join(" · ");
    const row = (item) => h("li", {class: `entry k-${item.kind}`, "data-ref": keyOf(item), "data-request": item.request},
      h("div", {class: "msg-meta"}, when(item.ts), pill(ITEM_LABELS[item.kind], KIND_TONES[item.kind]), pill(item.request, REQUEST_TONES[item.request]), item.agent ? agentLink(item.agent) : null),
      h("p", {class: "text stale-title"}, revealed(item.title)));
    return h("details", {class: "card stale-footer", "data-key": "stale-footer", open: triage.footer, on: {toggle: (event) => {
      triage.footer = event.currentTarget.open;
    }}}, h("summary", {title: `Expired and stale requests: ${words}; open to select and delete them`}, `${items.length} stale ${items.length === 1 ? "request" : "requests"}`, h("span", {class: "muted"}, ` · ${words}`)),
    triagePicker(TRIAGE_FOOTER, items), h("ol", {class: "stale-list"}, items.map(row)));
  }

  /**
   * @param {Object[]} backlog staleRequests(), the requests the Stream's footer holds instead of its rows.
   * @returns {Object[]} the entries the Stream lists, newest first: inside the time range, not hidden by streamHides(),
   * of an agent agentRowShown() shows and of a record expiryShown() lets through; the Stream widget on Home lists the
   * same rows (250).
   */
  function streamRows(backlog) {
    const behind = new Set(backlog.map((item) => `${item.kind}:${item.id}`));
    const told = new Set(state.inbox.filter((item) => item.request === "failed" && !item.settled).map((item) => item.job.id));
    const floor = live() && ui.preset > 0 ? nowSeconds() - ui.preset : -Infinity;
    return [...stream.events, ...stream.entries.filter((entry) => entry.ts >= floor)].filter((entry) => !streamHides(entry, behind, told) && agentRowShown(entry.session, entry.agent) && expiryShown(entry.ref)).sort((a, b) => b.ts - a.ts || (a.id < b.id ? 1 : -1));
  }

  /**
   * @param {boolean|string} [polled] true from a poll: the rows stay when the shown entries, their inbox items, the
   * stale requests and the error are unchanged; "paged" from the leaf pager (a page turn or the leaf fit): the
   * list swaps at once, so the fit measures the new page, and a row whose entry and inbox item are unchanged stays the
   * same element, its console repainted in place; any other call redraws them.
   */
  function drawStream(polled) {
    if (!stream.dom || ui.screen !== "stream") {
      return;
    }
    const backlog = staleRequests();
    const rows = streamRows(backlog);
    const footer = backlog.filter(expiryShown);
    const kept = rows.slice(0, FEED_LIMIT);
    const {shown, pager} = pagedRows("stream", kept, () => drawStream("paged"));
    stream.dom.count.textContent = `${rows.length} entries${live() ? " · following live" : ""}`;
    const footing = footer.length ? [footer.map((item) => [item.kind, item.id, item.request, item.title, item.ts]), triage.footer, triage.picked.get(TRIAGE_FOOTER) || [], ui.busy] : null;
    const items = shown.map((entry) => (entry.waiting ? inboxOf(entry) : null));
    const drawn = JSON.stringify([shown, items.map((item) => item && withoutOutput(item)), rows.length, stream.error, rows.length ? null : [stream.busy, activeWaiting()], footing, lifeSig()]);
    if (polled === true && drawn === stream.dom.drawn) {
      repaintConsoles(state.inbox);
      return;
    }
    stream.dom.drawn = drawn;
    if (stream.error) {
      fadeSwap(stream.dom.list, [emptyState("Stream not readable", stream.error)]);
      return;
    }
    const paged = polled === "paged";
    const base = JSON.stringify([rows.length, footing, lifeSig()]);
    const sigs = shown.map((entry, at) => JSON.stringify([entry, items[at] && withoutOutput(items[at])]));
    const cache = paged && stream.dom.rows && stream.dom.rows.base === base ? stream.dom.rows.nodes : new Map();
    const keyOfEntry = (entry) => `${entry.ts}/${entry.id}`;
    const nodes = shown.map((entry, at) => {
      const was = cache.get(keyOfEntry(entry));
      return was && was.sig === sigs[at] ? was.node : tintEntry(eventRow(entry), entry);
    });
    stream.dom.rows = {base, nodes: new Map(shown.map((entry, at) => [keyOfEntry(entry), {sig: sigs[at], node: nodes[at]}]))};
    fadeSwap(stream.dom.list, [rows.length
      ? h("div", {class: "card flush"}, h("ol", {class: "feed"}, nodes), pager,
        rows.length > kept.length ? h("p", {class: "footnote"}, `${rows.length - kept.length} older entries hidden; narrow down with a filter or the time range.`) : null)
      : emptyState(stream.busy ? "Loading …" : "No entries", activeWaiting() ? "Nothing is waiting for you right now." : "Nothing in the chosen time range and filter."), staleFooter(footer)],
    (root, swap) => keepTyping(root, () => keepScroll(root, swap)), paged);
    if (paged) {
      repaintConsoles(state.inbox);
    }
  }

  function streamScreen() {
    const search = h("input", {type: "search", "data-history": "stream-search", placeholder: "Search … agent:Name kind:radio since:2h (/)", value: filter.q, "aria-label": "Search the stream: words, agent:, kind: and since:", on: {input: (event) => {
      filter.q = event.target.value;
      filter.saved = "";
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(fetchEvents, 300);
    }}});
    const count = h("span", {class: "muted"});
    const kinds = h("div", {class: "chips", role: "group", "aria-label": "Kinds"});
    const parts = h("div", {class: "chips", role: "group", "aria-label": "Transcript parts"});
    const saved = h("div", {class: "chips", role: "group", "aria-label": "Saved views"});
    const focus = h("div", {class: "chips"});
    const list = h("div", {"data-panel": "stream"});
    const options = h("div", {class: "stack stream-filters", role: "group", "aria-label": "Stream filters"}, focus,
      h("h3", {}, "Kinds"), kinds, h("h3", {}, "Transcript parts"), parts, h("h3", {}, "Saved views"), saved, h("h3", {}, "Custom time range"), customRange());
    stream.dom = {search, count, kinds, parts, saved, focus, list, options};
    window.setTimeout(() => {
      drawFilters();
      drawStream();
      fetchEvents();
    }, 0);
    return h("div", {}, PageBar.tools("stream", boxHead("Stream", "filters stream-head", search, count)), list);
  }

  /**
   * @returns {number} how many Stream filters of the one filter's page group are set: kinds or waiting off the picked
   * Stream view (a custom pick or a saved view), transcript parts narrowed, and an agent, session or subagent focus.
   */
  const streamFilterActive = () => [!filter.view, filter.parts.size !== PARTS.length, Boolean(filter.agent || filter.session || filter.sub)].filter(Boolean).length;

  function streamFilterReset() {
    if (!filter.view) {
      filter.view = STREAM_START;
      filter.saved = "";
    }
    filter.parts = new Set(PARTS.map(([id]) => id));
    filter.agent = "";
    filter.session = "";
    filter.sub = "";
    if (stream.dom) {
      refilter();
    }
  }

  const streamFilterSig = () => JSON.stringify([filter.view, filter.saved, [...filter.kinds], filter.waiting, [...filter.parts], filter.agent, filter.session, filter.sub]);
