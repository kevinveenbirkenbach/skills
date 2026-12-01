  const MATCH_PEEKS = 2;
  const LONG_PRESS = 550;
  const PRESS_SLOP = 10;
  const MATCH_KINDS = {commit: ["Commit", "info", "bi-git"], command: ["Command", "warn", "bi-terminal"], ask: ["Ask", "warn", "bi-shield-lock"], decision: ["Decision", "info", "bi-signpost-split"], rule: ["Rule", "neutral", "bi-shield-check"]};
  const MATCH_VERDICTS = {accept: ["Accept", "ok", "bi-check-lg"], reject: ["Reject", "bad", "bi-x-lg"], drop: ["Drop (expired)", "neutral", "bi-trash"]};
  const SWIPE_SHARE = 0.25;
  const SWIPE_UP = 80;
  const FEEDBACK_LIMIT = 2000;
  const FLY_MS = 400;
  const CONFETTI = 28;
  const CONFETTI_GONE = 9000;
  const DROPS_KEPT = 200;
  const PATTERNS = ["dots", "stripes", "waves", "grid", "rings"];
  const RELEASE = "release";
  const MATCH_STAMPS = {running: "RUNNING", queued: "QUEUED", stale: "STALE", expired: "EXPIRED", claude: "IN CLAUDE", blocked: "BLOCKED"};
  const lapsedCard = (card) => card.blocked_kind === "expired" || card.blocked_kind === "claude";
  const droppable = (card) => card.blocked_kind === "expired";
  const SHUFFLE_GLIDE_MS = 1000;
  const SHUFFLE_REST_MS = 2000;
  const MATCH_PAGE = "tasks/match";
  const MATCH_TILE = "panel:tasks/match";
  const HIDDEN_CARDS = "hidden-cards";
  const HIDDEN_KEPT = 500;

  /**
   * @param {object} card a card as /api/match serves it.
   * @returns {boolean} whether it waits on the operator: false while it is blocked on the runner (QUEUED, RUNNING or
   * any other block), true for an acting card and for a lapsed one (lapsedCard()), which a reject drops or answers.
   */
  const needsAction = (card) => !card.blocked || lapsedCard(card);

  /**
   * @param {object} card a lapsed card (lapsedCard()) with its expires time in epoch seconds.
   * @returns {string} the stamp's tooltip: the clock time its hook stopped waiting and how long ago, as "expired 14:02,
   * 12 minutes ago", for a card whose dialog is still open in Claude as "open in Claude since 14:02, 12 minutes ago".
   */
  function expiredWords(card) {
    const since = `${clock.format(stampOf(card.expires))}, ${ago(card.expires)}`;
    return card.blocked_kind === "claude" ? `open in Claude since ${since}` : `expired ${since}`;
  }

  /**
   * @param {object} card a card as /api/match serves it.
   * @returns {string} why it is greyed, a MATCH_STAMPS key: stale first, else its blocked_kind (running or queued), any
   * other block as blocked; "" for a card that can act.
   */
  function greyStamp(card) {
    if (card.stale) {
      return "stale";
    }
    if (!card.blocked) {
      return "";
    }
    return Object.hasOwn(MATCH_STAMPS, card.blocked_kind) ? card.blocked_kind : "blocked";
  }

  /**
   * @param {object} card a card as /api/match serves it.
   * @param {string} stamp its greyStamp().
   * @returns {?Element} the note "in CLI" under a RUNNING or QUEUED stamp that a CLI mark set (blocked_by "cli"), else
   * null.
   */
  const cliNote = (card, stamp) => (card.blocked_by === "cli" && (stamp === "running" || stamp === "queued") ? h("small", {class: "match-stamp-note"}, "in CLI") : null);

  const MATCH_SHOWS = [...Object.entries(MATCH_KINDS).map(([kind, [word]]) => [kind, word]), ["expired", "Expired"], ["stale", "Stale"], ["greyed", "Greyed"], ...GitHubInbox.SOURCES];
  const SHOW_GROUPS = [["Source", GitHubInbox.SOURCES.map(([key]) => key)], ["Kind", Object.keys(MATCH_KINDS)], ["State", ["expired", "stale", "greyed"]]];
  const SHOW_STATES = {stale: "stale", expired: "expired", claude: "expired", running: "greyed", queued: "greyed", blocked: "greyed"};
  const showState = (card) => SHOW_STATES[greyStamp(card)] || "";
  const SHARED_CARD_KEYS = ["agent", "repo"];

  /**
   * @param {object} card a Match card.
   * @returns {boolean} whether the shared filter of every task view (156) lets it through: its agent: and repo:
   * values apply to the card's agent and repository; the task keys a card lacks leave it alone.
   */
  function sharedShown(card) {
    const text = SHARED_CARD_KEYS.reduce((query, key) => TaskQuery.withValues(query, key, TaskQuery.valuesOf(taskView.q, key)), "");
    return !text || TaskQuery.matches(TaskQuery.parse(text), {task: card.id, worker: card.agent || "-", roles: {}, repo: card.repo || "", title: card.title || ""}, taskQueryContext());
  }

  const shownCard = (card, hidden) => !hidden.has(card.kind) && !hidden.has(showState(card)) && GitHubMatch.sourceShown(card, hidden) && sharedShown(card);
  const hiddenWords = (count) => `${count} hidden`;
  const allHiddenWords = (count) => `${count} ${count === 1 ? "card" : "cards"} hidden by your filter`;

  /**
   * @param {Array<object>} open the undecided cards.
   * @param {Set<string>} hidden the MATCH_SHOWS keys the Show filter hides.
   * @returns {number} how many of them wait on the operator (neither stale nor blocked) and the Show filter hides; the
   * eye hides a card on purpose, so it is not counted.
   */
  const waitsHidden = (open, hidden) => open.filter((card) => !card.stale && !card.blocked && !shownCard(card, hidden)).length;
  const matchWidget = () => (matchView.dom && matchView.dom.home ? MATCH_TILE : MATCH_PAGE);

  /**
   * @returns {Set<string>} the MATCH_SHOWS keys the Show section of the Match widget's funnel hides, kept per widget
   * in the view store; any other stored value is ignored.
   */
  function matchHidden() {
    return new Set([...Funnel.flipped(matchWidget(), "show")].filter((key) => MATCH_SHOWS.some(([one]) => one === key)));
  }

  /**
   * @returns {boolean} whether the funnel switch "Show hidden cards" of the Match widget is on.
   */
  const veilsShown = () => Funnel.flipped(matchWidget(), "show").has(HIDDEN_CARDS);

  /**
   * @returns {Set<string>} the cardKey() of every card this browser hid with its eye; a card whose hash changed since
   * has another key, so it shows again.
   */
  function veiledKeys() {
    const kept = stored(STORE.hiddenCards, []);
    return new Set(Array.isArray(kept) ? kept.filter((key) => typeof key === "string") : []);
  }

  /**
   * @param {object} card a Match card.
   * Hides it in this browser when shown, shows it again when hidden; the newest HIDDEN_KEPT keys are kept.
   */
  function toggleVeil(card) {
    const key = cardKey(card);
    const veiled = veiledKeys();
    const kept = [...veiled].filter((one) => one !== key);
    keep(STORE.hiddenCards, (veiled.has(key) ? kept : [...kept, key]).slice(-HIDDEN_KEPT));
    drawMatch(true);
  }

  /**
   * @param {object} card the front card.
   * @param {boolean} veiled whether its eye hid it; it only shows while the funnel switch "Show hidden cards" is on.
   * @returns {HTMLElement} the eye at its top right corner: open to hide the card, crossed to show it again.
   */
  function veilButton(card, veiled) {
    const label = veiled ? "Unhide card" : "Hide card";
    const hint = veiled ? "Unhide card: back in the deck in this browser" : "Hide card: out of the deck in this browser until its content changes; the funnel switch Show hidden cards brings it back";
    const run = (event) => {
      event.stopPropagation();
      toggleVeil(card);
    };
    return h("button", {type: "button", class: "match-veil", "data-veiled": String(veiled), "aria-pressed": String(veiled), ...named(label, hint), on: {click: run}}, icon(veiled ? "bi-eye-slash" : "bi-eye"));
  }

  /**
   * @param {Array<object>} cards the cards in stack order.
   * @param {Set<string>} hidden the MATCH_SHOWS keys the Show filter hides.
   * @param {Set<string>} [veiled] the cardKey() of the cards hidden with their eye, left out while they show.
   * @returns {object} open: the undecided cards; shown: those of them the filter and the eyes let through; hidden: how
   * many they hide. A decided card is never hidden: it stays on the release card and goes out with the release.
   */
  function showSplit(cards, hidden, veiled) {
    const open = cards.filter((card) => !decisionOf(card));
    const shown = open.filter((card) => shownCard(card, hidden) && !(veiled && veiled.has(cardKey(card))));
    return {open, shown, hidden: open.length - shown.length};
  }

  /**
   * @param {Array<object>} open the undecided cards.
   * @returns {object} per MATCH_SHOWS key how many of them it covers: each card counts once for its kind, once for its
   * state (showState()), an acting card for no state, and once for its source (the 128 from: of GitHubInbox).
   */
  function showCounts(open) {
    return Object.fromEntries(MATCH_SHOWS.map(([key]) => [key, open.filter((card) => card.kind === key || showState(card) === key || GitHubInbox.fromHolds(key, card) === true).length]));
  }

  /**
   * @returns {Array<object>} the Show section of the Match funnel: Source, Kind and State items per MATCH_SHOWS key
   * with the count of the undecided cards each covers (matchView.counts of the last draw), then the switch "Show
   * hidden cards" with the count of the cards hidden with their eye.
   */
  function matchFunnelItems() {
    const counts = matchView.counts || {};
    const words = Object.fromEntries(MATCH_SHOWS);
    return [...SHOW_GROUPS.flatMap(([group, keys]) => keys.map((key) => ({id: key, label: words[key], group, count: counts[key] || 0}))),
      {id: HIDDEN_CARDS, label: "Show hidden cards", group: "Cards", count: counts[HIDDEN_CARDS] || 0, switch: true, fallback: false,
        hint: "Show hidden cards: the cards hidden with their eye come back, marked with a crossed eye"}];
  }

  /**
   * @param {string} key a MATCH_SHOWS key: shown again when hidden, hidden when shown, kept for the Match widget.
   */
  function toggleShow(key) {
    Funnel.flip(matchWidget(), "show", key, !matchHidden().has(key));
  }

  function showAll() {
    Funnel.showAll([matchWidget()]);
  }

  /**
   * @returns {Array<object>} the Show items of the context menu: per MATCH_SHOWS key a checkbox with the count of the
   * undecided cards it covers, then Show all; none before the first fetch.
   */
  function matchShowItems() {
    if (!matchView.cards) {
      return [];
    }
    const counts = showCounts(showSplit(matchView.cards, new Set()).open);
    return [...MATCH_SHOWS.map(([key, word]) => ({label: word, hint: String(counts[key]), checked: () => !matchHidden().has(key), run: () => toggleShow(key)})),
      {label: "Show all", hint: "every kind and state", run: showAll}];
  }

  /**
   * @param {Event} event the click on the "N hidden" button of the Match head: it opens the Match funnel and stops
   * there, since menuClick() on the document would close the menu again at once.
   */
  function openShowMenu(event) {
    event.stopPropagation();
    Funnel.open(matchWidget());
  }
  const MATCH_KEYS = {macro: Shortcuts.moves("match", "macro"), micro: Shortcuts.moves("match", "micro")};
  const MATCH_FOCUS_KEYS = {open: Shortcuts.moves("match", "zoom"), pages: Shortcuts.moves("focus", "page")};
  const FOCUS_BUSY = "button, a, summary, input, textarea, select";
  const FOCUS_VERDICTS = {fine: ["Fine", "ok"], flag: ["Flagged", "bad"], "": ["Not judged", "neutral"]};
  const MATCH_SCROLL_SHARE = 0.25;
  const PICK_AT_LEAST_ONE = "Pick at least one option";
  const matchView = {cards: null, order: [], marks: new Map(), markSeq: 0, drafts: new Map(), typing: null, focus: null, judged: new Map(), opened: new Map(), decisions: new Map(), toggles: new Map(), history: [], release: null, releasing: false, front: null, drag: null, dom: null, sig: "", fetched: 0, loading: false, press: null, flying: false, openBefore: 0, epoch: 0, timer: null, shuffle: null, turn: 0, files: {card: "", current: "", closed: []}, counts: null, waits: 0, watched: null};
  [MATCH_PAGE, MATCH_TILE].forEach((widget) => Funnel.section(widget, {kind: "show", name: "Match", items: matchFunnelItems, warn: () => matchView.waits}));

  /**
   * @returns {Promise<void>} settled when this read ends, at once while another runs; a response requested before
   * the last release (matchView.epoch) still lists the released cards, so it is dropped and read again.
   */
  async function fetchMatch() {
    if (matchView.loading) {
      return;
    }
    matchView.loading = true;
    matchView.fetched = Date.now();
    const epoch = matchView.epoch;
    try {
      const response = await fetch("/api/match", {cache: "no-store"});
      if (response.ok) {
        const data = await response.json();
        if (epoch === matchView.epoch) {
          const dropped = new Set(droppedKeys());
          matchView.cards = (Array.isArray(data.cards) ? data.cards : []).filter((card) => !dropped.has(cardKey(card))).map(prJoined);
        }
      }
    } catch {
      matchView.cards = matchView.cards || [];
    } finally {
      matchView.loading = false;
    }
    if (epoch !== matchView.epoch) {
      await fetchMatch();
      return;
    }
    drawMatch();
    matchCycle();
  }

  const matchRefresh = () => MatchClock.bounded(settings.match.refresh);
  const matchShown = () => Boolean(matchView.dom && matchView.dom.stack.isConnected);

  /**
   * @param {HTMLElement} glass a refresh hourglass of matchGlass().
   * Gives it the current turn, its sand the interval as --match-refresh and its tooltip the interval.
   */
  function glassLook(glass) {
    const seconds = matchRefresh();
    glass.dataset.turn = String(matchView.turn);
    glass.style.setProperty("--match-refresh", `${seconds}s`);
    glass.title = `Refresh: Match fetches the cards every ${seconds} s; a click fetches now, a right-click sets the interval`;
  }

  function matchCycle() {
    window.clearTimeout(matchView.timer);
    matchView.timer = null;
    if (!matchShown()) {
      return;
    }
    matchView.turn += 1;
    document.querySelectorAll(".match-glass").forEach((glass) => {
      glassLook(glass);
      glass.replaceChildren(glassFace());
    });
    matchView.timer = window.setTimeout(() => {
      if (matchShown()) {
        fetchMatch();
      }
    }, MatchClock.wait(Date.now(), matchView.fetched, matchRefresh()));
  }

  function refreshDial() {
    const picked = dial({value: matchRefresh(), label: "Match refresh in seconds", name: "match-refresh-dial", min: MatchClock.MIN, max: MatchClock.MAX, page: MatchClock.PAGE, readout: Dial.countdown,
      spoken: (seconds) => `Match fetches the cards every ${seconds} seconds`, readonly: false, live: null});
    const save = async () => {
      const refresh = picked.value();
      if (refresh === settings.match.refresh || await saveSettings({...settings, space: savedSpace(), match: {refresh}})) {
        closeSheet();
        fetchMatch();
      }
    };
    openSheet("Match refresh", h("div", {class: "stack match-refresh-sheet"},
      h("p", {class: "muted"}, `How often Match fetches its cards, ${MatchClock.MIN} to ${MatchClock.MAX} s. Drag the hand, click a tick, or use the arrows (1 s) and Page Up / Down (${MatchClock.PAGE} s).`), picked.root,
      h("div", {class: "sheet-foot"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), btn("Save", "btn primary match-refresh-save", save))), false);
    picked.root.focus({preventScroll: true});
  }

  /**
   * @returns {HTMLElement} the refresh hourglass of the empty deck: it flips after every fetch and its sand runs for
   * the interval; a click fetches at once and restarts the cycle, a right-click opens the dial for the interval.
   */
  function matchGlass() {
    const glass = h("button", {type: "button", class: "match-glass large", "aria-label": "Refresh", on: {click: () => fetchMatch(), contextmenu: (event) => {
      event.preventDefault();
      refreshDial();
    }}}, glassFace());
    glassLook(glass);
    return glass;
  }

  const toFront = (id) => {
    matchView.order = [id, ...matchView.order.filter((one) => one !== id)];
  };
  const toBack = (id) => {
    matchView.order = [...matchView.order.filter((one) => one !== id), id];
  };

  /**
   * @param {string[]} kept the order so far: card ids and RELEASE.
   * @param {string[]} fresh the ids of the cards new to the stack.
   * @param {Set<string>} open the ids of the undecided cards.
   * @returns {string[]} kept with the fresh cards queued before the release card, or behind it while it is the front
   * card the operator sees now; the release card keeps its place in the round.
   */
  function releaseLast(kept, fresh, open) {
    const at = kept.indexOf(RELEASE);
    const front = kept.find((id) => id === RELEASE || open.has(id));
    return at < 0 || front === RELEASE ? [...kept, ...fresh] : [...kept.slice(0, at), ...fresh, ...kept.slice(at)];
  }

  /**
   * @param {string[]} order the order so far: card ids and RELEASE.
   * @param {Array<object>} cards every card of the stack.
   * @param {boolean} decided whether any decision waits for the release.
   * @returns {string[]} order with the release card only while a decision waits, added last when it was missing,
   * and every card that needs no action (needsAction()) behind the action cards and the release card, each group in
   * its order so far.
   */
  function deckOrder(order, cards, decided) {
    const idle = new Set(cards.filter((card) => !needsAction(card)).map((card) => card.id));
    const kept = order.filter((id) => id !== RELEASE || decided);
    const placed = !decided || kept.includes(RELEASE) ? kept : [...kept, RELEASE];
    return [...placed.filter((id) => !idle.has(id)), ...placed.filter((id) => idle.has(id))];
  }

  /**
   * @param {string[]} rotation the shown deck in order: card ids and RELEASE.
   * @param {Map<string, object>} byOpen the shown undecided cards by id.
   * @returns {boolean} whether the deck idles: two or more cards, no release card and none that needs action.
   */
  function idleDeck(rotation, byOpen) {
    return rotation.length > 1 && rotation.every((id) => id !== RELEASE && !needsAction(byOpen.get(id)));
  }

  /**
   * @param {boolean} idle idleDeck() of the deck drawMatch() shows.
   * @param {string} top the id of its front card.
   * Arms shuffleStep() SHUFFLE_REST_MS after each new front card of an idle deck, never under reduced motion; any
   * other deck stops it, a glide included.
   */
  function shuffleCycle(idle, top) {
    const armed = matchView.shuffle;
    if (armed && idle && armed.top === top) {
      return;
    }
    if (armed) {
      window.clearTimeout(armed.timer);
      shuffleGlide(false);
    }
    matchView.shuffle = idle && !calm.matches ? {top, timer: window.setTimeout(shuffleStep, SHUFFLE_REST_MS)} : null;
  }

  /**
   * @param {string} top the id of the front card the step was armed for.
   * @returns {boolean} whether the deck may still move it: shown, the same front card, no action needed, no fly,
   * drag or press under way.
   */
  function shuffleFree(top) {
    const front = matchView.front;
    return matchShown() && Boolean(front) && front.id === top && !needsAction(front) && !matchView.flying && !matchView.drag && !matchView.press;
  }

  /**
   * @param {boolean} on true starts the glide of the shown deck: its front card sinks back while the card behind it
   * rises, over SHUFFLE_GLIDE_MS through the stylesheet; false ends it.
   */
  function shuffleGlide(on) {
    const deck = matchView.dom ? matchView.dom.stack.querySelector(".match-deck") : null;
    if (!deck) {
      return;
    }
    if (!on) {
      delete deck.dataset.shuffle;
      return;
    }
    deck.dataset.shuffle = "arm";
    // Reading the layout commits the armed transition first; without it the browser jumps straight to the glide.
    deck.getBoundingClientRect();
    deck.dataset.shuffle = "glide";
  }

  function shuffleStep() {
    const top = matchView.shuffle ? matchView.shuffle.top : "";
    if (!shuffleFree(top)) {
      matchView.shuffle = null;
      return;
    }
    matchView.shuffle = {top, timer: window.setTimeout(shuffleLand, SHUFFLE_GLIDE_MS)};
    shuffleGlide(true);
  }

  function shuffleLand() {
    const top = matchView.shuffle ? matchView.shuffle.top : "";
    matchView.shuffle = null;
    if (!shuffleFree(top)) {
      shuffleGlide(false);
      return;
    }
    const sinking = matchView.dom ? matchView.dom.stack.querySelector(".match-card.front") : null;
    if (sinking) {
      sinking.dataset.fly = "shuffle";
    }
    toBack(top);
    drawMatch(true);
  }

  /**
   * @param {string} id the card the step acts on, or RELEASE.
   * Keeps the order and the card's decision from before the step, so S can put both back.
   */
  function logStep(id) {
    matchView.history.push({id, order: [...matchView.order], decision: matchView.decisions.get(id)});
  }

  function undoStep() {
    const step = matchView.history.pop();
    if (!step) {
      toast("Nothing to undo", ["Every step back to the last release is undone."], false);
      return;
    }
    matchView.order = step.order;
    if (step.decision) {
      matchView.decisions.set(step.id, step.decision);
    } else {
      matchView.decisions.delete(step.id);
    }
    drawMatch(true);
  }

  function matchOrder(cards) {
    const ids = new Set(cards.map((card) => card.id));
    const kept = matchView.order.filter((id) => ids.has(id) || id === RELEASE);
    const fresh = cards.filter((card) => !kept.includes(card.id)).sort((a, b) => Number(Boolean(a.blocked)) - Number(Boolean(b.blocked)) || Number(a.stale) - Number(b.stale) || (a.created_ts || 0) - (b.created_ts || 0));
    const open = new Set(cards.filter((card) => !decisionOf(card)).map((card) => card.id));
    matchView.order = releaseLast(kept, fresh.map((card) => card.id), open);
    const byId = new Map(cards.map((card) => [card.id, card]));
    return matchView.order.filter((id) => id !== RELEASE).map((id) => byId.get(id));
  }

  function ageWords(born) {
    if (typeof born !== "number") {
      return "age unknown";
    }
    const days = Math.max(0, Math.floor((state.now - born) / DAY));
    return days === 1 ? "1 day" : `${days} days`;
  }

  const cardKey = (card) => `${card.id}@${card.hash}`;

  /**
   * @param {object} card a card as /api/match serves it now.
   * @returns {object|undefined} its decision: a reject or drop by card id whatever the card's hash, an accept only for
   * the exact hash it was made on.
   */
  function decisionOf(card) {
    const decision = matchView.decisions.get(card.id);
    return decision && (decision.verdict !== "accept" || decision.hash === card.hash) ? decision : undefined;
  }

  const peeksKey = () => (matchView.dom && matchView.dom.home ? STORE.homePeeks : STORE.peeks);
  const peeksShown = () => (peeksKey() === STORE.homePeeks ? stored(STORE.homePeeks, false) === true : stored(STORE.peeks, true) !== false);
  const matchWide = () => stored(STORE.wide, false) === true;

  function widenToggle() {
    const wide = matchWide();
    return iconBtn(wide ? "bi-arrows-angle-contract" : "bi-arrows-angle-expand", wide ? "Normal width" : "Full width", "btn small ghost match-widen", () => {
      keep(STORE.wide, !matchWide());
      drawMatch(true);
    }, wide ? "Normal width: the card back to at most 960 px" : "Full width: the card over the whole Match area");
  }

  function marksOf(card) {
    const key = cardKey(card);
    if (!matchView.marks.has(key)) {
      matchView.marks.set(key, []);
    }
    return matchView.marks.get(key);
  }

  function contentRows(text) {
    const lines = String(text).split("\n");
    if (lines.length && lines[lines.length - 1] === "") {
      lines.pop();
    }
    return lines.map((line, index) => h("tr", {class: "ctx", "data-line": index + 1}, h("td", {class: "num"}, index + 1), h("td", {class: "code"}, revealed(line))));
  }

  /**
   * @param {object} card the Match card the mark belongs to.
   * @param {object} mark a saved mark {id, path, line, comment}.
   * @param {number} columns the column count of its table.
   * @returns {HTMLElement} the mark's row: its text with ✎ edit and 🗑 delete, both open until the card is sent.
   */
  function markRow(card, mark, columns) {
    const where = lineWhere(mark.path, mark.line);
    return h("tr", {class: "match-mark", "data-line": mark.line, "data-mark": mark.id}, h("td", {colspan: columns}, h("div", {class: "match-mark-line", title: `Saved comment on ${where}`}, icon("bi-chat-square-text"),
      h("span", {class: "match-mark-text"}, revealed(mark.comment)), h("span", {class: "spacer"}),
      iconBtn("bi-pencil", "Edit comment", "btn small ghost match-mark-edit", () => openDraft(card, mark.path, mark.line, mark), `Edit the comment on ${where}`),
      iconBtn("bi-trash", "Delete comment", "btn small ghost match-mark-delete", () => deleteMark(card, mark), `Delete the comment on ${where}`))));
  }

  /**
   * @param {string} path the file of the line.
   * @param {number} line the line number.
   * @param {object|null} mark the saved mark the draft edits, null for a new comment.
   * @returns {string} the draft's slot within its card: one per line for a new comment, one per mark for an edit.
   */
  const draftSlot = (path, line, mark) => (mark ? `mark:${mark.id}` : `line:${path}:${line}`);

  /**
   * @param {string} path the file of a comment.
   * @param {number} line its line, 0 for a comment on the whole file.
   * @returns {string} where the comment sits: "path:line", the path alone for line 0.
   */
  const lineWhere = (path, line) => (line ? `${path}:${line}` : path);
  const markLine = (mark) => `${lineWhere(mark.path, mark.line)}: ${mark.comment}`;
  const draftKey = (card, slot) => `${cardKey(card)}|${slot}`;

  /**
   * @param {object} card the Match card.
   * @param {string} path the file of the line.
   * @param {number} line the line number.
   * @param {object|null} mark the saved mark to edit, its text in the field; null for a new comment.
   * Opens the comment field of that line or mark, or focuses it when its draft is open already.
   */
  function openDraft(card, path, line, mark) {
    const key = draftKey(card, draftSlot(path, line, mark));
    if (!matchView.drafts.has(key)) {
      const text = mark ? mark.comment : "";
      matchView.drafts.set(key, {key, path, line, mark: mark ? mark.id : null, text, start: text.length, end: text.length, picks: []});
    }
    matchView.typing = key;
    drawMatch(true);
  }

  /**
   * @param {Array<object>} marks the saved marks of one card, changed in place.
   * @param {object} draft the draft to save: path, line and mark, the id of the mark it edits or null.
   * @param {string} comment the trimmed text as sent.
   * An edit replaces the text of its mark; a new comment, or an edit whose mark is gone, adds a mark.
   */
  function saveDraftMark(marks, draft, comment) {
    const kept = draft.mark === null ? undefined : marks.find((mark) => mark.id === draft.mark);
    if (kept) {
      kept.comment = comment;
      return;
    }
    matchView.markSeq += 1;
    marks.push({id: matchView.markSeq, path: draft.path, line: draft.line, comment});
  }

  /**
   * @param {object} card the Match card.
   * @param {object} mark one of its saved marks: it leaves the card, and with it an open edit of it.
   */
  function deleteMark(card, mark) {
    const marks = marksOf(card);
    const at = marks.indexOf(mark);
    if (at >= 0) {
      marks.splice(at, 1);
    }
    matchView.drafts.delete(draftKey(card, draftSlot(mark.path, mark.line, mark)));
    drawMatch(true);
  }

  /**
   * @param {object} card the Match card the draft belongs to.
   * @param {object} draft an open draft of matchView.drafts.
   * @param {number} columns the column count of its table.
   * @returns {HTMLElement} the comment field of the draft: its text, mentions and caret live in the draft, so every
   * redraw builds the same field again.
   */
  function draftField(card, draft, columns) {
    const where = lineWhere(draft.path, draft.line);
    const words = draftWords(draft, {class: "field", rows: 2, "aria-label": `Comment on ${where}`, placeholder: draft.line ? "Comment on this line" : "Comment on this file", "data-skills": card.repo || ""});
    const field = h("tr", {class: "match-comment", "data-draft": draft.key});
    const save = h("button", {type: "button", class: "btn small primary match-save", ...named("Save mark"), on: {click: () => {
      if (!words.value.trim()) {
        words.focus();
        return;
      }
      saveDraftMark(marksOf(card), draft, mentionWire(words).trim());
      answerKeep("comment", mentionWire(words).trim());
      matchView.drafts.delete(draft.key);
      drawMatch(true);
    }}}, icon("bi-bookmark-fill"), "Save");
    const cancel = h("button", {type: "button", class: "btn small ghost", ...named("Cancel"), on: {click: () => {
      matchView.drafts.delete(draft.key);
      if (draft.mark === null) {
        vanish(field);
      } else {
        drawMatch(true);
      }
    }}}, "Cancel");
    field.append(h("td", {colspan: columns}, h("div", {class: "match-comment-box"}, h("code", {}, where), answerCloud(words, []), words, h("div", {class: "actions"}, cancel, save))));
    return field;
  }

  const patched = (card) => card.kind === "commit" || card.kind === "ask" || Boolean(card.merge) || Boolean(card.github);
  /**
   * @param {object} card a decision card.
   * @returns {Set<string>} its toggled options, kept in matchView.toggles across redraws; a new set starts from the
   * label of its kept decision.
   */
  function cardToggles(card) {
    const key = cardKey(card);
    const kept = decisionOf(card);
    const toggled = matchView.toggles.get(key) || new Set(kept ? kept.label.split(PICKED) : []);
    matchView.toggles.set(key, toggled);
    return toggled;
  }

  const toggledLabels = (card) => card.options.filter((option) => cardToggles(card).has(option.label)).map((option) => option.label).join(PICKED);
  const pickOnly = (card) => card.kind === "decision" && card.entry === "decision" && !Answers.pair(card);
  const needsPick = (card) => card.kind === "decision" && (card.multi ? !toggledLabels(card) : !card.recommended && !Answers.pair(card));
  const acceptLabel = (card) => (card.kind !== "decision" ? "" : card.multi ? toggledLabels(card) : Answers.pair(card) ? Answers.pair(card).yes : card.recommended);
  const flies = (card) => !card.blocked && !card.stale && card.kind !== "rule" && !needsPick(card);

  function matchFileRows(card, file) {
    const diffed = patched(card) || Boolean(file.pr);
    const rows = diffed ? (file.patch ? Diffs.rows(file.patch).map(patchRow) : []) : file.state === "read" ? contentRows(file.content) : [];
    const columns = diffed ? 4 : 2;
    const marks = marksOf(card).filter((mark) => mark.path === file.path);
    const placed = new Set();
    const draftOf = (line, mark) => matchView.drafts.get(draftKey(card, draftSlot(file.path, line, mark)));
    return rows.flatMap((row) => {
      const line = row.dataset.line;
      const here = marks.filter((mark) => String(mark.line) === line);
      if (here.length) {
        row.classList.add("marked");
      }
      const fresh = line && !placed.has(line) ? draftOf(Number(line), null) : undefined;
      placed.add(line);
      return [row, ...(fresh ? [draftField(card, fresh, columns)] : []), ...here.map((mark) => {
        const edit = placed.has(mark) ? undefined : draftOf(mark.line, mark);
        placed.add(mark);
        return edit ? draftField(card, edit, columns) : markRow(card, mark, columns);
      })];
    });
  }

  function fileHead(card, file) {
    const count = marksOf(card).filter((mark) => mark.path === file.path).length;
    const marks = count ? h("span", {class: "match-marks", title: `${count} marks`}, String(count)) : null;
    if (file.pr) {
      return prFileHead(file, marks);
    }
    if (patched(card)) {
      const tone = DIFF_TONES[file.status] || "neutral";
      const stat = file.status === "B" ? icon("bi-file-earmark-binary") : h("span", {class: "stat"}, h("span", {class: "add"}, `+${file.additions}`), h("span", {class: "del"}, `-${file.deletions}`));
      return h("summary", {class: "diff-head"}, h("span", {class: "letter", "data-tone": tone}, file.status), pathCode(card.worktree || card.directory, file.path, revealed(file.path)), h("span", {class: "spacer"}),
        file.note ? h("span", {class: "note", title: file.note}, icon("bi-eye-slash"), file.note) : null, marks, stat);
    }
    const tone = file.state === "read" ? "ok" : "bad";
    return h("summary", {class: "diff-head"}, h("span", {class: "letter", "data-tone": tone}, icon("bi-file-earmark-text")), pathCode(card.worktree || card.directory, file.path, revealed(file.path)), h("span", {class: "spacer"}),
      file.state === "read" ? null : h("span", {class: "note", title: file.reason}, icon("bi-exclamation-triangle"), `refused: ${file.reason}`), marks, h("span", {class: "muted"}, `${file.size} B`));
  }

  /**
   * @param {object} card the Match card.
   * @param {object} file one of its files.
   * @returns {HTMLElement|null} the comments on the whole file (line 0), saved ones and an open field, above its diff;
   * null while it has none.
   */
  function fileNotes(card, file) {
    const fresh = matchView.drafts.get(draftKey(card, draftSlot(file.path, 0, null)));
    const marks = marksOf(card).filter((mark) => mark.path === file.path && !mark.line);
    const rows = [...marks.map((mark) => {
      const edit = matchView.drafts.get(draftKey(card, draftSlot(mark.path, mark.line, mark)));
      return edit ? draftField(card, edit, 1) : markRow(card, mark, 1);
    }), ...(fresh ? [draftField(card, fresh, 1)] : [])];
    return rows.length ? h("table", {class: "diff match-file-notes"}, h("tbody", {}, rows)) : null;
  }

  /**
   * @param {object} card the Match card.
   * @param {object} file one of its files.
   * @param {boolean} opened whether the file shows open.
   * @returns {HTMLElement} the file as a details block: its head, its file comments and its diff (or content), Diff |
   * File where FileMode can show it; a withheld file keeps its note and ships no text.
   */
  function fileDetails(card, file, opened) {
    const rows = matchFileRows(card, file);
    const diffed = patched(card) || Boolean(file.pr);
    const table = rows.length ? h("div", {class: "diff-scroll"}, h("table", {class: "diff"}, h("tbody", {}, rows))) : file.pr ? prFileBody(file) : h("p", {class: "muted"}, diffed ? "No patch shipped for this file." : "Not read.");
    return h("details", {class: "match-file", "data-path": file.path, "data-state": diffed ? null : file.state, open: opened}, fileHead(card, file), fileNotes(card, file), diffed && !file.pr ? fileModes(card, file, table) : table);
  }

  function fileBlock(card, file, index) {
    const opened = matchView.opened.has(card.id) ? matchView.opened.get(card.id).has(file.path) : index === 0;
    const block = fileDetails(card, file, opened);
    block.querySelector("summary").append(iconBtn("bi-arrows-fullscreen", "Focus mode", "btn small ghost match-focus-open", (event) => {
      event.preventDefault();
      event.stopPropagation();
      openFocus(card, index);
    }, Shortcuts.hint("match-focus", "Focus mode: this file and the others of the card, one page each")));
    block.addEventListener("toggle", () => remember(card, block));
    return h("li", {}, block);
  }

  function remember(card, block) {
    if (!matchView.opened.has(card.id)) {
      matchView.opened.set(card.id, new Set());
    }
    const open = matchView.opened.get(card.id);
    if (block.open) {
      open.add(block.dataset.path);
    } else {
      open.delete(block.dataset.path);
    }
  }

  function codeRow(event, selector) {
    const row = event.target instanceof Element ? event.target.closest(selector) : null;
    return row && !row.classList.contains("match-mark") && !row.classList.contains("match-comment") ? row : null;
  }

  /**
   * @param {HTMLElement} root the element whose code rows take marks: a Match card or the review modal's diff.
   * @param {string} selector the code rows inside root.
   * @param {Function} open takes the row a right-click or a touch long press hit and opens its comment field;
   * Shift+right-click keeps the browser's own menu.
   */
  function markable(root, selector, open) {
    root.addEventListener("contextmenu", (event) => {
      const row = event.shiftKey ? null : codeRow(event, selector);
      if (row) {
        event.preventDefault();
        event.stopPropagation();
        open(row);
      }
    });
    root.addEventListener("pointerdown", (event) => {
      const row = codeRow(event, selector);
      if (!row || event.pointerType !== "touch") {
        return;
      }
      const press = {x: event.clientX, y: event.clientY, timer: window.setTimeout(() => {
        matchView.press = null;
        open(row);
      }, LONG_PRESS)};
      matchView.press = press;
    });
    const drop = () => {
      if (matchView.press) {
        window.clearTimeout(matchView.press.timer);
        matchView.press = null;
      }
    };
    root.addEventListener("pointermove", (event) => {
      if (matchView.press && Math.hypot(event.clientX - matchView.press.x, event.clientY - matchView.press.y) > PRESS_SLOP) {
        drop();
      }
    });
    root.addEventListener("pointerup", drop);
    root.addEventListener("pointercancel", drop);
  }

  /**
   * @param {string} worktree the card's worktree path.
   * @param {string} repo the card's repository path.
   * @returns {string} the worktree below the repository relative to it, the repository itself as "checkout", any
   * other path as its last three folders.
   */
  function worktreeWords(worktree, repo) {
    if (repo && worktree === repo) {
      return "checkout";
    }
    if (repo && worktree.startsWith(`${repo}/`)) {
      return worktree.slice(repo.length + 1);
    }
    const parts = worktree.split("/").filter(Boolean);
    return parts.length > 3 ? `…/${parts.slice(-3).join("/")}` : worktree;
  }

  /**
   * @param {string} place branch, repo or worktree.
   * @param {string} iconName the chip's icon.
   * @param {string} label what the chip names.
   * @param {string} value the full branch name or path.
   * @param {string} words the short text the chip shows.
   * @returns {HTMLElement} a path chip as a pathLink() when value is absolute, otherwise a button whose click copies value.
   */
  function placeChip(place, iconName, label, value, words) {
    const full = revealed(value);
    const whole = {"data-full": full, "data-full-kind": "code"};
    const link = place === "branch" ? null : pathLink(value, {class: "match-where", "data-place": place, title: `${label}: ${full} (${PATH_ACTIONS})`, "aria-label": `${label}: ${full}, ${PATH_ACTIONS}`, ...whole},
      icon(iconName), h("span", {}, revealed(words)));
    if (link) {
      return link;
    }
    const chip = h("button", {type: "button", class: "match-where", "data-place": place, title: `${label}: ${full} (click copies)`, "aria-label": `${label}: ${full}, click copies`, ...whole},
      icon(iconName), h("span", {}, revealed(words)));
    chip.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(value);
        toast(`Copied ${label.toLowerCase()}`, [full], true);
      } catch {
        toast("Not copied", ["The browser refused the clipboard."], false);
      }
    });
    return chip;
  }

  function placeRow(card) {
    const chips = [
      card.branch ? placeChip("branch", "bi-git", "Branch", card.branch, card.branch) : null,
      card.repo ? placeChip("repo", "bi-folder2", "Repository", card.repo, card.repo.split("/").filter(Boolean).pop() || card.repo) : null,
      card.worktree ? placeChip("worktree", "bi-diagram-2", "Worktree", card.worktree, worktreeWords(card.worktree, card.repo)) : null,
    ].filter(Boolean);
    return chips.length ? h("div", {class: "match-place", "aria-label": "Place"}, chips) : null;
  }

  /**
   * @param {Object} card an agent Match card, in its normal or its focus-mode head; never a GitHub card.
   * @returns {HTMLElement[]} one link per pull request its command or reason names (PrLinks.refs(), a gh pr call
   * without --repo taking the repo from its directory), opening on github.com in a new tab.
   */
  function prChips(card) {
    return PrLinks.refs([card.command, card.reason], card.directory).map((ref) => h("a", {class: "pill match-pr-link", "data-tone": "neutral", href: ref.url, target: "_blank", rel: "noopener noreferrer",
      ...named(`Pull request ${ref.slug}`, `Open pull request ${ref.slug} on GitHub (new tab)`)}, icon("bi-github"), h("span", {}, ref.slug)));
  }

  function matchHead(card) {
    const [kindName, kindTone, kindIcon] = MATCH_KINDS[card.kind] || [card.kind, "neutral", "bi-collection"];
    const metrics = card.metrics || [];
    return h("header", {class: "match-head"}, widenToggle(),
      h("div", {class: "match-who"}, agentLink(card.agent || "-", true, "match-name"), h("span", {class: "match-age"}, ageWords(card.born))),
      metrics.length ? h("ul", {class: "match-metrics", "aria-label": "Scores"}, metrics.map((metric) => h("li", {class: "match-metric", "data-metric": metric.id, title: revealed(`${metric.label}: ${metric.value}`)},
        h("span", {"aria-hidden": "true"}, metric.emoji), h("span", {class: "match-metric-label"}, metric.label), h("strong", {}, revealed(metric.value))))) : null,
      h("div", {class: "states"}, h("span", {class: "pill", "data-tone": kindTone}, icon(kindIcon), kindName), card.gate ? pill(`gate ${card.gate}`, card.gate === "pass" ? "ok" : "bad") : null,
        card.score && !metrics.length ? h("span", {class: "pill", "data-tone": "neutral"}, revealed(card.score)) : null, card.stale ? h("span", {class: "pill match-stale-pill", "data-tone": "bad"}, icon("bi-hourglass-split"), "stale") : null, prChips(card)),
      placeRow(card),
      h("h2", {class: "match-title", "data-full": card.title_full ? revealed(card.title_full) : null}, revealed(card.title)),
      card.stale ? h("p", {class: "match-stale"}, icon("bi-exclamation-triangle"), revealed(card.stale_reason)) : null);
  }

  /**
   * @param {Object} card a decision card; a multi one keeps its toggled options in cardToggles() across redraws, and
   * the deck's Accept sends them.
   * @returns {HTMLElement} its choiceDialog(); an answer is picked now and sent at the release.
   */
  function matchOptions(card) {
    const kept = decisionOf(card);
    const toggled = cardToggles(card);
    const pick = (label) => {
      matchView.toggles.delete(cardKey(card));
      decide(card, "accept", "", label);
    };
    const toggle = card.multi ? () => {
      const button = matchView.front === card && matchView.dom ? matchView.dom.stack.querySelector(".match-actions .match-accept") : null;
      if (button) {
        syncAccept(button, card);
      }
    } : null;
    return choiceDialog({...card, id: card.ref}, {pick, toggled, toggle, chosen: kept ? kept.label : "", locked: lapsedCard(card), hint: `picked now, sent to ${card.agent || "its agent"} at the release`, group: "match-options", other: OTHER_PROMPT});
  }

  function matchPayload(card) {
    if (card.kind === "decision") {
      return h("section", {class: "match-payload"}, card.reason && card.reason !== "-" ? h("p", {class: "match-reason"}, revealed(card.reason)) : null, Answers.pair(card) ? null : matchOptions(card));
    }
    if (card.kind === "rule") {
      return h("section", {class: "match-payload"}, ruleRequestBody({...card, detail: card.reason}));
    }
    if (card.kind === "ask") {
      return h("section", {class: "match-payload"}, h("p", {class: "match-directory"}, revealed(card.directory)),
        card.warnings.length ? h("p", {class: "match-warnings"}, card.warnings.map((warning) => pill(warning, "bad"))) : null, card.merge ? matchPreviewLine(card.merge) : null);
    }
    if (card.kind !== "command") {
      return null;
    }
    return h("section", {class: "match-payload"},
      h("p", {class: "match-directory"}, revealed(card.directory)),
      card.reason && card.reason !== "-" ? h("p", {class: "match-reason"}, revealed(card.reason)) : null, card.merge ? matchPreviewLine(card.merge) : null);
  }

  /**
   * @param {Object} merge the runner preview of a card: kind merge or commit-tree, head, base, target, and error, the git
   * error line that kept the diff, "" for none.
   * @returns {HTMLElement} the line naming what the diff below shows, or its error in place of the diff.
   */
  function matchPreviewLine(merge) {
    const short = (oid) => oid.slice(0, 12);
    const tree = merge.kind === "commit-tree";
    const words = merge.error ? `${tree ? "No commit-tree diff" : "No merge preview"}: ${merge.error}`
      : tree ? `Commits tree ${short(merge.target)} onto parent ${short(merge.base)}` : `Brings in ${short(merge.base)} → ${short(merge.target)}, onto HEAD ${short(merge.head)}`;
    return h("p", {class: "match-merge", "data-kind": merge.kind, "data-error": String(Boolean(merge.error))}, icon(merge.error ? "bi-exclamation-triangle" : tree ? "bi-git" : "bi-sign-merge-left"), words);
  }

  /**
   * @param {HTMLElement} article the card.
   * @param {string} id the card id; the same id always gets the same two hues and pattern, so a redraw never flickers.
   */
  function paint(article, id) {
    const seed = Faces.hash(id);
    const hue = seed % 360;
    article.style.setProperty("--card-hue", String(hue));
    article.style.setProperty("--card-hue-2", String((hue + 40 + ((seed >>> 9) % 100)) % 360));
    article.dataset.pattern = PATTERNS[(seed >>> 17) % PATTERNS.length];
  }

  /**
   * @param {object} card a Match card without files of its own.
   * @param {string} none the words for a card that has no diff.
   * @returns {HTMLElement} the card's centred diff state: the Match hourglass while a commit card waits for the runner's
   * diff (files still null and no diff error), else the no-diff icon with none.
   */
  function matchDiffState(card, none) {
    if (card.kind === "commit" && card.files == null && !card.diff_error) {
      return h("div", {class: "match-diff-state", "data-state": "loading", role: "status", title: "The runner has not sent this stage's diff yet"}, glassFace(), h("span", {}, "Loading the diff …"));
    }
    return h("div", {class: "match-diff-state", "data-state": "empty"}, icon("bi-file-earmark-minus"), h("p", {class: "muted"}, none));
  }

  function matchCard(card) {
    if (focusedOn(card)) {
      return focusCard(card);
    }
    if (card.github) {
      return githubMatchCard(card);
    }
    const files = card.files || [];
    const previewed = card.merge ? (card.merge.error ? "No diff to show." : card.merge.kind === "commit-tree" ? "The commit changes no file." : "The merge brings no change.") : "";
    const none = card.kind === "commit" ? (card.diff_error ? `No diff shipped with this stage. ${card.diff_error}` : "No diff shipped with this stage.") : previewed || (card.kind === "ask" ? "Its tool call changes no file." : "Its command names no file.");
    const own = files.filter((file) => !file.pr);
    const diffs = prDiffSections(card);
    const list = own.length ? h("ol", {class: "match-files", "aria-label": `Files: ${own.length}`}, own.map((file, index) => fileBlock(card, file, index))) : card.kind === "decision" || card.kind === "rule" || diffs.length ? null : matchDiffState(card, none);
    const commanded = card.kind === "ask" || card.kind === "command";
    const command = commanded ? h("pre", {class: "match-command"}, h("code", {}, revealed(card.command))) : null;
    const code = command || files.length || diffs.length ? codeBox(card.id, "open", [command, list, ...diffs], commanded ? card.command : "", [], null) : list;
    const body = h("div", {class: "match-body"}, card.blocked ? h("p", {class: "match-blocked"}, icon("bi-hourglass-split"), revealed(card.blocked)) : null, matchPayload(card), card.kind === "ask" ? allowButton(card) : null, code);
    body.addEventListener("scroll", () => openOnScroll(body, ".match-file"), {passive: true});
    const stamp = greyStamp(card);
    const article = h("article", {class: "card match-card front", "data-card": card.id, "data-kind": card.kind, "data-stale": String(Boolean(card.stale)), ...(card.blocked ? {"data-blocked": "", title: card.blocked} : {}), "aria-label": `${card.kind} card of ${card.agent || "an agent"}`},
      matchHead(card), body, stamp ? h("span", {class: "match-stamp", "data-stamp": stamp, ...(lapsedCard(card) ? {title: expiredWords(card), on: {mouseenter: (event) => {
        event.currentTarget.title = expiredWords(card);
      }}} : {"aria-hidden": "true"})}, MATCH_STAMPS[stamp], cliNote(card, stamp)) : null);
    article.style.setProperty("--agent-hue", String(Faces.hash(card.agent) % 360));
    paint(article, card.id);
    markable(article, ".match-file tr[data-line]", (row) => openDraft(card, row.closest(".match-file").dataset.path, Number(row.dataset.line), null));
    window.setTimeout(() => openOnScroll(body, ".match-file"), 0);
    return article;
  }

  function peekTab(card) {
    const [kindName, kindTone] = (card.github ? GitHubInbox.KINDS[card.kind] : MATCH_KINDS[card.kind]) || [card.kind, "neutral"];
    return h("button", {type: "button", class: "match-peek", "data-card": card.id, "data-stale": String(Boolean(card.stale)), ...(card.blocked ? {"data-blocked": ""} : {}), ...named(`Show ${kindName.toLowerCase()} card: ${card.title}`, card.blocked ? `${card.title}: ${card.blocked}` : undefined), on: {click: () => {
      toFront(card.id);
      drawMatch(true);
    }}}, face(card.agent || "-", false), h("span", {class: "pill", "data-tone": kindTone}, kindName), card.stale ? h("span", {class: "pill", "data-tone": "bad"}, "stale") : null, h("span", {class: "match-peek-title"}, revealed(card.title)));
  }

  /**
   * @param {object} card a match card.
   * @returns {string} every mark of the card as one line "path:line: comment", "path: comment" for a comment on a whole
   * file, in the order they were set.
   */
  function feedbackOf(card) {
    return marksOf(card).map(markLine).join("\n");
  }

  /**
   * @param {string} verdict accept, reject or later: the way the front card flies off, its stamp shown on the way.
   * @param {Function} then runs once the card is gone; at once without a front card or under reduced motion, never
   * while another card still flies.
   */
  function flyOff(verdict, then) {
    const front = matchView.dom && matchView.dom.stack.querySelector(".match-card.front");
    if (matchView.flying) {
      return;
    }
    if (!front || front.classList.contains("match-release-card") || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      then();
      return;
    }
    matchView.flying = true;
    let landed = false;
    const land = () => {
      if (!landed) {
        landed = true;
        matchView.flying = false;
        then();
      }
    };
    front.dataset.leaning = verdict;
    front.dataset.fly = verdict;
    front.addEventListener("animationend", (event) => event.target === front && land());
    window.setTimeout(land, FLY_MS);
  }

  /**
   * @param {object} card the card decided.
   * @param {string} verdict accept or reject.
   * @param {string} feedback the rejection text, else empty.
   * @param {string} label the picked option of a decision card, else empty.
   */
  function decide(card, verdict, feedback, label) {
    flyOff(verdict, () => {
      logStep(card.id);
      refusedIds.delete(card.ref);
      matchView.decisions.set(card.id, {verdict, feedback, label, hash: card.hash, card, risk: false});
      drawMatch(true);
    });
  }

  /**
   * @param {object} card an expired card (droppable()): it leaves the deck at once with the vanish() fade, without a
   * feedback sheet or a radio message, and the next release dismisses it in the hub for every browser; S puts it back.
   */
  function dropCard(card) {
    logStep(card.id);
    refusedIds.delete(card.ref);
    matchView.decisions.set(card.id, {verdict: "drop", feedback: "", label: "", hash: card.hash, card, risk: false});
    drawMatch(true);
  }

  function confetti() {
    document.querySelectorAll(".confetti-rain").forEach((old) => vanish(old));
    if (calm.matches) {
      return;
    }
    const bar = document.getElementById("head");
    const top = bar ? Math.max(0, Math.round(bar.getBoundingClientRect().bottom)) : 0;
    const layer = h("div", {class: "confetti-rain", "aria-hidden": "true"}, Array.from({length: CONFETTI}, (_, index) => {
      const bit = h("i", {});
      bit.style.setProperty("--x", String(((index * 37) % 100) / 100));
      bit.style.setProperty("--c", String((index * 47) % 360));
      bit.style.setProperty("--r", `${(index % 2 ? 1 : -1) * 180 * (1 + (index % 3))}deg`);
      bit.style.setProperty("--d", `${(index % 7) * 0.1}s`);
      bit.style.setProperty("--t", `${1.4 + (index % 5) * 0.25}s`);
      return bit;
    }));
    layer.style.setProperty("--top", `${top}px`);
    layer.style.setProperty("--fall", `${Math.max(0, window.innerHeight - top)}px`);
    const end = () => vanish(layer);
    layer.addEventListener("animationend", (event) => event.target === layer && end());
    window.setTimeout(end, CONFETTI_GONE);
    document.body.append(layer);
  }

  /**
   * @returns {boolean} whether the card can not act here; the toast then names its reason under the verdict.
   */
  function refusedHere(card, verdict) {
    const refused = Boolean(card.blocked) && !(verdict === "Reject" && lapsedCard(card));
    if (refused) {
      toast(`${verdict}: not possible now`, [card.blocked], false);
    }
    return refused;
  }

  function acceptCard(card) {
    if (refusedHere(card, "Accept")) {
      return;
    }
    if (card.stale) {
      toast("Accept: refused", [`The card is stale: ${card.stale_reason}. Add it again to decide it.`], false);
      return;
    }
    if (card.kind === "rule") {
      const item = state.inbox.find((entry) => keyOf(entry) === card.id);
      if (item) {
        openItem(item);
      } else {
        toast("Accept: the rule request is gone", [], false);
      }
      return;
    }
    if (needsPick(card)) {
      if (!card.multi) {
        toast("Accept: pick one of its options", ["The decision recommends none, so the card waits for your pick."], false);
      }
      return;
    }
    decide(card, "accept", "", acceptLabel(card));
  }

  function rejectCard(card) {
    if (refusedHere(card, "Reject")) {
      return;
    }
    if (droppable(card)) {
      dropCard(card);
      return;
    }
    if (pickOnly(card) && !lapsedCard(card)) {
      toast("Reject: not possible", ["A choice is answered with one of its options."], false);
      return;
    }
    const kept = decisionOf(card);
    const pair = card.kind === "decision" && !lapsedCard(card) ? Answers.pair(card) : null;
    rejectSheet(card, {
      title: `Reject: ${card.title}`, word: "Reject", label: "Feedback", limit: FEEDBACK_LIMIT, field: "", confirm: "", server: state.reasons,
      prefill: (kept && kept.verdict === "reject" ? kept.feedback : feedbackOf(card)).slice(0, FEEDBACK_LIMIT),
      note: `${card.agent || "The agent"} gets this text by radio call at the release; nothing is sent before.`,
      bare: "The card is rejected without a comment at the release.",
      reject: (comment) => {
        const text = comment === null ? "" : comment;
        decide(card, "reject", text, pair ? Answers.declined(pair.no, text, OTHER_LIMIT) : "");
        return true;
      },
    });
  }

  function laterCard(card) {
    flyOff("later", () => {
      logStep(card.id);
      toBack(card.id);
      drawMatch(true);
    });
  }

  const focusedOn = (card) => Boolean(matchView.focus) && Boolean(card) && matchView.focus.key === cardKey(card);

  /**
   * @param {object} card a Match card.
   * @returns {Map<string, string>} its file verdicts by path, fine or flag, kept across focus mode until the release.
   */
  function judgedOf(card) {
    const key = cardKey(card);
    if (!matchView.judged.has(key)) {
      matchView.judged.set(key, new Map());
    }
    return matchView.judged.get(key);
  }

  /**
   * @param {object} card the front card.
   * @param {number} page the page to open, the index of one of its files.
   * @returns {boolean} whether focus mode opened; a card without files has no pages.
   */
  function openFocus(card, page) {
    const files = card.files || [];
    if (!files.length) {
      return false;
    }
    matchView.focus = {key: cardKey(card), page: Math.min(Math.max(page, 0), files.length - 1), steps: []};
    drawMatch(true);
    return true;
  }

  /**
   * @returns {boolean} whether focus mode was open: it closes back to the whole card, every verdict and comment kept.
   */
  function matchFocusQuit() {
    if (!matchView.focus) {
      return false;
    }
    matchView.focus = null;
    drawMatch(true);
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @param {string} verdict fine or flag, for the file of the open page.
   * @returns {boolean} whether a file took it: fine goes on to the next page, flag stays and opens the comment field on
   * the whole file; the summary page takes none.
   */
  function judgeFile(card, verdict) {
    const focus = matchView.focus;
    const file = (card.files || [])[focus.page];
    if (!file) {
      return false;
    }
    const verdicts = judgedOf(card);
    focus.steps.push({path: file.path, before: verdicts.get(file.path) || "", page: focus.page});
    verdicts.set(file.path, verdict);
    if (verdict === "flag") {
      openDraft(card, file.path, 0, null);
    } else {
      focus.page += 1;
      drawMatch(true);
    }
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @returns {boolean} whether a verdict of this focus session was taken back, its page shown again.
   */
  function undoVerdict(card) {
    const step = matchView.focus.steps.pop();
    if (!step) {
      return false;
    }
    const verdicts = judgedOf(card);
    if (step.before) {
      verdicts.set(step.path, step.before);
    } else {
      verdicts.delete(step.path);
    }
    matchView.focus.page = step.page;
    drawMatch(true);
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @param {number} delta pages to move, negative back; the pages run from the first file to the summary after the last.
   * @returns {boolean} always true: the key is taken, also at either end.
   */
  function turnPage(card, delta) {
    const focus = matchView.focus;
    const page = Math.min(Math.max(focus.page + delta, 0), (card.files || []).length);
    if (page !== focus.page) {
      focus.page = page;
      drawMatch(true);
    }
    return true;
  }

  /**
   * @param {string|undefined} move a MATCH_FOCUS_KEYS.pages move, undefined for a key focus mode leaves alone.
   * @param {object} card the focused card.
   * @param {HTMLElement} article its card element.
   * @returns {boolean} whether the move acted: D and A judge the file of the page, W and the arrows turn pages, S takes
   * back the last verdict, ↑ and ↓ scroll; any other Match key, the card's own Shift+D and Tab included, does nothing.
   */
  function focusMoveKey(move, card, article) {
    if (move === "scrollUp" || move === "scrollDown") {
      return matchMicro(move, article);
    }
    if (move === "fine" || move === "flag") {
      return judgeFile(card, move);
    }
    if (move === "before" || move === "after") {
      return turnPage(card, move === "after" ? 1 : -1);
    }
    return move === "undo" && undoVerdict(card);
  }

  /**
   * @returns {boolean} whether Enter opened focus mode on the front card at its first file; a focused control keeps its
   * own Enter, and the release card has no pages.
   */
  function focusEnter() {
    const active = document.activeElement;
    const busy = active instanceof Element && active !== document.body && Boolean(active.closest(FOCUS_BUSY));
    return Boolean(matchView.front) && !matchView.release && !busy && openFocus(matchView.front, 0);
  }

  /**
   * @param {Array<object>} files the card's files in order.
   * @param {Map<string, string>} verdicts their verdicts by path.
   * @param {Array<object>} marks the card's saved comments.
   * @returns {object} rows: per file {path, verdict, comments}, verdict fine, flag or "" when not judged; lines: what a
   * reject sends, every comment as feedbackOf() writes it and "path: flagged" for a flagged file without one; verdict:
   * reject when any file is flagged, else accept; words: the label of that one button.
   */
  function focusSummary(files, verdicts, marks) {
    const rows = files.map((file) => ({path: file.path, verdict: verdicts.get(file.path) || "", comments: marks.filter((mark) => mark.path === file.path)}));
    const bare = rows.filter((row) => row.verdict === "flag" && !row.comments.length).map((row) => `${row.path}: flagged`);
    const lines = [...marks.map(markLine), ...bare];
    const flagged = rows.some((row) => row.verdict === "flag");
    return {rows, lines, verdict: flagged ? "reject" : "accept", words: flagged ? `Reject with ${lines.length === 1 ? "1 file comment" : `${lines.length} file comments`}` : "Accept"};
  }

  /**
   * @param {object} card the focused card.
   * @param {object} summary its focusSummary(): accept decides as Accept on the card does; reject sends its lines as the
   * feedback, the card decided in one step as a reject of 121 is.
   */
  function focusDecide(card, summary) {
    if (summary.verdict === "accept") {
      acceptCard(card);
      return;
    }
    if (refusedHere(card, "Reject")) {
      return;
    }
    if (droppable(card)) {
      dropCard(card);
      return;
    }
    decide(card, "reject", summary.lines.join("\n").slice(0, FEEDBACK_LIMIT), "");
  }

  /**
   * @param {object} card the focused card.
   * @returns {object} its swipes for draggable(): right judges the file fine, left flags it; none on the summary page.
   */
  function focusSwipes(card) {
    const filed = () => Boolean(matchView.focus) && matchView.focus.page < (card.files || []).length;
    return {
      get accept() {
        return filed() ? () => judgeFile(card, "fine") : null;
      },
      get reject() {
        return filed() ? () => judgeFile(card, "flag") : null;
      },
    };
  }

  function focusHead(card) {
    const metrics = card.metrics || [];
    const score = metrics.length ? h("span", {class: "match-focus-score"}, metrics.map((metric) => h("span", {class: "match-metric", "data-metric": metric.id, title: revealed(`${metric.label}: ${metric.value}`)}, h("span", {"aria-hidden": "true"}, metric.emoji), revealed(metric.value))))
      : card.score ? h("span", {class: "pill", "data-tone": "neutral"}, revealed(card.score)) : null;
    return h("header", {class: "match-head match-focus-head"}, agentLink(card.agent || "-", false, "match-name"),
      card.branch ? placeChip("branch", "bi-git", "Branch", card.branch, card.branch) : null, score, card.github ? null : prChips(card), h("span", {class: "spacer"}),
      iconBtn("bi-x-lg", "Back to the card", "btn small ghost match-focus-close", () => matchFocusQuit(), Shortcuts.hint("focus-close", "Back to the whole card, every verdict kept")));
  }

  /**
   * @param {object} card the focused card.
   * @param {Array<object>} files its files.
   * @param {number} page the open page, files.length for the summary.
   * @returns {HTMLElement} the dot strip, one dot per file in its verdict's colour and one for the summary, a click on a
   * dot opening its page, and "4/7 path" of the open page.
   */
  function focusDots(card, files, page) {
    const verdicts = judgedOf(card);
    const dot = (index, words, verdict) => h("li", {}, h("button", {type: "button", class: "match-dot", "data-verdict": verdict, "aria-current": index === page ? "page" : null, ...named(words), on: {click: () => turnPage(card, index - page)}}));
    const dots = files.map((file, index) => {
      const verdict = verdicts.get(file.path) || "";
      return dot(index, `${index + 1}/${files.length} ${revealed(file.path)}: ${FOCUS_VERDICTS[verdict][0]}`, verdict || "open");
    });
    const where = page < files.length ? [h("strong", {}, `${page + 1}/${files.length}`), " ", h("code", {class: "path"}, revealed(files[page].path))] : [h("strong", {}, "Summary"), " ", h("span", {class: "muted"}, `of ${files.length} files`)];
    return h("nav", {class: "match-dots", "aria-label": "Pages"}, h("ol", {class: "match-dot-row"}, dots, dot(files.length, "Summary", "summary")), h("p", {class: "match-page-words"}, where));
  }

  /**
   * @param {object} card the focused card.
   * @param {object} file the file of the page.
   * @returns {HTMLElement} the page: the file open with its head, comments and Diff | File, its head not closing it.
   */
  function focusPage(card, file) {
    const block = fileDetails(card, file, true);
    block.querySelector("summary").addEventListener("click", (event) => {
      if (!(event.target instanceof Element && event.target.closest("a, button"))) {
        event.preventDefault();
      }
    });
    return h("div", {class: "match-files match-focus-page"}, block);
  }

  function focusSummaryPage(card, files) {
    if (card.github) {
      return githubFocusSummary(card, files);
    }
    const summary = focusSummary(files, judgedOf(card), marksOf(card));
    const rows = summary.rows.map((row) => h("li", {class: "match-focus-row", "data-verdict": row.verdict || "open", "data-path": row.path},
      h("div", {class: "row"}, pill(FOCUS_VERDICTS[row.verdict][0], FOCUS_VERDICTS[row.verdict][1]), h("code", {class: "path"}, revealed(row.path))),
      row.comments.length ? h("ul", {class: "match-focus-comments"}, row.comments.map((mark) => h("li", {}, revealed(markLine(mark))))) : null));
    const reject = summary.verdict === "reject";
    const hint = reject ? `${summary.words}: the card is rejected, its agent gets them by radio call at the release` : "Accept: the card is accepted at the release, its comments go along as notes";
    return h("section", {class: "match-focus-summary", "aria-label": "Summary"}, h("h3", {}, "Summary"), h("ol", {class: "match-focus-rows"}, rows),
      h("div", {class: "actions"}, h("button", {type: "button", class: `btn ${reject ? "danger" : "primary"} match-focus-decide`, "data-verdict": summary.verdict, ...named(summary.words, hint), on: {click: () => focusDecide(card, summary)}}, icon(reject ? "bi-x-lg" : "bi-check-lg"), summary.words)));
  }

  /**
   * @param {object} card the focused front card.
   * @returns {HTMLElement} the card at full width: a one-line head, the dot strip and the open page, a file or the
   * summary after the last one.
   */
  function focusCard(card) {
    const files = card.files || [];
    const page = matchView.focus.page;
    const body = h("div", {class: "match-body match-focus-body"}, focusDots(card, files, page), page < files.length ? focusPage(card, files[page]) : focusSummaryPage(card, files));
    const article = h("article", {class: "card match-card front", "data-card": card.id, "data-kind": card.kind, "data-focus": "true", "data-page": String(page), "data-stale": String(Boolean(card.stale)), ...(card.blocked ? {"data-blocked": "", title: card.blocked} : {}), "aria-label": `Focus mode: ${card.kind} card of ${card.agent || "an agent"}`},
      focusHead(card), body);
    article.style.setProperty("--agent-hue", String(Faces.hash(card.agent) % 360));
    paint(article, card.id);
    markable(article, ".match-file tr[data-line]", (row) => openDraft(card, row.closest(".match-file").dataset.path, Number(row.dataset.line), null));
    return article;
  }

  /**
   * @param {object} card the focused card.
   * @returns {HTMLElement} the thin bar under it: Flag, Back, Next and Fine for the file of the page, greyed on the
   * summary, where the card's own decision waits.
   */
  function focusBar(card) {
    const page = matchView.focus.page;
    const filed = page < (card.files || []).length;
    const bar = (cls, iconName, word, id, hint, disabled, run) => h("button", {type: "button", class: `btn small ${cls}`, disabled, ...named(word, Shortcuts.hint(id, hint)), on: {click: run}}, icon(iconName), h("span", {}, word));
    return h("div", {class: "match-actions match-focus-bar", role: "toolbar", "aria-label": "File actions"},
      bar("ghost match-focus-flag", "bi-flag", "Flag", "focus-flag", "Flag: the file needs work, its comment field opens (swipe left)", !filed, () => judgeFile(card, "flag")),
      bar("ghost match-focus-before", "bi-chevron-left", "Back", "focus-before", "Back: the page before, no verdict", page === 0, () => turnPage(card, -1)),
      bar("ghost match-focus-after", "bi-chevron-right", "Next", "focus-after", "Next: the page after, no verdict", !filed, () => turnPage(card, 1)),
      bar("soft match-focus-fine", "bi-check-lg", "Fine", "focus-fine", "Fine: the file is good, on to the next file (swipe right)", !filed, () => judgeFile(card, "fine")));
  }

  /**
   * @param {HTMLElement} article the front card.
   * @returns {Array<HTMLElement>} its files in reading order; matchView.files starts empty for each new front card.
   */
  function frontFiles(article) {
    if (matchView.files.card !== article.dataset.card) {
      matchView.files = {card: article.dataset.card, current: "", closed: []};
    }
    return [...article.querySelectorAll(".match-file")];
  }

  function showFile(file) {
    file.open = true;
    matchView.files.current = file.dataset.path;
    file.scrollIntoView({block: "nearest"});
  }

  /**
   * @param {string} move a MATCH_KEYS.micro move.
   * @param {HTMLElement} article the front card, the release card included.
   * @returns {boolean} whether the move acted: ↑ and ↓ scroll the card's body; while a file is open (the one the keys
   * opened last, else the first open one) ← and → open the file before or after it in its place and Tab closes it;
   * Shift+Tab reopens the file Tab closed last.
   */
  function matchMicro(move, article) {
    const body = article.querySelector(".match-body");
    if (move === "scrollUp" || move === "scrollDown") {
      body.scrollBy({top: (move === "scrollUp" ? -1 : 1) * Math.round(body.clientHeight * MATCH_SCROLL_SHARE), behavior: calm.matches ? "auto" : "smooth"});
      return true;
    }
    const files = frontFiles(article);
    if (move === "fileReopen") {
      const path = matchView.files.closed.pop();
      const file = files.find((entry) => entry.dataset.path === path);
      if (file) {
        showFile(file);
      }
      return Boolean(file);
    }
    const open = files.find((file) => file.open && file.dataset.path === matchView.files.current) || files.find((file) => file.open);
    if (!open) {
      return false;
    }
    if (move === "fileClose") {
      open.open = false;
      matchView.files.closed.push(open.dataset.path);
      matchView.files.current = "";
      return true;
    }
    const next = files[files.indexOf(open) + (move === "fileAfter" ? 1 : -1)];
    if (next) {
      open.open = false;
      showFile(next);
    }
    return true;
  }

  /**
   * @param {string} key the key of a keydown the global handler did not take.
   * @param {boolean} shift whether Shift was held.
   * @returns {boolean} whether the Match stack took it, by MATCH_KEYS: macro D accepts the front card, A rejects it,
   * W skips to the next card, S undoes the last step; on the release card D releases, A and W go on to the next card
   * and Shift+D accepts every waiting red-gate risk without releasing; micro keys go to matchMicro(). The arrows
   * never decide. Enter opens focus mode; while it is open every key goes to focusMoveKey() and acts on the files,
   * never on the card. On a GitHub card githubKey() takes the macro keys: D approves or comments, A requests changes
   * or closes, W skips, O opens it on GitHub, M merges, R reads, L labels; an agent card takes none of M, R, L and O.
   */
  function matchKey(key, shift) {
    const chord = `${shift ? "Shift+" : ""}${key.length === 1 ? key.toLowerCase() : key}`;
    const micro = MATCH_KEYS.micro[chord];
    const move = micro || MATCH_KEYS.macro[chord] || MATCH_FOCUS_KEYS.open[chord];
    if (!move || ui.screen !== "match" || !matchView.dom || !matchView.dom.stack.isConnected) {
      return false;
    }
    if (matchView.focus && focusedOn(matchView.front)) {
      const focused = matchView.dom.stack.querySelector(".match-deck .match-card.front");
      return Boolean(focused) && focusMoveKey(MATCH_FOCUS_KEYS.pages[chord], matchView.front, focused);
    }
    if (move === "focusOpen") {
      return focusEnter();
    }
    if (micro) {
      const article = matchView.dom.stack.querySelector(".match-deck .match-card.front");
      return Boolean(article) && matchMicro(micro, article);
    }
    if (move === "undo") {
      undoStep();
      return true;
    }
    if (matchView.release) {
      const run = matchView.release[move];
      if (run) {
        run();
      }
      return Boolean(run);
    }
    if (move === "acceptAll") {
      return false;
    }
    const card = matchView.front;
    if (card && card.github) {
      return githubKey(move, card);
    }
    if (!["accept", "reject", "later"].includes(move)) {
      return false;
    }
    if (card && !(move === "accept" && lapsedCard(card))) {
      ({accept: acceptCard, reject: rejectCard, later: laterCard})[move](card);
    }
    return Boolean(card);
  }

  /**
   * @param {HTMLElement} article the front card, dragged by its head.
   * @param {object} acts what a swipe runs: accept (right), reject (left), later (up), read at every move; a missing
   * one leaves the card.
   * @param {Function} stays takes the swipe and tells whether the card keeps its offset while it flies off.
   */
  function draggable(article, acts, stays) {
    const head = article.querySelector(".match-head");
    const move = (event) => {
      const drag = matchView.drag;
      if (drag && drag.id === event.pointerId) {
        const [dx, dy] = [event.clientX - drag.x, event.clientY - drag.y];
        const up = -dy > Math.abs(dx);
        article.style.transform = `translate(${dx}px, ${Math.min(0, dy)}px) rotate(${dx / 40}deg)`;
        const lean = up ? "later" : dx > 0 ? "accept" : dx < 0 ? "reject" : "";
        article.dataset.leaning = acts[lean] ? lean : "";
        article.style.setProperty("--lean", String(Math.min(1, up ? -dy / SWIPE_UP : Math.abs(dx) / (SWIPE_SHARE * article.getBoundingClientRect().width))));
      }
    };
    const release = (event) => {
      const drag = matchView.drag;
      if (!drag || drag.id !== event.pointerId) {
        return;
      }
      drag.end();
      const [dx, dy] = [event.clientX - drag.x, event.clientY - drag.y];
      const far = SWIPE_SHARE * article.getBoundingClientRect().width;
      const swiped = event.type === "pointercancel" ? "" : Math.abs(dx) >= far && Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "accept" : "reject") : -dy >= SWIPE_UP && -dy > Math.abs(dx) ? "later" : "";
      article.style.removeProperty("--lean");
      if (!(acts[swiped] && stays(swiped))) {
        article.style.removeProperty("transform");
        delete article.dataset.leaning;
      }
      if (!article.isConnected || !acts[swiped]) {
        return;
      }
      acts[swiped]();
    };
    article.addEventListener("dragstart", (event) => {
      // The swipe moves the card under the pressed point, so the browser would drag the link that lands there.
      if (matchView.drag) {
        event.preventDefault();
      }
    });
    head.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || matchView.drag || (event.target instanceof Element && event.target.closest("button, a, input, textarea, select"))) {
        return;
      }
      const end = () => {
        matchView.drag = null;
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", release);
        window.removeEventListener("pointercancel", release);
      };
      matchView.drag = {x: event.clientX, y: event.clientY, id: event.pointerId, end};
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", release);
      window.addEventListener("pointercancel", release);
    });
  }

  /**
   * @param {object} card a decided match card.
   * @param {object} decision its {verdict, feedback, label}.
   * @returns {object} the inbox entry the release signs: an approval of the review or the ask, the picked option of a
   * decision, the operator row bound to the payload hash the card showed, a rejection carrying the feedback as a
   * radio call to the card's agent, or for a drop the hub-wide dismissal of the expired request, which tells no agent.
   */
  function matchEntry(card, decision) {
    const kind = card.entry || (card.kind === "commit" ? "review" : "operator");
    if (decision.verdict === "drop") {
      return {kind: "dismiss", target: kind, id: card.ref, scope: "expired"};
    }
    const entry = {kind, id: card.ref, verb: decision.verdict === "accept" ? "approve" : "reject", label: decision.verdict === "accept" ? decision.label || "" : "", sha256: kind === "operator" ? card.sha256 || "" : ""};
    if (card.kind === "decision" && Answers.pair(card) && !lapsedCard(card)) {
      return {...entry, verb: "approve", label: decision.label};
    }
    if (decision.verdict === "reject") {
      return {...entry, channel: "call", reason: decision.feedback, to: card.to || ""};
    }
    return card.kind === "command" ? {...entry, payload: card.hash} : entry;
  }

  /**
   * @param {Array<object>} cards the cards /api/match serves now, in stack order.
   * @returns {Array<Array>} [card, decision] pairs: the decided cards in stack order, then each reject whose card is
   * gone, as its card from the time of the reject marked withdrawn.
   */
  function decided(cards) {
    const here = new Set(cards.map((card) => card.id));
    const shown = cards.map((card) => [card, decisionOf(card)]).filter(([, decision]) => decision);
    const gone = [...matchView.decisions.values()].filter((decision) => !here.has(decision.card.id)).map((decision) => [{...decision.card, withdrawn: true}, decision]);
    return [...shown, ...gone];
  }

  const risky = (card, decision) => card.kind === "commit" && decision.verdict === "accept" && card.gate !== "pass";
  const decisionWords = (count) => (count === 1 ? "1 decision" : `${count} decisions`);

  /**
   * @param {object} card a card on the release card.
   * @param {object} decision its decision.
   * @returns {string} why the release cannot carry the row now, "" when it can: the hub refused it last time, it was
   * accepted and expired since, or it is blocked; a reject or drop of a lapsed card still releases.
   */
  function unreleasable(card, decision) {
    if (card.withdrawn) {
      return "";
    }
    const refused = refusedIds.get(card.ref);
    if (refused) {
      return `the hub refused it: ${refused}; reject or drop it`;
    }
    const lapsed = lapsedCard(card);
    if (lapsed && decision.verdict === "accept") {
      return `${expiredWords(card)}: can no longer be granted; reject or drop it`;
    }
    return card.blocked && !(lapsed && decision.verdict !== "accept") ? `not possible now: ${card.blocked}; drop it or send it back to the stack` : "";
  }

  /**
   * @param {Array<Array>} picked [card, decision] pairs from decided().
   * @returns {object} lone: risk-accepted red-gate commits, each signed on its own first; rest: every other accept and
   * reject, signed together with dismissals: the dropped expired cards, dismissed in the hub without a radio message;
   * gone: withdrawn rejects, sent by radio only, a withdrawn drop needing nothing; held: red-gate commits whose risk is
   * not accepted, which block the release until each is risk-accepted or sent back to the stack; bad: rows
   * unreleasable() names, which block the release until each is changed or dropped.
   */
  function releasePlan(picked) {
    const signed = picked.filter(([card]) => !card.withdrawn);
    const bad = signed.filter(([card, decision]) => unreleasable(card, decision));
    const good = signed.filter((pair) => !bad.includes(pair));
    return {
      lone: good.filter(([card, decision]) => risky(card, decision) && decision.risk),
      rest: good.filter(([card, decision]) => !risky(card, decision) && decision.verdict !== "drop"),
      dismissals: good.filter(([, decision]) => decision.verdict === "drop"),
      gone: picked.filter(([card, decision]) => card.withdrawn && decision.verdict !== "drop"),
      held: good.filter(([card, decision]) => risky(card, decision) && !decision.risk),
      bad,
    };
  }

  const droppedKeys = () => {
    const kept = stored(STORE.dropped, []);
    return Array.isArray(kept) ? kept.filter((key) => typeof key === "string") : [];
  };

  /**
   * @param {Array<Array>} bad the unreleasable [card, decision] pairs: their decisions go, their cards leave the deck
   * in this browser for good, the last DROPS_KEPT dropped cards remembered.
   */
  function dropUnreleasable(bad) {
    const keys = bad.map(([card]) => cardKey(card));
    bad.forEach(([card]) => {
      matchView.decisions.delete(card.id);
      refusedIds.delete(card.ref);
    });
    keep(STORE.dropped, [...keys, ...droppedKeys().filter((key) => !keys.includes(key))].slice(0, DROPS_KEPT));
    const gone = new Set(bad.map(([card]) => card.id));
    matchView.cards = matchView.cards.filter((card) => !gone.has(card.id));
    matchView.order = matchView.order.filter((id) => !gone.has(id));
    matchView.history = [];
    toast(`Dropped ${decisionWords(bad.length)}`, bad.map(([card]) => card.title), true);
    drawMatch(true);
  }

  async function releaseMatch(cards) {
    const plan = releasePlan(decided(cards));
    if (plan.bad.length) {
      toast("Release: not possible", plan.bad.map(([card, decision]) => `${card.title}: ${unreleasable(card, decision)}`), false);
      return;
    }
    const together = [...plan.rest, ...plan.dismissals];
    if (matchView.releasing || plan.held.length || !(plan.lone.length + together.length + plan.gone.length)) {
      return;
    }
    matchView.releasing = true;
    const names = new Map([...plan.lone, ...together].map(([card]) => [card.ref, card.title]));
    const done = [];
    try {
      for (const pair of plan.lone) {
        if (!(await submit([matchEntry(...pair)], `Release: ${pair[0].title}`, names))) {
          return;
        }
        done.push(pair);
      }
      if (together.length && !(await submit(together.map((pair) => matchEntry(...pair)), `Release: ${decisionWords(together.length)}`, names))) {
        return;
      }
      done.push(...together, ...plan.gone);
    } finally {
      matchView.releasing = false;
      if (done.length) {
        await settleRelease(done);
      } else {
        drawMatch(true);
      }
    }
  }

  /**
   * @param {Array<Array>} done the released [card, decision] pairs: their cards leave the stack, a withdrawn reject
   * goes to its agent by radio call, the line notes of an accepted card by post.
   */
  async function settleRelease(done) {
    const gone = new Set(done.map(([card]) => card.id));
    matchView.epoch += 1;
    matchView.cards = matchView.cards.filter((card) => !gone.has(card.id));
    done.forEach(([card]) => matchView.decisions.delete(card.id));
    matchView.history = [];
    drawMatch(true);
    await fetchMatch();
    for (const [card, decision] of done) {
      if (card.withdrawn) {
        await radioSend({to: card.to || card.agent, text: `Rejected: ${card.title}. The card was withdrawn before the release. Feedback:\n${decision.feedback}`, upload: "", cls: "call", voice: ""});
        continue;
      }
      const notes = decision.verdict === "accept" ? feedbackOf(card) : "";
      if (notes && card.to) {
        await radioSend({to: card.to, text: `Granted: ${card.title}. Notes:\n${notes}`, upload: "", cls: "post", voice: ""});
      }
      matchView.marks.delete(cardKey(card));
      matchView.judged.delete(cardKey(card));
      [...matchView.drafts.keys()].filter((key) => key.startsWith(`${cardKey(card)}|`)).forEach((key) => matchView.drafts.delete(key));
    }
  }

  function riskButton(decision) {
    const taken = Boolean(decision.risk);
    const words = taken ? "Risk accepted" : "Accept risk: gate not green";
    const hint = taken ? "Risk accepted: the commit gets its own passkey signature at the release; click to take it back" : "Accept risk: the gate is not green; until you click, the release leaves this commit out and it goes back to the stack";
    return h("button", {type: "button", class: "btn small match-accept-risk", "aria-pressed": String(taken), "data-tone": taken ? "warn" : "bad", title: hint, on: {click: () => {
      decision.risk = !taken;
      drawMatch(true);
    }}}, icon(taken ? "bi-shield-fill-exclamation" : "bi-shield-exclamation"), words);
  }

  /**
   * @param {Array<Array>} held the [card, decision] pairs of releasePlan().held: red-gate commits whose risk waits.
   * @returns {boolean} always true, the key is taken: Shift+D on the release card accepts each risk as its Accept
   * risk button would and sends nothing, so the release stays a manual passkey step.
   */
  function acceptRisks(held) {
    held.forEach(([, decision]) => {
      decision.risk = true;
    });
    if (held.length) {
      drawMatch(true);
    } else {
      toast("Nothing waits for approval", ["Every listed decision can be released as it is."], true);
    }
    return true;
  }

  function backToStack(card) {
    logStep(card.id);
    matchView.decisions.delete(card.id);
    refusedIds.delete(card.ref);
    toBack(card.id);
    drawMatch(true);
  }

  /**
   * @param {object} card a card on the release card.
   * @returns {string} why Accept is impossible for it now, "" when it is possible.
   */
  function acceptBlock(card) {
    if (lapsedCard(card)) {
      return `${expiredWords(card)}: it can no longer be granted`;
    }
    if (card.blocked) {
      return `not possible now: ${card.blocked}`;
    }
    if (card.stale) {
      return `the card is stale: ${card.stale_reason}`;
    }
    return needsPick(card) || pickOnly(card) ? "pick one of its options" : "";
  }

  function menuEntry(words, mark, why, act) {
    return h("button", {type: "button", class: "menu-item", disabled: Boolean(why), title: why ? revealed(`${words}: ${why}`) : revealed(words), on: {click: (event) => {
      event.currentTarget.closest("details").open = false;
      act();
    }}}, icon(mark), revealed(words), why ? h("span", {class: "muted match-verdict-why"}, revealed(why)) : null);
  }

  /**
   * @param {object} card a card on the release card, not withdrawn.
   * @param {object} decision its decision.
   * @returns {HTMLElement} its verdict pill as a menu: each option of a decision card, Accept, Reject (Drop for an
   * expired card) and Back to the stack, an impossible entry greyed with its reason.
   */
  function verdictMenu(card, decision) {
    const [word, tone, mark] = MATCH_VERDICTS[decision.verdict];
    const lapsed = lapsedCard(card);
    const options = card.kind === "decision" && !card.multi && Array.isArray(card.options) ? card.options.map((option) => menuEntry(`Pick: ${shownPick(option.label)}`, "bi-signpost-split", lapsed ? acceptBlock(card) : "", () => decide(card, "accept", "", option.label))) : [];
    const accept = card.kind === "decision" && Array.isArray(card.options) ? null : menuEntry("Accept", "bi-check-lg", acceptBlock(card), () => acceptCard(card));
    const rejectWhy = card.blocked && !lapsed ? `not possible now: ${card.blocked}` : pickOnly(card) && !lapsed ? "a choice is answered with one of its options" : "";
    return h("details", {class: "menu match-verdict-menu"},
      h("summary", {class: "pill match-verdict", "data-tone": tone, ...named(`${word}: change`, "Change this decision")}, icon(mark), decision.label ? revealed(`${word}: ${shownPick(decision.label)}`) : word, caret()),
      h("div", {class: "menu-box end", role: "group", "aria-label": "Change the decision"}, options, accept, droppable(card) ? menuEntry("Drop (expired)", "bi-trash", "", () => dropCard(card)) : menuEntry("Reject …", "bi-x-lg", rejectWhy, () => rejectCard(card)), menuEntry("Back to the stack", "bi-stack", "", () => backToStack(card))));
  }

  function overviewRow(card, decision) {
    const [kindName, kindTone, kindIcon] = MATCH_KINDS[card.kind] || [card.kind, "neutral", "bi-collection"];
    const [word, tone, mark] = MATCH_VERDICTS[decision.verdict];
    const back = iconBtn("bi-arrow-counterclockwise", card.withdrawn ? "Drop the reject" : "Back to the stack", "btn small ghost match-undecide", () => backToStack(card), card.withdrawn ? "Drop the reject: nothing is sent" : "Back to the stack: the card goes behind the release card, last in the deck");
    const risk = risky(card, decision);
    const held = risk && !decision.risk;
    const bad = unreleasable(card, decision);
    const dropped = decision.verdict === "drop";
    const note = bad ? `Cannot be released: ${bad}.` : card.withdrawn ? "Card withdrawn: the feedback goes to its agent by radio call at the release." : dropped ? "Dismissed in the hub for every browser at the release; its agent gets no message." : decision.verdict === "reject" && decision.hash !== card.hash ? "Card changed since your reject." : held ? "Accept its risk or send it back to the stack: the release waits until you do." : "";
    const verdict = card.withdrawn || dropped ? h("span", {class: "pill match-verdict", "data-tone": tone}, icon(mark), word) : verdictMenu(card, decision);
    return h("li", {class: "match-decision", "data-card": card.id, "data-verdict": decision.verdict, "data-withdrawn": String(Boolean(card.withdrawn)), "data-held": String(held), "data-bad": String(Boolean(bad))},
      h("div", {class: "row"}, agentFace(card.agent || "-", false), h("span", {class: "pill", "data-tone": kindTone}, icon(kindIcon), kindName), h("strong", {class: "match-decision-title"}, revealed(card.title)), h("span", {class: "spacer"}),
        risk && !bad ? riskButton(decision) : verdict, decision.verdict === "reject" && !card.withdrawn ? iconBtn("bi-pencil", "Edit feedback", "btn small ghost match-edit", () => rejectCard(card)) : null, back),
      note ? h("p", {class: `muted match-decision-note${bad ? " match-decision-bad" : ""}`}, icon(bad ? "bi-exclamation-octagon" : "bi-info-circle"), revealed(note)) : null,
      decision.verdict === "reject" ? h("pre", {class: "match-decision-feedback"}, revealedLines(decision.feedback === "" ? "no feedback text" : decision.feedback)) : null);
  }

  /**
   * @param {string} cls the button's classes after match-act: its tone and its role.
   * @param {string} iconName the icon on its round face.
   * @param {string} word the label under the face.
   * @param {string} hint its tooltip.
   * @param {boolean} disabled whether it is greyed and takes no click.
   * @param {Function} run what a click runs.
   * @param {string} key the id of its Shortcuts.TABLE entry, whose key the tooltip names after a middle dot.
   * @returns {HTMLElement} one button of the deck's action row; every card's row holds three of the same width.
   */
  function matchAct(cls, iconName, word, hint, disabled, run, key) {
    return h("button", {type: "button", class: `match-act ${cls}`, disabled, ...named(word, Shortcuts.hint(key, hint)), on: {click: run}},
      h("span", {class: "match-act-face", "aria-hidden": "true"}, icon(iconName)), h("span", {class: "match-act-label"}, word));
  }

  /**
   * @param {object} card the front card.
   * @returns {string} what its Accept does or why it can not; PICK_AT_LEAST_ONE for a multi decision with no option
   * toggled.
   */
  function acceptHint(card) {
    if (card.blocked) {
      return `Accept: not possible now. ${card.blocked}`;
    }
    if (card.stale) {
      return `Accept: refused while the card is stale (${card.stale_reason})`;
    }
    if (card.kind === "rule") {
      return "Accept: opens its row, where the passkey signs exactly this rule";
    }
    if (card.kind !== "decision") {
      return "Accept (swipe right)";
    }
    if (needsPick(card)) {
      return card.multi ? PICK_AT_LEAST_ONE : "Accept: pick one of its options";
    }
    return `Accept: ${shownPick(acceptLabel(card))} (swipe right)`;
  }

  /**
   * @param {HTMLElement} button the deck's Accept button.
   * @param {object} card the front card; Accept is disabled while it is blocked, stale or waits for a pick, and the
   * PICK_AT_LEAST_ONE tooltip names no key, since D then does nothing.
   */
  function syncAccept(button, card) {
    const hint = acceptHint(card);
    button.disabled = Boolean(card.blocked || card.stale) || needsPick(card);
    button.title = hint === PICK_AT_LEAST_ONE ? hint : Shortcuts.hint("match-accept", revealed(hint));
  }

  /**
   * @param {object} card the front card.
   * @param {boolean} lapsed whether it expired or waits in Claude.
   * @returns {object} its swipes for draggable(); accept is read live, so it is missing while the card lapsed or a
   * multi decision has no option toggled, and a right swipe then leaves the card.
   */
  function matchSwipes(card, lapsed) {
    return {
      get accept() {
        return lapsed || (card.multi && needsPick(card)) ? null : () => acceptCard(card);
      },
      reject: () => rejectCard(card),
      later: () => laterCard(card),
    };
  }

  /**
   * @param {Array<object>} cards the cards in stack order.
   * @param {number} open how many cards wait undecided behind it.
   * @returns {object} card: the release card, front card of the deck with every decision; actions: its row of the
   * deck, Cancel on the left, Skip, Release on the right; its moves (D or a right swipe releases, A, W or a left
   * swipe skips to the next card, Shift+D runs acceptRisks()) mirrored in matchView.release for the keys.
   */
  function releaseCard(cards, open) {
    const picked = decided(cards);
    const plan = releasePlan(picked);
    const held = plan.held.length;
    const bad = plan.bad.length;
    const count = held || bad ? 0 : plan.lone.length + plan.rest.length + plan.dismissals.length + plan.gone.length;
    const badWhy = plan.bad.map(([card, decision]) => `${card.title}: ${unreleasable(card, decision)}`).join("\n");
    const heldWhy = `Release waits: ${held === 1 ? "one red-gate commit waits" : `${held} red-gate commits wait`} for your risk accept or its way back to the stack.\n${plan.held.map(([card]) => card.title).join("\n")}`;
    const signatures = plan.lone.length ? `${plan.lone.length === 1 ? "The risk-accepted commit gets its own" : `Each of the ${plan.lone.length} risk-accepted commits gets its own`} passkey signature first, then one signature releases the rest` : "One passkey signature releases every decision";
    const run = () => releaseMatch(cards);
    const skip = open ? () => {
      logStep(RELEASE);
      toBack(RELEASE);
      drawMatch(true);
    } : null;
    const releaseHint = held ? `${heldWhy}\nShift+D accepts every waiting risk; the release stays yours.` : bad ? `Release waits: drop or change ${bad === 1 ? "this row" : `these ${bad} rows`} first.\n${badWhy}` : count ? `Release (swipe right): ${signatures}; after each signature ${undoWords()}.` : "Nothing to release yet.";
    const release = matchAct("match-release", "bi-key", "Release", revealed(releaseHint), !(count || bad), run, "match-accept");
    release.setAttribute("aria-disabled", String(Boolean(bad)));
    const skipHint = open ? `Skip: on to the next card, the release card to the back (A, swipe left); S undoes the last step` : "Skip: no other card waits";
    const cancel = matchAct("match-drop", "bi-x-lg", "Cancel", revealed(bad ? `Cancel: drop the ${bad === 1 ? "row" : `${bad} rows`} that cannot be released, and their cards leave the deck.\n${badWhy}` : "Cancel: no row is blocked, nothing to drop."), !bad, () => dropUnreleasable(plan.bad));
    const article = h("article", {class: "card match-card front match-release-card match-overview", "data-card": "release", "aria-label": "Release card: the decisions"},
      h("header", {class: "match-head"}, widenToggle(), h("h2", {class: "match-title"}, icon("bi-key"), "Release"),
        h("p", {class: "muted match-release-hint"}, [count ? "D or a right swipe releases" : "", held ? "Shift+D accepts every waiting risk" : "", open ? "A, W or a left swipe skips to the next card" : "", "S undoes the last step."].filter(Boolean).join("; "))),
      h("div", {class: "match-body"},
        h("p", {class: "muted"}, "Nothing has run yet. Accepted commits get the operator's signature for their exact tree, accepted commands run once as jobs under Waits on Operator, accepted asks are granted, every picked option and every rejection goes to its agent by radio call, every dropped expired card is dismissed in the hub for every browser without a message."),
        picked.length ? h("ol", {class: "match-decisions"}, picked.map(([card, decision]) => overviewRow(card, decision))) : h("p", {class: "muted"}, "No decision yet.")));
    paint(article, "release");
    matchView.release = {accept: count || bad ? run : null, reject: skip, later: skip, acceptAll: () => acceptRisks(plan.held)};
    draggable(article, matchView.release, () => false);
    return {card: article, actions: h("div", {class: "match-actions"}, cancel, matchAct("match-skip", "bi-arrow-up", "Skip", skipHint, !skip, skip, "match-later"), release)};
  }

  /**
   * @param {Array<object>} rest the cards lying behind the front card.
   * @returns {Array<HTMLElement>} at most MATCH_PEEKS pile layers, deepest first.
   */
  function layersOf(rest) {
    return rest.slice(0, MATCH_PEEKS).map((card, index) => {
      const layer = h("div", {class: "match-layer", "data-card": card.id, "data-depth": String(index + 1), "data-stale": String(Boolean(card.stale)), "aria-hidden": "true", inert: ""});
      paint(layer, card.id);
      return layer;
    }).reverse();
  }

  function matchScreen() {
    const stack = h("div", {class: "match-stack"});
    const count = h("span", {class: "muted"});
    const tally = h("span", {class: "match-tally"}, "0");
    const decisions = h("button", {type: "button", class: "btn small soft match-open-overview", ...named("Decisions", "Decisions: the release card with every decision, to change and release them"), on: {click: () => {
      toFront(RELEASE);
      drawMatch(true);
    }}}, icon("bi-card-checklist"), tally);
    const peeks = h("button", {type: "button", class: "btn small soft match-peeks-toggle", "aria-pressed": String(peeksShown()), ...named("Next cards", "Next cards: show or hide the row of waiting cards below the buttons"), on: {click: () => {
      keep(peeksKey(), !peeksShown());
      drawMatch(true);
    }}}, icon("bi-collection"));
    const hiddenCount = h("span", {class: "match-hidden-count"});
    const hidden = h("button", {type: "button", class: "btn small soft match-hidden", hidden: true, "aria-haspopup": "menu", ...named("Hidden cards", "Hidden cards: the Show filter or their eye hides them; a click opens the funnel to show them again"), on: {click: openShowMenu}}, icon("bi-eye-slash"), hiddenCount);
    matchView.dom = {stack, count, decisions, tally, peeks, hidden, hiddenCount};
    matchView.sig = "";
    if (matchView.drag) {
      matchView.drag.end();
    }
    if (!matchView.watched) {
      matchView.watched = ViewStore.on(Funnel.PATH, () => drawMatch(true));
    }
    const bar = boxHead("Match", "task-toolbar", h("strong", {class: "box-title"}, icon("bi-stack"), "Match"), count, hidden, h("span", {class: "spacer"}), decisions, peeks,
      iconBtn("bi-list-check", "Tasks", "btn small soft", () => go("tasks", null), "Tasks: back to the task list"));
    bar.dataset.funnelSlot = "";
    fetchMatch();
    return h("div", {class: "graph tasks match", "data-panel": "tasks/match", "aria-label": "Match"}, bar, stack);
  }

  /**
   * @returns {Element} the Match stack for a Home tile, kept while it still holds the live stack, without the
   * data-panel and toolbar of the screen: its card count, hidden-cards and decisions buttons go to the tile head, the
   * Show filter to the tile's own funnel (MATCH_TILE), and its next-cards row stays off until the tile head's toggle
   * shows it, stored apart from the Match page's.
   */
  function homeMatch() {
    const kept = homeView.hosts.get("tasks/match");
    if (kept && matchView.dom && kept.contains(matchView.dom.stack)) {
      return kept;
    }
    const host = h("div", {class: "match-home"}, matchScreen());
    host.querySelectorAll("[data-panel]").forEach((node) => node.removeAttribute("data-panel"));
    host.querySelector(".task-toolbar").remove();
    matchView.dom.home = true;
    matchView.dom.peeks.setAttribute("aria-pressed", String(peeksShown()));
    homeView.heads.set("tasks/match", h("div", {role: "toolbar", "aria-label": "Match"}, matchView.dom.count, matchView.dom.hidden, matchView.dom.decisions, matchView.dom.peeks));
    homeView.hosts.set("tasks/match", host);
    window.setTimeout(() => drawMatch(true), 0);
    return host;
  }

  function drawMatch(force) {
    const dom = matchView.dom;
    if (!dom || !dom.stack.isConnected) {
      return;
    }
    if (!matchView.loading && MatchClock.due(Date.now(), matchView.fetched, matchRefresh())) {
      fetchMatch();
    }
    if (matchView.cards === null) {
      fadeSwap(dom.stack, [h("p", {class: "muted"}, "Loading cards …")]);
      return;
    }
    const cards = matchOrder([...matchView.cards, ...githubCards()]);
    const byId = new Map(cards.map((card) => [card.id, card]));
    [...matchView.decisions].forEach(([id, decision]) => {
      const card = byId.get(id);
      const lapsedAway = decision.verdict === "drop" && !card;
      if (lapsedAway || (decision.verdict === "accept" && (!card || card.stale || card.hash !== decision.hash))) {
        matchView.decisions.delete(id);
        if (card && card.hash !== decision.hash) {
          toast(`Accept dropped: ${card.title}`, ["The card changed since your accept: decide it again."], false);
        }
      }
    });
    const filter = matchHidden();
    const revealing = veilsShown();
    const veiled = veiledKeys();
    const split = showSplit(cards, filter, revealing ? null : veiled);
    const open = split.open;
    matchView.counts = {...showCounts(open), [HIDDEN_CARDS]: open.filter((card) => veiled.has(cardKey(card))).length};
    matchView.waits = waitsHidden(open, filter);
    const waiting = open.filter((card) => !card.stale && !card.blocked);
    matchView.order = deckOrder(matchView.order, cards, matchView.decisions.size > 0);
    const cleared = matchView.openBefore > 0 && !waiting.length && matchView.decisions.size > 0;
    if (cleared) {
      toFront(RELEASE);
    }
    const byOpen = new Map(split.shown.map((card) => [card.id, card]));
    const rotation = matchView.order.filter((id) => id === RELEASE || byOpen.has(id));
    const releasing = rotation[0] === RELEASE;
    if (matchView.focus && (releasing || !focusedOn(byOpen.get(rotation[0])))) {
      matchView.focus = null;
    }
    shuffleCycle(idleDeck(rotation, byOpen), rotation[0] || "");
    const sig = JSON.stringify([cards.map((card) => [card.id, card.hash, card.live_hash, card.stale, card.born, card.gate, card.files ? card.files.length : null, card.merge ? [card.merge.kind, card.merge.target, card.merge.error] : null, (card.pr_diffs || []).map((diff) => [diff.slug, diff.state, diff.head, diff.error])]), [...matchView.decisions].map(([id, decision]) => [id, decision.verdict, decision.feedback, decision.label, decision.hash, decision.risk]), rotation, [...filter], revealing, [...veiled], Math.floor(state.now / DAY), githubView.data ? githubView.data.actions : null]);
    if (!force && sig === matchView.sig && !cleared) {
      matchView.openBefore = waiting.length;
      return;
    }
    const before = dom.stack.querySelector(".match-card.front");
    if (before && !before.dataset.fly && before.dataset.card !== (rotation[0] || null)) {
      Object.assign(matchView, {front: null, release: null});
      vanish(before, () => drawMatch(true));
      return;
    }
    matchView.openBefore = waiting.length;
    matchView.sig = sig;
    dom.count.textContent = split.shown.length === 1 ? "1 card waits" : `${split.shown.length} cards wait`;
    dom.hidden.hidden = !split.hidden;
    dom.hiddenCount.textContent = hiddenWords(split.hidden);
    dom.tally.textContent = String(matchView.decisions.size);
    dom.peeks.setAttribute("aria-pressed", String(peeksShown()));
    dom.decisions.hidden = !matchView.decisions.size || releasing;
    matchView.release = null;
    if (!rotation.length && split.hidden) {
      matchView.front = null;
      const empty = emptyState(allHiddenWords(split.hidden), "The Show filter of the funnel or their eye hides them; Show all brings every kind and state back, the funnel switch Show hidden cards the cards hidden by eye.");
      empty.classList.add("match-empty", "match-all-hidden");
      empty.querySelector(".empty-mark").replaceWith(h("span", {class: "match-hidden-mark", "aria-hidden": "true", title: allHiddenWords(split.hidden)}, icon("bi-eye-slash")));
      empty.append(h("button", {type: "button", class: "btn primary match-show-all", ...named("Show all", "Show all: every card kind and state back in the deck"), on: {click: showAll}}, icon("bi-eye"), "Show all"));
      fadeSwap(dom.stack, [h("div", {class: "match-deck"}, empty)]);
      return;
    }
    if (!rotation.length) {
      matchView.front = null;
      const empty = emptyState("No card waits", "Nothing waits on the operator.");
      empty.classList.add("match-empty");
      empty.querySelector(".empty-mark").replaceWith(matchGlass());
      fadeSwap(dom.stack, [h("div", {class: "match-deck"}, empty)]);
      return;
    }
    const behind = rotation.slice(1).filter((id) => id !== RELEASE).map((id) => byOpen.get(id));
    dom.stack.dataset.wide = String(matchWide());
    dom.stack.dataset.focus = String(Boolean(matchView.focus));
    const peekRow = (rest) => (rest.length && peeksShown() ? h("div", {class: "match-peeks", role: "group", "aria-label": `${rest.length} more cards`}, rest.map(peekTab)) : null);
    if (releasing) {
      matchView.front = null;
      const scrolledRelease = before && before.dataset.card === "release" ? before.querySelector(".match-body").scrollTop : 0;
      const {card: shown, actions} = releaseCard(cards, behind.length);
      shown.dataset.fresh = String(!before || before.dataset.card !== "release");
      if (cleared) {
        confetti();
      }
      const peeksBelow = peekRow(behind);
      fadeSwap(dom.stack, [h("div", {class: "match-deck"}, layersOf(behind), shown), actions, ...(peeksBelow ? [peeksBelow] : [])], (root, swap) => {
        swap();
        shown.querySelector(".match-body").scrollTop = scrolledRelease;
      });
      return;
    }
    const front = byOpen.get(rotation[0]);
    const rest = behind;
    matchView.front = front;
    const accept = matchAct("match-accept", "bi-check-lg", "Accept", "", true, () => acceptCard(front), "match-accept");
    syncAccept(accept, front);
    const declining = front.kind === "decision" && Answers.pair(front) ? `Reject: ${shownPick(Answers.pair(front).no)}, with an optional comment on what to do instead (swipe left)` : "Reject with feedback (swipe left)";
    const lapsed = lapsedCard(front);
    const lapseHint = front.blocked_kind === "claude" ? "Reject: its dialog is open in Claude, answer it there; a reject here sends your feedback to its agent by radio (swipe left)" : "Reject: it expired before you decided; it leaves the deck at once, without feedback or a message, and the release dismisses it for every browser (swipe left; S undoes)";
    const rejectHint = lapsed ? lapseHint : front.blocked ? `Reject: not possible now. ${front.blocked}` : pickOnly(front) ? "Reject: a choice is answered with one of its options" : declining;
    const reject = matchAct("match-reject", "bi-x-lg", "Reject", revealed(rejectHint), !lapsed && (Boolean(front.blocked) || pickOnly(front)), () => rejectCard(front), "match-reject");
    const later = matchAct("match-later", "bi-arrow-up", "Later", "Later: on to the next card, this one to the back (swipe up); S undoes the last step", rotation.length < 2, () => laterCard(front), "match-later");
    const peeks = peekRow(rest);
    const focused = focusedOn(front);
    const shown = matchCard(front);
    const scrolled = before && before.dataset.card === front.id && (before.dataset.page || "") === (shown.dataset.page || "") ? before.querySelector(".match-body").scrollTop : 0;
    shown.dataset.fresh = String(!before || (before.dataset.card !== front.id && before.dataset.fly !== "shuffle"));
    const veil = veiled.has(cardKey(front));
    shown.dataset.veiled = String(veil);
    shown.append(veilButton(front, veil));
    if (focused) {
      draggable(shown, focusSwipes(front), () => false);
    } else if (front.github) {
      draggable(shown, {accept: () => githubAccept(front), reject: () => githubReject(front), later: () => laterCard(front)}, (swiped) => swiped === "later");
    } else {
      draggable(shown, matchSwipes(front, lapsed), (swiped) => (swiped === "accept" && flies(front)) || swiped === "later");
    }
    const actions = focused ? focusBar(front) : front.github ? githubActs(front, later) : h("div", {class: "match-actions"}, reject, later, accept);
    fadeSwap(dom.stack, [h("div", {class: "match-deck"}, layersOf(rest), shown), actions, ...(peeks && !focused ? [peeks] : [])], (root, swap) => {
      keepDrafts(root, () => keepTyping(root, swap), matchView);
      shown.querySelector(".match-body").scrollTop = scrolled;
    });
  }
