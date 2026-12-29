  /**
   * @param {string} key the diffKey() of the review, or its Match card's matchOpenKey().
   * @param {string} path a file of its diff that shows open. Records it as opened in this page and updates every Grant
   * gate; a reload starts without it, as only what was opened in this window counts (321 decision 10).
   */
  function markOpened(key, path) {
    diffView.opened.add(`${key}\n${path}`);
    openedMarks(document);
    diffView.gates.forEach((gate) => gate());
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
   * @param {string} key the diffKey() of a review.
   * @param {string} path a file of its diff the operator opened in the review sheet. Counts it opened (markOpened()) and,
   * once per page, records its hunk hashes in the hub's seen memory as the Match detail view does (321), so
   * Match shows it as opened before after a reload; a file without hunk hashes (diffView.hunks) stays in this page.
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
