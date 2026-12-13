  let inboxDoneOpen = false;
  const inboxPaged = {cursor: -1};
  const redrawInbox = () => {
    inboxSig = "";
    drawInbox();
  };
  const GONE_NOTICE = "already done or removed elsewhere";
  const UNSHIPPED_WORDS = "This card ships no diff, so there is nothing to sign: wait for the runner's diff, or have its agent send it again (approval.py request with the current client).";
  const doneItem = (item) => Boolean(item.held || (item.job && !jobOpen(item.job)));
  const REQUEST_CHIPS = [["open", "Open", "bi-play-circle"], ["expired", "Expired", "bi-hourglass-bottom"], ["stale", "Stale", "bi-exclamation-triangle"], ["failed", "Failed", "bi-x-octagon"], ["all", "All", "bi-list-check"]];
  const REQUEST_TONES = {open: "info", expired: "neutral", stale: "warn", failed: "bad"};
  const TRIAGE_FOOTER = "footer";
  const triage = {chip: "all", picked: new Map(), footer: false};

  /**
   * @param {Object} item a request of requestItems().
   * @returns {boolean} whether its hook stopped waiting, so the hub takes no answer for it: an expired ask or decision,
   * or one whose dialog is open in Claude (claude), which counts as open.
   */
  const dialogLapsed = (item) => item.request === "expired" || Boolean(item.claude);

  /**
   * @returns {Object[]} every request the snapshot lists: the inbox and the lapsed asks and decisions, each with its
   * request kind (open, expired, stale or failed); one open in Claude is open; none answered, none Expired hides.
   */
  const requestItems = () => [...state.inbox, ...(state.lapsed || [])].filter((item) => !item.answered && expiryShown(item));
  const requestsOf = (chip) => requestItems().filter((item) => chip === "all" || item.request === chip);
  const listedInbox = () => requestsOf(triage.chip).filter((item) => ui.snoozed || !item.until);

  /**
   * @param {string} scope the chip the items are listed under, or TRIAGE_FOOTER for the Stream's stale requests.
   * @param {Object[]} items the requests listed there.
   * @returns {HTMLElement} the select-all checkbox and the "Delete N" button over items. The tick keeps the keys it saw,
   * so a request that arrives later is never deleted with them; the box shows indeterminate until it is ticked again.
   */
  function triagePicker(scope, items) {
    const keys = items.map(keyOf);
    const picked = (triage.picked.get(scope) || []).filter((key) => keys.includes(key));
    const chosen = items.filter((item) => picked.includes(keyOf(item)));
    const redraw = () => (scope === TRIAGE_FOOTER ? drawStream() : drawInbox());
    const keyed = (id, attrs) => (scope === TRIAGE_FOOTER ? attrs : keyAttrs(id, attrs));
    const all = h("input", {type: "checkbox", class: "triage-all", checked: Boolean(keys.length) && picked.length === keys.length, disabled: !keys.length || ui.busy, ...keyed("inbox-pick-all", named("Select all", `Select all ${keys.length} listed here`)), on: {change: (event) => {
      triage.picked.set(scope, event.target.checked ? keys : []);
      redraw();
    }}});
    all.indeterminate = picked.length > 0 && picked.length < keys.length;
    const hint = `Delete ${chosen.length}: dismissed in the hub for every browser, no agent gets a message; one passkey signature, then ${undoWords()}`;
    const remove = h("button", {type: "button", class: "btn small danger triage-delete", disabled: !chosen.length || ui.busy, ...keyed("inbox-delete", named(`Delete ${chosen.length}`, hint)), on: {click: () => deleteRequests(scope, chosen)}}, icon("bi-trash"), `Delete ${chosen.length}`);
    return h("div", {class: "triage-pick", "data-scope": scope}, h("label", {class: "check"}, all, "Select all"), remove);
  }

  /**
   * @param {string} scope the chip the items were picked under, or TRIAGE_FOOTER; the hub refuses a request of another
   * kind than the chip, so an open one is deleted only from Open or All.
   * @param {Object[]} items the requests to dismiss.
   * @returns {Promise<boolean>} whether the hub took the dismissal; its undo toast then runs, every browser drops them at
   * its next poll and the undo brings them back.
   */
  async function deleteRequests(scope, items) {
    const entries = items.map((item) => ({kind: "dismiss", target: item.kind, id: item.id, scope: scope === TRIAGE_FOOTER ? item.request : scope}));
    const label = `Delete ${items.length} ${items.length === 1 ? "request" : "requests"}`;
    const names = new Map(items.map((item) => [item.id, short(item.title)]));
    ui.busy = true;
    const signed = await proofFor(entries, label, (result) => namedRefusal(result, label, names), await Promise.all(items.map(dismissItem)));
    if (signed === null) {
      ui.busy = false;
      await load();
      return false;
    }
    const result = await sendJson("/api/requests/dismiss", {items: entries, proof: signed.proof});
    ui.busy = false;
    if (!result.ok || !result.data) {
      if (!namedRefusal(result, label, names)) {
        toast(`${label}: not possible`, fail(result), false);
      }
      await load();
      return false;
    }
    triage.picked.delete(scope);
    known.batches.add(result.data.id);
    undoToast(result.data, label);
    await load();
    return true;
  }

  /**
   * @returns {HTMLElement} the request chips of Tasks → Operator, Open · Expired · Stale · Failed · All, each with its
   * count and listing exactly its kind, and the select all and Delete N of the chosen chip.
   */
  function triageBar() {
    const chips = REQUEST_CHIPS.map(([id, label, name]) => {
      const total = requestsOf(id).length;
      return h("button", {type: "button", class: "chip", "data-request": id, "aria-pressed": String(triage.chip === id), ...named(`${label} ${total}`, `${label}: ${total} requests`), on: {click: () => {
        triage.chip = id;
        drawInbox();
      }}}, icon(name), label, counter(total));
    });
    return h("div", {class: "triage-bar"}, h("div", {class: "chips", role: "group", "aria-label": "Request kinds", title: Shortcuts.hint("inbox-chip", "Request kinds")}, chips), triagePicker(triage.chip, requestsOf(triage.chip)));
  }

  /**
   * @returns {boolean} whether Waits on Operator shows: then the chip after the chosen one of REQUEST_CHIPS is chosen,
   * after the last the first.
   */
  function nextRequestChip() {
    if (!inboxDom || !inboxDom.isConnected) {
      return false;
    }
    const at = REQUEST_CHIPS.findIndex(([id]) => id === triage.chip);
    triage.chip = REQUEST_CHIPS[(at + 1) % REQUEST_CHIPS.length][0];
    drawInbox();
    return true;
  }

  function closeGone(result, keys, label) {
    if (result.status !== 404 || !keys.length) {
      return false;
    }
    state.inbox = state.inbox.filter((item) => !keys.includes(keyOf(item)));
    toast(`${label}: ${GONE_NOTICE}`, [], true);
    render(false);
    drawStream();
    return true;
  }

  async function reloadGone(missing, keys, label) {
    await load();
    if (missing === null) {
      return;
    }
    const left = new Set(state.inbox.map(keyOf));
    if (keys.some((key) => !left.has(key))) {
      toast(`${label}: ${GONE_NOTICE}`, [], true);
    } else {
      toast(`${label}: not possible`, fail(missing), false);
    }
  }

  const sending = new Set();
  const refusedIds = new Map();

  /**
   * @param {object} result a hub answer; a 409 carries {id, status} of the item it refused.
   * @param {string} label the batch's label.
   * @param {Map<string, string>|undefined} names item id to the title the toast shows instead of the id; without an
   * entry the title of the inbox row with that id shows, the id only when no row has it.
   * @returns {boolean} whether it was such a refusal: kept in refusedIds and toasted by title.
   */
  function namedRefusal(result, label, names) {
    const id = result.status === 409 && result.data && typeof result.data.id === "string" ? result.data.id : "";
    if (!id) {
      return false;
    }
    const status = typeof result.data.status === "string" ? result.data.status : "refused";
    const row = state.inbox.find((item) => item.id === id);
    refusedIds.set(id, status);
    toast(`${label}: not possible`, [`${(names && names.get(id)) || (row ? short(row.title) : id)}: ${status}`], false);
    return true;
  }

  const reviewLike = (entry) => entry.kind === "review" || (entry.kind === "operator" && state.inbox.some((item) => item.kind === "operator" && item.id === entry.id && item.reviews.length > 0));

  /**
   * @param {Object[]} entries the entries one click grants or denies.
   * @returns {Object[][]} the signed batches: an approval mixing review-like entries (reviews and the commit rows that
   * verify them, 2 h) with others (15 min) goes as two batches so neither lifetime falls to the shorter one; every
   * other set stays one batch.
   */
  function batchesOf(entries) {
    const long = entries.filter(reviewLike);
    if (!entries.every((entry) => entry.verb === "approve") || !long.length || long.length === entries.length) {
      return [entries];
    }
    return [long, entries.filter((entry) => !reviewLike(entry))];
  }

  async function submit(entries, label, names, view) {
    const keys = entries.map(keyOf);
    keys.forEach((key) => sending.add(key));
    drawInbox();
    try {
      for (const batch of batchesOf(entries)) {
        if (!(await sendBatch(batch, label, batch.map(keyOf), names, view))) {
          return false;
        }
      }
      return true;
    } finally {
      keys.forEach((key) => sending.delete(key));
      drawInbox();
    }
  }

  /**
   * @param {Object} item a request the page lists.
   * @returns {Promise<Object>} its dismiss item: the request kind it shows and triage.request_mark() over the command
   * and hub job it shows.
   */
  async function dismissItem(item) {
    return SignItems.items.dismiss(item.kind, item.id, item.request, await SignItems.requestMark(item.command, item.job, canonical, textDigest));
  }

  const GIT_TOKEN = /(?<![A-Za-z0-9_.-])git(?![A-Za-z0-9_.])/;
  const BLANKS = " \t";
  const CONTROLS = ";&|()\n";
  const REDIRECTS = "<>";
  const ASSIGNMENT = /^[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?\+?=/;
  const CLEAN_WORD = /^(?:[^'"\\*?[$`]+|'[^']*'|"[^"\\$`]*")$/;
  const BRACE_LIST = /\{[^}]*(?:,|\.\.)/;
  const EXPANDING = "$`";

  /**
   * @returns {Object} hub_limits.GIT_GRANTS as the hub serves it in the git-grants element: the one allow-list the hook
   * reads too.
   */
  const gitGrants = () => JSON.parse(document.getElementById("git-grants").textContent);

  /**
   * @param {string} command a shell command line.
   * @returns {Object|null} git_lines.shell_commands() as {commands, redirected, substituted}: the simple commands split
   * at unquoted ; & | ( ) and newlines, empty ones kept, each word as [raw text, text after quote removal and backslash escapes] split at
   * unquoted blanks; whether an unquoted < or > appears; whether a $ or a backtick, escaped or not, appears outside single
   * quotes, or a "(" after < or >; null for an unterminated quote or a trailing backslash.
   */
  function shellCommands(command) {
    const commands = [[]];
    let [raw, decoded, quote, started, redirected, substituted] = ["", "", "", false, false, false];
    const chars = Array.from(command);
    for (let at = 0; at < chars.length; at += 1) {
      const char = chars[at];
      if (quote) {
        substituted = substituted || (quote === "\"" && EXPANDING.includes(char));
        raw += char;
        if (char === quote) {
          quote = "";
        } else if (quote === "\"" && char === "\\") {
          if (at + 1 >= chars.length) {
            return null;
          }
          at += 1;
          const following = chars[at];
          [raw, substituted] = [raw + following, substituted || EXPANDING.includes(following)];
          decoded += following === "\n" ? "" : "\"\\$`".includes(following) ? following : char + following;
        } else {
          decoded += char;
        }
      } else if (BLANKS.includes(char) || CONTROLS.includes(char)) {
        substituted = substituted || (char === "(" && raw !== "" && REDIRECTS.includes(raw[raw.length - 1]));
        if (started) {
          commands[commands.length - 1].push([raw, decoded]);
        }
        [raw, decoded, started] = ["", "", false];
        if (CONTROLS.includes(char)) {
          commands.push([]);
        }
      } else {
        started = true;
        raw += char;
        if (char === "'" || char === "\"") {
          quote = char;
        } else if (char === "\\") {
          if (at + 1 >= chars.length) {
            return null;
          }
          at += 1;
          raw += chars[at];
          decoded += chars[at] === "\n" ? "" : chars[at];
          substituted = substituted || EXPANDING.includes(chars[at]);
        } else {
          redirected = redirected || REDIRECTS.includes(char);
          substituted = substituted || EXPANDING.includes(char);
          decoded += char;
        }
      }
    }
    if (quote) {
      return null;
    }
    if (started) {
      commands[commands.length - 1].push([raw, decoded]);
    }
    return {commands, redirected, substituted};
  }

  const cleanWord = (raw) => CLEAN_WORD.test(raw) && (raw.startsWith("'") || raw.startsWith("\"") || !BRACE_LIST.test(raw));
  const program = (word) => word.split("/").pop();
  const grantNamed = (word, grants, ...keys) => keys.some((key) => [program(word), program(word).replace(new RegExp(grants.version), "")].some((name) => grants[key].includes(name)));

  /**
   * @param {Array[]} words one simple command of shellCommands().
   * @param {Object} grants gitGrants().
   * @returns {boolean} git_lines.launch_plain(): its first word past assignments without a subscript, and every later
   * word when that one is of hub_limits.LAUNCHING, is a clean word naming no word of SHELLS or BUILTINS (grantNamed()).
   */
  function launchPlain(words, grants) {
    const start = words.findIndex(([raw]) => { const found = ASSIGNMENT.exec(raw); return !found || found[0].includes("["); });
    const named = start < 0 ? [] : words.slice(start);
    const head = named.length && grantNamed(named[0][1], grants, "prefixes", "launchers") ? named : named.slice(0, 1);
    return head.every(([raw, decoded]) => cleanWord(raw) && !grantNamed(decoded, grants, "root", "interpreters", "evaluators", "setters", "builtins"));
  }

  /**
   * @returns {boolean} git_lines.refused_option(): a long option refused_long names in full or by an abbreviation, or
   * a short option word holding a letter of refused_short.
   */
  function refusedOption(word, grants) {
    if (word.startsWith("--")) {
      const name = word.slice(2).split("=")[0];
      return name !== "" && grants.refused_long.some((refused) => refused.startsWith(name));
    }
    return word.startsWith("-") && Array.from(word.slice(1)).some((letter) => grants.refused_short.includes(letter));
  }

  /**
   * @param {Object} spec a verbs entry of gitGrants() or one of its forms.
   * @param {string[]} words the git arguments after the verb or the form's word.
   * @returns {boolean} git_lines.fits().
   */
  function fits(spec, words) {
    if (Object.hasOwn(spec, "forms")) {
      const first = words.length ? words[0] : "";
      return Object.hasOwn(spec.forms, first) && fits(spec.forms[first], words.slice(1));
    }
    if (!Object.hasOwn(spec, "options")) {
      return true;
    }
    const operands = spec.operands === true || (Array.isArray(spec.operands) && words.some((word) => spec.operands.includes(word)));
    return words.every((word) => (word.startsWith("-") ? spec.options.includes(word) || spec.options.some((option) => option.endsWith("=") && word.startsWith(option)) : operands));
  }

  /**
   * @param {string[]} words the decoded words of one simple command.
   * @param {Object} grants gitGrants().
   * @returns {string|null} git_lines.granted_verb(): the commit verb after git and its globals, or a read-only verb
   * whose arguments fit its entry and hold no refused option; null for any other command.
   */
  function grantedVerb(words, grants) {
    if (words[0] !== "git") {
      return null;
    }
    const start = words.slice(1).findIndex((word) => !grants.globals.includes(word));
    if (start < 0) {
      return null;
    }
    const [verb, ...rest] = words.slice(1 + start);
    if (verb === grants.commit) {
      return verb;
    }
    if (!Object.hasOwn(grants.verbs, verb) || rest.some((word) => refusedOption(word, grants)) || !fits(grants.verbs[verb], rest)) {
      return null;
    }
    return verb;
  }

  /**
   * @param {string} command a Bash ask's command.
   * @returns {string|null} git_lines.line_grant() under the same gitGrants(): "" for a line that reaches no git, the
   * verb of a read-only git call of one simple command or the commit verb, null for a line the hook sends no ask of, one
   * holding $ or a backtick outside single quotes included, and for a chain git_lines.git_grant() may grant; the page
   * signs none.
   */
  function gitGrant(command) {
    const grants = gitGrants();
    const found = shellCommands(command);
    if (!found || found.substituted || !found.commands.every((words) => launchPlain(words, grants))) {
      return null;
    }
    if (!GIT_TOKEN.test(command) && !found.commands.some((words) => words.some(([, decoded]) => GIT_TOKEN.test(decoded)))) {
      return "";
    }
    if (found.redirected || found.commands.length !== 1 || !found.commands[0].every(([raw]) => cleanWord(raw))) {
      return null;
    }
    return grantedVerb(found.commands[0].map(([, decoded]) => decoded), grants);
  }

  /**
   * @param {string[]} words the decoded words of a line grantedVerb() grants as a read-only verb.
   * @param {Object} grants gitGrants().
   * @returns {Array} git_lines.verb_hardened(): [the index of the word right after the verb or its form's word, the
   * hardened options of that verbs entry or form, [] when it names none].
   */
  function verbHardened(words, grants) {
    let at = 1 + words.slice(1).findIndex((word) => !grants.globals.includes(word));
    let spec = grants.verbs[words[at]];
    at += 1;
    if (Object.hasOwn(spec, "forms")) {
      const form = at < words.length ? words[at] : "";
      spec = spec.forms[form];
      at += form ? 1 : 0;
    }
    return [at, Object.hasOwn(spec, "hardened") ? spec.hardened : []];
  }

  /**
   * @param {string} command a Bash ask's command.
   * @returns {string|null} git_lines.hardened_line(): for a read-only git call gitGrant() grants, the line the hook
   * runs in its place, the words as written with gitGrants().hardened after the git word and verbHardened() options
   * after the verb; null for every other line.
   */
  function hardenedLine(command) {
    const grant = gitGrant(command);
    if (!grant || grant === gitGrants().commit) {
      return null;
    }
    const words = shellCommands(command).commands[0];
    const [at, options] = verbHardened(words.map(([, decoded]) => decoded), gitGrants());
    const raw = words.map(([written]) => written);
    return [raw[0], ...gitGrants().hardened, ...raw.slice(1, at), ...options, ...raw.slice(at)].join(" ");
  }

  /**
   * @param {Object} shown the request an approval signs.
   * @param {Array|null|undefined} diff for a review or ask, the diff the judged card or the view drew; anything else is
   * no diff drawn.
   * @returns {Promise<boolean>} whether the digest the approval signs is the one of the content this page rendered: a
   * review's diff_sha256 recomputed from that diff, its part digests, its commit message and parent
   * (SignItems.boundReview()), false with no diff drawn; an ask's the same way with its parent and branch
   * (SignItems.boundAsk()) when the hook built a diff for it, false for a Bash ask the hook sends none of (gitGrant()
   * null), and false for a Bash ask of the commit verb without a diff; a decision's documents_sha256 recomputed from the
   * documents it fetched (documentsShown()), "" for none; true for every other request.
   */
  async function contentShown(shown, diff) {
    const shell = shown.kind === "ask" && shown.tool === "Bash";
    const grant = shell ? gitGrant(shown.command || "") : "";
    if (grant === null) {
      return false;
    }
    if (shown.kind === "review") {
      return Array.isArray(diff) && Boolean(shown.diff_sha256) && (await textDigest(canonical(SignItems.boundReview(diff, shown.sealed_sha256 || "", shown.files_sha256 || "", shown.rules_sha256 || "", shown.message || "", shown.parent || "")))) === shown.diff_sha256;
    }
    if (shown.kind === "ask" && shown.diff_sha256) {
      return Array.isArray(diff) && (await textDigest(canonical(SignItems.boundAsk(diff, shown.sealed_sha256 || "", shown.files_sha256 || "", shown.rules_sha256 || "", shown.parent || "", shown.branch || "")))) === shown.diff_sha256;
    }
    if (shell) {
      return grant !== gitGrants().commit;
    }
    if (shown.kind === "decision") {
      return ((shown.documents || []).length ? await documentsShown(shown) : "") === (shown.documents_sha256 || "");
    }
    return true;
  }

  /**
   * @param {Object[]} items the requests a row, sheet or modal drew, as drawn.
   * @returns {Object} {opened, revealed, rendered, diffs}, the view inboxSigned() signs them from: the files opened and
   * revealed so far (markOpened(), revealedKeys()), each request by key, and per review the diff drawn under its own
   * digest (renderedDiff()).
   */
  const viewOf = (items) => ({opened: new Set(diffView.opened), revealed: revealedKeys(), rendered: new Map(items.map((item) => [keyOf(item), item])), diffs: new Map(items.filter((item) => ["review", "ask"].includes(item.kind)).map((item) => [keyOf(item), renderedDiff(item)]))});

  /**
   * @param {Object[]} entries the /api/sign entries of one batch.
   * @param {Object} view what the operator judged: cards, the Match cards by entry key (SignItems.judged()), whose
   * listed requests are compared with them; rendered, the requests a row, sheet or modal drew by key, whose fields the
   * items are built from; fields, the whole text of each field node that sheet rendered, which must show every signed
   * field (SignItems.unrendered()); diffs, the diff that view drew per review key, null for one it drew none of
   * (contentShown()); opened and revealed, the files opened and revealed when the operator signed (unopenedOf(),
   * unrevealedOf()).
   * @returns {Promise<Object>} {entries, items, diffs}: the entries, each review, ask, decision and rule request with the
   * sha256 of the subject this page shows (approving.shown_subject()); the items approving.signed_of(released()) builds
   * for them, computed from the requests the view drew; and [worktree, files] of every approved review diff they bind.
   * {gone: true} when an entry names a request the page does not list; {refused, words}, the reason and what the toast
   * says, when an approved review ships no diff at all (unshipped: no diff_sha256 and none drawn), ships a text file
   * without its patch (missing, patchesMissing()), the diff mode draws
   * its patches as Files only (undrawn, patchesUndrawn()), a file with a patch was never opened (unopened,
   * unopenedOf()) or masked code was never revealed (unrevealed, unrevealedOf()); {other: true} when an entry has no card and no drawn request, a card or sheet showed something else
   * than would be signed, or an approved review or decision's digest is not the one of the content the view drew.
   */
  async function inboxSigned(entries, view) {
    const lapsedReviews = state.inbox.flatMap((item) => (item.reviews || []).filter((review) => review.status === "expired").map((review) => ({...review, kind: "review"})));
    const listed = new Map([...lapsedReviews, ...state.inbox, ...(state.lapsed || [])].map((item) => [keyOf(item), item]));
    const cards = (view && view.cards) || new Map();
    const rendered = (view && view.rendered) || new Map();
    const sent = [];
    const items = [];
    const diffs = [];
    for (const entry of entries) {
      const key = entry.kind === "dismiss" ? `${entry.target}:${entry.id}` : keyOf(entry);
      if (!listed.has(key)) {
        return {gone: true};
      }
      const card = cards.get(key);
      const shown = rendered.get(key) || (card ? listed.get(key) : undefined);
      if (!shown || !ScriptPick.signedShown(shown, card, entry)) {
        return {other: true};
      }
      const filesSha256 = card && Array.isArray(card.files) ? await textDigest(canonical(SignItems.boundReview(card.files, card.sealed_sha256 || "", card.files_sha256 || "", card.rules_sha256 || "", card.message || "", card.parent || ""))) : "";
      if (card && !(entry.kind === "dismiss" ? card.command === shown.command : SignItems.judged(card, shown, await textDigest(shown.command), filesSha256))) {
        return {other: true};
      }
      const drawn = card ? card.files : view && view.diffs ? view.diffs.get(key) : undefined;
      if (entry.verb === "approve" && shown.kind === "review" && !shown.diff_sha256 && !Array.isArray(drawn)) {
        return {refused: "unshipped", words: UNSHIPPED_WORDS};
      }
      if (entry.verb === "approve" && !(await contentShown(shown, drawn))) {
        return {other: true};
      }
      if (entry.verb === "approve" && shown.kind === "review") {
        if (patchesMissing(drawn).length) {
          return {refused: "missing", words: `${MISSING_WORDS}: ${patchesMissing(drawn).join(", ")} ships no patch.`};
        }
        if (patchesUndrawn(card || shown, drawn)) {
          return {refused: "undrawn", words: `${FILES_ONLY_WORDS}: Controls → Diffs draws its patches as Files only.`};
        }
        const source = diffKey(shown);
        const whole = card ? card.whole : diffView.whole.get(source);
        const unopened = unopenedOf(source, drawn, whole, (view && view.opened) || new Set());
        if (unopened.length) {
          const needed = unopenedOf(source, drawn, whole, new Set()).length;
          return {refused: "unopened", words: `${OPEN_WORDS} (${needed - unopened.length} of ${needed} files opened): ${unopened.join(", ")} never opened.`};
        }
        const unrevealed = unrevealedOf(source, drawn, (view && view.revealed) || new Set());
        if (unrevealed.length) {
          return {refused: "unrevealed", words: `${REVEAL_WORDS} (${blockWords(unrevealed)}): ${unrevealed.map((found) => found.path).join(", ")}.`};
        }
        diffs.push([placeOf(card || shown), drawn]);
      }
      if (entry.kind === "dismiss") {
        sent.push(entry);
        items.push(await dismissItem(shown));
        continue;
      }
      const subject = SignItems.subject(ScriptPick.signedShown(shown, card, entry), entry);
      sent.push(entry.kind === "operator" ? entry : {...entry, sha256: await itemHash(subject)});
      if (entry.verb === "approve") {
        items.push(subject, ...SignItems.bound(shown, entry));
      } else if ("channel" in entry) {
        items.push(SignItems.items.denial(await itemHash(subject), entry.channel, entry.reason, entry.to));
      }
    }
    if (view && Array.isArray(view.fields) && SignItems.unrendered(items, view.fields).length) {
      return {other: true};
    }
    return {entries: sent, items, diffs};
  }

  async function sendBatch(shownEntries, label, keys, names, view) {
    const computed = await inboxSigned(shownEntries, view);
    if (computed.gone || computed.other || computed.refused) {
      toast(`${label}: not signed`, [computed.gone ? `A request is no longer listed here: ${GONE_NOTICE}` : computed.refused ? computed.words : SIGNED_ELSE], false);
      await load();
      return false;
    }
    const {entries} = computed;
    ui.busy = true;
    let missing = null;
    const gone = (result) => {
      if (namedRefusal(result, label, names)) {
        return true;
      }
      if (keys.length > 1 && result.status === 404) {
        missing = result;
        return true;
      }
      return closeGone(result, keys, label);
    };
    const signed = await proofFor(entries, label, gone, computed.items);
    if (signed === null) {
      ui.busy = false;
      await reloadGone(missing, keys, label);
      return false;
    }
    const result = await sendJson("/api/inbox/approve", {items: entries, proof: signed.proof});
    ui.busy = false;
    if (!result.ok || !result.data) {
      if (!gone(result)) {
        toast(`${label}: not possible`, fail(result), false);
      }
      await reloadGone(missing, keys, label);
      return false;
    }
    known.batches.add(result.data.id);
    for (const [place, diff] of computed.diffs) {
      await rememberSigned(place, diff);
    }
    ui.selected.clear();
    undoToast(result.data, label);
    await load();
    return true;
  }

  /**
   * @returns {string} what happens after a signature with the undo window the operator set: "3 s remain to undo",
   * or "it takes effect at once" for 0.
   */
  const undoWords = () => (settings.undo > 0 ? `${settings.undo} s remain to undo` : "it takes effect at once");
  const undoView = {box: null, live: new Map()};

  /**
   * @param {Object} entry a running undo window: {id, label, due, undo, left}.
   * @returns {HTMLElement} its Undo entry for the Actions menu of the Tasks toolbar, with the seconds left; entry.left
   * keeps that readout so the toast's timer ticks both.
   */
  function undoItem(entry) {
    entry.left = h("span", {class: "undo-left"}, `${Math.max(0, Math.ceil(entry.due - nowSeconds()))} s`);
    return h("button", {type: "button", class: "btn small ghost", "data-key": `undo:${entry.id}`, ...named(`Undo: ${entry.label}`, `Undo ${entry.label}: possible until its undo window ends`), on: {click: entry.undo}},
      icon("bi-arrow-counterclockwise"), h("span", {class: "tool-word"}, "Undo"), h("span", {class: "undo-label", "data-full": entry.label}, short(entry.label)), entry.left);
  }

  function drawUndo() {
    if (!undoView.box) {
      return;
    }
    const entries = [...undoView.live.values()];
    fadeSwap(undoView.box, entries.length ? entries.map(undoItem) : [h("p", {class: "muted", "data-key": "undo:none"}, "Nothing to undo")]);
  }

  /**
   * @param {string} id the undo window's id in undoView.live.
   * @param {string} label what the toast and the Undo entry name.
   * @param {number} due the epoch seconds the window ends at.
   * @param {Function} lapsed runs once the window ended without an Undo.
   * @param {Function} undone runs on Undo with close, which takes the toast away; it may return a promise.
   * Shows the undo toast with the hourglass clock of 043 and its Undo entry in the Actions menu of the Tasks toolbar.
   */
  function undoClock(id, label, due, lapsed, undone) {
    const left = h("span", {class: "muted"});
    const button = h("button", {type: "button", class: "btn small", ...named("Undo")}, icon("bi-arrow-counterclockwise"), "Undo");
    const glass = h("span", {class: "undo-glass", "aria-hidden": "true"}, glassFace());
    glass.style.animationDuration = `${Math.max(0, due - nowSeconds())}s`;
    const box = notice({title: label, tone: "wait", attrs: {"data-undo": id}, body: [h("div", {class: "undo-row"}, left, h("span", {class: "spacer"}), button, glass)], hint: "Close: hides this notice; the Undo entry stays in the Actions menu until the window ends"});
    let timer = 0;
    const entry = {id, label, due, undo: null, left: null};
    const settle = () => {
      window.clearInterval(timer);
      undoView.live.delete(id);
      drawUndo();
    };
    const count = () => {
      const rest = Math.ceil(due - nowSeconds());
      if (rest <= 0) {
        settle();
        closeNotice(box);
        lapsed();
        return;
      }
      left.textContent = `takes effect in ${rest} s`;
      if (entry.left) {
        entry.left.textContent = `${rest} s`;
      }
    };
    entry.undo = async () => {
      settle();
      button.disabled = true;
      await undone(() => closeNotice(box));
    };
    timer = window.setInterval(count, 250);
    button.addEventListener("click", entry.undo);
    undoView.live.set(id, entry);
    drawUndo();
    count();
  }

  function undoToast(batch, label) {
    if (!(batch.due > nowSeconds())) {
      toast(label, ["Done: no undo window is set."], true);
      load();
      return;
    }
    undoClock(batch.id, label, batch.due, load, async (close) => {
      const result = await send(`/api/inbox/undo/${encodeURIComponent(batch.id)}`, "", "application/json");
      close();
      toast(result.ok ? `Undone: ${label}` : "Too late: already in effect", result.ok ? [] : [`${result.status} ${result.text}`.trim()], result.ok);
      await load();
    });
  }

  /**
   * @param {Object} item an inbox item.
   * @returns {boolean} whether a blocker line comment holds its Grant; the toast then names each blocker.
   */
  function heldByBlockers(item) {
    const blocked = LineKinds.gated("Grant", lineMarksOf(keyOf(item)), lineSpanOf);
    if (blocked.disabled) {
      toast(`${blocked.label}: not possible now`, LineKinds.blockers(lineMarksOf(keyOf(item))).map(lineNoteOf), false);
    }
    return blocked.disabled;
  }

  function approveOne(item) {
    if (heldByBlockers(item)) {
      return null;
    }
    if (collecting(item)) {
      collect(item);
      return null;
    }
    if (item.kind === "rule") {
      return acceptRule(item);
    }
    if (item.kind === "decision") {
      if (!item.recommended) {
        openItem(item);
        return null;
      }
      return submit([entryOf(item, "approve", item.recommended)], `Choice: ${shownPick(item.recommended)}`, undefined, viewOf([item]));
    }
    return withGrantNotes(item, submit([entryOf(item, "approve", "")], `${item.kind === "operator" ? "Run" : "Grant"}: ${short(item.title)}`, undefined, viewOf([item])));
  }

  /**
   * @param {Object} item the granted inbox item.
   * @param {Promise<boolean>|boolean} granted whether its grant went through.
   * @returns {Promise<boolean>} granted; once it holds, the item's follow-ups go to its requester as register tasks
   * with one call (sendFollowUps()), its feedback as one post, and the line comments are forgotten once both went out.
   */
  async function withGrantNotes(item, granted) {
    const done = await granted;
    const notes = lineNotes(keyOf(item), "feedback");
    const follow = LineKinds.ofKind(lineMarksOf(keyOf(item)), "followup").map(lineNoteOf);
    if (!done || !(notes || follow.length)) {
      return done;
    }
    if (!item.to) {
      toast("Line comments kept", ["The card names no agent to send them to."], false);
      return done;
    }
    const followed = await sendFollowUps({kind: item.kind, id: item.id, to: item.to}, follow);
    const posted = !notes || (await radioSend({to: item.to, text: `Granted: ${item.title}. Notes:\n${notes}`, upload: "", cls: "post", voice: ""}));
    if (followed && posted) {
      setLineMarks(keyOf(item), []);
    }
    return done;
  }

  /**
   * @param {Object} target the granted request: {kind, id, to}, kind review or ask, to its agent as the page shows it.
   * @param {string[]} notes its follow-ups, each "path:line: comment".
   * @returns {Promise<boolean>} whether the hub made one register task follow/<id>-<n> per follow-up for that agent,
   * linked to the request, and sent the agent one call listing them, the text LineKinds.followText() the passkey signs;
   * true without a follow-up.
   */
  async function sendFollowUps(target, notes) {
    const followups = notes.map((note) => note.replace(/\s+/g, " ").trim()).filter(Boolean);
    if (!followups.length) {
      return true;
    }
    if (!["review", "ask"].includes(target.kind)) {
      toast("Follow-ups kept", [`A ${target.kind} card takes no follow-up tasks; send them by post or deny.`], false);
      return false;
    }
    const fields = {kind: target.kind, id: target.id, to: target.to, followups};
    const label = `Follow-ups to ${target.to}: ${followups.length}`;
    const signed = await signedProof("/api/followups/sign", fields, label, undefined, await messageItems([{to: target.to, class: "call", text: LineKinds.followText(target.kind, target.id, followups), upload: "", voice: ""}]));
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/followups", {...fields, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return false;
    }
    toast(`${label}: ${result.data.ok ? "sent" : "tasks or call failed"}`, [...result.data.tasks, ...runLines(result.data)], result.data.ok);
    await load();
    return result.data.ok;
  }

  const chooseOne = (item, label) => (picking(item) ? collectPick(item, label) : submit([entryOf(item, "approve", label)], `Choice: ${shownPick(label)}`, undefined, viewOf([item])));
  const answerPick = (item, label) => (picking(item) ? collectPick(item, label) : answerRow(item, label));
  const grantSolo = (item) => (item.kind === "rule" ? acceptRule(item) : withGrantNotes(item, submit([entryOf(item, "approve", "")], `Grant: ${short(item.title)}`, undefined, viewOf([item]))));
  const asked = (item) => item.kind === "operator" && item.check === "decision";

  async function answerRow(item, answer) {
    if (!item.agent) {
      toast("Answer: no agent to send it to", ["The row names no adding agent; answer in its session."], false);
      return;
    }
    if (await submit([entryOf(item, "approve", answer)], `Answer: ${shownPick(answer)}`, undefined, viewOf([item]))) {
      forgetDraft(item.id);
    }
  }

  const signsFor = (item) => `${item.agent} gets this answer as a call once your passkey signs it`;

  /**
   * @param {Object} item an inbox item.
   * @param {Function} after called before a picked answer is sent.
   * @returns {HTMLElement|Array|null} the choiceDialog() of a decision or a decision row with named options, with its recipient line for a row; only
   * that line for a Yes/No row and null for a permission ask or a Yes/No decision, which booleanActions() answers; null for every other item.
   */
  const choiceOf = (item, after) => {
    if (Answers.boolean(item)) {
      return asked(item) ? answerTo(item) : null;
    }
    if (item.kind === "decision") {
      return choiceDialog(item, {pick: (label) => { after(); chooseOne(item, label); }, toggled: new Set(), toggle: null, chosen: ui.selected.has(keyOf(item)) ? grantLabel(item) : "", locked: item.held, hint: signsFor(item), group: "", other: OTHER_PROMPT});
    }
    const shown = ui.selected.has(keyOf(item)) ? grantLabel(item) : "";
    return asked(item) ? [answerTo(item), choiceDialog(item, {pick: (label) => { after(); answerPick(item, label); }, toggled: new Set(), toggle: null, chosen: shown, locked: item.held, hint: signsFor(item), group: "", other: OTHER_PROMPT})] : null;
  };

  /**
   * @param {Object} item a decision row of the register.
   * @returns {HTMLElement} who receives the answer: the row's first agent with role A, which any agent can set, so the operator sees it before signing.
   */
  const UNASSIGNED = "No agent holds role A on this row: answer in its session.";
  const answerTo = (item) => h("p", {class: "muted answer-to"}, item.agent ? ["Your answer goes to ", h("strong", {}, revealed(item.agent)), " as a passkey-signed call that wakes it at once, with the row id and your answer only."] : UNASSIGNED);

  const deniable = (item) => item.deniable || item.kind === "review";
  const withNotes = (item, reason) => [reason, lineNotes(keyOf(item))].filter(Boolean).join(LINE_JOIN).slice(0, DENY_REASON);
  const denialOf = (item, reason) => ({...entryOf(item, "reject", ""), channel: lineNotes(keyOf(item)) ? "call" : "post", reason: withNotes(item, reason), to: item.to});
  const pickable = (item) => !item.held && (collectable(item) || deniable(item));

  const unsettled = (item) => item.reviews.filter((review) => review.status !== "approved");

  const SIGNED_FIELD = {"data-field": ""};

  /**
   * @param {string} value a signed field a sheet shows.
   * @returns {HTMLElement} a node holding exactly that value, which SignItems.unrendered() compares whole.
   */
  const signedField = (value) => h("span", SIGNED_FIELD, revealed(value));

  /**
   * @param {string} parents the review's parent: the commit the diff is drawn against, then for a merge each merged
   * commit, space-joined; "" for a first commit.
   * @returns {HTMLElement} the parent chip; a merge names every merged commit, which the commit keeps as a parent.
   */
  function commitParents(parents) {
    const [first, ...merged] = parents.split(" ").filter(Boolean);
    const title = merged.length
      ? `A merge: the diff is drawn against the first parent ${first}; the commit also keeps ${merged.join(", ")} as parents. All are bound by the review digest`
      : `The parent commit the diff is drawn against, bound by the review digest: ${first || "none, first commit"}`;
    const words = !first ? "first commit" : merged.length ? `merge of ${merged.map((sha) => sha.slice(0, 12)).join(", ")} into ${first.slice(0, 12)}` : `parent ${first.slice(0, 12)}`;
    return h("span", {class: "commit-parent", "data-merge": merged.length ? "true" : null, title}, words);
  }

  /**
   * @param {Object} item a review the sheet lists, pending or lapsed.
   * @returns {Array<HTMLElement>} every field its approval signs: repository, worktree, branch and tree, the parent and
   * commit message approval.py commit records, and the row it hands over with its whole command and directory.
   */
  const reviewFacts = (item) => [
    ...(item.message ? [h("pre", {class: "commit-message", title: "The commit message approval.py commit records, bound by the review digest"}, revealedLines(item.message))] : []),
    h("span", {class: "muted review-facts"}, item.repo ? [signedField(item.repo), " · "] : null, signedField(item.worktree), " · ", signedField(item.branch), " · tree ", signedField(item.tree),
      " · ", commitParents(item.parent || ""),
      " · ", h("span", {class: "rules-digest", title: `MEDUSA rules the diff was masked with, bound by the review digest: ${item.rules_sha256 || "none"}`}, item.rules_sha256 ? `rules ${item.rules_sha256.slice(0, 12)}` : "no rules")),
    ...(item.handover ? [h("div", {class: "command"}, commandChip(item.handover.command, "approve", SIGNED_FIELD)), h("span", {class: "muted"}, revealed(`hands over ${item.handover.task} in `), signedField(item.handover.directory))] : []),
  ];

  /**
   * @param {Object} item an ask the inbox or a sheet lists.
   * @returns {HTMLElement|null} for a commit ask the hook bound a diff to, the branch the granted commit lands on and the
   * parent the diff is drawn against, both bound by its digest (SignItems.boundAsk()); for a read-only git call, the
   * line the hook runs in its place (hardenedLine()); null for any other ask.
   */
  const askFacts = (item) => {
    const hardened = item.kind === "ask" && item.tool === "Bash" ? hardenedLine(item.command || "") : null;
    return hardened ? h("span", {class: "muted ask-runs", title: "The granted read-only git call runs with the repository's hooks, fsmonitor, external diff and textconv off and its pager and signature programs pinned"}, revealed(`runs as ${hardened}`)) : commitFacts(item);
  };

  const commitFacts = (item) => (item.kind === "ask" && item.diff_sha256 ? h("span", {class: "muted ask-facts"},
    h("span", {class: "ask-branch", title: `The branch the granted commit lands on, bound by the ask digest: ${item.branch || "none"}`}, revealed(item.branch ? `onto ${item.branch}` : "no branch")),
    " · ", h("span", {class: "commit-parent", title: `The parent commit the diff is drawn against, bound by the ask digest: ${item.parent || "none, first commit"}`}, item.parent ? `parent ${item.parent.slice(0, 12)}` : "first commit")) : null);

  /**
   * @param {Object[]} items the entries to grant.
   * @returns {Object[]} items after the pending reviews that their commit rows verify and that are not among them yet,
   * and after the approved ones whose approval has expired, which the inbox no longer lists, to be approved again.
   */
  function withReviews(items) {
    const keys = new Set(items.map(keyOf));
    const linked = new Set(items.flatMap((item) => unsettled(item).map((review) => review.id)));
    const pending = state.inbox.filter((entry) => entry.kind === "review" && linked.has(entry.id) && !entry.held && !keys.has(keyOf(entry)));
    const lapsed = [...new Map(items.flatMap((item) => (item.reviews || []).filter((review) => review.status === "expired"))
      .map((review) => [review.id, {...review, kind: "review", title: `Re-approve review ${review.id}`, held: false, sha256: ""}])).values()]
      .filter((entry) => !keys.has(keyOf(entry)));
    return [...pending, ...lapsed, ...items];
  }

  const denyNote = () => `Every entry and every full command that gets declined; each requester learns by post that it was declined, and the reason. After the click ${undoWords()}, and one passkey signature covers the whole selection.`;

  function grantNote(alone, batched) {
    const solos = alone ? ` Each rule and each red-gate review first asks its own signature, one after the other (${alone}).` : "";
    const rest = batched ? ` ${alone ? "Then the" : "The"} passkey signs the rest: reviews with the commit rows that verify them once (valid 2 h), every other entry once more (valid 15 min).` : "";
    return `Every entry and every full command that gets granted.${solos}${rest} After each signature ${undoWords()}.`;
  }

  /**
   * @param {Object[]} items the requests to list, as drawn.
   * @param {string} label the sheet title and toast label.
   * @param {boolean} deny whether the sheet denies instead of grants.
   * @param {Map<string, string>} [picked] per request key the option a choice signs, in place of grantLabel().
   */
  function bulk(items, label, deny, picked) {
    const blocking = deny ? {kept: items, skipped: []} : LineKinds.passing(items, (item) => lineMarksOf(keyOf(item)));
    const skippedWords = blocking.skipped.map((item) => `${LineKinds.gated("Grant", lineMarksOf(keyOf(item)), lineSpanOf).label}: ${item.title}`);
    const usable = blocking.kept.filter((item) => (deny ? deniable(item) : batchable(item) || (Boolean(picked) && picked.has(keyOf(item)) && !item.held && !item.waiver)));
    const alone = deny ? [] : blocking.kept.filter(solo);
    if (!usable.length && !alone.length) {
      toast(`${label}: nothing to ${deny ? "deny" : "grant"}`, skippedWords, false);
      return;
    }
    const labels = new Map([...usable, ...alone].map((item) => [keyOf(item), deny ? "" : picked && picked.has(keyOf(item)) ? picked.get(keyOf(item)) : grantLabel(item)]));
    const rows = [...usable, ...alone].map((item) => h("li", {},
      h("div", {class: "row"}, pill(ITEM_LABELS[item.kind], KIND_TONES[item.kind]), labels.get(keyOf(item)) ? h("span", {class: "muted"}, "→ ", pickChips(labels.get(keyOf(item)))) : null),
      h("strong", {}, revealed(item.title)),
      item.kind === "review" ? reviewFacts(item) : null,
      item.kind === "review" && !deny ? diffBlocks(item) : null,
      item.kind === "operator" ? h("div", {class: "command"}, commandChip(item.command, "approve", SIGNED_FIELD)) : null,
      item.kind === "operator" ? h("span", {class: "muted"}, "in ", signedField(item.directory)) : null,
      item.kind === "ask" ? h("div", {class: "command"}, signedField(item.tool), " ", commandChip(item.command, "approve", SIGNED_FIELD)) : null,
      item.kind === "ask" ? h("span", {class: "muted"}, "in ", signedField(item.cwd)) : null,
      askFacts(item)));
    const confirm = h("button", {type: "button", class: deny ? "btn danger" : "btn primary"}, `${deny ? "Deny" : "Grant"} ${usable.length + alone.length}`);
    const list = h("ul", {class: "mini"}, rows);
    const diffs = new Map(usable.filter((item) => ["review", "ask"].includes(item.kind)).map((item) => [keyOf(item), renderedDiff(item)]));
    const reason = deny ? h("textarea", {class: "field", maxlength: DENY_REASON, rows: 3, placeholder: "e.g. make the gate green first", "data-skills": "", "data-history": "deny"}) : null;
    confirm.addEventListener("click", async () => {
      const view = {opened: new Set(diffView.opened), revealed: revealedKeys(), rendered: new Map(usable.map((item) => [keyOf(item), item])), fields: [...list.querySelectorAll("[data-field]")].map((node) => node.textContent), diffs};
      closeSheet();
      for (const item of alone) {
        if (!(await grantSolo(item))) {
          return;
        }
      }
      if (usable.length && (await submit(usable.map((item) => (deny ? denialOf(item, mentionWire(reason)) : entryOf(item, "approve", labels.get(keyOf(item))))), `${label}: ${usable.length} entries`, undefined, view))) {
        for (const item of usable) {
          if (deny && lineNotes(keyOf(item))) {
            setLineMarks(keyOf(item), []);
          } else if (!deny) {
            await withGrantNotes(item, true);
          }
        }
      }
    });
    const skipped = skippedWords.length ? h("div", {class: "muted bulk-skipped", role: "note", "aria-label": `Skipped: ${skippedWords.length} with blockers`}, h("p", {}, `Skipped, a blocker holds their Grant: ${skippedWords.length}`), h("ul", {class: "mini"}, skippedWords.map((words) => h("li", {}, revealed(words))))) : null;
    openSheet(label, [h("p", {class: "muted"}, deny ? denyNote() : grantNote(alone.length, usable.length)), list, ...(deny ? [reasonChips(reason), h("label", {class: "deny-reason"}, "Reason (optional, every requester reads it)", reason)] : []),
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), deny ? null : openGate(usable, confirm, openItem), confirm), skipped], false);
    (reason || confirm).focus();
  }

  /**
   * @returns {object} the picked items as chosen, and the grant, deny and grant-all-green controls of the Grant menu.
   */
  function selectionActions(items) {
    const green = items.filter(isGreen);
    const chosen = items.filter((item) => ui.selected.has(keyOf(item)));
    const denials = chosen.filter(deniable);
    const grantable = chosen.filter(collectable);
    const first = grantable.length ? null : listedInbox().find((item) => pickable(item) && !ui.selected.has(keyOf(item)));
    const grant = grantable.length
      ? h("button", {type: "button", class: "btn small primary", ...named(`Grant selection (${grantable.length})`), disabled: ui.busy, on: {click: () => bulk(withReviews(chosen), "Grant selection", false)}}, icon("bi-check2-square"), `Grant ${grantable.length}`)
      : h("button", {type: "button", class: "btn small primary", ...named("Select", "Select: nothing is picked yet, this picks the first request listed"), disabled: !first || ui.busy, on: {click: () => toggle(first)}}, icon("bi-check2-square"), "Select");
    return {
      chosen,
      grant,
      deny: h("button", {type: "button", class: "menu-item danger", ...named(`Deny selection (${denials.length})`, `Deny selection (${denials.length}): each requester learns by post that it was declined, and an optional reason; one passkey signature, then ${undoWords()}`), disabled: !denials.length || ui.busy, on: {click: () => bulk(chosen, "Deny selection", true)}}, icon("bi-x-square"), `Deny ${denials.length}`),
      green: h("button", {type: "button", class: "menu-item", ...named(`Grant all green (${green.length})`), disabled: !green.length || ui.busy, on: {click: () => bulk(green, "Grant all green", false)}}, icon("bi-check2-all"), `Grant all green ${green.length}`),
    };
  }

  async function mark(item, until, pinned) {
    const result = await sendJson("/api/inbox/mark", {kind: item.kind, id: item.id, until, pinned});
    if (!result.ok) {
      toast("Marking failed", [`${result.status} ${result.text}`.trim()], false);
    }
    await load();
  }

  function tomorrow() {
    const date = new Date();
    date.setDate(date.getDate() + 1);
    date.setHours(8, 0, 0, 0);
    return date.getTime() / 1000;
  }

  function toggle(item) {
    if (!item || !pickable(item)) {
      return;
    }
    const key = keyOf(item);
    flip(key);
    ui.cursor = Math.max(listedInbox().findIndex((entry) => keyOf(entry) === key), 0);
    markCursor(listedInbox()[ui.cursor]);
    drawInbox();
    drawGrant();
  }

  function reviewsPill(item) {
    if (!item.reviews.length) {
      return null;
    }
    const waiting = unsettled(item).length;
    return pill(`reviews ${item.reviews.length - waiting}/${item.reviews.length} approved`, waiting ? "neutral" : "ok");
  }

  function runButton(item) {
    const waiting = unsettled(item);
    if (!waiting.length) {
      return iconBtn("bi-play-fill", "Run", "btn small primary", () => approveOne(item));
    }
    const stuck = waiting.some((review) => review.status !== "pending" && review.status !== "expired");
    const lapsed = waiting.some((review) => review.status === "expired");
    const verb = lapsed ? "Re-approve" : "Approve";
    const why = stuck
      ? "A review its commit verifies is rejected or unknown to this hub: the run would fail at its verify step"
      : lapsed
        ? `The approval of a review its commit verifies has expired: re-approve the ${waiting.length} reviews, then run it`
        : `Approve the ${waiting.length} reviews its commit verifies, then run it: each red-gate review asks its own signature, the rest goes with the row in one`;
    return h("button", {type: "button", class: "btn small primary", ...named(`${verb} ${waiting.length} and run`, why), disabled: stuck || ui.busy, on: {click: () => (collecting(item) ? collect(item) : bulk(withReviews([item]), `${verb} and run`, false))}}, icon("bi-play-fill"), `${verb} ${waiting.length} and run`);
  }

  const blockedButton = (glyph, word, reason) => h("button", {type: "button", class: "btn small", disabled: true, "data-blocked": "", ...named(word, `${word}: not possible now. ${reason}`)}, icon(glyph), word);

  function actionsFor(item) {
    if (item.held) {
      return [h("span", {class: "muted"}, "takes effect …")];
    }
    const buttons = [];
    const grant = (button) => buttons.push(grantPress(button, item));
    if (item.kind === "review") {
      const button = iconBtn("bi-check-lg", "Grant", "btn small primary", () => approveOne(item));
      grant(button);
      buttons.push(openGate([item], button, openItem));
      buttons.push(denySplit(item));
    } else if (item.kind === "ask") {
      const button = iconBtn("bi-check-lg", "Grant", "btn small primary", () => approveOne(item), "Grant: allow this one call");
      grant(button);
      buttons.push(openGate([item], button, openItem));
    } else if (Answers.pair(item)) {
      buttons.push(...yesNoButtons(item, (label) => (asked(item) ? answerPick(item, label) : chooseOne(item, label))));
    } else if (item.kind === "decision" && item.recommended) {
      grant(h("button", {type: "button", class: "btn small primary", ...named(revealed(`Recommendation: ${shownPick(item.recommended)}`)), on: {click: () => approveOne(item)}}, icon("bi-check-lg"), pickChips(item.recommended)));
    } else if (item.kind === "operator" && item.runnable) {
      grant(runButton(item));
    } else if (item.kind === "operator" && item.blocked) {
      buttons.push(blockedButton("bi-play-fill", "Run", item.blocked));
    } else if (item.kind === "rule") {
      grant(h("button", {type: "button", class: "btn small primary", ...named("Accept", "Accept: the passkey signs exactly this rule, then it applies"), on: {click: () => approveOne(item)}}, icon("bi-shield-check"), "Accept"));
    }
    if (item.deniable) {
      buttons.push(denySplit(item));
    } else if (item.kind === "operator" && item.blocked) {
      buttons.push(blockedButton("bi-x-lg", "Deny", item.blocked));
    }
    if (item.job && !jobOpen(item.job)) {
      buttons.push(iconBtn("bi-x-circle", "Close", "btn small ghost", () => dismissJob(item.job), "Close: hide the console; a done row disappears with it"));
    }
    return buttons;
  }

  function inboxHeadline(item) {
    return h("button", {type: "button", class: "linkish headline", title: "Open", on: {click: () => openItem(item)}}, revealed(item.kind === "operator" ? item.id : item.kind === "ask" ? item.title.split(": ")[0] : item.title));
  }

  /**
   * @param {Object} item an inbox item.
   * @returns {string} what the item waits for once it was clicked: the passkey, the undo window, or the Grant of a
   * Select pick; "" for an item nobody clicked yet.
   */
  function waitOf(item) {
    const to = item.agent ? ` to ${item.agent}` : "";
    if (sending.has(keyOf(item))) {
      return `Clicked: the hub stores the answer and sends it${to} once your passkey signs it`;
    }
    if (item.held) {
      return `Signed: waits out the undo window of a few seconds, then the hub delivers it${to} and the card closes`;
    }
    if (grantMode() === GRANT_SELECT && ui.selected.has(keyOf(item))) {
      const label = chosenLabel(item);
      return `${label === undefined ? "Selected" : `Picked "${shownPick(label)}"`}: Select mode collects it until you press Grant selection at the top; pick it again to take it back`;
    }
    return "";
  }

  /**
   * @param {Object} item an inbox item.
   * @param {Array} actions its Grant and Deny nodes.
   * @returns {HTMLElement|null} one code box with the item's command and diff and the actions in its foot, or null for an
   * item with neither.
   */
  function itemCode(item, actions) {
    const commanded = item.kind === "ask" || (item.kind === "operator" && !asked(item));
    const command = commanded ? h("div", {class: "command", "data-path": item.directory || "-"}, commandChip(item.command, "approve")) : null;
    const where = commanded ? h("span", {class: "muted code-where"}, revealed(`in ${dash(item.directory)}`)) : null;
    const diff = diffBlocks(item);
    return command || diff ? codeBox(keyOf(item), "preview", [command, where, askFacts(item), diff], commanded ? item.command : "", actions, null) : null;
  }

  function inboxItem(item, index) {
    const red = item.kind === "review" && item.gate !== "pass";
    const wait = waitOf(item);
    const actions = dialogLapsed(item) ? [] : actionsFor(item);
    const triaged = item.claude ? status("claude") : item.request && item.request !== "open" ? pill(item.request, REQUEST_TONES[item.request]) : null;
    const code = itemCode(item, actions);
    const classes = ["item", "entry", `k-${item.kind}`, "waiting", isGreen(item) ? "green" : "", red ? "red" : "", item.held ? "held" : "", wait ? "pending" : "", index === ui.cursor ? "cursor" : ""].filter(Boolean).join(" ");
    const done = doneItem(item);
    const selected = grantMode() === GRANT_SELECT ? String(ui.selected.has(keyOf(item))) : null;
    return h("li", {class: classes, "data-index": index, "data-ref": keyOf(item), "data-to": item.to || null, "data-blocked": item.blocked ? "" : null, "data-done": done ? "" : null, "aria-selected": selected, "aria-busy": wait ? "true" : null, title: item.blocked || wait || null},
      h("div", {class: "msg-meta"},
        when(item.ts),
        wait ? h("span", {class: "wait-spin", role: "status", "aria-label": wait, title: wait}) : null,
        done ? pill("done", "ok") : null,
        item.kind === "operator" ? needsStampFor(item.id) : null,
        item.kind === "operator" ? cliPill(item) : null,
        triaged,
        asked(item) ? pill("Decision", KIND_TONES.decision) : pill(ITEM_LABELS[item.kind], KIND_TONES[item.kind]),
        item.kind === "review" ? pill(item.gate === "pass" ? "Gate green" : "Gate red", item.gate === "pass" ? "ok" : "bad") : null,
        reviewsPill(item),
        item.warnings.map((warning) => pill(warning, "bad")),
        item.pinned ? pill("pinned", "violet") : null,
        item.until ? pill(`until ${absolute.format(stampOf(item.until))}`, "neutral") : null),
      h("div", {class: "entry-body"},
        h("div", {class: "route"},
          inboxHeadline(item),
          item.agent ? agentLink(item.agent) : null),
        item.kind === "review" ? h("div", {class: "muted"}, revealed(item.detail), item.score ? revealed(` · ${item.score}`) : "") : null,
        asked(item) ? h("p", {class: "text question"}, revealed(item.title)) : null,
        item.kind === "operator" && item.detail && item.detail !== "-" ? h("p", {class: "text reason"}, revealed(item.detail)) : null,
        item.blocked ? h("p", {class: "item-blocked"}, icon("bi-slash-circle"), item.blocked) : null,
        code,
        item.job ? consoleOf(item.job) : null,
        item.kind === "rule" ? ruleRequestBody(item) : null,
        dialogLapsed(item) ? null : choiceOf(item, () => {}), decisionDocuments(item),
        feedbackList(keyOf(item))),
      h("div", {class: "item-actions line-actions"},
        code ? null : actions,
        h("span", {class: "spacer"}),
        iconBtn("bi-hourglass-split", "1 h", "btn small ghost", () => mark(item, nowSeconds() + 3600, item.pinned), "1 h: snooze for one hour"),
        iconBtn("bi-sunrise", "tomorrow", "btn small ghost", () => mark(item, tomorrow(), item.pinned), "tomorrow: snooze until 8 am tomorrow"),
        item.until ? iconBtn("bi-alarm", "wake", "btn small ghost", () => mark(item, 0, item.pinned), "wake: show again") : null,
        iconBtn(item.pinned ? "bi-pin-angle-fill" : "bi-pin-angle", item.pinned ? "unpin" : "pin", "btn small ghost", () => mark(item, item.until, !item.pinned))));
  }

  function inboxScreen() {
    inboxDom = h("div", {class: "inbox", "data-panel": "tasks/operator"});
    return inboxDom;
  }

  /**
   * @param {Object|undefined} item the listed row the cursor moved to.
   */
  function markCursor(item) {
    cursorMark.key = item ? keyOf(item) : "";
    cursorMark.sig = item ? JSON.stringify(withoutOutput(item)) : "";
  }

  /**
   * @param {Object|undefined} item the drawn row under the cursor (inboxDrawn).
   * @returns {boolean} whether it is the row the cursor last moved to, unchanged since.
   */
  const cursorHeld = (item) => Boolean(item) && keyOf(item) === cursorMark.key && JSON.stringify(withoutOutput(item)) === cursorMark.sig;

  function drawInbox() {
    if (!inboxDom) {
      return;
    }
    const items = listedInbox();
    const marked = items.findIndex((item) => keyOf(item) === cursorMark.key);
    ui.cursor = marked >= 0 ? marked : Math.min(ui.cursor, Math.max(items.length - 1, 0));
    if (!cursorMark.key && items.length) {
      markCursor(items[ui.cursor]);
    }
    const present = new Set(items.map(keyOf));
    for (const key of [...ui.selected]) {
      if (!present.has(key)) {
        ui.selected.delete(key);
      }
    }
    const mode = grantMode();
    const requests = requestItems().map((item) => [keyOf(item), item.request]);
    const sig = JSON.stringify([mode, items.map(withoutOutput), [...ui.selected], [...choices], [...sending], ui.cursor, ui.snoozed, ui.busy, Math.floor(nowSeconds() / 60), diffView.version, state.messages.map((message) => message.id), requests, triage.chip, [...triage.picked]]);
    if (sig === inboxSig) {
      repaintConsoles(items);
      return;
    }
    inboxSig = sig;
    const hidden = openInbox().length - waitingCount();
    const snoozed = h("input", {type: "checkbox", checked: ui.snoozed, on: {change: (event) => {
      ui.snoozed = event.target.checked;
      drawInbox();
    }}});
    const nodes = [
      h("div", {class: "inbox-head"}, h("h2", {class: "group-title"}, "Waits on Operator", counter(waitingCount())), h("span", {class: "spacer"}),
        hidden ? h("label", {class: "check"}, snoozed, `${hidden} snoozed`) : null),
      onLocalhost() ? "" : h("p", {class: "muted"}, "The passkey signs grants only under ", localLink()),
      triageBar(),
      ...inboxRows(items)];
    fadeSwap(inboxDom, nodes, (root, swap) => {
      keepTyping(root, swap);
      if (swapsDue.get(root) === nodes) {
        inboxDrawn = items;
      }
      settleConsoles(items);
    });
  }

  /**
   * @param {Object[]} items the visible inbox items in cursor order.
   * @returns {Array} the open rows, then the done rows (signed within their undo window, or their job ended) under a
   * Done (n) fold at the end, closed until the operator opens it. The open rows page with ◀ n/m ▶ as the leaf holds
   * them (pick c09b4d58), a row off the shown page stays in the list as hidden, and a moved cursor opens the page of its
   * row.
   */
  function inboxRows(items) {
    const rows = items.map((item, index) => [item, index]);
    const live = rows.filter(([item]) => !doneItem(item));
    const done = rows.filter(([item]) => doneItem(item));
    const fold = done.length ? h("details", {class: "inbox-done", open: inboxDoneOpen, on: {toggle: (event) => {
      inboxDoneOpen = event.currentTarget.open;
    }}}, h("summary", {}, `Done (${done.length})`), h("ol", {class: "inbox-list"}, done.map(([item, index]) => inboxItem(item, index)))) : null;
    if (ui.cursor !== inboxPaged.cursor) {
      inboxPaged.cursor = ui.cursor;
      showRow("tasks/operator", live.findIndex(([, index]) => index === ui.cursor));
    }
    const paged = pagedRows("tasks/operator", live, redrawInbox);
    const rowOf = ([item, index]) => {
      const node = inboxItem(item, index);
      node.hidden = !paged.shown.some(([, at]) => at === index);
      return node;
    };
    return [live.length ? h("ol", {class: "inbox-list"}, live.map(rowOf)) : emptyState("All done", "Nothing is waiting for you right now."), live.length ? paged.pager : null, fold].filter(Boolean);
  }

  function openItem(item) {
    if (!item) {
      return;
    }
    if (item.kind === "review") {
      reviewSheet(item.id);
      return;
    }
    const body = [
      h("div", {class: "who"}, pill(ITEM_LABELS[item.kind], KIND_TONES[item.kind]), item.agent ? agentLink(item.agent) : null, when(item.ts)),
      h("p", {class: "text"}, revealed(item.title)),
      item.command && !asked(item) ? h("div", {class: "command"}, commandChip(item.command, "approve"), copyButton(item.command)) : null,
      asked(item) && item.detail && item.detail !== "-" ? h("p", {class: "text reason"}, revealed(item.detail)) : null,
      item.kind === "rule" ? ruleRequestBody(item) : null,
      meta([["Directory", item.directory], ["Warnings", item.warnings.join(", ")], ["Id", item.id]]),
      dialogLapsed(item) ? null : choiceOf(item, closeSheet), decisionDocuments(item),
      h("div", {class: "actions"}, h("span", {class: "spacer"}), (dialogLapsed(item) ? [] : actionsFor(item)).map((node) => {
        node.addEventListener("click", closeSheet);
        return node;
      })),
    ];
    openSheet(ITEM_LABELS[item.kind], body, false);
  }
