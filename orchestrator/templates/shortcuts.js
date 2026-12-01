const Shortcuts = (() => {
  "use strict";
  const SCOPES = [
    ["general", "Everywhere", true], ["home", "Home", true], ["stream", "Stream", true], ["agents", "Agents", true], ["artifacts", "Artifacts", true], ["tasks", "Tasks", true],
    ["inbox", "Tasks › Waits on Operator", true], ["match", "Tasks › Match", true], ["focus", "Focus mode of a card (open)", false], ["resources", "Resources", true], ["rules", "Stream › Controls", true],
    ["control", "Focused row, card, chip or tab", false], ["menu", "Context menu (open)", false], ["palette", "Command palette (open)", false], ["slash", "Skill, agent or task list in a field (/, @, #)", false],
    ["field", "Text field", false], ["composer", "Radio composer field (focused)", false], ["comment", "Comment field: Reject feedback, line or file comment (focused)", false], ["choices", "Choice list (focused)", false], ["sky", "Sky or 3D view (focused)", false], ["tile", "Home tile (focused)", false],
    ["tile-size", "Home tile size handle (focused)", false], ["slider", "Slider, dial or limit (focused)", false], ["cell", "Accounts cell (focused)", false], ["confirm", "Confirm box", false], ["voice", "Voice input (recording)", false],
  ];
  const TABLE = [
    {id: "palette", page: "general", keys: ["Ctrl+k", "/"], label: "Commands, views, agents and AI command", over: true},
    {id: "help", page: "general", keys: ["?"], label: "This sheet of every shortcut; typing filters it"},
    {id: "close", page: "general", keys: ["Escape"], label: "Close the top layer: palette, sheet, sky view, popup, a menu, then the newest notice; works in a text field too", field: true},
    {id: "menu", page: "general", keys: ["ContextMenu", "Shift+F10"], label: "Context menu of the focused element"},
    {id: "go-home", page: "general", keys: ["g h", "1"], label: "Go to Home", go: ["home", null]},
    {id: "go-stream", page: "general", keys: ["g s", "2"], label: "Go to Stream", go: ["stream", null]},
    {id: "go-agents", page: "general", keys: ["g a", "3"], label: "Go to Agents", go: ["agents", null]},
    {id: "go-artifacts", page: "general", keys: ["g w", "4"], label: "Go to Artifacts (worktrees, branches, commits)", go: ["artifacts", null]},
    {id: "go-tasks", page: "general", keys: ["g t", "5"], label: "Go to Tasks", go: ["tasks", null]},
    {id: "go-resources", page: "general", keys: ["g r", "6"], label: "Go to Resources", go: ["resources", null]},
    {id: "go-match", page: "general", keys: ["g m"], label: "Go to Tasks › Match", go: ["match", null]},
    {id: "go-operator", page: "general", keys: ["g o"], label: "Go to Tasks › Waits on Operator", go: ["inbox", null]},
    {id: "go-firewall", page: "general", keys: ["g f"], label: "Go to the Firewall: Stream › Controls", go: ["rules", null]},
    {id: "go-schedules", page: "general", keys: ["g c"], label: "Go to the Schedules (clock) of Stream › Controls", go: ["rules", "schedules"]},
    {id: "sky", page: "general", keys: ["h"], label: "Look at the sky: drag turns the view, wheel or two fingers zoom, Esc ends"},
    {id: "feedback", page: "general", keys: ["f"], label: "Comment on the selected lines of a diff or a command; Deny or Grant sends the comments"},
    {id: "settings", page: "general", keys: [","], label: "Settings and ambience"},
    {id: "bubbles", page: "general", keys: ["b"], label: "Speech bubbles on or off"},
    {id: "radio", page: "general", keys: ["Shift+r"], label: "Radio: post, call or a message to all"},
    {id: "range-next", page: "general", keys: ["p"], label: "Statistics window of the rates chip and Resources: 24 h, 7 d, 30 d, all, then 24 h again", kind: "range", move: 1},
    {id: "range-back", page: "general", keys: ["Shift+p"], label: "Statistics window one step back: all, 30 d, 7 d, 24 h", kind: "range", move: -1},
    {id: "stream-search", page: "stream", keys: ["s"], label: "Search the stream"},
    {id: "inbox-next", page: "inbox", keys: ["j"], label: "Next entry"},
    {id: "inbox-previous", page: "inbox", keys: ["k"], label: "Previous entry"},
    {id: "inbox-select", page: "inbox", keys: ["x"], label: "Select the entry"},
    {id: "inbox-grant", page: "inbox", keys: ["a"], label: "Grant the entry (undo window as set in Settings)"},
    {id: "inbox-open", page: "inbox", keys: ["Enter"], label: "Open the entry"},
    {id: "match-accept", page: "match", keys: ["d"], label: "Accept the front card; on the release card release", kind: "macro", move: "accept"},
    {id: "match-reject", page: "match", keys: ["a"], label: "Reject with feedback; on the release card on to the next card", kind: "macro", move: "reject"},
    {id: "match-later", page: "match", keys: ["w"], label: "Later: on to the next card", kind: "macro", move: "later"},
    {id: "match-undo", page: "match", keys: ["s"], label: "Undo the last step", kind: "macro", move: "undo"},
    {id: "match-github", page: "match", keys: ["o"], label: "GitHub card: open it on GitHub in a new tab; on a GitHub card D approves a PR or comments on an issue, A requests changes or closes, each with the passkey", kind: "macro", move: "github"},
    {id: "match-merge", page: "match", keys: ["m"], label: "GitHub PR card: merge with its own passkey, refused while a check is red", kind: "macro", move: "merge"},
    {id: "match-read", page: "match", keys: ["r"], label: "GitHub card: read, off the deck in this browser until GitHub shows an update", kind: "macro", move: "read"},
    {id: "match-labels", page: "match", keys: ["l"], label: "GitHub card: add or remove labels with the passkey", kind: "macro", move: "labels"},
    {id: "match-accept-all", page: "match", keys: ["Shift+d"], label: "Release card: accept every waiting red-gate risk, nothing is released", kind: "macro", move: "acceptAll"},
    {id: "match-scroll-up", page: "match", keys: ["ArrowUp"], label: "Front card: scroll up", kind: "micro", move: "scrollUp"},
    {id: "match-scroll-down", page: "match", keys: ["ArrowDown"], label: "Front card: scroll down", kind: "micro", move: "scrollDown"},
    {id: "match-file-before", page: "match", keys: ["ArrowLeft"], label: "Front card: the file before the open one", kind: "micro", move: "fileBefore"},
    {id: "match-file-after", page: "match", keys: ["ArrowRight"], label: "Front card: the file after the open one", kind: "micro", move: "fileAfter"},
    {id: "match-file-close", page: "match", keys: ["Tab"], label: "Front card: close the open file", kind: "micro", move: "fileClose"},
    {id: "match-file-reopen", page: "match", keys: ["Shift+Tab"], label: "Front card: reopen the file closed last", kind: "micro", move: "fileReopen"},
    {id: "match-focus", page: "match", keys: ["Enter"], label: "Front card: focus mode, one file per page", kind: "zoom", move: "focusOpen"},
    {id: "focus-fine", page: "focus", keys: ["d"], label: "The file is fine: on to the next file (swipe right)", kind: "page", move: "fine"},
    {id: "focus-flag", page: "focus", keys: ["a"], label: "Flag the file and open its comment field (swipe left)", kind: "page", move: "flag"},
    {id: "focus-skip", page: "focus", keys: ["w"], label: "Skip the file for now: the next page, no verdict", kind: "page", move: "after"},
    {id: "focus-undo", page: "focus", keys: ["s"], label: "Take back the last file verdict", kind: "page", move: "undo"},
    {id: "focus-before", page: "focus", keys: ["ArrowLeft"], label: "The page before, no verdict", kind: "page", move: "before"},
    {id: "focus-after", page: "focus", keys: ["ArrowRight"], label: "The page after, no verdict", kind: "page", move: "after"},
    {id: "focus-up", page: "focus", keys: ["ArrowUp"], label: "Scroll the page up", kind: "page", move: "scrollUp"},
    {id: "focus-down", page: "focus", keys: ["ArrowDown"], label: "Scroll the page down", kind: "page", move: "scrollDown"},
    {id: "focus-close", page: "focus", keys: ["Escape"], label: "Back to the whole card, every verdict kept"},
    {id: "resources-back", page: "resources", keys: ["ArrowLeft"], label: "Previous panel while Overview is off", kind: "step", move: -1},
    {id: "resources-next", page: "resources", keys: ["ArrowRight"], label: "Next panel while Overview is off", kind: "step", move: 1},
    {id: "resources-overview", page: "resources", keys: ["o"], label: "Overview on or off"},
    {id: "resources-reload", page: "resources", keys: ["r"], label: "Reload the sampler files, the accounts and the usage"},
    {id: "artifacts-view", page: "artifacts", keys: ["v"], label: "Next view", kind: "view", view: "artifacts"},
    {id: "artifacts-search", page: "artifacts", keys: ["s"], label: "Tree view: filter by repo, branch, path or agent", kind: "press"},
    {id: "artifacts-reload", page: "artifacts", keys: ["r"], label: "Reload the tree state from pkgmgr", kind: "press"},
    {id: "tasks-view", page: "tasks", keys: ["v"], label: "Next view: List, Board, RASCI, Gantt, Burndown, Dependency graph, Repo × status, 3D", kind: "view", view: "tasks"},
    {id: "tasks-search", page: "tasks", keys: ["s"], label: "Filter: plain words by task, title, worker or branch; key:value tokens such as agent:Main status:open -kind:queue", kind: "press"},
    {id: "task-filter", page: "tasks", keys: ["Shift+f"], label: "Filter panel: the shared filter and the options of this view", kind: "press"},
    {id: "task-actions", page: "tasks", keys: ["a"], label: "Actions menu: prune, apply, discard, undo", kind: "press"},
    {id: "kanban-running", page: "tasks", keys: ["n"], label: "Board: only the running cards, on or off", kind: "press"},
    {id: "kanban-stale-only", page: "tasks", keys: ["Shift+s"], label: "Board: only the stale cards, on or off", kind: "press"},
    {id: "kanban-old", page: "tasks", keys: ["o"], label: "Board: Done cards older than 24 h, shown or hidden", kind: "press"},
    {id: "kanban-apply", page: "tasks", keys: ["y"], label: "Board: apply the staged moves with one passkey", kind: "press"},
    {id: "kanban-discard", page: "tasks", keys: ["x"], label: "Board: discard the staged moves", kind: "press"},
    {id: "kanban-prune", page: "tasks", keys: ["z"], label: "Board: the prune dialog with every stale task ticked", kind: "press"},
    {id: "kanban-columns", page: "tasks", keys: ["c"], label: "Board: the Columns menu, its presets Agents, PRs, Issues and All", kind: "press"},
    {id: "kanban-hidden", page: "tasks", keys: ["Shift+c"], label: "Board: the cards in hidden columns, shown or not", kind: "press"},
    {id: "kanban-lanes", page: "tasks", keys: ["l"], label: "Board: the Lanes picker: Priority, Repository, Account, Type or None", kind: "press"},
    {id: "inbox-chip", page: "inbox", keys: ["c"], label: "Next request kind: Open, Expired, Stale, Failed, All"},
    {id: "inbox-pick-all", page: "inbox", keys: ["Shift+x"], label: "Select every request the kind lists", kind: "press"},
    {id: "inbox-delete", page: "inbox", keys: ["Delete"], label: "Delete the selected requests (passkey, then the undo window)", kind: "press"},
    {id: "controls-back", page: "rules", keys: ["["], label: "Previous Controls tab", kind: "tab", move: -1},
    {id: "controls-next", page: "rules", keys: ["]"], label: "Next Controls tab", kind: "tab", move: 1},
    {id: "controls-apply", page: "rules", keys: ["y"], label: "Apply the staged changes with one passkey", kind: "press"},
    {id: "controls-discard", page: "rules", keys: ["x"], label: "Discard the staged changes", kind: "press"},
    {id: "rules-new", page: "rules", keys: ["n"], label: "Rules: draft a new rule", kind: "press"},
    {id: "firewall-missing", page: "rules", keys: ["m"], label: "Tools: show or hide the settings files missing on this host", kind: "press"},
    {id: "queue-now", page: "rules", keys: ["Shift+n"], label: "Queue: Now, the running and waiting jobs", kind: "press"},
    {id: "queue-settings", page: "rules", keys: ["Shift+s"], label: "Queue: Settings", kind: "press"},
    {id: "queue-learned", page: "rules", keys: ["Shift+l"], label: "Queue: Learned", kind: "press"},
    {id: "control-press", page: "control", keys: ["Enter", "Space"], label: "Open or press it"},
    {id: "menu-move", page: "menu", keys: ["ArrowDown", "ArrowUp"], label: "Next · previous entry"},
    {id: "menu-ends", page: "menu", keys: ["Home", "End"], label: "First · last entry"},
    {id: "menu-run", page: "menu", keys: ["Enter", "Space"], label: "Run the entry; any other key closes the menu"},
    {id: "palette-move", page: "palette", keys: ["ArrowDown", "ArrowUp"], label: "Next · previous command"},
    {id: "palette-run", page: "palette", keys: ["Enter"], label: "Run the command, or the actions the model proposed"},
    {id: "palette-ask", page: "palette", keys: ["Tab"], label: "Send the typed words as AI command"},
    {id: "slash-move", page: "slash", keys: ["ArrowDown", "ArrowUp"], label: "Next · previous skill, agent or task"},
    {id: "slash-insert", page: "slash", keys: ["Enter", "Tab"], label: "Insert the skill, agent or task"},
    {id: "slash-close", page: "slash", keys: ["Escape"], label: "Close the list"},
    {id: "field-send", page: "field", keys: ["Enter"], label: "Send, search or save the field"},
    {id: "field-cancel", page: "field", keys: ["Escape"], label: "Cancel the edit"},
    {id: "composer-back", page: "composer", keys: ["ArrowUp"], label: "Empty field: the message you sent before, again for older ones; with typed text it moves the caret", kind: "history", move: "back"},
    {id: "composer-next", page: "composer", keys: ["ArrowDown"], label: "Back toward your newest message; past it the field empties", kind: "history", move: "next"},
    {id: "composer-search", page: "composer", keys: ["Ctrl+r"], label: "Search your sent messages, as the 🕘 does; Enter fills text, channel and recipient and sends nothing; outside the field the page reloads", kind: "history", move: "search"},
    {id: "comment-back", page: "comment", keys: ["ArrowUp"], label: "Empty field: your latest answer, again for older ones; with typed text it moves the caret", kind: "history", move: "back"},
    {id: "comment-next", page: "comment", keys: ["ArrowDown"], label: "Back toward your latest answer; past it the field empties", kind: "history", move: "next"},
    {id: "comment-search", page: "comment", keys: ["Ctrl+r"], label: "Search your earlier answers, as the 🕘 does; Enter fills the field and sends nothing; outside the field the page reloads", kind: "history", move: "search"},
    {id: "choices-pick", page: "choices", keys: ["1", "2", "3", "4", "5", "6", "7", "8", "9"], label: "Pick that option", text: "1 … 9"},
    {id: "sky-turn", page: "sky", keys: ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"], label: "Turn; with Shift pan"},
    {id: "sky-zoom", page: "sky", keys: ["+", "=", "-", "_"], label: "Zoom in · out"},
    {id: "sky-reset", page: "sky", keys: ["0"], label: "Reset the view"},
    {id: "sky-end", page: "sky", keys: ["Escape"], label: "End the sky view"},
    {id: "tile-zoom", page: "tile", keys: ["+", "=", "-"], label: "Zoom its content in · out"},
    {id: "tile-reset", page: "tile", keys: ["0"], label: "Reset its zoom"},
    {id: "tile-move", page: "tile", keys: ["ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown"], label: "Move the tile"},
    {id: "tile-size", page: "tile-size", keys: ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"], label: "Narrower · wider · lower · taller"},
    {id: "slider-step", page: "slider", keys: ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"], label: "One step down or up"},
    {id: "slider-page", page: "slider", keys: ["PageUp", "PageDown"], label: "A big step up · down"},
    {id: "slider-ends", page: "slider", keys: ["Home", "End"], label: "Dial: lowest · highest"},
    {id: "slider-drop", page: "slider", keys: ["Escape"], label: "Limit: drop the staged value"},
    {id: "cell-edit", page: "cell", keys: ["Enter"], label: "Edit the cell in place; in its input Enter or leaving the cell saves only that field"},
    {id: "cell-restore", page: "cell", keys: ["Escape"], label: "In the cell's input: restore the old value"},
    {id: "confirm-cancel", page: "confirm", keys: ["Escape"], label: "Cancel"},
    {id: "voice-stop", page: "voice", keys: ["Escape"], label: "Stop recording and drop it"},
  ];
  const GESTURES = [
    ["Right-click", "Context menu: the element's commands, then the tab's, then the general ones"],
    ["Shift+right-click", "The browser's own context menu"],
    ["Right-click on a sent message", "Stream and Radio log: Use again fills the composer with its text, channel and recipient; nothing is sent"],
    ["Click · right-click on an answer chip", "Comment fields: a click fills an empty field or adds a new line, nothing is sent; right-click › Forget drops the answer from the cloud and the history"],
    ["Drag · wheel", "3D: turn, right drag pans, wheel zooms"],
    ["Ctrl+wheel", "Home tile: zoom its content"],
    ["🎙 hold", "Voice input into the agent field or the command line, never sent automatically"],
    ["PTT hold · Space held", "Radio: records while held, releasing sends it as a voice message; sliding off or Esc drops it; a click or Enter sends the typed text"],
  ];
  const MODIFIERS = ["Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock"];
  const NAMED = {ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→", Escape: "Esc", ContextMenu: "Menu key", PageUp: "PgUp", PageDown: "PgDn", Enter: "Enter", Tab: "Tab", Space: "Space", Home: "Home", End: "End", F10: "F10", Delete: "Del"};
  const SHIFTED = /^(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?/;
  const page = (scope) => SCOPES.find(([id]) => id === scope) || null;
  const entry = (id) => TABLE.find((item) => item.id === id) || null;
  const leadOf = (key) => key.split(" ")[0];

  /**
   * @param {KeyboardEvent} event a keydown.
   * @returns {string} its chord as the table writes it, such as "d", "Shift+d", "Ctrl+k", "?" or "Shift+Tab"; Shift
   * is named only for letters and named keys, since it already shapes "?" or "+"; "" for a bare modifier.
   */
  function chordOf(event) {
    const key = event.key === " " ? "Space" : event.key;
    if (!key || MODIFIERS.includes(key)) {
      return "";
    }
    const single = [...key].length === 1;
    const letter = single && /^[a-z]$/i.test(key);
    return [(event.ctrlKey || event.metaKey) && "Ctrl", event.altKey && "Alt", event.shiftKey && (letter || !single) && "Shift", letter ? key.toLowerCase() : key].filter(Boolean).join("+");
  }

  /**
   * @param {string} key a table key, one chord or a sequence such as "g m".
   * @returns {string} how the page shows it: "G M", "Shift+D", "Ctrl+K", "←".
   */
  function shownKey(key) {
    return key.split(" ").map((chord) => {
      const base = chord.replace(SHIFTED, "");
      const mods = chord.slice(0, chord.length - base.length);
      return `${mods}${Object.hasOwn(NAMED, base) ? NAMED[base] : base.length === 1 ? base.toUpperCase() : base}`;
    }).join(" ");
  }

  /**
   * @param {string} id a table id.
   * @returns {string} its keys as shown, alternatives joined by " or "; "" for an unknown id.
   */
  function shown(id) {
    const found = entry(id);
    return found ? found.text || found.keys.map(shownKey).join(" or ") : "";
  }

  /**
   * @param {string} id a table id.
   * @param {string} text a tooltip.
   * @returns {string} the tooltip with the key after a middle dot, such as "Accept · D"; text alone for an unknown id.
   */
  function hint(id, text) {
    const keys = shown(id);
    return keys ? `${text} · ${keys}` : text;
  }

  /**
   * @param {string} scope a page scope, such as ui.screen.
   * @param {string} key a chord or a sequence.
   * @returns {object|null} the entry the key runs there: the page's own first, then the general one.
   */
  function find(scope, key) {
    return TABLE.find((item) => item.page === scope && item.keys.includes(key)) || TABLE.find((item) => item.page === "general" && item.keys.includes(key)) || null;
  }

  /**
   * @param {string} scope a page scope.
   * @param {string} chord a chord.
   * @returns {boolean} whether a sequence on that page starts with the chord, such as "g" for "g m".
   */
  function leads(scope, chord) {
    return TABLE.some((item) => (item.page === scope || item.page === "general") && item.keys.some((key) => key.includes(" ") && leadOf(key) === chord));
  }

  /**
   * @param {string} scope a page scope.
   * @param {string} kind the kind of its entries, such as "macro", "micro" or "step".
   * @returns {object} {key: move} of those entries.
   */
  function moves(scope, kind) {
    return Object.fromEntries(TABLE.filter((item) => item.page === scope && item.kind === kind).flatMap((item) => item.keys.map((key) => [key, item.move])));
  }

  /**
   * @param {string} screen a screen id of Nav.
   * @returns {string|null} the id of the entry that opens that screen with no view.
   */
  function goOf(screen) {
    const found = TABLE.find((item) => item.go && item.go[0] === screen && item.go[1] === null);
    return found ? found.id : null;
  }

  /**
   * @param {Array<number>} cycle window lengths in seconds from the shortest on, 0 for the whole history last.
   * @param {number} current the window shown now, 0 for all.
   * @param {number} step 1 for the next longer window, -1 for the one before.
   * @returns {number} the neighbour in the cycle, wrapping from the last to the first and back; a window outside the
   * cycle, such as 1 h or a dragged span, steps to the nearest cycle window longer (1) or shorter (-1) than itself.
   */
  function rangeStep(cycle, current, step) {
    const at = cycle.indexOf(current);
    if (at >= 0) {
      return cycle[(at + step + cycle.length) % cycle.length];
    }
    const length = (seconds) => (seconds === 0 ? Infinity : seconds);
    const longer = cycle.filter((seconds) => length(seconds) > length(current));
    const shorter = cycle.filter((seconds) => length(seconds) < length(current));
    if (step > 0) {
      return longer.length ? longer[0] : cycle[0];
    }
    return shorter.length ? shorter[shorter.length - 1] : cycle[cycle.length - 1];
  }

  function canonical(key) {
    return key.split(" ").every((chord) => {
      const base = chord.replace(SHIFTED, "");
      const shift = chord.slice(0, chord.length - base.length).includes("Shift");
      const letter = /^[a-z]$/.test(base);
      return base !== "" && (letter || Object.hasOwn(NAMED, base) ? true : [...base].length === 1 && !/[A-Z]/.test(base) && !shift);
    });
  }

  /**
   * @param {Array<object>} table entries of the shape of TABLE.
   * @returns {Array<string>} every flaw: an unknown scope, a duplicate id, a key not written as chordOf() writes it,
   * and two entries taking one key on one page, where a page also holds the general entries and a sequence lead
   * such as "g" may not be a key of its own.
   */
  function problems(table) {
    const found = [];
    table.forEach((item, index) => {
      if (!page(item.page)) {
        found.push(`${item.id}: unknown page ${item.page}`);
      }
      if (table.findIndex((other) => other.id === item.id) !== index) {
        found.push(`${item.id}: duplicate id`);
      }
      item.keys.filter((key) => !canonical(key)).forEach((key) => found.push(`${item.id}: key ${key} is not a chord`));
    });
    for (const [scope, , isPage] of SCOPES) {
      const active = table.filter((item) => item.page === scope || (isPage && item.page === "general"));
      const owners = new Map();
      active.forEach((item) => item.keys.forEach((key) => owners.set(key, [...(owners.get(key) || []), item.id])));
      for (const [key, ids] of owners) {
        if (ids.length > 1) {
          found.push(`${scope}: ${key} taken by ${ids.join(", ")}`);
        }
        if (!key.includes(" ") && [...owners.keys()].some((other) => other.includes(" ") && leadOf(other) === key)) {
          found.push(`${scope}: ${key} is also the lead of a sequence`);
        }
      }
    }
    return [...new Set(found)];
  }

  /**
   * @param {string} query what the operator typed into the sheet's field.
   * @returns {Array<object>} {scope, title, rows: [[keys, label]]} per scope in SCOPES order, then the mouse, touch and
   * voice gestures; only rows whose keys, label or scope title hold the query, case-insensitive; empty groups left out.
   */
  function sheet(query) {
    const words = String(query || "").trim().toLowerCase();
    const hit = (...texts) => !words || texts.some((text) => text.toLowerCase().includes(words));
    const groups = SCOPES.map(([scope, title]) => ({scope, title, rows: TABLE.filter((item) => item.page === scope).map((item) => [shown(item.id), item.label]).filter(([keys, label]) => hit(keys, label, title))}));
    groups.push({scope: "gestures", title: "Mouse, touch and voice", rows: GESTURES.filter(([keys, label]) => hit(keys, label, "Mouse, touch and voice"))});
    return groups.filter((group) => group.rows.length);
  }

  return {SCOPES, TABLE, GESTURES, chordOf, shownKey, shown, hint, entry, find, leads, moves, goOf, rangeStep, problems, sheet};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Shortcuts;
}
