  const DIFF_TONES = {A: "ok", M: "info", D: "bad", R: "violet", B: "neutral"};
  const HIDDEN_NOTES = new Set(["masked", "content withheld"]);
  const LINE_NOTES_GO = "Your line comments go to the requesting agent with Deny as a call. A blocker keeps Grant grey; after Grant each follow-up becomes a register task with one call, feedback goes as a post.";
  const LINE_JOIN = ";\n";
  const OPENED_ROUTE = "/api/match/opened";

  const diffView = {cache: new Map(), seen: new Map(), whole: new Map(), verdicts: new Map(), folds: new Map(), opened: new Set(), hunks: new Map(), recorded: new Set(), gates: new Set(), unfolded: new Set(), revealed: new Map(), marks: new Map(), markSeq: 0, drafts: new Map(), typing: null, version: 0, float: null, picked: null, timer: 0, hit: null};
  const revealedOf = (item) => diffView.revealed.get(diffKey(item)) || new Map();
  const hiddenFile = (item, file) => HIDDEN_NOTES.has(file.note) && !revealedOf(item).has(file.path);
  const lineMarksOf = (ref) => diffView.marks.get(ref) || [];
  const lineSpanOf = (mark) => `${mark.path}:${mark.from === mark.until ? mark.from : `${mark.from}-${mark.until}`}`;

  const lineNoteOf = (mark) => `${lineSpanOf(mark)}: ${mark.comment}`;

  /**
   * @param {string} ref the keyOf() of an inbox item.
   * @param {string} [kind] one of LineKinds.NAMES: only its comments; every comment without.
   * @returns {string} its line comments as "path:line: comment" in the order they were set, joined by LINE_JOIN so they
   * stay apart once a denial folds the lines into one; "" without one.
   */
  const lineNotes = (ref, kind) => (kind ? LineKinds.ofKind(lineMarksOf(ref), kind) : lineMarksOf(ref)).map(lineNoteOf).join(LINE_JOIN);

  /**
   * @param {string} ref the keyOf() of an inbox item.
   * @param {Object[]} marks its line comments [{path, from, until, comment, kind}]; empty forgets them. Every Grant gate
   * reads them again.
   */
  function setLineMarks(ref, marks) {
    if (marks.length) {
      diffView.marks.set(ref, marks);
    } else {
      diffView.marks.delete(ref);
    }
    diffView.version += 1;
    diffView.gates.forEach((gate) => gate());
    drawInbox();
    drawStream();
    repaintReview();
  }

  /**
   * @param {Object} span the lines of a comment: {ref, path, from, until}.
   * @param {Object|null} mark the saved mark the draft edits, null for a new comment.
   * @returns {string} the key of the draft in diffView.drafts: one per span for a new comment, one per mark for an edit.
   */
  const lineDraftKey = (span, mark) => `${span.ref}|${mark ? `mark:${mark.id}` : `line:${lineSpanOf(span)}`}`;

  /**
   * @param {string} ref the keyOf() of an inbox item.
   * @param {Object} mark one of its line comments: it leaves the item, and with it an open edit of it.
   */
  function dropLineMark(ref, mark) {
    diffView.drafts.delete(lineDraftKey({ref}, mark));
    setLineMarks(ref, lineMarksOf(ref).filter((one) => one !== mark));
  }

  /**
   * @param {Object[]} marks the line comments of one item.
   * @param {Object} draft the draft to save: path, from, until, kind and mark, the id of the mark it edits or null.
   * @param {string} comment the trimmed text as sent.
   * @returns {Object[]} LineKinds.saved(): an edit takes the text and kind in place; a new comment comes last.
   */
  function savedLineMarks(marks, draft, comment) {
    diffView.markSeq += 1;
    return LineKinds.saved(marks, draft, comment, diffView.markSeq, {path: draft.path, from: draft.from, until: draft.until});
  }

  /**
   * @param {Object} draft a comment draft or the plain fields of one; a click sets its kind.
   * @returns {HTMLElement} the [Blocker | Follow-up | Feedback] switch of a comment field, the draft's kind pressed.
   */
  function lineKindSwitch(draft) {
    const box = h("div", {class: "segmented line-kinds", role: "group", "aria-label": "Comment kind"});
    const press = () => box.querySelectorAll("button").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.kind === LineKinds.kindOf(draft))));
    box.append(...LineKinds.NAMES.map((kind) => h("button", {type: "button", "data-kind": kind, ...named(LineKinds.KINDS[kind].label, LineKinds.KINDS[kind].hint), on: {click: () => {
      draft.kind = kind;
      press();
    }}}, LineKinds.KINDS[kind].label)));
    press();
    return box;
  }

  /**
   * @param {Object} mark a saved line comment.
   * @returns {HTMLElement} the chip of its kind: red Blocker, amber Follow-up or grey Feedback.
   */
  function lineKindChip(mark) {
    const kind = LineKinds.kindOf(mark);
    const found = LineKinds.KINDS[kind];
    return h("span", {class: "pill line-kind", "data-kind": kind, "data-tone": found.tone, title: found.hint}, found.label);
  }

  /**
   * @param {Object} span the lines to comment: {ref, path, from, until}.
   * @param {Object|null} mark the saved mark to edit, its text and kind in the field; null for a new comment.
   * Opens the review modal's comment field of the span or mark, or focuses it when its draft is open already.
   */
  function openLineDraft(span, mark) {
    const key = lineDraftKey(span, mark);
    if (!diffView.drafts.has(key)) {
      const text = mark ? mark.comment : "";
      diffView.drafts.set(key, {key, ref: span.ref, path: span.path, from: span.from, until: span.until, mark: mark ? mark.id : null, kind: LineKinds.kindOf(mark), text, start: text.length, end: text.length, picks: []});
    }
    diffView.typing = key;
    repaintReview();
    const words = reviewDom ? [...reviewDom.diff.querySelectorAll("textarea[data-draft]")].find((node) => node.dataset.draft === key) : undefined;
    if (words && document.activeElement !== words) {
      words.closest(REVIEW_FILE).open = true;
      words.focus();
    }
  }

  /**
   * @param {Object} draft an open draft of diffView.drafts.
   * @param {number} columns the column count of its table.
   * @returns {HTMLElement} the review modal's comment field of the draft, built the same again on every redraw.
   */
  function lineDraftField(draft, columns) {
    const words = draftWords(draft, {class: "field", rows: 3, maxlength: OTHER_LIMIT, "aria-label": `Comment on ${lineSpanOf(draft)}`, placeholder: "Comment on these lines", "data-skills": ""});
    const field = h("tr", {class: "match-comment", "data-draft": draft.key});
    const save = h("button", {type: "button", class: "btn small primary", ...named("Save comment", LINE_NOTES_GO), on: {click: () => {
      const comment = mentionWire(words).trim();
      if (!comment) {
        words.focus();
        return;
      }
      diffView.drafts.delete(draft.key);
      setLineMarks(draft.ref, savedLineMarks(lineMarksOf(draft.ref), draft, comment));
      answerKeep("comment", comment);
    }}}, icon("bi-bookmark-fill"), "Save");
    const cancel = btn("Cancel", "btn small ghost", () => {
      diffView.drafts.delete(draft.key);
      if (draft.mark === null) {
        vanish(field);
      } else {
        repaintReview();
      }
    });
    field.append(h("td", {colspan: columns}, h("div", {class: "match-comment-box"}, h("code", {}, revealed(lineSpanOf(draft))), lineKindSwitch(draft), answerCloud(words, []), words, h("div", {class: "actions"}, cancel, save))));
    return field;
  }

  /**
   * @param {string} ref the keyOf() of the item the mark belongs to.
   * @param {Object} mark a saved line comment.
   * @param {number} columns the column count of its table.
   * @param {boolean} inline whether the row sits in the review modal, where it gets ✎ edit and 🗑 delete.
   * @returns {HTMLElement} the mark's row under the last line it covers.
   */
  function lineMarkRow(ref, mark, columns, inline) {
    const span = revealed(lineSpanOf(mark));
    const tools = inline ? [h("span", {class: "spacer"}),
      iconBtn("bi-pencil", "Edit comment", "btn small ghost match-mark-edit", () => openLineDraft({...mark, ref}, mark), `Edit the comment on ${span}`),
      iconBtn("bi-trash", "Delete comment", "btn small ghost match-mark-delete", () => dropLineMark(ref, mark), `Delete the comment on ${span}`)] : [];
    return h("tr", {class: "match-mark", "data-line": mark.until}, h("td", {colspan: columns}, h("div", {class: "match-mark-line", title: `Saved comment on ${span}`}, icon("bi-chat-square-text"), lineKindChip(mark), h("span", {class: "match-mark-text"}, revealed(mark.comment)), tools)));
  }

  /**
   * @param {string} ref the keyOf() of the item the rows belong to.
   * @param {string} path the file the rows show.
   * @param {HTMLElement[]} rows its table rows; a code row carries data-line.
   * @param {boolean} inline whether the rows sit in the review modal, which shows the open drafts and edits.
   * @returns {HTMLElement[]} the rows, each commented one marked and its comments and open drafts shown after the last
   * line they cover.
   */
  function withLineMarks(ref, path, rows, inline) {
    const marks = lineMarksOf(ref).filter((mark) => mark.path === path);
    const drafts = inline ? [...diffView.drafts.values()].filter((draft) => draft.ref === ref && draft.path === path) : [];
    const placed = new Set();
    return rows.flatMap((row) => {
      const line = Number(row.dataset.line);
      const fresh = drafts.filter((draft) => draft.mark === null && draft.until === line && !placed.has(draft));
      fresh.forEach((draft) => placed.add(draft));
      const fields = fresh.map((draft) => lineDraftField(draft, row.children.length));
      if (!marks.some((mark) => line >= mark.from && line <= mark.until)) {
        return [row, ...fields];
      }
      row.setAttribute("class", `${row.getAttribute("class") || ""} marked`.trim());
      const here = marks.filter((mark) => mark.until === line && !placed.has(mark));
      here.forEach((mark) => placed.add(mark));
      return [row, ...fields, ...here.map((mark) => {
        const edit = inline ? diffView.drafts.get(lineDraftKey({ref}, mark)) : undefined;
        return edit ? lineDraftField(edit, row.children.length) : lineMarkRow(ref, mark, row.children.length, inline);
      })];
    });
  }

  /**
   * @param {string[]} listed the diffKey() of every review a shown Match card releases (matchRevealKeys()); its clear
   * text stays while the inbox of the state lags behind the Match deck.
   */
  function forgetRevealed(listed) {
    const waiting = new Set(state.inbox.map(keyOf));
    const revealing = new Set([...state.inbox.map(diffKey), ...listed]);
    for (const key of [...diffView.revealed.keys()]) {
      if (!revealing.has(key)) {
        diffView.revealed.delete(key);
      }
    }
    [...diffView.drafts].filter(([, draft]) => !waiting.has(draft.ref)).forEach(([key]) => diffView.drafts.delete(key));
  }

  const REQUEST_GONE = [404, 409];

  /**
   * @param {Object} item the review or ask whose sealed patches are revealed: kind, id and, for a review, the
   * diff_sha256 its diff is drawn under (diffKey()).
   * @param {string[]} paths the masked files to reveal.
   * @returns {Promise<void>} settled once the clear patches are drawn, or a toast says why not: that its request is
   * gone once the hub no longer knows the item or no longer holds it pending (404, 409).
   */
  async function revealFiles(item, paths) {
    const route = `/api/diffs/${item.kind}/${encodeURIComponent(item.id)}/reveal`;
    const label = paths.length === 1 ? `Reveal: ${short(paths[0])}` : `Reveal ${paths.length} files`;
    const gone = (result) => {
      const missing = REQUEST_GONE.includes(result.status);
      if (missing) {
        toast(`${label}: its request is gone`, fail(result), false);
      }
      return missing;
    };
    const signed = await signedProof(`${route}/sign`, {paths}, label, gone, [SignItems.items.reveal(item.kind, item.id, paths)]);
    if (!signed || !signed.proof) {
      return;
    }
    const result = await sendJson(route, {paths, proof: signed.proof});
    if (!result.ok || !result.data) {
      if (!gone(result)) {
        toast(`${label}: not possible`, fail(result), false);
      }
      return;
    }
    diffView.revealed.set(diffKey(item), new Map([...revealedOf(item), ...Object.entries(result.data.patches)]));
    diffView.version += 1;
    diffView.gates.forEach((gate) => gate());
    drawInbox();
    drawStream();
  }

  function revealButton(item, paths, words) {
    const hint = `${words}: your passkey signs the reveal; the clear text stays in this page only and the reveal is logged`;
    return h("button", {type: "button", class: "btn small ghost reveal", ...named(words, hint), on: {click: (event) => {
      event.preventDefault();
      event.stopPropagation();
      revealFiles(item, paths);
    }}}, icon("bi-eye"), words);
  }

  /**
   * @param {Element} body the scrolling element that holds the files.
   * @param {string} selector the files: details elements in reading order.
   * Opens the first closed file once the open file before it ends inside the visible part of body; a file its diff mode
   * folds (data-fold, 182) stays closed and ends the run.
   */
  function openOnScroll(body, selector) {
    const files = [...body.querySelectorAll(selector)];
    const view = body.getBoundingClientRect();
    for (let index = 0; index < files.length - 1; index += 1) {
      const file = files[index];
      if (!file.open) {
        return;
      }
      const next = files[index + 1];
      if (!next.open && !next.hasAttribute("data-fold") && file.getBoundingClientRect().bottom <= view.bottom + 8) {
        next.open = true;
        return;
      }
    }
  }

  /**
   * @param {Object} item a review or ask the page lists.
   * @returns {string} the key its diff is cached under: a review's with the diff_sha256 the listing names, so a changed
   * digest fetches and draws the diff anew instead of the one drawn before.
   */
  const diffKey = (item) => (item.kind === "review" && item.diff_sha256 ? `${keyOf(item)}@${item.diff_sha256}` : keyOf(item));

  /**
   * @param {Object} item a review the page lists.
   * @returns {Array|null} the diff the page drew for it under its listed digest (diffKey()), null when none is loaded.
   */
  const renderedDiff = (item) => {
    const found = diffView.cache.get(diffKey(item));
    return Array.isArray(found) ? found : null;
  };

  function diffOf(item) {
    if (!item || typeof item.diff !== "number" || !["review", "ask"].includes(item.kind)) {
      return null;
    }
    const key = diffKey(item);
    if (!diffView.cache.has(key)) {
      diffView.cache.set(key, "loading");
      fetch(`/api/diffs/${item.kind}/${encodeURIComponent(item.id)}`, {cache: "no-store"})
        .then((response) => (response.ok ? response.json() : {diff: null}))
        .then(async (data) => {
          const diff = Array.isArray(data.diff) ? data.diff : null;
          const signed = diff ? await signedSeen(placeOf(item), diff) : {hunks: {}, whole: new Set()};
          diffView.seen.set(key, signed.hunks);
          diffView.whole.set(key, signed.whole);
          diffView.verdicts.set(key, data.verdicts && typeof data.verdicts === "object" ? data.verdicts : {});
          diffView.folds.set(key, data.folds && typeof data.folds === "object" ? data.folds : {});
          diffView.cache.set(key, diff);
          if (diff && data.hunks && typeof data.hunks === "object") {
            askOpened(key, data.hunks);
          }
        })
        .catch(() => diffView.cache.set(key, null))
        .then(() => {
          diffView.version += 1;
          diffView.gates.forEach((gate) => gate());
          drawInbox();
          drawStream();
          if (typeof repaintReview === "function") {
            repaintReview();
          }
        });
    }
    return diffView.cache.get(key);
  }

  const SEEN_WORDS = "Seen in a grant you signed";
  const SIGNED_HUNKS_KEPT = 5000;
  const FILES_ONLY_WORDS = "Show the diff to grant";
  const unfoldKey = (ref, path, index) => `${ref}\n${path}\n${index}`;

  /**
   * @param {string} key the diffKey() of the item whose diff the page drew.
   * @param {string} path a file of that diff.
   * @returns {number[]|undefined} the hunks of path that this browser signed before (signedSeen()).
   */
  const seenOf = (key, path) => (diffView.seen.get(key) || {})[path];

  /**
   * @param {string} key the diffKey() of the item whose diff the page drew.
   * @param {string} path a file of that diff.
   * @returns {Array|undefined} per hunk of path what another card decided on it, from the hub (231): null or
   * {verdict, at, card, title}. It names when and on which card, and never folds a hunk.
   */
  const verdictsOf = (key, path) => (diffView.verdicts.get(key) || {})[path];

  /**
   * @param {Object|null|undefined} mark a hub verdict on one hunk.
   * @param {string} verdict seen or rejected.
   * @returns {string} "4 Dec 2026, 17:40 on fix(store) …" for a mark of that verdict, "" for any other.
   */
  const verdictWhen = (mark, verdict) => (mark && mark.verdict === verdict && typeof mark.at === "number" ? `${absolute.format(stampOf(mark.at))}${mark.title ? ` on ${mark.title}` : ""}` : "");

  /**
   * @param {Array|undefined} marks hub verdicts on the hunks a fold hides.
   * @returns {string} "Seen" with the time and card of each approval among them, SEEN_WORDS without one.
   */
  function seenWords(marks) {
    const found = [...new Set((marks || []).map((mark) => verdictWhen(mark, "seen")).filter(Boolean))];
    return found.length ? `Seen ${found.join("; ")}` : SEEN_WORDS;
  }

  const OPEN_FOLD = {reason: "", digest: ""};

  /**
   * @param {string} key the diffKey() of the item whose diff the page drew.
   * @param {string} path a file of that diff.
   * @returns {Object} {reason, digest} the hub names for the file (241): why it ships closed, "" when it opens, and the
   * digest its audit rows are kept under.
   */
  const foldsOf = (key, path) => (diffView.folds.get(key) || {})[path] || OPEN_FOLD;

  /**
   * @param {Object} fold DiffModes.fold() of a file.
   * @param {string} closed the reason the hub ships the file closed (foldsOf()), "" for none.
   * @param {boolean} whole whether this browser signed the file's whole patch before.
   * @returns {Object} {mode, reason}: a file the hub closes folds under the hub's reason, Files only kept; a seen fold
   * of a whole signed patch is signed; any other fold keeps the mode and reason of DiffModes.fold().
   */
  function reasonedFold(fold, closed, whole) {
    if (closed) {
      return {mode: fold.mode === "files" ? "files" : "folded", reason: closed};
    }
    return {mode: fold.mode, reason: fold.reason === "seen" && whole ? "signed" : fold.reason};
  }

  /**
   * @param {string} reason a reason of reasonedFold(), "" for none.
   * @param {Array|undefined} marks the hub's verdicts on the file's hunks (verdictsOf()).
   * @param {string} digest the digest the hub keeps the file's audit rows under (foldsOf()).
   * @param {string} path the file.
   * @returns {HTMLElement|null} the one marker of FoldReasons.of() with its fixed text in the tooltip: 🧾 for a seen or
   * signed fold, naming the time and card of the approvals, whose click lists the file's audit rows (openFileAudit());
   * ℹ️ for every other reason; null for "".
   */
  function foldMark(reason, marks, digest, path) {
    const found = FoldReasons.of(reason);
    if (!found) {
      return null;
    }
    if (!found.audited) {
      return h("span", {class: "fold-mark", role: "img", "data-mark": found.reason, ...named(found.text)}, found.mark);
    }
    const words = `${seenWords(marks)}. ${found.text}`;
    return h("button", {type: "button", class: "btn small ghost fold-mark", "data-mark": found.reason, ...named(words), on: {click: (event) => {
      event.preventDefault();
      event.stopPropagation();
      openFileAudit(path, digest);
    }}}, found.mark);
  }

  /**
   * @param {Object} row a row of /api/audit/file.
   * @returns {HTMLElement} its time, action, actor, the first 12 hex digits of the file digest and the card title.
   */
  const fileAuditRow = (row) => h("li", {class: "audit-row", "data-action": row.action},
    h("span", {class: "audit-when"}, absolute.format(stampOf(row.ts))), pill(row.action, row.action === "rejected" ? "bad" : "ok"),
    h("span", {class: "audit-actor"}, revealed(row.actor)), h("code", {class: "audit-item", title: row.digest}, row.digest.slice(0, 12)), row.title ? h("span", {class: "muted"}, revealed(row.title)) : null);

  /**
   * @param {string} path the file whose 🧾 was clicked.
   * @param {string} digest the digest the hub keeps its audit rows under.
   * Opens a sheet with the file's audit rows newest first: actor, time, action and digest.
   */
  async function openFileAudit(path, digest) {
    const list = h("ol", {class: "audit-list fold-audit", "aria-label": `Audit rows of ${revealed(path)}`}, h("li", {class: "muted"}, "…"));
    openSheet(`Audit: ${path}`, list);
    const found = await getJson(`/api/audit/file?digest=${encodeURIComponent(digest)}`);
    const rows = found.ok && found.data ? found.data.rows : null;
    if (rows === null) {
      list.replaceChildren(h("li", {class: "audit-warn", role: "alert"}, found.text.slice(0, 200) || "The audit rows did not load."));
      return;
    }
    list.replaceChildren(...(rows.length ? rows.map(fileAuditRow) : [h("li", {class: "muted"}, "No audit rows for this file yet.")]));
  }

  /**
   * @param {Object} file a drawn diff file.
   * @returns {HTMLElement|null} ⚠️ with its meaning in the tooltip for a risky file (DiffModes.risky()), else null.
   */
  const riskMark = (file) => (DiffModes.risky(file) ? h("span", {class: "fold-mark", role: "img", "data-mark": "risky", ...named(DiffModes.MARKS.risky[1])}, DiffModes.MARKS.risky[0]) : null);

  /**
   * @param {Object} item a review, ask or Match card.
   * @returns {string} the worktree its diff belongs to, which every hunk digest of it binds (hunkDigests()).
   */
  const placeOf = (item) => item.worktree || item.directory || "";

  /**
   * @param {string} place the worktree the diff belongs to (placeOf()).
   * @param {Object[]} diff diff files: path and patch.
   * @returns {Promise<string[][]>} per file the sha256 of each hunk over the place, its path, its @@ line and its lines
   * (Diffs.hunks()), so the same lines elsewhere in the file, the repository or another worktree are another hunk.
   */
  const hunkDigests = (place, diff) => Promise.all(diff.map((file) => Promise.all(Diffs.hunks(file.patch).map((lines) => textDigest(JSON.stringify([place, file.path, ...lines]))))));

  /**
   * @param {string} place the worktree the diff belongs to (placeOf()).
   * @param {Object[]} diff diff files: path, mode and patch.
   * @returns {Promise<string[]>} per file the sha256 over the place, its path, its mode and its whole patch, every hunk.
   */
  const wholeDigests = (place, diff) => Promise.all(diff.map((file) => textDigest(JSON.stringify([place, file.path, "whole", file.mode || "", file.patch || ""]))));

  /**
   * @param {string} place the worktree the diff belongs to (placeOf()).
   * @param {Object[]} diff the diff files the page is about to draw.
   * @returns {Promise<Object>} {hunks, whole} from the digests this browser kept after a grant it signed went through
   * (rememberSigned()): hunks, per path the indexes of its hunks signed before, which only fold for reading; whole, the
   * paths whose whole patch was signed before, which alone spare a file from opening. What the hub says was seen
   * counts for neither.
   */
  async function signedSeen(place, diff) {
    const kept = new Set(stored(STORE.signedHunks, []));
    const [digests, wholes] = await Promise.all([hunkDigests(place, diff), wholeDigests(place, diff)]);
    const hunks = Object.fromEntries(diff.map((file, index) => [file.path, digests[index].flatMap((digest, hunk) => (kept.has(digest) ? [hunk] : []))]).filter(([, found]) => found.length));
    return {hunks, whole: new Set(diff.filter((file, index) => kept.has(wholes[index])).map((file) => file.path))};
  }

  /**
   * @param {string} place the worktree the diff belongs to (placeOf()).
   * @param {Object[]} diff the diff files a grant this browser signed bound, as the page drew them.
   * Keeps their hunk and whole-patch digests, the newest SIGNED_HUNKS_KEPT, for signedSeen().
   */
  async function rememberSigned(place, diff) {
    if (!diff.length) {
      return;
    }
    const fresh = [...(await hunkDigests(place, diff)).flat(), ...(await wholeDigests(place, diff))];
    const kept = stored(STORE.signedHunks, []).filter((digest) => !fresh.includes(digest));
    keep(STORE.signedHunks, [...kept, ...fresh].slice(-SIGNED_HUNKS_KEPT));
  }

  const UNSHOWN_NOTE = "patch not shown";
  const MISSING_WORDS = "Diff too large to review: split the commit";

  const OPAQUE_KINDS = new Set(["png", "jpg", "jpeg", "gif", "webp", "ico", "bmp", "pdf", "woff", "woff2", "ttf", "otf", "mp3", "mp4", "ogg", "wav", "webm"]);

  /**
   * @param {Object} file a drawn diff file.
   * @returns {boolean} whether it may ship as opaque (hub_limits.OPAQUE): status B, mode 100644 and an extension of
   * the fixed list; any other binary file is a file whose patch is missing.
   */
  const opaqueFile = (file) => {
    const name = String(file.path || "").split("/").pop();
    return file.status === "B" && file.mode === "100644" && name.replace(/^\.+/, "").includes(".") && OPAQUE_KINDS.has(name.split(".").pop().toLowerCase());
  };

  /**
   * @param {Object} file a drawn diff file.
   * @returns {boolean} whether its mode turns executable (old => 100755), drawn and opened whether or not it ships a patch.
   */
  const turnsExecutable = (file) => /=> 100755$/.test(String(file.mode || ""));

  const mustOpen = (file) => Boolean(file.patch) || turnsExecutable(file);

  /**
   * @param {Object[]} diff the drawn diff files of a grant.
   * @returns {string[]} the paths of its files that ship no patch to read (staged_diff.unshown_paths()): a status B file
   * that is no opaqueFile(), and a text file with an empty patch and an UNSHOWN note or changed lines without a hidden
   * note, which a reveal shows.
   */
  const patchesMissing = (diff) => diff.filter((file) => (file.status === "B" ? !opaqueFile(file) : !file.patch && (String(file.note || "").startsWith(UNSHOWN_NOTE) || (!HIDDEN_NOTES.has(file.note) && (file.additions || 0) + (file.deletions || 0) > 0)))).map((file) => file.path);

  /**
   * @param {Object} item the review or Match card a grant signs.
   * @param {Object[]} diff its drawn diff files.
   * @returns {boolean} whether the diff mode (182) draws any file that must be opened (mustOpen()) as Files only, so
   * the grant would sign a patch or mode change the page never drew.
   */
  const patchesUndrawn = (item, diff) => diff.some((file) => mustOpen(file) && DiffModes.mode(settings.diffs, DiffModes.kindOf(item), file) === "files");

  const OPEN_WORDS = "Open every file before Grant";

  /**
   * @param {string} key the diffKey() of the review whose diff it is.
   * @param {Object[]} diff its drawn diff files.
   * @param {Set<string>|undefined} whole the paths whose whole patch this browser signed before (signedSeen()).
   * @param {Set<string>} opened the key and path, joined by a newline, of every file opened at least once (markOpened()).
   * @returns {string[]} the paths of its files that must be opened (mustOpen()) and never were, a file whose whole
   * patch and mode this browser signed before excepted.
   */
  const unopenedOf = (key, diff, whole, opened) => diff.filter((file) => mustOpen(file) && !(whole && whole.has(file.path)) && !opened.has(`${key}\n${file.path}`)).map((file) => file.path);

  const MASK = "••••";
  const MASK_TEXT = "▒▒▒▒";
  const REVEAL_WORDS = "Reveal masked code before Grant";
  const DATA_KINDS = new Set(["yml", "yaml", "toml", "ini", "properties", "json"]);
  const SCRIPTED_DATA = new Set(["package.json", "composer.json"]);
  const PLAIN_PAIR = /^\s*["']?[\w.-]+["']?\s*[:=]\s*["']?•{4}["']?\s*,?\s*$/;
  const maskedRow = (row) => row.kind !== "hunk" && (row.text.includes(MASK) || row.text.includes(MASK_TEXT));

  /**
   * @param {Object} file a drawn diff file.
   * @param {Object[]} rows its Diffs.rows().
   * @returns {boolean} whether it is plain data, the only kind of file where a masked secret may stay masked at Grant: a
   * YAML outside .github/workflows and hooks directories, TOML, INI, properties, or JSON other than package.json and
   * composer.json; of mode 100644 and without a "#!" first line, a byte order mark before it included. Every other file,
   * .env and dotfiles included, is code.
   */
  function dataFile(file, rows) {
    const path = String(file.path || "");
    const parts = path.split("/");
    const name = parts[parts.length - 1];
    const kind = name.replace(/^\.+/, "").includes(".") ? name.split(".").pop().toLowerCase() : "";
    const hooked = ["yml", "yaml"].includes(kind) && (path.startsWith(".github/workflows/") || parts.slice(0, -1).includes("hooks"));
    const shebang = rows.some((row) => (row.old === 1 || row.new === 1) && /^﻿?#!/.test(row.text));
    return DATA_KINDS.has(kind) && !hooked && !SCRIPTED_DATA.has(name) && !String(file.mode || "").includes("100755") && !shebang;
  }

  /**
   * @param {Object} file a drawn diff file.
   * @returns {number} its masked blocks that must be revealed before Grant (239 decision 6): every run of masked rows
   * unless the file is plain data (dataFile()) and each row of the run is a plain secret, a KEY=value or key: value line
   * whose key shows and whose value is one token-shaped mask (PLAIN_PAIR takes MASK only, so a MASK_TEXT span never
   * stays masked).
   */
  function maskedBlocks(file) {
    if (file.note !== "masked" || !(String(file.patch || "").includes(MASK) || String(file.patch || "").includes(MASK_TEXT))) {
      return 0;
    }
    const rows = Diffs.rows(file.patch);
    const data = dataFile(file, rows);
    const runs = [];
    rows.forEach((row, at) => {
      if (maskedRow(row)) {
        if (runs.length && runs[runs.length - 1].end === at) {
          runs[runs.length - 1].rows.push(row);
          runs[runs.length - 1].end = at + 1;
        } else {
          runs.push({rows: [row], end: at + 1});
        }
      }
    });
    return runs.filter((run) => !data || run.rows.some((row) => !PLAIN_PAIR.test(row.text))).length;
  }

  /**
   * @param {string} key the diffKey() of the review whose diff it is.
   * @param {Object[]} diff its drawn diff files.
   * @param {Set<string>} revealed the key and path, joined by a newline, of every file revealed in the view (revealedKeys()).
   * @returns {Object[]} {path, blocks} of its files with masked blocks to reveal (maskedBlocks()) that were not revealed.
   */
  const unrevealedOf = (key, diff, revealed) => diff.map((file) => ({path: file.path, blocks: maskedBlocks(file)})).filter((found) => found.blocks && !revealed.has(`${key}\n${found.path}`));

  const blockWords = (unrevealed) => {
    const blocks = unrevealed.reduce((sum, found) => sum + found.blocks, 0);
    return `${blocks} masked block${blocks === 1 ? "" : "s"} to reveal`;
  };

  const revealedKeys = () => new Set([...diffView.revealed].flatMap(([key, found]) => [...found.keys()].map((path) => `${key}\n${path}`)));

  /**
   * @param {string} key the diffKey() of a review.
   * @param {string} path a file of its diff.
   * @returns {boolean} whether a drawn file block of it was found, opened and scrolled to, the open sheet first.
   */
  function openFile(key, path) {
    const found = [document.getElementById("sheet"), document].filter(Boolean).map((scope) => [...scope.querySelectorAll("details[data-open-key]")].find((node) => node.dataset.openKey === key && node.dataset.openPath === path)).find(Boolean);
    if (!found) {
      return false;
    }
    found.open = true;
    markOpened(key, path);
    found.scrollIntoView({block: "nearest"});
    return true;
  }

  /**
   * @param {Object[]} items the requests a Grant control signs.
   * @param {HTMLElement} grant that control, disabled while any of their files was never opened or any of them holds a
   * blocker line comment; it then reads "Grant (N blockers)" (LineKinds.gated()), its tooltip naming them.
   * @param {Function} fallback called with a review whose next unopened file no drawn block shows.
   * @returns {HTMLElement} the count button: "Grant (k of n files opened, m masked blocks to reveal)" with the unopened
   * and unrevealed files in its hint, hidden once all are opened and revealed; a click opens the next such file.
   */
  function openGate(items, grant, fallback) {
    const tally = h("span", {class: "open-tally"});
    const count = h("button", {type: "button", class: "btn small ghost open-count"}, icon("bi-eye"), tally);
    const base = Boolean(grant.disabled);
    const shown = {"aria-label": grant.getAttribute("aria-label"), title: grant.getAttribute("title")};
    const show = (name, value) => {
      if (grant.getAttribute(name) === value) {
        return;
      }
      if (value === null) {
        grant.removeAttribute(name);
      } else {
        grant.setAttribute(name, value);
      }
    };
    const state = () => items.filter((item) => item.kind === "review").map((item) => {
      const diff = renderedDiff(item) || [];
      const key = diffKey(item);
      const unrevealed = unrevealedOf(key, diff, revealedKeys());
      return {item, key, unrevealed, needed: unopenedOf(key, diff, diffView.whole.get(key), new Set()), unopened: unopenedOf(key, diff, diffView.whole.get(key), diffView.opened), next: [...unopenedOf(key, diff, diffView.whole.get(key), diffView.opened), ...unrevealed.map((found) => found.path)]};
    });
    const update = () => {
      if (count.dataset.drawn && !count.isConnected) {
        diffView.gates.delete(update);
        return;
      }
      count.dataset.drawn = count.isConnected ? "1" : "";
      const found = state();
      const needed = found.reduce((sum, entry) => sum + entry.needed.length, 0);
      const unopened = found.flatMap((entry) => entry.unopened);
      const unrevealed = found.flatMap((entry) => entry.unrevealed);
      const blocked = LineKinds.gated(shown["aria-label"] || "Grant", items.flatMap((item) => lineMarksOf(keyOf(item))), lineSpanOf);
      grant.disabled = base || unopened.length > 0 || unrevealed.length > 0 || blocked.disabled;
      show("aria-label", blocked.disabled ? blocked.label : shown["aria-label"]);
      show("title", blocked.disabled ? blocked.hint : shown.title);
      count.hidden = unopened.length === 0 && unrevealed.length === 0;
      tally.textContent = `${needed - unopened.length}/${needed}${unrevealed.length ? ` +${unrevealed.length}` : ""}`;
      count.setAttribute("aria-label", `Grant (${needed - unopened.length} of ${needed} files opened${unrevealed.length ? `, ${blockWords(unrevealed)}` : ""})`);
      count.setAttribute("data-tip", `${OPEN_WORDS}. Not opened yet: ${unopened.join(", ") || "none"}. ${REVEAL_WORDS}: ${unrevealed.map((entry) => entry.path).join(", ") || "none"}. Click to open the next one.`);
    };
    count.addEventListener("click", () => {
      const next = state().find((entry) => entry.next.length);
      if (next && !openFile(next.key, next.next[0])) {
        fallback(next.item);
      }
    });
    diffView.gates.add(update);
    update();
    return count;
  }

  function seenRow(ref, path, group, columns, mark) {
    const words = seenWords([mark]);
    const fold = h("tr", {class: "seen-hunk"});
    fold.append(h("td", {colspan: columns}, h("button", {type: "button", class: "btn small ghost seen-open fold-mark", "data-mark": "seen", ...named(words, `${words}: show the hunk`), on: {click: (event) => {
      event.stopPropagation();
      diffView.unfolded.add(unfoldKey(ref, path, group.index));
      group.rows.forEach((row) => {
        row.hidden = false;
      });
      fold.hidden = true;
    }}}, DiffModes.MARKS.seen[0])));
    return fold;
  }

  /**
   * @param {Object} mark the hub's rejected verdict on the hunk below.
   * @param {number} columns the table's column count.
   * @returns {HTMLElement} the row ↩️ above that open hunk, the rejection's time and card in the tooltip.
   */
  function rejectedRow(mark, columns) {
    const words = `Rejected ${verdictWhen(mark, "rejected")}. ${DiffModes.MARKS.rejected[1]}`;
    return h("tr", {class: "rejected-hunk"}, h("td", {colspan: columns}, h("span", {class: "fold-mark", role: "img", "data-mark": "rejected", ...named(words)}, DiffModes.MARKS.rejected[0])));
  }

  /**
   * @param {string} ref the keyOf() of the card the rows belong to.
   * @param {string} path the file the rows show.
   * @param {HTMLElement[]} rows its table rows; a row of class hunk opens a hunk.
   * @param {number[]|undefined} indexes the hunks of path this browser signed before (signedSeen()), the only ones
   * that fold.
   * @param {Array|undefined} verdicts the hub's verdicts on the hunks of path (verdictsOf()): they name the time and
   * card in the 👁 tooltip and mark a rejected hunk ↩️, which stays open.
   * @param {number} columns the table's column count.
   * @returns {HTMLElement[]} the rows, each seen hunk hidden behind one 👁 row until a click opens it for this page,
   * each other rejected hunk under a ↩️ row.
   */
  function foldSeen(ref, path, rows, indexes, verdicts, columns) {
    const wanted = new Set((indexes || []).filter((index) => !diffView.unfolded.has(unfoldKey(ref, path, index))));
    const marks = Array.isArray(verdicts) ? verdicts : [];
    const rejected = (mark) => Boolean(mark) && mark.verdict === "rejected";
    if (!wanted.size && !marks.some(rejected)) {
      return rows;
    }
    let hunk = -1;
    let group = null;
    return rows.flatMap((row) => {
      const opens = (row.getAttribute("class") || "").split(" ").includes("hunk");
      if (opens) {
        hunk += 1;
        group = wanted.has(hunk) ? {index: hunk, rows: []} : null;
        if (!group && rejected(marks[hunk])) {
          return [rejectedRow(marks[hunk], columns), row];
        }
      }
      if (!group) {
        return [row];
      }
      row.hidden = true;
      group.rows.push(row);
      return opens ? [seenRow(ref, path, group, columns, marks[group.index]), row] : [row];
    });
  }

  function patchRow(row) {
    const number = row.new || row.old || null;
    if (row.kind === "hunk") {
      return h("tr", {class: "hunk"}, h("td", {colspan: 3}), h("td", {class: "code"}, revealed(row.text)));
    }
    return h("tr", {class: row.kind, "data-line": number},
      h("td", {class: "num"}, row.old), h("td", {class: "num"}, row.new), h("td", {class: "sign"}, SIGNS[row.kind] || " "), h("td", {class: "code"}, revealed(row.text)));
  }

  function diffBlock(item, raw) {
    const clear = revealedOf(item).get(raw.path);
    const hidden = hiddenFile(item, raw);
    const file = clear === undefined ? raw : {...raw, patch: clear, note: ""};
    const tone = DIFF_TONES[file.status] || "neutral";
    const key = diffKey(item);
    const signed = clear === undefined && !DiffModes.risky(file) ? seenOf(key, file.path) : undefined;
    const whole = clear === undefined && (diffView.whole.get(key) || new Set()).has(file.path);
    const closed = clear === undefined ? foldsOf(key, file.path) : OPEN_FOLD;
    const fold = reasonedFold(DiffModes.fold(settings.diffs, DiffModes.kindOf(item), file, whole || Diffs.allSeen(file.patch, signed)), closed.reason, whole);
    const verdicts = clear === undefined ? verdictsOf(key, file.path) : undefined;
    const mode = fold.mode;
    const head = [h("span", {class: "letter", "data-tone": tone}, file.status), pathCode(item.directory, file.path, revealed(file.path)),
      file.mode && file.mode !== "100644" ? h("code", {class: "mode", title: `mode: ${file.mode}`}, file.mode) : null, h("span", {class: "spacer"}),
      file.note ? h("span", {class: "note", title: file.note}, icon(file.status === "B" ? "bi-file-earmark-binary" : "bi-eye-slash"), file.note) : null,
      hidden ? revealButton(item, [file.path], "Reveal") : null,
      clear === undefined ? null : h("span", {class: "note revealed", title: "revealed by your passkey, kept in this page only"}, icon("bi-eye"), "revealed"),
      riskMark(file), foldMark(fold.reason, verdicts, foldsOf(key, file.path).digest, file.path),
      file.status === "B" ? icon("bi-file-earmark-binary") : h("span", {class: "stat"}, h("span", {class: "add"}, `+${file.additions}`), h("span", {class: "del"}, `-${file.deletions}`))];
    const shown = clear === undefined ? (hidden ? raw.note : null) : "revealed";
    if (mode === "files") {
      return h("section", {class: "diff-file", "data-path": file.path, "data-status": file.status, "data-patch": "files", "data-hidden": shown}, h("div", {class: "diff-head"}, head));
    }
    if (!mustOpen(file)) {
      return h("section", {class: "diff-file", "data-path": file.path, "data-status": file.status, "data-patch": "none", "data-hidden": shown}, h("div", {class: "diff-head"}, head));
    }
    const ref = keyOf(item);
    const body = file.patch
      ? fileModes(item, raw, h("div", {class: "diff-scroll"}, h("table", {class: "diff"}, h("tbody", {}, foldSeen(ref, file.path, withLineMarks(ref, file.path, Diffs.rows(file.patch).map(patchRow), false), signed, verdicts, 4)))))
      : h("p", {class: "muted mode-change"}, `mode ${file.mode}: the file turns executable`);
    const details = h("details", {open: mode === "open", "data-open-key": key, "data-open-path": raw.path, "data-fold": mode === "folded" ? fold.reason : null}, h("summary", {class: "diff-head"}, head), body);
    details.addEventListener("toggle", () => {
      if (details.open) {
        markOpened(key, raw.path);
      }
    });
    if (mode === "open") {
      markOpened(key, raw.path);
    }
    return h("section", {class: "diff-file", "data-path": file.path, "data-status": file.status, "data-hidden": shown}, details);
  }

  function diffBlocks(item) {
    const found = diffOf(item);
    if (found === null || found === undefined) {
      return null;
    }
    if (found === "loading") {
      return h("p", {class: "muted"}, "…");
    }
    const hidden = found.filter((file) => hiddenFile(item, file)).map((file) => file.path);
    return h("div", {class: "diff-files", "aria-label": `Diff: ${found.length}`},
      hidden.length > 1 ? h("div", {class: "reveal-all"}, revealButton(item, hidden, `Reveal all ${hidden.length}`)) : null,
      found.map((file) => diffBlock(item, file)));
  }

  function feedbackList(ref) {
    const sent = Diffs.feedbackOf(state.messages, ref);
    const marks = lineMarksOf(ref);
    const marked = marks.map((mark) => h("li", {class: "line-mark", "data-kind": LineKinds.kindOf(mark)}, icon("bi-bookmark-fill"), lineKindChip(mark), h("code", {}, revealed(lineSpanOf(mark))), h("span", {class: "text"}, revealed(mark.comment)),
      iconBtn("bi-pencil", "Edit comment", "btn small ghost line-mark-edit", () => editLineMark(ref, mark), `Edit the comment on ${revealed(lineSpanOf(mark))}`),
      iconBtn("bi-trash", "Remove comment", "btn small ghost line-mark-remove", () => dropLineMark(ref, mark), `Remove the comment on ${revealed(lineSpanOf(mark))}`)));
    return sent.length || marks.length ? h("ul", {class: "feedback-list", "aria-label": `Feedback: ${sent.length + marks.length}`, title: marks.length ? LINE_NOTES_GO : null}, marked,
      sent.map((message) => h("li", {}, icon("bi-chat-left-text"), h("span", {class: "text"}, message.text), when(message.created_ts)))) : null;
  }

  /**
   * @param {string} ref the keyOf() of an inbox item.
   * @param {Object} mark one of its line comments.
   * Reopens the comment with its text: in the review modal when it shows the item, else in a sheet of its own.
   */
  function editLineMark(ref, mark) {
    if (reviewDom && reviewDom.ref === ref && reviewDom.diff.isConnected) {
      openLineDraft({...mark, ref}, mark);
      return;
    }
    const item = state.inbox.find((entry) => keyOf(entry) === ref);
    markLines({ref, to: item && item.to ? item.to : "", path: mark.path, from: mark.from, until: mark.until, anchor: null, inline: false, mark});
  }

  /**
   * @param {HTMLElement} row a code row with data-line, as a right-click hits it.
   * @returns {Object|null} the row as the lines a comment covers, like selectionFeedback(); null outside a [data-path]
   * region of an inbox item. An item without a requester takes marks too: Deny via … picks whom they go to.
   */
  function rowPick(row) {
    const region = row.closest("[data-path]");
    const card = region && region.closest("[data-ref]");
    if (!card || !card.dataset.ref || !row.dataset.line || row.classList.contains("match-mark") || row.closest(".match-card")) {
      return null;
    }
    const line = Number(row.dataset.line);
    return {ref: card.dataset.ref, to: card.dataset.to || "", path: region.dataset.path, from: line, until: line, anchor: row, inline: Boolean(region.closest("#sheet"))};
  }

  /**
   * @param {Object} picked the lines to comment: {ref, to, path, from, until, anchor, inline, mark}; inline puts the
   * field under the anchor instead of a sheet of its own, as a draft that survives redraws in the review modal; mark,
   * when set, is the saved comment the field edits.
   */
  function markLines(picked) {
    hideFeedback();
    if (picked.inline && picked.anchor && picked.anchor.closest(REVIEW_FILE)) {
      openLineDraft(picked, picked.mark || null);
      return;
    }
    const words = h("textarea", {class: "field", rows: 3, maxlength: OTHER_LIMIT, "aria-label": "Comment", placeholder: "Comment on these lines", "data-skills": "", "data-history": "comment"});
    words.value = picked.mark ? picked.mark.comment : "";
    const draft = {path: picked.path, from: picked.from, until: picked.until, mark: picked.mark ? picked.mark.id : null, kind: LineKinds.kindOf(picked.mark)};
    const save = () => {
      const comment = mentionWire(words).trim();
      if (!comment) {
        words.focus();
        return false;
      }
      setLineMarks(picked.ref, savedLineMarks(lineMarksOf(picked.ref), draft, comment));
      answerKeep("comment", comment);
      return true;
    };
    const head = h("code", {}, revealed(lineSpanOf(picked)));
    const chips = answerCloud(words, []);
    const saveButton = (cls, done) => h("button", {type: "button", class: cls, ...named("Save comment", LINE_NOTES_GO), on: {click: () => save() && done()}}, icon("bi-bookmark-fill"), "Save");
    const kinds = lineKindSwitch(draft);
    if (picked.inline) {
      const box = h("div", {class: "match-comment-box"}, head, kinds, chips, words);
      const field = picked.anchor.tagName === "TR" ? h("tr", {class: "match-comment"}, h("td", {colspan: picked.anchor.children.length}, box)) : h("div", {class: "match-comment"}, box);
      box.append(h("div", {class: "actions"}, btn("Cancel", "btn small ghost", () => vanish(field)), saveButton("btn small primary", () => vanish(field))));
      document.querySelectorAll("#sheet .match-comment").forEach((open) => vanish(open));
      picked.anchor.after(field);
    } else {
      openSheet("Comment", [h("div", {class: "who"}, icon("bi-chat-left-text"), person(picked.to), head), h("p", {class: "muted"}, LINE_NOTES_GO), kinds, chips, words,
        h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), saveButton("btn primary", closeSheet))], false);
    }
    words.focus();
  }

  function selectionFeedback() {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !selection.rangeCount || !selection.toString().trim()) {
      return null;
    }
    const range = selection.getRangeAt(0);
    const elementOf = (node) => (node instanceof Element ? node : node.parentElement);
    const region = elementOf(range.startContainer) && elementOf(range.startContainer).closest("[data-path]");
    const card = region && region.closest("[data-ref]");
    if (!card || !card.dataset.ref || !elementOf(range.endContainer) || elementOf(range.endContainer).closest("[data-path]") !== region) {
      return null;
    }
    const quote = selection.toString();
    const code = region.querySelector("code");
    const rows = [...region.querySelectorAll("tr[data-line]")].filter((row) => !row.classList.contains("match-mark") && range.intersectsNode(row));
    const lines = region.classList.contains("command") && code ? Diffs.lineSpan(code.textContent, quote) : Diffs.span(rows.map((row) => Number(row.dataset.line)));
    if (!lines) {
      return null;
    }
    return {ref: card.dataset.ref, to: card.dataset.to || "", path: region.dataset.path, from: lines[0], until: lines[1], anchor: rows.length ? rows[rows.length - 1] : region, inline: Boolean(region.closest("#sheet")), rect: range.getBoundingClientRect()};
  }

  function hideFeedback() {
    if (diffView.float) {
      diffView.float.hidden = true;
    }
    diffView.picked = null;
  }

  function showFeedback(picked, x, y) {
    if (!diffView.float) {
      diffView.float = h("div", {class: "feedback-float", role: "toolbar", hidden: true},
        h("button", {type: "button", class: "btn small primary icon-only", ...named("Comment", `Comment (f) on the selected lines. ${LINE_NOTES_GO}`), on: {
          mousedown: (event) => event.preventDefault(),
          click: () => diffView.picked && markLines(diffView.picked),
        }}, icon("bi-chat-left-text")));
      document.body.append(diffView.float);
    }
    diffView.picked = picked;
    diffView.float.style.left = `${Math.max(Math.min(x, window.innerWidth - 44), 4)}px`;
    diffView.float.style.top = `${Math.max(Math.min(y, window.innerHeight - 44), 4)}px`;
    diffView.float.hidden = false;
  }

  function feedbackButton() {
    window.clearTimeout(diffView.timer);
    diffView.timer = window.setTimeout(() => {
      const picked = selectionFeedback();
      if (picked) {
        showFeedback(picked, picked.rect.right + 4, picked.rect.bottom + 4);
      } else if (!diffView.float || !diffView.float.contains(document.activeElement)) {
        hideFeedback();
      }
    }, 120);
  }

  /**
   * @param {HTMLElement} node the [data-path] region the menu is for.
   * @returns the context menu items of a diff file or a command: Comment on the selected lines, else on the code row the
   * right-click hit.
   */
  function feedbackItems(node) {
    const row = diffView.hit && node.contains(diffView.hit) ? diffView.hit.closest("tr[data-line]") : null;
    const picked = selectionFeedback() || (row ? rowPick(row) : null);
    return picked ? [{label: "Comment", hint: `f: ${lineSpanOf(picked)}. ${LINE_NOTES_GO}`, run: () => markLines(picked)}] : [];
  }

  function feedbackKey() {
    const picked = selectionFeedback();
    if (picked) {
      markLines(picked);
    }
    return Boolean(picked);
  }
