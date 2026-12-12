const Voice = (() => {
  "use strict";
  const RANKS = {mayday: 0, "pan-pan": 1, security: 2};
  const ALARMS = new Set(["mayday", "pan-pan"]);
  const ROUTINE = 3;
  const FIELDS = 'textarea, input:not([type]), input[type="text"], input[type="search"]';

  function toneOf(row, human) {
    if (ALARMS.has(row.class)) {
      return "mayday";
    }
    return row.class === "security" || row.to.includes(human) ? "direct" : "radio";
  }

  function loudness(tone, settings) {
    const level = tone === "mayday" ? Math.max(...Object.values(settings.sounds).map((sound) => sound.volume), settings.music.volume) : settings.sounds[tone].volume;
    return level * settings.squelch;
  }

  function beep(present, settings, kinds) {
    return kinds.find((kind) => present[kind] && settings.sounds[kind].on && loudness(kind, settings) > 0) || null;
  }

  function rank(item) {
    return Object.hasOwn(RANKS, item.cls) ? RANKS[item.cls] : ROUTINE;
  }

  function enqueue(pending, item, limit) {
    const at = pending.findIndex((other) => rank(other) > rank(item));
    const next = at < 0 ? [...pending, item] : [...pending.slice(0, at), item, ...pending.slice(at)];
    return next.slice(0, limit);
  }

  /**
   * @param {Array<object>} pending the speech or bubble queue; an item dates by its row's ts, else its own ts.
   * @param {number} now the time now, epoch seconds.
   * @param {number} forget the age in seconds past which an item leaves the queue unspoken and unshown.
   * @returns {Array<object>} pending without the items sent more than forget seconds before now; an undated item stays.
   */
  function fresh(pending, now, forget) {
    return pending.filter((item) => {
      const ts = item.row ? item.row.ts : item.ts;
      return typeof ts !== "number" || ts >= now - forget;
    });
  }

  function frames(duration, rate, seconds) {
    return Math.max(Math.min(Math.ceil(duration * rate), rate * seconds), 0);
  }

  function wav(samples, rate) {
    const size = samples.length * 2;
    const buffer = new ArrayBuffer(44 + size);
    const view = new DataView(buffer);
    const text = (offset, value) => [...value].forEach((char, index) => view.setUint8(offset + index, char.charCodeAt(0)));
    text(0, "RIFF");
    view.setUint32(4, 36 + size, true);
    text(8, "WAVE");
    text(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    text(36, "data");
    view.setUint32(40, size, true);
    samples.forEach((sample, index) => {
      const level = Math.max(-1, Math.min(1, sample));
      view.setInt16(44 + index * 2, level < 0 ? level * 0x8000 : level * 0x7fff, true);
    });
    return buffer;
  }

  /**
   * @param {string} value the text of the field; its cursor and selection play no part.
   * @param {string} text the transcript.
   * @param {boolean} multiline whether the field holds several lines, so that a line break at its end starts the transcript's line.
   * @returns {string} value with the trimmed transcript at its end: alone in an empty field, right after a trailing space
   * or, in a multi-line field, a trailing line break, else after one space; value itself for an empty transcript.
   */
  function appended(value, text, multiline) {
    const words = String(text).trim();
    if (!words) {
      return value;
    }
    const joined = !value || /[ \t]$/.test(value) || (multiline && value.endsWith("\n"));
    return `${value}${joined ? "" : " "}${words}`;
  }

  return {FIELDS, toneOf, loudness, beep, rank, enqueue, fresh, frames, wav, appended};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Voice;
}
