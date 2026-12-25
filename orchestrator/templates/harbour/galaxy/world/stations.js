const HarbourGalaxyStations = (() => {
  "use strict";
  const LAMP_WORDS = {green: "last deploy succeeded", red: "last deploy failed", amber: "deploy running", dark: "no deploy recorded"};
  const NO_PROBE = "no probe";
  const UNKNOWN = "unknown";
  const UNITS = [[86400, "d"], [3600, "h"], [60, "min"], [1, "s"]];

  const whole = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0;
  const text = (value) => (typeof value === "string" && value.trim() !== "" ? value : UNKNOWN);

  /**
   * @param {number|null} seconds an age in seconds.
   * @returns {string} the age in its largest whole unit ("3 h", "now" below a second), "" for none.
   */
  function ago(seconds) {
    if (!whole(seconds)) {
      return "";
    }
    const found = UNITS.find(([step]) => seconds >= step);
    return found ? `${Math.floor(seconds / found[0])} ${found[1]}` : "now";
  }

  /**
   * @param {Object|null} hardware the station's hardware {class, cpu, ram, disks} of the computer inventory.
   * @returns {string[]} the plaque's lines (406 decision 6): CPU, RAM and one line per disk, a field the inventory
   * leaves out named unknown; one line saying so for a host without hardware.
   */
  function plaque(hardware) {
    if (!hardware || typeof hardware !== "object") {
      return ["Hardware not in the computer inventory"];
    }
    const disks = Array.isArray(hardware.disks) && hardware.disks.length ? hardware.disks : [UNKNOWN];
    return [`CPU ${text(hardware.cpu)}`, `RAM ${text(hardware.ram)}`, ...disks.map((disk) => `Disk ${text(disk)}`)];
  }

  /**
   * @param {Object} entry a feed bay {application, probe}.
   * @returns {Object} {application, state, words}: state up, down or none, words the probe's result with its status
   * and age, NO_PROBE for an application without one (406 decision 7).
   */
  function bay(entry) {
    const probe = entry.probe && typeof entry.probe === "object" ? entry.probe : null;
    if (!probe) {
      return {application: entry.application, state: "none", words: NO_PROBE};
    }
    const status = Number.isInteger(probe.status) ? ` ${probe.status}` : "";
    const age = ago(probe.age);
    return {application: entry.application, state: probe.ok ? "up" : "down", words: `${probe.ok ? "up" : "down"}${status}${age ? `, ${age} ago` : ""}`};
  }

  /**
   * @param {Object} station a station of the feed.
   * @returns {Object} the deck docking opens (406 decision 6): {id, title, lamp {state, words}, plaque, bays, desk},
   * lamp words the last deploy's result and its age, desk the station's deploy jobs as the queue's log list gives them.
   */
  function deck(station) {
    const lamp = station.lamp && Object.hasOwn(LAMP_WORDS, station.lamp.state) ? station.lamp : {state: "dark", age: null};
    const age = ago(lamp.age);
    return {
      id: station.id, title: `${station.id.replace(/^host:/, "")} · ${text(station.type)}`, lamp: {state: lamp.state, words: `${LAMP_WORDS[lamp.state]}${age ? `, ${age} ago` : ""}`},
      plaque: plaque(station.hardware), bays: (Array.isArray(station.bays) ? station.bays : []).map(bay), desk: Array.isArray(station.desk) ? station.desk : [],
    };
  }

  return {LAMP_WORDS, NO_PROBE, ago, plaque, bay, deck};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyStations;
}
