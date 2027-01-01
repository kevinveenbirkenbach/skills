  const LIVE_CHECKS_AGAIN_MS = 1500;
  const LIVE_CHECKS_WAIT_S = 45;
  const LIVE_CHECKS_WORDS = [["green", "passed", "bi-check-circle"], ["skipped", "skipped", "bi-dash-circle"], ["running", "running", "bi-hourglass-split"], ["red", "failed", "bi-x-circle"]];
  const liveChecks = {card: "", deck: null, pulls: [], strip: null, asked: 0, rows: {}, fault: ""};

  /**
   * @param {Object|undefined} row what the hub holds of a pull request (/api/checks), undefined before the first reading.
   * @returns {string} what the time beside the numbers says: read at the opening of this card, being read, or how old
   * the numbers are because GitHub or the host runner did not answer.
   */
  function liveChecksState(row) {
    const answered = Boolean(row) && liveChecks.asked > 0 && row.tried >= liveChecks.asked;
    const late = nowSeconds() - liveChecks.asked > LIVE_CHECKS_WAIT_S;
    const fault = liveChecks.fault || (answered ? row.error && `GitHub gave no answer (${row.error})` : liveChecks.asked && late ? "the host runner did not answer" : "");
    if (!fault) {
      return answered ? `read at ${clockSeconds(row.t)}` : "reading now …";
    }
    return row && row.t ? `${fault}; numbers of ${clockSeconds(row.t)}, ${ago(row.t)}` : `${fault}; no numbers yet`;
  }

  const clockSeconds = (epoch) => stampOf(epoch).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit"});

  /**
   * @param {string} pull "owner/repo#7".
   * @returns {HTMLElement} its line: the pull request, its checks as last read and how fresh they are.
   */
  function liveChecksLine(pull) {
    const row = liveChecks.rows[pull];
    const state = liveChecksState(row);
    const counted = Boolean(row) && row.t > 0;
    const numbers = !counted ? [] : LIVE_CHECKS_WORDS.some(([key]) => row[key]) ? LIVE_CHECKS_WORDS.filter(([key]) => row[key]).map(([key, word, glyph]) => h("span", {class: "live-checks-count", "data-count": key}, icon(glyph), `${row[key]} ${word}`)) : [h("span", {class: "muted"}, "no check ran")];
    const fresh = state.startsWith("read at ");
    const time = h("span", {class: "live-checks-time"}, fresh || state.startsWith("reading") ? null : icon("bi-exclamation-triangle"), state);
    FullText.tip(time, "The checks of the newest commit, read on GitHub when you opened this card");
    return h("li", {class: "live-checks-line", "data-pull": pull, "data-fresh": String(fresh)},
      h("a", {class: "match-pr-diff-link", href: `https://github.com/${pull.replace("#", "/pull/")}/checks`, target: "_blank", rel: "noopener noreferrer", ...named(`Checks of ${pull}`, `Open the checks of ${pull} on GitHub (new tab)`)}, icon("bi-github"), h("span", {}, pull)),
      ...numbers, time);
  }

  function paintLiveChecks() {
    if (liveChecks.strip) {
      liveChecks.strip.replaceChildren(...liveChecks.pulls.map(liveChecksLine));
    }
  }

  /**
   * @param {string} card the id of the opened card. Its checks of now are painted as they come, until each pull
   *   request was tried after the opening, LIVE_CHECKS_WAIT_S are over or another card stands in front.
   */
  async function readLiveChecks(card) {
    const asked = await sendJson("/api/checks/want", {pulls: liveChecks.pulls});
    if (liveChecks.card !== card) {
      return;
    }
    liveChecks.asked = asked.ok ? asked.data.asked : 0;
    liveChecks.fault = asked.ok ? "" : "the hub did not take the question";
    const since = nowSeconds();
    while (asked.ok && liveChecks.card === card) {
      const found = await getJson("/api/checks");
      if (liveChecks.card !== card) {
        return;
      }
      liveChecks.rows = found.ok ? found.data.checks : liveChecks.rows;
      paintLiveChecks();
      if (liveChecks.pulls.every((pull) => liveChecks.rows[pull] && liveChecks.rows[pull].tried >= liveChecks.asked) || nowSeconds() - since > LIVE_CHECKS_WAIT_S + 5) {
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, LIVE_CHECKS_AGAIN_MS));
    }
    paintLiveChecks();
  }

  /**
   * @param {Object} card the card in front.
   * @returns {HTMLElement|null} the checks of every pull request it merges (card.merges) as they are now: an opening, by
   * a card that came to the front or a deck that is shown again (matchView.dom), reads them anew; null for a card that merges none.
   */
  function liveChecksOf(card) {
    const merging = Array.isArray(card.merges) && card.merges.length > 0;
    const opened = merging && (liveChecks.card !== card.id || liveChecks.deck !== matchView.dom);
    liveChecks.card = merging ? card.id : "";
    liveChecks.deck = matchView.dom;
    liveChecks.pulls = merging ? card.merges : [];
    liveChecks.strip = merging ? h("ul", {class: "live-checks", "aria-label": "Checks now", "aria-live": "polite"}) : null;
    if (opened) {
      Object.assign(liveChecks, {asked: 0, fault: ""});
      readLiveChecks(card.id);
    }
    paintLiveChecks();
    return liveChecks.strip;
  }
