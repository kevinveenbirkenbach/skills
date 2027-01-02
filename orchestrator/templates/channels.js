const ChannelWays = (() => {
  "use strict";
  const PREFIX = "channel:";
  const WAYS = [["radio", "Radio"], ["matrix", "Matrix"], ["mail", "Mail"]];
  const MARKS = [["sent", "Sent"], ["delivered", "Delivered"], ["read", "Read"], ["replied", "Replied"]];
  const LETTERS = "abcdefghijklmnopqrstuvwxyz234567";
  const LENGTH = 26;
  const WORDS_ONLY = "A channel carries words only. Remove the recording or the picture first, or send it to one agent.";
  const NAMES = Object.fromEntries(WAYS);

  const isChannel = (key) => key.startsWith(PREFIX);
  const idOf = (key) => key.slice(PREFIX.length);
  const wayOf = (way) => NAMES[way];

  /**
   * @param {Object[]} channels the channels of /api/channels.
   * @returns {string[][]} [value, label] of each, the recipients the composer adds to the agents and the people.
   */
  const recipients = (channels) => channels.map((channel) => [PREFIX + channel.id, `Channel: ${channel.name}`]);

  /**
   * @param {Uint8Array} bytes 16 random bytes.
   * @returns {string} the id of a thread, as threads.fresh_id() writes 128 bits: 26 characters of base32, the first one
   * with the three bits that are left over.
   */
  function threadId(bytes) {
    const bits = bytes.reduce((sum, byte) => (sum << 8n) | BigInt(byte), 0n);
    return `thr-${Array.from({length: LENGTH}, (_, place) => LETTERS[Number((bits >> BigInt(5 * (LENGTH - 1 - place))) & 31n)]).join("")}`;
  }

  /**
   * @param {Object} channel a channel of /api/channels.
   * @param {Object} message {cls, text, thread}.
   * @param {Object} items SignItems.items.
   * @returns {Object[]} one item per message that goes out, in the order of channels.channel_items(): what the passkey
   * signs is exactly whom the page shows.
   */
  function messages(channel, {cls, text, thread}, items) {
    const build = {
      radio: (member, end) => items.message(end, cls, text, "", "", ""),
      matrix: (member, end) => ({...items.matrix(member.id, end, text), thread}),
      mail: (member, end, place) => items.mail(member.id, end, channel.name, text, thread, place),
    };
    return channel.transports.flatMap((way) => channel.reach.filter((member) => member.ends[way]).map((member, place) => build[way](member, member.ends[way], place)));
  }

  /**
   * @param {Object} channel a channel of /api/channels.
   * @param {Function} word what it writes of a way and the address of somebody there, "" for none.
   * @returns {Object} {some, none}: everyone it reaches as "name (ways)", and everyone without an address on a way it
   * goes out by as "name (those ways)".
   */
  function sidesIn(channel, word) {
    const named = (has) => channel.reach.map((member) => [member, channel.transports.filter((way) => Boolean(member.ends[way]) === has)]).filter(([, ways]) => ways.length).map(([member, ways]) => `${member.name} (${ways.map((way) => word(way, member.ends[way])).join(", ")})`);
    return {some: named(true), none: named(false)};
  }

  const told = ({some, none}) => `${some.length ? `Reaches ${some.join(", ")}.` : "Reaches nobody."}${none.length ? ` No address for ${none.join(", ")}.` : ""}`;

  /**
   * @param {Object} channel a channel of /api/channels.
   * @returns {Object} sidesIn() with the ways alone.
   */
  const sides = (channel) => sidesIn(channel, wayOf);

  /**
   * @param {Object} channel a channel of /api/channels.
   * @returns {string} whom a message to it reaches on which way, and who has no address there.
   */
  const note = (channel) => told(sides(channel));

  /**
   * @param {Object} channel a channel of /api/channels.
   * @returns {string} note() with each address outside the hub, for the passkey signs these addresses.
   */
  const toSign = (channel) => told(sidesIn(channel, (way, end) => end && way !== "radio" ? `${wayOf(way)} ${end}` : wayOf(way)));

  /**
   * @param {Object} message {voice, upload} of the composer.
   * @returns {string} why a channel cannot carry it, "" when it can.
   */
  const refusal = (message) => message.voice || message.upload ? WORDS_ONLY : "";

  /**
   * @param {Object} channel the channel a message went to.
   * @param {Object} answer {sent, unreached, ok} of the hub.
   * @returns {Object} {state, lines}: the radio takes its messages at once, Matrix and mail wait for the laptop.
   */
  function handed({transports}, {sent, unreached, ok}) {
    const later = transports.filter((way) => way !== "radio").map(wayOf);
    const state = !ok ? "stored, the radio did not take all of it" : later.length ? "handed over" : "sent";
    return {state, lines: [`${sent} message${sent === 1 ? "" : "s"}.`, ...(later.length ? [`${later.join(" and ")}: the laptop sends them within a few minutes.`] : []), "Who got and read it: Controls, Circles.",
      ...unreached.map((row) => `No address: ${row.name} (${wayOf(row.transport)})`)]};
  }

  /**
   * @param {Object} row a recipient of /api/threads.
   * @param {string} mark one of MARKS.
   * @returns {Object} {known, at}: at the time the mark was first seen, null for not yet; known false where the way
   * cannot tell: a mail has no mark for read.
   */
  const marked = (row, mark) => ({known: !(row.transport === "mail" && mark === "read"), at: row.marks[mark] ?? null});

  return {WAYS, MARKS, isChannel, idOf, wayOf, recipients, threadId, messages, sides, note, toSign, refusal, handed, marked};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ChannelWays;
}
