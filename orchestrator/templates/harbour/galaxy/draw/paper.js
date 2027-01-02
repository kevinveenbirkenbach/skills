const HarbourGalaxyPaper = (() => {
  "use strict";
  const PALETTE = {pitch: 0x282b2b, deep: 0x233c48, water: 0x294958, slate: 0x473d46, stone: 0x5d5060, haze: 0x957083, darkWood: 0x553424,
    wood: 0x674733, litWood: 0x9d5728, brick: 0x996661, ember: 0xcc6e44, lamp: 0xd5944b, glow: 0xe29a60, paper: 0xbb9f8c};
  const PLANET_PAPERS = ["water", "stone", "haze", "brick", "wood", "slate", "litWood"];
  const SIGNAL_VARS = {green: "--ok", red: "--bad", amber: "--warn"};
  const FLAG_SIGNALS = {approved: "green", "changes-requested": "red", "review-pending": "amber", draft: null};
  const RAMP = [70, 150, 255];
  const GLOW = {scale: 3.2, alpha: 0.16};
  const RING = {span: 1.55, tube: 0.05};
  const STARS = {count: 900, near: 2600, far: 5200, size: 2};
  const EDGE_ANGLE = 30;
  const CITADEL_LAYERS = [[1, 3, "slate"], [0.82, 5, "stone"], [0.6, 7, "brick"], [0.34, 9, "paper"]];
  const SAIL = {w: 0.5, h: 0.8, gap: 0.55};
  const OPAQUE = 1;
  const FADED = 0.4;

  /**
   * @param {string} id a body's id.
   * @param {number} count how many choices there are.
   * @returns {number} a stable index below count, the same for the same id on every load.
   */
  function pick(id, count) {
    let hash = 0;
    for (const char of id) {
      hash = (hash * 31 + char.codePointAt(0)) % 1000003;
    }
    return hash % count;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @returns {Object} the shared kit {THREE, ramp, materials, signals, textures, geometries, edge, orbit, own}: the toon
   * ramp of RAMP steps, the paper materials by colour, the run-time signal colours, the line materials of cut edges
   * and orbits and the materials of single bodies, all freed by dispose().
   */
  function kit(THREE) {
    const ramp = new THREE.DataTexture(new Uint8Array(RAMP), RAMP.length, 1, THREE.RedFormat);
    Object.assign(ramp, {minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, generateMipmaps: false, needsUpdate: true});
    return {THREE, ramp, materials: new Map(), signals: {}, textures: new Map(), geometries: new Set(), own: [],
      edge: new THREE.LineBasicMaterial({color: PALETTE.paper, transparent: true, opacity: 0.55}),
      orbit: new THREE.LineBasicMaterial({color: PALETTE.haze, transparent: true, opacity: 0.35})};
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {Function} read (name) => the computed value of a CSS custom property of the page.
   * Sets the signal colours green, red and amber from the hub's --ok, --bad and --warn at run time, never from an
   * asset (395 decision 4); an empty property takes --text, as the map's brush does.
   */
  function signals(paper, read) {
    Object.entries(SIGNAL_VARS).forEach(([signal, name]) => {
      const value = String(read(name) || "").trim() || String(read("--text") || "").trim();
      paper.signals[signal] = new paper.THREE.Color().setStyle(value);
    });
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number} color a palette colour.
   * @returns {Object} the shared toon material of that colour, whose RAMP steps cut the light into paper layers.
   */
  function toon(paper, color) {
    const key = `toon:${color}`;
    if (!paper.materials.has(key)) {
      paper.materials.set(key, new paper.THREE.MeshToonMaterial({color, gradientMap: paper.ramp}));
    }
    return paper.materials.get(key);
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {string|null} signal green, red or amber.
   * @param {number} opacity OPAQUE, below it for a beam or a fading object.
   * @returns {Object|null} an unlit material in that run-time signal colour, null for no signal.
   */
  function lit(paper, signal, opacity) {
    if (!signal || !paper.signals[signal]) {
      return null;
    }
    const key = `lit:${signal}:${opacity}`;
    if (!paper.materials.has(key)) {
      paper.materials.set(key, new paper.THREE.MeshBasicMaterial({color: paper.signals[signal], transparent: opacity < 1, opacity, side: paper.THREE.DoubleSide}));
    }
    return paper.materials.get(key);
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {Object} geometry a geometry made here.
   * @returns {Object} the same geometry, kept for dispose().
   */
  const held = (paper, geometry) => {
    paper.geometries.add(geometry);
    return geometry;
  };

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number} color the glow's palette colour.
   * @returns {Object} a soft round glow texture of that colour, made once.
   */
  function glowTexture(paper, color) {
    if (!paper.textures.has(color)) {
      const canvas = document.createElement("canvas");
      Object.assign(canvas, {width: 128, height: 128});
      const ctx = canvas.getContext("2d");
      const shade = new paper.THREE.Color(color);
      const gradient = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
      gradient.addColorStop(0, `rgba(${Math.round(shade.r * 255)}, ${Math.round(shade.g * 255)}, ${Math.round(shade.b * 255)}, 1)`);
      gradient.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, 128, 128);
      const texture = new paper.THREE.CanvasTexture(canvas);
      texture.colorSpace = paper.THREE.SRGBColorSpace;
      paper.textures.set(color, texture);
    }
    return paper.textures.get(color);
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number} color the glow's palette colour.
   * @param {number} size its diameter in scene units.
   * @param {number} alpha its opacity.
   * @returns {Object} an additive glow sprite, the atmosphere of a planet or the halo of a sun, its material freed by
   * dispose().
   */
  function glow(paper, color, size, alpha) {
    const {THREE} = paper;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({map: glowTexture(paper, color), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: alpha}));
    paper.own.push(sprite.material);
    sprite.scale.set(size, size, 1);
    sprite.name = "glow";
    return sprite;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number} radius the body's radius.
   * @param {string|null} signal the ring's signal, null for none.
   * @returns {Object|null} a flat ring about the body named signal-ring, null without a signal.
   */
  function ring(paper, radius, signal) {
    const material = lit(paper, signal, OPAQUE);
    if (!material) {
      return null;
    }
    const mesh = new paper.THREE.Mesh(held(paper, new paper.THREE.TorusGeometry(radius * RING.span, radius * RING.tube + 0.04, 4, 48)), material);
    mesh.rotation.x = Math.PI / 2;
    mesh.name = "signal-ring";
    return mesh;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {Object} mesh a body mesh.
   * @returns {Object} light cut edges along the mesh's creases, drawn on the high and ultra tiers.
   */
  function edges(paper, mesh) {
    const lines = new paper.THREE.LineSegments(held(paper, new paper.THREE.EdgesGeometry(mesh.geometry, EDGE_ANGLE)), paper.edge);
    lines.name = "edges";
    return lines;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {Object} spec a world body {id, kind, radius, glow, ring, sites}.
   * @returns {Object} the body's group: a faceted paper ball (lamp-lit for a sun), its glow in GLOW steps, its CI ring,
   * and for a planet with building sites, or one that is still being built, a crane on its north pole (401); the plot
   * of a creation that failed a flat disc with two crossed planks (400).
   */
  function body(paper, spec) {
    const {THREE} = paper;
    const group = new THREE.Group();
    if (spec.kind === "plot") {
      group.add(...plot(paper, spec.radius));
      return group;
    }
    const detail = spec.kind === "sun" ? 2 : spec.kind === "planet" ? 1 : 0;
    const color = spec.kind === "sun" ? PALETTE.lamp : spec.kind === "moon" ? PALETTE.paper : PALETTE[PLANET_PAPERS[pick(spec.id, PLANET_PAPERS.length)]];
    const material = spec.kind === "sun" ? new THREE.MeshBasicMaterial({color}) : toon(paper, color);
    const ball = new THREE.Mesh(held(paper, new THREE.IcosahedronGeometry(spec.radius, detail)), material);
    ball.name = "body";
    group.add(ball);
    if (spec.kind === "sun") {
      paper.own.push(material);
      group.add(glow(paper, PALETTE.glow, spec.radius * 9, 0.55));
    }
    if (spec.kind === "planet" && spec.glow > 0) {
      group.add(glow(paper, PALETTE.glow, spec.radius * GLOW.scale, GLOW.alpha * spec.glow));
    }
    const signal = ring(paper, spec.radius, spec.ring || null);
    if (signal) {
      group.add(signal);
    }
    if (spec.kind === "planet" && (spec.sites > 0 || spec.building)) {
      group.add(crane(paper, spec.radius));
    }
    return group;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number} radius the radius a new planet would have.
   * @returns {Object[]} the plot of a creation that failed: a flat disc and two crossed planks.
   */
  function plot(paper, radius) {
    const {THREE} = paper;
    const disc = new THREE.Mesh(held(paper, new THREE.CylinderGeometry(radius, radius, radius * 0.1, 24)), toon(paper, PALETTE.stone));
    disc.name = "plot";
    const planks = [-1, 1].map((side) => {
      const plank = new THREE.Mesh(held(paper, new THREE.BoxGeometry(radius * 1.6, radius * 0.1, radius * 0.25)), toon(paper, PALETTE.paper));
      plank.position.y = radius * 0.15;
      plank.rotation.y = (side * Math.PI) / 4;
      plank.name = "plank";
      return plank;
    });
    return [disc, ...planks];
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number} radius the planet's radius.
   * @returns {Object} a small paper crane standing on the planet's north pole.
   */
  function crane(paper, radius) {
    const {THREE} = paper;
    const group = new THREE.Group();
    const mast = new THREE.Mesh(held(paper, new THREE.BoxGeometry(radius * 0.08, radius * 0.7, radius * 0.08)), toon(paper, PALETTE.lamp));
    mast.position.y = radius * 1.3;
    const jib = new THREE.Mesh(held(paper, new THREE.BoxGeometry(radius * 0.5, radius * 0.06, radius * 0.06)), toon(paper, PALETTE.lamp));
    jib.position.set(radius * 0.2, radius * 1.62, 0);
    group.add(mast, jib);
    group.name = "crane";
    return group;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {Object} spec a world station {radius, health}.
   * @returns {Object} the station stand-in: a paper octahedron with its health ring, until the loader's model is in.
   */
  function station(paper, spec) {
    const group = new paper.THREE.Group();
    group.add(new paper.THREE.Mesh(held(paper, new paper.THREE.OctahedronGeometry(spec.radius, 0)), toon(paper, PALETTE.stone)));
    const signal = ring(paper, spec.radius, spec.health);
    if (signal) {
      group.add(signal);
    }
    group.name = "stand-in";
    return group;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @returns {Object} the citadel stand-in at the galaxy core: stacked paper discs with a lamp on top, until the
   * loader's citadel model is in.
   */
  function citadel(paper) {
    const {THREE} = paper;
    const group = new THREE.Group();
    let y = 0;
    CITADEL_LAYERS.forEach(([share, height, paperName]) => {
      const radius = HarbourGalaxyOrrery.CITADEL.radius * share;
      const layer = new THREE.Mesh(held(paper, new THREE.CylinderGeometry(radius * 0.96, radius, height, 9)), toon(paper, PALETTE[paperName]));
      layer.position.y = y + height / 2;
      y += height;
      group.add(layer);
    });
    const lamp = glow(paper, PALETTE.lamp, 14, 0.9);
    lamp.position.y = y + 2;
    group.add(lamp);
    group.name = "stand-in";
    return group;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {Object} spec a world ship {sails, more, flag, lantern, fading}.
   * @returns {Object} a solar-sail ship: a paper hull, one sail per check in its signal colour and a more sail, the
   * review flag at the masthead and a red lantern when its deploy failed; a fading ship is half transparent.
   */
  function ship(paper, spec) {
    const {THREE} = paper;
    const group = new THREE.Group();
    const alpha = spec.fading ? FADED : OPAQUE;
    const hull = new THREE.Mesh(held(paper, new THREE.ConeGeometry(0.45, 2.2, 5)), toon(paper, PALETTE.wood));
    hull.rotation.z = Math.PI / 2;
    group.add(hull);
    const sail = held(paper, new THREE.PlaneGeometry(SAIL.w, SAIL.h));
    [...spec.sails, ...(spec.more ? [spec.more] : [])].forEach((signal, index) => {
      const mesh = new THREE.Mesh(sail, lit(paper, signal, alpha) || toon(paper, PALETTE.paper));
      const [row, column] = [Math.floor(index / 4), index % 4];
      mesh.position.set((column - 1.5) * SAIL.gap, 0.9 + row * SAIL.h * 1.1, 0);
      mesh.name = index >= spec.sails.length ? "signal-sail-more" : "signal-sail";
      group.add(mesh);
    });
    if (spec.flag) {
      const flag = new THREE.Mesh(held(paper, new THREE.PlaneGeometry(0.6, spec.flag === "draft" ? 0.25 : 0.4)), lit(paper, FLAG_SIGNALS[spec.flag], alpha) || toon(paper, PALETTE.paper));
      flag.position.set(0.3, 0.9 + 3.6 * SAIL.h, 0);
      flag.name = "signal-flag";
      group.add(flag);
    }
    if (spec.lantern) {
      const lantern = new THREE.Mesh(held(paper, new THREE.SphereGeometry(0.22, 8, 6)), lit(paper, spec.lantern, OPAQUE));
      lantern.position.set(-1.1, 0.4, 0);
      lantern.name = "signal-lantern";
      group.add(lantern);
    }
    return group;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @param {number[]} centre [x, y, z] the orbit goes round.
   * @param {number} radius the orbit's radius.
   * @returns {Object} a faint paper line of the orbit at Z1.
   */
  function orbit(paper, centre, radius) {
    const {THREE} = paper;
    const points = Array.from({length: 97}, (_, index) => {
      const angle = (index / 96) * Math.PI * 2;
      return new THREE.Vector3(centre[0] + radius * Math.cos(angle), centre[1], centre[2] + radius * Math.sin(angle));
    });
    const line = new THREE.Line(held(paper, new THREE.BufferGeometry().setFromPoints(points)), paper.orbit);
    line.name = "orbit";
    return line;
  }

  /**
   * @param {Object} paper kit()'s kit.
   * @returns {Object} the backdrop: STARS.count paper points on a far shell, the same on every load, cut as silhouettes
   * against the dusk.
   */
  function stars(paper) {
    const {THREE} = paper;
    const positions = new Float32Array(STARS.count * 3);
    for (let index = 0; index < STARS.count; index += 1) {
      const [u, v, w] = [index * 0.618034 % 1, index * 0.754877 % 1, index * 0.569840 % 1];
      const theta = 2 * Math.PI * u;
      const phi = Math.acos(2 * v - 1);
      const radius = STARS.near + (STARS.far - STARS.near) * w;
      positions.set([radius * Math.sin(phi) * Math.cos(theta), radius * Math.cos(phi), radius * Math.sin(phi) * Math.sin(theta)], index * 3);
    }
    const geometry = held(paper, new THREE.BufferGeometry());
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const points = new THREE.Points(geometry, new THREE.PointsMaterial({color: PALETTE.paper, size: STARS.size, sizeAttenuation: false}));
    paper.own.push(points.material);
    points.name = "stars";
    return points;
  }

  /**
   * @param {Object} holder the group a stand-in named "stand-in" stands in.
   * @param {Promise} loading the loader's answer: a THREE.Object3D, or null while the model is not in.
   * @param {Function} prepare (copy) => void fits and paints the model's copy before it goes in.
   * @returns {Promise} settles once the model's copy replaced the stand-ins; a holder already taken out of the scene
   * or a null answer keeps them.
   */
  function swap(holder, loading, prepare) {
    return loading.then((model) => {
      if (!model || !holder.parent) {
        return null;
      }
      const copy = model.clone(true);
      prepare(copy);
      holder.children.filter((child) => child.name === "stand-in").forEach((child) => holder.remove(child));
      holder.add(copy);
      return copy;
    });
  }

  /**
   * @param {Object} paper kit()'s kit.
   * Frees every geometry, material and texture the kit made.
   */
  function dispose(paper) {
    paper.geometries.forEach((geometry) => geometry.dispose());
    paper.materials.forEach((material) => material.dispose());
    paper.textures.forEach((texture) => texture.dispose());
    [paper.ramp, paper.edge, paper.orbit, ...paper.own].forEach((item) => item.dispose());
    paper.geometries.clear();
    paper.materials.clear();
    paper.textures.clear();
    paper.own.length = 0;
  }

  return {PALETTE, SIGNAL_VARS, FLAG_SIGNALS, OPAQUE, pick, kit, signals, toon, lit, held, glow, ring, edges, body, station, citadel, ship, orbit, stars, swap, dispose};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyPaper;
}
