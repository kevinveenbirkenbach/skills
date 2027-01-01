  const MATCH_TIMEOUT = 10000;
  const DIFFS_KEPT = 50;
  const DIFFS_AHEAD = 5;
  const BUILD_FAILED = "build_failed";
  const HAND_MS = 10000;
  const SETTLE_MS = 1000;

  const matchFeed = {served: null, etag: "", unreachable: 0, diffs: new Map(), loads: new Set(), failed: new Map(), again: false, ids: null, hand: -Infinity, second: {held: "", asks: []}, settled: () => null, hushes: () => false};
  ["pointermove", "pointerdown", "wheel", "touchmove", "keydown"].forEach((type) => window.addEventListener(type, () => {
    matchFeed.hand = Date.now();
  }, {capture: true, passive: true}));

  /**
   * @param {Object[]} cards the cards just read: why a diff did not load is forgotten, so its card asks anew once it is
   * drawn; the front card keeps its words and asks at once.
   */
  function askAgain(cards) {
    const front = cards.find((card) => card.id === matchView.shown && card.unshipped && matchFeed.failed.has(card.id));
    const told = front ? [[front.id, matchFeed.failed.get(front.id)]] : [];
    matchFeed.failed = new Map(told);
    if (front) {
      matchDiff(front);
    }
  }

  /**
   * @param {Response} response what /api/match answered.
   * @param {number} epoch matchView.epoch when the read began: an answer older than the last release or bind changes
   * nothing once cards are known.
   */
  async function takeServed(response, epoch) {
    const data = await response.json();
    if (epoch === matchView.epoch || !matchFeed.served) {
      matchFeed.served = {cards: Array.isArray(data.cards) ? data.cards : [], bindings: Array.isArray(data.bindings) ? data.bindings : [], places: data.places};
      matchFeed.etag = response.headers.get("ETag") || "";
    }
  }

  /**
   * @param {*} again true when the answer has to be younger than this call: another read under way is followed by one more.
   * @returns {Promise<void>} settled when this read ends, at once while another runs; a response requested before
   * the last release (matchView.epoch) still lists the released cards, so it is dropped and read again.
   */
  async function fetchMatch(again) {
    if (matchView.loading) {
      matchFeed.again = matchFeed.again || again === true;
      return;
    }
    matchView.loading = true;
    matchFeed.again = false;
    matchView.fetched = Date.now();
    const epoch = matchView.epoch;
    const abort = new AbortController();
    const timer = window.setTimeout(() => abort.abort(), MATCH_TIMEOUT);
    try {
      const headers = {...(matchFeed.served && matchFeed.etag ? {"If-None-Match": matchFeed.etag} : {}), ...(matchShown() && !document.hidden ? {"X-Kvb-Watched": "1"} : {})};
      const response = await fetch("/api/match", {cache: "no-store", signal: abort.signal, headers});
      if (response.status !== 304 && !response.ok) {
        throw new Error(`Match answered ${response.status}`);
      }
      if (response.status !== 304) {
        await takeServed(response, epoch);
      }
      const cards = [...bindCards(matchFeed.served.bindings), ...(await listedCards(matchFeed.served.cards, epoch))];
      matchFeed.unreachable = 0;
      askAgain(cards);
      if (epoch === matchView.epoch) {
        noteVersions(cards);
        noteArrivals(cards);
        matchView.cards = cards;
      }
    } catch {
      matchFeed.unreachable = matchFeed.unreachable || Date.now();
    } finally {
      window.clearTimeout(timer);
      matchView.loading = false;
    }
    if (epoch !== matchView.epoch) {
      await fetchMatch();
      return;
    }
    drawMatch();
    matchCycle();
    if (matchFeed.again) {
      await fetchMatch();
    }
  }

  /**
   * @returns {string} the id of the front card while nothing may take its place: it is the release card (092, decision
   * 6), or the deck shows and the operator is at it: its detail view or a comment draft on it is open, a drag or a press
   * runs, a text field of the deck has the focus, or the mouse, the wheel, a finger or a key moved within HAND_MS; ""
   * otherwise.
   */
  function heldCard() {
    if (matchView.shown === RELEASE) {
      return RELEASE;
    }
    if (!matchShown()) {
      return "";
    }
    const field = document.activeElement;
    const typing = Boolean(field) && field.matches("input, textarea") && matchView.dom.stack.contains(field);
    const drafting = [...matchView.drafts.keys()].some((key) => key.startsWith(`${matchView.shown}@`));
    return matchView.focus || matchView.drag || matchView.press || typing || drafting || Date.now() - matchFeed.hand < HAND_MS ? matchView.shown : "";
  }

  /**
   * @param {HTMLElement} stack the deck that gets another front card without an act of the operator.
   * It takes no click, no key and no gamepad press (padPress() asks matchFeed.hushes()) for SETTLE_MS, so one meant for
   * the card before never decides the new one, and says so for a key of the deck; the next change starts the time anew.
   */
  function settleDeck(stack) {
    const hushes = (event, key) => {
      const taken = event.target === document.body || stack.contains(event.target);
      if (taken && Shortcuts.find("match", key)) {
        toast("Another card just came to the front", ["Your press decided nothing: look at the card, then press again."], false);
      }
      return taken;
    };
    const hush = (event) => {
      if (hushes(event, Shortcuts.chordOf(event))) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    };
    const timer = window.setTimeout(() => matchFeed.settled(), SETTLE_MS);
    matchFeed.settled();
    stack.inert = true;
    window.addEventListener("keydown", hush, true);
    matchFeed.hushes = hushes;
    matchFeed.settled = () => {
      window.clearTimeout(timer);
      stack.inert = false;
      window.removeEventListener("keydown", hush, true);
      Object.assign(matchFeed, {settled: () => null, hushes: () => false});
    };
  }

  /**
   * @param {HTMLElement} stack the deck.
   * @param {HTMLElement} before its front card, which fades out for another one.
   * @param {boolean} [force] as drawMatch() got it: true behind an act of the operator, whose next one may follow at
   * once; without it the card left by itself, answered in Claude or withdrawn, and the deck settles. A refresh while
   * the card already fades changes nothing: whoever sent it away decided whether the deck settles.
   */
  function swapFront(stack, before, force) {
    if (before.dataset.vanishing) {
      return;
    }
    if (!force && matchShown()) {
      settleDeck(stack);
    }
    Object.assign(matchView, {front: null, release: null});
    vanish(before, () => drawMatch(true));
  }

  /**
   * @param {object} card a commit card.
   * @returns {string} what its Accept is given for, without the id and row name each version gets anew.
   */
  function askedFor(card) {
    const row = card.handover;
    return JSON.stringify([card.hash, card.parent, card.view, card.upstream, card.hunks, card.title, card.message, card.gate, card.score, row ? [row.command.replaceAll(card.ref, ""), row.directory] : null]);
  }

  /**
   * @param {object} before a commit card the deck does not list any more.
   * @param {object} card the version its agent sent again, which asks for the very same (askedFor()).
   * Keeps every verdict and the open detail view on its page; an Accept made ready there must be made ready anew.
   */
  function keepView(before, card) {
    matchView.judged.set(cardKey(card), new Map(judgedOf(before)));
    if (focusedOn(before)) {
      Object.assign(matchView.focus, {key: cardKey(card), released: null});
    }
  }

  /**
   * @param {object} before a commit card the deck does not list any more.
   * @param {object} card the version its agent sent again.
   * Puts it where the old one stood: in the deck, in front, behind Backspace and before the asks that wait behind the
   * held card (matchFeed.second); an undo step keeps its id and loses a decision on the old version, so Backspace puts
   * none on the new one and brings no reject back whose comments moved on.
   */
  function takePlace(before, card) {
    const moved = (id) => (id === before.id ? card.id : id);
    matchView.order = matchView.order.map(moved);
    matchView.shown = moved(matchView.shown);
    matchView.history.forEach((step) => {
      Object.assign(step, {order: step.order.map(moved), front: moved(step.front), decision: step.id === before.id ? undefined : step.decision});
    });
    matchFeed.second.held = moved(matchFeed.second.held);
  }

  /**
   * @param {Array<object>} cards the cards a read listed.
   * Gives a commit card its agent sent again (another id, same worktree and branch) the place of the version it
   * replaces and its comments (settleDrafts()), unless a reject of that version waits to send them; the hub hands it the
   * marks, keepView() the open detail view.
   */
  function noteVersions(cards) {
    const listed = new Set(cards.map((card) => card.id));
    const gone = (matchView.cards || []).filter((card) => card.kind === "commit" && card.worktree && !listed.has(card.id));
    cards.filter((card) => card.kind === "commit" && !matchView.order.includes(card.id)).forEach((card) => {
      const before = gone.find((one) => one.worktree === card.worktree && one.branch === card.branch);
      if (!before) {
        return;
      }
      takePlace(before, card);
      const decision = matchView.decisions.get(before.id);
      if (draftKeep.cards.has(before.id) && !(decision && decision.verdict === "reject")) {
        draftKeep.cards.set(card.id, draftKeep.cards.get(before.id));
      }
      if (askedFor(before) === askedFor(card)) {
        keepView(before, card);
      }
    });
  }

  /**
   * @param {Array<object>} cards the cards a read listed.
   * Puts each ask new since the last read in front (NeedsYou.arrived()), as its agent stands still and its dialog in
   * Claude closes within seconds; an expired one waits in line like any other card. While a card is held (heldCard())
   * the ask stands right behind it and comes to the front with the first read after the hand rests, unless the operator
   * moved it, and a notice says so, as a detail view may stay open for long. Behind the card of every step a Backspace
   * undoes it waits the same way, in line with those that came before it (step.asks).
   * Reloads the state at once when a card is new, so the Tasks badge counts it while another page is open; the first
   * read reloads nothing.
   */
  function noteArrivals(cards) {
    const known = matchFeed.ids;
    const fresh = cards.filter((card) => !known || !known.has(card.id));
    const asks = fresh.filter((card) => card.kind === "ask" && card.blocked_kind !== "expired").sort((a, b) => a.created_ts - b.created_ts).map((card) => card.id);
    matchFeed.ids = new Set(cards.map((card) => card.id));
    const {second} = matchFeed;
    const behind = (order, front) => [...NeedsYou.following(order, front).filter((id) => matchFeed.ids.has(id)), ...asks];
    const undone = matchView.undone && matchView.undone.asks ? {held: matchView.undone.front, asks: matchView.undone.asks} : second;
    matchView.undone = null;
    const waiting = behind(matchView.order, undone);
    const held = heldCard();
    if (waiting.length) {
      matchView.order = NeedsYou.arrived(matchView.order, waiting, held);
    }
    matchView.history.forEach((step) => {
      step.asks = behind(step.order, {held: step.front, asks: step.asks || (step.front === second.held ? second.asks : [])});
      step.order = NeedsYou.arrived(step.order, step.asks, step.front);
    });
    if (waiting.length && known && !held && matchView.shown && matchShown()) {
      settleDeck(matchView.dom.stack);
    }
    if (known && held && asks.length) {
      toast("An agent waits for an answer", ["Its card stands right behind this one."], true);
    }
    matchFeed.second = {held, asks: held ? waiting : []};
    if (known && fresh.length) {
      refresh();
    }
  }

  /**
   * @param {object} card a card as /api/match lists it.
   * @returns {string} what its listed diff is: its id, hash, files without text and its pull requests' heads; the
   * text matchDiff() loads for it is kept under this key.
   */
  const listedKey = (card) => JSON.stringify([card.id, card.hash, card.files || null, (card.pr_diffs || []).map((diff) => [diff.slug, diff.state, diff.head, (diff.files || []).length])]);
  const textless = (file) => Boolean(file) && typeof file === "object" && !Object.hasOwn(file, "patch") && !Object.hasOwn(file, "content");
  const bareFiles = (files) => (files || []).map((file) => Object.fromEntries(Object.entries(file).filter(([name]) => name !== "patch" && name !== "content")));

  /**
   * @param {object} card a card as /api/match lists it.
   * @returns {object} the card with the text matchDiff() loaded for its listedKey(), or marked unshipped while a file of
   * it or of its pull requests comes without patch and content: the hub lists cards without their text (385).
   */
  function withText(card) {
    const files = [...(card.files || []), ...(card.pr_diffs || []).flatMap((diff) => diff.files || [])];
    if (!files.some(textless)) {
      return card;
    }
    const loaded = matchFeed.diffs.get(listedKey(card));
    return loaded ? {...card, files: loaded.files, pr_diffs: loaded.pr_diffs} : {...card, unshipped: true};
  }

  /**
   * @param {object} card a deck card as withText() makes it.
   * @returns {object} a commit card with a loaded diff carrying unshown, the unshownWords() of its files that ship no
   * patch (unshownOf()), which the card shows before Accept and Accept signs all the same; any other card unchanged.
   */
  function withUnshown(card) {
    const unshown = card.kind === "commit" && Array.isArray(card.files) && !card.unshipped ? unshownOf(card.files.filter((file) => !file.pr)) : [];
    return unshown.length ? {...card, unshown: unshownWords(unshown)} : card;
  }

  /**
   * @param {object} card a card as /api/match lists it.
   * @param {Map<string, number>} dropped droppedKeys().
   * @param {Object} handed handedBack().
   * @param {number} now the current time in ms.
   * @returns {Promise<object>} the card as the deck holds it: its text (withText()), its pull requests' files joined,
   * parked "dropped" or "handed" when this browser dropped it or handed it back (both count in the hidden eye), and the
   * hunks and whole files this browser signed as seen.
   */
  async function deckCard(card, dropped, handed, now) {
    const back = handed[storeKey(card)] || null;
    const parked = dropped.has(storeKey(card)) ? "dropped" : awaitingAgent(back, now) ? "handed" : "";
    const joined = {...withUnshown(prJoined(withText(card))), handed: back, parked};
    const signed = Array.isArray(joined.files) && !joined.unshipped ? await signedSeen(placeOf(joined), joined.files.filter((file) => !file.pr)) : {hunks: {}, whole: new Set()};
    return {...joined, seen: signed.hunks, whole: signed.whole};
  }

  /**
   * @param {object} card a card as /api/match lists it.
   * @param {*} error why deckCard() failed on it.
   * @returns {object} the card greyed as the hub greys a card it fails to build (BUILD_FAILED): no files, a hash no
   * verdict binds and the reason in blocked, so it shows as an error and the rest of the deck still draws.
   */
  function brokenCard(card, error) {
    const why = String((error && error.message) || error).slice(0, 300);
    return {...card, files: [], pr_diffs: [], hash: BUILD_FAILED, blocked_kind: BUILD_FAILED, blocked: `This browser could not show this card: ${why}`, parked: "", unshipped: false, seen: {}, whole: new Set()};
  }

  /**
   * @param {Array<object>} served the cards /api/match listed.
   * @param {number} epoch matchView.epoch when the read began.
   * @returns {Promise<Array<object>>} every card but those only their agents can fix (backlogWhy()), which go to
   * matchView.backlog unless parked, each as deckCard() makes it; a card deckCard() fails on is a brokenCard() and the
   * others draw as they are.
   */
  async function listedCards(served, epoch) {
    const now = Date.now();
    const [dropped, handed] = [droppedKeys(now), handedBack()];
    const kept = ProgressStamp.kept(served, progressSeen, now);
    fadeDone(ProgressStamp.next(kept, progressSeen, now));
    const settled = await Promise.allSettled(kept.map((card) => deckCard(card, dropped, handed, now)));
    const cards = settled.map((one, index) => (one.status === "fulfilled" ? one.value : brokenCard(kept[index], one.reason)));
    if (epoch === matchView.epoch) {
      matchView.backlog = cards.filter((card) => backlogWhy(card) && card.agent && !card.parked);
    }
    return cards.filter((card) => !(backlogWhy(card) && card.agent));
  }

  /**
   * @param {object} card an unshipped deck card.
   * @returns {Promise<void>} settled once /api/match/diff answered for it: text whose files match the listed ones is
   * kept under its listedKey() (the newest DIFFS_KEPT) and the card redraws with it; any other answer, no answer
   * within MATCH_TIMEOUT or no hub is kept in matchFeed.failed and the card redraws with the reason when it is a new
   * one; the next read of the deck asks again.
   */
  async function matchDiff(card) {
    const listed = matchFeed.served ? matchFeed.served.cards.find((one) => one.id === card.id && one.hash === card.hash) : null;
    const key = listed ? listedKey(listed) : "";
    if (!listed || matchFeed.loads.has(key)) {
      return;
    }
    matchFeed.loads.add(key);
    let reason = "";
    const abort = new AbortController();
    const timer = window.setTimeout(() => abort.abort(), MATCH_TIMEOUT);
    try {
      const response = await fetch(`/api/match/diff?id=${encodeURIComponent(card.id)}`, {cache: "no-store", signal: abort.signal});
      const data = response.ok ? await response.json() : null;
      const same = data && data.hash === listed.hash && JSON.stringify(bareFiles(data.files)) === JSON.stringify(listed.files || []);
      if (same) {
        matchFeed.diffs.set(key, {files: data.files, pr_diffs: data.pr_diffs});
        [...matchFeed.diffs.keys()].slice(0, -DIFFS_KEPT).forEach((old) => matchFeed.diffs.delete(old));
      } else {
        reason = response.ok ? "its text no longer matches the listed card" : `the hub answered ${response.status}`;
      }
    } catch {
      reason = abort.signal.aborted ? `the hub gave no answer within ${MATCH_TIMEOUT / 1000} s` : "the hub is not reachable";
    } finally {
      window.clearTimeout(timer);
      matchFeed.loads.delete(key);
    }
    const told = matchFeed.failed.get(card.id);
    matchFeed.failed.delete(card.id);
    if (reason) {
      matchFeed.failed.set(card.id, reason);
      if (reason !== told) {
        drawMatch(true);
      }
    } else if (matchFeed.diffs.has(key) && matchView.cards) {
      const now = Date.now();
      const shaped = await deckCard(listed, droppedKeys(now), handedBack(), now);
      matchView.cards = matchView.cards.map((one) => (one.id === card.id && one.unshipped ? shaped : one));
      drawMatch(true);
    }
  }

  const reachWords = () => `Hub unreachable since ${clock.format(new Date(matchFeed.unreachable))}`;

  /**
   * @param {object} dom matchView.dom.
   * Shows reachWords() in the deck's head while every read since matchFeed.unreachable failed; the deck keeps the cards
   * of the last answer meanwhile. Beside it stands how many approved rows wait for a free place of the runner and since
   * when (469).
   */
  function paintReach(dom) {
    dom.reach.hidden = !matchFeed.unreachable;
    dom.reach.textContent = matchFeed.unreachable ? reachWords() : "";
    const places = matchFeed.served && matchFeed.served.places;
    dom.places.hidden = !(places && places.count);
    dom.places.textContent = dom.places.hidden ? "" : `${places.count === 1 ? "1 approved row waits" : `${places.count} approved rows wait`} for a free place since ${clock.format(new Date(places.since * 1000))}`;
  }

  /**
   * @param {Array<object>} cards the deck's cards.
   * @returns {Set<string>} veiledKeys() and the cardKey() of every card parked in this browser (dropped or handed back,
   * deckCard()), which the hidden eye counts and Unhide shows alike.
   */
  const hiddenKeys = (cards) => new Set([...veiledKeys(), ...cards.filter((card) => card.parked).map(cardKey)]);

  /**
   * @param {object} card a Match card.
   * @returns {string} the key the dropped and handed-back stores keep it under: cardKey(), the time its row was
   * added and the disk need and directory its approval signs, so a row added again or stated anew shows again.
   */
  const storeKey = (card) => `${cardKey(card)}@${card.created_ts ?? ""}${[card.need_gb, card.directory].map((value) => (value === undefined || value === null ? "" : `#${value}`)).join("")}`;
