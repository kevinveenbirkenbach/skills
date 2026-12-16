  function canvasTexture(size, paint) {
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    paint(canvas.getContext("2d"));
    const texture = new g3.THREE.CanvasTexture(canvas);
    texture.colorSpace = g3.THREE.SRGBColorSpace;
    return texture;
  }

  function paintGlow(context, tint) {
    const halo = context.createRadialGradient(64, 64, 0, 64, 64, 64);
    halo.addColorStop(0, tint);
    halo.addColorStop(1, "rgba(0, 0, 0, 0)");
    context.fillStyle = halo;
    context.fillRect(0, 0, 128, 128);
  }

  function cached(key, make) {
    if (!g3.textures.has(key)) {
      g3.textures.set(key, make());
    }
    return g3.textures.get(key);
  }

  function paintFace(context, key) {
    context.scale(128 / Faces.SIZE, 128 / Faces.SIZE);
    for (const [tag, part] of Faces.of(key).parts) {
      const path = tag === "path" ? new Path2D(part.d) : new Path2D();
      if (tag === "ellipse") {
        path.ellipse(part.cx, part.cy, part.rx, part.ry, 0, 0, 2 * Math.PI);
      } else if (tag === "rect") {
        path.roundRect(part.x, part.y, part.width, part.height, part.rx || 0);
      }
      context.globalAlpha = part.opacity ?? 1;
      if (part.fill && part.fill !== "none") {
        context.fillStyle = part.fill;
        context.fill(path);
      }
      if (part.stroke) {
        context.globalAlpha *= part["stroke-opacity"] ?? 1;
        context.strokeStyle = part.stroke;
        context.lineWidth = part["stroke-width"] || 1;
        context.lineCap = part["stroke-linecap"] || "butt";
        context.lineJoin = part["stroke-linejoin"] || "miter";
        context.stroke(path);
      }
    }
  }

  function badgeTexture(value) {
    const [, name, tone] = PRESENCE[value];
    const color = g3.colors[tone] || g3.colors.text;
    return cached(`${value}:${color}`, () => canvasTexture(64, (context) => {
      context.fillStyle = "rgba(255, 255, 255, 0.92)";
      context.arc(32, 32, 31, 0, 2 * Math.PI);
      context.fill();
      context.fillStyle = color;
      context.translate(12, 12);
      context.scale(2.5, 2.5);
      for (const path of document.querySelectorAll(`#${name} path`)) {
        context.fill(new Path2D(path.getAttribute("d")), path.getAttribute("fill-rule") || "nonzero");
      }
    }));
  }

  function count3d() {
    const box = g3.host && g3.host.querySelector(".graph3d");
    if (box) {
      box.dataset.faces = String(g3.faces.size);
      box.dataset.badges = String([...g3.badges.values()].filter((badge) => badge.visible).length);
      box.dataset.glows = String(g3.glows.size);
    }
    if (!g3.pulse && (g3.badges.size || g3.glows.size) && !calm.matches) {
      g3.pulse = window.requestAnimationFrame(pulse3d);
    }
  }

  function paintBadge(key, badge) {
    const value = presenceOf(key);
    badge.visible = value !== null;
    badge.userData.state = value;
    const map = value ? badgeTexture(value) : null;
    if (map && badge.material.map !== map) {
      badge.material.map = map;
      badge.material.needsUpdate = true;
    }
  }

  function badges3d() {
    for (const [key, badge] of g3.badges) {
      paintBadge(key, badge);
    }
    count3d();
  }

  function pulse3d(now) {
    g3.pulse = 0;
    if (!g3.graph || !(g3.badges.size || g3.glows.size) || calm.matches) {
      return;
    }
    const wave = 0.5 + 0.5 * Math.sin(now / 350);
    for (const glow of g3.glows.values()) {
      const {size} = glow.userData;
      glow.scale.set(size * (0.85 + 0.3 * wave), size * (0.85 + 0.3 * wave), 1);
      glow.material.opacity = 0.35 + 0.5 * wave;
    }
    for (const badge of g3.badges.values()) {
      const {state: value, size} = badge.userData;
      const beat = value === "alive" ? 1 + 0.2 * Math.max(0, Math.sin(now / 150)) : 1;
      badge.scale.set(size * beat, size * beat, 1);
      badge.material.rotation = value === "working" ? now / 500 : value === "suspending" ? Math.PI * (Math.floor(now / 1200) % 2) : 0;
      badge.material.opacity = ["sleeping", "dead", "unreachable"].includes(value) ? 0.6 + 0.4 * Math.cos(now / (value === "unreachable" ? 200 : 900)) ** 2 : 1;
    }
    g3.pulse = window.requestAnimationFrame(pulse3d);
  }

  function object3d(node) {
    const THREE = g3.THREE;
    if (!THREE || !(node.face || node.badge || node.glow)) {
      return null;
    }
    const radius = Math.cbrt(TOP[node.kind] || 1) * 5;
    const group = new THREE.Group();
    if (node.glow) {
      const tint = g3.colors[node.tone] || g3.colors.info;
      const glow = new THREE.Sprite(new THREE.SpriteMaterial({map: cached(`glow:${tint}`, () => canvasTexture(128, (context) => paintGlow(context, tint))), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending}));
      glow.userData.size = radius * 4;
      glow.scale.set(glow.userData.size, glow.userData.size, 1);
      g3.glows.set(node.id, glow);
      group.add(glow);
    }
    if (node.face) {
      const face = new THREE.Sprite(new THREE.SpriteMaterial({map: cached(`face:${node.id}`, () => canvasTexture(128, (context) => paintFace(context, node.id)))}));
      face.scale.set(radius * 2, radius * 2, 1);
      group.add(face);
      g3.faces.add(node.id);
    }
    if (node.badge) {
      const badge = new THREE.Sprite(new THREE.SpriteMaterial());
      badge.userData.size = radius * 1.1;
      badge.scale.set(badge.userData.size, badge.userData.size, 1);
      badge.position.set(0, radius * 1.7, 0);
      paintBadge(node.id, badge);
      g3.badges.set(node.id, badge);
      group.add(badge);
    }
    count3d();
    return group;
  }
