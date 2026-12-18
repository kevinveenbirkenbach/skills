  const HUB_HASH = /^[0-9a-f]{64}$/;
  const REVEALED_SEEN = "revealed\n";

  /**
   * @param {object} card a Match card with hunks (path to hunk hashes).
   * @param {string[]} record the hunk hashes of a file the operator now has on screen, [] to only ask.
   * Counts them seen at once and repaints in the next frame (seenPaint()); the hub hears every hash recorded since its last write and is asked for every
   * hunk of the card in one write after the draw (seenFlush()).
   */
  function seenSync(card, record) {
    record.filter((hash) => !matchView.seenHunks.has(hash)).forEach((hash) => matchView.seenPending.add(hash));
    record.forEach((hash) => matchView.seenHunks.add(hash));
    matchView.seenCard = card;
    seenPaint();
    matchView.seenTimer = matchView.seenTimer || window.setTimeout(seenFlush, 0);
  }

  async function seenFlush() {
    const card = matchView.seenCard;
    const record = [...matchView.seenPending].filter((hash) => HUB_HASH.test(hash));
    Object.assign(matchView, {seenTimer: 0, seenPending: new Set()});
    const seen = await seenAsk(record, MatchSeen.allOf(card));
    if (seen) {
      seen.forEach((hash) => matchView.seenHunks.add(hash));
      openedFrom(matchOpenKey(card), card.hunks, matchView.seenHunks);
      seenPaint();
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
   * nothing.
   */
  function focusSeen(card) {
    const file = (card.files || [])[matchView.focus.page];
    if (!file || !patchShown(card, file)) {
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

  /**
   * Repaints the seen marks once in the next frame (seenRepaint()), however many seenSync() calls came before it: a held
   * D on a card of many large files repainted every mark of the stream on each key repeat and fell behind the repeat.
   */
  function seenPaint() {
    matchView.seenFrame = matchView.seenFrame || window.requestAnimationFrame(seenRepaint);
  }

  /**
   * Paints each seen mark, focus dot and fresh hunk row whose MatchSeen state changed, then the front card's Accept; a
   * block whose state stays whole or unseen keeps its rows untouched, since only a partly new one marks fresh rows.
   */
  function seenRepaint() {
    matchView.seenFrame = 0;
    document.querySelectorAll("#main .match-file[data-hunks]").forEach((block) => {
      const hashes = JSON.parse(block.dataset.hunks);
      const shown = MatchSeen.stateOf(hashes, matchView.seenHunks);
      const mark = block.querySelector(":scope > summary .file-seen");
      const was = mark ? mark.dataset.seen : MatchSeen.PARTIAL;
      if (mark) {
        seenMark(mark, shown);
      }
      if (shown === MatchSeen.PARTIAL || was === MatchSeen.PARTIAL) {
        const fresh = new Set(shown === MatchSeen.PARTIAL ? MatchSeen.fresh(hashes, matchView.seenHunks) : []);
        block.querySelectorAll("tr.hunk").forEach((row, index) => row.toggleAttribute("data-fresh", fresh.has(index)));
      }
    });
    document.querySelectorAll("#main .match-dot[data-path]").forEach((dot) => seenMark(dot, MatchSeen.stateOf(JSON.parse(dot.dataset.hunks), matchView.seenHunks)));
    syncFrontAccept();
  }

  /**
   * @param {HTMLElement} node a file's seen mark (.file-seen) or its focus dot (.match-dot).
   * @param {string} shown its MatchSeen state; the mark takes its glyph and words, the dot its words after its own label,
   * a node already in that state stays untouched.
   */
  function seenMark(node, shown) {
    if (node.dataset.seen === shown) {
      return;
    }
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
