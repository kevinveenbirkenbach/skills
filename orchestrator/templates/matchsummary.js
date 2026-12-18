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
   * @param {string|undefined} move accept, reject, later or fine, as matchKey() reads the key on the summary page.
   * @param {object} card the focused card.
   * @param {boolean} repeat whether the keydown repeats a held key.
   * @returns {boolean} whether the summary page took the move (246): Space accepts on a fresh press only, A rejects, Q
   * and PageDown skip to the next card, D (held too) stops there and leaves the card undecided; on a file page every
   * key stays with focusMoveKey().
   */
  function summaryKey(move, card, repeat) {
    if (!onSummary(card) || !["accept", "reject", "later", "fine"].includes(move)) {
      return false;
    }
    const run = move === "fine" || (move === "accept" && repeat) ? null : summaryActs(card)[move];
    if (run) {
      run();
    }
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
