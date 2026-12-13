const HarbourCaptions = (() => {
  "use strict";
  const PREFIX = "station:";
  const STATIONS = {
    "lighthouse": "Radio: newsletters and broadcasts go out from here.",
    "harbour-office": "The operator's desk: every change waits for a yes or no.",
    "design-office": "Requirements are drawn up here before work starts.",
    "forge": "The shared machine's CPU: open it to see the load.",
    "warehouse": "The shared machine's RAM: open it to see what is used.",
    "inspection-shed": "Tests and checks run here before a change goes on.",
    "customs-gate": "MEDUSA and security: every change is checked here.",
    "signal-mast": "A red ball is the memory STOP: the crane queue halts.",
    "goods-entrance": "New issues and requests arrive here as raw material.",
    "noticeboard": "Work orders: which agent does which task.",
    "break-room": "Agents with nothing to do wait here.",
    "bunkhouse": "Agents asleep for the night start nothing new.",
    "guest-pier": "Outside contributors arrive here by rowboat.",
  };

  const nameOf = (id) => (typeof id === "string" && id.startsWith(PREFIX) ? id.slice(PREFIX.length) : "");

  /**
   * @param {string} id a station entity id, such as station:lighthouse.
   * @returns {string} the station's one-line caption; "" for an id that names no captioned station.
   */
  const of = (id) => (Object.hasOwn(STATIONS, nameOf(id)) ? STATIONS[nameOf(id)] : "");

  /**
   * @param {Object[]} stations every station the model builds, each {id}: HarbourModel.build()'s stations and its guest
   * pier.
   * @returns {string[]} the ids of the stations without a caption, then caption:<name> for every caption no station
   * has; empty when each station has exactly one caption.
   */
  function missing(stations) {
    const names = stations.map((station) => nameOf(station.id));
    const bare = stations.filter((station) => !of(station.id)).map((station) => station.id);
    const loose = Object.keys(STATIONS).filter((name) => !names.includes(name)).map((name) => `caption:${name}`);
    return [...bare, ...loose];
  }

  return {STATIONS, of, missing};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourCaptions;
}
