const Unshown = (() => {
  const UNSHOWN_NOTE = "patch not shown";
  const NEVER_WORDS = "on the never-diff list";
  const BINARY_WORDS = "binary, off the never-diff list";
  const LEFT_WORDS = "patch left out";

  /**
   * @param {string} path a diff file's path.
   * @param {string[]} never the never-diff list in force (settings.diffs.never).
   * @returns {boolean} whether a glob of never matches the whole path, case-insensitively, * standing for any run of
   * characters and ? for one (hub_limits.never_listed()).
   */
  const neverListed = (path, never) => never.some((glob) => new RegExp(`^${[...glob].map((char) => (char === "*" ? "[\\s\\S]*" : char === "?" ? "[\\s\\S]" : char.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&"))).join("")}$`, "iu").test(String(path)));

  /**
   * @param {Object[]} diff the drawn diff files of a card or grant.
   * @param {string[]} never the never-diff list in force (settings.diffs.never).
   * @param {Set<string>} hidden the notes of a masked or withheld file, whose patch a reveal shows.
   * @returns {Object[]} {path, why} of each of its files that ships no patch to read, which Accept signs all the same,
   * bound by the reviewed tree: a status B file, NEVER_WORDS while neverListed() matches it, else BINARY_WORDS, and a
   * text file with an empty patch and an UNSHOWN note, its words after UNSHOWN_NOTE (too large, denied, external), or
   * changed lines without a hidden note, which a reveal shows, LEFT_WORDS (staged_diff.unshown_paths()).
   */
  const filesUnshown = (diff, never, hidden) => diff.flatMap((file) => {
    const note = String(file.note || "");
    if (file.status === "B") {
      return [{path: file.path, why: neverListed(file.path, never) ? NEVER_WORDS : BINARY_WORDS}];
    }
    if (file.patch) {
      return [];
    }
    if (note.startsWith(UNSHOWN_NOTE)) {
      return [{path: file.path, why: note.slice(UNSHOWN_NOTE.length).replace(/^:\s*/, "")}];
    }
    return !hidden.has(file.note) && [file.additions, file.deletions].some((count) => count > 0) ? [{path: file.path, why: LEFT_WORDS}] : [];
  });

  /**
   * @param {Object[]} unshown filesUnshown() of a diff.
   * @returns {string} how many files ship no patch and why, grouped by why with their paths, "" for none.
   */
  const unshownWords = (unshown) => {
    const groups = new Map();
    unshown.forEach((found) => groups.set(found.why, [...(groups.get(found.why) || []), found.path]));
    const parts = [...groups].map(([why, paths]) => `${paths.length} ${why}: ${paths.join(", ")}`);
    return unshown.length ? `${unshown.length} ${unshown.length === 1 ? "file shows" : "files show"} no patch, bound by the reviewed tree: ${parts.join("; ")}` : "";
  };

  return {UNSHOWN_NOTE, NEVER_WORDS, BINARY_WORDS, LEFT_WORDS, neverListed, unshownOf: filesUnshown, unshownWords};
})();

if (typeof module === "object" && module.exports) module.exports = Unshown;
