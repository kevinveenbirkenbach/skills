const Mentions = (() => {
  "use strict";
  const LIMIT = 8;
  const LIVE = ["working", "alive"];
  const SESSION = /^[A-Za-z0-9_-]{1,128}$/;
  const AGENT = /(?<![A-Za-z0-9_.@-])@([A-Za-z0-9_-]{1,128})(?![A-Za-z0-9_-])/g;
  const TASK = /(?<![A-Za-z0-9_&#])#([a-z0-9][a-z0-9._-]*(?:\/[a-z0-9][a-z0-9._-]*)*)/g;
  const SKILL = /(?<!\S)\/([A-Za-z0-9:_.-]+)(?![^\s,;!?)\]])/g;
  const TYPED = /(^|\s)([@#])([^\s@#]*)$/;
  const SAFE_NAME = /^(?=.{1,40}$)[A-Za-z0-9][A-Za-z0-9._()-]*(?: [A-Za-z0-9._()-]+){0,2}$/;
  const KINDS = {"@": "agent", "#": "task"};
  const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

  /**
   * @param {string} text the field's value.
   * @param {number} caret where the caret stands.
   * @returns {Object|null} {kind, start, prefix}: the "@" (kind agent) or "#" (kind task) word the caret ends, at the
   * start or after whitespace; null inside a word, such as a mail address.
   */
  function typed(text, caret) {
    const found = TYPED.exec(text.slice(0, caret));
    return found ? {kind: KINDS[found[2]], start: caret - found[3].length - 1, prefix: found[3]} : null;
  }

  /**
   * @param {Object} people the state's people: session id to {name, now, names}.
   * @param {Object} presence the state's presence: session id to its state.
   * @param {string} skip the operator's key, never an agent to mention.
   * @returns {Array<{key, name, state, live}>} every agent with a session id, live when its presence is one of LIVE.
   */
  function roster(people, presence, skip) {
    return Object.entries(people).filter(([key]) => key !== skip && SESSION.test(key)).map(([key, entry]) => {
      const state = Object.hasOwn(presence, key) ? presence[key] : "";
      return {key, name: entry.now || entry.name || key, state, live: LIVE.includes(state)};
    });
  }

  /**
   * @param {Array} agents rows of roster().
   * @param {string} prefix what follows the "@", case ignored.
   * @returns {Array} at most LIMIT agents whose name holds prefix or whose session id starts with it: live ones first,
   * then names that start with prefix, then by name and session id.
   */
  function rankAgents(agents, prefix) {
    const typed = prefix.toLowerCase();
    const hits = agents.map((agent) => ({agent, at: agent.name.toLowerCase().indexOf(typed)})).filter((hit) => hit.at >= 0 || hit.agent.key.toLowerCase().startsWith(typed));
    hits.sort((a, b) => Number(b.agent.live) - Number(a.agent.live) || Number(a.at !== 0) - Number(b.at !== 0) || a.agent.name.localeCompare(b.agent.name) || a.agent.key.localeCompare(b.agent.key));
    return hits.slice(0, LIMIT).map((hit) => hit.agent);
  }

  /**
   * @param {Array<{task, title, ended}>} tasks the register's tasks.
   * @param {string} prefix what follows the "#", case ignored.
   * @returns {Array} at most LIMIT tasks whose id or title holds prefix: ids that start with prefix first, then open
   * tasks before ended ones, then by id.
   */
  function rankTasks(tasks, prefix) {
    const typed = prefix.toLowerCase();
    const hits = tasks.filter((task) => task.task.toLowerCase().includes(typed) || String(task.title).toLowerCase().includes(typed));
    const start = (task) => Number(!task.task.toLowerCase().startsWith(typed));
    hits.sort((a, b) => start(a) - start(b) || Number(Boolean(a.ended)) - Number(Boolean(b.ended)) || a.task.localeCompare(b.task));
    return hits.slice(0, LIMIT);
  }

  /**
   * @param {string} text a field's value, a stored message or a radio row.
   * @param {Array<{shown, wire}>} picks shown words such as "@Main 2.0" with the token each stands for, such as
   * "@<session id>"; a later pick of one shown word wins.
   * @returns {Array<{kind, id, start, end}>} every token in text order, without overlaps: each pick where it stands as
   * a word, longest first, then every @<session id> (kind agent) and #<task id> (kind task) outside them; a task id
   * loses the dots that end a sentence.
   */
  function tokens(text, picks) {
    const wires = new Map(picks.filter((pick) => pick.shown && Object.hasOwn(KINDS, pick.wire[0])).map((pick) => [pick.shown, pick.wire]));
    const found = [];
    if (wires.size) {
      const words = [...wires.keys()].sort((a, b) => b.length - a.length).map(escaped).join("|");
      for (const match of text.matchAll(new RegExp(`(?<![A-Za-z0-9_.@-])(?:${words})(?![A-Za-z0-9_-])`, "g"))) {
        const wire = wires.get(match[0]);
        found.push({kind: KINDS[wire[0]], id: wire.slice(1), start: match.index, end: match.index + match[0].length});
      }
    }
    const free = (start, end) => !found.some((token) => start < token.end && token.start < end);
    for (const [pattern, kind] of [[AGENT, "agent"], [TASK, "task"]]) {
      for (const match of text.matchAll(pattern)) {
        const id = kind === "task" ? match[1].replace(/\.+$/, "") : match[1];
        const end = match.index + 1 + id.length;
        if (free(match.index, end)) {
          found.push({kind, id, start: match.index, end});
        }
      }
    }
    return found.sort((a, b) => a.start - b.start);
  }

  /**
   * @param {string} text a field's value.
   * @param {Array<{shown, wire}>} picks as for tokens().
   * @returns {Array<{kind, id, start, end}>} the tokens() of text and every /<skill> (kind skill) outside them: a "/" at
   * the start or after whitespace, then skill name characters up to whitespace, the end or a punctuation mark, so a
   * path such as /tmp/x stays text; a skill name loses the dots and colons that end a sentence.
   */
  function marked(text, picks) {
    const found = tokens(text, picks);
    const free = (start, end) => !found.some((token) => start < token.end && token.start < end);
    for (const match of text.matchAll(SKILL)) {
      const id = match[1].replace(/[.:]+$/, "");
      const end = match.index + 1 + id.length;
      if (id && free(match.index, end)) {
        found.push({kind: "skill", id, start: match.index, end});
      }
    }
    return found.sort((a, b) => a.start - b.start);
  }

  /**
   * @param {string} text the text tokens() reads.
   * @param {Array<{kind, id, start, end}>} found tokens of text.
   * @param {function(Object): string|null} word the text a token becomes, null to keep it as it stands.
   * @returns {string} text with each token replaced.
   */
  function swap(text, found, word) {
    let at = 0;
    let out = "";
    for (const token of found) {
      const next = word(token);
      if (next !== null) {
        out += text.slice(at, token.start) + next;
        at = token.end;
      }
    }
    return out + text.slice(at);
  }

  /**
   * @param {string} text a field's value.
   * @param {Array<{shown, wire}>} picks what the field's picker inserted.
   * @returns {string} the text as stored and sent: every pick as its wire token.
   */
  function encode(text, picks) {
    return swap(text, tokens(text, picks), (token) => (token.kind === "agent" ? `@${token.id}` : `#${token.id}`));
  }

  const safeName = (nameOf, id) => (SAFE_NAME.test(nameOf(id)) ? nameOf(id) : "");

  /**
   * @param {string} text a stored message.
   * @param {function(string): string} nameOf an agent's name by session id, "" for an unknown one.
   * @returns {string} text with every @<session id> whose name is a SAFE_NAME as @<name>, as the page shows it; the
   * hub relays the signed text with its session ids unchanged.
   */
  function named(text, nameOf) {
    return swap(text, tokens(text, []), (token) => (token.kind === "agent" && safeName(nameOf, token.id) ? `@${safeName(nameOf, token.id)}` : null));
  }

  /**
   * @param {string} text a stored message.
   * @param {function(string): string} nameOf as for named().
   * @returns {Array<{shown, wire}>} the picks the text named() makes of it holds: @<name> for each @<session id> it
   * names.
   */
  function picksOf(text, nameOf) {
    return tokens(text, []).filter((token) => token.kind === "agent" && safeName(nameOf, token.id)).map((token) => ({shown: `@${safeName(nameOf, token.id)}`, wire: `@${token.id}`}));
  }

  return {LIMIT, LIVE, SAFE_NAME, typed, roster, rankAgents, rankTasks, tokens, marked, encode, named, picksOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Mentions;
}
