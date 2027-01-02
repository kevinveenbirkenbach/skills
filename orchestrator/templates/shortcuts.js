const Shortcuts = (() => {
  "use strict";
  const SCOPES = [
    ["general", "Everywhere", true], ["home", "Home", true], ["stream", "Stream", true], ["agents", "Agents", true], ["artifacts", "Artifacts", true], ["tasks", "Tasks", true],
    ["inbox", "Tasks › Waits on Operator", true], ["match", "Tasks › Match", true], ["queue", "Tasks › Queue", true, ["tasks", "queue"]], ["focus", "Focus mode of a card (open)", false], ["resources", "Resources", true], ["rules", "Controls", true],
    ["harbour", "Harbour", true], ["tour", "Harbour tour or presentation mode (on)", false],
    ["audit", "Stream › Audit", true],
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
    {id: "go-data", page: "general", keys: ["g d", "7"], label: "Go to Data", go: ["data", null]},
    {id: "go-match", page: "general", keys: ["g m"], label: "Go to Tasks › Match", go: ["match", null]},
    {id: "go-operator", page: "general", keys: ["g o"], label: "Go to Tasks › Waits on Operator", go: ["inbox", null]},
    {id: "go-firewall", page: "general", keys: ["g f"], label: "Go to the Firewall: Controls", go: ["rules", null]},
    {id: "go-schedules", page: "general", keys: ["g c"], label: "Go to the Schedules (clock) of Controls", go: ["rules", "schedules"]},
    {id: "sky", page: "general", keys: ["h"], label: "Look at the sky: drag turns the view, wheel or two fingers zoom, Esc ends"},
    {id: "feedback", page: "general", keys: ["f"], label: "Comment on the selected lines of a diff or a command; Deny or Grant sends the comments"},
    {id: "settings", page: "general", keys: [","], label: "Settings and ambience"},
    {id: "bubbles", page: "general", keys: ["b"], label: "Speech bubbles on or off"},
    {id: "radio", page: "general", keys: ["Shift+r"], label: "Radio: post, call or a message to all"},
    {id: "radio-mute", page: "general", keys: ["Shift+m"], label: "Radio: mute or unmute; muted is Silence, kept in this browser, and MAYDAY, PAN-PAN and Sécurité still sound"},
    {id: "range-next", page: "general", keys: ["p"], label: "Statistics window of the status strip and Resources: 24 h, 7 d, 30 d, all, then 24 h again", kind: "range", move: 1},
    {id: "range-back", page: "general", keys: ["Shift+p"], label: "Statistics window one step back: all, 30 d, 7 d, 24 h", kind: "range", move: -1},
    {id: "stream-search", page: "stream", keys: ["s"], label: "Search the stream"},
    {id: "stream-view", page: "stream", keys: ["v"], label: "Next view: Lines, List and content, Cards, Grouped, Columns, Timeline", kind: "press"},
    {id: "stream-view-back", page: "stream", keys: ["Shift+v"], label: "Previous view", kind: "press"},
    {id: "audit-view", page: "audit", keys: ["v"], label: "Next view: Lines, List and content, Cards, Grouped, Columns, Timeline", kind: "press"},
    {id: "audit-view-back", page: "audit", keys: ["Shift+v"], label: "Previous view", kind: "press"},
    {id: "inbox-next", page: "inbox", keys: ["j"], label: "Next entry"},
    {id: "inbox-previous", page: "inbox", keys: ["k"], label: "Previous entry"},
    {id: "inbox-select", page: "inbox", keys: ["x"], label: "Select the entry"},
    {id: "inbox-grant", page: "inbox", keys: ["a"], label: "Grant the entry (undo window as set in Settings)"},
    {id: "inbox-open", page: "inbox", keys: ["Enter"], label: "Open the entry"},
    {id: "match-accept", page: "match", keys: ["d"], label: "Accept the front card; while a file is unseen the next unseen file opens instead; on the release card release", kind: "macro", move: "accept"},
    {id: "match-reject", page: "match", keys: ["a"], label: "Reject with feedback; on the release card on to the next card", kind: "macro", move: "reject"},
    {id: "match-later", page: "match", keys: ["q"], label: "Later: on to the next card; in a deck where no card needs you, ⏸ pauses its rotation and ▶ resumes it", kind: "macro", move: "later"},
    {id: "match-undo", page: "match", keys: ["Backspace"], label: "Undo the last step", kind: "macro", move: "undo"},
    {id: "match-card-before", page: "match", keys: ["w"], label: "The card before: steps back one card, decides and undoes nothing; also in the Home Match tile and an idle deck", kind: "macro", move: "before"},
    {id: "match-card-after", page: "match", keys: ["s"], label: "The next card: turns the front card to the back, decides nothing and stamps no Later; also in the Home Match tile and an idle deck, where it moves on instead of pausing", kind: "macro", move: "after"},
    {id: "match-head-before", page: "match", keys: ["PageUp"], label: "Front card: jump to the previous file", kind: "micro", move: "headBefore"},
    {id: "match-head-after", page: "match", keys: ["PageDown"], label: "Front card: jump to the next file", kind: "micro", move: "headAfter"},
    {id: "match-github", page: "match", keys: ["o"], label: "GitHub card: open it on GitHub in a new tab; on a GitHub card D approves a PR or comments on an issue, A requests changes or closes, each with the passkey", kind: "macro", move: "github"},
    {id: "match-merge", page: "match", keys: ["m"], label: "GitHub PR card: merge with its own passkey, refused while a check is red", kind: "macro", move: "merge"},
    {id: "match-read", page: "match", keys: ["r"], label: "GitHub card: read, off the deck in this browser until GitHub shows an update", kind: "macro", move: "read"},
    {id: "match-labels", page: "match", keys: ["l"], label: "GitHub card: add or remove labels with the passkey", kind: "macro", move: "labels"},
    {id: "match-accept-all", page: "match", keys: ["Shift+d"], label: "Release card: accept every waiting red-gate risk, nothing is released", kind: "macro", move: "acceptAll"},
    {id: "match-scroll-up", page: "match", keys: ["ArrowUp"], label: "Front card: scroll up", kind: "micro", move: "scrollUp"},
    {id: "match-scroll-down", page: "match", keys: ["ArrowDown"], label: "Front card: scroll down", kind: "micro", move: "scrollDown"},
    {id: "match-file-before", page: "match", keys: ["ArrowLeft"], label: "Front card: the file before the open one", kind: "micro", move: "fileBefore"},
    {id: "match-file-after", page: "match", keys: ["ArrowRight"], label: "Front card: the file after the open one", kind: "micro", move: "fileAfter"},
    {id: "match-picture", page: "match", keys: ["z"], label: "Front card: its first picture large; there the arrow keys go to the next, S shows two side by side, Z or Esc closes; without one the views of the first changed picture in an open file, Tab goes on from there", kind: "micro", move: "picture"},
    {id: "match-file-close", page: "match", keys: ["Tab"], label: "Front card: close the open file; on the Release card the next row that needs a manual release, nothing is released; Space runs its main action", kind: "micro", move: "fileClose"},
    {id: "match-file-reopen", page: "match", keys: ["Shift+Tab"], label: "Front card: reopen the file closed last; on the Release card the previous row that needs a manual release", kind: "micro", move: "fileReopen"},
    {id: "match-focus", page: "match", keys: ["Enter"], label: "Front card: file mode (focus mode), one file per page", kind: "zoom", move: "focusOpen"},
    {id: "match-mode", page: "match", keys: ["e"], label: "Card mode ⇄ file mode: E opens file mode on the front card at its first file, E again goes back to the whole card; also in the Home Match tile and an idle deck", kind: "zoom", move: "focusToggle"},
    {id: "match-full", page: "match", keys: ["Shift+f"], label: "Card size: Normal, Wide, Full, then Normal again, as the size button in the card head; Full fills the room between the top navigation and the bottom bar, the deck on a rail left of it, the buttons on a rail right; kept in this browser, never in the Home Match tile", kind: "zoom", move: "sizeCycle"},
    {id: "match-space", page: "match", keys: ["Space"], label: "File mode, on the summary: accept the card; a held Space does nothing; on the Release card the main action of the row Tab stands on", kind: "zoom", move: "space"},
    {id: "match-overview", page: "match", keys: ["c"], label: "File mode: the summary page, again the file you left; comma does the same, in file mode ahead of Settings", kind: "zoom", move: "overview"},
    {id: "match-select-all", page: "match", keys: ["x"], label: "File mode: every file fine, a file never opened keeps Accept disabled", kind: "zoom", move: "selectAll"},
    {id: "match-select-none", page: "match", keys: ["Shift+x"], label: "File mode: every verdict removed", kind: "zoom", move: "selectNone"},
    {id: "focus-overview", page: "focus", keys: ["c", ","], label: "The summary page; again the file you left (C left hand, comma right hand)", kind: "page", move: "overview"},
    {id: "focus-select-all", page: "focus", keys: ["x"], label: "Every file fine, a file never opened keeps Accept disabled", kind: "page", move: "selectAll"},
    {id: "focus-select-none", page: "focus", keys: ["Shift+x"], label: "Every verdict removed", kind: "page", move: "selectNone"},
    {id: "focus-fine", page: "focus", keys: ["d"], label: "The file is fine: on to the next file (swipe right); on the summary D, held too, stops and decides nothing", kind: "page", move: "fine"},
    {id: "focus-flag", page: "focus", keys: ["a"], label: "Flag the file and open its comment field, or go on to the next file when it holds a comment (swipe left); on the summary Cancel: reject the card", kind: "page", move: "flag"},
    {id: "focus-card-before", page: "focus", keys: ["w"], label: "The file before in the stream, no verdict; never another card", kind: "page", move: "cardBefore"},
    {id: "focus-card-after", page: "focus", keys: ["s"], label: "The next file in the stream, after the last the summary, no verdict; never another card", kind: "page", move: "cardAfter"},
    {id: "focus-skip", page: "focus", keys: ["PageDown"], label: "Skip the file for now: the next page, no verdict; on the summary Skip: on to the next card", kind: "page", move: "after"},
    {id: "focus-undo", page: "focus", keys: ["Backspace"], label: "Take back the last file verdict", kind: "page", move: "undo"},
    {id: "focus-accept", page: "focus", keys: ["Space"], label: "Summary: accept the card on a fresh press, a held Space does nothing; the next card opens in file mode", kind: "page", move: "accept"},
    {id: "focus-release", page: "focus", keys: ["Tab"], label: "Summary: the first Tab releases the read files, each seen file not judged yet counts fine and Accept turns ready; the second Tab accepts the card", kind: "page", move: "release"},
    {id: "focus-unrelease", page: "focus", keys: ["Shift+Tab"], label: "Summary: take back the first Tab, its fine verdicts and the ready Accept", kind: "page", move: "unrelease"},
    {id: "focus-before", page: "focus", keys: ["ArrowLeft"], label: "The page before, no verdict", kind: "page", move: "before"},
    {id: "focus-after", page: "focus", keys: ["ArrowRight"], label: "The page after, no verdict", kind: "page", move: "after"},
    {id: "focus-up", page: "focus", keys: ["ArrowUp"], label: "Scroll the page up", kind: "page", move: "scrollUp"},
    {id: "focus-down", page: "focus", keys: ["ArrowDown"], label: "Scroll the page down", kind: "page", move: "scrollDown"},
    {id: "focus-close", page: "focus", keys: ["Escape", "e"], label: "Back to card mode, the whole card, every verdict kept"},
    {id: "resources-back", page: "resources", keys: ["ArrowLeft"], label: "Previous panel while Overview is off", kind: "step", move: -1},
    {id: "resources-next", page: "resources", keys: ["ArrowRight"], label: "Next panel while Overview is off", kind: "step", move: 1},
    {id: "resources-overview", page: "resources", keys: ["o"], label: "Overview on or off"},
    {id: "resources-reload", page: "resources", keys: ["r"], label: "Reload the sampler files, the accounts and the usage"},
    {id: "artifacts-view", page: "artifacts", keys: ["v"], label: "Next view", kind: "view", view: "artifacts"},
    {id: "artifacts-search", page: "artifacts", keys: ["s"], label: "Tree view: filter by repo, branch, path or agent", kind: "press"},
    {id: "artifacts-reload", page: "artifacts", keys: ["r"], label: "Reload the tree state from pkgmgr", kind: "press"},
    {id: "tasks-view", page: "tasks", keys: ["v"], label: "Next view: List, Board, RASCI, Gantt, Burndown, Dependency graph, Repo × status, 3D, Queue", kind: "view", view: "tasks"},
    {id: "tasks-search", page: "tasks", keys: ["s"], label: "Filter: plain words by task, title, worker or branch; key:value tokens such as agent:Main status:open -kind:queue", kind: "press"},
    {id: "task-filter", page: "tasks", keys: ["Shift+f"], label: "Filter panel: the shared filter and the options of this view", kind: "press"},
    {id: "task-actions", page: "tasks", keys: ["a"], label: "Actions menu: prune, apply, discard, undo", kind: "press"},
    {id: "kanban-running", page: "tasks", keys: ["n"], label: "Board: only the running cards, on or off", kind: "press"},
    {id: "kanban-stale-only", page: "tasks", keys: ["Shift+s"], label: "Board: only the stale cards, on or off", kind: "press"},
    {id: "kanban-old", page: "tasks", keys: ["o"], label: "Board: Done cards older than 24 h, shown or hidden", kind: "press"},
    {id: "kanban-apply", page: "tasks", keys: ["y"], label: "Board: apply the staged moves with one passkey", kind: "press"},
    {id: "kanban-discard", page: "tasks", keys: ["x"], label: "Board: discard the staged moves", kind: "press"},
    {id: "kanban-prune", page: "tasks", keys: ["z"], label: "Board: the prune dialog with every stale task ticked", kind: "press"},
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
    {id: "queue-now", page: "queue", keys: ["Shift+n"], label: "Now: the running and waiting jobs", kind: "press"},
    {id: "queue-settings", page: "queue", keys: ["Shift+s"], label: "Controls: the queue's settings, overrides and priority rules", kind: "press"},
    {id: "queue-apply", page: "queue", keys: ["y"], label: "Controls: apply the staged settings and overrides with one passkey", kind: "press"},
    {id: "queue-discard", page: "queue", keys: ["x"], label: "Controls: discard the staged settings and overrides", kind: "press"},
    {id: "harbour-tours", page: "harbour", keys: ["t"], label: "Guided tours: the menu of the four tours", kind: "harbour", move: "tours"},
    {id: "harbour-present", page: "harbour", keys: ["Shift+v"], label: "Presentation mode on or off: controls hidden, larger labels, the legend", kind: "harbour", move: "present"},
    {id: "harbour-replay-back", page: "harbour", keys: [","], label: "Picture focused: one minute back in the replay", kind: "stage", mode: "map", move: "replay-back"},
    {id: "harbour-replay-on", page: "harbour", keys: ["."], label: "Picture focused: one minute on in the replay", kind: "stage", mode: "map", move: "replay-on"},
    {id: "harbour-replay-live", page: "harbour", keys: ["End"], label: "Picture focused: the replay back to live", kind: "stage", mode: "map", move: "replay-live"},
    {id: "harbour-zoom-in", page: "harbour", keys: ["+", "="], label: "Picture focused: zoom in", kind: "stage", mode: "map", move: "in"},
    {id: "harbour-zoom-out", page: "harbour", keys: ["-"], label: "Picture focused: zoom out", kind: "stage", mode: "map", move: "out"},
    {id: "harbour-fit", page: "harbour", keys: ["0"], label: "Picture focused: the whole bay", kind: "stage", mode: "map", move: "fit"},
    {id: "harbour-left", page: "harbour", keys: ["ArrowLeft"], label: "Picture focused: move left", kind: "stage", mode: "map", move: "left"},
    {id: "harbour-right", page: "harbour", keys: ["ArrowRight"], label: "Picture focused: move right", kind: "stage", mode: "map", move: "right"},
    {id: "harbour-up", page: "harbour", keys: ["ArrowUp"], label: "Picture focused: move up", kind: "stage", mode: "map", move: "up"},
    {id: "harbour-down", page: "harbour", keys: ["ArrowDown"], label: "Picture focused: move down", kind: "stage", mode: "map", move: "down"},
    {id: "galaxy-forward", page: "harbour", keys: ["w", "ArrowUp"], label: "Galaxy: pan forward along the view", kind: "galaxy", mode: "strategy", move: "forward"},
    {id: "galaxy-back", page: "harbour", keys: ["s", "ArrowDown"], label: "Galaxy: pan back", kind: "galaxy", mode: "strategy", move: "back"},
    {id: "galaxy-left", page: "harbour", keys: ["a", "ArrowLeft"], label: "Galaxy: pan left", kind: "galaxy", mode: "strategy", move: "left"},
    {id: "galaxy-right", page: "harbour", keys: ["d", "ArrowRight"], label: "Galaxy: pan right", kind: "galaxy", mode: "strategy", move: "right"},
    {id: "galaxy-rotate-left", page: "harbour", keys: ["q"], label: "Galaxy: rotate left about the point looked at", kind: "galaxy", mode: "strategy", move: "rotate-left"},
    {id: "galaxy-rotate-right", page: "harbour", keys: ["e"], label: "Galaxy: rotate right about the point looked at", kind: "galaxy", mode: "strategy", move: "rotate-right"},
    {id: "galaxy-zoom-in", page: "harbour", keys: ["+", "="], label: "Galaxy: zoom in", kind: "galaxy", mode: "strategy", move: "in"},
    {id: "galaxy-zoom-out", page: "harbour", keys: ["-"], label: "Galaxy: zoom out", kind: "galaxy", mode: "strategy", move: "out"},
    {id: "galaxy-home", page: "harbour", keys: ["h", "Home"], label: "Galaxy, every mode: fly to the citadel; while the galaxy has focus H wins over Look at the sky", kind: "galaxy", mode: "every", move: "home"},
    {id: "galaxy-toggle", page: "harbour", keys: ["v"], label: "Galaxy, every mode: the pseudo-3D map or the full 3D galaxy", kind: "galaxy", mode: "every", move: "toggle"},
    {id: "tour-next", page: "tour", keys: ["ArrowRight", "PageDown"], label: "Next step of the tour; after the last one the tour ends", kind: "tour", move: "next"},
    {id: "tour-back", page: "tour", keys: ["ArrowLeft", "PageUp"], label: "The step before", kind: "tour", move: "back"},
    {id: "tour-pause", page: "tour", keys: ["Space"], label: "Pause or play the tour", kind: "tour", move: "pause"},
    {id: "tour-leave", page: "tour", keys: ["Escape"], label: "Leave the tour, the camera flies back; without a tour leave presentation mode", kind: "tour", move: "leave"},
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
  const NAMED = {ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→", Escape: "Esc", ContextMenu: "Menu key", PageUp: "PgUp", PageDown: "PgDn", Enter: "Enter", Tab: "Tab", Space: "Space", Home: "Home", End: "End", F10: "F10", Delete: "Del", Backspace: "⌫"};
  const SHIFTED = /^(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?/;
  const page = (scope) => SCOPES.find(([id]) => id === scope) || null;
  const GENERAL = "general";
  const MODES = {map: ["map"], strategy: ["strategy"], every: ["strategy"]};
  const modesOf = (item) => (Object.hasOwn(MODES, item.mode) ? MODES[item.mode] : null);

  /**
   * @param {object} item an entry.
   * @param {object} other another entry taking the same key where item acts.
   * @returns {boolean} whether both answer that key at once: entries with modes only when their MODES share one, an
   * entry without a mode always, except a page entry with a mode over a general one, which wins inside its mode and
   * leaves the key to the general entry outside it (395 decision 13).
   */
  function overlaps(item, other) {
    const [mine, theirs] = [modesOf(item), modesOf(other)];
    if (mine && theirs) {
      return mine.some((mode) => theirs.includes(mode));
    }
    return !((mine && other.page === GENERAL) || (theirs && item.page === GENERAL));
  }
  const PAD_KEY = /^pad:[A-Za-z0-9-]{1,16}$/;
  const bound = {table: TABLE};
  const entry = (id) => bound.table.find((item) => item.id === id) || null;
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
    if (PAD_KEY.test(key)) {
      return `🎮 ${key.slice(4)}`;
    }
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
    return found ? (TABLE.includes(found) && found.text) || found.keys.map(shownKey).join(" or ") : "";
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
   * @param {string} screen a screen id of Nav, such as ui.screen.
   * @param {string} [view] the view the screen shows, such as ui.views[screen].
   * @returns {string} the scope whose keys act there: the scope of that view, such as queue on Tasks › Queue, else the
   * screen's own.
   */
  const scopeOf = (screen, view) => (SCOPES.find(([, , , at]) => at && at[0] === screen && at[1] === view) || [screen])[0];

  /**
   * @param {string} scope a page scope.
   * @returns {string[]} the scopes a key of that page looks in, the closest first: its own, the screen of a view scope,
   * then general.
   */
  const chain = (scope) => [scope, ...((page(scope) || [])[3] || []).slice(0, 1), "general"];

  /**
   * @param {string} scope a page scope, such as scopeOf(ui.screen, ui.views[ui.screen]).
   * @param {string} key a chord or a sequence.
   * @returns {object|null} the entry the key runs there: the page's own first, then its screen's for a view scope, then
   * the general one; an entry with a mode only where none without one answers, since its focused stage runs it inside
   * its mode (395 decision 13).
   */
  function find(scope, key) {
    const answers = chain(scope).flatMap((one) => bound.table.filter((item) => item.page === one && item.keys.includes(key)));
    return answers.find((item) => !modesOf(item)) || answers[0] || null;
  }

  /**
   * @param {string} scope a page scope.
   * @param {string} chord a chord.
   * @returns {boolean} whether a sequence on that page starts with the chord, such as "g" for "g m".
   */
  function leads(scope, chord) {
    const scopes = chain(scope);
    return bound.table.some((item) => scopes.includes(item.page) && item.keys.some((key) => key.includes(" ") && leadOf(key) === chord));
  }

  /**
   * @param {string} scope a page scope.
   * @param {string} kind the kind of its entries, such as "macro", "micro" or "step".
   * @returns {object} {key: move} of those entries.
   */
  function moves(scope, kind) {
    return Object.fromEntries(bound.table.filter((item) => item.page === scope && item.kind === kind).flatMap((item) => item.keys.map((key) => [key, item.move])));
  }

  /**
   * @param {string} screen a screen id of Nav.
   * @returns {string|null} the id of the entry that opens that screen with no view.
   */
  function goOf(screen) {
    const found = bound.table.find((item) => item.go && item.go[0] === screen && item.go[1] === null);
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
    return PAD_KEY.test(key) || key.split(" ").every((chord) => {
      const base = chord.replace(SHIFTED, "");
      const shift = chord.slice(0, chord.length - base.length).includes("Shift");
      const letter = /^[a-z]$/.test(base);
      return base !== "" && (letter || Object.hasOwn(NAMED, base) ? true : [...base].length === 1 && !/[A-Z]/.test(base) && !shift);
    });
  }

  /**
   * @param {Array<object>} table entries of the shape of TABLE.
   * @returns {Array<string>} every flaw: an unknown scope or mode, a duplicate id, a key not written as chordOf()
   * writes it, and two entries of one page answering one key at once (overlaps()), where a page also holds the general
   * entries and a sequence lead such as "g" may not be a key of its own.
   */
  function problems(table) {
    const found = [];
    table.forEach((item, index) => {
      if (!page(item.page)) {
        found.push(`${item.id}: unknown page ${item.page}`);
      }
      if (Object.hasOwn(item, "mode") && !modesOf(item)) {
        found.push(`${item.id}: unknown mode ${item.mode}`);
      }
      if (table.findIndex((other) => other.id === item.id) !== index) {
        found.push(`${item.id}: duplicate id`);
      }
      item.keys.filter((key) => !canonical(key)).forEach((key) => found.push(`${item.id}: key ${key} is not a chord`));
    });
    for (const [scope, , isPage] of SCOPES) {
      const active = table.filter((item) => item.page === scope || (isPage && item.page === GENERAL));
      const owners = new Map();
      active.forEach((item) => item.keys.forEach((key) => owners.set(key, [...(owners.get(key) || []), item])));
      for (const [key, items] of owners) {
        const taken = items.filter((item) => items.some((other) => other !== item && overlaps(item, other)));
        if (taken.length) {
          found.push(`${scope}: ${key} taken by ${taken.map((item) => item.id).join(", ")}`);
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
    const groups = SCOPES.map(([scope, title]) => ({scope, title, rows: bound.table.filter((item) => item.page === scope && (item.text || item.keys.length)).map((item) => [shown(item.id), item.label]).filter(([keys, label]) => hit(keys, label, title))}));
    groups.push({scope: "gestures", title: "Mouse, touch and voice", rows: GESTURES.filter(([keys, label]) => hit(keys, label, "Mouse, touch and voice"))});
    return groups.filter((group) => group.rows.length);
  }

  /**
   * @param {Array<object>} table entries of the shape of TABLE with the operator's bindings (Keymap.effective of
   * requirement 254); every lookup, tooltip hint and the sheet read it from now on.
   */
  function use(table) {
    bound.table = table;
  }

  const all = () => bound.table;

  return {SCOPES, TABLE, GESTURES, MODES, overlaps, chordOf, shownKey, shown, hint, entry, scopeOf, find, leads, moves, goOf, rangeStep, problems, sheet, use, all};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Shortcuts;
}
