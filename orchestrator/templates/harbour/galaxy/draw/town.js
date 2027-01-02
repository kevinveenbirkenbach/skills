const HarbourGalaxyTown = (() => {
  "use strict";
  const STAND_INS = {"release-harbour": [16, 5, 9], "readme-tower": [6, 0, 6], "ci-lighthouse": [4, 12, 4], "requirement-library": [14, 7, 9], "issue-market": [12, 4, 10],
    workshop: [14, 6, 10]};
  const PAPERS = {"release-harbour": "wood", "readme-tower": "stone", "ci-lighthouse": "paper", "requirement-library": "brick", "issue-market": "litWood", workshop: "darkWood"};
  const STOREY = 3.2;
  const PLATE_LAYERS = [[1, 2.4, "slate"], [0.97, 0.8, "wood"], [0.93, 0.6, "haze"]];
  const SITE = {plot: [5, 0.3, 5], scaffold: 6};
  const BEAM = {height: 22, radius: 3.2, alpha: 0.35};
  const WINDOW = {w: 1, h: 1.2, columns: 6};
  const HULL = [3, 1, 1.2];
  const SPOT_LIFT = 2;
  const SHIP = {hull: [7, 1.6, 2.6], mast: [0.25, 6, 0.25], pennant: [3, 1.2]};

  /**
   * @param {Object} paper a HarbourGalaxyPaper kit for this surface alone, so its release frees what it made.
   * @param {Object} spec a building of HarbourGalaxySurface.buildings().
   * @returns {Object} the stand-in drawn until the loader's model is in: a paper block in the building's size, the tower
   * as tall as its storeys, a damaged one tilted and darkened, a site or shuttered one a low plot.
   */
  function standIn(paper, spec) {
    const P = HarbourGalaxyPaper;
    const {THREE} = paper;
    const [w, h, d] = STAND_INS[spec.id];
    const tall = spec.id === "readme-tower" ? Math.max(1, spec.storeys) * STOREY : h;
    const low = spec.state === "site" || spec.state === "shuttered" || spec.state === "unknown";
    const block = new THREE.Mesh(P.held(paper, new THREE.BoxGeometry(w, low ? 0.6 : tall, d)), P.toon(paper, P.PALETTE[spec.state === "damaged" ? "pitch" : PAPERS[spec.id]]));
    block.position.y = (low ? 0.6 : tall) / 2;
    block.rotation.z = spec.state === "damaged" ? 0.08 : 0;
    block.name = "stand-in";
    return block;
  }

  /**
   * @param {Object} paper the surface's kit.
   * @param {Object} spec a building.
   * @returns {Object[]} the run-time parts of the building's facts: the lighthouse beam in its CI colour, a lit window
   * per open requirement, a moored hull per older tag, a plank bridge per workshop branch in its CI colour.
   */
  function extras(paper, spec) {
    const P = HarbourGalaxyPaper;
    const {THREE} = paper;
    const parts = [];
    if (spec.id === "ci-lighthouse" && spec.beam && spec.state !== "unknown") {
      const beam = new THREE.Mesh(P.held(paper, new THREE.ConeGeometry(BEAM.radius, BEAM.height, 16, 1, true)), P.lit(paper, spec.beam, BEAM.alpha));
      beam.position.y = STAND_INS["ci-lighthouse"][1] + BEAM.height / 2;
      beam.rotation.x = Math.PI;
      beam.name = "signal-beam";
      parts.push(beam);
    }
    if (spec.id === "requirement-library") {
      for (let index = 0; index < spec.windows; index += 1) {
        const pane = new THREE.Mesh(P.held(paper, new THREE.PlaneGeometry(WINDOW.w, WINDOW.h)), P.toon(paper, P.PALETTE.lamp));
        pane.position.set(-5 + (index % WINDOW.columns) * 2, 1.5 + Math.floor(index / WINDOW.columns) * 1.6, STAND_INS["requirement-library"][2] / 2 + 0.05);
        pane.name = "lamp-window";
        parts.push(pane);
      }
    }
    if (spec.id === "release-harbour") {
      for (let index = 0; index < spec.hulls; index += 1) {
        const hull = new THREE.Mesh(P.held(paper, new THREE.BoxGeometry(...HULL)), P.toon(paper, P.PALETTE.wood));
        hull.position.set(-10 + index * 3, 0.5, 8);
        hull.name = "hull";
        parts.push(hull);
      }
    }
    if (spec.id === "workshop") {
      spec.bridges.forEach((bridge, index) => {
        const plank = new THREE.Mesh(P.held(paper, new THREE.BoxGeometry(1.4, 0.3, 6)), P.lit(paper, bridge.signal, P.OPAQUE) || P.toon(paper, P.PALETTE.paper));
        plank.position.set(-6 + index * 2.2, 0.2, 8);
        plank.name = "signal-bridge";
        parts.push(plank);
      });
    }
    return parts;
  }

  /**
   * @param {Object} paper the surface's kit.
   * @param {Object[]} pieces the parts of a citadel thing of HarbourGalaxyCitadel, each {shape, size, at, paper|signal,
   * alpha, flip, name}: a box, pane, ball, rod, disc or cone of size [w, h, d] at [x, y, z] in its holder.
   * @returns {Object[]} their meshes, a signal piece unlit in its run-time colour, any other in its palette paper.
   */
  function cut(paper, pieces) {
    const P = HarbourGalaxyPaper;
    const {THREE} = paper;
    const shapes = {box: ([w, h, d]) => new THREE.BoxGeometry(w, h, d), pane: ([w, h]) => new THREE.PlaneGeometry(w, h), ball: ([w]) => new THREE.SphereGeometry(w / 2, 10, 8),
      rod: ([w, h]) => new THREE.CylinderGeometry(w / 2, w / 2, h, 10), disc: ([w, h]) => new THREE.CylinderGeometry(w / 2, w / 2, h, 16),
      cone: ([w, h]) => new THREE.ConeGeometry(w / 2, h, 16, 1, true)};
    return pieces.map((piece) => {
      const mesh = new THREE.Mesh(P.held(paper, shapes[piece.shape](piece.size)), P.lit(paper, piece.signal, piece.alpha || P.OPAQUE) || P.toon(paper, P.PALETTE[piece.paper]));
      mesh.position.set(...piece.at);
      mesh.rotation.x = piece.shape === "disc" ? Math.PI / 2 : Number(Boolean(piece.flip)) * Math.PI;
      mesh.name = piece.name;
      return mesh;
    });
  }

  /**
   * @param {Object} paper the surface's kit.
   * @returns {Object[]} a ship leaving the release harbour: hull, mast and the pennant of its building.
   */
  function launched(paper) {
    const P = HarbourGalaxyPaper;
    const {THREE} = paper;
    const [hull, mast, pennant] = [[new THREE.BoxGeometry(...SHIP.hull), P.PALETTE.wood, SHIP.hull[1] / 2, "launch-hull"], [new THREE.BoxGeometry(...SHIP.mast), P.PALETTE.darkWood, SHIP.hull[1] + SHIP.mast[1] / 2, "launch-mast"],
      [new THREE.PlaneGeometry(...SHIP.pennant), P.PALETTE.lamp, SHIP.hull[1] + SHIP.mast[1] - SHIP.pennant[1] / 2, "launch-pennant"]].map(([geometry, colour, y, name]) => {
      const mesh = new THREE.Mesh(P.held(paper, geometry), P.toon(paper, colour));
      mesh.position.y = y;
      mesh.name = name;
      return mesh;
    });
    pennant.position.x = SHIP.pennant[0] / 2;
    return [hull, mast, pennant];
  }

  /**
   * @param {Object} model a loaded model.
   * @param {Object} paper the surface's kit.
   * @param {string|null} signal the building's signal.
   * Colours every signal-* mesh of the model at run time (395 decision 4) on a material of its own, hides them without
   * a signal.
   */
  function paint(model, paper, signal) {
    model.traverse((node) => {
      if (node.isMesh && node.name.startsWith("signal-")) {
        const material = HarbourGalaxyPaper.lit(paper, signal, HarbourGalaxyPaper.OPAQUE);
        node.visible = Boolean(material);
        node.material = material || node.material;
      }
    });
  }

  /**
   * @param {Object} THREE the three.js module.
   * @param {Function} read (name) => a CSS custom property of the page, for the signal colours.
   * @param {Object} models {load, release}: load(name) a Promise of a THREE.Object3D of the model of that name, or of
   * null while the loader of 407 is not in, the town drawing stand-ins until it answers; release(name) hands one load
   * back to the loader, which owns the model's geometry and materials.
   * @returns {Object} the surface {group, draw(town), spots(), dispose()}: draw() builds the plate, the six buildings and
   * the construction sites of HarbourGalaxySurface.town(); spots() gives {id, kind, name, pos} for the DOM overlay;
   * dispose() frees what the town's kit made and hands every load back.
   */
  function create(THREE, read, models) {
    const P = HarbourGalaxyPaper;
    const paper = P.kit(THREE);
    P.signals(paper, read);
    const group = new THREE.Group();
    const placed = [];
    const asked = [];
    let drawn = null;

    const plate = (size) => {
      const base = new THREE.Group();
      let y = 0;
      PLATE_LAYERS.forEach(([share, height, paperName]) => {
        const radius = size * share;
        const layer = new THREE.Mesh(P.held(paper, new THREE.CylinderGeometry(radius, radius * 1.01, height, 48)), P.toon(paper, P.PALETTE[paperName]));
        layer.position.y = y - height / 2;
        y -= height * 0.6;
        base.add(layer);
      });
      base.name = "plate";
      return base;
    };

    const place = (spec, signal, parts) => {
      const holder = new THREE.Group();
      holder.position.set(spec.pos[0], 0, spec.pos[1]);
      holder.rotation.y = spec.turn;
      holder.add(...parts);
      group.add(holder);
      if (spec.spot !== false) {
        placed.push({id: spec.id, kind: spec.kind, name: spec.name, pos: [spec.pos[0], SPOT_LIFT, spec.pos[1]]});
      }
      if (spec.model) {
        asked.push(spec.model);
        P.swap(holder, models.load(spec.model), (copy) => paint(copy, paper, signal));
      }
    };

    function clear() {
      group.children.slice().forEach((child) => group.remove(child));
      placed.length = 0;
      paper.geometries.forEach((geometry) => geometry.dispose());
      paper.geometries.clear();
    }

    /**
     * @param {Object} town HarbourGalaxySurface.town() of the body stood on, or HarbourGalaxyCitadel.drawn() of the
     * citadel, whose things carry their own pieces. A redraw frees the geometry of the town before and hands back only
     * the models the new town no longer asks for.
     */
    function draw(town) {
      const sig = JSON.stringify(town);
      if (sig === drawn) {
        return;
      }
      drawn = sig;
      const before = asked.splice(0);
      clear();
      group.add(plate(town.plate.radius));
      town.buildings.forEach((spec) => place(spec, spec.beam || null, spec.pieces ? cut(paper, spec.pieces) : [standIn(paper, spec), ...extras(paper, spec)]));
      town.sites.forEach((spec) => {
        const plot = new THREE.Mesh(P.held(paper, new THREE.BoxGeometry(...SITE.plot)), P.toon(paper, P.PALETTE.darkWood));
        plot.position.y = SITE.plot[1] / 2;
        plot.name = "stand-in";
        const beam = spec.beam ? new THREE.Mesh(P.held(paper, new THREE.ConeGeometry(1.2, 8, 12, 1, true)), P.lit(paper, spec.beam, BEAM.alpha)) : null;
        if (beam) {
          beam.position.y = SITE.scaffold + 4;
          beam.rotation.x = Math.PI;
          beam.name = "signal-beam";
        }
        place({...spec, turn: 0}, spec.beam, [plot, ...(beam ? [beam] : [])]);
      });
      (town.launches || []).forEach((spec) => place(spec, null, launched(paper)));
      before.filter((name) => !asked.includes(name)).forEach(models.release);
    }

    function dispose() {
      clear();
      asked.splice(0).forEach(models.release);
      P.dispose(paper);
      drawn = null;
    }

    return {group, draw, spots: () => placed.slice(), dispose};
  }

  return {STAND_INS, STOREY, create};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyTown;
}
