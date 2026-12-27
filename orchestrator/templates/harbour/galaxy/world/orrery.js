const HarbourGalaxyOrrery = (() => {
  "use strict";
  const GOLDEN = Math.PI * (3 - Math.sqrt(5));
  const PLANET = {min: 1.4, max: 6.5};
  const SUN = {radius: 7, first: 320, step: 230};
  const RING = {first: 22, step: 12, pack: 8, max: 8};
  const MOON = {radius: 0.55, gap: 1.6, band: 5, clamp: 40};
  const STATION = {orbit: 12, size: 1.6};
  const CITADEL = {radius: 24};
  const GLOW = {steps: 4};
  const CI_RING = {green: "green", red: "red", pending: "amber"};

  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const slotOf = (value) => (Number.isInteger(value) && value >= 0 ? value : null);
  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

  /**
   * @param {number} radius the orbit's radius in scene units.
   * @param {number} angle the angle on it in radians.
   * @returns {number[]} [x, z] of that point about the orbit's centre.
   */
  const onOrbit = (radius, angle) => [radius * Math.cos(angle), radius * Math.sin(angle)];

  /**
   * @param {number[]} centre [x, y, z] of the body orbited.
   * @param {number[]} offset [x, z] about it.
   * @returns {number[]} [x, y, z] in the orbit plane of the centre.
   */
  const around = (centre, offset) => [centre[0] + offset[0], centre[1], centre[2] + offset[1]];

  /**
   * @param {number} slot a sun's stored galaxy slot.
   * @returns {number[]|null} [x, y, z] of the sun: slot n stands SUN.first + SUN.step × √n from the citadel at n golden
   * angles, a phyllotaxis spiral, so a slot's place never depends on how many other suns exist; null for no slot.
   */
  function sunAt(slot) {
    const at = slotOf(slot);
    return at === null ? null : around([0, 0, 0], onOrbit(SUN.first + SUN.step * Math.sqrt(at), at * GOLDEN));
  }

  /**
   * @param {number[]} sun [x, y, z] of the planet's sun.
   * @param {Object} orbit the planet's stored orbit {ring, slot}.
   * @returns {number[]|null} [x, y, z] of the planet: RING.first + (ring - 1) × RING.step + RING.pack × √slot from its
   * sun at (slot + ring / 2) golden angles, ring clamped to 1 to RING.max; null without a ring and slot.
   */
  function planetAt(sun, orbit) {
    const ring = orbit && Number.isInteger(orbit.ring) && orbit.ring >= 1 ? Math.min(orbit.ring, RING.max) : null;
    const slot = orbit ? slotOf(orbit.slot) : null;
    if (!sun || ring === null || slot === null) {
      return null;
    }
    return around(sun, onOrbit(RING.first + (ring - 1) * RING.step + RING.pack * Math.sqrt(slot), (slot + ring / 2) * GOLDEN));
  }

  /**
   * @param {number[]} sun [x, y, z] of the station's sun.
   * @param {Object} orbit the station's stored orbit {slot}.
   * @returns {number[]|null} [x, y, z] on the inner orbit STATION.orbit at slot golden angles; null without a slot.
   */
  function stationAt(sun, orbit) {
    const slot = orbit ? slotOf(orbit.slot) : null;
    return !sun || slot === null ? null : around(sun, onOrbit(STATION.orbit, slot * GOLDEN));
  }

  /**
   * @param {number|null} distance a moon's commits ahead of plus behind the default branch.
   * @param {number} planetRadius the radius of its planet.
   * @returns {Object} {radius, clamped}: the moon's orbit radius, planetRadius + MOON.gap for distance 0 or unknown,
   * rising with ln(1 + distance) to planetRadius + MOON.gap + MOON.band at MOON.clamp commits; clamped tells that
   * the true distance lies above MOON.clamp, so the label carries the number.
   */
  function moonOrbit(distance, planetRadius) {
    const inner = planetRadius + MOON.gap;
    if (!finite(distance) || distance <= 0) {
      return {radius: inner, clamped: false};
    }
    const share = Math.min(1, Math.log1p(distance) / Math.log1p(MOON.clamp));
    return {radius: inner + MOON.band * share, clamped: distance > MOON.clamp};
  }

  /**
   * @param {number[]} planet [x, y, z] of the moon's planet.
   * @param {Object} orbit the moon's stored orbit {slot}.
   * @param {number} radius moonOrbit()'s radius.
   * @returns {number[]|null} [x, y, z] of the moon at slot golden angles; null without a slot.
   */
  function moonAt(planet, orbit, radius) {
    const slot = orbit ? slotOf(orbit.slot) : null;
    return !planet || slot === null ? null : around(planet, onOrbit(radius, slot * GOLDEN));
  }

  /**
   * @param {number|null} size the repository's size in bytes, null while unknown.
   * @param {number} largest the largest size of the feed.
   * @returns {number} the planet's radius: PLANET.min + (PLANET.max - PLANET.min) × ln(1 + size) / ln(1 + largest),
   * so 0 bytes and an unknown size give PLANET.min, the largest PLANET.max, monotonic in between.
   */
  function radius(size, largest) {
    if (!finite(size) || size <= 0 || !finite(largest) || largest <= 0) {
      return PLANET.min;
    }
    return PLANET.min + (PLANET.max - PLANET.min) * clamp(Math.log1p(size) / Math.log1p(largest), 0, 1);
  }

  /**
   * @param {number|null} activity the planet's count of the last 24 hours.
   * @param {number} highest the highest count of the feed.
   * @returns {number} the glow step 0 to GLOW.steps: 0 without activity, else ceil(GLOW.steps × ln(1 + activity) /
   * ln(1 + highest)) clamped to 1 and GLOW.steps, so the highest count of the feed glows brightest.
   */
  function glow(activity, highest) {
    if (!finite(activity) || activity <= 0 || !finite(highest) || highest <= 0) {
      return 0;
    }
    return clamp(Math.ceil(GLOW.steps * Math.log1p(activity) / Math.log1p(highest)), 1, GLOW.steps);
  }

  /**
   * @param {string|null} ci a planet's or moon's CI state: green, red, pending or null.
   * @returns {string|null} the ring's signal: green, red, amber for pending; null draws no ring.
   */
  const ring = (ci) => (typeof ci === "string" && Object.hasOwn(CI_RING, ci) ? CI_RING[ci] : null);

  /**
   * @returns {number} how far a sun system reaches from its sun with RING.max rings of planets of PLANET.max radius
   * and their outermost moons at 100 slots, the spacing the sun spiral keeps free between two suns.
   */
  const extent = () => RING.first + (RING.max - 1) * RING.step + RING.pack * Math.sqrt(100) + PLANET.max + MOON.gap + MOON.band + MOON.radius;

  return {GOLDEN, PLANET, SUN, RING, MOON, STATION, CITADEL, GLOW, sunAt, planetAt, stationAt, moonOrbit, moonAt, radius, glow, ring, extent};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyOrrery;
}
