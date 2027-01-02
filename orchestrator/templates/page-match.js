  const MATCH_PEEKS = 2;
  const LONG_PRESS = 550;
  const PRESS_SLOP = 10;
  const MATCH_KINDS = {commit: ["Commit", "info", "bi-git"], command: ["Command", "warn", "bi-terminal"], ask: ["Ask", "warn", "bi-shield-lock"], decision: ["Decision", "info", "bi-signpost-split"], rule: ["Rule", "neutral", "bi-shield-check"], bind: ["Bind", "warn", "bi-fingerprint"]};
  const MATCH_VERDICTS = {accept: ["Accept", "ok", "bi-check-lg"], reject: ["Reject", "bad", "bi-x-lg"], drop: ["Drop (expired)", "neutral", "bi-trash"]};
  const SWIPE_SHARE = 0.25;
  const SWIPE_UP = 80;
  const FEEDBACK_LIMIT = 2000;
  const FLY_MS = 400;
  const CONFETTI = 28;
  const CONFETTI_GONE = 9000;
  const DROPS_KEPT = 200;
  const DROP_KEEP_MS = 7 * 24 * 60 * 60 * 1000;
  const PATTERNS = ["dots", "stripes", "waves", "grid", "rings"];
  const RELEASE = "release";
  const UNOPENED_WHY = "open its files first";
  const AWAITS_WHY = "waits until its commit card is accepted in this release or before";
  const HELD_WHY = "red gate: accept its risk first (Shift+D)";
  const RELEASE_OFFLINE = "No connection to the hub: nothing was signed or sent; release again once it answers.";
  const HANDED_HOLD_MS = 24 * 60 * 60 * 1000;
  const HANDED_KEPT = 200;
  const RELEASE_TICK = 2000;
  const RELEASE_KEPT = 1500;
  const RELEASE_FADE = 4000;
  const MATCH_STAMPS = {running: "RUNNING", queued: "QUEUED", stale: "STALE", expired: "EXPIRED", claude: "IN CLAUDE", terminal: "NEEDS YOU IN CLI", waiting: "WAITING", missed: "WINDOW MISSED", failed: "FAILED", handed: "APPROVED", done: "DONE", approval_expired: "APPROVAL EXPIRED", needs_you: "✋ NEEDS YOU", blocked: "BLOCKED"};
  const lapsedCard = (card) => card.blocked_kind === "expired" || card.blocked_kind === "claude";
  const acceptsRunning = (card) => card.blocked_kind === "running" && card.blocked_by !== "cli";
  const DROP_KINDS = ["expired", "failed"];
  const droppable = (card) => DROP_KINDS.includes(card.blocked_kind);
  const dropWords = (card) => `Drop (${droppable(card) ? card.blocked_kind : "expired"})`;
  const verdictOf = (card, verdict) => (verdict === "drop" ? [dropWords(card), ...MATCH_VERDICTS.drop.slice(1)] : verdict === "reject" && card.declinable ? ["Decline (expired)", ...MATCH_VERDICTS.reject.slice(1)] : MATCH_VERDICTS[verdict]);
  const SHUFFLE_GLIDE_MS = 1000;
  const SHUFFLE_REST_MS = 2000;
  const DECK_STEP_MS = SHUFFLE_REST_MS + SHUFFLE_GLIDE_MS;
  const MATCH_PAGE = "tasks/match";
  const HIDDEN_CARDS = "hidden-cards";
  const HIDDEN_KEPT = 500;

  /**
   * @param {object} card a card as /api/match serves it.
   * @returns {boolean} whether it waits on the operator: false while it is blocked on the runner (QUEUED, RUNNING or
   * any other block), true for an acting card, a lapsed one (lapsedCard()), which a reject drops or answers, a failed
   * row (droppable()), which a reject drops, a row whose job waits for the operator's input (277, NEEDS YOU) and a CLI
   * only row (terminal), which only operator.py run in the operator's terminal answers.
   */
  const needsAction = (card) => !card.blocked || lapsedCard(card) || droppable(card) || card.blocked_kind === "needs_you" || card.blocked_kind === "terminal";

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
   * @returns {?Element} for a row a clock gate holds (170): the release time in local time with the minutes left
   * ("10:08 · in 42 min") and a read-only dial running down to it; null for any other card.
   */
  function waitClock(card) {
    if (card.blocked_kind !== "waiting" || !Number.isInteger(card.not_before)) {
      return null;
    }
    const left = Math.max(0, card.not_before - Date.now() / 1000);
    const at = new Date(card.not_before * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    const face = dial({value: Math.min(DIAL_MAX, Math.ceil(left / 60)), label: "Minutes until the row opens", name: "wait-dial", min: 0, max: DIAL_MAX, page: DIAL_PAGE,
      readout: (minutes) => Dial.countdown(minutes * 60), spoken: (minutes) => `${minutes} minutes until the row opens`, readonly: true, live: Dial.counting(card.not_before, 60)});
    return h("div", {class: "match-wait"}, face.root, h("span", {class: "match-wait-time"}, `${at} · in ${Math.ceil(left / 60)} min`));
  }

  /**
   * @param {object} card a card as /api/match serves it.
   * @returns {string} why it is greyed, a MATCH_STAMPS key: stale first, else its blocked_kind (running, queued, or
   * terminal for a row only operator.py run in a shell can answer), any other block as blocked; "" for a card that can act.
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

  const CLI_HINT = "Needs you in the CLI: the run waits for typed input; run it with operator.py run in your terminal";

  /**
   * @param {object} card a CLI card, greyStamp() terminal: a run that waits for typed input.
   * @returns {Element} its stamp: the terminal symbol and NEEDS YOU IN CLI, in its tooltip why it waits in the CLI (its
   * blocked words, which carry the row's cli_why) and how to run it, and a copy button for its command.
   */
  const cliStamp = (card) => {
    const why = card.blocked || CLI_HINT;
    return h("span", {class: "match-stamp", "data-stamp": "terminal", role: "note", "aria-label": `Needs you in the CLI. ${why}`, "data-tip": why}, icon("bi-terminal"), MATCH_STAMPS.terminal, card.command ? copyButton(card.command) : null);
  };

  const MATCH_SHOWS = [...Object.entries(MATCH_KINDS).map(([kind, [word]]) => [kind, word]), ["expired", "Expired"], ["stale", "Stale"], ["failed", "Failed"], ["waiting", "Waiting"], ["greyed", "Greyed"], ["cli", "CLI only"], ...GitHubInbox.SOURCES];
  const SHOW_GROUPS = [["Source", GitHubInbox.SOURCES.map(([key]) => key)], ["Kind", Object.keys(MATCH_KINDS)], ["State", ["expired", "stale", "failed", "waiting", "greyed", "cli"]]];
  const SHOW_STATES = {stale: "stale", expired: "expired", running: "greyed", queued: "greyed", terminal: "cli", blocked: "greyed", failed: "failed", waiting: "waiting", missed: "waiting", handed: "waiting", done: "greyed", approval_expired: "expired"};
  const showState = (card) => SHOW_STATES[greyStamp(card)] || "";
  const SHARED_CARD_KEYS = ["agent", "repo"];
  const MATCH_QUERY = {views: () => ["match"], keys: SHARED_CARD_KEYS};

  /**
   * @param {object} card a Match card.
   * @returns {boolean} whether the shared filter of every task view (156) lets it through: its agent: and repo:
   * values apply to the card's agent and repository; a key it lacks and a card shownCard() always shows stay free.
   */
  function sharedShown(card) {
    const text = TaskQuery.appliedQuery(taskView.q, SHARED_CARD_KEYS);
    return !text || TaskQuery.matches(TaskQuery.parse(text), {task: card.id, worker: card.agent || "-", roles: {}, repo: card.repo || "", title: card.title || ""}, taskQueryContext());
  }

  const shownCard = (card, hidden) => !hidden.has(card.kind) && !hidden.has(showState(card)) && GitHubMatch.sourceShown(card, hidden) && (["ask", "bind", "decision", "needs_you", "terminal"].some((word) => word === card.kind || word === card.blocked_kind) || (sharedShown(card) && agentPicked([card.agent].filter(Boolean)))) && expiryShown(card);

  /**
   * @param {Array<object>} open the undecided cards.
   * @param {Set<string>} hidden the MATCH_SHOWS keys the Show filter hides.
   * @returns {number} how many of them wait on the operator (neither stale nor blocked, or CLI only) and the Show filter
   * hides; the eye hides a card on purpose, so it is not counted.
   */
  const waitsHidden = (open, hidden) => open.filter((card) => !card.stale && (!card.blocked || card.blocked_kind === "terminal") && !shownCard(card, hidden)).length;
  const matchWidget = () => MATCH_PAGE;

  /**
   * @returns {Set<string>} the MATCH_SHOWS keys the Show section of the Match page's funnel hides, one set for the page
   * and its Home tile alike (250), kept in the view store; any other stored value is ignored.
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
   * Hides it in this browser when shown, shows it again when hidden, a parked one for good (unpark()); the newest
   * HIDDEN_KEPT keys are kept.
   */
  function toggleVeil(card) {
    if (card.parked) {
      unpark(card);
      return;
    }
    const key = cardKey(card);
    const veiled = veiledKeys();
    const kept = [...veiled].filter((one) => one !== key);
    keep(STORE.hiddenCards, (veiled.has(key) ? kept : [...kept, key]).slice(-HIDDEN_KEPT));
    drawMatch(true);
  }

  /**
   * @param {object} card the front card.
   * @param {boolean} veiled whether its eye hid it; it only shows while the funnel switch "Show hidden cards" is on.
   * @returns {HTMLElement} the eye, which drawMatch() puts between the size button and Audit in the head's tool group
   * (393): open to hide the card, crossed to show it again.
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
   * many they hide; filtered: how many of those the filters hide (266), the rest only their eye. A decided card is
   * never hidden: it stays on the release card and goes out with the release.
   */
  function showSplit(cards, hidden, veiled) {
    const open = cards.filter((card) => !decisionOf(card));
    const through = open.filter((card) => shownCard(card, hidden));
    const shown = through.filter((card) => !(veiled && veiled.has(cardKey(card))));
    return {open, shown, hidden: open.length - shown.length, filtered: open.length - through.length};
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
   * with the count of the undecided cards each covers (matchView.counts of the last draw) and, for a source or a kind,
   * the swatch of its card tint (266), then the switch "Show hidden cards" with the count of the cards hidden with
   * their eye.
   */
  function matchFunnelItems() {
    const counts = matchView.counts || {};
    const words = Object.fromEntries(MATCH_SHOWS);
    const swatches = {Source: CardTint.sourceHue, Kind: CardTint.kindHue};
    return [...SHOW_GROUPS.flatMap(([group, keys]) => keys.map((key) => ({id: key, label: words[key], group, count: counts[key] || 0, swatch: Object.hasOwn(swatches, group) ? swatches[group](key) : null}))),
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
   * @param {object} split showSplit() of the deck.
   * @param {boolean} only whether the count of the hidden eye (221) shows only the hidden cards.
   * @param {boolean} revealed whether the eye shows every card while the filters stay set (266).
   * @returns {Array<object>} the cards the deck deals: every undecided card while revealed, else split.shown, or with
   * only the undecided cards it leaves out.
   */
  function dealt(split, only, revealed) {
    if (revealed) {
      return split.open;
    }
    if (!only) {
      return split.shown;
    }
    const through = new Set(split.shown.map(cardKey));
    return split.open.filter((card) => !through.has(cardKey(card)));
  }

  /**
   * @param {boolean} reveal true when the eye of the hidden eye (266) shows every Match card while the Show filter,
   * the shared filter and the card eyes stay set; false applies them again. Ends the hidden-only view.
   */
  function revealHidden(reveal) {
    matchView.revealed = reveal;
    matchView.hiddenOnly = false;
    drawMatch(true);
  }

  /**
   * @param {boolean} only true when the count of the hidden eye (221) shows only the hidden cards, false for every
   * card again.
   */
  function showHiddenOnly(only) {
    matchView.hiddenOnly = only;
    matchView.revealed = false;
    drawMatch(true);
  }
  const MATCH_KEYS = {get macro() { return Shortcuts.moves("match", "macro"); }, get micro() { return Shortcuts.moves("match", "micro"); }};
  const MATCH_FOCUS_KEYS = {get open() { return Shortcuts.moves("match", "zoom"); }, get pages() { return Shortcuts.moves("focus", "page"); }, get skip() { return Shortcuts.entry("focus-skip").keys; }};
  const FOCUS_BUSY = "button, a, summary, input, textarea, select";
  const FOCUS_VERDICTS = {fine: ["Fine", "ok"], flag: ["Flagged", "bad"], "": ["Not judged", "neutral"]};
  const fileComments = (count) => (count === 1 ? "1 file comment" : `${count} file comments`);
  const MATCH_SCROLL_SHARE = 0.25;
  const FOCUS_TOP = 8;
  const FOCUS_SETTLE_FRAMES = 4;
  const PICK_AT_LEAST_ONE = "Pick at least one option";
  const matchView = {cards: null, backlog: [], order: [], marks: new Map(), markSeq: 0, drafts: new Map(), typing: null, focus: null, judged: new Map(), opened: new Map(), decisions: new Map(), toggles: new Map(), others: new Map(), history: [], release: null, releasing: false, released: new Map(), releaseTick: null, lingers: 0, front: null, shown: "", drag: null, dom: null, sig: "", fetched: 0, loading: false, press: null, flying: false, openBefore: 0, epoch: 0, timer: null, shuffle: null, paused: null, slot: "later", flipped: "", liveTimer: 0, turn: 0, files: {card: "", current: "", closed: []}, counts: null, waits: 0, watched: null, hiddenOnly: false, revealed: false, needSkipped: new Set(), parked: new Set(), ring:{ids: [], idle: new Set()}, seenHunks: new Set(), seenPending: new Set(), seenCard: null, seenTimer: 0, follow: "", handAt: -Infinity, focusWatch: null};
  Funnel.section(MATCH_PAGE, {kind: "show", name: "Match", items: matchFunnelItems, warn: () => matchView.waits});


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

  /**
   * @returns {void} arms the next read at the Match refresh, also while another page is open (385), so the Tasks badge
   * learns of a new card at once; the hourglasses turn only while the deck shows. A hidden tab arms none, so no
   * background tab makes the hub build the deck; startTimers() reads again once the tab shows.
   */
  function matchCycle() {
    window.clearTimeout(matchView.timer);
    if (document.hidden) {
      return;
    }
    if (matchShown()) {
      matchView.turn += 1;
      document.querySelectorAll(".match-glass").forEach((glass) => {
        glassLook(glass);
        glass.replaceChildren(glassFace());
      });
    }
    matchView.timer = window.setTimeout(fetchMatch, MatchClock.wait(Date.now(), matchView.fetched, matchRefresh()));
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
    matchView.shown = matchView.shown === id ? "" : matchView.shown;
  };

  /**
   * @param {string[]} kept the order so far: card ids and RELEASE.
   * @param {string[]} fresh the ids of the cards new to the stack.
   * @param {Set<string>} open the ids of the undecided cards.
   * @param {string} shown the id the last draw showed in front (matchView.shown), RELEASE for the release card.
   * @returns {string[]} kept with the fresh cards queued before the release card, or behind it once it is the front
   * card the operator sees, also while cards the Show filter hides still precede it; the release card keeps its place
   * in the round.
   */
  function releaseLast(kept, fresh, open, shown) {
    const at = kept.indexOf(RELEASE);
    const reached = shown === RELEASE || kept.find((id) => id === RELEASE || open.has(id)) === RELEASE;
    return at < 0 || reached ? [...kept, ...fresh] : [...kept.slice(0, at), ...fresh, ...kept.slice(at)];
  }

  /**
   * @param {string[]} order the order so far: card ids and RELEASE.
   * @param {Array<object>} cards every card of the stack.
   * @param {boolean} decided whether the release card shows: ReleaseStates.cardShows() of the decisions and released rows.
   * @returns {string[]} order with the release card only while it shows, added last when it was missing,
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
   * @param {string[]} order the deck order: card ids and RELEASE.
   * @param {Set<string>} parked the ids of the CLI-only cards D passed in the detail view (parkCard()).
   * @returns {string[]} order with the parked cards behind every other card, each group in its order so far.
   */
  const parkedLast = (order, parked) => [...order.filter((id) => !parked.has(id)), ...order.filter((id) => parked.has(id))];

  /**
   * @param {string[]} rotation the shown deck in order: card ids and RELEASE.
   * @param {Map<string, object>} byOpen the shown undecided cards by id.
   * @returns {boolean} whether the deck idles: two or more unparked cards, no release card, none that needs action and
   * none whose approval expired (declinable, 420), which keeps its place until the operator declines it.
   */
  function idleDeck(rotation, byOpen) {
    const moving = rotation.filter((id) => !matchView.parked.has(id));
    return moving.length > 1 && moving.every((id) => id !== RELEASE && !needsAction(byOpen.get(id)) && !byOpen.get(id).declinable);
  }

  /**
   * @param {boolean} idle idleDeck() of the deck drawMatch() shows.
   * @param {string} top the id of its front card.
   * Arms shuffleStep() SHUFFLE_REST_MS after each new front card of an idle deck, since the moment its wait began (the
   * ⏸ fill, 280); never under reduced motion or while the operator paused the deck (pauseDeck()). Any other deck stops
   * it, a glide included, and clears the pause.
   */
  function shuffleCycle(idle, top) {
    if (!idle || calm.matches) {
      matchView.paused = null;
    }
    const armed = matchView.shuffle;
    const runs = idle && !calm.matches && !matchView.paused;
    if (armed && runs && armed.top === top) {
      return;
    }
    if (armed) {
      window.clearTimeout(armed.timer);
      shuffleGlide(false);
    }
    matchView.shuffle = runs ? {top, since: Date.now(), timer: window.setTimeout(shuffleStep, SHUFFLE_REST_MS)} : null;
  }

  /**
   * @param {string[]} rotation the shown deck in order: card ids and RELEASE.
   * @param {Map<string, object>} byOpen the shown undecided cards by id.
   * @returns {string} IdleDeck.slot() of the deck (280), kept in matchView.slot, once shuffleCycle() armed or stopped
   * its rotation.
   */
  function deckSlot(rotation, byOpen) {
    const idle = idleDeck(rotation, byOpen);
    shuffleCycle(idle, rotation[0] || "");
    matchView.slot = IdleDeck.slot(idle, Boolean(matchView.paused), calm.matches);
    return matchView.slot;
  }

  /**
   * @param {string} top the id of the front card the step was armed for.
   * @returns {boolean} whether the deck may still move it: shown, the same front card, no action needed, not paused,
   * no fly, drag or press under way.
   */
  function shuffleFree(top) {
    const front = matchView.front;
    return matchShown() && Boolean(front) && front.id === top && !needsAction(front) && !matchView.paused && !matchView.flying && !matchView.drag && !matchView.press;
  }

  function holdDeck() {
    if (matchView.slot !== "pause") {
      return;
    }
    const armed = matchView.shuffle;
    const now = Date.now();
    matchView.paused = {top: matchView.shown, since: armed && armed.top === matchView.shown ? armed.since : now, at: now};
  }

  function pauseDeck() {
    if (matchView.paused) {
      matchView.paused = null;
    } else {
      holdDeck();
    }
    drawMatch(true);
  }

  /**
   * @param {string} slot pause or play: IdleDeck.slot() of the shown deck.
   * @returns {HTMLElement} the Later slot of an idle deck (280): ⏸ or ▶ on the round face, which fills from the bottom
   * in a tone a little lighter than its own as the countdown to the next card, running with the armed shuffle and
   * frozen while paused; --fill holds the fraction at the draw, so the fill reads right without animation too.
   */
  function pauseAct(slot) {
    const {glyph, word, hint} = IdleDeck.SLOTS[slot];
    const [armed, paused, now] = [matchView.shuffle, matchView.paused, Date.now()];
    const held = paused && paused.top === matchView.shown ? IdleDeck.fill(paused.since, now, DECK_STEP_MS, paused.at) : 0;
    const fraction = paused ? held : armed ? IdleDeck.fill(armed.since, now, DECK_STEP_MS) : 0;
    const filler = h("span", {class: "match-pause-fill", "aria-hidden": "true"});
    filler.style.setProperty("--fill", String(fraction));
    filler.style.setProperty("--fill-ms", `${DECK_STEP_MS}ms`);
    filler.style.setProperty("--fill-delay", `${-Math.round(fraction * DECK_STEP_MS)}ms`);
    return h("button", {type: "button", class: "match-act match-later match-pause", "data-slot": slot, "aria-pressed": String(slot === "play"), "aria-label": word, "data-tip": Shortcuts.hint("match-later", hint), on: {click: pauseDeck}},
      h("span", {class: "match-act-face", "aria-hidden": "true"}, filler, h("span", {class: "match-pause-glyph"}, glyph)));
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
    matchView.shuffle = {...matchView.shuffle, timer: window.setTimeout(shuffleLand, SHUFFLE_GLIDE_MS)};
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
   * Keeps the order and the card's decision from before the step, so Backspace can put both back.
   */
  function logStep(id) {
    matchView.history.push({id, front: id, order: [...matchView.order], decision: matchView.decisions.get(id)});
  }

  function undoStep() {
    const step = matchView.history.pop();
    if (!step) {
      toast("Nothing to undo", ["Every step back to the last release is undone."], false);
      return;
    }
    matchView.undone = step;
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
    const place = (card) => (card.blocked_kind === "claude" ? 0 : card.blocked ? 2 : 1);
    const fresh = cards.filter((card) => !kept.includes(card.id)).sort((a, b) => place(a) - place(b) || Number(a.stale) - Number(b.stale) || (a.created_ts || 0) - (b.created_ts || 0));
    const open = new Set(cards.filter((card) => !decisionOf(card)).map((card) => card.id));
    matchView.order = releaseLast(kept, fresh.map((card) => card.id), open, matchView.shown);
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
  const matchHome = () => Boolean(matchView.dom && matchView.dom.home);
  const sizeMode = () => MatchSize.modeOf(stored(STORE.wide, false) === true, stored(STORE.full, false) === true, matchHome());

  /**
   * @returns {boolean} true: the size moved on one step of MatchSize.next() (393 decision 3), both flags were kept in
   * this browser and the deck redrew.
   */
  function cycleSize() {
    const flags = MatchSize.flags(MatchSize.next(sizeMode(), matchHome()));
    keep(STORE.wide, flags.wide);
    keep(STORE.full, flags.full);
    drawMatch(true);
    return true;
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
    return h("tr", {class: "match-mark", "data-line": mark.line, "data-mark": mark.id, "data-kind": LineKinds.kindOf(mark)}, h("td", {colspan: columns}, h("div", {class: "match-mark-line", title: `Saved comment on ${where}`}, icon("bi-chat-square-text"), lineKindChip(mark),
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
   * @param {object|null} mark the saved mark to edit, its text and kind in the field; null for a new comment.
   * Opens the comment field of that line or mark, or focuses it when its draft is open already.
   */
  function openDraft(card, path, line, mark) {
    const key = draftKey(card, draftSlot(path, line, mark));
    if (!matchView.drafts.has(key)) {
      const text = mark ? mark.comment : "";
      matchView.drafts.set(key, {key, path, line, mark: mark ? mark.id : null, kind: LineKinds.kindOf(mark), text, start: text.length, end: text.length, picks: []});
    }
    matchView.typing = key;
    drawMatch(true);
  }

  /**
   * @param {Array<object>} marks the saved marks of one card, changed in place.
   * @param {object} draft the draft to save: path, line, kind and mark, the id of the mark it edits or null.
   * @param {string} comment the trimmed text as sent.
   * An edit takes the text and kind in place; a new comment, or an edit whose mark is gone, adds a mark
   * (LineKinds.saved()).
   */
  function saveDraftMark(marks, draft, comment) {
    matchView.markSeq += 1;
    marks.splice(0, marks.length, ...LineKinds.saved(marks, draft, comment, matchView.markSeq, {path: draft.path, line: draft.line, ...(draft.moved ? {moved: true} : {})}));
  }

  /**
   * @param {object} card a Match card.
   * @returns {object} LineKinds.gated() of its Accept: disabled while a blocker mark holds, reading "Accept (N blockers)",
   * for a commit question no page can show (card.undrawn), whose lines a toast then says, and while a script differs
   * from its pin, is missing or cannot be held against it (377, ScriptPages.gate()).
   */
  const acceptGate = (card) => card.undrawn ? {disabled: true, label: "Accept", hint: `Accept: not possible here. ${card.undrawn}`, lines: [card.undrawn]} : card.pin_blocks ? ScriptPages.gate(card.pin_blocks) : LineKinds.gated("Accept", marksOf(card), (mark) => lineWhere(mark.path, mark.line));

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
    field.append(h("td", {colspan: columns}, h("div", {class: "match-comment-box"}, h("code", {}, where), lineKindSwitch(draft), answerCloud(words, []), words, h("div", {class: "actions"}, cancel, save))));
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

  /**
   * @param {object} card a decision card.
   * @returns {object} {picked, text}: its Other row, kept in matchView.others across redraws: whether Pick is
   * pressed and the typed text; a new one starts unpicked with the card's draft.
   */
  function cardOther(card) {
    const key = cardKey(card);
    const other = matchView.others.get(key) || {picked: false, text: (drafts.get(card.ref) || "").trim()};
    matchView.others.set(key, other);
    return other;
  }

  const OTHER_FIRST = "Text stands in Other: pick Other to send it, or clear the field first.";
  /**
   * @param {object} card a Match card.
   * @returns {string} why its Other row keeps Accept off: text typed but Other not picked, or Other picked while empty;
   * "" when Accept may send, so typed text is never dropped for another option.
   */
  function otherBlock(card) {
    const other = card.kind === "decision" ? matchView.others.get(cardKey(card)) : null;
    if (!other) {
      return "";
    }
    if (other.text && !other.picked) {
      return `Accept: ${OTHER_FIRST}`;
    }
    return other.picked && !other.text ? "Accept: Other is picked but empty: type an answer or unpick it" : "";
  }

  const otherAnswer = (card) => (!otherBlock(card) && card.kind === "decision" && (matchView.others.get(cardKey(card)) || {}).picked ? matchView.others.get(cardKey(card)).text : "");
  const toggledLabels = (card) => card.options.filter((option) => cardToggles(card).has(option.label)).map((option) => option.label).join(PICKED);
  const pickOnly = (card) => card.kind === "decision" && card.entry === "decision" && !Answers.pair(card);
  const needsPick = (card) => card.kind === "decision" && (Boolean(otherBlock(card)) || (!otherAnswer(card) && (card.multi ? !toggledLabels(card) : !card.recommended && !Answers.pair(card))));
  const acceptLabel = (card) => (card.kind !== "decision" ? "" : otherAnswer(card) || (card.multi ? toggledLabels(card) : Answers.pair(card) ? Answers.pair(card).yes : card.recommended));
  const flies = (card) => !card.blocked && !card.stale && card.kind !== "rule" && !needsPick(card) && !acceptGate(card).disabled && !unseenOf(card).length;

  function matchFileRows(card, file) {
    const diffed = patched(card) || Boolean(file.pr);
    const patch = revealedPatch(card, file) ?? file.patch;
    const rows = diffed ? (patch ? Diffs.rows(patch).map(patchRow) : []) : ScriptPages.readable(file) ? contentRows(file.content) : [];
    const columns = diffed ? 4 : 2;
    const marks = marksOf(card).filter((mark) => mark.path === file.path);
    const placed = new Set();
    const draftOf = (line, mark) => matchView.drafts.get(draftKey(card, draftSlot(file.path, line, mark)));
    return foldSeen(card.id, file.path, rows.flatMap((row) => {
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
    }), diffed && card.seen && !fileSeen(card, file) && !DiffModes.risky(file) ? card.seen[file.path] : undefined, hunkVerdicts(card, file), columns);
  }

  const fileSeen = (card, file) => patched(card) && !file.pr && Boolean(card.whole) && card.whole.has(file.path);

  /**
   * @param {object} card a Match card.
   * @param {object} file one of its files.
   * @returns {Array|undefined} the hub's verdicts on the file's hunks (231), undefined for a PR file or a card without
   * a diff.
   */
  const hunkVerdicts = (card, file) => (patched(card) && !file.pr && card.verdicts ? card.verdicts[file.path] : undefined);

  /**
   * @param {object} card a Match card.
   * @param {object} file one of its files, no PR file.
   * @returns {object} {reason, digest} the hub names for the file in the card's folds (241), OPEN_FOLD without.
   */
  const cardFolds = (card, file) => (card.folds && card.folds[file.path]) || OPEN_FOLD;

  /**
   * @param {object} card a Match card.
   * @param {object} file one of its files, no PR file.
   * @returns {object} reasonedFold() of the file's DiffModes.fold(): seen once this browser signed every hunk of it,
   * signed once it signed its whole patch, closed under the hub's reason (cardFolds()).
   */
  const matchFold = (card, file) => reasonedFold(DiffModes.fold(settings.diffs, DiffModes.kindOf(card), file, fileSeen(card, file) || (patched(card) && Boolean(card.seen) && Diffs.allSeen(file.patch, card.seen[file.path]))), cardFolds(card, file).reason, fileSeen(card, file));

  /**
   * @param {Object} card a Match card.
   * @returns {string[]} the context a hand-off call carries for it: card id, kind, agent, its review or row, branch,
   * repository, worktree, tree, diff digest, and the reason it is blocked, which names the hub job of a failed row.
   */
  const cardContext = (card) => [
    ["card", card.id], ["kind", card.kind], ["agent", card.agent], [card.kind === "command" ? "row" : "ref", card.ref], ["title", card.title],
    ["branch", card.branch], ["repo", card.repo], ["worktree", card.worktree || card.directory], ["tree", card.hash], ["diff", card.diff_sha256],
    ["command", card.command], ["blocked", card.blocked],
  ].filter(([, value]) => value).map(([name, value]) => `- ${name}: ${value}`);

  handContexts.push(() => (ui.screen === "match" && matchView.front && matchView.front.id ? cardContext(matchView.front) : []));

  const fileHunks = (card, file) => (file ? MatchSeen.hashesOf(matchSeenView(card), file) : null);

  /**
   * @param {Object} card a Match card.
   * @param {Object} file one of its files.
   * @returns {HTMLElement|null} on a card with hunks the seen mark of 321 (✓ seen, ○ opened before, ● unseen, ◐ partly new), which
   * seenPaint() keeps current; on a commit card without them, for a file Accept makes the operator open (mustOpen()):
   * ✅ once it was opened in this version or its whole patch signed before, ⬜ while not.
   */
  function openedMark(card, file) {
    const hashes = fileHunks(card, file);
    if (hashes) {
      const shown = seenShown(hashes);
      const [glyph, words] = MatchSeen.MARKS[shown];
      return h("span", {class: "file-seen", role: "img", "data-seen": shown, "aria-label": words, "data-tip": words}, glyph);
    }
    if (card.kind !== "commit" || !mustOpen(file)) {
      return null;
    }
    const key = matchOpenKey(card);
    const done = Boolean(card.whole && card.whole.has(file.path)) || diffView.opened.has(`${key}\n${file.path}`);
    return h("span", {class: "file-opened", role: "img", "data-open-key": key, "data-open-path": file.path, "data-opened": done ? "yes" : "no", ...named(done ? OPENED_WORDS : UNOPENED_WORDS)}, done ? OPENED_MARK : UNOPENED_MARK);
  }

  /**
   * @param {string} path a file of a Match card.
   * @param {string} digest the digest the hub keeps its audit rows under (cardFolds()).
   * @returns {HTMLElement} 🧾, whose click lists every decision the audit database holds on the file (openFileAudit()).
   */
  const fileAuditLink = (path, digest) => h("button", {type: "button", class: "btn small ghost fold-mark file-audit", ...named("Audit", "Audit: every decision the audit database holds on this file"), on: {click: (event) => {
    event.preventDefault();
    event.stopPropagation();
    openFileAudit(path, digest);
  }}}, "🧾");

  function fileHead(card, file) {
    const count = marksOf(card).filter((mark) => mark.path === file.path).length;
    const marks = count ? h("span", {class: "match-marks", title: `${count} marks`}, String(count)) : null;
    if (file.pr) {
      return prFileHead(card, file, marks);
    }
    if (patched(card)) {
      const tone = DIFF_TONES[file.status] || "neutral";
      const stat = file.status === "B" ? icon("bi-file-earmark-binary") : h("span", {class: "stat"}, h("span", {class: "add"}, `+${file.additions}`), h("span", {class: "del"}, `-${file.deletions}`));
      const folded = matchFold(card, file).reason;
      const digest = cardFolds(card, file).digest;
      const reason = foldMark(folded, hunkVerdicts(card, file), digest, file.path);
      return h("summary", {class: "diff-head"}, openedMark(card, file), h("span", {class: "letter", "data-tone": tone}, file.status), pathCode(card.worktree || card.directory, file.path, revealed(file.from ? `${file.from} → ${file.path}` : file.path)),
        file.mode && file.mode !== "100644" ? h("code", {class: "mode", title: `mode: ${file.mode}`}, file.mode) : null, h("span", {class: "spacer"}),
        file.note ? h("span", {class: "note", title: file.note}, icon(file.status === "B" ? "bi-file-earmark-binary" : "bi-eye-slash"), file.note) : null, riskMark(file), reason, digest && !reason ? fileAuditLink(file.path, digest) : null, marks, stat);
    }
    const tone = file.state === "read" ? "ok" : "bad";
    return h("summary", {class: "diff-head"}, h("span", {class: "letter", "data-tone": tone}, icon("bi-file-earmark-text")), pathCode(card.worktree || card.directory, file.path, revealed(file.path)), h("span", {class: "spacer"}),
      ScriptPages.note(file) ? h("span", {class: "note", title: file.reason}, icon("bi-exclamation-triangle"), ScriptPages.note(file)) : null, foldMark(matchFold(card, file).reason, undefined, "", file.path), marks, h("span", {class: "muted"}, `${file.size} B`));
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
   * @param {object} file one of a card's files.
   * @returns {HTMLElement|null} the sha256 of a payload file over the one its command pins it with (377), red once its
   * pin does not hold; null for a file without either.
   */
  function fileHashes(file) {
    const named = ScriptPages.hashes(file);
    return named.length ? h("dl", {class: "match-file-hashes"}, named.map(([name, value]) => [h("dt", {}, name), h("dd", {}, h("code", {"data-hash": name}, value))])) : null;
  }

  /**
   * @param {object} card the Match card.
   * @param {object} file one of its files.
   * @param {boolean} opened whether the file shows open; open in a focused card, Files only draws its patch (321).
   * @returns {HTMLElement} the file as a details block: its head, its file comments and its diff (or content), Diff |
   * File where FileMode can show it; a withheld file keeps its note and ships no text; a file its diff mode folds
   * (182, 231) carries its fold reason in data-fold so openOnScroll leaves it closed.
   */
  function fileDetails(card, file, opened) {
    const fold = file.pr ? {mode: "", reason: ""} : matchFold(card, file);
    const mode = fold.mode === "files" && opened && focusedOn(card) ? "open" : fold.mode;
    const hunks = fileHunks(card, file) ? JSON.stringify(fileHunks(card, file)) : null;
    if (mode === "files") {
      return h("details", {class: "match-file", "data-path": file.path, "data-mode": "files", "data-hunks": hunks}, fileHead(card, file));
    }
    const rows = matchFileRows(card, file);
    const diffed = patched(card) || Boolean(file.pr);
    const pictures = diffed && !file.pr ? imageBlock(card, file, cardFolds(card, file).reason) : null;
    const table = rows.length ? h("div", {class: "diff-scroll"}, h("table", {class: "diff"}, h("tbody", {}, rows))) : file.pr ? prFileBody(card, file) : file.status === "B" ? null : h("p", {class: "muted"}, diffed ? "No patch shipped for this file." : "Not read.");
    return h("details", {class: "match-file", "data-path": file.path, "data-state": diffed ? null : file.state, "data-pin": file.pin || null, "data-fold": mode === "folded" ? fold.reason : null, "data-hunks": hunks, open: opened}, fileHead(card, file), diffed ? null : fileHashes(file), fileNotes(card, file), pictures, diffed && !file.pr ? fileModes(card, file, table, () => viewSeen(card, file)) : table);
  }

  /**
   * @param {Object} card a Match card.
   * @returns {string} the key its opened files count under (markOpened()): a commit card's that of its review's diff,
   * diffKey() of the inbox review it releases, so a release finds them; every other card's id.
   */
  const matchOpenKey = (card) => (card.kind === "commit" && card.diff_sha256 ? `${card.id}@${card.diff_sha256}` : card.id);

  /**
   * @param {Object} card a Match card whose grant signs its diff.
   * @returns {Object} the pending review or ask it releases, as revealFiles() takes it: kind, id and diff_sha256 from the card
   * itself, so diffKey() of it is matchOpenKey(card) whether or not the inbox of the state lists the review yet.
   */
  const revealTarget = (card) => ({kind: card.kind === "ask" ? "ask" : "review", id: card.ref, diff_sha256: card.diff_sha256});

  /**
   * @returns {string[]} matchOpenKey() of every card whose diff is signed the shown Match deck lists, none while it is hidden; the
   * clear text revealed on them stays in page memory (forgetRevealed()).
   */
  const matchRevealKeys = () => (matchShown() && Array.isArray(matchView.cards) ? matchView.cards.filter(SignItems.bindsDiff).map(matchOpenKey) : []);

  function fileBlock(card, file, index) {
    const preset = file.pr ? index === 0 : matchFold(card, file).mode === "open";
    const opened = matchView.opened.has(card.id) ? matchView.opened.get(card.id).has(file.path) : preset;
    const block = fileDetails(card, file, opened);
    const openKey = matchOpenKey(card);
    if (!file.pr) {
      block.setAttribute("data-open-key", openKey);
      block.setAttribute("data-open-path", file.path);
    }
    if (opened && !file.pr) {
      markOpened(openKey, file.path);
      openedMarks(block);
    }
    block.addEventListener("toggle", () => {
      if (block.open && !file.pr) {
        markOpened(openKey, file.path);
        syncFrontAccept();
      }
    });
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
    const link = ["branch", "rules"].includes(place) ? null : pathLink(value, {class: "match-where", "data-place": place, title: `${label}: ${full} (${PATH_ACTIONS})`, "aria-label": `${label}: ${full}, ${PATH_ACTIONS}`, ...whole},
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
      card.kind === "commit" ? placeChip("rules", "bi-shield-lock", "MEDUSA rules", card.rules_sha256 || "none", card.rules_sha256 ? `rules ${card.rules_sha256.slice(0, 12)}` : "no rules") : null,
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

  /**
   * @param {string} name the card's agent, "-" for none.
   * @param {boolean} working whether the card's own work runs (387).
   * @returns {HTMLElement} the head's agent (294): its stamp (stampFace(), 312), the avatar in its three rings (310)
   * with its rank badge over its bottom right, 32 px inside the head bar (393), and its name on one line; for an agent
   * a button that opens it, so the face is ringedFace() and holds no button of its own; the avatar pulses while working.
   */
  function matchAgent(name, working) {
    const avatar = stampFace(name, ringedFace);
    if (working) {
      workingFace(avatar);
    }
    if (!isAgent(name)) {
      return h("span", {class: "agent-link match-agent"}, avatar, h("span", {class: "match-name"}, dash(name)));
    }
    const shown = Object.hasOwn(people(), name) ? nameOf(name) : name;
    const open = revealed(`Open ${shown}${HumanAgents.scopeNote(people()[agentKey(name)])}${working ? " · this card's work runs" : ""}`);
    return h("button", {type: "button", class: "linkish agent-link match-agent", "aria-label": open, "data-tip": open, on: {click: openFrom(name)}}, avatar, h("span", {class: "match-name"}, revealed(shown)));
  }

  /**
   * @param {string} agent a card's agent, "" or "-" for none.
   * @returns {string} the colour of its card's top fade (294): the agent's CardTint hue, the muted neutral tint for a
   * card without an agent, never transparent.
   */
  const agentFade = (agent) => (agent && agent !== "-" ? `hsl(${CardTint.hueOf(agent)} 70% 55% / 0.78)` : "color-mix(in srgb, var(--muted) 45%, transparent)");

  const matchFades = {observer: typeof ResizeObserver === "function" ? new ResizeObserver((entries) => entries.forEach((entry) => entry.target.style.setProperty("--card-h", `${Math.round(entry.contentRect.height)}px`))) : null, last: null};

  /**
   * @param {HTMLElement} article the Match card the deck shows now.
   * @param {string} agent its agent.
   * @returns {HTMLElement} article with the colour of its top fade and --card-h kept at its height, the base of the
   * fade, an eighth of the card (294); the card shown before is no longer watched.
   */
  function fadeCard(article, agent) {
    article.style.setProperty("--agent-fade", agentFade(agent));
    if (matchFades.observer) {
      if (matchFades.last) {
        matchFades.observer.unobserve(matchFades.last);
      }
      matchFades.observer.observe(article);
      matchFades.last = article;
    }
    return article;
  }

  /**
   * @returns {boolean} whether the deck shows its front card full size (354): the stack's data-full, which drawMatch()
   * sets before it draws the card.
   */
  const fullSize = () => Boolean(matchView.dom) && matchView.dom.stack.dataset.full === "true";

  /**
   * @param {Object} card a decision card; a multi one keeps its toggled options in cardToggles() across redraws, and
   * the deck's Accept sends them.
   * @returns {HTMLElement} its choiceDialog(); an answer is picked now and sent at the release.
   */
  function matchOptions(card) {
    const kept = decisionOf(card);
    const toggled = cardToggles(card);
    const other = cardOther(card);
    const resync = () => {
      const button = matchView.front === card && matchView.dom ? matchView.dom.stack.querySelector(".match-actions .match-accept") : null;
      if (button) {
        syncAccept(button, card);
      }
    };
    const pick = (label) => {
      if (other.text) {
        toast("Pick refused", [OTHER_FIRST], false);
        return;
      }
      matchView.toggles.delete(cardKey(card));
      decide(card, "accept", "", label);
    };
    const otherSelect = {picked: () => other.picked, set: (picked) => { other.picked = picked; resync(); }, typed: (text) => { other.text = text; resync(); }};
    return choiceDialog({...card, id: card.ref}, {pick, toggled, toggle: card.multi ? resync : null, otherSelect, chosen: kept ? kept.label : "", locked: lapsedCard(card), hint: `picked now, sent to ${calledNow(card.agent) || "its agent"} at the release`, group: "match-options", other: OTHER_PROMPT});
  }

  /** @param {Object} card an agent Match card. @returns {HTMLElement} its head (382, 393): a bar of who and age, kind and states with the score, and the tool group (matchTools()); then the place row, the title and the facts, or at full size the facts as a column beside the body (matchLead()). */
  function matchHead(card) {
    const [kindName, kindTone, kindIcon] = MATCH_KINDS[card.kind] || [card.kind, "neutral", "bi-collection"];
    const risk = MatchRisk.riskOf(card);
    const bar = h("div", {class: "match-bar"},
      h("div", {class: "match-who"}, cardAgent(card, (name) => matchAgent(name, card.running === true)), card.kind === "bind" ? null : h("span", {class: "match-age"}, ageWords(card.born))),
      h("div", {class: "states"}, typeof bulkBox === "function" ? bulkBox(card) : null, risk ? h("span", {class: "pill match-risk-label", "data-risk": risk}, MatchRisk.labelOf(risk)) : null, h("span", {class: "pill match-kind", "data-tone": kindTone}, icon(kindIcon), h("span", {class: "match-kind-name"}, kindName)), modeChip(card), card.gate ? pill(`gate ${card.gate}`, card.gate === "pass" ? "ok" : "bad") : null,
        card.stale ? h("span", {class: "pill match-stale-pill", "data-tone": "bad"}, icon("bi-hourglass-split"), "stale") : null,
        card.handed ? h("span", {class: "pill match-handed-pill", "data-tone": "warn", title: revealed(`Handed back to ${card.handed.agent} ${new Date(card.handed.at).toLocaleString()}, no new version since: ${card.handed.reason}`)}, icon("bi-arrow-return-left"), `${card.handed.agent}, no answer`) : null, prChips(card)),
      matchScore(card), matchTools(card));
    const [place, upstream, ...notes] = matchFacts(card);
    return fullSize() ? h("header", {class: "match-head"}, bar, h("aside", {class: "match-facts", "aria-label": "Facts"}, place, upstream, notes))
      : h("header", {class: "match-head"}, bar, place, upstream, matchLead(card)[0], notes);
  }

  function matchPayload(card) {
    if (card.kind === "decision") {
      return h("section", {class: "match-payload"}, reasonParts(card.reason), Answers.pair(card) ? null : matchOptions(card), card.pictures ? loosePictures(card, false) : null, decisionDocuments(card));
    }
    if (card.kind === "rule") {
      return h("section", {class: "match-payload"}, ruleRequestBody({...card, detail: card.reason}));
    }
    if (card.kind === "ask") {
      return h("section", {class: "match-payload"}, card.raw ? h("p", {class: "match-raw", role: "note"}, SignItems.RAW_WORDS) : null, h("p", {class: "match-directory"}, revealed(card.directory)),
        card.warnings.length ? h("p", {class: "match-warnings"}, card.warnings.map((warning) => pill(warning, "bad"))) : null, card.merge ? matchPreviewLine(card.merge) : null);
    }
    if (card.kind === "commit" && card.handover) {
      return h("section", {class: "match-payload"}, handedOver(card));
    }
    if (card.kind !== "command") {
      return card.kind === "bind" ? bindPayload(card) : null;
    }
    return h("section", {class: "match-payload"},
      h("p", {class: "match-directory"}, revealed(card.directory)), SignItems.needText(card) ? h("p", {class: "match-need"}, needLine(card)) : null, card.running && !card.progress ? rowAwaited(card.ref) : null,
      reasonParts(restOfReason(card)), card.merge ? matchPreviewLine(card.merge) : null, scriptPicker(card));
  }

  /**
   * @param {Object} card a command card.
   * @returns {?HTMLElement} for an installed operator script row one dropdown per param whose schema lists its values
   * (307, ScriptPick.enums()), on the value the release signs; a pick redraws the card with the command it runs; null
   * for any other card.
   */
  function scriptPicker(card) {
    const enums = ScriptPick.enums(card);
    if (!enums.length) {
      return null;
    }
    const params = ScriptPick.picked(card);
    return h("p", {class: "match-picks"}, enums.map(([key, values]) => h("label", {class: "match-pick", "data-tip": `${key}: the value this run takes; Accept signs the command shown below`},
      h("span", {class: "match-pick-name"}, key),
      h("select", {class: "field match-pick-select", "aria-label": key, on: {change: (event) => {
        ScriptPick.pick(card, key, event.target.value);
        drawMatch(true);
      }}}, values.map((value) => h("option", {value, ...(value === params[key] ? {selected: true} : {})}, value))))));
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
    if (card.kind === "commit" && card.files == null && !card.diff_error && !card.undrawn) {
      return h("div", {class: "match-diff-state", "data-state": "loading", role: "status", title: "The runner has not sent this stage's diff yet"}, glassFace(), h("span", {}, "Loading the diff …"));
    }
    return h("div", {class: "match-diff-state", "data-state": "empty"}, icon("bi-file-earmark-minus"), h("p", {class: "muted"}, none));
  }

  /**
   * @param {Object} card an ask or command card of Match.
   * @returns {Array<HTMLElement>} the card's command whole and wrapped in a box labelled Command (232), on an ask card
   * but a raw one with the Allow like this wand in its top right corner, the variables the command sets behind env
   * listed above it, each name with its value (378), then the divider to the file list.
   */
  function commandBox(card) {
    const env = card.env || [];
    return [h("section", {class: "match-command-box", "aria-label": "Command"},
      h("div", {class: "match-command-head"}, h("span", {class: "match-command-label"}, "Command"), card.kind === "ask" && !card.raw ? allowWand(card) : null),
      env.length ? h("dl", {class: "match-env", "aria-label": "Variables"}, env.map((entry) => h("div", {class: "match-env-row"}, h("dt", {}, revealed(entry.name)), h("dd", {}, revealed(entry.value))))) : null,
      commandChip(signedCommand(card), "match-command approve")), h("hr", {class: "match-command-divider"})];
  }

  /**
   * @param {Object} card an ask or command card of Match.
   * @returns {string} the command its accept signs and runs: a script row's picked one (ScriptPick.command()), else its
   * own.
   */
  function signedCommand(card) {
    return card.kind === "command" ? ScriptPick.command(card) : card.command;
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
    const none = card.undrawn ? "No diff to show." : card.kind === "commit" ? (card.diff_error ? `No diff shipped with this stage. ${card.diff_error}` : "No diff shipped with this stage.") : previewed || (card.kind === "ask" ? "Its tool call changes no file." : "Its command names no file.");
    const own = files.filter((file) => !file.pr);
    const diffs = prDiffSections(card);
    const list = own.length ? h("ol", {class: "match-files", "aria-label": `Files: ${own.length}`}, own.map((file, index) => fileBlock(card, file, index))) : ["decision", "rule", "bind"].includes(card.kind) || diffs.length ? null : matchDiffState(card, none);
    const commanded = card.kind === "ask" || card.kind === "command";
    const command = commanded ? commandBox(card) : null;
    const code = command || files.length || diffs.length ? codeBox(card.id, "open", [command, list, ...diffs], commanded ? card.command : "", [], null) : list;
    const body = h("div", {class: "match-body data-scroll"}, fullSize() ? matchLead(card) : matchLead(card).slice(1), card.blocked ? h("p", {class: "match-blocked"}, icon("bi-hourglass-split"), revealed(card.blocked)) : null, waitClock(card), liveChecksOf(card), reviewSlot(card), matchPayload(card), code);
    strayNotes(card, body);
    body.addEventListener("scroll", () => openOnScroll(body, ".match-file"), {passive: true});
    const stamp = greyStamp(card);
    const needs = stamp === "needs_you" ? needsOf(card.ref) : null;
    const article = h("article", {class: "card match-card front", "data-card": card.id, "data-kind": card.kind, "data-risk": MatchRisk.riskOf(card) || null, "data-stale": String(Boolean(card.stale)), ...(card.blocked ? {"data-blocked": "", title: card.blocked} : {}), "aria-label": `${card.kind} card of ${card.agent || "an agent"}`},
      matchHead(card), body, needs ? needsStamp(needs, "match-stamp") : stamp === "terminal" ? cliStamp(card) : card.progress && stamp ? progressStamp(card, stamp) : stamp ? h("span", {class: "match-stamp", "data-stamp": stamp, ...(lapsedCard(card) ? {title: expiredWords(card), on: {mouseenter: (event) => {
        event.currentTarget.title = expiredWords(card);
      }}} : {"aria-hidden": "true"})}, MATCH_STAMPS[stamp], cliNote(card, stamp)) : null);
    paint(article, card.id);
    if (MatchRisk.riskOf(card) === "sudo") {
      MatchRisk.watchWords(article);
    }
    markable(article, ".match-file tr[data-line]", (row) => openDraft(card, row.closest(".match-file").dataset.path, Number(row.dataset.line), null));
    window.setTimeout(() => openOnScroll(body, ".match-file"), 0);
    return article;
  }

  /**
   * @param {object} card a match card.
   * @param {string} [kind] one of LineKinds.NAMES: only its marks; every mark without.
   * @returns {string} those marks of the card as one line "path:line: comment" each, "path: comment" for a comment on a
   * whole file, in the order they were set.
   */
  function feedbackOf(card, kind) {
    return (kind ? LineKinds.ofKind(marksOf(card), kind) : marksOf(card)).map(markLine).join("\n");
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
    if (!front || front.classList.contains("match-release-card") || calm.matches) {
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
  function decide(card, verdict, feedback, label, noted = false) {
    const filed = verdict === "accept" && focusedOn(card);
    flyOff(verdict, () => {
      logStep(card.id);
      refusedIds.delete(card.ref);
      matchView.decisions.set(card.id, {verdict, feedback, label, hash: card.hash, card, risk: false, noted});
      matchView.follow = filed ? card.id : "";
      drawMatch(true);
    });
  }

  /**
   * @param {object|undefined} next the card drawMatch() shows in front, undefined for the release card or none.
   * @param {object} dom the Match screen the draw paints.
   * Once a card other than the one accepted in file mode (matchView.follow) is in front, the mark ends: that card
   * opens in file mode at its first file (246), a card without files stays in card mode; a draw skipped while the deck
   * is off the page ends the mark too (drawMatch()).
   */
  function followFile(next, dom) {
    if (!matchView.follow || (next && next.id === matchView.follow)) {
      return;
    }
    matchView.follow = "";
    if (next && (next.files || []).length) {
      focusStart(next, dom);
    }
  }

  /**
   * @param {object} card an expired card or a failed row (droppable()): it leaves the deck at once with the vanish() fade, without a
   * feedback sheet or a radio message, and the next release dismisses it in the hub for every browser; Backspace puts it back.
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
    const refused = Boolean(card.blocked) && !(verdict === "Reject" && (lapsedCard(card) || card.declinable || droppable(card))) && !(verdict === "Accept" && acceptsRunning(card));
    if (refused) {
      toast(`${verdict}: not possible now`, [card.blocked], false, handOwners(`${verdict}: not possible now`, [[card.agent || "", card.blocked]]));
    }
    return refused;
  }

  /**
   * @param {Object} card a commit Match card with files.
   * @returns {Promise<boolean>} whether the operator's duties before its Grant are done; otherwise it leads to the next
   * one instead of a notice: the first file never opened (unopenedOf()) opens in place or as its focus page; masked
   * blocks never revealed (unrevealedOf()) are revealed from the card's own review (revealTarget()) under one passkey,
   * not from the inbox of the state, which can lag behind the Match deck, and the card redraws with their clear text
   * where the operator stands (246, decision 6), each revealed file unseen until its clear text was drawn
   * (matchSeenView()).
   */
  async function dutiesDone(card) {
    const key = matchOpenKey(card);
    const closed = unopenedOf(key, card.files, card.whole, diffView.opened);
    if (closed.length) {
      if (!openFile(key, closed[0])) {
        openFocus(card, card.files.findIndex((file) => file.path === closed[0]));
      }
      return false;
    }
    const masked = unrevealedOf(key, card.files, revealedKeys()).map((found) => found.path);
    if (!masked.length) {
      return true;
    }
    await revealFiles(revealTarget(card), masked);
    drawMatch(true);
    return false;
  }

  /**
   * @param {object} card the front card.
   * @returns {Function} what a completed 1 s hold on its Accept runs (392 decision 7): it arms the card, which the
   * accept then spends.
   */
  const heldAccept = (card) => () => {
    MatchRisk.arm(card.id);
    acceptCard(card);
  };

  /**
   * @param {HTMLElement} button the Accept button of the front card.
   * @param {object} card that card.
   * @returns {HTMLElement} the button, a hold button on a sudo card.
   */
  function sudoHold(button, card) {
    if (MatchRisk.riskOf(card) === "sudo") {
      MatchRisk.holdable(button, heldAccept(card));
    }
    return button;
  }

  /**
   * @param {boolean} repeat whether the keydown repeats a held key.
   * @returns {boolean} whether the accept key was taken as the hold of a sudo front card in the deck: a fresh press
   * starts the hold on its Accept button, which its fill ring shows, a repeat only keeps it; the key's release ends
   * it (MatchRisk). False for every other card, which accepts on a normal press.
   */
  function sudoKey(repeat) {
    const card = matchView.front;
    const button = matchView.dom ? matchView.dom.stack.querySelector(".match-actions .match-accept") : null;
    if (matchView.release || !card || card.github || MatchRisk.riskOf(card) !== "sudo" || lapsedCard(card) || !button || button.disabled) {
      return false;
    }
    if (!repeat) {
      MatchRisk.begin(button, heldAccept(card));
    }
    return true;
  }

  async function acceptCard(card) {
    if (MatchRisk.riskOf(card) === "sudo" && !MatchRisk.consume(card.id)) {
      toast("Accept: hold it", ["This card runs sudo as root: hold Accept, or its key, for 1 s."], false);
      return;
    }
    if ((card.kind === "bind" && boundHere(card, "accept")) || refusedHere(card, "Accept")) {
      return;
    }
    const gate = acceptGate(card);
    if (gate.disabled) {
      toast(`${gate.label}: not possible now`, gate.lines || (gate.why ? [gate.why] : LineKinds.blockers(marksOf(card)).map(markLine)), false);
      return;
    }
    if (card.stale) {
      toast("Accept: refused", [`The card is stale: ${card.stale_reason}. Add it again to decide it.`], false);
      return;
    }
    const unseen = unseenOf(card);
    if (unseen.length) {
      leadToUnseen(card, unseen);
      return;
    }
    if (Array.isArray(card.files) && card.files.length && SignItems.bindsDiff(card) && !(await dutiesDone(card))) {
      return;
    }
    if (card.kind === "rule") {
      const item = state.inbox.find((entry) => keyOf(entry) === card.id);
      if (item) {
        await acceptRule(item).then(fetchMatch);
      } else {
        toast("Accept: the rule request is gone", [], false);
      }
      return;
    }
    if (needsPick(card)) {
      if (otherBlock(card)) {
        toast(otherBlock(card), [], false);
      } else if (!card.multi) {
        toast("Accept: pick one of its options", ["The decision recommends none, so the card waits for your pick."], false);
      }
      return;
    }
    decide(card, "accept", "", acceptLabel(card));
  }

  /**
   * @param {object} card the card to reject.
   * @param {string} [written] what the feedback field starts with when the card holds no earlier reject: its file
   * comments, on the summary page of focus mode also a "path: flagged" line per flagged file without one.
   */
  function rejectCard(card, written = feedbackOf(card)) {
    if ((card.kind === "bind" && boundHere(card, "reject")) || refusedHere(card, "Reject")) {
      return;
    }
    if (droppable(card)) {
      dropCard(card);
      return;
    }
    if (pickOnly(card) && !lapsedCard(card) && !card.declinable) {
      toast("Reject: not possible", ["A choice is answered with one of its options."], false);
      return;
    }
    const kept = decisionOf(card);
    const pair = card.kind === "decision" && !lapsedCard(card) && !card.declinable ? Answers.pair(card) : null;
    const turnDown = card.declinable ? "Decline" : "Reject";
    rejectSheet(card, {
      title: turnDown, subject: [(MATCH_KINDS[card.kind] || [card.kind])[0], card.title], word: turnDown, label: "Feedback", limit: FEEDBACK_LIMIT, field: "", confirm: "", server: state.reasons,
      prefill: (kept && kept.verdict === "reject" ? kept.feedback : written).slice(0, FEEDBACK_LIMIT),
      note: `${calledNow(card.agent) || "The agent"} gets this text by radio call at the release; nothing is sent before.`,
      bare: card.declinable ? "The release still calls the agent: its approval expired, without feedback." : "The card is rejected without a comment at the release.",
      reject: (comment, mode) => {
        const text = comment === null ? "" : comment;
        decide(card, "reject", text, pair ? Answers.declined(pair.no, text, OTHER_LIMIT) : "", mode === "note");
        return true;
      },
    });
  }

  function laterCard(card) {
    if (card.blocked_kind === "needs_you") {
      matchView.needSkipped.add(card.id);
    }
    flyOff("later", () => {
      logStep(card.id);
      toBack(card.id);
      drawMatch(true);
    });
  }

  /**
   * @param {string[]} ids the shown deck in order (matchView.ring.ids): card ids and RELEASE, the front card first.
   * @param {Set<string>} idle the ids among them that need no action.
   * @returns {string|null} the card W brings back to the front: the last one of the front card's group, as Later sends
   * a card to the back of its group (deckOrder()); null while that group holds the front card alone.
   */
  function cardBefore(ids, idle) {
    const group = ids.filter((id) => idle.has(id) === idle.has(ids[0]));
    return group.length > 1 ? group[group.length - 1] : null;
  }

  /**
   * @returns {boolean} whether W stepped back to the card before (cardBefore()): it comes to the front again without a
   * step in the undo history and without touching a decision; a needs-you card loses its skip, so it stays in front.
   */
  function earlierCard() {
    const id = cardBefore(matchView.ring.ids, matchView.ring.idle);
    if (id === null || matchView.flying) {
      return false;
    }
    matchView.needSkipped.delete(id);
    toFront(id);
    drawMatch(true);
    return true;
  }

  /**
   * @param {object} card the front card.
   * @returns {boolean} whether S in card mode turned it to the back (toBack(), 246 decision 2) without a decision, a
   * Later stamp, an undo step or a needs-you skip; false while its group holds it alone (cardBefore()) or a card flies.
   */
  function turnBack(card) {
    if (matchView.flying || cardBefore(matchView.ring.ids, matchView.ring.idle) === null) {
      return false;
    }
    toBack(card.id);
    drawMatch(true);
    return true;
  }

  const focusedOn = (card) => Boolean(matchView.focus) && Boolean(card) && matchView.focus.key === cardKey(card);

  /**
   * @param {object} card a Match card.
   * @returns {Map<string, string>} its file verdicts by path, fine or flag, kept across focus mode until the release;
   * change them through judgeFiles() only, so the hub keeps them.
   */
  function judgedOf(card) {
    const key = cardKey(card);
    if (!matchView.judged.has(key)) {
      matchView.judged.set(key, new Map());
    }
    return matchView.judged.get(key);
  }

  /**
   * @param {object} card a Match card.
   * @param {string[]} paths files of it that take verdict.
   * @param {string} verdict fine or flag, "" taking their verdict back.
   * Sets the verdicts in judgedOf() and in the hub's marks of the card (markVerdicts()).
   */
  function judgeFiles(card, paths, verdict) {
    const verdicts = judgedOf(card);
    paths.forEach((path) => (verdict ? verdicts.set(path, verdict) : verdicts.delete(path)));
    markVerdicts(card, paths, verdict);
  }

  /**
   * @param {object} card a card about to show in file mode.
   * @param {object} dom the Match screen it shows on.
   * Opens focus mode on its first page, ending one still open (focusEnd()), and binds the stream's scroll spy
   * (focusSpy()) and its hand stamps (handScrolled()) once to the stack, for as long as this focus lasts
   * (matchView.focusWatch): a redraw binds none.
   */
  function focusStart(card, dom) {
    focusEnd();
    matchView.focusWatch = new AbortController();
    const bound = {passive: true, capture: true, signal: matchView.focusWatch.signal};
    ["wheel", "touchmove", "pointerdown"].forEach((type) => dom.stack.addEventListener(type, handScrolled, bound));
    dom.stack.addEventListener("scroll", focusSpy, bound);
    matchView.focus = {key: cardKey(card), page: 0, steps: [], dom, placed: null};
  }

  function focusEnd() {
    if (matchView.focusWatch) {
      matchView.focusWatch.abort();
    }
    Object.assign(matchView, {focus: null, focusWatch: null});
  }

  /**
   * @param {object} card the front card.
   * @param {number} page the page to open, the index of one of its files.
   * @returns {boolean} whether focus mode opened on the Match screen shown now; a card without files has no pages, and
   * a card that is not the front card (one on the release card) opens none.
   */
  function openFocus(card, page) {
    const files = card.files || [];
    if (!files.length || !matchView.front || cardKey(matchView.front) !== cardKey(card)) {
      return false;
    }
    focusStart(card, matchView.dom);
    focusGo(card, Math.min(Math.max(page, 0), files.length - 1));
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @param {number} page the page to jump to, a file or the summary after the last one: the stream redraws with that
   * file's head under the dot row. The file counts as opened only once that draw has put it on screen (focusSeen()) or
   * a verdict judged it there (judgeFile()).
   */
  function focusGo(card, page) {
    matchView.focus.page = page;
    drawMatch(true);
  }

  const HAND_SCROLL_MS = 1000;

  /**
   * @param {Event} [event] a wheel, touch or pointer event in the stack; none for ↑ or ↓.
   * Stamps a scroll the operator started (wheel, touch, a pointer on the stream, ↑ or ↓): only a scroll within
   * HAND_SCROLL_MS of one moves the page marker (focusSpy()). A Ctrl+wheel zooms and stamps nothing, nor does an event
   * outside the stream or on its dot row, whose click is a jump (focusScroll()). A scroll the page made itself while a held D outran the redraw turned the page to the summary
   * after a few files, and the rest of the held D stopped there.
   */
  function handScrolled(event) {
    if (!event || (!event.ctrlKey && event.target instanceof Element && event.target.closest(".match-focus-body") && !event.target.closest(".match-dots"))) {
      matchView.handAt = performance.now();
    }
  }

  /**
   * @param {Event} event a scroll in the stack, bound once per focus (focusStart()).
   * Moves the page marker to the file whose head passed the line under the dot row (focusMark()) and counts it seen
   * (focusSeen()), without a redraw and without setting the scroll; only a scroll of the focused stream within
   * HAND_SCROLL_MS of a hand stamp moves it, never the frame's own scroll (focus.placed) nor one while a key's page turn
   * waits for its draw (focusGoSoon()).
   */
  function focusSpy(event) {
    const body = event.target;
    const focus = matchView.focus;
    const card = matchView.front;
    if (!focus || !focusedOn(card) || !(body instanceof Element) || !body.matches(".match-focus-body") || matchView.focusDraw || focus.placed === null
      || Math.abs(body.scrollTop - focus.placed) < 1 || performance.now() - matchView.handAt > HAND_SCROLL_MS) {
      return;
    }
    const top = body.getBoundingClientRect().top + body.querySelector(".match-dots").offsetHeight + FOCUS_TOP;
    const heads = [...body.querySelectorAll(".match-focus-stream > [data-page]")].filter((node) => node.getBoundingClientRect().top <= top);
    const page = heads.length ? Number(heads.at(-1).dataset.page) : 0;
    if (page !== focus.page) {
      focus.page = page;
      focusMark(card, body.closest(".match-card"));
      if (document.visibilityState === "visible") {
        focusSeen(card);
      }
    }
  }

  /**
   * @param {object} card the focused card, its page just moved by hand (focusSpy()).
   * @param {HTMLElement} article its card element: its data-page, the current dot, the "n/N path" words and the bar
   * under it (focusBar()) follow the page; nothing else redraws.
   */
  function focusMark(card, article) {
    const files = card.files || [];
    const page = matchView.focus.page;
    article.dataset.page = String(page);
    if (page < files.length) {
      delete article.dataset.summary;
    } else {
      article.dataset.summary = "true";
    }
    article.querySelectorAll(".match-dot-row .match-dot").forEach((dot, index) => (index === page ? dot.setAttribute("aria-current", "page") : dot.removeAttribute("aria-current")));
    article.querySelector(".match-page-words").replaceChildren(...pageWords(files, page));
    const bar = matchView.dom.stack.querySelector(":scope > .match-actions");
    if (bar) {
      bar.replaceWith(focusBar(card, matchView.ring.ids.length < 2));
    }
  }

  const focusHere = () => Boolean(matchView.focus) && matchView.focus.dom === matchView.dom && matchShown();

  /**
   * @returns {boolean} whether focus mode was open on the Match screen shown now: it closes back to the whole card,
   * every verdict and comment kept; focus mode left behind on another screen ends without a word, so Esc goes on to the
   * next layer.
   */
  function matchFocusQuit() {
    if (!focusHere()) {
      focusEnd();
      return false;
    }
    focusEnd();
    drawMatch(true);
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @param {string} verdict fine or flag, for the file of the open page.
   * @returns {boolean} whether a file took it: fine, and flag on a file that already holds a comment, go on to the next
   * page; flag on a file without one stays and opens the comment field on the whole file; either counts the file seen
   * on its own page (focusSeen()), since the next key can come before the frame of its draw; the summary page takes
   * none.
   */
  function judgeFile(card, verdict) {
    const focus = matchView.focus;
    const file = (card.files || [])[focus.page];
    if (!file) {
      return false;
    }
    focusSeen(card);
    focus.steps.push({path: file.path, before: judgedOf(card).get(file.path) || "", page: focus.page});
    judgeFiles(card, [file.path], verdict);
    if (verdict === "flag" && !marksOf(card).some((mark) => mark.path === file.path)) {
      openDraft(card, file.path, 0, null);
    } else {
      focusGoSoon(card, focus.page + 1);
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
    judgeFiles(card, [step.path], step.before);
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
      focusGo(card, page);
    }
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @returns {boolean} always true: from a file page the summary page opens and remembers the file left; from the
   * summary the page of that file opens again, the last file when none was left.
   */
  function overviewJump(card) {
    const focus = matchView.focus;
    const last = (card.files || []).length - 1;
    if (focus.page <= last) {
      focus.left = focus.page;
      focusGo(card, last + 1);
      return true;
    }
    focusGo(card, Math.min(Math.max(focus.left === undefined ? last : focus.left, 0), last));
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @param {string} verdict fine for every file, "" for none.
   * @returns {boolean} always true: every file of the card gets that verdict, "" removing it, each change a step
   * Backspace takes back; the page stays. Only the file of an open page counts seen (focusSeen()), so a file never
   * opened keeps Accept disabled.
   */
  function judgeAll(card, verdict) {
    const focus = matchView.focus;
    const verdicts = judgedOf(card);
    if (focus.page < (card.files || []).length) {
      focusSeen(card);
    }
    const changed = (card.files || []).map((file) => file.path).filter((path) => (verdicts.get(path) || "") !== verdict);
    changed.forEach((path) => focus.steps.push({path, before: verdicts.get(path) || "", page: focus.page}));
    judgeFiles(card, changed, verdict);
    focus.released = null;
    drawMatch(true);
    return true;
  }

  /**
   * @param {string|undefined} move a MATCH_FOCUS_KEYS.pages move, undefined for a key focus mode leaves alone.
   * @param {object} card the focused card.
   * @param {HTMLElement} article its card element.
   * @returns {boolean} whether the move acted: D and A judge the file of the page, X judges every file fine and
   * Shift+X none, C and comma jump between the file page and the summary (overviewJump()), PageDown and the arrows
   * turn pages, Backspace takes back the last verdict, ↑ and ↓ scroll, W and S go to the file before or after in the
   * stream, S after the last file to the summary, never to another card; any other Match key, the card's own Shift+D
   * and Tab included, does nothing.
   */
  function focusMoveKey(move, card, article) {
    if (move === "overview") {
      return overviewJump(card);
    }
    if (move === "selectAll" || move === "selectNone") {
      return judgeAll(card, move === "selectAll" ? "fine" : "");
    }
    if (move === "cardBefore" || move === "cardAfter") {
      return turnPage(card, move === "cardAfter" ? 1 : -1);
    }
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
    return Boolean(matchView.front) && !matchView.release && !controlFocused() && openFocus(matchView.front, 0);
  }

  const controlFocused = () => document.activeElement instanceof Element && document.activeElement !== document.body && Boolean(document.activeElement.closest(FOCUS_BUSY));

  /**
   * @returns {boolean} whether E switched the mode: file mode on the front card closes back to card mode with every
   * verdict kept (matchFocusQuit()), card mode opens file mode at its first file; the release card and a card without
   * files stay in card mode.
   */
  function focusToggle() {
    if (matchView.focus && focusedOn(matchView.front)) {
      return matchFocusQuit();
    }
    return Boolean(matchView.front) && !matchView.release && openFocus(matchView.front, 0);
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
    return {rows, lines, verdict: flagged ? "reject" : "accept", words: flagged ? `Reject with ${fileComments(lines.length)}` : "Accept"};
  }

  /**
   * @param {object} card a Match card.
   * @returns {boolean} whether focus mode shows its summary page, the page after its last file, with the deck's own
   * decision; a GitHub card keeps its summary's signed review.
   */
  function onSummary(card) {
    return focusedOn(card) && !card.github && matchView.focus.page >= (card.files || []).length;
  }

  /**
   * @param {object} card the focused card on its summary page: rejected as the deck's ✕ does, the feedback field
   * opened with the summary's lines.
   */
  function focusReject(card) {
    rejectCard(card, focusSummary(card.files || [], judgedOf(card), marksOf(card)).lines.join("\n"));
  }

  /**
   * @param {object} card the focused card on its summary page.
   * @returns {object} what the deck's three buttons, keys and swipes run there: accept as Accept on the card, reject
   * through focusReject(), later on to the next card; accept is missing while the card lapsed.
   */
  function summaryActs(card) {
    return {accept: lapsedCard(card) ? null : () => acceptCard(card), reject: () => focusReject(card), later: () => laterCard(card)};
  }

  /**
   * @param {string|undefined} move accept, reject, later, fine, release or unrelease, as matchKey() reads the key on the
   * summary page.
   * @param {object} card the focused card.
   * @param {boolean} repeat whether the keydown repeats a held key.
   * @returns {boolean} whether the summary page took the move (246): Space accepts on a fresh press only, A rejects, Q
   * and PageDown skip to the next card, D (held too) stops there and leaves the card undecided, Tab and Shift+Tab go to
   * summaryStep(); on a file page every key stays with focusMoveKey(). A sudo card takes both accept keys as the hold
   * of sudoKey().
   */
  function summaryKey(move, card, repeat) {
    if (!onSummary(card) || !["accept", "reject", "later", "fine", "release", "unrelease"].includes(move)) {
      return false;
    }
    if ((move === "accept" || (move === "release" && matchView.focus.released)) && sudoKey(repeat)) {
      return true;
    }
    if (move === "release" || move === "unrelease") {
      return summaryStep(move, card, repeat);
    }
    const run = move === "fine" || (move === "accept" && repeat) ? null : summaryActs(card)[move];
    if (run) {
      run();
    }
    return true;
  }

  /**
   * @param {string} move release (Tab) or unrelease (Shift+Tab).
   * @param {object} card the focused card on its summary page.
   * @param {boolean} repeat whether the keydown repeats a held key.
   * @returns {boolean} always true: the first Tab releases the read files, every file went over (wentOver()) and not
   * judged yet counting fine in the hub's marks too (judgeFiles()), and marks Accept ready (focus.released,
   * syncAccept()) until Shift+Tab, a page change keeping both; the second, on a fresh press, accepts as Space does;
   * Shift+Tab takes the first back, its fine verdicts included.
   */
  function summaryStep(move, card, repeat) {
    const focus = matchView.focus;
    const verdicts = judgedOf(card);
    if (move === "release" && focus.released) {
      const run = repeat ? null : summaryActs(card).accept;
      if (run) {
        run();
      }
      return true;
    }
    if (move === "unrelease") {
      judgeFiles(card, focus.released || [], "");
      focus.released = null;
    } else {
      focus.released = wentOver(card).filter((path) => !verdicts.get(path));
      judgeFiles(card, focus.released, "fine");
    }
    drawMatch(true);
    return true;
  }

  /**
   * @param {object} card a Match card.
   * @returns {string[]} the paths of its files the operator went over: every hunk seen (MatchSeen.stateOf() of
   * fileHunks()) in this window; what the hub's marks brought back does not count.
   */
  const wentOver = (card) => (card.files || []).filter((file) => MatchSeen.stateOf(fileHunks(card, file) || [], matchView.seenHunks) === MatchSeen.SEEN).map((file) => file.path);

  /**
   * @param {object} card the focused front card, CLI-only (blocked_kind terminal).
   * @returns {boolean} always true: D in its detail view counts the open file seen (focusSeen()), judges every file
   * the operator went over and has not judged yet fine (wentOver()) and parks the card behind the deck (parkedLast())
   * with its run-in-terminal stamp until its row ran; nothing is accepted and nothing runs. The next card opens in
   * file mode, as after an accept there.
   */
  function parkCard(card) {
    if (matchView.focus.page < (card.files || []).length) {
      focusSeen(card);
    }
    judgeFiles(card, wentOver(card).filter((path) => !judgedOf(card).get(path)), "fine");
    matchView.parked.add(card.id);
    matchView.follow = card.id;
    laterCard(card);
    return true;
  }

  /**
   * @param {object} card the focused card.
   * @returns {object} its swipes for draggable(): on a file page right judges the file fine and left flags it, on the
   * summary page they and up act as the deck's swipes through summaryActs().
   */
  function focusSwipes(card) {
    const filed = () => Boolean(matchView.focus) && matchView.focus.page < (card.files || []).length;
    const summed = (move) => (onSummary(card) ? summaryActs(card)[move] : null);
    return {
      get accept() {
        return filed() ? () => judgeFile(card, "fine") : summed("accept");
      },
      get reject() {
        return filed() ? () => judgeFile(card, "flag") : summed("reject");
      },
      get later() {
        return summed("later");
      },
    };
  }

  /**
   * @param {object} card the front card.
   * @returns {HTMLElement} the symbol of the mode its head shows (246): file mode while focus mode shows it, else card
   * mode, its tooltip naming the mode, what W and S walk and the switch key.
   */
  function modeChip(card) {
    const filed = focusedOn(card);
    const words = filed ? "File mode: W and S walk the files, D fine, A flag; back to card mode" : "Card mode: W and S walk the cards; on to file mode";
    return h("span", {class: "pill match-mode", "data-tone": "neutral", "aria-label": filed ? "File mode" : "Card mode", "data-tip": Shortcuts.hint("match-mode", words)}, icon(filed ? "bi-file-earmark-text" : "bi-stack"));
  }

  function focusHead(card) {
    const metrics = card.metrics || [];
    const score = metrics.length ? h("span", {class: "match-focus-score"}, metrics.map((metric) => h("span", {class: "match-metric", "data-metric": metric.id, title: revealed(`${metric.label}: ${metric.value}`)}, h("span", {"aria-hidden": "true"}, metric.emoji), revealed(metric.value))))
      : card.score ? h("span", {class: "pill", "data-tone": "neutral"}, revealed(card.score)) : null;
    const who = cardAgent(card, (name) => agentLink(name, false, "match-name", {px: AvatarBadge.CHIP}));
    if (card.running) {
      workingFace(who);
    }
    return h("header", {class: "match-head match-focus-head"}, who, modeChip(card),
      card.branch ? placeChip("branch", "bi-git", "Branch", card.branch, card.branch) : null, score, card.github ? null : prChips(card), h("span", {class: "spacer"}), matchTools(null),
      iconBtn("bi-x-lg", "Back to the card", "btn small ghost match-focus-close", () => matchFocusQuit(), Shortcuts.hint("focus-close", "Back to the whole card, every verdict kept")));
  }

  /**
   * @param {object} card the focused card.
   * @param {Array<object>} files its files.
   * @param {number} page the open page, files.length for the summary.
   * @returns {HTMLElement} the dot strip, the ⤢ back to the card view left of it, one dot per file in its verdict's
   * colour, red for a script whose pin does not hold (377), and one for the summary, a click on a dot opening its page, and "4/7 path" of the open page.
   */
  function focusDots(card, files, page) {
    const verdicts = judgedOf(card);
    const dot = (index, words, verdict, file) => h("li", {}, h("button", {type: "button", class: "match-dot", "data-verdict": verdict, "data-pin": (file && file.pin) || null, "data-path": fileHunks(card, file) ? file.path : null, "data-hunks": fileHunks(card, file) ? JSON.stringify(fileHunks(card, file)) : null,
      "aria-current": index === page ? "page" : null, ...named(words), on: {click: () => turnPage(card, index - matchView.focus.page)}}));
    const dots = files.map((file, index) => {
      const verdict = verdicts.get(file.path) || "";
      return dot(index, `${index + 1}/${files.length} ${revealed(file.path)}: ${FOCUS_VERDICTS[verdict][0]}${file.pin ? `, ${ScriptPages.note(file)}` : ""}`, verdict || "open", file);
    });
    const back = iconBtn("bi-arrows-angle-expand", "Card view", "btn small ghost match-card-view", () => matchFocusQuit(), Shortcuts.hint("focus-close", "Card view"));
    return h("nav", {class: "match-dots", "aria-label": "Pages"}, h("div", {class: "match-dot-line"}, back, h("ol", {class: "match-dot-row"}, dots, dot(files.length, "Summary", "summary"))), h("p", {class: "match-page-words"}, pageWords(files, page)));
  }

  /**
   * @param {Array<object>} files the focused card's files.
   * @param {number} page the open page, files.length for the summary.
   * @returns {Array<Node|string>} the words over the stream: "4/7 path" of a file page, "Summary of 7 files" there.
   */
  const pageWords = (files, page) => (page < files.length ? [h("strong", {}, `${page + 1}/${files.length}`), " ", h("code", {class: "path"}, revealed(files[page].path))] : [h("strong", {}, "Summary"), " ", h("span", {class: "muted"}, `of ${files.length} files`)]);

  /**
   * @param {object} card the focused card.
   * @param {object} file one of its files.
   * @param {number} index its page.
   * @returns {HTMLElement} the file open in the stream with its head, comments and Diff | File, its head not closing
   * it; a click on the head goes to its page, which counts it opened once drawn (focusSeen()).
   */
  function focusPage(card, file, index) {
    const block = fileDetails(card, file, true);
    block.dataset.page = String(index);
    openedMarks(block);
    block.querySelector("summary").addEventListener("click", (event) => {
      if (!(event.target instanceof Element && event.target.closest("a, button"))) {
        event.preventDefault();
        if (matchView.focus.page !== index) {
          focusGo(card, index);
        }
      }
    });
    return block;
  }

  /**
   * @param {object} card the focused card, just put in the page.
   * @param {HTMLElement} body its scrolling stream.
   * @param {boolean} kept whether body took the scroll position of the same card on the same page before the redraw.
   * In the next frame scrolls the head of the page's file, or the summary, as far up as the stream goes unless kept,
   * notes where the stream then stands (focus.placed, which focusSpy() never takes for a hand scroll) and, while the
   * page is visible, counts that file seen (focusSeen()); a frame that never comes, or comes after a redraw, counts
   * nothing. Each of FOCUS_SETTLE_FRAMES later frames places the head again, as a file above can take its height some
   * frames late, until a hand scroll or a newer placement. It binds no listener: focusStart() bound the one spy of this focus.
   */
  function focusScroll(card, body, kept) {
    const target = kept ? null : body.querySelector(`.match-focus-stream > [data-page="${matchView.focus.page}"]`);
    const placing = {};
    Object.assign(matchView.focus, {placed: null, placing});
    const place = (left) => window.requestAnimationFrame(() => {
      const focus = matchView.focus;
      if (!body.isConnected || !focusedOn(card) || focus.placing !== placing || (focus.placed !== null && Math.abs(body.scrollTop - focus.placed) >= 1)) {
        return;
      }
      if (target) {
        body.scrollTop += target.getBoundingClientRect().top - body.getBoundingClientRect().top - body.querySelector(".match-dots").offsetHeight;
      }
      const first = focus.placed === null;
      focus.placed = body.scrollTop;
      if (first && document.visibilityState === "visible") {
        focusSeen(card);
      }
      if (left > 0) {
        place(left - 1);
      }
    });
    place(FOCUS_SETTLE_FRAMES);
  }

  /**
   * @param {HTMLElement} article a focused card still in the page, before a redraw of the same page replaces it.
   * @returns {Map<string, number>} the height each page of its stream takes now, by data-page.
   */
  function streamSizes(article) {
    return new Map([...article.querySelectorAll(".match-focus-stream > [data-page]")].map((node) => [node.dataset.page, node.getBoundingClientRect().height]));
  }

  /**
   * @param {Map<string, number>} sizes streamSizes() of the card the redraw replaced.
   * @param {HTMLElement} article its redraw, just put in the page; each file gets its twin's height as intrinsic size.
   */
  function streamSized(sizes, article) {
    article.querySelectorAll(".match-focus-stream > .match-file[data-page]").forEach((node) => {
      if (sizes.has(node.dataset.page)) {
        node.style.containIntrinsicSize = `auto ${sizes.get(node.dataset.page)}px`;
      }
    });
  }

  function focusSummaryPage(card, files) {
    if (card.github) {
      return githubFocusSummary(card, files);
    }
    const summary = focusSummary(files, judgedOf(card), marksOf(card));
    const rows = summary.rows.map((row) => h("li", {class: "match-focus-row", "data-verdict": row.verdict || "open", "data-path": row.path},
      h("div", {class: "row"}, pill(FOCUS_VERDICTS[row.verdict][0], FOCUS_VERDICTS[row.verdict][1]), h("code", {class: "path"}, revealed(row.path))),
      row.comments.length ? h("ul", {class: "match-focus-comments"}, row.comments.map((mark) => h("li", {}, revealed(markLine(mark))))) : null));
    const hint = summary.verdict === "reject" ? `A file is flagged: Cancel opens the reject with ${fileComments(summary.lines.length)}; Accept takes the card, its comments as notes.` : "No file is flagged: Accept takes the card at the release, its comments go along as notes.";
    const sweep = (cls, iconName, word, id, hint, verdict) => h("button", {type: "button", class: `btn small ghost ${cls}`, ...named(word, Shortcuts.hint(id, hint)), on: {click: () => judgeAll(card, verdict)}}, icon(iconName), h("span", {}, word));
    const sweeps = h("div", {class: "match-focus-sweeps", role: "group", "aria-label": "Every file"},
      sweep("match-focus-all-fine", "bi-check2-all", "All fine", "focus-select-all", "All fine: every file gets the fine verdict", "fine"),
      sweep("match-focus-none", "bi-x-circle", "None", "focus-select-none", "None: every file loses its verdict", ""));
    return h("section", {class: "match-focus-summary", "aria-label": "Summary", "data-verdict": summary.verdict}, h("h3", {}, "Summary"), sweeps, h("ol", {class: "match-focus-rows"}, rows),
      SignItems.needText(card) ? h("p", {class: "match-need"}, needLine(card)) : null, h("p", {class: "muted match-focus-hint"}, hint), lapsedCard(card) ? null : h("p", {class: "match-space-hint"}, h("kbd", {}, Shortcuts.shown("focus-accept")), " accepts"),
      lapsedCard(card) ? null : h("p", {class: "match-tab-hint"}, h("kbd", {}, Shortcuts.shown("focus-release")), " releases the read files, again accepts"));
  }

  /**
   * @param {object} card the focused card on its summary page.
   * @param {boolean} alone whether no other card waits, Skip then greyed as the deck's Later is.
   * @returns {HTMLElement} the deck's row in its usual places: ✕ Cancel left, ↑ Skip centre, ✓ Accept right, each
   * running summaryActs() and naming the deck's key.
   */
  function focusDeck(card, alone) {
    const acts = summaryActs(card);
    const lines = focusSummary(card.files || [], judgedOf(card), marksOf(card)).lines.length;
    const refused = Boolean(card.blocked) && !lapsedCard(card) && !card.declinable && !droppable(card);
    const cancelHint = refused ? `Cancel: not possible now. ${card.blocked}` : lines ? `Cancel: reject the card, its feedback opens with ${fileComments(lines)} (swipe left)` : "Cancel: reject the card with feedback (swipe left)";
    const cancel = matchAct("match-reject", "bi-x-lg", "Cancel", revealed(cancelHint), refused, acts.reject, "match-reject");
    const skip = matchAct("match-later", "bi-arrow-up", "Skip", "Skip: on to the next card, this one to the back (swipe up)", alone, acts.later, "match-later");
    const accept = sudoHold(matchAct("match-accept", "bi-check-lg", "Accept", "", true, () => acceptCard(card), "match-accept"), card);
    syncAccept(accept, card);
    return h("div", {class: "match-actions match-focus-deck", role: "toolbar", "aria-label": "Card actions"}, cancel, skip, accept);
  }

  /**
   * @param {object} card the focused front card.
   * @returns {HTMLElement} the card at full width: a one-line head, the dot strip and one stream of every file open,
   * the summary after the last one, scrolled to the open page.
   */
  function focusCard(card) {
    const files = card.files || [];
    const page = matchView.focus.page;
    const summary = focusSummaryPage(card, files);
    summary.dataset.page = String(files.length);
    const body = h("div", {class: "match-body match-focus-body data-scroll"}, focusDots(card, files, page),
      h("div", {class: "match-files match-focus-page match-focus-stream"}, files.map((file, index) => focusPage(card, file, index)), summary));
    const article = h("article", {class: "card match-card front", "data-card": card.id, "data-kind": card.kind, "data-risk": MatchRisk.riskOf(card) || null, "data-focus": "true", "data-page": String(page), "data-summary": page < files.length ? null : "true", "data-stale": String(Boolean(card.stale)), ...(card.blocked ? {"data-blocked": "", title: card.blocked} : {}), "aria-label": `Focus mode: ${card.kind} card of ${card.agent || "an agent"}`},
      focusHead(card), body);
    article.style.setProperty("--agent-hue", String(Faces.hash(card.agent) % 360));
    paint(article, card.id);
    markable(article, ".match-file tr[data-line]", (row) => openDraft(card, row.closest(".match-file").dataset.path, Number(row.dataset.line), null));
    return article;
  }

  /**
   * @param {object} card the focused card.
   * @param {boolean} alone whether no other card waits.
   * @returns {HTMLElement} the thin bar under it: Flag, Back, Next and Fine for the file of the page; on the summary
   * page the deck's own row of focusDeck(), on a GitHub card's summary the thin bar greyed.
   */
  function focusBar(card, alone) {
    if (onSummary(card)) {
      return focusDeck(card, alone);
    }
    const page = matchView.focus.page;
    const filed = page < (card.files || []).length;
    const bar = (cls, iconName, word, id, hint, disabled, run) => h("button", {type: "button", class: `btn small ${cls}`, disabled, ...named(word, Shortcuts.hint(id, hint)), on: {click: run}}, icon(iconName), h("span", {}, word));
    return h("div", {class: "match-actions match-focus-bar", role: "toolbar", "aria-label": "File actions"},
      bar("ghost match-focus-flag", "bi-flag", "Flag", "focus-flag", "Flag: the file needs work, its comment field opens, or the next file when it holds a comment (swipe left)", !filed, () => judgeFile(card, "flag")),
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
      handScrolled();
      body.scrollBy({top: (move === "scrollUp" ? -1 : 1) * Math.round(body.clientHeight * MATCH_SCROLL_SHARE), behavior: calm.matches ? "auto" : "smooth"});
      return true;
    }
    if (move === "picture") {
      return frontPicture(article);
    }
    const files = frontFiles(article);
    if (move === "headBefore" || move === "headAfter") {
      const edge = body.getBoundingClientRect().top;
      const target = move === "headAfter" ? files.find((file) => file.getBoundingClientRect().top > edge + 1) : files.filter((file) => file.getBoundingClientRect().top < edge - 1).pop();
      if (target) {
        target.open = true;
        matchView.files.current = target.dataset.path;
        target.scrollIntoView({block: "start", behavior: calm.matches ? "auto" : "smooth"});
      }
      return Boolean(target);
    }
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
   * @param {string} move fileClose (Tab), fileReopen (Shift+Tab) or space on the release card.
   * @returns {boolean} whether the key acted: Tab and Shift+Tab move the cursor (matchView.releaseAt) over the rows
   * that still need a manual release (data-manual), the next or the previous, wrapping at either end, and release
   * nothing; Space clicks the main button of the row under the cursor: Accept risk, the Needs you stamp or Dismiss.
   */
  function releaseTab(move) {
    const rows = [...matchView.dom.stack.querySelectorAll(".match-release-card .match-decision[data-manual='true']")];
    if (!rows.length) {
      return false;
    }
    const at = rows.findIndex((row) => row.dataset.card === matchView.releaseAt);
    if (move === "space") {
      const button = at < 0 ? null : rows[at].querySelector(".match-accept-risk, .needs-you-stamp, .match-release-dismiss");
      if (button) {
        button.click();
      }
      return Boolean(button);
    }
    const step = move === "fileClose" ? 1 : -1;
    const next = rows[(at < 0 ? (step > 0 ? 0 : rows.length - 1) : (at + step + rows.length) % rows.length)];
    matchView.releaseAt = next.dataset.card;
    rows.forEach((row) => row.setAttribute("data-focused", String(row === next)));
    next.scrollIntoView({block: "nearest"});
    return true;
  }

  /**
   * @param {string} key the key of a keydown the global handler did not take.
   * @param {boolean} shift whether Shift was held.
   * @param {boolean} repeat whether the keydown repeats a held key.
   * @returns {boolean} whether the Match stack took it, by MATCH_KEYS, wherever the deck shows (matchShown()): the
   * Match page, the Home Match tile, a widened card and an idle deck alike. In card mode D accepts the front card and A
   * rejects it on a fresh press only, a held one decides nothing; Q skips to the next card or, while the Later slot
   * holds ⏸ or ▶ (280), pauses or resumes the idle deck; Backspace undoes the last step; W brings back the card before
   * (earlierCard()) and S turns the front card to the back (turnBack()); on the release card D releases, A, Q and S go
   * on to the next card and Shift+D accepts every waiting red-gate risk without releasing; micro keys go to
   * matchMicro(), PageUp and PageDown jump between file heads; the arrows never decide. Enter opens file mode and E
   * toggles it (focusToggle()); in file mode W and S step files and D and A judge them (focusMoveKey()), and on the
   * summary page summaryKey() takes a fresh Space, A and PageDown as the deck does while D stops there, and Tab and
   * Shift+Tab (summaryStep()) unless a control holds the focus. On a GitHub
   * card githubKey() takes the macro keys: D approves or comments, A requests changes or closes, Q skips, O opens it
   * on GitHub, M merges, R reads, L labels; an agent card takes none of M, R, L and O.
   */
  function matchKey(key, shift, repeat = false) {
    const chord = `${shift ? "Shift+" : ""}${key.length === 1 ? key.toLowerCase() : key}`;
    const micro = MATCH_KEYS.micro[chord];
    const move = micro || MATCH_KEYS.macro[chord] || MATCH_FOCUS_KEYS.open[chord] || (matchView.focus ? MATCH_FOCUS_KEYS.pages[chord] : undefined);
    if (!move || !matchShown()) {
      return false;
    }
    if (move === "focusToggle") {
      return focusToggle();
    }
    if (move === "sizeCycle") {
      return !matchView.dom.home && cycleSize();
    }
    if (matchView.focus && focusedOn(matchView.front)) {
      const focused = matchView.dom.stack.querySelector(".match-deck .match-card.front");
      const page = MATCH_FOCUS_KEYS.pages[chord];
      const summed = MATCH_FOCUS_KEYS.skip.includes(chord) ? "later" : page === "fine" || page === "accept" ? page : MATCH_KEYS.macro[chord];
      const step = page === "release" || page === "unrelease";
      if (focused && page === "fine" && matchView.front.blocked_kind === "terminal") {
        return repeat || parkCard(matchView.front);
      }
      return Boolean(focused) &&!((page === "accept" || step) && controlFocused()) && (summaryKey(step ? page : summed, matchView.front, repeat) || focusMoveKey(page, matchView.front, focused));
    }
    if (move === "accept" && sudoKey(repeat)) {
      return true;
    }
    if (repeat && (move === "accept" || move === "reject")) {
      return true;
    }
    if (move === "focusOpen") {
      return focusEnter();
    }
    if (matchView.release && (move === "fileClose" || move === "fileReopen" || move === "space")) {
      return releaseTab(move);
    }
    if (micro) {
      const article = matchView.dom.stack.querySelector(".match-deck .match-card.front");
      return Boolean(article) && matchMicro(micro, article);
    }
    if (move === "undo") {
      undoStep();
      return true;
    }
    if ((move === "before" || move === "after") && MatchHold.holdsFront(matchView.release ? null : matchView.front, matchView.needSkipped, (words) => notice({title: Shortcuts.hint("match-later", words)}))) {
      return true;
    }
    if (move === "before") {
      return earlierCard();
    }
    if (move === "after" && matchView.release) {
      matchView.release.later();
      return true;
    }
    if (move === "after") {
      return Boolean(matchView.front) && turnBack(matchView.front);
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
    if (move === "later" && ["pause", "play"].includes(matchView.slot)) {
      pauseDeck();
      return true;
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
   * radio call to the card's agent, or for a drop the hub-wide dismissal of the expired request or failed row, which tells no agent.
   */
  function matchEntry(card, decision) {
    const kind = card.entry || (card.kind === "commit" ? "review" : "operator");
    if (decision.verdict === "drop") {
      return {kind: "dismiss", target: kind, id: card.ref, scope: card.blocked_kind};
    }
    const entry = {kind, id: card.ref, verb: decision.verdict === "accept" ? "approve" : "reject", label: decision.verdict === "accept" ? decision.label || "" : "", sha256: kind === "operator" ? card.sha256 || "" : ""};
    if (card.kind === "decision" && Answers.pair(card) && !lapsedCard(card) && !(card.declinable && decision.verdict === "reject")) {
      return {...entry, verb: "approve", label: decision.label};
    }
    if (decision.verdict === "reject") {
      return {...entry, channel: decision.noted ? "note" : "call", reason: decision.feedback, to: card.to || ""};
    }
    return card.kind === "command" ? {...entry, payload: card.hash, ...SignItems.needEntry(card), ...ScriptPick.entryOf(card)} : entry;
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

  /**
   * @param {Array<Array>} pairs [card, decision] pairs one release signs.
   * @returns {Object} cards: the card each decision was taken on (decision.card), not the one fetched since, by the
   * key of its entry (matchEntry()), so the release
   * signs only requests the cards showed (SignItems.judged()).
   */
  const judgedCards = (pairs) => ({opened: new Set(diffView.opened), revealed: revealedKeys(), cards: new Map(pairs.map(([card, decision]) => {
    return [requestKey(matchEntry(card, decision)), decision.card || card];
  }))});

  const risky = (card, decision) => card.kind === "commit" && decision.verdict === "accept" && card.gate !== "pass";
  const decisionWords = (count) => (count === 1 ? "1 decision" : `${count} decisions`);

  /**
   * @param {object} card a card on the release card.
   * @param {object} decision its decision.
   * @returns {string} why the release cannot carry the row now, "" when it can: the hub refused it last time, it was
   * accepted and expired since, or it is blocked; a reject or drop of a lapsed or declinable card and an accept of a card
   * whose job runs (acceptsRunning(), 295) still release, the hub keeping its own refusals.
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
    return card.blocked && !(acceptsRunning(card) && decision.verdict === "accept") && !((lapsed || card.declinable || droppable(card)) && decision.verdict !== "accept") ? `not possible now: ${card.blocked}; drop it or send it back to the stack` : "";
  }

  /**
   * @param {Array<Array>} picked [card, decision] pairs from decided().
   * @returns {object} lone: risk-accepted red-gate commits and accepted raw asks, each signed on its own first; rest: every other accept and
   * reject, signed together with dismissals: the dropped expired cards and failed rows, dismissed in the hub without a radio message;
   * gone: withdrawn rejects, sent by radio only, a withdrawn drop needing nothing; held: red-gate commits whose risk is
   * not accepted, which block the release until each is risk-accepted or sent back to the stack; bad: rows
   * unreleasable() names, which block the release until each is changed or dropped; skipped: [card, decision, why]
   * of accepts the page would refuse to sign (a blocker mark, acceptGate(); a commit card whose review bound no diff,
   * inboxSigned() unshipped; files never opened, unopenedOf(); a row whose awaits names a review neither approved nor
   * granted in this release), which the release leaves out and keeps decided, so one such card never blocks the others;
   * rest signs commit cards before rows, so a row's review is approved before it runs.
   */
  function releasePlan(picked) {
    const unopened = (card) => (Array.isArray(card.files) && card.files.length && SignItems.bindsDiff(card) ? unopenedOf(matchOpenKey(card), card.files, card.whole, diffView.opened) : []);
    const why = (card) => {
      if (acceptGate(card).disabled) {
        return card.undrawn ? card.undrawn : "holds a blocker comment";
      }
      if (card.kind === "commit" && !card.diff_sha256 && !Array.isArray(card.files)) {
        return "ships no diff to sign; its agent must send it again";
      }
      const closed = unopened(card);
      if (closed.length) {
        return `${UNOPENED_WHY} (${closed.length} file${closed.length === 1 ? "" : "s"} never opened):${closed.join(", ")}`;
      }
      return unseenWhy(card);
    };
    const skipped = picked.filter(([card, decision]) => !card.withdrawn && decision.verdict === "accept" && why(card)).map(([card, decision]) => [card, decision, why(card)]);
    const left = new Set(skipped.map(([card]) => card.id));
    const granted = new Set(picked.filter(([card, decision]) => card.kind === "commit" && !card.withdrawn && decision.verdict === "accept" && !left.has(card.id) && (!risky(card, decision) || decision.risk)).map(([card]) => card.id));
    const waiting = (card) => (Array.isArray(card.awaits) ? card.awaits.filter((id) => !granted.has(`review:${id}`)) : []);
    picked.filter(([card, decision]) => !card.withdrawn && decision.verdict === "accept" && !left.has(card.id) && waiting(card).length).forEach(([card, decision]) => {
      skipped.push([card, decision, `${AWAITS_WHY}: ${waiting(card).join(", ")}`]);
      left.add(card.id);
    });
    const signed = picked.filter((pair) => !pair[0].withdrawn && !left.has(pair[0].id));
    const bad = signed.filter(([card, decision]) => unreleasable(card, decision));
    const good = signed.filter((pair) => !bad.includes(pair));
    const commitsFirst = (pairs) => [...pairs.filter(([card]) => card.kind === "commit"), ...pairs.filter(([card]) => card.kind !== "commit")];
    const alone = ([card, decision]) => (risky(card, decision) && decision.risk) || (card.raw && decision.verdict === "accept");
    return {
      skipped,
      lone: good.filter(alone),
      rest: commitsFirst(good.filter((pair) => !alone(pair) && !risky(...pair) && pair[1].verdict !== "drop")),
      dismissals: good.filter(([, decision]) => decision.verdict === "drop"),
      gone: picked.filter(([card, decision]) => card.withdrawn && decision.verdict !== "drop"),
      held: good.filter(([card, decision]) => risky(card, decision) && !decision.risk),
      bad,
    };
  }

  /**
   * @param {number} [now] the current time in ms.
   * @returns {Map<string, number>} storeKey() to when this browser dropped that card, for every drop younger than
   * DROP_KEEP_MS; an older drop, or a stored value of another shape, hides nothing.
   */
  const droppedKeys = (now) => {
    const kept = stored(STORE.dropped, []);
    return new Map((Array.isArray(kept) ? kept : []).filter((drop) => drop && typeof drop.key === "string" && Number.isFinite(drop.at) && now - drop.at < DROP_KEEP_MS).map((drop) => [drop.key, drop.at]));
  };

  /**
   * @param {Array<Array>} pairs [card, decision] pairs whose decisions and refusals go and whose cards leave the deck.
   */
  function leaveDeck(pairs) {
    const gone = new Set(pairs.map(([card]) => card.id));
    pairs.forEach(([card]) => {
      matchView.decisions.delete(card.id);
      refusedIds.delete(card.ref);
    });
    matchView.cards = matchView.cards.filter((card) => !gone.has(card.id));
    matchView.order = matchView.order.filter((id) => !gone.has(id));
  }

  /**
   * @param {Array<Array>} bad the unreleasable [card, decision] pairs: their decisions go, their cards leave the deck
   * in this browser for DROP_KEEP_MS into the hidden eye, the last DROPS_KEPT dropped cards remembered.
   */
  function dropUnreleasable(bad) {
    const at = Date.now();
    const keys = bad.map(([card]) => storeKey(card));
    leaveDeck(bad);
    keep(STORE.dropped, [...keys.map((key) => ({key, at})), ...[...droppedKeys(at)].filter(([key]) => !keys.includes(key)).map(([key, when]) => ({key, at: when}))].slice(0, DROPS_KEPT));
    matchView.history = [];
    toast(`Dropped ${decisionWords(bad.length)}`, bad.map(([card]) => rowTitle(card)), true);
    drawMatch(true);
  }

  /**
   * @param {object} card a parked card: this browser forgets its drop or hand-back, and it is back in the deck.
   */
  function unpark(card) {
    const key = storeKey(card);
    const handed = handedBack();
    delete handed[key];
    keep(STORE.dropped, [...droppedKeys(Date.now())].filter(([one]) => one !== key).map(([one, at]) => ({key: one, at})));
    keep(STORE.handed, handed);
    matchView.cards = matchView.cards.map((one) => (one.id === card.id ? {...one, parked: ""} : one));
    drawMatch(true);
  }

  /**
   * @param {string} reason why a release left a card out.
   * @returns {boolean} whether the operator, not the agent, clears it: open its files, reveal its masked code or accept
   * its red gate's risk; such a card stays on the deck instead of going back to its agent.
   */
  const operatorsWhy = (reason) => [UNOPENED_WHY, OPEN_WORDS, REVEAL_WORDS, HELD_WHY].some((words) => reason.startsWith(words));

  /**
   * @param {Object} card a Match card as the hub lists it.
   * @returns {string} why only its agent can clear it, "" otherwise: a commit card whose review bound no diff, or a
   * failed operator row; such a card never reaches the deck and goes back to its agent with the next release.
   */
  const backlogWhy = (card) => {
    if (card.kind === "commit" && !card.diff_sha256 && !Array.isArray(card.files)) {
      return "ships no diff to sign; send it again";
    }
    return card.kind === "command" && card.blocked_kind === "failed" ? `its row failed: ${card.blocked || "non-zero exit"}` : "";
  };

  /**
   * @returns {Object} storeKey() to {agent, at, reason} of each card a release handed back to its agent in this browser.
   */
  function handedBack() {
    const kept = stored(STORE.handed, {});
    return kept && typeof kept === "object" && !Array.isArray(kept) ? kept : {};
  }

  /**
   * @param {?Object} handed handedBack() of a card's storeKey(), null for none.
   * @param {number} now the current time in ms.
   * @returns {boolean} whether the card waits on its agent: handed back in this exact version less than HANDED_HOLD_MS
   * ago, so it is parked in the hidden eye; a new version or the hold's end brings it back.
   */
  const awaitingAgent = (handed, now) => Boolean(handed) && now - handed.at < HANDED_HOLD_MS;

  /**
   * @param {Array<Array>} back [card id, [title, reason]] of the left-out cards their agents must clear.
   * @param {Map<string, string>} agents card id to its agent.
   * @param {Map<string, Object>} cards card id to its card.
   * @returns {Promise<Set<string>>} the ids handed back: one radio call per agent naming each of its cards and reason,
   * all under one passkey (rejectSigned()); once sent, each card is stamped handed back in its exact version and leaves
   * the deck and the release; nothing is stamped when the signature is refused.
   */
  async function handBack(back, agents, cards) {
    if (!back.length) {
      return new Set();
    }
    const lines = new Map();
    back.forEach(([id, [title, reason]]) => lines.set(agents.get(id), [...(lines.get(agents.get(id)) || []), [`- ${title}: ${reason}`, ...cardContext(cards.get(id)).map((line) => `  ${line}`)]]));
    const messages = [...lines].map(([to, mine]) => ({to, text: [`Handed back at the release (${mine.length}): fix each and send a new version; the card returns to the operator then.`, ...mine.flat()].join("\n"), upload: "", class: "call", voice: ""}));
    if (!(await rejectSigned(messages))) {
      return new Set();
    }
    const handed = handedBack();
    const at = Date.now();
    back.forEach(([id, [, reason]]) => {
      handed[storeKey(cards.get(id))] = {agent: agents.get(id), at, reason};
      matchView.decisions.delete(id);
    });
    keep(STORE.handed, Object.fromEntries(Object.entries(handed).sort((a, b) => b[1].at - a[1].at).slice(0, HANDED_KEPT)));
    const gone = new Set(back.map(([id]) => id));
    matchView.cards = matchView.cards.filter((card) => !gone.has(card.id));
    matchView.order = matchView.order.filter((id) => !gone.has(id));
    drawMatch(true);
    return gone;
  }

  /**
   * @param {Map<string, Array<string>>} why card id to [title, reason] of each card a release left out.
   * @param {Map<string, string>} agents card id to its agent.
   * @param {Set<string>} [handed] the ids handBack() returned, shown as handed back instead of their reason.
   * @returns {HTMLElement[]} the body of the left-out notice: one line per card (agent, title, the reason up to its
   * first ": ", only its closing parenthesis when it ends in one), a click bringing the card to the front, and the full
   * reasons under Details.
   */
  function leftOutList(why, agents, handed = new Set()) {
    const short = (reason) => {
      const head = reason.split(": ")[0];
      const counted = head.match(/\(([^()]+)\)$/);
      return counted ? counted[1] : head;
    };
    const rows = [...why].map(([id, [title, reason]]) => h("li", {}, h("button", {type: "button", class: "left-out-row", title: revealed(`${title}: ${reason}`), on: {click: () => {
      toFront(id);
      drawMatch(true);
    }}}, h("span", {class: "left-out-agent"}, agents.get(id) || "-"), (strange(agents.get(id)) ? asWritten : h)("span", {class: "left-out-title"}, revealed(title)), h("span", {class: "left-out-why", "data-full": revealed(reason), "data-handed": handed.has(id) ? "" : null}, handed.has(id) ? `↩ ${short(reason)}` : revealed(short(reason))))));
    return [h("ul", {class: "left-out"}, rows), h("details", {class: "left-out-details"}, h("summary", {}, "Details"),
      h("pre", {class: "notice-lines"}, [...why.values()].map(([title, reason]) => `${title}: ${reason}`).join("\n")))];
  }

  /**
   * @param {Array<Array>} pairs the [card, decision] pairs one passkey signature covers.
   * @param {string} label what the toasts and the passkey prompt call it.
   * @param {Map<string, string>} names card.ref to the card's title.
   * @param {Object} view what the operator judged (judgedCards()).
   * @returns {Promise<Array<Array>|null>} the pairs that were signed, null when the hub refused or the operator cancelled.
   * A card that needs no answer any more leaves the deck either way (432).
   */
  async function signPairs(pairs, label, names, view) {
    const sent = await submit(pairs.map((pair) => matchEntry(...pair)), label, names, view);
    const settled = pairs.filter(([card]) => settledIds.has(card.ref));
    leaveDeck(settled);
    settled.forEach(([card]) => matchView.released.delete(card.id));
    return sent ? pairs.filter((pair) => !settled.includes(pair)) : null;
  }

  async function releaseMatch(cards) {
    if (matchView.releasing) {
      return;
    }
    const picked = decided(cards);
    const plan = releasePlan(picked);
    const why = new Map(plan.skipped.map(([card, , reason]) => [card.id, [rowTitle(card), reason]]));
    plan.bad.forEach(([card, decision]) => why.set(card.id, [rowTitle(card), unreleasable(card, decision)]));
    plan.held.forEach(([card]) => why.set(card.id, [rowTitle(card), HELD_WHY]));
    const steps = {unopened: "open its files, then accept it again", pictures: "look at its pictures, then answer again"};
    const reopen = new Map(plan.skipped.filter(([, , reason]) => reason.startsWith(UNOPENED_WHY)).map(([card]) => [card.id, steps.unopened]));
    const signing = [...plan.lone, ...plan.rest];
    const judge = async (pairs, found) => {
      for (const pair of pairs) {
        found.set(pair, await inboxSigned([matchEntry(...pair)], judgedCards([pair])));
      }
      return found;
    };
    const judged = await judge(signing, new Map());
    const unlisted = signing.filter((pair) => judged.get(pair).gone);
    if (unlisted.length) {
      matchView.releasing = true;
      await load();
      matchView.releasing = false;
      if (ui.offline) {
        toast("Release: not signed", [RELEASE_OFFLINE], false);
        return;
      }
      await judge(unlisted, judged);
    }
    const vanished = [];
    for (const pair of signing) {
      const found = judged.get(pair);
      if (found.gone) {
        vanished.push(pair);
        continue;
      }
      const reason = found.refused ? found.words : found.other ? `${SIGNED_ELSE} (${found.why})` : "";
      if (reason) {
        why.set(pair[0].id, [pair[0].title, reason]);
      }
      if (steps[found.refused]) {
        reopen.set(pair[0].id, steps[found.refused]);
      }
    }
    if (vanished.length) {
      leaveDeck(vanished);
      toast(`Release: ${vanished.length} ${GONE_NOTICE}`, vanished.map(([card]) => rowTitle(card)), true);
      drawMatch(true);
    }
    reopen.forEach((step, id) => {
      matchView.decisions.delete(id);
      toFront(id);
      why.set(id, [why.get(id)[0], `${why.get(id)[1]}; back on the deck: ${step}`]);
    });
    if (reopen.size) {
      drawMatch(true);
    }
    matchView.backlog.forEach((card) => why.set(card.id, [card.title, backlogWhy(card)]));
    if (why.size) {
      const all = [...picked.map(([card]) => card), ...matchView.backlog];
      const agents = new Map(all.map((card) => [card.id, card.agent || ""]));
      const theirs = [...why].filter(([id, [, reason]]) => agents.get(id) && !reopen.has(id) && !operatorsWhy(reason));
      const handed = await handBack(theirs, agents, new Map(all.map((card) => [card.id, card])));
      const their = new Set(theirs.map(([id]) => id));
      const waiting = new Set(matchView.backlog.map((card) => card.id));
      matchView.backlog = matchView.backlog.filter((card) => !handed.has(card.id));
      const mine = [...why.keys()].filter((id) => !their.has(id) && !waiting.has(id) && !reopen.has(id));
      mine.forEach((id) => {
        matchView.decisions.delete(id);
        toFront(id);
      });
      const stuck = new Map(theirs.filter(([id]) => !handed.has(id)));
      if (stuck.size) {
        const title = `Release: ${stuck.size} not handed back`;
        const byId = new Map(all.map((card) => [card.id, card]));
        const owned = [...stuck].map(([id, [name, reason]]) => [agents.get(id) || "", [`${name}: ${reason}`, ...cardContext(byId.get(id))].join("\n")]);
        notice({title, tone: "bad", hand: [title, ...owned.map(([, line]) => line)].join("\n"), owners: handOwners(title, owned), body: leftOutList(stuck, agents)});
      } else {
        const back = mine.length + reopen.size;
        toast(`Release: ${[handed.size ? `↩ ${handed.size} to their agents` : "", back ? `${back} back on the deck for you` : ""].filter(Boolean).join(" · ")}`, [...mine, ...reopen.keys()].map((id) => `${why.get(id)[0]}: ${why.get(id)[1]}`), true);
      }
      drawMatch(true);
    }
    const kept = (pairs) => pairs.filter((pair) => !why.has(pair[0].id) && !vanished.includes(pair));
    const lone = kept(plan.lone);
    const together = [...kept(plan.rest), ...plan.dismissals];
    if (matchView.releasing || !(lone.length + together.length + plan.gone.length)) {
      return;
    }
    matchView.releasing = true;
    const names = new Map([...lone, ...together].map(([card]) => [card.ref, card.title]));
    const done = [];
    const phase = (pairs, name) => pairs.forEach(([card, decision]) => matchView.released.set(card.id, {card, decision, phase: name}));
    const going = new Set([...lone, ...together, ...plan.gone]);
    const keyed = picked.filter((pair) => going.has(pair));
    keyed.forEach(([card]) => matchView.released.delete(card.id));
    phase(keyed, "key");
    drawMatch(true);
    try {
      for (const pair of lone) {
        const signed = await signPairs([pair], `Release: ${pair[0].title}`, names, judgedCards([pair]));
        if (!signed) {
          return;
        }
        phase(signed, "signed");
        done.push(...signed);
      }
      const signed = together.length ? await signPairs(together, `Release: ${decisionWords(together.length)}`, names, judgedCards(together)) : [];
      if (!signed) {
        return;
      }
      phase([...signed, ...plan.gone], "signed");
      done.push(...signed, ...plan.gone);
    } finally {
      [...matchView.released].filter(([, row]) => row.phase === "key").forEach(([id]) => matchView.released.delete(id));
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
   * goes to its agent by radio call; of an accepted card the follow-up marks become register tasks with one call
   * (sendFollowUps()) and the feedback marks go by post; the release card stays RELEASE_KEPT ms more, then the deck
   * rotates on (230).
   */
  async function settleRelease(done) {
    const gone = new Set(done.map(([card]) => card.id));
    matchView.epoch += 1;
    matchView.lingers = Date.now() + RELEASE_KEPT;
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
      const accepted = decision.verdict === "accept";
      const notes = accepted ? feedbackOf(card, "feedback") : "";
      const follow = accepted ? LineKinds.ofKind(marksOf(card), "followup").map(markLine) : [];
      if (follow.length && card.to) {
        await sendFollowUps({kind: matchEntry(card, decision).kind, id: card.ref, to: card.to}, follow);
      }
      if (notes && card.to) {
        await radioSend({to: card.to, text: `Granted: ${card.title}. Notes:\n${notes}`, upload: "", cls: "post", voice: ""});
      }
      matchView.judged.delete(cardKey(card));
    }
    done.forEach(([card]) => cardSent(card));
  }

  function riskButton(decision, what) {
    const taken = Boolean(decision.risk);
    const words = taken ? "Risk accepted" : "Accept risk: gate not green";
    const hint = taken ? "Risk accepted: the release signs this commit alone, before the rest; click to take it back" : "Accept risk: the gate is not green; until you click, the release leaves this commit out and it goes back to the stack";
    return h("button", {type: "button", class: "btn small match-accept-risk match-verdict-size", "aria-pressed": String(taken), "data-tone": taken ? "warn" : "bad", "aria-label": words, "data-full": `${hint}\n\n${what}`, on: {click: () => {
      decision.risk = !taken;
      drawMatch(true);
    }}}, icon(taken ? "bi-shield-fill-exclamation" : "bi-shield-exclamation"), h("span", {class: "match-verdict-text"}, words));
  }

  function startsCommand(card) {
    return card.command.replace(/\s+/g, " ").trim().startsWith(card.title.replace(/…$/, ""));
  }

  /**
   * @param {object} card a card on the release card.
   * @param {object} decision its decision.
   * @returns {string} what the release does with it, for the verdict's tooltip (176): the verdict with the full pick or
   * the rejection feedback, then the commit subject and tree, or the command its release signs (signedCommand()), and
   * the directory; for an accept that hands rows over (383, 414), each row's task, whole command and directory.
   */
  function releasedWhat(card, decision) {
    const verdict = decision.verdict === "reject" ? `Reject, feedback: ${decision.feedback || "no feedback text"}`
      : decision.verdict === "drop" ? `${dropWords(card)}: dismissed, no message goes out`
        : decision.label ? `Accept: ${decision.label}` : "Accept";
    const subject = card.kind === "commit" ? [`Commit: ${card.title}`, `Tree: ${card.hash}`] : card.command ? [card.kind === "command" && !startsCommand(card) ? card.title : "", `Command: ${signedCommand(card)}`] : [card.title];
    const parts = card.multi ? (decision.label || "").split(PICKED) : [decision.label];
    const handed = decision.verdict === "reject" || decision.verdict === "drop" ? [] : card.handover ? [card.handover] : (card.options || []).filter((option) => option.handover && parts.includes(option.label)).map((option) => option.handover);
    const runs = handed.flatMap((row) => [`Then runs ${row.task}: ${row.command}`, `In: ${row.directory}`]);
    return [verdict, ...subject, card.directory ? `Directory: ${card.directory}` : "", SignItems.needText(card) ? `Disk: ${SignItems.needText(card)}` : "", ...runs].filter(Boolean).join("\n");
  }

  const rowTitle = (card) => (card.kind === "command" && signedCommand(card) !== card.command ? signedCommand(card) : card.title);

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
    withdrawVerdict(card);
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
    if (acceptGate(card).disabled) {
      return acceptGate(card).hint;
    }
    return unseenWhy(card) || (needsPick(card) || pickOnly(card) ? "pick one of its options" : "");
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
  function verdictMenu(card, decision, what) {
    const [word, tone, mark] = verdictOf(card, decision.verdict);
    const lapsed = lapsedCard(card);
    const options = card.kind === "decision" && !card.multi && Array.isArray(card.options) ? card.options.map((option) => menuEntry(`Pick: ${shownPick(option.label)}`, "bi-signpost-split", lapsed ? acceptBlock(card) : "", () => decide(card, "accept", "", option.label))) : [];
    const accept = card.kind === "decision" && Array.isArray(card.options) ? null : menuEntry("Accept", "bi-check-lg", acceptBlock(card), () => acceptCard(card));
    const rejectWhy = card.blocked && !lapsed && !card.declinable ? `not possible now: ${card.blocked}` : pickOnly(card) && !lapsed && !card.declinable ? "a choice is answered with one of its options" : "";
    return h("details", {class: "menu match-verdict-menu"},
      h("summary", {class: "pill match-verdict match-verdict-size", "data-tone": tone, "aria-label": `${word}: change`, "data-full": `${what}\n\nClick to change this decision.`}, icon(mark), h("span", {class: "match-verdict-text"}, decision.label ? [`${word}: `, pickChips(decision.label)] : word), caret()),
      h("div", {class: "menu-box end", role: "group", "aria-label": "Change the decision"}, options, accept, droppable(card) ? menuEntry(dropWords(card), "bi-trash", "", () => dropCard(card)) : menuEntry("Reject …", "bi-x-lg", rejectWhy, () => rejectCard(card)), menuEntry("Back to the stack", "bi-stack", "", () => backToStack(card))));
  }

  function overviewRow(card, decision) {
    const [kindName, kindTone, kindIcon] = MATCH_KINDS[card.kind] || [card.kind, "neutral", "bi-collection"];
    const [word, tone, mark] = verdictOf(card, decision.verdict);
    const back = iconBtn("bi-arrow-counterclockwise", card.withdrawn ? "Drop the reject" : "Back to the stack", "btn small ghost match-undecide", () => backToStack(card), card.withdrawn ? "Drop the reject: nothing is sent" : "Back to the stack: the card goes behind the release card, last in the deck");
    const risk = risky(card, decision);
    const held = risk && !decision.risk;
    const bad = unreleasable(card, decision);
    const dropped = decision.verdict === "drop";
    const gate = decision.verdict === "accept" && !card.withdrawn ? acceptGate(card) : {disabled: false};
    const note = gate.disabled ? `The release skips it: ${gate.hint}` : bad ? `Cannot be released: ${bad}.` : card.withdrawn ? "Card withdrawn: the feedback goes to its agent by radio call at the release." : dropped ? "Dismissed in the hub for every browser at the release; no message goes out." : decision.verdict === "reject" && decision.hash !== card.hash ? "Card changed since your reject." : held ? "Accept its risk or send it back to the stack: the release waits until you do." : "";
    const what = revealedLines(note ? `${releasedWhat(card, decision)}\n\n${note}` : releasedWhat(card, decision));
    const verdict = card.withdrawn || dropped ? h("span", {class: "pill match-verdict match-verdict-size", "data-tone": tone, tabindex: "0", "aria-label": word, "data-full": what}, icon(mark), h("span", {class: "match-verdict-text"}, word)) : verdictMenu(card, decision, what);
    const slot = () => h("span", {class: "match-decision-slot", "aria-hidden": "true"});
    const flag = note ? h("span", {class: `match-decision-flag${bad ? " match-decision-bad" : ""}`, role: "img", ...named(note)}, icon(bad ? "bi-exclamation-octagon" : "bi-info-circle")) : slot();
    return h("li", {class: "match-decision", "data-card": card.id, "data-verdict": decision.verdict, "data-withdrawn": String(Boolean(card.withdrawn)), "data-held": String(held), "data-bad": String(Boolean(bad)), "data-manual": String(Boolean(held && !bad)), "data-focused": String(matchView.releaseAt === card.id)},
      h("div", {class: "row"}, agentFace(card.agent || "-", false), h("span", {class: "pill match-decision-kind", "data-tone": kindTone, title: kindName}, icon(kindIcon), h("span", {class: "match-decision-kind-name"}, kindName)), h("strong", {class: "match-decision-title", "data-full": revealed(rowTitle(card))}, SignItems.needText(card) ? h("span", {class: "match-decision-need", "data-tip": `Disk: ${SignItems.needText(card)}`}, icon("bi-hdd"), SignItems.needText(card)) : null, h("button", {type: "button", class: "match-decision-open", "aria-label": `${rowTitle(card)}: reopen this card in the deck`, on: {click: () => reopenCard(card)}}, revealed(rowTitle(card)))), flag,
        risk && !bad ? riskButton(decision, what) : verdict, decision.verdict === "reject" && !card.withdrawn ? iconBtn("bi-pencil", "Edit feedback", "btn small ghost match-edit", () => rejectCard(card)) : slot(), back),
      note || decision.verdict === "reject" ? h("div", {class: "match-decision-more"},
        note ? h("p", {class: `muted match-decision-note${bad ? " match-decision-bad" : ""}`}, revealed(note)) : null,
        decision.verdict === "reject" ? h("pre", {class: "match-decision-feedback"}, revealedLines(decision.feedback === "" ? "no feedback text" : decision.feedback)) : null) : null);
  }

  /**
   * @param {string} cls the button's classes after match-act: its tone and its role.
   * @param {string|string[]} iconName the icon on its round face, or several the stylesheet crossfades, the first one
   * leading (IdleDeck.acceptGlyphs()).
   * @param {string} word its name, the aria-label.
   * @param {string} hint its tooltip.
   * @param {boolean} disabled whether it is greyed and takes no click.
   * @param {Function} run what a click runs.
   * @param {string} key the id of its Shortcuts.TABLE entry, whose key the tooltip names after a middle dot.
   * @param {boolean} [turning] whether the face shows the turning key (222).
   * @returns {HTMLElement} one button of the deck's action row (295): its icon only, its name and key in the quiet
   * tooltip (data-tip) and the aria-label.
   */
  function matchAct(cls, iconName, word, hint, disabled, run, key, turning) {
    const glyphs = [iconName].flat().map((name, index) => icon(name, turning ? "turning-key" : index ? "match-act-alt" : null));
    return h("button", {type: "button", class: `match-act ${cls}`, disabled, "aria-label": word, "data-tip": Shortcuts.hint(key, hint || word), on: {click: run}},
      h("span", {class: "match-act-face", "aria-hidden": "true"}, glyphs));
  }

  /**
   * @param {object} card the front card.
   * @returns {string} what its Accept does or why it can not; PICK_AT_LEAST_ONE for a multi decision with no option
   * toggled.
   */
  function acceptHint(card) {
    if (card.blocked && !acceptsRunning(card)) {
      return `Accept: not possible now. ${card.blocked}`;
    }
    if (card.stale) {
      return `Accept: refused while the card is stale (${card.stale_reason})`;
    }
    if (acceptGate(card).disabled) {
      return acceptGate(card).hint;
    }
    if (card.kind === "rule") {
      return "Accept: the passkey signs exactly this rule (swipe right)";
    }
    if (card.kind !== "decision") {
      return card.kind === "bind" ? bindAcceptHint(card) : "Accept (swipe right)";
    }
    if (needsPick(card)) {
      return otherBlock(card) || (card.multi ? PICK_AT_LEAST_ONE : "Accept: pick one of its options");
    }
    return `Accept: ${shownPick(acceptLabel(card))} (swipe right)`;
  }

  /**
   * @param {HTMLElement} button the deck's Accept button.
   * @param {object} card the front card; Accept is disabled while it is blocked, stale, waits for a pick or holds a
   * blocker mark, then reading "Accept (N blockers)" (acceptGate()), or holds a file unseen (unseenOf()), whose
   * tooltip then also names any of the other reasons (acceptHint()); the PICK_AT_LEAST_ONE tooltip names no key, since D
   * then does nothing; on the summary page of file mode the tooltip names Space, the key that accepts there (246), and an
   * open Accept carries data-ready after the first Tab (summaryStep()).
   */
  function syncAccept(button, card) {
    const hint = acceptHint(card);
    const gate = acceptGate(card);
    const seen = filesSeen(card);
    const unseen = unseenOf(card);
    const held = Boolean((card.blocked && !acceptsRunning(card)) || card.stale) || needsPick(card) || gate.disabled;
    const key = onSummary(card) ? "focus-accept" : "match-accept";
    button.disabled = held || unseen.length > 0;
    button.toggleAttribute("data-ready", !button.disabled && onSummary(card) && Boolean(matchView.focus.released));
    if (unseen.length) {
      const words = `Accept: ${unseenWords(unseen)}${unseen.every((file) => file.waiting) ? "" : `; open each in the detail view (E) first${unseen.some(prUnshown) ? ", and there on GitHub what is too large for the card" : ""}`}`;
      button.dataset.tip = Shortcuts.hint(key, revealed(held ? `${words}. ${hint}` : words));
      button.setAttribute("aria-label", `${gate.label}: ${unseen.length} unseen`);
      button.dataset.seen = "partial";
      return;
    }
    button.dataset.tip = hint === PICK_AT_LEAST_ONE ? hint : Shortcuts.hint(key, revealed(seen && seen.seen < seen.total ? `${hint}; first opens the next unseen file (${seen.seen}/${seen.total} seen)` : hint));
    button.setAttribute("aria-label", seen && seen.seen < seen.total ? `${gate.label}: ${seen.seen}/${seen.total} seen` : gate.label);
    if (seen) {
      button.dataset.seen = seen.seen < seen.total ? "partial" : "all";
    } else {
      delete button.dataset.seen;
    }
    countAccept(button, card);
  }

  /**
   * @param {HTMLElement} button the deck's Accept button.
   * @param {object} card the front card; for a multi decision the button carries the number of toggled options as
   * data-count, drawn as a badge, and its aria-label names it ("Accept 2 options"); every other card drops both.
   */
  function countAccept(button, card) {
    if (card.kind !== "decision" || !card.multi) {
      delete button.dataset.count;
      return;
    }
    const count = cardToggles(card).size;
    button.dataset.count = String(count);
    button.setAttribute("aria-label", `Accept ${count} ${count === 1 ? "option" : "options"}`);
  }

  /**
   * @param {Object} card a Match card.
   * @returns {Object|null} seen and total: for a card whose files are signed how many of them the operator has seen:
   * opened (unopenedOf()) and, when masked, revealed (unrevealedOf()); null for every other card.
   */
  function filesSeen(card) {
    if (!SignItems.bindsDiff(card) || !Array.isArray(card.files) || !card.files.length) {
      return null;
    }
    const key = matchOpenKey(card);
    const unseen = new Set([...unopenedOf(key, card.files, card.whole, diffView.opened), ...unrevealedOf(key, card.files, revealedKeys()).map((found) => found.path)]);
    return {seen: card.files.length - unseen.size, total: card.files.length};
  }

  /**
   * @param {Object} card a Match card.
   * @returns {Object[]} what keeps Accept closed: each pull request whose diff is not in the card (prWaiting()), then
   * its files, own and pull request ones, the operator has not seen whole in the detail view as drawn now
   * (MatchSeen.blocking() of matchSeenView()) but prMute() ones; [] for a card without either, for a command card, whose files
   * (a --body-file, a script) are context the release does not hinge on; an ask that only reads or comments waits for no
   * pull request it names.
   */
  const unseenOf = (card) => (card.kind === "command" ? [] : [...prWaiting(card), ...MatchSeen.blocking(matchSeenView(card), matchView.seenHunks).filter((file) => !prMute(file))].filter((file) => card.kind !== "ask" || card.wants_diff || !(file.pr || file.waiting)));
  const unseenWords = (unseen) => [...unseen.flatMap((file) => file.waiting || []), ...[unseen.filter((file) => !file.waiting)].filter((files) => files.length).map((files) => `${files.length} file${files.length === 1 ? "" : "s"} unseen or partly new: ${files.map((file) => file.path).join(", ")}`)].join("; ");
  const unseenWhy = (card) => (unseenOf(card).length ? `${UNOPENED_WHY}${unseenOf(card).some((file) => file.waiting) ? ", once they are here" : ""}: ${unseenWords(unseenOf(card))}` : "");

  function syncFrontAccept() {
    const button = matchView.dom ? matchView.dom.stack.querySelector(".match-actions .match-accept") : null;
    if (button && matchView.front && !matchView.front.github) {
      syncAccept(button, matchView.front);
    }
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
    const answer = h("span", {class: "muted match-answer", "data-match-answer": ""});
    const tally = h("span", {class: "match-tally"}, "0");
    const decisions = h("button", {type: "button", class: "btn small soft match-open-overview", ...named("Decisions", "Decisions: the release card with every decision, to change and release them"), on: {click: () => {
      toFront(RELEASE);
      drawMatch(true);
    }}}, icon("bi-card-checklist"), tally);
    const peeks = h("button", {type: "button", class: "btn small soft match-peeks-toggle", "aria-pressed": String(peeksShown()), ...named("Next cards", "Next cards: show or hide the avatar strip of the deck below the buttons"), on: {click: () => {
      keep(peeksKey(), !peeksShown());
      drawMatch(true);
    }}}, icon("bi-collection"));
    const eye = hiddenEye("match", {reveal: revealHidden, only: showHiddenOnly});
    const hidden = eye.root;
    const reach = h("span", {class: "match-unreachable", role: "status", hidden: true});
    const places = h("span", {class: "muted match-places", role: "status", hidden: true});
    matchView.dom = {stack, count, answer, decisions, tally, peeks, hidden, eye, reach, places};
    matchView.sig = "";
    if (matchView.drag) {
      matchView.drag.end();
    }
    if (!matchView.watched) {
      matchView.watched = ViewStore.on(Funnel.PATH, () => drawMatch(true));
    }
    const actions = taskMenu("task-actions", "Actions", "Actions: the decisions so far and the row of next cards", "bi-lightning", [taskSection("Match", h("div", {class: "task-menu-tools"}, decisions, peeks))], true);
    const bar = boxHead("Tasks", "task-toolbar task-bar match-bar", matchButton(), actions, typeof bulkBar === "function" ? bulkBar() : null, count, answer, places, reach, PageBar.hidden("match", hidden), filterButton(MATCH_PAGE, false, () => null));
    fetchMatch();
    return h("div", {class: "graph tasks match", "data-panel": "tasks/match", "aria-label": "Match"}, PageBar.tools("match", bar), stack);
  }

  /**
   * @returns {Element} the Match stack for a Home tile, kept while it still holds the live stack, without the
   * data-panel and toolbar of the screen: its card count, hidden-cards and decisions buttons go to the tile head, its
   * Show filter is the Match page's (MATCH_PAGE, 250), and its next-cards row stays off until the tile head's toggle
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
    homeView.heads.set("tasks/match", h("div", {role: "toolbar", "aria-label": "Match"}, matchView.dom.count, matchView.dom.answer, matchView.dom.places, matchView.dom.reach, matchView.dom.hidden, matchView.dom.decisions, matchView.dom.peeks));
    homeView.hosts.set("tasks/match", host);
    window.setTimeout(() => drawMatch(true), 0);
    return host;
  }

  /**
   * @param {boolean} [force] redraw even when nothing the deck shows changed.
   * @param {boolean} [instant] swap the deck in this frame: no vanish of the old front card and no fade (250: a filter
   * change redraws every widget at once).
   */
  function drawMatch(force, instant) {
    const dom = matchView.dom;
    if (!dom || !dom.stack.isConnected) {
      matchView.follow = "";
      return;
    }
    if (!matchView.loading && MatchClock.due(Date.now(), matchView.fetched, matchRefresh())) {
      fetchMatch();
    }
    paintReach(dom);
    if (matchView.cards === null) {
      fadeSwap(dom.stack, [matchFeed.unreachable ? emptyState(reachWords(), "Match asks again at its refresh; the cards show once the hub answers.") : h("p", {class: "muted"}, "Loading cards …")]);
      return;
    }
    const cards = matchOrder([...matchView.cards, ...githubCards()]);
    settleDrafts(cards);
    const byId = new Map(cards.map((card) => [card.id, card]));
    [...matchView.decisions].forEach(([id, decision]) => {
      const card = byId.get(id);
      const lapsedAway = decision.verdict === "drop" && !card;
      if (lapsedAway || (decision.verdict === "accept" && (!card || card.stale || card.hash !== decision.hash))) {
        matchView.decisions.delete(id);
        if (card && card.hash !== decision.hash) {
          toast(`Accept dropped: ${rowTitle(card)}`, ["The card changed since your accept: decide it again."], false);
        }
      }
    });
    const filter = matchHidden();
    const revealing = veilsShown();
    const veiled = hiddenKeys(cards);
    const split = showSplit(cards, filter, revealing ? null : veiled);
    matchView.hiddenOnly = matchView.hiddenOnly && split.hidden > 0;
    matchView.revealed = matchView.revealed && split.hidden > 0;
    const deal = dealt(split, matchView.hiddenOnly, matchView.revealed);
    const open = split.open;
    matchView.counts = {...showCounts(open), [HIDDEN_CARDS]: open.filter((card) => veiled.has(cardKey(card))).length};
    matchView.waits = waitsHidden(open, filter);
    const waiting = open.filter((card) => !card.stale && !card.blocked);
    const released = releasedRows();
    const deckStates = new Map(released.filter((row) => row.stamp).map((row) => [row.card.id, row]));
    const needing = new Set(cards.filter((card) => card.blocked_kind === "needs_you").map((card) => card.id));
    matchView.needSkipped = new Set([...matchView.needSkipped].filter((id) => needing.has(id)));
    const terminal = new Set(cards.filter((card) => card.blocked_kind === "terminal").map((card) => card.id));
    matchView.parked = new Set([...matchView.parked].filter((id) => terminal.has(id)));
    const binds = new Set(cards.filter((card) => card.kind === "bind").map((card) => card.id));
    matchView.order = NeedsYou.front(NeedsYou.front(parkedLast(deckOrder(matchView.order, cards, ReleaseStates.cardShows(matchView.decisions.size, released.map((row) => row.state.name), matchView.lingers, Date.now())), matchView.parked), needing, matchView.needSkipped), binds, new Set());
    const cleared = matchView.openBefore > 0 && !waiting.length && matchView.decisions.size > 0;
    if (cleared) {
      toFront(RELEASE);
    }
    const byOpen = new Map(deal.map((card) => [card.id, card]));
    const rotation = matchView.order.filter((id) => id === RELEASE || byOpen.has(id));
    matchView.ring = {ids: rotation, idle: new Set(rotation.filter((id) => id !== RELEASE && !needsAction(byOpen.get(id))))};
    const releasing = rotation[0] === RELEASE;
    matchView.shown = rotation[0] || "";
    if (matchView.focus && (releasing || matchView.focus.dom !== dom || !focusedOn(byOpen.get(rotation[0])))) {
      focusEnd();
    }
    followFile(releasing ? undefined : byOpen.get(rotation[0]), dom);
    if (matchView.flipped && (matchView.flipped !== rotation[0] || !liveJob(byOpen.get(rotation[0])))) {
      matchView.flipped = "";
    }
    deckSlot(rotation, byOpen);
    paintLiveLog();
    const sig = JSON.stringify([matchView.slot, matchView.flipped, cards.map((card) => [card.id, card.hash, card.live_hash, card.need_gb, (liveJob(card) || {}).status, card.stale, card.blocked_kind, card.running, awaitedOf(card.ref), card.born, card.gate, card.files ? card.files.length : null, card.merge ? [card.merge.kind, card.merge.target, card.merge.error] : null, (card.pr_diffs || []).map((diff) => [diff.slug, diff.state, diff.head, diff.error])]), [...matchView.decisions].map(([id, decision]) => [id, decision.verdict, decision.feedback, decision.label, decision.hash, decision.risk]), rotation, [...filter], revealing, [...veiled], matchView.hiddenOnly, matchView.revealed, Math.floor(state.now / DAY), githubView.data ? githubView.data.actions : null, released.map((row) => [row.card.id, row.state.name])]);
    paintReviews(byOpen);
    if (!force && sig === matchView.sig && !cleared) {
      matchView.openBefore = waiting.length;
      return;
    }
    const before = dom.stack.querySelector(".match-card.front");
    if (!instant && before && !before.dataset.fly && before.dataset.card !== (rotation[0] || null)) {
      swapFront(dom.stack, before, force);
      return;
    }
    matchView.openBefore = waiting.length;
    matchView.sig = sig;
    dom.count.textContent = deal.length === 1 ? "1 card waits" : `${deal.length} cards wait`;
    matchAnswers(dom.answer, deal);
    dom.eye.paint(split.hidden - split.filtered, matchView.hiddenOnly, split.filtered, matchView.revealed);
    dom.tally.textContent = String(matchView.decisions.size);
    dom.peeks.setAttribute("aria-pressed", String(peeksShown()));
    dom.decisions.hidden = !matchView.decisions.size || releasing;
    matchView.release = null;
    if (!rotation.length) {
      matchView.front = null;
      const empty = split.hidden ? emptyState("No card shows", "Every waiting card is hidden; the eye above shows them.") : emptyState("No card waits", "Nothing waits on the operator.");
      empty.classList.add("match-empty");
      empty.querySelector(".empty-mark").replaceWith(matchGlass());
      fadeSwap(dom.stack, [h("div", {class: "match-deck"}, empty)], null, instant);
      return;
    }
    const behind = rotation.slice(1).filter((id) => id !== RELEASE).map((id) => byOpen.get(id));
    behind.slice(0, DIFFS_AHEAD).filter((card) => card && card.unshipped && !matchFeed.failed.has(card.id)).forEach(matchDiff);
    const size = sizeMode();
    dom.stack.dataset.wide = String(size !== "normal");
    dom.stack.dataset.full = String(size === "full");
    dom.stack.dataset.focus = String(Boolean(matchView.focus));
    if (releasing) {
      matchView.front = null;
      const scrolledRelease = before && before.dataset.card === "release" ? before.querySelector(".match-body").scrollTop : 0;
      const {card: shown, actions} = releaseCard(cards, behind.length, released);
      shown.dataset.fresh = String(!before || before.dataset.card !== "release");
      fadeCard(shown, "");
      if (cleared) {
        confetti();
      }
      const peeksBelow = deckStrip(deal, rotation);
      const spots = stripSpots(dom.stack);
      fadeSwap(dom.stack, [h("div", {class: "match-deck"}, layersOf(behind), shown), actions, ...(peeksBelow ? [peeksBelow] : [])], (root, swap) => {
        swap();
        shown.querySelector(".match-body").scrollTop = scrolledRelease;
        glideStrip(peeksBelow, spots);
        stripScroll(peeksBelow);
      }, instant);
      return;
    }
    const front = byOpen.get(rotation[0]);
    const rest = behind;
    if (front.unshipped) {
      const failed = matchFeed.failed.get(front.id);
      matchView.front = null;
      if (!failed) {
        matchDiff(front);
      }
      const words = failed ? `The diff of ${front.title} did not load: ${failed}. Match asks again at its refresh.` : `Loading the diff of ${front.title} …`;
      fadeSwap(dom.stack, [h("div", {class: "match-deck"}, layersOf(rest), h("div", {class: "match-loading", "data-card": front.id, "data-failed": failed ? "true" : null, role: failed ? "alert" : "status"},
        h("p", {class: failed ? "match-diff-failed" : "muted"}, words)))], null, instant);
      return;
    }
    if (front.hunks &&(!matchView.front || matchView.front.id !== front.id || matchView.front.hash !== front.hash)) {
      seenSync(front, []);
    }
    matchView.front = front;
    const running = IdleDeck.runs(deckStates.has(front.id) ? deckStates.get(front.id).state.name : "", ["running", "queued", "needs_you"].includes(front.blocked_kind) ? liveJob(front) : null);
    const acceptAct = sudoHold(matchAct("match-accept", IdleDeck.acceptGlyphs(running), "Accept", "", true, () => acceptCard(front), "match-accept"), front);
    syncAccept(acceptAct, front);
    acceptAct.dataset.running = String(running);
    if (running) {
      acceptAct.dataset.tip = `${acceptAct.dataset.tip}\nRuns: ${IdleDeck.RUNNER.hint}`;
      acceptAct.style.setProperty("--swap-ms", `${IdleDeck.RUNNER.period}ms`);
    }
    const declining = front.kind === "decision" && Answers.pair(front) ? `Reject: ${shownPick(Answers.pair(front).no)}, with an optional comment on what to do instead (swipe left)` : front.kind === "bind" ? bindRejectHint(front) : "Reject with feedback (swipe left)";
    const lapsed = lapsedCard(front);
    const lapseHint = front.blocked_kind === "claude" ? "Reject: its dialog is open in Claude, answer it there; a reject here sends your feedback to its agent by radio (swipe left)" : "Reject: it expired before you decided; it leaves the deck at once, without feedback or a message, and the release dismisses it for every browser (swipe left; S undoes)";
    const failed = front.blocked_kind === "failed";
    const failedHint = "Reject: its run failed; it leaves the deck at once, without a message, and the release dismisses the row (operator.py dismiss)";
    const declineHint = "Decline: its approval expired; the release sends your feedback to its agent by radio call and takes the row off the list (swipe left)";
    const rejectHint = lapsed ? lapseHint : failed ? failedHint : front.declinable ? declineHint : front.blocked ? `Reject: not possible now. ${front.blocked}` : pickOnly(front) ? "Reject: a choice is answered with one of its options" : declining;
    const reject = matchAct("match-reject", "bi-x-lg", "Reject", revealed(rejectHint), !lapsed && !failed && !front.declinable && (Boolean(front.blocked) || pickOnly(front)), () => rejectCard(front), "match-reject");
    const later = matchView.slot === "later" ? matchAct("match-later", "bi-arrow-up", "Later", "Later: on to the next card, this one to the back (Q, swipe up); Backspace undoes the last step", rotation.length < 2, () => laterCard(front), "match-later") : pauseAct(matchView.slot);
    const peeks = deckStrip(deal, rotation);
    const focused = focusedOn(front);
    const job = focused ? null : liveJob(front);
    const flipped = Boolean(job) && matchView.flipped === front.id;
    const shown = fadeCard(flipped ? liveBack(front, job) : tintCard(matchCard(front), front), front.agent || "");
    if (job && !flipped) {
      shown.dataset.live = "true";
      shown.querySelector(".match-body").addEventListener("click", (event) => flipLive(front, event));
    }
    const same = Boolean(before) && before.dataset.card === front.id && (before.dataset.page || "") === (shown.dataset.page || "") && before.classList.contains("match-live") === flipped;
    const scrolled = same ? before.querySelector(".match-body").scrollTop : 0;
    const sizes = same && focused ? streamSizes(before) : null;
    shown.dataset.fresh = String(!before || (before.dataset.card !== front.id && before.dataset.fly !== "shuffle"));
    const veil = veiled.has(cardKey(front));
    shown.dataset.veiled = String(veil);
    const tools = flipped ? null : shown.querySelector(".match-head .match-tools");
    if (tools) {
      tools.firstElementChild.after(veilButton(front, veil));
    } else if (!flipped) {
      shown.append(veilButton(front, veil));
    }
    if (focused) {
      draggable(shown, focusSwipes(front), (swiped) => onSummary(front) && ((swiped === "accept" && flies(front)) || swiped === "later"));
    } else if (front.github) {
      draggable(shown, {accept: () => githubAccept(front), reject: () => githubReject(front), later: () => laterCard(front)}, (swiped) => swiped === "later");
    } else if (!flipped) {
      draggable(shown, matchSwipes(front, lapsed), (swiped) => (swiped === "accept" && flies(front)) || swiped === "later");
    }
    const actions = focused ? focusBar(front, rotation.length < 2) : front.github ? githubActs(front, later) : h("div", {class: "match-actions"}, reject, later, acceptAct);
    const spots = stripSpots(dom.stack);
    fadeSwap(dom.stack, [h("div", {class: "match-deck"}, layersOf(rest), shown), actions, ...(peeks && !focused ? [peeks] : [])], (root, swap) => {
      keepDrafts(root, () => keepTyping(root, swap), matchView);
      if (sizes) {
        streamSized(sizes, shown);
      }
      shown.querySelector(".match-body").scrollTop = scrolled;
      glideStrip(focused ? null : peeks, spots);
      stripScroll(focused ? null : peeks);
      if (focused && shown.isConnected) {
        focusScroll(front, shown.querySelector(".match-body"), same);
      }
    }, instant);
  }
