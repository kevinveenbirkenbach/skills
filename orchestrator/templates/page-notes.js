  const NOTES_KEY = "secret-tool lookup application kvb-memory-copy";
  const NOTES_LABELS = {hours: "Hours between two copies", daily: "Days kept", weekly: "Weeks kept", monthly: "Months kept"};
  const notesPage = {view: null, problem: "", search: "", note: "", versions: null, commit: "", changes: null, dom: null};

  async function fetchNotes() {
    const found = await getJson("/api/notes");
    Object.assign(notesPage, found.ok && found.data ? {view: found.data, problem: ""} : {problem: fail(found)[0]});
    drawNotes();
  }

  async function openNote(note) {
    Object.assign(notesPage, {note, versions: null, commit: "", changes: null});
    showRow("note-versions", 0);
    drawNotes();
    const found = await getJson(`/api/notes/versions?note=${encodeURIComponent(note)}`);
    if (notesPage.note !== note) {
      return;
    }
    Object.assign(notesPage, found.ok && found.data ? {versions: found.data} : {problem: found.text.slice(0, 200)});
    drawNotes();
    if (notesPage.versions) {
      openChanges(notesPage.versions.versions[0].commit);
    }
  }

  async function openChanges(commit) {
    const {note} = notesPage;
    Object.assign(notesPage, {commit, changes: null});
    const found = await getJson(`/api/notes/changes?note=${encodeURIComponent(note)}&commit=${commit}`);
    if (notesPage.note !== note || notesPage.commit !== commit) {
      return;
    }
    Object.assign(notesPage, found.ok && found.data ? {changes: found.data} : {problem: found.text.slice(0, 200)});
    drawNotes();
  }

  /**
   * @param {string[][]} changes the arguments of each notes change (Notes, Circles), signed under one passkey.
   * @param {string} label what the passkey prompt and the toast name.
   * @param {Function} drawAgain reads and draws the page that asked; it gets whether the hub took the changes.
   */
  async function signNoteChanges(changes, label, drawAgain) {
    const items = changes.map((argv) => ({kind: "notes", argv}));
    const signed = await proofFor(items, label, undefined, changes.map((argv) => SignItems.items.notes(argv)));
    if (signed === null) {
      return;
    }
    const result = await sendJson("/api/notes", {items, proof: signed.proof});
    toast(result.ok ? label : `${label}: not changed`, result.ok ? ["→ runner; its console says how it ended"] : fail(result), result.ok);
    drawAgain(result.ok);
  }

  const signNotes = (argv, label) => signNoteChanges([argv], label, fetchNotes);

  /**
   * @param {Object} row a version of the open note.
   * @param {number} at its place, 0 for the newest.
   * @returns {HTMLElement} its line: time, agent and the ways back; the newest one and a deletion have none of their own.
   */
  function versionLine(row, at) {
    const {name} = Notes.parts(notesPage.note);
    const stamp = absolute.format(stampOf(row.at));
    const one = at === 0 || row.gone ? null : h("button", {type: "button", class: "btn small accept", "data-note-back": row.commit, "data-tip": "Makes this version the newest one, with your passkey", on: {click: () => signNotes(Notes.back(row.commit, notesPage.note), `Bring back ${name} of ${stamp}`)}}, icon("bi-arrow-counterclockwise"), "Bring back");
    const all = h("button", {type: "button", class: "btn small ghost", "data-memory-back": row.commit, "data-tip": "Every note of every project as it was then", on: {click: () => signNotes(Notes.back(row.commit, ""), `Bring back every note of ${stamp}`)}}, "All notes of then");
    return h("tr", {"data-version": row.commit, class: row.commit === notesPage.commit ? "picked" : null},
      h("td", {}, h("button", {type: "button", class: "btn small ghost", "aria-pressed": String(row.commit === notesPage.commit), "data-tip": "Shows what this version changed", on: {click: () => openChanges(row.commit)}}, when(row.at))),
      h("td", {}, row.agent), h("td", {}, row.gone ? pill("deleted", "warn") : null), h("td", {class: "note-ways"}, one, all));
  }

  function changesBox() {
    const {changes} = notesPage;
    if (!changes) {
      return h("p", {class: "muted"}, "Reading what this version changed.");
    }
    if (changes.withheld) {
      return h("p", {class: "muted", "data-withheld": ""}, `No text is shown: ${changes.withheld}.`);
    }
    return h("pre", {class: "note-changes", tabindex: "0", "aria-label": "What this version changed"}, changes.lines.map((line) => h("span", {"data-kind": Notes.kind(line)}, `${line}\n`)));
  }

  function noteBox() {
    if (!notesPage.note) {
      return h("p", {class: "muted"}, "Pick a note to see its versions.");
    }
    const {project, name} = Notes.parts(notesPage.note);
    const head = h("h3", {}, name, " ", h("span", {class: "muted"}, project));
    if (!notesPage.versions) {
      return h("div", {class: "stack"}, head, h("p", {class: "muted"}, "Reading its versions."));
    }
    const {versions, more} = notesPage.versions;
    const body = h("tbody", {});
    const pages = pagedInto("note-versions", body, versions.map(versionLine));
    return h("div", {class: "stack", "data-note": notesPage.note}, head,
      h("div", {class: "data-scroll"}, h("table", {class: "table note-versions", "aria-label": `Versions of ${name}`}, h("thead", {}, h("tr", {}, ["Changed", "Agent", "", "Way back"].map((cell) => h("th", {scope: "col"}, cell)))), body)), pages,
      more ? h("p", {class: "muted"}, `${more} older versions are in the history of the laptop.`) : null, changesBox());
  }

  /**
   * @returns {Element[]} the names of the notes the search finds, one page of them, and the pager.
   */
  function noteList() {
    const names = h("ul", {class: "note-list", "aria-label": "Notes"});
    return [names, pagedInto("note-list", names, Notes.found(notesPage.view.notes, notesPage.search).map((row) => {
      const {project, name} = Notes.parts(row.note);
      return h("li", {}, h("button", {type: "button", class: "btn ghost", "data-open-note": row.note, "data-tip": "Shows the versions of this note", "aria-pressed": String(row.note === notesPage.note), on: {click: () => openNote(row.note)}}, name, " ", h("span", {class: "muted"}, project), row.gone ? pill("deleted", "warn") : null));
    }))];
  }

  function pagedLines(key, lines) {
    const list = h("ul", {});
    return [list, pagedInto(key, list, lines)];
  }

  function historyBlock() {
    const {view} = notesPage;
    if (view.problem) {
      return h("section", {class: "card stack", "aria-label": "History"}, h("h2", {}, "History"), h("p", {class: "muted"}, view.problem));
    }
    const looked = "at" in view.round;
    const {held, unread} = looked ? view.round : {held: [], unread: []};
    const list = h("div", {class: "note-pick"}, noteList());
    const search = h("input", {class: "field", type: "search", value: notesPage.search, placeholder: "Find a note", "aria-label": "Find a note", "data-no-history": "filters the list while typing", on: {input: () => {
      notesPage.search = search.value;
      showRow("note-list", 0);
      list.replaceChildren(...noteList());
    }}});
    return h("section", {class: "card stack", "aria-label": "History"}, h("h2", {}, "History"), h("p", {class: "muted", "data-looked": String(looked)}, looked ? ["Looked at ", when(view.round.at)] : "The first look at the notes has not ended yet, the next one follows within four minutes", ". A version brought back becomes the newest one; nothing is lost by it."),
      held.length ? h("div", {class: "stack-tight", "data-held": String(held.length)}, h("p", {}, "The leak check names these notes, so they stay out of every copy:"), pagedLines("notes-held", held.map((row) => h("li", {}, `${row.note}, line ${row.line}: ${row.name}`)))) : null,
      unread.length ? h("div", {class: "stack-tight"}, h("p", {}, "No version is kept of these, they are no plain files of their own:"), pagedLines("notes-unread", unread.map((row) => h("li", {}, `${row.note}: ${row.reason}`)))) : null,
      h("div", {class: "note-columns"}, h("div", {class: "stack"}, search, list), noteBox()));
  }

  function copyLine(row) {
    const {tone, text} = Notes.standing(row);
    const why = row.problem ? row.problem : row.away;
    return h("tr", {"data-target": row.target}, h("th", {scope: "row"}, row.target), h("td", {}, pill(text, tone)), h("td", {}, row.copied === null ? "–" : when(row.copied)), h("td", {}, row.checked === null ? "–" : when(row.checked)), h("td", {class: "muted"}, dash(why)));
  }

  /**
   * @returns {HTMLElement} the copies outside the laptop: per target its newest copy and check, and the form that sets
   * where, how often and how many, signed with the passkey.
   */
  function copiesBlock() {
    const {copies} = notesPage.view;
    const numbers = Object.fromEntries(Notes.NUMBERS.map((name) => [name, h("input", {class: "field", type: "number", min: "1", max: "999", value: String(copies[name]), name, "data-no-history": "a number edited in place", "aria-label": NOTES_LABELS[name]})]));
    const paused = h("input", {type: "checkbox", role: "switch", name: "paused", "aria-label": "Pause the copies", checked: copies.paused ? true : null});
    const targets = h("textarea", {class: "field", name: "targets", rows: "3", spellcheck: "false", "data-no-history": "folders edited in place", "aria-label": "Target folders, one per line", placeholder: "/media/disk/notes\nsftp:me@server:/srv/notes"}, copies.targets.map((row) => row.target).join("\n"));
    const save = () => signNotes(Notes.set({...Object.fromEntries(Notes.NUMBERS.map((name) => [name, numbers[name].value])), paused: paused.checked, targets: Notes.targets(targets.value)}), "Set the copies of the notes");
    return h("section", {class: "card stack", "aria-label": "Copies"}, h("h2", {}, "Copies outside the laptop"),
      copies.targets.length
        ? h("div", {class: "data-scroll"}, h("table", {class: "table note-copies"}, h("thead", {}, h("tr", {}, ["Target", "State", "Newest copy", "Last good check", "Reason"].map((cell) => h("th", {scope: "col"}, cell)))), h("tbody", {}, copies.targets.map(copyLine))))
        : h("p", {"data-no-target": ""}, "No target is set: only the history on this laptop runs."),
      h("form", {class: "settings stack notes-form", "aria-label": "Copies of the notes", on: {submit: (event) => {
        event.preventDefault();
        save();
      }}}, h("label", {}, "Target folders, one per line", targets), h("div", {class: "note-numbers"}, Notes.NUMBERS.map((name) => h("label", {}, NOTES_LABELS[name], numbers[name]))), h("label", {class: "row"}, paused, " Pause the copies"),
      h("div", {class: "actions"}, h("button", {type: "submit", class: "btn accept", "data-tip": "Signs where, how often and how many copies are kept"}, icon("bi-key"), "Save with the passkey"))),
      h("p", {class: "muted"}, "restic encrypts every copy. Keep its key in your password safe as well; this prints it: ", h("code", {}, NOTES_KEY), " ", copyButton(NOTES_KEY)));
  }

  function drawNotes() {
    if (!notesPage.dom || !notesPage.dom.isConnected) {
      return;
    }
    const problem = notesPage.problem ? h("p", {class: "pill", "data-tone": "bad", role: "alert"}, notesPage.problem) : null;
    notesPage.dom.replaceChildren(...[problem, notesPage.view && sectionPages("rules/notes", [historyBlock(), copiesBlock()])].filter(Boolean));
  }

  /**
   * @returns {HTMLElement} Controls › Notes (452): the notes of the agents with their versions, what each changed and
   * the way back, and the encrypted copies outside the laptop.
   */
  function notesPanel() {
    notesPage.dom = h("div", {class: "stack"});
    window.setTimeout(fetchNotes, 0);
    return h("section", {class: "stack notes-panel", "aria-label": "Notes"}, notesPage.dom);
  }
