const HarbourDay = (() => {
  "use strict";
  const LEAD_S = 1;
  const MINUTE = 60;
  const HOUR = 3600;
  const HOURS = HarbourFeed.DAY / HOUR;
  const TAG = "tag";
  const SIREN = "siren";
  const OFFICE = [{kind: "operator"}, {station: "harbour-office"}];
  const AIMS = {radio: [{station: "lighthouse"}], grant: [{entity: "queue:railway"}], row: OFFICE, card: OFFICE};
  const ORDER = Object.keys(AIMS);

  const join = (parts) => (parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`);
  const ranked = (tally) => [...tally].filter(([carrier]) => carrier !== TAG).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  const rank = (kind) => (ORDER.includes(kind) ? ORDER.indexOf(kind) : ORDER.length);

  /**
   * @param {number} seconds a length of time.
   * @returns {string} it in plain words: whole minutes below an hour, else whole hours, singular for one.
   */
  function duration(seconds) {
    const [count, unit] = seconds < HOUR ? [Math.max(1, Math.round(seconds / MINUTE)), "minute"] : [Math.round(seconds / HOUR), "hour"];
    return `${count} ${unit}${count === 1 ? "" : "s"}`;
  }

  /**
   * @param {Object|null} history HarbourFeed.history(): {events} by time; null before the motion engine was fed.
   * @param {number[]} span [from, to], the seconds the replay covers, HarbourEngine.span().
   * @param {number} count how many chapters the span splits into.
   * @param {Object} classes the Radio page's RADIO_CLASSES.
   * @returns {Object[]} one chapter {from, to, at, tally, tags, key, mayday} per equal share of the span, none for an
   * empty span: tally a Map of carrier (HarbourCarriers.carrierOf()) to how many of its events fall inside, a tag
   * counted as tag; tags the tag events; at the second the replay starts the chapter, LEAD_S before its first event or
   * its start; key what the chapter is about: tag, else the history kind of most of its drawn events, a tie going to
   * the kind first in AIMS, "" for a quiet one; mayday the sender of its first siren event, null without one.
   */
  function chapters(history, span, count, classes) {
    const [from, to] = span;
    if (!(to - from > 0)) {
      return [];
    }
    const width = (to - from) / count;
    const events = history ? history.events : [];
    return Array.from({length: count}, (_, at) => {
      const start = from + at * width;
      const end = at === count - 1 ? to : start + width;
      const inside = events.filter((event) => event.ts >= start && (event.ts < end || (at === count - 1 && event.ts === end)));
      const tally = new Map();
      const kinds = new Map();
      let mayday = null;
      inside.forEach((event) => {
        const carrier = event.kind === TAG ? TAG : HarbourCarriers.carrierOf(event, classes);
        if (carrier) {
          tally.set(carrier, (tally.get(carrier) || 0) + 1);
          kinds.set(event.kind, (kinds.get(event.kind) || 0) + 1);
        }
        if (carrier === SIREN && mayday === null) {
          mayday = event.source || "";
        }
      });
      const tags = inside.filter((event) => event.kind === TAG);
      const top = [...kinds].sort((a, b) => b[1] - a[1] || rank(a[0]) - rank(b[0]));
      const key = tags.length ? TAG : top.length ? top[0][0] : "";
      return {from: start, to: end, at: inside.length ? Math.max(start, inside[0].ts - LEAD_S) : start, tally, tags, key, mayday};
    });
  }

  /**
   * @param {Object} chapter one of chapters().
   * @param {Function} format (seconds) => the clock time the caption names.
   * @returns {string} the chapter in plain words: its time span, then what passed in it, the most frequent first, and
   * every release that sailed with its version.
   */
  function narrate(chapter, format) {
    const said = [...ranked(chapter.tally).map(([carrier, count]) => HarbourLegend.noun(carrier, count)), ...chapter.tags.map((tag) => `${tag.repo} sailed with ${tag.version || "a new version"}`)];
    const when = `${format(chapter.from)} to ${format(chapter.to)}`;
    return said.length ? `${when}: ${join(said)}.` : `${when}: quiet, nothing moved.`;
  }

  /**
   * @param {Object} chapter one of chapters().
   * @param {string} caption its narrate() text.
   * @returns {Object[]} the aims of its step, best first: for a chapter with a mayday its sender's agent, then the
   * lighthouse; else the pier of the last release that sailed, the lighthouse for radio, the crane queue for grants, the
   * operator or the office for rows and Match cards; then the whole bay.
   */
  function aims(chapter, caption) {
    const key = chapter.key;
    const found = chapter.mayday !== null ? [{entity: `agent:${chapter.mayday}`}, ...AIMS.radio]
      : key === TAG ? [{entity: `repo:${chapter.tags[chapter.tags.length - 1].repo}`, level: 1}] : Object.hasOwn(AIMS, key) ? AIMS[key] : [];
    return [...found, {bay: true}].map((aim) => ({...aim, caption}));
  }

  /**
   * @param {Object} day the tour's day setup {chapters, ms, lead}.
   * @returns {number} the seconds the whole tour plays: the opening, every chapter and the closing.
   */
  const seconds = (day) => (2 * day.lead + day.chapters * day.ms) / 1000;

  /**
   * @param {Object} day the tour's day setup {chapters, ms, lead}: how many chapters, the milliseconds each shows while
   * playing, and the milliseconds of the opening and the closing step.
   * @param {Object} context {history, span, classes, format}: HarbourFeed.history() of the motion engine, its
   * HarbourEngine.span(), the Radio page's RADIO_CLASSES and the clock formatter of the captions.
   * @returns {Object[]} the tour's steps {id, ms, replay, aims}: an opening on the bay at the span's start, one step per
   * chapter whose replay starts at the chapter's at and plays on at the speed that reaches the chapter's end as the
   * step ends, and a closing step that turns the replay live again; for an empty span only a live step.
   */
  function steps(day, context) {
    const span = context.span;
    const parts = chapters(context.history, span, day.chapters, context.classes).map((chapter, at) => ({id: `chapter-${at + 1}`, ms: day.ms,
      replay: {at: chapter.at, play: true, speed: (chapter.to - chapter.at) / (day.ms / 1000)}, aims: aims(chapter, narrate(chapter, context.format))}));
    const closing = {id: "now", ms: day.lead, replay: {live: true}, aims: [{bay: true, caption: "That was the day. The picture shows the live harbour again."}]};
    if (!parts.length) {
      return [{...closing, aims: [{bay: true, caption: "Nothing to replay yet: the picture shows the live harbour."}]}];
    }
    const width = span[1] - span[0];
    const opening = {id: "start", ms: day.lead, replay: {at: span[0], play: false},
      aims: [{bay: true, caption: `The last ${duration(width)}, replayed in ${seconds(day)} seconds; each step covers about ${duration(width / day.chapters)}.`}]};
    return [opening, ...parts, closing];
  }

  return {LEAD_S, HOURS, duration, chapters, narrate, aims, seconds, steps};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourDay;
}
