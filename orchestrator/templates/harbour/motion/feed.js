const HarbourFeed = (() => {
  "use strict";
  const DAY = 86400;
  const ASKER = "A";

  const text = (value) => (typeof value === "string" ? value : "");
  const seconds = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
  const list = (value) => (Array.isArray(value) ? value : []);
  const byTime = (a, b) => a.ts - b.ts || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0);

  /**
   * @param {Object[]} rows radio rows in arrival order, each with ts, class, from, to, source, targets, text and readers;
   * readers null when the hub could not read them.
   * @param {Object} classes the Radio page's table of radio classes, each row with its carrier.
   * @returns {Object[]} one event per row whose class the table gives a carrier: {key, kind: "radio", cls, ts, from,
   * source, to, targets, all, text, read}; key unique and stable as RadioSet keys rows, all whether it goes to everyone,
   * read the second each reader's session read it (a read of unknown time counted from the row's own time), null when
   * the readers are unknown.
   */
  function radio(rows, classes) {
    const seen = new Map();
    const found = [];
    for (const row of list(rows)) {
      if (!row || seconds(row.ts) === null) {
        continue;
      }
      const base = `${row.ts} ${text(row.from)}`;
      const index = seen.get(base) || 0;
      seen.set(base, index + 1);
      const entry = Object.hasOwn(classes, row.class) ? classes[row.class] : null;
      if (!entry || !entry.carrier) {
        continue;
      }
      const read = Array.isArray(row.readers) ? {} : null;
      list(row.readers).forEach((reader) => {
        if (reader && text(reader.session)) {
          read[reader.session] = seconds(reader.read) === null ? row.ts : reader.read;
        }
      });
      const to = list(row.to).map(text);
      found.push({key: `radio:${base} ${index}`, kind: "radio", cls: row.class, ts: row.ts, from: text(row.from), source: text(row.source), to,
        targets: list(row.targets).map(text), all: RadioSet.toAll({class: row.class, to}), text: text(row.text), read});
    }
    return found;
  }

  /**
   * @param {Object[]} rows state.grants: {ts, to, kind, id} per queue grant of the window.
   * @returns {Object[]} {key, kind: "grant", ts, job, to}: job the crate's entity id.
   */
  const grants = (rows) => list(rows).filter((row) => row && seconds(row.ts) !== null && text(row.id))
    .map((row) => ({key: `grant:${row.id}@${row.ts}`, kind: "grant", ts: row.ts, job: `job:${row.id}`, to: text(row.to)}));

  /**
   * @param {Object[]} jobs state.jobs: the hub's last runner jobs, each with id, task, code and finished.
   * @param {Object[]} tasks state.tasks, whose roles name who added an operator row.
   * @returns {Object[]} {key, kind: "row", ts, ok, task, askers} per finished job: ok for exit 0, askers the names
   * holding A on its row, to whom the sheet flies back.
   */
  function results(jobs, tasks) {
    const rows = new Map(list(tasks).filter((row) => row && text(row.task)).map((row) => [row.task, row]));
    return list(jobs).filter((job) => job && text(job.id) && seconds(job.finished) !== null).map((job) => {
      const roles = (rows.get(job.task) || {}).roles || {};
      const askers = Object.entries(roles).filter(([, held]) => text(held).includes(ASKER)).map(([name]) => name);
      return {key: `row:${job.id}`, kind: "row", ts: job.finished, ok: job.code === 0, task: text(job.task), askers};
    });
  }

  /**
   * @param {string} repo a repository's tree name.
   * @param {number} ts the tag's time, seconds.
   * @param {string} version the tag's version.
   * @returns {string} the key of that tag's event.
   */
  const tagKey = (repo, ts, version) => `tag:${repo}@${ts}/${version}`;

  /**
   * @param {Object} releases the Harbour view's release state by repository.
   * @returns {Object[]} {key, kind: "tag", ts, repo, version} per tag a repository's release state lists.
   */
  const tags = (releases) => Object.entries(releases).flatMap(([repo, release]) => list(release && release.tags)
    .filter((tag) => Array.isArray(tag) && seconds(tag[0]) !== null).map(([ts, version]) => ({key: tagKey(repo, ts, text(version)), kind: "tag", ts, repo, version: text(version)})));

  /**
   * @param {Object|null} harbour the /api/harbour answer.
   * @returns {Object|null} its releases: each repository's release state, null for a repository whose state the hub
   * does not know; null as a whole while the hub knows none.
   */
  const releasesOf = (harbour) => (harbour && harbour.releases && typeof harbour.releases === "object" ? harbour.releases : null);

  /**
   * @param {Object} state the hub state; state.mail holds the posts and newsletters of the hub's own radio window with
   * their readers, whatever window the page shows, null when the hub could not read the readers.
   * @param {Object|null} harbour the /api/harbour answer or {releases} the engine merged, read by releasesOf().
   * @param {Object} classes the Radio page's table of radio classes.
   * @param {Object[]} [extra] events only this page saw, such as a Match card landing.
   * @returns {Object} the motion history {since, until, events, releases, mail}: the seconds the state's window spans,
   * every radio, grant, row, tag and extra event by time, then key, the release state by repository, null while it
   * is unknown, and the mail events the mailbox flags read, null while their readers are unknown.
   */
  function history(state, harbour, classes, extra = []) {
    const releases = releasesOf(harbour);
    const events = [...radio(state.radio, classes), ...grants(state.grants), ...results(state.jobs, state.tasks), ...tags(releases || {}), ...extra].sort(byTime);
    const until = seconds(state.until) ?? seconds(state.now) ?? 0;
    const mail = Array.isArray(state.mail) ? radio(state.mail, classes) : null;
    return {since: seconds(state.since) ?? until - DAY, until, events, releases, mail};
  }

  /**
   * @param {Object} event a radio event.
   * @param {Object} worker {key, names}: an agent's session key and the names it goes by.
   * @returns {boolean} whether the event reaches the agent: it names the agent, or another sent it to everyone.
   */
  const reaches = (event, worker) => event.source !== worker.key && (event.all || event.targets.includes(worker.key) || event.to.some((name) => worker.names.includes(name)));

  /**
   * @param {Object[]} events the mail events.
   * @param {Object} worker {key, names}.
   * @param {string} cls post or newsletter.
   * @param {number} t the moment, seconds.
   * @returns {number} how many events of that class reached the agent by t and stay unread at t: read means the
   * agent's own receipt lies at or before t; an event whose readers are unknown counts as read.
   */
  const unread = (events, worker, cls, t) => events.filter((event) => event.kind === "radio" && event.cls === cls && event.ts <= t && event.read !== null
    && reaches(event, worker) && !(Object.hasOwn(event.read, worker.key) && event.read[worker.key] <= t)).length;

  /**
   * @param {Map} starts the live starts: event key to the second the page saw it arrive.
   * @param {Object[]} events the history's events.
   * @param {number} now the second the page sees them.
   * @param {Function} isNew (event) => whether the page sees the event arrive now, which the engine decides per source.
   * @param {number} keep seconds a start is kept; older starts leave.
   * @returns {Object[]} the new events without a start, each starting now, whatever time it carries.
   */
  function record(starts, events, now, isNew, keep) {
    [...starts].filter(([, start]) => start < now - keep).forEach(([key]) => starts.delete(key));
    const fresh = events.filter((event) => !starts.has(event.key) && isNew(event));
    fresh.forEach((event) => starts.set(event.key, now));
    return fresh;
  }

  return {DAY, radio, grants, results, tagKey, tags, releasesOf, history, reaches, unread, record};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourFeed;
}
