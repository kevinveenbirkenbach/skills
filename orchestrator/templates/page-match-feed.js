  const MATCH_TIMEOUT = 10000;
  const DIFFS_KEPT = 50;
  const DIFFS_AHEAD = 5;
  const BUILD_FAILED = "build_failed";

  const matchFeed = {served: null, etag: "", unreachable: 0, diffs: new Map(), loads: new Set(), failed: new Map(), ids: null};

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
    const abort = new AbortController();
    const timer = window.setTimeout(() => abort.abort(), MATCH_TIMEOUT);
    try {
      const headers = {...(matchFeed.served && matchFeed.etag ? {"If-None-Match": matchFeed.etag} : {}), ...(matchShown() && !document.hidden ? {"X-Kvb-Watched": "1"} : {})};
      const response = await fetch("/api/match", {cache: "no-store", signal: abort.signal, headers});
      if (response.status !== 304 && !response.ok) {
        throw new Error(`Match answered ${response.status}`);
      }
      if (response.status !== 304) {
        const data = await response.json();
        matchFeed.served = {cards: Array.isArray(data.cards) ? data.cards : [], bindings: Array.isArray(data.bindings) ? data.bindings : []};
        matchFeed.etag = response.headers.get("ETag") || "";
      }
      const cards = await listedCards(matchFeed.served.cards, epoch);
      matchFeed.unreachable = 0;
      matchFeed.failed.clear();
      if (epoch === matchView.epoch) {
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
    paintBindings();
    matchCycle();
  }

  /**
   * @param {Array<object>} cards the cards a read listed.
   * Reloads the state at once when one of them is new since the last read, so the Tasks badge counts it while another
   * page is open; the first read only remembers them.
   */
  function noteArrivals(cards) {
    const ids = new Set(cards.map((card) => card.id));
    const known = matchFeed.ids;
    matchFeed.ids = ids;
    if (known && [...ids].some((id) => !known.has(id))) {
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
   * @returns {object} the card marked stale when it is a commit whose loaded diff holds a file the release always
   * refuses to grant (patchesMissing()): Accept is then refused up front with that reason on the card, instead of a
   * grant its agent can never fix, and Reject still closes it; any other card unchanged.
   */
  function passable(card) {
    const missing = card.kind === "commit" && Array.isArray(card.files) && !card.unshipped && !card.stale ? patchesMissing(card.files.filter((file) => !file.pr)) : [];
    return missing.length ? {...card, stale: true, stale_reason: `${MISSING_WORDS}: ${missing.length} of its files ship no patch, so Accept can never pass; reject it`} : card;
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
    const joined = {...passable(prJoined(withText(card))), handed: back, parked};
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
   * within MATCH_TIMEOUT or no hub is kept in matchFeed.failed and the card redraws as failed until the next read of
   * the deck asks again.
   */
  async function matchDiff(card) {
    const listed = matchFeed.served ? matchFeed.served.cards.find((one) => one.id === card.id && one.hash === card.hash) : null;
    const key = listed ? listedKey(listed) : "";
    if (!listed || matchFeed.loads.has(key)) {
      return;
    }
    matchFeed.loads.add(key);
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
        matchFeed.failed.set(card.id, response.ok ? "its text no longer matches the listed card" : `the hub answered ${response.status}`);
      }
    } catch {
      matchFeed.failed.set(card.id, abort.signal.aborted ? `the hub gave no answer within ${MATCH_TIMEOUT / 1000} s` : "the hub is not reachable");
    } finally {
      window.clearTimeout(timer);
      matchFeed.loads.delete(key);
    }
    if (matchFeed.failed.has(card.id)) {
      drawMatch(true);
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
   * of the last answer meanwhile.
   */
  function paintReach(dom) {
    dom.reach.hidden = !matchFeed.unreachable;
    dom.reach.textContent = matchFeed.unreachable ? reachWords() : "";
  }

  /**
   * @returns {void} draws the binding card that leads the deck while agent sessions wait for the operator's passkey, as
   * after a hub restart (385): each agent name with its session key's fingerprint, and one Sign all that binds every one
   * with one passkey assertion over their caller items, as the Agent sessions sheet does; their calls wait meanwhile.
   */
  function paintBindings() {
    const binds = matchView.dom ? matchView.dom.binds : null;
    const rows = (matchFeed.served ? matchFeed.served.bindings : []).map((row) => ({agent: row.agent, fingerprint: row.fingerprint}));
    if (!binds || binds.dataset.rows === JSON.stringify(rows)) {
      return;
    }
    binds.dataset.rows = JSON.stringify(rows);
    binds.hidden = !rows.length;
    const sign = btn(`Sign all (${rows.length})`, "btn small primary match-sign-all", async () => {
      sign.disabled = true;
      if (await principalSigned("/api/callers/bind/sign", "/api/callers/bind", {bindings: rows}, {bindings: rows}, `Bind ${rows.map((row) => row.agent).join(", ")}`, rows.map((row) => ({kind: "caller", ...row})))) {
        fetchMatch();
      }
      sign.disabled = false;
    });
    binds.replaceChildren(...(rows.length ? [h("h3", {}, rows.length === 1 ? "1 agent session waits for your passkey" : `${rows.length} agent sessions wait for your passkey`),
      h("ul", {class: "mini"}, rows.map((row) => h("li", {"data-caller": row.fingerprint}, `${row.agent} · key `, h("code", {}, row.fingerprint)))),
      h("p", {class: "muted"}, "Their calls wait until you sign: compare each name and key with what the agent shows."), sign] : []));
  }

  /**
   * @param {Array<object>} cards the deck's cards.
   * @returns {Set<string>} veiledKeys() and the cardKey() of every card parked in this browser (dropped or handed back,
   * deckCard()), which the hidden eye counts and Unhide shows alike.
   */
  const hiddenKeys = (cards) => new Set([...veiledKeys(), ...cards.filter((card) => card.parked).map(cardKey)]);

  /**
   * @param {object} card a Match card.
   * @returns {string} the key the dropped and handed-back stores keep it under: cardKey() and the time its row was
   * added, so a row removed and added again with the same command shows again.
   */
  const storeKey = (card) => `${cardKey(card)}@${card.created_ts ?? ""}`;
