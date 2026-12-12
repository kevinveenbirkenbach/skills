const TaskQuery = (() => {
  "use strict";
  const {searchTexts} = typeof Kanban === "object" ? Kanban : require("./kanban.js");
  const {fromHolds, FROM} = typeof GitHubInbox === "object" ? GitHubInbox : require("./github.js");
  const KEYS = ["agent", "status", "kind", "repo", "source", "from", "branch", "task", "worker", "stale", "running", "title", "author", "label", "draft", "base", "checks", "age", "owner", "waits"];
  const WAITS_WORDS = ["operator"];
  const FLAGS = {true: true, yes: true, false: false, no: false};
  const FLAG_KEYS = ["stale", "running", "draft"];
  const CHECK_WORDS = {green: ["SUCCESS"], red: ["FAILURE", "ERROR"], running: ["PENDING", "EXPECTED"], none: [""]};
  const AGE = /^([<>])([1-9][0-9]{0,4})([mhd])$/;
  const AGE_UNITS = {m: 60, h: 3600, d: 86400};
  const GLOB = /[*?]/;
  const ME = "me";
  const SUBAGENT = "subagent";
  const STATUS_WORDS = {
    open: (row) => !row.ended,
    ended: (row) => row.ended,
    work: (row) => row.open_work.length > 0,
    grant: (row) => row.kind === "queue" && row.status === "awaiting",
    waiting: (row) => row.status === "queued" || row.status === "awaiting",
  };
  const FIELD = /^([A-Za-z_]+(?:\.[A-Za-z0-9_]+)?):([\s\S]*)$/;
  const registry = new Map();
  const known = (key) => KEYS.includes(key) || registry.has(key);

  /**
   * @param {string} prefix the namespace a source owns, such as op. for OpenProject (145).
   * @param {Object[]} entries its filter keys, each {key: prefix plus a name, holds(value, row, context)}: holds gets a
   * lower-cased value and tells whether the row holds it.
   * Replaces every registered key of the prefix with entries, so a changed schema leaves no stale key; keys outside the
   * prefix are refused. The registry is filled by deterministic code from a source's field schema.
   */
  function define(prefix, entries) {
    for (const key of [...registry.keys()].filter((name) => name.startsWith(prefix))) {
      registry.delete(key);
    }
    for (const entry of entries) {
      const key = String(entry.key).toLowerCase();
      if (key.startsWith(prefix) && !KEYS.includes(key) && FIELD.test(`${key}:x`)) {
        registry.set(key, entry.holds);
      }
    }
  }

  const registered = () => [...registry.keys()].sort();
  const SPACE = /\s/;
  const QUOTED = /[\s,"()]/;
  const lower = (value) => String(value === null || value === undefined ? "" : value).toLowerCase();

  /**
   * @param {string} text the value part of a key:value token, quotes kept.
   * @returns {string[]} its comma-separated values, quotes taken off and empty values left out.
   */
  function valuesIn(text) {
    const found = [];
    let word = "";
    let quoted = false;
    for (const char of text) {
      if (char === "\"") {
        quoted = !quoted;
      } else if (char === "," && !quoted) {
        found.push(word);
        word = "";
      } else {
        word += char;
      }
    }
    found.push(word);
    return found.map((value) => value.trim()).filter(Boolean);
  }

  /**
   * @param {string} raw a token without its leading minus.
   * @param {boolean} negate whether a minus led it.
   * @param {number} start its offset in the query, minus included.
   * @param {number} end its end offset.
   * @param {boolean} open whether a quote of it stays unclosed.
   * @returns {Object} a term: {kind: "field", key, values} for a key:value token, else {kind: "text", value};
   * error names why a token is malformed: an unknown key, no value, a flag other than true or false, an open quote.
   */
  function term(raw, negate, start, end, open) {
    const field = FIELD.exec(raw);
    const base = {start, end, raw: `${negate ? "-" : ""}${raw}`, negate, error: open ? "the quote is not closed" : ""};
    if (!field) {
      return {...base, kind: "text", value: valuesIn(raw).join(",") || raw.replace(/"/g, "")};
    }
    const key = field[1].toLowerCase();
    const values = valuesIn(field[2]);
    const error = base.error || (!known(key) ? `unknown key ${key}: use ${[...KEYS, ...registered()].join(", ")}` : !values.length ? `${key}: needs a value`
      : FLAG_KEYS.includes(key) && values.some((value) => !Object.hasOwn(FLAGS, value.toLowerCase())) ? `${key}: true or false`
        : key === "from" && values.some((value) => !Object.hasOwn(FROM, value.toLowerCase())) ? `from: ${Object.keys(FROM).join(", ")}`
          : key === "checks" && values.some((value) => !Object.hasOwn(CHECK_WORDS, value.toLowerCase())) ? `checks: ${Object.keys(CHECK_WORDS).join(", ")}`
            : key === "waits" && values.some((value) => !WAITS_WORDS.includes(value.toLowerCase())) ? `waits: ${WAITS_WORDS.join(", ")}`
              : key === "age" && values.some((value) => !AGE.test(value.toLowerCase())) ? "age: older or younger than, like >7d, <12h or >30m" : "");
    return {...base, kind: "field", key, values, known: known(key), error};
  }

  /**
   * @param {string} text the search field.
   * @returns {Object[]} its tokens in order, each with start and end offsets: {kind: "open"} for "(", {kind: "close"}
   * for ")", {kind: "or"} for a bare OR, else a term of term(); a quote keeps spaces and parentheses in one token.
   */
  function tokens(text) {
    const found = [];
    let at = 0;
    while (at < text.length) {
      const char = text[at];
      if (SPACE.test(char)) {
        at += 1;
        continue;
      }
      if (char === "(" || char === ")") {
        found.push({kind: char === "(" ? "open" : "close", start: at, end: at + 1, raw: char, error: ""});
        at += 1;
        continue;
      }
      const start = at;
      const negate = char === "-" && at + 1 < text.length && !SPACE.test(text[at + 1]);
      at += negate ? 1 : 0;
      const from = at;
      let quoted = false;
      while (at < text.length && (quoted || !(SPACE.test(text[at]) || text[at] === "(" || text[at] === ")"))) {
        quoted = text[at] === "\"" ? !quoted : quoted;
        at += 1;
      }
      const raw = text.slice(from, at);
      found.push(raw === "OR" && !negate ? {kind: "or", start, end: at, raw, error: ""} : term(raw, negate, start, at, quoted));
    }
    return found;
  }

  /**
   * @param {Object[]} list the tokens left, consumed from the front.
   * @param {boolean} nested whether a "(" opened this level.
   * @param {Object[]} errors collects every malformed token and every unmatched parenthesis.
   * @returns {Object} the level's tree: {op: "or", items} of {op: "and", items} lists; malformed terms stay out.
   */
  function level(list, nested, errors) {
    const groups = [[]];
    while (list.length) {
      const token = list.shift();
      if (token.kind === "close") {
        if (nested) {
          return {op: "or", items: groups.map((items) => ({op: "and", items})), closed: true};
        }
        errors.push({...token, error: "no ( opens this )"});
      } else if (token.kind === "or") {
        groups.push([]);
      } else if (token.kind === "open") {
        const group = level(list, true, errors);
        if (!group.closed) {
          errors.push({...token, error: "the ( is not closed"});
        }
        groups[groups.length - 1].push(group);
      } else if (token.error) {
        errors.push(token);
      } else {
        groups[groups.length - 1].push(token);
      }
    }
    return {op: "or", items: groups.map((items) => ({op: "and", items})), closed: false};
  }

  /**
   * @param {string} text the search field.
   * @returns {Object} {text, plain, tree, errors, tokens}: plain is true while no token names a known key, so the
   * field is the text search as before 128, the whole trimmed text one phrase; else tree is the filter, AND between
   * tokens, OR inside a comma list and between OR, NOT for a leading minus, parentheses grouping.
   */
  function parse(text) {
    const source = String(text);
    const list = tokens(source);
    const plain = !list.some((token) => token.kind === "field" && token.known);
    const errors = [];
    const tree = plain ? null : level([...list], false, errors);
    return {text: source, plain, tree, errors: plain ? [] : errors, tokens: list};
  }

  /**
   * @param {Object} row a row of state.tasks.
   * @param {boolean} subagents whether the Subagents switch (262) is on, so a subagent counts for itself.
   * @returns {string} the agent the row counts for: its worker, and for a subagent worker while the switch is off the
   * first non-subagent party of its roles holding R, then A (its parent session), "-" without one.
   */
  function ownerOf(row, subagents = false) {
    const worker = String(row.worker || "-");
    if (subagents || !worker.toLowerCase().startsWith(SUBAGENT)) {
      return worker;
    }
    const roles = Object.entries(row.roles || {}).filter(([party]) => !party.toLowerCase().startsWith(SUBAGENT));
    const holder = ["R", "A"].map((letter) => roles.find(([, letters]) => letters.includes(letter))).find(Boolean);
    return holder ? holder[0] : "-";
  }

  const nameHit = (name, value) => lower(name) === value || lower(name).startsWith(`${value} `);
  const within = (texts, value) => texts.some((text) => lower(text).includes(value));

  /**
   * @param {string} value a lower-cased value holding * or ?.
   * @returns {RegExp} it as a whole-text pattern: * any run of characters, ? one, everything else literal.
   */
  const globOf = (value) => new RegExp(`^${value.split("").map((char) => (char === "*" ? "[\\s\\S]*" : char === "?" ? "[\\s\\S]" : char.replace(/[\\^$.|+(){}[\]]/g, "\\$&"))).join("")}$`);
  const placed = (texts, value) => (GLOB.test(value) ? texts.some((text) => globOf(value).test(lower(text))) : within(texts, value));

  /**
   * @param {*} login a GitHub login: GraphQL names a bot dependabot, REST dependabot[bot] or app/dependabot.
   * @returns {string} it lower-cased without the app/ prefix and the [bot] suffix.
   */
  const loginOf = (login) => lower(login).replace(/^app\//, "").replace(/\[bot\]$/, "");

  /**
   * @param {string} value an age: value such as >7d.
   * @param {Object} row a row with created in epoch seconds, null when GitHub gave none.
   * @param {number} now the epoch seconds to measure at; a row or a now that is not a number holds no age.
   * @returns {boolean} whether the row is older (>) or younger (<) than the span.
   */
  function ageHolds(value, row, now) {
    const found = AGE.exec(value);
    if (!found || !Number.isFinite(row.created) || !Number.isFinite(now)) {
      return false;
    }
    const age = now - row.created;
    const span = Number(found[2]) * AGE_UNITS[found[3]];
    return found[1] === ">" ? age > span : age < span;
  }

  /**
   * @param {string} key a known key.
   * @param {string} given one value of the term.
   * @param {Object} row a row of state.tasks or a GitHubInbox.rowOf() row; author, label, draft, base, checks, age and
   * owner (the repo's owner, whole or a glob) hold for GitHub rows only.
   * @param {Object} context {me: the operator's party name, viewer: the operator's GitHub login ("" unknown), now:
   * epoch seconds, stale(row), running(row), waits(row): whether an operator row waits as it or under it (234); a
   * context without waits keeps no row under waits:, subagents: true while the Subagents switch (262) gives each
   * subagent its own rows under agent:}.
   * @returns {boolean} whether the row holds the value under the key.
   */
  function holds(key, given, row, context) {
    const value = given.toLowerCase();
    const queue = row.queue || {};
    const github = row.source === "github";
    const fields = {
      agent: () => (value === ME ? nameHit(ownerOf(row, context.subagents === true), lower(context.me)) || Object.hasOwn(row.roles || {}, context.me) : nameHit(ownerOf(row, context.subagents === true), value)),
      worker: () => nameHit(row.worker, value),
      status: () => (Object.hasOwn(STATUS_WORDS, value) ? STATUS_WORDS[value](row) : lower(row.status) === value),
      kind: () => lower(row.kind) === value,
      repo: () => placed([row.repo, row.worktree, row.workdir], value),
      owner: () => github && (GLOB.test(value) ? globOf(value).test(lower(row.owner)) : lower(row.owner) === value),
      author: () => github && (value === ME ? Boolean(context.viewer) && loginOf(row.worker) === loginOf(context.viewer) : loginOf(row.worker) === loginOf(value)),
      label: () => github && (row.labels || []).some((name) => lower(name) === value),
      draft: () => github && row.kind === "pr" && Boolean(row.draft) === FLAGS[value],
      base: () => github && placed([row.base], value),
      checks: () => github && row.kind === "pr" && Object.hasOwn(CHECK_WORDS, value) && CHECK_WORDS[value].includes(String(row.checks || "")),
      age: () => github && ageHolds(value, row, context.now),
      source: () => within([row.kind === "queue" ? queue.parent : row.base], value),
      from: () => fromHolds(value, row) === true,
      branch: () => within([row.worktree_branch, row.branch], value),
      task: () => within([row.task], value),
      title: () => within([row.title, queue.title, queue.cmd], value),
      stale: () => Boolean(context.stale(row)) === FLAGS[value],
      running: () => Boolean(context.running(row)) === FLAGS[value],
      waits: () => WAITS_WORDS.includes(value) && typeof context.waits === "function" && context.waits(row) === true,
    };
    return Object.hasOwn(fields, key) ? fields[key]() : registry.has(key) && registry.get(key)(value, row, context) === true;
  }

  function test(node, row, context) {
    if (node.op === "or") {
      const live = node.items.filter((item) => item.items.length);
      return !live.length || live.some((item) => test(item, row, context));
    }
    if (node.op === "and") {
      return node.items.every((item) => test(item, row, context));
    }
    const hit = node.kind === "text" ? searchTexts(row).some((text) => text.includes(node.value.toLowerCase())) : node.values.some((value) => holds(node.key, value, row, context));
    return node.negate ? !hit : hit;
  }

  /**
   * @param {Object} query parse() of the field.
   * @param {Object} row a row of state.tasks.
   * @param {Object} context as holds() takes it.
   * @returns {boolean} whether the row shows: a plain query matches the whole phrase against Kanban.searchTexts as
   * before 128, an empty one every row.
   */
  function matches(query, row, context) {
    if (query.plain) {
      const phrase = query.text.trim().toLowerCase();
      return !phrase || searchTexts(row).some((text) => text.includes(phrase));
    }
    return test(query.tree, row, context);
  }

  /**
   * @param {string} text the search field.
   * @returns {Object[]} the tokens outside every parenthesis, each with depth 0 kept, so a menu reads and writes only
   * those; a whole group counts as one {kind: "group"} item spanning its parentheses.
   */
  function topLevel(text) {
    const items = [];
    let depth = 0;
    let open = null;
    for (const token of tokens(text)) {
      if (token.kind === "open") {
        depth += 1;
        open = depth === 1 ? token : open;
      } else if (token.kind === "close" && depth > 0) {
        depth -= 1;
        if (depth === 0) {
          items.push({kind: "group", start: open.start, end: token.end, raw: text.slice(open.start, token.end), error: "", negate: false});
        }
      } else if (depth === 0) {
        items.push(token);
      }
    }
    if (depth > 0) {
      items.push({kind: "group", start: open.start, end: text.length, raw: text.slice(open.start), error: "the ( is not closed", negate: false});
    }
    return items;
  }

  /**
   * @param {string} text the search field.
   * @param {string[]} keys known keys a view applies.
   * @returns {Object[]} the positive top-level key:value tokens of those keys without an error, the ones such a view
   * applies; none for a plain query.
   */
  function appliedOf(text, keys) {
    return parse(text).plain ? [] : topLevel(text).filter((item) => item.kind === "field" && keys.includes(item.key) && !item.negate && !item.error);
  }

  /**
   * @param {string} text the search field.
   * @param {string[]} keys known keys a view applies.
   * @returns {string} appliedOf() as a query with each token its own AND term, as in the field (128): agent:A agent:B
   * wants both, agent:A,B either; "" without one.
   */
  function appliedQuery(text, keys) {
    return appliedOf(text, keys).map((item) => item.raw).join(" ");
  }

  /**
   * @param {string} text the search field.
   * @param {string} key a known key.
   * @returns {string[]} the values of its positive top-level key:value tokens, the ticks a menu shows; [] for a plain
   * query.
   */
  function valuesOf(text, key) {
    return appliedOf(text, [key]).flatMap((item) => item.values);
  }

  /**
   * @param {string} text the search field.
   * @param {number} start the offset a token starts at.
   * @param {number} end its end offset.
   * @returns {string} the field without that token, one space where it stood between two others.
   */
  function without(text, start, end) {
    const before = text.slice(0, start).trimEnd();
    const after = text.slice(end).trimStart();
    return `${before}${before && after ? " " : ""}${after}`;
  }

  const quote = (value) => (QUOTED.test(value) ? `"${value.replace(/"/g, "")}"` : value);

  /**
   * @param {string} text the search field.
   * @param {string} key a known key.
   * @param {string[]} values the values a menu ticked.
   * @returns {string} the field with every positive top-level key:value token of key replaced by one key:v1,v2 token
   * at its end, values with a space, comma, quote or parenthesis quoted; no token without values.
   */
  function withValues(text, key, values) {
    const spans = topLevel(text).filter((item) => item.kind === "field" && item.key === key && !item.negate).reverse();
    const kept = spans.reduce((rest, item) => without(rest, item.start, item.end), String(text));
    const token = values.length ? `${key}:${values.map(quote).join(",")}` : "";
    return `${kept}${kept && token ? " " : ""}${token}`;
  }

  /**
   * @param {string} hash a location hash such as #tasks/board?q=agent:Main.
   * @returns {string} its q parameter, "" without one.
   */
  function queryOf(hash) {
    const [, params] = String(hash).replace(/^#/, "").split("?");
    return new URLSearchParams(params || "").get("q") || "";
  }

  /**
   * @param {string} hash a location hash.
   * @param {string} text the search field.
   * @returns {string} the hash with q set to text, colons and commas left readable, or without q for an empty text;
   * every other parameter kept.
   */
  function hashWith(hash, text) {
    const [path, params] = String(hash).replace(/^#/, "").split("?");
    const rest = [...new URLSearchParams(params || "")].filter(([name]) => name !== "q").map(([name, value]) => `${encodeURIComponent(name)}=${encodeURIComponent(value)}`);
    const q = text.trim() ? [`q=${encodeURIComponent(text.trim()).replace(/%3A/gi, ":").replace(/%2C/gi, ",")}`] : [];
    const joined = [...rest, ...q].join("&");
    return `#${path}${joined ? `?${joined}` : ""}`;
  }

  /**
   * @param {Object[]} rows every row of state.tasks.
   * @param {string[]} live the names of the live sessions.
   * @param {boolean} subagents whether the Subagents switch (262) is on.
   * @returns {Object[]} one {name, count} per live agent and per other owner of a row, by name: count the rows the
   * agent owns per ownerOf(); while the switch is off a subagent's rows count for its parent and no subagent gets its
   * own entry (128), while it is on every subagent is its own entry with its own rows.
   */
  function agentCounts(rows, live, subagents = false) {
    const counts = new Map(live.filter((name) => subagents || !lower(name).startsWith(SUBAGENT)).map((name) => [name, 0]));
    for (const row of rows) {
      const owner = ownerOf(row, subagents);
      if (owner !== "-") {
        counts.set(owner, (counts.get(owner) || 0) + 1);
      }
    }
    return [...counts].map(([name, count]) => ({name, count})).sort((a, b) => a.name.localeCompare(b.name, "en"));
  }

  /**
   * @param {Object[]} list the saved bookmarks, each {name, q}.
   * @param {string} name the bookmark's name.
   * @param {string} text its query.
   * @returns {Object[]} the list with the bookmark saved: one of the same name replaced in place, else appended.
   */
  function saved(list, name, text) {
    const entry = {name, q: text};
    return list.some((item) => item.name === name) ? list.map((item) => (item.name === name ? entry : item)) : [...list, entry];
  }

  /**
   * @param {Object[]} list the saved bookmarks.
   * @param {string} from the old name.
   * @param {string} to the new name.
   * @returns {Object[]|null} the list with from renamed to to in place; null while another bookmark holds to.
   */
  function renamed(list, from, to) {
    return to !== from && list.some((item) => item.name === to) ? null : list.map((item) => (item.name === from ? {...item, name: to} : item));
  }

  const dropped = (list, name) => list.filter((item) => item.name !== name);

  return {KEYS, STATUS_WORDS, CHECK_WORDS, WAITS_WORDS, define, registered, tokens, parse, matches, ownerOf, topLevel, appliedOf, appliedQuery, valuesOf, without, withValues, queryOf, hashWith, agentCounts, saved, renamed, dropped};
})();
if (typeof module === "object" && module.exports) {
  module.exports = TaskQuery;
}
