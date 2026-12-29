  /**
   * @param {object} card a card as /api/match serves it.
   * @param {string} stamp its greyStamp().
   * @returns {?Element} the note "in CLI · N min" under a RUNNING or QUEUED stamp that a CLI mark set (blocked_by "cli",
   * its age from cli_since, 263), else null.
   */
  const cliNote = (card, stamp) => {
    const found = stamp === "running" || stamp === "queued" ? CliStamp.of({...card, cli_state: stamp}, nowSeconds()) : null;
    return found ? h("small", {class: "match-stamp-note", title: found.label}, found.note) : null;
  };

  const RETRY_SIGN = "/api/match/retry/sign";
  const RETRY = "/api/match/retry";
  const FADE_OUT_MS = 600;
  const progressSeen = new Map();

  /**
   * @param {object} card an approved card whose handed row runs (card.progress, 383), greyed with its stamp.
   * @param {string} stamp its greyStamp(): handed (APPROVED), running, done or failed.
   * @returns {Element} the stamp on the card itself: RUNNING with its elapsed time ticking, DONE with the result, which
   * fades with the card about ProgressStamp.FADE_MS after it first showed, FAILED red with the last output lines and
   * Retry, which asks for the passkey again (retryRun()).
   */
  function progressStamp(card, stamp) {
    const words = () => ProgressStamp.note(card, stamp, nowSeconds());
    const noted = h("small", {class: "match-stamp-note"}, words());
    const failed = stamp === "failed";
    const retry = failed ? h("button", {type: "button", class: "btn small match-retry", "data-tone": "bad", ...named("Retry", "Retry: run it again; a new run is a new action, so your passkey signs it again"), on: {click: () => retryRun(card)}}, icon("bi-arrow-clockwise"), "Retry") : null;
    const tail = failed && card.progress.tail ? h("pre", {class: "match-stamp-tail"}, revealedLines(card.progress.tail)) : null;
    const shown = h("span", {class: "match-stamp", "data-stamp": stamp, "data-progress": stamp, role: "status", "aria-label": [MATCH_STAMPS[stamp], words()].filter(Boolean).join(" · ")}, MATCH_STAMPS[stamp], words() ? noted : null, stamp === "running" ? rowAwaited(card.ref) : null, tail, retry);
    const tick = () => {
      if (shown.isConnected) {
        noted.textContent = words();
        window.setTimeout(tick, 1000);
      }
    };
    if (stamp === "running") {
      window.setTimeout(tick, 1000);
    }
    const left = stamp === ProgressStamp.DONE ? ProgressStamp.next([card], progressSeen, Date.now()) : null;
    if (left !== null) {
      window.setTimeout(() => {
        const article = shown.closest(".match-card");
        if (article) {
          article.dataset.fading = "true";
        }
      }, Math.max(0, left - FADE_OUT_MS));
    }
    return shown;
  }

  /**
   * @param {object} card an approved card whose handed row failed.
   * Sends the retry only under a new passkey signature over ProgressStamp.retryItems(); a cancelled passkey sends
   * nothing.
   */
  async function retryRun(card) {
    const label = `Retry: ${card.title}`;
    const signed = await signedProof(RETRY_SIGN, {card: card.id}, label, undefined, ProgressStamp.retryItems(card, SignItems.items));
    if (!signed) {
      return;
    }
    const result = await sendJson(RETRY, {card: card.id, proof: signed.proof});
    toast(result.ok ? "Retry started" : "Retry refused", result.ok ? [result.data.outcome] : fail(result), result.ok);
    fetchMatch();
  }

  /**
   * @param {?number} left the milliseconds until the next DONE card fades (ProgressStamp.next()), null for none.
   * Takes that card off the deck once its time is up and redraws.
   */
  function fadeDone(left) {
    if (left === null) {
      return;
    }
    window.setTimeout(() => {
      if (matchView.cards) {
        matchView.cards = ProgressStamp.kept(matchView.cards, progressSeen, Date.now());
        drawMatch(true);
      }
    }, left);
  }
