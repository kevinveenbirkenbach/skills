const HarbourDiorama = (() => {
  "use strict";
  const PAPER = {rock: 0x6b4f3a, strata: 0x846348, sand: 0xe9d6a4, grass: 0x82ad6b, hill: 0x9cc27f, belt: 0x4a4f57, post: 0x6e5a48, hull: 0x8a5a3b, deck: 0xc89b6a, sail: 0xf6f0e2, shadow: 0x000000};
  const SEA_STOPS = [[0, "rgba(38, 112, 140, 1)"], [0.5, "rgba(52, 132, 160, 1)"], [0.78, "rgba(86, 160, 186, 0.75)"], [0.92, "rgba(120, 170, 200, 0.3)"], [1, "rgba(120, 170, 200, 0)"]];
  const CARGO = [0xd9822b, 0x3f8f8a, 0xb5544b, 0x5b7fb8, 0xc9a43a, 0x7b5ea7];
  const EASE_MS = 260;
  const FX_SIZE = 0.75;
  const LABEL_H = 0.026;

  /**
   * @param {number} index a point's index.
   * @param {number} salt one value per layer.
   * @returns {number} a stable jitter in [-1, 1], so every load cuts the paper the same way.
   */
  const jitter = (index, salt) => Math.sin(index * 12.9898 + salt * 78.233) * 0.5 + Math.sin(index * 3.1 + salt) * 0.5;

  /**
   * @param {Object} THREE the three.js module.
   * @param {number} radius the layer's radius.
   * @param {number} height its thickness.
   * @param {number} y the height of its top.
   * @param {number} color its paper colour.
   * @param {number} salt its jitter salt.
   * @returns {Object} a flat-shaded, hand-cut paper disc: a cylinder whose rim wobbles.
   */
  function layer(THREE, radius, height, y, color, salt) {
    const geometry = new THREE.CylinderGeometry(radius, radius * 0.98, height, 40, 1);
    const at = geometry.attributes.position;
    for (let index = 0; index < at.count; index += 1) {
      const [x, z] = [at.getX(index), at.getZ(index)];
      const length = Math.hypot(x, z);
      if (length > 0.01) {
        const angle = Math.atan2(z, x);
        const scale = 1 + 0.035 * jitter(Math.round(angle * 40 / (2 * Math.PI)), salt);
        at.setX(index, x * scale);
        at.setZ(index, z * scale);
      }
    }
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, new THREE.MeshLambertMaterial({color, flatShading: true}));
    mesh.position.y = y - height / 2;
    return mesh;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @param {Function} paint (ctx, width, height) => void draws onto the canvas.
   * @param {number} width the canvas width.
   * @param {number} height the canvas height.
   * @returns {Object} a CanvasTexture of what paint drew.
   */
  function canvasTexture(THREE, paint, width, height) {
    const canvas = document.createElement("canvas");
    Object.assign(canvas, {width, height});
    paint(canvas.getContext("2d"), width, height);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    return texture;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @param {string} text the label.
   * @returns {Object} a sprite of the label on a paper tag, standing on its bottom edge, the same small size on screen
   * near the camera and far from it.
   */
  function label(THREE, text) {
    const shown = String(text).slice(0, 24);
    const texture = canvasTexture(THREE, (ctx, width, height) => {
      ctx.fillStyle = "rgba(250, 244, 230, 0.92)";
      ctx.beginPath();
      ctx.roundRect(2, 2, width - 4, height - 4, 14);
      ctx.fill();
      ctx.fillStyle = "#3a3026";
      ctx.font = "600 34px system-ui, sans-serif";
      const fit = Math.min(34, Math.floor((34 * (width - 32)) / Math.max(1, ctx.measureText(shown).width)));
      ctx.font = `600 ${fit}px system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(shown, width / 2, height / 2 + 2);
    }, 384, 64);
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({map: texture, depthWrite: false, sizeAttenuation: false}));
    sprite.center.set(0.5, 0);
    sprite.scale.set(LABEL_H * 6, LABEL_H, 1);
    return sprite;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @returns {Object} the sea: a disc whose colour thins out to nothing at its rim, so the sky shows through.
   */
  function sea(THREE) {
    const texture = canvasTexture(THREE, (ctx, width) => {
      const gradient = ctx.createRadialGradient(width / 2, width / 2, 0, width / 2, width / 2, width / 2);
      SEA_STOPS.forEach(([stop, colour]) => gradient.addColorStop(stop, colour));
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, width, width);
    }, 512, 512);
    const disc = new THREE.Mesh(new THREE.CircleGeometry(HarbourIsland.SEA, 96), new THREE.MeshBasicMaterial({map: texture, transparent: true, depthWrite: false}));
    disc.rotation.x = -Math.PI / 2;
    disc.renderOrder = -1;
    return disc;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @returns {Object} the island: a rock cone hanging under paper layers of sand, grass and a hill.
   */
  function island(THREE) {
    const group = new THREE.Group();
    const radius = HarbourIsland.ISLAND;
    const cone = new THREE.Mesh(new THREE.ConeGeometry(radius * 0.92, 8, 14, 3), new THREE.MeshLambertMaterial({color: PAPER.rock, flatShading: true}));
    cone.rotation.x = Math.PI;
    cone.position.y = -4.4;
    group.add(cone, layer(THREE, radius * 0.95, 0.5, -0.3, PAPER.strata, 1), layer(THREE, radius, 0.45, 0.25, PAPER.sand, 2),
      layer(THREE, radius - 1.3, 0.3, HarbourIsland.GRASS, PAPER.grass, 3), layer(THREE, HarbourIsland.HILL.radius, 0.45, HarbourIsland.HILL.top, PAPER.hill, 4));
    return group;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @returns {Object} the conveyor: a belt circling the island on posts standing in the sea.
   */
  function conveyor(THREE) {
    const group = new THREE.Group();
    const belt = new THREE.Mesh(new THREE.TorusGeometry(HarbourIsland.BELT, 0.32, 6, 120), new THREE.MeshLambertMaterial({color: PAPER.belt, flatShading: true}));
    belt.rotation.x = Math.PI / 2;
    belt.position.y = 0.45;
    group.add(belt);
    const post = new THREE.CylinderGeometry(0.12, 0.14, 1.2, 6);
    const wood = new THREE.MeshLambertMaterial({color: PAPER.post, flatShading: true});
    for (let at = 0; at < 24; at += 1) {
      const angle = (2 * Math.PI * at) / 24;
      const leg = new THREE.Mesh(post, wood);
      leg.position.set(HarbourIsland.BELT * Math.cos(angle), -0.2, HarbourIsland.BELT * Math.sin(angle));
      group.add(leg);
    }
    return group;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @param {string} kind the process kind the ship carries.
   * @returns {Object} a paper ship: an extruded hull, a deck, a sail and a tag naming the kind.
   */
  function ship(THREE, kind) {
    const group = new THREE.Group();
    const profile = new THREE.Shape();
    profile.moveTo(-1.8, 0.7);
    profile.lineTo(1.8, 0.7);
    profile.lineTo(1.3, 0);
    profile.lineTo(-1.4, 0);
    profile.closePath();
    const hull = new THREE.Mesh(new THREE.ExtrudeGeometry(profile, {depth: 1.1, bevelEnabled: false}), new THREE.MeshLambertMaterial({color: PAPER.hull, flatShading: true}));
    hull.position.z = -0.55;
    const deck = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.08, 1.0), new THREE.MeshLambertMaterial({color: PAPER.deck}));
    deck.position.y = 0.72;
    const cloth = new THREE.Shape();
    cloth.moveTo(0, 0);
    cloth.lineTo(1.5, 0);
    cloth.lineTo(0, 2.6);
    cloth.closePath();
    const sail = new THREE.Mesh(new THREE.ShapeGeometry(cloth), new THREE.MeshLambertMaterial({color: PAPER.sail, side: THREE.DoubleSide}));
    sail.position.set(-0.4, 0.8, 0);
    const tag = label(THREE, kind);
    tag.position.y = 3.6;
    group.add(hull, deck, sail, tag);
    group.userData.tag = tag;
    return group;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @param {string} repo the repository the crate stands for.
   * @param {number} index its place on the belt, which picks its colour.
   * @returns {Object} a crate with the repository's tag.
   */
  function crate(THREE, repo, index) {
    const group = new THREE.Group();
    const box = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.7, 0.9), new THREE.MeshLambertMaterial({color: CARGO[index % CARGO.length], flatShading: true}));
    box.position.y = 0.35;
    const tag = label(THREE, repo);
    tag.position.y = 0.85;
    group.add(box, tag);
    return group;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @param {HTMLCanvasElement} canvas the canvas the diorama draws on, transparent so the sky behind shows.
   * @param {Object} table the pose table (poses.json).
   * @param {Function} loaded runs each time a picture has loaded, so that a still island draws it.
   * @returns {Object} the diorama {sync, frame, resize, dispose}: sync(data) brings in {actors, repos, running}; frame({now,
   * camera, zoom, calm, effects}) moves the camera toward the wanted view, walks, poses and bobs the figures, turns the
   * belt and the ships, draws, without the pictures beside the figures when effects is false, and returns the screen places [{id, x, y, top, face, shown, drawn}] of the figures for the DOM
   * overlay, drawn false while a figure's picture still loads; resize(w, h,
   * dpr) fits the canvas; dispose() frees the GPU.
   */
  function create(THREE, canvas, table, loaded) {
    const renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true});
    renderer.setClearColor(0x000000, 0);
    const scene = new THREE.Scene();
    const eye = new THREE.PerspectiveCamera(45, 1, 0.1, 400);
    const sun = new THREE.DirectionalLight(0xffecc8, 1.7);
    sun.position.set(12, 22, 8);
    scene.add(new THREE.HemisphereLight(0xfff4e0, 0x3a5670, 1.2), sun, sea(THREE), island(THREE), conveyor(THREE));
    const textures = new Map();
    const figures = new Map();
    const crates = new Map();
    const fleet = new Map();
    const shadow = new THREE.CircleGeometry(0.42, 16);
    const shade = new THREE.MeshBasicMaterial({color: PAPER.shadow, transparent: true, opacity: 0.22, depthWrite: false});
    const look = {position: null, target: null, at: 0, size: {w: 1, h: 1}};
    const data = {actors: [], repos: [], running: []};

    const textureOf = (name) => {
      if (!textures.has(name)) {
        const texture = new THREE.Texture();
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.flipY = false;
        textures.set(name, texture);
        fetch(HarbourFigure.url(table, name), {cache: "force-cache"}).then((answer) => (answer.ok ? answer.blob() : Promise.reject(new Error(`${name}: ${answer.status}`))))
          .then((blob) => createImageBitmap(blob, {imageOrientation: "flipY"})).then((bitmap) => {
            texture.image = bitmap;
            texture.needsUpdate = true;
            loaded();
          }).catch((error) => HarbourRegistry.tell("picture", name, error));
      }
      return textures.get(name);
    };

    const sized = (sprite, texture, height, mirror) => {
      const picture = texture.image;
      const aspect = picture && picture.height ? picture.width / picture.height : 0;
      sprite.visible = aspect > 0;
      sprite.scale.set((mirror ? -1 : 1) * height * (aspect || 1), height, 1);
    };

    const figureOf = (actor) => {
      if (!figures.has(actor.id)) {
        const body = new THREE.Sprite(new THREE.SpriteMaterial({transparent: true, alphaTest: 0.05}));
        body.center.set(0.5, 0);
        const fx = new THREE.Sprite(new THREE.SpriteMaterial({transparent: true, depthWrite: false}));
        fx.center.set(0.5, 0);
        const foot = new THREE.Mesh(shadow, shade);
        foot.rotation.x = -Math.PI / 2;
        foot.position.y = 0.02;
        const group = new THREE.Group();
        group.add(foot, body, fx);
        scene.add(group);
        figures.set(actor.id, {group, body, fx, pose: "", effect: ""});
      }
      return figures.get(actor.id);
    };

    const prune = (map, keep) => {
      [...map.keys()].filter((key) => !keep.has(key)).forEach((key) => {
        const held = map.get(key);
        scene.remove(held.group || held);
        map.delete(key);
      });
    };

    function sync(next) {
      Object.assign(data, next);
      prune(figures, new Set(data.actors.map((actor) => actor.id)));
      prune(crates, new Set(data.repos));
      data.repos.forEach((repo, index) => {
        if (!crates.has(repo)) {
          const made = crate(THREE, repo, index);
          scene.add(made);
          crates.set(repo, made);
        }
      });
      const kinds = new Set(HarbourIsland.ships(data.running, 0, true).map((one) => one.kind));
      prune(fleet, kinds);
      kinds.forEach((kind) => {
        if (!fleet.has(kind)) {
          const made = ship(THREE, kind);
          scene.add(made);
          fleet.set(kind, made);
        }
      });
    }

    const toScreen = (point) => {
      const projected = point.clone().project(eye);
      return {x: (projected.x + 1) / 2 * look.size.w, y: (1 - projected.y) / 2 * look.size.h, ahead: projected.z < 1};
    };

    function aim(wanted, now, calm) {
      const goal = [new THREE.Vector3(...wanted.position), new THREE.Vector3(...wanted.target)];
      if (!look.position || calm) {
        [look.position, look.target] = goal.map((one) => one.clone());
      } else {
        const step = Math.min(1, (now - look.at) / EASE_MS);
        look.position.lerp(goal[0], step);
        look.target.lerp(goal[1], step);
      }
      look.at = now;
      eye.fov = wanted.fov;
      eye.position.copy(look.position);
      eye.lookAt(look.target);
      eye.updateProjectionMatrix();
      eye.updateMatrixWorld();
    }

    function frame({now, camera, zoom, calm, effects}) {
      aim(HarbourIsland.camera(camera, zoom), now, calm);
      const axes = {right: new THREE.Vector3().setFromMatrixColumn(eye.matrixWorld, 0), up: new THREE.Vector3().setFromMatrixColumn(eye.matrixWorld, 1)};
      HarbourIsland.cargo(data.repos, now, calm).forEach((one) => {
        const held = crates.get(one.repo);
        if (held) {
          held.position.set(one.x, 0.75, one.z);
          held.rotation.y = -one.angle;
        }
      });
      HarbourIsland.ships(data.running, now, calm).forEach((one) => {
        const held = fleet.get(one.kind);
        if (held) {
          held.position.set(one.x, calm ? 0 : 0.08 * Math.sin(now / 700 + one.x), one.z);
          held.rotation.y = -one.heading;
        }
      });
      const placed = HarbourIsland.places(data.actors, now, calm);
      const spots = [];
      for (const {actor, x, z, dx, dz} of placed) {
        const held = figureOf(actor);
        const ground = new THREE.Vector3(x, HarbourIsland.groundAt(x, z), z);
        const ahead = toScreen(ground.clone().add(new THREE.Vector3(dx, 0, dz)));
        const here = toScreen(ground);
        const {view, mirror} = HarbourFigure.viewOf(camera, dx || dz ? ahead.x - here.x : 0);
        const pose = HarbourFigure.poseOf({...actor, walking: actor.walking && !calm}, now);
        const height = HarbourIsland.FIGURE_H * (actor.role === "apprentice" ? 0.75 : 1);
        const lift = HarbourFigure.bob(now, actor.seed, actor.walking, calm) * height;
        const name = HarbourFigure.spriteOf(actor.figure, pose, view);
        const texture = textureOf(name);
        if (held.body.material.map !== texture) {
          held.body.material.map = texture;
          held.body.material.needsUpdate = true;
        }
        sized(held.body, texture, height, mirror);
        held.body.position.y = lift;
        const anchor = ground.clone().setY(ground.y + lift);
        const on = (across, upward) => anchor.clone().addScaledVector(axes.right, across).addScaledVector(axes.up, upward);
        const effect = effects && HarbourFigure.fxOf(actor, pose);
        held.fx.visible = Boolean(effect);
        if (effect) {
          const picture = textureOf(`fx-${effect}`);
          if (held.fx.material.map !== picture) {
            held.fx.material.map = picture;
            held.fx.material.needsUpdate = true;
          }
          sized(held.fx, picture, FX_SIZE, false);
          held.fx.position.copy(on(0.35 * height, 0.95 * height).sub(ground));
        }
        held.group.position.copy(ground);
        const face = HarbourFigure.faceOf(table, actor.figure, pose, view);
        const width = Math.abs(held.body.scale.x);
        const [foot, head] = [toScreen(anchor), toScreen(on(0, height))];
        const spritePx = Math.hypot(head.x - foot.x, head.y - foot.y);
        let disc = null;
        if (face && held.body.visible) {
          const centre = toScreen(on((mirror ? -1 : 1) * (face[0] - 0.5) * width, (1 - face[1]) * height));
          disc = {x: centre.x, y: centre.y, size: HarbourFigure.faceSize(face[2], spritePx), sprite: name, px: spritePx};
        }
        spots.push({id: actor.id, x: here.x, y: here.y, top: head.y, face: disc, shown: here.ahead, drawn: held.body.visible});
      }
      renderer.render(scene, eye);
      return spots;
    }

    function resize(width, height, dpr) {
      look.size = {w: width, h: height};
      renderer.setPixelRatio(dpr);
      renderer.setSize(width, height, false);
      eye.aspect = width / Math.max(1, height);
      eye.updateProjectionMatrix();
    }

    function dispose() {
      textures.forEach((texture) => texture.dispose());
      textures.clear();
      renderer.dispose();
    }

    return {sync, frame, resize, dispose};
  }

  return {create};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourDiorama;
}
