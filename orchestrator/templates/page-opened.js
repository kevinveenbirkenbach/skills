  /**
   * @param {string} key the diffKey() of the review, or its Match card's matchOpenKey().
   * @param {string} path a file of its diff that shows open. Records it as opened in this page and updates every Grant
   * gate; across a reload the hub's seen memory alone brings it back (openedFrom()).
   */
  function markOpened(key, path) {
    diffView.opened.add(`${key}\n${path}`);
    openedMarks(document);
    diffView.gates.forEach((gate) => gate());
  }

  /**
   * @param {string} key the diffKey() of a review, or a Match card's matchOpenKey().
   * @param {Object} hunks per path of its diff the hub's hunk hashes (seen.hunks_of()).
   * @param {Set<string>} seen the hunk hashes the hub says the signed-in operator opened in the Match detail view.
   * Counts every file whose hunks are all seen as opened, so a reload or another card with the same diff keeps it
   * opened (321); a file with a new hunk stays closed.
   */
  function openedFrom(key, hunks, seen) {
    const fresh = Object.entries(hunks).filter(([path, hashes]) => Array.isArray(hashes) && hashes.length && hashes.every((hash) => seen.has(hash)) && !diffView.opened.has(`${key}\n${path}`));
    fresh.forEach(([path]) => diffView.opened.add(`${key}\n${path}`));
    if (fresh.length) {
      openedMarks(document);
      diffView.gates.forEach((gate) => gate());
    }
  }

  const seenStore = {kept: null};

  /**
   * @param {string[]} record hunk hashes the operator opened; sent only once the hub answered that it keeps marks
   * (seenStore.kept, true under sign-on only, 321 decision 4), else they stay in this page.
   * @param {string[]} ask hunk hashes whose marks the page wants.
   * @returns {Promise<string[]|null>} the hashes of ask the hub holds for the operator, null when it did not answer.
   */
  async function seenAsk(record, ask) {
    const result = await sendJson(OPENED_ROUTE, {record: seenStore.kept ? record : [], ask});
    if (!result.ok || !result.data || !Array.isArray(result.data.seen)) {
      return null;
    }
    const first = seenStore.kept === null;
    seenStore.kept = result.data.kept === true;
    return first && seenStore.kept && record.length ? seenAsk(record, ask) : result.data.seen;
  }

  /**
   * @param {string} key the diffKey() of a review whose diff just loaded.
   * @param {Object} hunks its hunk hashes per path, as the hub sent them with the diff; kept for recordOpened().
   * @returns {Promise<void>} settled once the hub answered which of them the operator has seen (openedFrom()); a refused
   * or failed ask leaves every file to open.
   */
  async function askOpened(key, hunks) {
    diffView.hunks.set(key, hunks);
    const seen = await seenAsk([], [...new Set(Object.values(hunks).flat())]);
    if (seen) {
      openedFrom(key, hunks, new Set(seen));
    }
  }

  /**
   * @param {string} key the diffKey() of a review.
   * @param {string} path a file of its diff the operator opened in the review sheet. Counts it opened (markOpened()) and,
   * once per page, records its hunk hashes in the hub's seen memory as the Match detail view does (321), so Grant and
   * Match still know it after a reload; a file without hunk hashes (askOpened() never ran for key) stays in this page.
   */
  function recordOpened(key, path) {
    markOpened(key, path);
    const hashes = (diffView.hunks.get(key) || {})[path];
    const id = `${key}\n${path}`;
    if (Array.isArray(hashes) && hashes.length && !diffView.recorded.has(id)) {
      diffView.recorded.add(id);
      seenAsk(hashes, []);
    }
  }

  const OPENED_MARK = "✅";
  const UNOPENED_MARK = "⬜";
  const OPENED_WORDS = "Opened: you have seen this file";
  const UNOPENED_WORDS = "Not opened yet: Accept opens it for you first";

  /**
   * @param {ParentNode} scope the document, or a file block not yet in it.
   * Turns each ⬜ (.file-opened) in scope whose key and path markOpened() recorded into ✅.
   */
  function openedMarks(scope) {
    scope.querySelectorAll(".file-opened[data-opened='no']").forEach((mark) => {
      if (diffView.opened.has(`${mark.dataset.openKey}\n${mark.dataset.openPath}`)) {
        mark.dataset.opened = "yes";
        mark.textContent = OPENED_MARK;
        mark.dataset.tip = OPENED_WORDS;
        mark.setAttribute("aria-label", OPENED_WORDS);
      }
    });
  }
