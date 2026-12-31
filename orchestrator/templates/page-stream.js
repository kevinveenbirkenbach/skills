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
      Object.assign(stream, {quiet: response.status === 304, gone: false});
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
        [ui.offline, stream.gone, stream.error] = [true, true, ""];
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
      showText(holder, data.text);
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

  /**
   * @param {Object} entry a stream entry.
   * @returns {Object|null} the message of the hub's ledger a radio entry of the operator came from, else null.
   */
  const entryLedger = (entry) => (entry.kind === "radio" && entry.text ? RadioSet.ledgerOf(entry, state.messages, HUMAN) : null);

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
      return [h("p", {class: "text question"}, revealedLines(entry.title)), entry.text !== "-" ? h("p", {class: "text reason"}, revealedLines(entry.text)) : null];
    }
    if (entry.kind === "ask" || entry.kind === "operator") {
      return [entry.kind === "operator" && entry.text !== "-" ? h("p", {class: "text"}, entry.text) : null, entry.kind === "ask" && entry.ref.reason ? h("p", {class: "text reason"}, revealed(entry.ref.reason)) : null];
    }
    if (entry.kind === "decision" && entry.ref.withdrawn_reason) {
      return takenBack(entry);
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
    const ledger = entryLedger(entry);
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
    return codeBox(key, "preview", [commanded ? h("div", {class: "command", "data-path": where || "-"}, commandChip(text, item ? "approve" : "")) : null, commanded ? h("span", {class: "muted code-where"}, `in ${dash(where)}`, item ? needLine(item) : null) : null, diff || missing],
      commanded ? text : "", item ? actionsFor(item) : [], late ? drawStream : null);
  }

  /**
   * @param {Object} entry a stream entry.
   * @returns {boolean} whether it waits for the operator: a waiting entry that is not answered yet.
   */
  const entryWaits = (entry) => Boolean(entry.waiting && !(entry.kind === "operator" && entry.ref.answered));
  const entryAlarm = (entry) => entry.kind === "radio" && (entry.part === "mayday" || entry.part === "pan-pan");

  /**
   * @param {Object} entry a stream entry.
   * @returns {Object|null} the inbox item it waits with, null for an entry that does not wait.
   */
  const entryItem = (entry) => (entryWaits(entry) ? inboxOf(entry) : null);

  /**
   * @param {Object} entry a stream entry.
   * @returns {Object} {attrs, parts, blocked, item}: the attributes of its element, parts(), which draws the whole
   * entry with every action it has, why it is blocked ("" when it is not) and its waiting inbox item, or null.
   */
  function entryLook(entry) {
    const answered = entry.kind === "operator" && entry.ref.answered;
    const item = entryItem(entry);
    const alarm = entryAlarm(entry);
    const blocked = (item && item.blocked) || (entry.kind === "operator" && entry.ref.blocked) || (entry.ref && entry.ref.status === "claude" ? IN_CLAUDE_HINT : "") || "";
    const ledger = entryLedger(entry);
    const attrs = {class: `entry k-${entry.kind}${entryWaits(entry) ? " waiting" : ""}${alarm ? " alarm" : ""}`, "data-ref": item ? keyOf(item) : null, "data-item": `message:${entry.ts}/${entry.id}`, "data-to": item && item.to ? item.to : null, "data-sent": ledger ? ledger.id : null,
      "data-blocked": blocked ? "" : null, "data-answered": answered ? "" : null};
    const parts = () => {
      const code = streamCode(entry, item);
      const choice = item ? choiceOf(item, () => {}) : null;
      const headline = entry.kind === "transcript" || entry.kind === "ask" || entry.kind === "operator" ? null : h("span", {class: "headline"}, Receipts.headline(entry));
      return [h("div", {class: "msg-meta"}, when(entry.ts), kindPill(entry), extras(entry), entry.kind === "operator" ? [needsStampFor(entry.ref.task), rowAwaited(entry.ref.task)] : null),
        h("div", {},
          h("div", {class: "route"}, entrySender(entry), entry.sub ? h("button", {type: "button", class: "linkish muted", on: {click: () => focusSub(entry.session, entry.sub)}}, `› Subagent ${entry.sub.slice(0, 12)}`) : null, entry.kind === "ask" ? h("strong", {}, entry.title) : null, headline),
          entry.kind === "decision" && choice ? choice : [body(entry), choice],
          entry.kind === "radio" ? readerRow(entry.ref) : null,
          blocked ? h("p", {class: "item-blocked"}, icon("bi-slash-circle"), blocked) : null,
          code,
          item && item.job ? consoleOf(item.job) : null,
          item ? feedbackList(keyOf(item)) : null,
          item && !code ? h("div", {class: "line-actions"}, actionsFor(item)) : null)];
    };
    return {attrs, parts, blocked, item};
  }

  /**
   * @param {Object} entry a stream entry.
   * @param {Object} [look] ringedFace()'s look, as for a face of another size than the usual one.
   * @returns {Node|null} who it is of: the agent with its face, under its name of that time, else the start of its
   * session id; null without either.
   */
  function entrySender(entry, look) {
    const link = agentLink(entry.agent, false, null, look);
    const renamed = entry.now && entry.now !== entry.agent ? h("span", {title: `now: ${entry.now}`}, link) : link;
    return entry.agent ? renamed : entry.session ? h("strong", {title: entry.session}, entry.session.slice(0, 8)) : null;
  }

  /**
   * @param {Object} entry a stream entry.
   * @returns {string} what the agent it belongs to is called now, the start of its session id for one without a name,
   * "–" for an entry of no agent.
   */
  const ownerName = (entry) => {
    const name = people()[entry.session] ? nameOf(entry.session) : entry.now || entry.agent || entry.session.slice(0, 8);
    return name === "" ? "–" : name;
  };

  /**
   * @param {Object} entry a stream entry.
   * @returns {Node} the agent it belongs to with a face of ROW_FACE pixels, under the name it has now.
   */
  function entryOwner(entry) {
    if (!entry.agent) {
      return h("span", {class: "agent-link"}, ownerName(entry));
    }
    return agentLink(people()[entry.session] ? entry.session : ownerName(entry), false, null, {px: ROW_FACE});
  }

  /**
   * @param {Object} entry a stream entry.
   * @returns {HTMLElement} the whole entry as a row of a feed, as Home's tiles list it; the hint of why it is blocked
   * sits on the row.
   */
  function eventRow(entry) {
    const look = entryLook(entry);
    const row = h("li", look.attrs, look.parts());
    if (look.blocked) {
      FullText.tip(row, look.blocked);
    }
    return row;
  }

  const STREAM_LINE = 400;

  /**
   * @param {...string} texts parts of a line.
   * @returns {string} them as one line: joined, line breaks as spaces, cut after STREAM_LINE characters with an
   * ellipsis, and every character that hides or reorders text made visible (revealed()).
   */
  function entryWords(...texts) {
    const line = texts.filter((text) => text && text !== "-").join(" · ").replace(/\s+/g, " ").trim();
    return revealed(line.length > STREAM_LINE ? `${line.slice(0, STREAM_LINE)}…` : line);
  }

  /**
   * @param {Object} entry a stream entry.
   * @returns {Array<Node|string>} what its one line says: the headline of a review, a decision or a job, else its
   * text. The command of an ask or of an operator row is a command chip there too (215), on one line beside its tool
   * or its reason; a click on it is a click on the line (CHIP_LINE), and the open entry shows a waiting one whole, in
   * its approval form, where alone it can be approved, with Copy beside it.
   */
  function entryLine(entry) {
    if (entry.kind === "ask") {
      return [h("span", {}, entryWords(entry.title)), commandChip(entry.text, CHIP_LINE)];
    }
    if (entry.kind === "operator" && entry.ref.check !== "decision") {
      return [commandChip(entry.title, CHIP_LINE), h("span", {}, entryWords(entry.text))];
    }
    return [entryWords(entry.kind === "radio" || entry.kind === "transcript" ? "" : entry.title, entry.kind === "review" || entry.kind === "decision" ? "" : entry.text)];
  }

  /**
   * @param {Object} entry a stream entry.
   * @param {Object|null} item its waiting inbox item, or null.
   * @returns {Array} what the entry draws of the state beside itself and the item: its message in the ledger, the
   * feedback and the line comments on the item, the rings of its sender and of its readers, and what an operator row waits
   * for outside.
   */
  function entryBeside(entry, item) {
    const ledger = entryLedger(entry);
    const ref = item ? keyOf(item) : "";
    const readers = entry.kind === "radio" ? Receipts.strip(entry.ref).shown.map((reader) => reader.session || reader.name) : [];
    return [ledger ? [ledger.id, ledger.text] : null, item ? [Diffs.feedbackOf(state.messages, ref), lineMarksOf(ref)] : null, [entry.agent, ...readers].filter(isAgent).map(principalRings), entry.kind === "operator" ? awaitedOf(entry.ref.task) : null];
  }

  /**
   * @param {Object} entry a stream entry.
   * @returns {Object} the entry as a row of rowBox(): its key, its look and what the views draw of it. Why it is
   * blocked is a hint on its kind; the name of its tint is the row's data-hint, which the foot of the box shows.
   * sig() holds ui.busy for a waiting entry, whose buttons are switched off while something is sent.
   */
  function entryRow(entry) {
    let look = null;
    const seen = () => look || (look = entryLook(entry));
    const radio = entry.kind === "radio" && entry.agent;
    const ref = entry.ref || {};
    return {key: `${entry.ts}/${entry.id}`, ts: entry.ts, who: entry.session,
      get name() {
        return ownerName(entry);
      },
      get to() {
        return radio ? Receipts.sentTo(ref) : "";
      },
      get text() {
        return entryLine(entry);
      },
      stamp: `${entry.waiting ? 1 : 0}${ref.status || ""}${ref.answered || ""}${ref.choice || ""}${ref.gate || ""}`, waiting: entryWaits(entry), alarm: entryAlarm(entry),
      sig: () => {
        const item = entryItem(entry);
        return JSON.stringify([entry, item && withoutOutput(item), item ? ui.busy : null, entryBeside(entry, item)]);
      },
      owner: () => entryOwner(entry), sender: () => entrySender(entry, {px: ROW_FACE}) || h("span", {class: "agent-link"}, "–"), tag: () => kindPill(entry), whole: () => seen().parts(),
      get attrs() {
        return seen().attrs;
      },
      dress: (node, tipped) => {
        if (seen().blocked) {
          FullText.tip(tipped, seen().blocked);
        }
        const tint = CardTint.tintOf(streamTintLook(entry));
        node.dataset.hint = revealed(tint.tip);
        return paintTint(node, tint, null);
      }};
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
   * @param {Object} entry a stream entry.
   * @returns {boolean} whether its agent lets it show: agentRowShown(), but what waits for the operator stays when its
   * agent went silent, and goes only with a pick of other agents.
   */
  const entryShown = (entry) => (entryWaits(entry) ? agentPicked([entry.session, entry.agent].filter(Boolean)) : agentRowShown(entry.session, entry.agent));

  /**
   * @param {Object[]} backlog staleRequests(), the requests the Stream's footer holds instead of its rows.
   * @returns {Object[]} the entries the Stream lists, newest first: inside the time range, not hidden by streamHides(),
   * of an agent entryShown() lets show and of a record expiryShown() lets through; the Stream widget on Home lists the
   * same rows (250).
   */
  function streamRows(backlog) {
    const behind = new Set(backlog.map((item) => `${item.kind}:${item.id}`));
    const told = new Set(state.inbox.filter((item) => item.request === "failed" && !item.settled).map((item) => item.job.id));
    const floor = live() && ui.preset > 0 ? nowSeconds() - ui.preset : -Infinity;
    return [...stream.events, ...stream.entries.filter((entry) => entry.ts >= floor)].filter((entry) => !streamHides(entry, behind, told) && entryShown(entry) && expiryShown(entry.ref)).sort((a, b) => b.ts - a.ts || (a.id < b.id ? 1 : -1));
  }

  const STREAM_TICKS = 240;
  const STREAM_CUSTOM = "custom";

  /**
   * @param {Object[]} rows the rows the Stream shows, the newest first.
   * @returns {number[]} [from, to] in seconds, the time they span: the picked range up to now or to the moment looked
   * back at, without a range from the oldest row on. A live end moves in steps of one STREAM_TICKS part of the
   * range, at least a minute, so a poll without news leaves the span as it is.
   */
  function streamRange(rows) {
    const step = Math.max(60, ui.preset / STREAM_TICKS);
    const to = ui.asOf === null ? Math.ceil(nowSeconds() / step) * step : ui.asOf;
    return [ui.preset > 0 ? to - ui.preset : Math.min(to - step, rows.length ? rows[rows.length - 1].ts : to), to];
  }

  const streamEmpty = () => (stream.error ? emptyState("Stream not readable", stream.error)
    : stream.gone ? emptyState("No connection", "The hub does not answer; the page keeps asking.")
    : emptyState(stream.busy ? "Loading …" : "No entries", activeWaiting() ? "Nothing is waiting for you right now." : "Nothing in the chosen time range and filter."));

  /**
   * @param {boolean|string} [polled] true from a poll: every row stays while the entries, their inbox items, the
   * view, the stale requests and the error are unchanged; "paged" from the box itself (a page turn, a pick, another
   * size); any other call redraws. A row whose entry and inbox item are unchanged stays the same element either
   * way, its console repainted in place.
   */
  function drawStream(polled) {
    if (!stream.dom || ui.screen !== "stream") {
      return;
    }
    const backlog = staleRequests();
    const rows = stream.error ? [] : streamRows(backlog);
    const footer = backlog.filter(expiryShown);
    const {box, views} = stream.dom;
    const name = filter.view || STREAM_CUSTOM;
    if (box.name !== name) {
      Object.assign(box, {name, drawn: ""});
      rowRewind(box);
      box.root.dataset.rows = name;
      views.fill();
    }
    stream.dom.count.textContent = `${rows.length} entries${live() ? " · following live" : ""}`;
    const footing = footer.length ? JSON.stringify([footer.map((item) => [item.kind, item.id, item.request, item.title, item.ts]), triage.picked.get(TRIAGE_FOOTER) || [], ui.busy]) : "";
    if (footing !== stream.dom.footing || (polled !== true && polled !== "paged")) {
      stream.dom.footing = footing;
      stream.dom.footer = staleFooter(footer);
      syncRows(stream.dom.list, [box.root, ...(stream.dom.footer ? [stream.dom.footer] : [])]);
    }
    if (stream.dom.footer) {
      drawStale(footer);
    }
    drawRowBox(box, rows.map(entryRow), {polled: polled === true, fresh: polled !== true && polled !== "paged", range: streamRange(rows), note: null, mark: JSON.stringify([stream.error, rows.length ? null : [stream.busy, stream.gone, activeWaiting()], lifeSig()])});
    repaintConsoles(state.inbox);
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
    const box = rowBox(filter.view || STREAM_CUSTOM, {label: "Stream entries", list: "feed", pager: "stream", who: "Agent", empty: streamEmpty}, () => drawStream("paged"));
    const views = rowSwitch(box, (attrs) => keyAttrs("stream-view", attrs), (attrs) => keyAttrs("stream-view-back", attrs));
    const list = h("div", {class: "rows-screen-list", "data-panel": "stream"}, box.root);
    const options = h("div", {class: "stack stream-filters", role: "group", "aria-label": "Stream filters"}, focus,
      h("h3", {}, "Kinds"), kinds, h("h3", {}, "Transcript parts"), parts, h("h3", {}, "Saved views"), saved, h("h3", {}, "Custom time range"), customRange());
    stream.dom = {search, count, kinds, parts, saved, focus, list, options, box, views, footer: null, footing: ""};
    window.setTimeout(() => {
      drawFilters();
      fetchEvents();
      drawStream();
    }, 0);
    return h("div", {class: "rows-screen"}, PageBar.tools("stream", boxHead("Stream", "filters stream-head", search, count, views.node)), list);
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
