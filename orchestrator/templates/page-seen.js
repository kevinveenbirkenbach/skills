  const HUB_HASH = /^[0-9a-f]{64}$/;
  const MARKS_ROUTE = "/api/match/marks";
  const MARKS_ASK = 5000;
  const REVEALED_SEEN = "revealed\n";
  const seenPainted = new WeakMap();
  const SEEN_FLUSH_MS = 1000;
  const cardMarks = {last: Promise.resolve(), sent: new Set(), restored: new Set(), asked: new Set(), before: new Set(), fine: new Set()};

  /**
   * @param {string[]} hashes the hunk hashes of one file.
   * @returns {string} its MatchSeen.shownOf() state: what the hub kept (cardMarks.before) shows as a hint only, as
   * every gate asks matchView.seenHunks, the hashes opened in this window.
   */
  const seenShown = (hashes) => MatchSeen.shownOf(hashes, matchView.seenHunks, cardMarks.before);

  /**
   * @param {object} card a Match card with hunks (path to hunk hashes).
   * @param {string[]} record the hunk hashes of a file the operator now has on screen, [] to only ask.
   * Counts them seen at once and repaints; the hub hears every hash not yet kept for this card in one write
   * (seenFlush()): right after the draw while the card was never asked (cardMarks.asked, by cardKey()), else at most once
   * per SEEN_FLUSH_MS; hashes still waiting for another card go first, at once.
   */
  function seenSync(card, record) {
    if (matchView.seenCard && matchView.seenCard.id !== card.id && matchView.seenPending.size) {
      window.clearTimeout(matchView.seenTimer);
      seenFlush();
    }
    record.filter((hash) => !cardMarks.sent.has(`${card.id}\n${hash}`)).forEach((hash) => matchView.seenPending.add(hash));
    record.forEach((hash) => matchView.seenHunks.add(hash));
    matchView.seenCard = card;
    seenPaint();
    const asked = cardMarks.asked.has(cardKey(card));
    if (!matchView.seenTimer && (matchView.seenPending.size || !asked)) {
      matchView.seenTimer = window.setTimeout(seenFlush, asked ? SEEN_FLUSH_MS : 0);
    }
  }

  async function seenFlush() {
    const card = matchView.seenCard;
    const key = cardKey(card);
    const record = [...matchView.seenPending].filter((hash) => HUB_HASH.test(hash));
    const ask = cardMarks.asked.has(key) ? [] : MatchSeen.allOf(card);
    cardMarks.asked.add(key);
    Object.assign(matchView, {seenTimer: 0, seenPending: new Set()});
    const [seen, marks] = await Promise.all([seenAsk(record, ask), marksAsk(card, record, MatchSeen.SEEN, ask)]);
    if (marks) {
      record.forEach((hash) => cardMarks.sent.add(`${card.id}\n${hash}`));
    }
    if (!seen || !marks) {
      cardMarks.asked.delete(key);
    }
    [...(seen || []), ...(marks ? marks.seen : [])].forEach((hash) => cardMarks.before.add(hash));
    if (seen || marks) {
      if (marks) {
        verdictsBack(card, marks.verdicts);
      }
      seenPaint();
    }
  }

  /**
   * @param {object} card a Match card.
   * @param {string[]} record hunk hashes of its files that take verdict; a page-only fingerprint is never sent.
   * @param {string} verdict MatchSeen.SEEN, fine, flag or "" as seen.HunkMarks.mark() takes it.
   * @param {string[]} ask hunk hashes whose marks the page wants.
   * @returns {Promise<object|null>} the hub's marks of the card among ask, {seen, verdicts}, null when it did not answer,
   * after a toast naming why; each call waits for the one before, so the hub takes the marks in the order they were set,
   * and sends record and ask in parts of at most MARKS_ASK hashes (seen.OPENED_ASK).
   */
  function marksAsk(card, record, verdict, ask) {
    const own = record.filter((hash) => HUB_HASH.test(hash));
    const part = (list, index) => list.slice(index * MARKS_ASK, (index + 1) * MARKS_ASK);
    const parts = Array.from({length: Math.max(1, Math.ceil(Math.max(own.length, ask.length) / MARKS_ASK))}, (_, index) => ({card: card.id, record: part(own, index), verdict, ask: part(ask, index)}));
    const sent = cardMarks.last.then(() => Promise.all(parts.map((body) => sendJson(MARKS_ROUTE, body))));
    cardMarks.last = sent;
    return sent.then((results) => {
      const failed = results.find((result) => !(result.ok && result.data && Array.isArray(result.data.seen) && Boolean(result.data.verdicts) && typeof result.data.verdicts === "object"));
      if (failed) {
        toast("Review marks not kept", fail(failed), false);
        return null;
      }
      return {seen: results.flatMap((result) => result.data.seen), verdicts: Object.assign({}, ...results.map((result) => result.data.verdicts))};
    });
  }

  /**
   * @param {object} card a Match card.
   * @param {string[]} paths files of it whose verdict just changed in this page (judgeFiles()).
   * @param {string} verdict fine or flag, "" taken back; the hub keeps it on each hunk of those files,
   * cardMarks.fine the hunks judged fine in this window.
   */
  function markVerdicts(card, paths, verdict) {
    const record = (card.files || []).filter((file) => paths.includes(file.path)).flatMap((file) => MatchSeen.hashesOf(card, file) || []);
    record.forEach((hash) => (verdict === "fine" ? cardMarks.fine.add(hash) : cardMarks.fine.delete(hash)));
    if (record.length) {
      marksAsk(card, record, verdict, []);
    }
  }

  /**
   * @param {object} card a Match card, its marks just come from the hub.
   * @param {Object<string, string>} verdicts the verdicts the hub keeps for it by hunk hash.
   * Once per card and hash (cardKey()), gives each file this page has not judged the verdict all its hunks hold
   * (MatchSeen.fileVerdicts()) and redraws its open detail view; a later answer never overrides a verdict set or taken
   * back in this page. A flag always comes back, as it only holds; fine comes back for a hunk judged fine in this
   * window (cardMarks.fine), so a card sent again keeps it and a reload does not.
   */
  function verdictsBack(card, verdicts) {
    if (cardMarks.restored.has(cardKey(card))) {
      return;
    }
    cardMarks.restored.add(cardKey(card));
    const judged = judgedOf(card);
    const own = Object.fromEntries(Object.entries(verdicts).filter(([hash, verdict]) => verdict !== "fine" || cardMarks.fine.has(hash)));
    const found = MatchSeen.fileVerdicts(card, own).filter(([path]) => !judged.has(path));
    found.forEach(([path, verdict]) => judged.set(path, verdict));
    if (found.length && focusedOn(card)) {
      drawMatch(true);
    }
  }

  /**
   * @param {object} card a Match card.
   * @param {object} file one of its files.
   * @returns {string|undefined} the clear patch the operator's passkey revealed for one of its own files in this page
   * (revealFiles()), undefined while none.
   */
  const revealedPatch = (card, file) => (file.pr ? undefined : (diffView.revealed.get(matchOpenKey(card)) || new Map()).get(file.path));

  /**
   * @param {object} card a Match card.
   * @returns {object} the card as the seen check reads it (246, decision 6): each own file revealed in this page holds
   * one page-only fingerprint of its clear text (REVEALED_SEEN) in place of the hashes of its masked hunks; seenFlush()
   * never sends it.
   */
  function matchSeenView(card) {
    const clear = (card.files || []).filter((file) => revealedPatch(card, file) !== undefined);
    return clear.length ? {...card, hunks: {...card.hunks, ...Object.fromEntries(clear.map((file) => [file.path, [`${REVEALED_SEEN}${matchOpenKey(card)}\n${file.path}`]]))}} : card;
  }

  /**
   * @param {object} card a Match card.
   * @param {object} file one of its files.
   * @returns {boolean} whether its page draws its patch: the detail view draws every file open, Files only too (321),
   * so the page shows it while the file is in the Diff view (diffShown()).
   */
  const patchShown = (card, file) => diffShown(card, file);

  /**
   * @param {object} card the focused front card, its focus page just scrolled into view.
   * Counts the file of that page opened (markOpened(), own files only) and its hunks seen (seenSync()) while the page
   * draws its patch (patchShown()); a pull request file the card cannot show (prUnshown()) and the summary page count
   * nothing, but the dots of a fresh draw take their marks (seenPaint()).
   */
  function focusSeen(card) {
    const file = (card.files || [])[matchView.focus.page];
    if (!file || !patchShown(card, file)) {
      seenPaint();
      return;
    }
    if (!file.pr) {
      markOpened(matchOpenKey(card), file.path);
    }
    if (fileHunks(card, file) && !prUnshown(file)) {
      seenSync(card, fileHunks(card, file));
    }
  }

  /**
   * @param {object} card a Match card.
   * @param {object} file one of its own files, its Diff or File view just switched (fileModes()).
   * Counts the file as focusSeen() does while it is the focused page of a visible page.
   */
  function viewSeen(card, file) {
    const page = focusedOn(card) ? (card.files || [])[matchView.focus.page] : null;
    if (page && !page.pr && page.path === file.path && document.visibilityState === "visible") {
      focusSeen(card);
    }
  }

  function seenPaint() {
    document.querySelectorAll("#main .match-file[data-hunks]").forEach((block) => {
      const hashes = JSON.parse(block.dataset.hunks);
      const shown = seenShown(hashes);
      const fresh = new Set(shown === MatchSeen.PARTIAL ? MatchSeen.fresh(hashes, MatchSeen.known(matchView.seenHunks, cardMarks.before)) : []);
      const painted = `${shown} ${[...fresh]}`;
      if (seenPainted.get(block) === painted) {
        return;
      }
      seenPainted.set(block, painted);
      block.querySelectorAll(":scope > summary .file-seen").forEach((mark) => seenMark(mark, shown));
      block.querySelectorAll("tr.hunk").forEach((row, index) => row.toggleAttribute("data-fresh", fresh.has(index)));
    });
    document.querySelectorAll("#main .match-dot[data-path]").forEach((dot) => {
      const shown = seenShown(JSON.parse(dot.dataset.hunks));
      if (seenPainted.get(dot) !== shown) {
        seenPainted.set(dot, shown);
        seenMark(dot, shown);
      }
    });
    syncFrontAccept();
  }

  /**
   * @param {HTMLElement} node a file's seen mark (.file-seen) or its focus dot (.match-dot).
   * @param {string} shown its MatchSeen state; the mark takes its glyph and words, the dot its words after its own label.
   */
  function seenMark(node, shown) {
    const [glyph, words] = MatchSeen.MARKS[shown];
    node.dataset.seen = shown;
    if (node.classList.contains("file-seen")) {
      node.textContent = glyph;
      node.setAttribute("aria-label", words);
      node.dataset.tip = words;
    } else {
      node.dataset.tip = `${node.getAttribute("aria-label")} · ${words}`;
    }
  }
