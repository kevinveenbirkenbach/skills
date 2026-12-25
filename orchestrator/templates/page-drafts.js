  const DRAFTS_SAVE_MS = 500;
  const DRAFTS_SWEEP_MS = 60000;
  const DRAFTS_CLAIM_MS = 2000;
  const DRAFTS_LOST = ["This browser takes no more storage: what you type or pick here is gone after a reload."];
  const sheetDrafts = new Map();
  const draftKeep = {saved: new Map(), cards: new Map(), waiting: new Map(), restored: new Map(), tab: "", composer: null, first: null, swept: 0, told: false, off: false};

  const sheetText = (kept) => (kept.field ? mentionWire(kept.field) : kept.text);

  /**
   * @param {string} id the card the sheet turns down or comments: a Match card's id or an inbox item's keyOf().
   * @param {HTMLTextAreaElement} field the sheet's text field, holding what the sheet opens with. It takes the text the
   * operator left unsent on that card (430) and, after it, the lines the sheet opens with only now.
   * @returns {Function} forgets that text: for Cancel and once it was sent.
   */
  function sheetDraft(id, field) {
    const from = field.value;
    const kept = sheetDrafts.get(id);
    if (kept && sheetText(kept) !== kept.from) {
      const known = `${kept.from}\n${sheetText(kept)}`.split("\n");
      fieldFill(field, [sheetText(kept), ...from.split("\n").filter((line) => !known.includes(line))].join("\n"));
    }
    const mine = {from, field};
    sheetDrafts.set(id, mine);
    return () => sheetDrafts.get(id) === mine && sheetDrafts.delete(id);
  }

  /**
   * @returns {string} the key this tab keeps its message under, as it was before a reload or a restored browser, else
   * a new one.
   */
  function draftTab() {
    try {
      return window.sessionStorage.getItem(STORE.drafts) || draftTabNew();
    } catch {
      return draftTabNew();
    }
  }

  function draftTabNew() {
    const name = `composer:${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`;
    try {
      window.sessionStorage.setItem(STORE.drafts, name);
    } catch {
      return name;
    }
    return name;
  }

  /**
   * @returns {void} holds this tab's key as a browser lock while the tab is open, which tells the others that its
   * message is not left behind. A duplicated tab starts with the key of its original: it finds the lock taken for
   * DRAFTS_CLAIM_MS and goes on under a key of its own.
   */
  function claimTab() {
    window.navigator.locks.request(draftKeep.tab, {signal: AbortSignal.timeout(DRAFTS_CLAIM_MS)}, () => new Promise(() => null)).catch((error) => {
      if (error.name === "TimeoutError") {
        draftKeep.saved.delete(draftKeep.tab);
        draftKeep.tab = draftTabNew();
        claimTab();
      }
    });
  }

  /**
   * @returns {Promise<void>} a tab without a message takes over the newest one a closed tab left unsent, also the one
   * kept before each tab had its own key; the next save moves it under this tab's key.
   */
  async function adoptMessage() {
    const {held, pending} = await window.navigator.locks.query();
    const open = new Set([...held, ...pending].map((lock) => lock.name));
    const left = DraftStore.valid(stored(STORE.drafts, []), Date.now()).find(({key}) => DraftStore.placeOf(key) === "composer" && !open.has(key));
    if (!left || draftKeep.composer || draftKeep.off) {
      return;
    }
    draftKeep.saved.set(left.key, JSON.stringify(left.value));
    draftKeep.composer = left.value;
    if (draftKeep.first) {
      composerFill(draftKeep.first, left.value);
      composerText(draftKeep.first.text, draftKeep.first.text.value);
    }
  }

  /**
   * @param {Object} part {channel, recipient, text} of a new composer: the first one after a reload takes the unsent
   * message of this tab with its channel and recipient. Of several composers with text the one changed last is kept,
   * and once it is sent or emptied another one.
   */
  function composerDraft(part) {
    if (draftKeep.composer && !draftKeep.first) {
      composerFill(part, draftKeep.composer);
    }
    draftKeep.first = draftKeep.first || part;
    const note = () => {
      const from = [part, ...radioParts.speaks].find((one) => one.text.value.trim());
      draftKeep.composer = from ? {text: mentionWire(from.text), channel: from.channel.value, to: from.recipient.value === "" ? "*" : from.recipient.value} : null;
    };
    part.text.addEventListener("input", note);
    part.channel.addEventListener("change", note);
    part.recipient.addEventListener("change", note);
  }

  const openDrafts = (found) => found.filter((draft) => draft.text.trim() || draft.mark !== null).map(({key, start, end, ...kept}) => kept);

  /**
   * @param {string} ref the keyOf() of an inbox item.
   * @returns {Object|undefined} {marks, drafts}: its saved and its open line comments, undefined without any.
   */
  function lineDraft(ref) {
    const kept = {marks: lineMarksOf(ref), drafts: openDrafts([...diffView.drafts.values()].filter((draft) => draft.ref === ref))};
    return kept.marks.length + kept.drafts.length ? kept : undefined;
  }

  /**
   * @param {Object} card draftKeep.cards' copy of a Match card.
   * @returns {Object|undefined} the decision taken on this exact version of it, or still waiting from before a reload.
   */
  function decisionDraft(card) {
    const decision = matchView.decisions.get(card.id);
    if (!decision) {
      return draftKeep.waiting.get(card.id);
    }
    return decision.hash === card.hash ? {verdict: decision.verdict, feedback: decision.feedback, label: decision.label, noted: Boolean(decision.noted)} : undefined;
  }

  /**
   * @param {Object} card draftKeep.cards' copy of a Match card.
   * @returns {Object} {decision, other, toggles, params}: what the operator picked on it, each undefined for nothing; it
   * belongs to this exact version only.
   */
  function pickedOn(card) {
    const other = matchView.others.get(cardKey(card));
    const toggles = [...(matchView.toggles.get(cardKey(card)) || [])];
    const params = ScriptPick.picked(card);
    return {
      decision: decisionDraft(card), other: other && (other.picked || other.text) ? other : undefined, toggles: toggles.length ? toggles : undefined,
      params: params !== card.params && Object.keys(params).length ? params : undefined,
    };
  }

  /**
   * @param {Object} card draftKeep.cards' copy of a Match card.
   * @returns {Object|undefined} everything typed or picked on it and not sent: {marks, drafts, feedback, version, picks};
   * undefined for nothing.
   */
  function cardDraft(card) {
    const key = cardKey(card);
    const decision = matchView.decisions.get(card.id);
    const kept = {
      marks: matchView.marks.get(key) || [], drafts: openDrafts([...matchView.drafts.values()].filter((draft) => draft.key.startsWith(`${key}|`))),
      feedback: decision ? decision.feedback : "", version: storeKey(card), picks: pickedOn(card),
    };
    return kept.marks.length || kept.drafts.length || kept.feedback || JSON.stringify(kept.picks) !== "{}" ? kept : undefined;
  }

  /**
   * @returns {Map<string, *>} per place and card everything the page holds typed or picked and unsent now. A card the
   * page has not listed yet is not in it: what the browser keeps of it stays untouched.
   */
  function draftsHeld() {
    const held = new Map([[draftKeep.tab, draftKeep.composer || undefined]]);
    drafts.forEach((text, id) => held.set(`other:${id}`, text || undefined));
    sheetDrafts.forEach((kept, id) => held.set(`sheet:${id}`, sheetText(kept) === kept.from ? undefined : {text: sheetText(kept), from: kept.from}));
    [...diffView.marks.keys(), ...[...diffView.drafts.values()].map((draft) => draft.ref)].forEach((ref) => held.set(`line:${ref}`, lineDraft(ref)));
    draftKeep.cards.forEach((card, id) => held.set(`card:${id}`, cardDraft(card)));
    return held;
  }

  /**
   * @returns {function(string): boolean} whether the card of an entry's key is still open on the deck or in the inbox;
   * GitHub cards count as open until their list is read.
   */
  function draftOpen() {
    const cards = [...matchView.cards, ...matchView.backlog, ...(githubView.data ? githubDeck().cards : [])];
    const open = new Set([...cards.flatMap((card) => [card.id, card.ref]), ...state.inbox.flatMap((item) => [keyOf(item), item.id])]);
    return (key) => {
      const id = key.slice(key.indexOf(":") + 1);
      return DraftStore.placeOf(key) === "composer" || open.has(id) || (!githubView.data && id.startsWith(GitHubMatch.PREFIX));
    };
  }

  /**
   * @returns {void} writes what changed since the last write into this browser's one draft entry (STORE.drafts), read
   * again before each write so two tabs keep each other's text, and drops the text of cards gone for good. Nothing of it
   * reaches the hub. A browser without storage works as before and says so once.
   */
  function saveDrafts() {
    if (draftKeep.off) {
      return;
    }
    const now = Date.now();
    const held = draftsHeld();
    const changed = [...new Set([...draftKeep.saved.keys(), ...held.keys()])].filter((key) => JSON.stringify(held.get(key)) !== draftKeep.saved.get(key));
    const sweeping = now - draftKeep.swept >= DRAFTS_SWEEP_MS && matchView.cards !== null && !matchFeed.unreachable;
    if (!changed.length && !sweeping) {
      return;
    }
    const before = DraftStore.valid(stored(STORE.drafts, []), now);
    let rows = changed.reduce((kept, key) => DraftStore.put(kept, key, held.get(key), now), before);
    changed.forEach((key) => draftKeep.saved.set(key, JSON.stringify(held.get(key))));
    if (sweeping) {
      draftKeep.swept = now;
      rows = DraftStore.swept(rows, draftOpen(), now);
    }
    if (rows !== before && !keep(STORE.drafts, rows) && !draftKeep.told) {
      draftKeep.told = true;
      toast("Unsent text is not kept", DRAFTS_LOST, false);
    }
  }

  /**
   * @param {Object} card a Match card.
   * @param {Object} kept a cardDraft() of it, of this version or another one. Its text comes back either way, a comment
   * marked moved on another version (strayNotes()); its picks only on the exact version they were made on. A decision
   * waits in draftKeep.waiting until the card's files are loaded; nothing is sent or signed.
   */
  function cardRestore(card, kept) {
    const same = kept.version === storeKey(card);
    const moved = same ? {} : {moved: true};
    matchView.markSeq = Math.max(matchView.markSeq, ...kept.marks.map((mark) => mark.id));
    matchView.marks.set(cardKey(card), kept.marks.map((mark) => ({...mark, ...moved})));
    kept.drafts.forEach((draft) => {
      const key = draftKey(card, draftSlot(draft.path, draft.line, draft.mark === null ? null : {id: draft.mark}));
      matchView.drafts.set(key, {...draft, ...moved, key, start: draft.text.length, end: draft.text.length});
    });
    draftKeep.waiting.delete(card.id);
    const {decision, other, toggles, params} = same ? kept.picks : {};
    if (decision) {
      draftKeep.waiting.set(card.id, decision);
    } else if (kept.feedback && !matchView.decisions.has(card.id)) {
      sheetDrafts.set(card.id, {from: "", text: kept.feedback});
    }
    if (other) {
      matchView.others.set(cardKey(card), {...other});
    }
    if (toggles) {
      matchView.toggles.set(cardKey(card), new Set(toggles));
    }
    Object.entries(params || {}).forEach(([name, value]) => ScriptPick.pick(card, name, value));
  }

  /**
   * @param {Object} card a Match card with a decision from before the reload: it takes the decision once its files are
   * loaded, since a release signs what the card shows; an accepted diff first asks the hub which files the operator
   * opened. A decision taken meanwhile stays.
   */
  function decisionRestore(card) {
    if (card.unshipped && !matchView.decisions.has(card.id)) {
      if (!matchFeed.failed.has(card.id)) {
        matchDiff(card);
      }
      return;
    }
    const decision = draftKeep.waiting.get(card.id);
    draftKeep.waiting.delete(card.id);
    if (matchView.decisions.has(card.id)) {
      return;
    }
    const taken = {...decision, hash: card.hash, card, risk: false};
    matchView.decisions.set(card.id, taken);
    draftKeep.restored.set(card.id, taken);
    if (decision.verdict === "accept" && card.hunks) {
      askOpened(matchOpenKey(card), card.hunks);
    }
  }

  /**
   * @param {Object[]} cards the cards the deck lists now: each one new to this page, or listed in a new version, takes
   * back what the operator typed and picked on it. An entry that does not fit the page any more is dropped.
   */
  function settleDrafts(cards) {
    const rows = new Map(DraftStore.valid(cards.every((card) => draftKeep.cards.has(card.id)) ? [] : stored(STORE.drafts, []), Date.now()).map((row) => [row.key, row.value]));
    cards.forEach((card) => {
      const before = draftKeep.cards.get(card.id);
      if (!before || storeKey(before) !== storeKey(card)) {
        const kept = before ? cardDraft(before) : rows.get(`card:${card.id}`);
        draftKeep.cards.set(card.id, {id: card.id, hash: card.hash, created_ts: card.created_ts, sha256: card.sha256, params: card.params});
        try {
          if (kept) {
            draftKeep.saved.set(`card:${card.id}`, JSON.stringify(kept));
            cardRestore(card, kept);
          }
        } catch {
          matchView.marks.delete(cardKey(card));
        }
      }
      if (draftKeep.waiting.has(card.id)) {
        decisionRestore(card);
      }
    });
  }

  /**
   * @param {StorageEvent} event another tab wrote into this browser's storage: a decision this tab only took back from
   * there goes once its entry is gone, since that tab sent it or took it back. One the operator took here stays.
   */
  function decisionsElsewhere(event) {
    const taken = [...draftKeep.restored.keys(), ...draftKeep.waiting.keys()];
    if (event.key !== STORE.drafts || !taken.length) {
      return;
    }
    const kept = new Set(DraftStore.valid(stored(STORE.drafts, []), Date.now()).map((row) => row.key));
    const gone = taken.filter((id) => !kept.has(`card:${id}`));
    gone.forEach((id) => {
      if (draftKeep.restored.has(id) && matchView.decisions.get(id) === draftKeep.restored.get(id)) {
        matchView.decisions.delete(id);
      }
      draftKeep.restored.delete(id);
      draftKeep.waiting.delete(id);
    });
    if (gone.length) {
      drawMatch(true);
    }
  }

  /**
   * @param {Object} card a Match card that was just sent: nothing typed or picked on it stays in this browser.
   */
  function cardSent(card) {
    const key = cardKey(card);
    [matchView.marks, matchView.toggles, matchView.others].forEach((held) => held.delete(key));
    [...matchView.drafts.keys()].filter((draft) => draft.startsWith(`${key}|`)).forEach((draft) => matchView.drafts.delete(draft));
    [sheetDrafts, draftKeep.waiting, draftKeep.restored, draftKeep.cards].forEach((held) => held.delete(card.id));
    forgetDraft(card.ref);
    saveDrafts();
  }

  /**
   * @param {Object} card a Match card.
   * @param {HTMLElement} body its drawn body: the comments of an earlier version on a file or line this version no longer
   * shows come first in it, each with its place, so none is lost or blocks Accept unseen.
   */
  function strayNotes(card, body) {
    const marked = new Set([...body.querySelectorAll("tr[data-mark]")].map((row) => row.dataset.mark));
    const open = new Set([...body.querySelectorAll("tr[data-draft]")].map((row) => row.dataset.draft));
    const slotOf = (mark) => draftKey(card, draftSlot(mark.path, mark.line, mark));
    const placed = (row, mark) => {
      row.querySelector(".match-mark-line").prepend(h("code", {}, revealed(lineWhere(mark.path, mark.line))));
      return row;
    };
    const lost = marksOf(card).filter((mark) => mark.moved && !marked.has(String(mark.id)) && !open.has(slotOf(mark)));
    const fresh = [...matchView.drafts.values()].filter((draft) => draft.moved && draft.mark === null && draft.key.startsWith(`${cardKey(card)}|`) && !open.has(draft.key));
    const rows = [...lost.map((mark) => (matchView.drafts.has(slotOf(mark)) ? draftField(card, matchView.drafts.get(slotOf(mark)), 1) : placed(markRow(card, mark, 1), mark))), ...fresh.map((draft) => draftField(card, draft, 1))];
    if (rows.length) {
      body.prepend(h("table", {class: "diff match-file-notes match-stray"}, h("caption", {}, "Comments on lines this version no longer shows"), h("tbody", {}, rows)));
    }
  }

  /**
   * @returns {void} an explicit sign-out: this browser forgets every unsent text and keeps none until the next load.
   */
  function forgetDrafts() {
    draftKeep.off = true;
    keep(STORE.drafts, []);
  }

  /**
   * @returns {void} takes back everything unsent of this browser but the messages of other tabs (adoptMessage()) and
   * the cards' own, which wait for their card (settleDrafts()), and saves from then on: DRAFTS_SAVE_MS apart and once more when the page goes.
   */
  function draftsBoot() {
    draftKeep.tab = draftTab();
    const place = {
      other: (id, text) => drafts.set(id, text),
      sheet: (id, kept) => sheetDrafts.set(id, kept),
      line: (ref, kept) => {
        diffView.markSeq = Math.max(diffView.markSeq, ...kept.marks.map((mark) => mark.id));
        diffView.marks.set(ref, kept.marks);
        kept.drafts.forEach((draft) => {
          const key = lineDraftKey(draft, draft.mark === null ? null : {id: draft.mark});
          diffView.drafts.set(key, {...draft, key, start: draft.text.length, end: draft.text.length});
        });
      },
    };
    DraftStore.valid(stored(STORE.drafts, []), Date.now()).forEach(({key, value}) => {
      const name = DraftStore.placeOf(key);
      if (key === draftKeep.tab) {
        draftKeep.composer = value;
      } else if (Object.hasOwn(place, name)) {
        place[name](key.slice(name.length + 1), value);
      } else {
        return;
      }
      draftKeep.saved.set(key, JSON.stringify(value));
    });
    if (window.navigator.locks) {
      claimTab();
      adoptMessage();
    }
    window.addEventListener("storage", decisionsElsewhere);
    window.setInterval(saveDrafts, DRAFTS_SAVE_MS);
    window.addEventListener("pagehide", saveDrafts);
  }
