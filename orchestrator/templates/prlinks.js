const PrLinks = (() => {
  "use strict";
  const PART = "[A-Za-z0-9_.-]{1,100}";
  const NUMBER = "[1-9][0-9]{0,6}";
  const LIMIT = 3;
  const SLUG = new RegExp(`^(${PART})/(${PART})$`);
  const WHOLE_NUMBER = new RegExp(`^${NUMBER}$`);
  const URL_REF = new RegExp(`(?<![A-Za-z0-9_.-])https?://(?:www\\.)?github\\.com/(${PART})/(${PART})/pull/(${NUMBER})(?![A-Za-z0-9_])`, "g");
  const SHORT_REF = new RegExp(`(?<![A-Za-z0-9_./:-])(${PART})/(${PART})#(${NUMBER})(?![A-Za-z0-9_])`, "g");
  const HOME = new RegExp(`(?:^|/)github\\.com/(${PART})/(${PART})(?:/|$)`);
  const SEPARATOR = /\|\||&&|[;|&\n]/;
  const REPO_FLAGS = ["--repo", "-R"];

  /**
   * @param {string} owner the repository owner.
   * @param {string} repo the repository name.
   * @param {string} number the pull request number.
   * @returns {Object} {owner, repo, number, slug: "owner/repo#number", url: the github.com pull request URL}.
   */
  function refOf(owner, repo, number) {
    return {owner, repo, number, slug: `${owner}/${repo}#${number}`, url: `https://github.com/${owner}/${repo}/pull/${number}`};
  }

  const unquoted = (word) => word.replace(/^(["'])(.*)\1$/, "$2");

  /**
   * @param {string} directory a card's directory.
   * @returns {string[]|null} [owner, repo] when it reads .../github.com/owner/repo[/...], else null.
   */
  function homeOf(directory) {
    const found = HOME.exec(String(directory || ""));
    return found ? [found[1], found[2]] : null;
  }

  /**
   * @param {string} segment one shell command between separators.
   * @param {string[]|null} home homeOf() of the card's directory.
   * @returns {Object|null} refOf() of its gh pr verb number call: the repo from --repo/-R, else from home; null when it
   * names none, its --repo is malformed, or neither gives a repo.
   */
  function ghRef(segment, home) {
    const words = segment.trim().split(/\s+/);
    const at = words.findIndex((word, index) => word === "gh" && words[index + 1] === "pr");
    if (at < 0 || !words[at + 2] || words[at + 2].startsWith("-")) {
      return null;
    }
    const rest = words.slice(at + 3);
    let repo = null;
    let number = null;
    for (let index = 0; index < rest.length; index += 1) {
      const word = rest[index];
      const flag = REPO_FLAGS.find((name) => word === name || word.startsWith(`${name}=`));
      if (flag) {
        repo = unquoted(word === flag ? rest[index + 1] || "" : word.slice(flag.length + 1));
        index += word === flag ? 1 : 0;
      } else if (number === null && WHOLE_NUMBER.test(word)) {
        number = word;
      }
    }
    if (number === null) {
      return null;
    }
    if (repo === null) {
      return home ? refOf(home[0], home[1], number) : null;
    }
    const slug = SLUG.exec(repo);
    return slug ? refOf(slug[1], slug[2], number) : null;
  }

  /**
   * @param {string} text a card's command or reason.
   * @param {string[]|null} home homeOf() of the card's directory.
   * @returns {Object[]} every refOf() it names: gh pr calls first, then pull request URLs, then owner/repo#number.
   */
  function refsIn(text, home) {
    const source = String(text || "");
    const calls = source.split(SEPARATOR).map((segment) => ghRef(segment, home)).filter(Boolean);
    const urls = [...source.matchAll(URL_REF)].map((found) => refOf(found[1], found[2], found[3]));
    const shorts = [...source.matchAll(SHORT_REF)].map((found) => refOf(found[1], found[2], found[3]));
    return [...calls, ...urls, ...shorts];
  }

  /**
   * @param {string[]} texts the card's command and reason, in that order; missing ones are skipped.
   * @param {string} directory the card's directory, the repo of a gh pr call without --repo.
   * @returns {Object[]} the refOf() of every pull request they name, case-insensitive duplicates collapsed, at most LIMIT.
   */
  function refs(texts, directory) {
    const home = homeOf(directory);
    const seen = new Set();
    const found = [];
    for (const ref of texts.flatMap((text) => refsIn(text, home))) {
      const key = ref.slug.toLowerCase();
      if (!seen.has(key) && found.length < LIMIT) {
        seen.add(key);
        found.push(ref);
      }
    }
    return found;
  }

  return {LIMIT, refs};
})();
if (typeof module === "object" && module.exports) {
  module.exports = PrLinks;
}
