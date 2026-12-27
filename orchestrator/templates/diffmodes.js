const DiffModes = (() => {
  "use strict";

  const KINDS = [["commit", "Commit", "bi-git"], ["commit-tree", "Commit-tree", "bi-diagram-2"], ["review", "Review", "bi-search"], ["ask", "Ask", "bi-question-circle"], ["command", "Command", "bi-terminal"]];
  const MODES = [
    ["new", "New open", "bi-eye", "New hunks open, a file whose every hunk you signed before folds (🧾); risky files stay open"],
    ["risk", "Risk first", "bi-shield-exclamation", "Risky files (workflows, hooks, settings, secrets rules, deletions) open, every other file folded"],
    ["open", "Open", "bi-arrows-expand", "Every file opens with its patch"],
    ["folded", "Folded", "bi-arrows-collapse", "Every file starts folded; a click opens it"],
    ["files", "Files only", "bi-list-ul", "The file list without any patch"],
  ];
  const DEFAULT = "new";
  const THRESHOLD = 400;
  const RISKY = [
    /^\.github\/workflows\//,
    /(^|\/)\.claude\/(hooks\/|settings[^/]*\.json$)/,
    /(^|\/)(\.git)?hooks\//,
    /(^|\/)settings[^/]*\.(json|ya?ml|toml)$/,
    /(^|\/)\.env[^/]*$/,
    /(^|\/)[^/]*secret[^/]*$/i,
    /(^|\/)\.?gitleaks[^/]*$/,
    /\.(pem|key)$/,
  ];
  const MARKS = {
    seen: ["👁", "Seen: you signed this hunk in an earlier grant"],
    risky: ["⚠️", "Risky file (workflow, hook, settings, secrets rule or deletion): stays open even when seen"],
    rejected: ["↩️", "Rejected: a card you rejected showed this hunk, so it stays open"],
  };

  const BINARY_DELETION = /^binary deleted, /;

  /**
   * @param {object} file a diff file: path, status and note, from for a moved one.
   * @returns {boolean} true for a deletion, a binary one (BINARY_DELETION) included, or a path or from of RISKY.
   */
  function risky(file) {
    return file.status === "D" || (file.status === "B" && BINARY_DELETION.test(String(file.note || ""))) || RISKY.some((pattern) => [file.path, file.from].some((path) => path && pattern.test(String(path))));
  }

  /**
   * @param {object} card a Match card or an inbox item.
   * @returns {string} its kind of KINDS: commit-tree for a card whose runner preview commits a tree.
   */
  function kindOf(card) {
    if (card.merge && card.merge.kind === "commit-tree") {
      return "commit-tree";
    }
    return KINDS.some(([id]) => id === card.kind) ? card.kind : "review";
  }

  /**
   * @param {object} diffs settings.diffs: a mode per kind and threshold; missing values take DEFAULT and THRESHOLD.
   * @param {string} kind a kind of KINDS.
   * @param {object} file a diff file: path, status, additions and deletions.
   * @param {boolean} seen whether this browser signed every hunk of the file before.
   * @returns {object} {mode, reason}: mode open, folded or files; reason why it does not open, seen, size, files or
   * mode (each a reason or alias of fold-reasons.json), "" when it opens. Files wins whenever the kind is set to it, then the threshold folds,
   * then a risky file opens unless its kind is folded, then a seen file folds, then the kind's mode decides.
   */
  function fold(diffs, kind, file, seen) {
    const own = (diffs && diffs[kind]) || DEFAULT;
    if (own === "files") {
      return {mode: "files", reason: "files"};
    }
    const threshold = diffs && Number.isInteger(diffs.threshold) ? diffs.threshold : THRESHOLD;
    if ((file.additions || 0) + (file.deletions || 0) > threshold) {
      return {mode: "folded", reason: "size"};
    }
    if (risky(file)) {
      return own === "folded" ? {mode: "folded", reason: "mode"} : {mode: "open", reason: ""};
    }
    if (seen && own !== "open") {
      return {mode: "folded", reason: "seen"};
    }
    return own === "risk" || own === "folded" ? {mode: "folded", reason: "mode"} : {mode: "open", reason: ""};
  }

  /**
   * @param {object} diffs as for fold().
   * @param {string} kind as for fold().
   * @param {object} file as for fold().
   * @param {boolean} seen as for fold().
   * @returns {string} the mode of fold(): open, folded or files.
   */
  function mode(diffs, kind, file, seen) {
    return fold(diffs, kind, file, seen).mode;
  }

  return {KINDS, MODES, DEFAULT, THRESHOLD, MARKS, risky, kindOf, fold, mode};
})();
if (typeof module === "object" && module.exports) {
  module.exports = DiffModes;
}
