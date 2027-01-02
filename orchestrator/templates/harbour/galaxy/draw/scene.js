const HarbourGalaxyScene = (() => {
  "use strict";
  const DEPTH = {galaxy: [1, 12000], surface: [0.2, 900]};
  const LIGHT = {sun: 0xffe2b8, power: 2.4, sky: 0xe29a60, ground: 0x233c48, fill: 1.1, at: [60, 120, 40]};
  const CITADEL_MODEL = "citadel-island-base";
  const STATION_MODELS = {server: "station-server", cluster: "station-cluster", storage: "station-storage", node: "station-small-node"};
  const SHADOWED = ["map", "soft"];

  /**
   * @param {Object} renderer a THREE.WebGLRenderer.
   * @returns {string} the graphics chip's name as the context reports it, unmasked where the browser allows (408
   * decision 5); "" when it reports none.
   */
  function rendererName(renderer) {
    const gl = renderer.getContext();
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    return String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER) || "");
  }

  /**
   * @param {Object} world a HarbourGalaxyWorld.build() world.
   * @param {Object} tier a tier of HarbourGalaxyTiers.TIERS.
   * @returns {string} what the drawn galaxy depends on, so an unchanged read rebuilds nothing.
   */
  const signature = (world, tier) => JSON.stringify([tier.edges, [...world.bodies.values()].map((body) => [body.id, body.pos, body.radius, body.glow, body.ring, body.sites, body.health, body.kind, body.building]),
    world.ships.map((ship) => [ship.id, ship.pos, ship.sails, ship.more, ship.flag, ship.lantern, ship.fading])]);

  /**
   * @param {Object} THREE the three.js module.
   * @param {HTMLCanvasElement} canvas the stage's canvas.
   * @param {Function} read (name) => a CSS custom property of the page, for the run-time signal colours.
   * @param {Object} models {load, release} over HarbourGalaxyLoader of 407: load(name) a Promise of the model of that
   * name or of null, release(name) hands one load of it back.
   * @returns {Object} the galaxy scene {renderer, name, sync(world, tier), phases(world, tier), land(town), leave(), frame({cam, now, calm}),
   * resize(width, height, dpr, tier), release(), spots(), info(), dispose()}. Creating it throws where WebGL is missing,
   * which the page turns into the map and one notice (395 decision 8).
   */
  function create(THREE, canvas, read, models) {
    const P = HarbourGalaxyPaper;
    const W = HarbourGalaxyWorld;
    const C = HarbourGalaxyCamera;
    const renderer = new THREE.WebGLRenderer({canvas, antialias: true, powerPreference: "high-performance"});
    renderer.setClearColor(P.PALETTE.pitch, 1);
    const scene = new THREE.Scene();
    const eye = new THREE.PerspectiveCamera(C.FOV, 1, ...DEPTH.galaxy);
    const key = new THREE.DirectionalLight(LIGHT.sun, LIGHT.power);
    key.position.set(...LIGHT.at);
    const galaxy = new THREE.Group();
    const town = HarbourGalaxyTown.create(THREE, read, models);
    const asked = [];
    const load = (name) => {
      asked.push(name);
      return models.load(name);
    };
    town.group.visible = false;
    const sky = P.kit(THREE);
    const backdrop = P.stars(sky);
    let paper = null;
    scene.add(new THREE.HemisphereLight(LIGHT.sky, LIGHT.ground, LIGHT.fill), key, galaxy, town.group, backdrop);
    const held = new Map();
    let sig = "";
    let surface = false;
    let run = 0;

    const place = (group, pos) => {
      group.position.set(pos[0], pos[1], pos[2]);
      galaxy.add(group);
      return group;
    };

    const edged = (group, tier) => {
      if (tier.edges) {
        group.children.filter((child) => child.name === "body").forEach((mesh) => group.add(P.edges(paper, mesh)));
      }
      return group;
    };

    const fitted = (across) => (copy) => {
      const box = new THREE.Box3().setFromObject(copy);
      const size = box.getSize(new THREE.Vector3());
      copy.scale.multiplyScalar(across / Math.max(size.x, size.z, 1e-6));
    };

    /**
     * @param {Object} world HarbourGalaxyWorld.build()'s world.
     * @param {Object} tier the effective tier of HarbourGalaxyTiers.TIERS.
     * @returns {Iterator<string>} the build of the galaxy as one unit of work per yielded step name; a build the scene
     * is left or superseded in stops at its next step. A finished build hands back only the models it no longer asks
     * for, so an unchanged model set is neither fetched nor parsed again.
     */
    function* work(world, tier) {
      galaxy.children.slice().forEach((child) => galaxy.remove(child));
      held.clear();
      const before = asked.splice(0);
      let built = false;
      const old = paper;
      try {
        paper = P.kit(THREE);
        P.signals(paper, read);
        const citadel = place(new THREE.Group(), world.citadel.pos);
        citadel.add(P.citadel(paper));
        P.swap(citadel, load(CITADEL_MODEL), fitted(2 * HarbourGalaxyOrrery.CITADEL.radius));
        held.set(world.citadel.id, {group: citadel, body: world.citadel});
        yield "Citadel";
        for (const [label, bodies] of [["Suns", world.suns], ["Planets", [...world.planets, ...world.plots]], ["Moons", world.moons]]) {
          bodies.forEach((body) => held.set(body.id, {group: place(edged(P.body(paper, body), tier), body.pos), body}));
          yield label;
        }
        world.planets.forEach((planet) => {
          const sun = world.bodies.get(planet.sun);
          galaxy.add(P.orbit(paper, sun.pos, Math.hypot(planet.pos[0] - sun.pos[0], planet.pos[2] - sun.pos[2])));
        });
        yield "Orbit lines";
        world.stations.forEach((station) => {
          const group = place(new THREE.Group(), station.pos);
          group.add(P.station(paper, station));
          P.swap(group, load(STATION_MODELS[station.type] || STATION_MODELS.server), fitted(2 * station.radius));
          held.set(station.id, {group, body: station});
        });
        yield "Stations";
        world.ships.forEach((ship) => {
          const group = place(P.ship(paper, ship), ship.pos);
          const to = world.bodies.get(ship.to);
          group.lookAt(to.pos[0], to.pos[1], to.pos[2]);
          group.rotateY(Math.PI / 2);
        });
        yield "Ships";
        built = true;
      } finally {
        const dropped = before.filter((name) => !asked.includes(name));
        if (built) {
          dropped.forEach(models.release);
        } else {
          asked.push(...dropped);
        }
        if (old) {
          P.dispose(old);
        }
      }
    }

    /**
     * @param {Object} world HarbourGalaxyWorld.build()'s world.
     * @param {Object} tier the effective tier of HarbourGalaxyTiers.TIERS.
     * @returns {Iterator<string>} the build of sync() one step at a time: the citadel at the core, every sun, planet,
     * plot, moon and station at its place with orbit lines about the suns, and the ships on their lanes. It yields nothing
     * when the drawn facts and the tier's cut edges are unchanged, and stops at its next step once another build began
     * or the scene was disposed.
     */
    function* phases(world, tier) {
      const next = signature(world, tier);
      if (next === sig) {
        return;
      }
      sig = next;
      run += 1;
      const mine = run;
      const steps = work(world, tier);
      try {
        for (let item = steps.next(); !item.done; item = steps.next()) {
          yield item.value;
          if (run !== mine) {
            return;
          }
        }
      } finally {
        steps.return();
      }
    }

    /**
     * @param {Object} world HarbourGalaxyWorld.build()'s world.
     * @param {Object} tier the effective tier of HarbourGalaxyTiers.TIERS.
     * Builds the galaxy anew in one go when the drawn facts or the tier's cut edges changed.
     */
    function sync(world, tier) {
      Array.from(phases(world, tier));
    }

    /**
     * @param {Object} drawn HarbourGalaxySurface.town() of the planet or moon stood on.
     */
    function land(drawn) {
      surface = true;
      galaxy.visible = false;
      backdrop.visible = false;
      town.group.visible = true;
      town.draw(drawn);
      [eye.near, eye.far] = DEPTH.surface;
      eye.updateProjectionMatrix();
    }

    function leave() {
      surface = false;
      galaxy.visible = true;
      backdrop.visible = true;
      town.group.visible = false;
      [eye.near, eye.far] = DEPTH.galaxy;
      eye.updateProjectionMatrix();
    }

    /**
     * @param {Object} view {cam, now, calm}: the camera of HarbourGalaxyCamera, the frame time and reduced motion.
     * Poses every body (its turn and breath, its place unchanged) and draws one frame.
     */
    function frame({cam, now, calm}) {
      eye.position.set(...C.eye(cam));
      eye.lookAt(cam.target[0], 0, cam.target[1]);
      if (!surface) {
        held.forEach(({group, body}) => {
          const pose = W.pose(body, now, calm);
          group.rotation.y = pose.spin;
          group.scale.setScalar(pose.scale);
        });
      }
      renderer.render(scene, eye);
    }

    /**
     * @param {number} width the stage width in CSS pixels.
     * @param {number} height its height.
     * @param {number} dpr the device pixel ratio.
     * @param {Object} tier the effective tier: its pixel ratio caps the device's and its shadows switch the key light.
     */
    function resize(width, height, dpr, tier) {
      renderer.setPixelRatio(Math.min(dpr, tier.pixelRatio));
      renderer.setSize(width, height, false);
      eye.aspect = width / Math.max(1, height);
      eye.updateProjectionMatrix();
      const shadows = SHADOWED.includes(tier.shadows);
      renderer.shadowMap.enabled = shadows;
      renderer.shadowMap.type = tier.shadows === "soft" ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap;
      key.castShadow = shadows;
      town.group.traverse((node) => {
        if (node.isMesh) {
          node.castShadow = shadows && node.name !== "plate";
          node.receiveShadow = shadows;
        }
      });
    }

    const info = () => ({triangles: renderer.info.render.triangles, geometries: renderer.info.memory.geometries, calls: renderer.info.render.calls});

    function dispose() {
      run += 1;
      town.dispose();
      asked.splice(0).forEach(models.release);
      [paper, sky].filter(Boolean).forEach(P.dispose);
      renderer.dispose();
      renderer.forceContextLoss();
    }

    return {renderer, name: rendererName(renderer), sync, phases, land, leave, frame, resize, release: () => town.dispose(), spots: () => town.spots(), info, dispose};
  }

  return {DEPTH, CITADEL_MODEL, STATION_MODELS, rendererName, signature, create};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyScene;
}
