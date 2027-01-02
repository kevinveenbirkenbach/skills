  /**
   * @returns {Object} the input of HarbourGalaxyCitadel: the hub state, the world, the citadel read, the moment in
   * epoch seconds and the light of the page, its Cosmos stage, local minutes and theme.
   */
  function galaxyCitadelInput() {
    const root = document.documentElement;
    return {state, world: galaxyView.world, room: galaxyView.towns.get(HarbourGalaxyCitadel.ID) || null, now: Date.now() / 1000,
      stage: root.dataset.cosmosStage || "", minutes: HarbourTint.minutesOf(new Date()), mode: root.dataset.mode};
  }

  function galaxyTown() {
    const view = galaxyView;
    const body = view.world.bodies.get(view.surface.id) || view.surface.body;
    view.surface.town = body.kind === "citadel" ? HarbourGalaxyCitadel.drawn(galaxyCitadelInput(), view.surface.inside)
      : HarbourGalaxySurface.town(view.towns.get(view.surface.id) || null, body, view.townsBefore.get(view.surface.id) || null);
    view.scene.land(view.surface.town);
    galaxyResize();
  }

  function galaxyCitadelSigns() {
    const view = galaxyView;
    if (!view.scene || !view.surface || view.surface.id !== HarbourGalaxyCitadel.ID) {
      return;
    }
    view.surface.town = HarbourGalaxyCitadel.drawn(galaxyCitadelInput(), view.surface.inside);
    view.scene.land(view.surface.town);
    view.changed = true;
    galaxyPaint();
  }

  /**
   * @param {number[]} quay [x, z] to stand at on the drawn town.
   * @param {number[]} facing [x, z] to look toward.
   * Redraws the citadel stood on, the island or the room stood in, and stands at quay facing that point.
   */
  function galaxyStand(quay, facing) {
    const view = galaxyView;
    const C = HarbourGalaxyCamera;
    galaxyTown();
    view.cam = C.clampTo(C.landing(quay, facing), C.LIMITS.surface, GALAXY_SURFACE_BOUNDS);
    view.changed = true;
    galaxyLevel();
    galaxyPaint();
  }

  /**
   * @param {string} id a building of the citadel.
   * Steps through its door into its interior at Z3 (396 decision 6); entering reads nothing, the room draws the
   * citadel read of the cycle.
   */
  function galaxyEnter(id) {
    const view = galaxyView;
    view.surface.inside = id;
    galaxyStand(HarbourGalaxyCitadel.ROOM_LANDING, [0, 0]);
  }

  function galaxyExit() {
    const view = galaxyView;
    const id = view.surface.inside;
    view.surface.inside = null;
    galaxyStand(HarbourGalaxyCitadel.door(id), HarbourGalaxyCitadel.building(id).offset);
  }

  /**
   * @param {string} id the spot activated.
   * @param {boolean} deeper whether it was a double-click, one level in.
   * On the citadel's island a building's spot opens the hub page of its Opens column, the engine room entrance and
   * any double-click step inside (396 decisions 2 and 6); a thing inside a room opens nothing yet (398). Everywhere
   * else galaxySelect().
   */
  function galaxySpot(id, deeper) {
    const view = galaxyView;
    if (!view.surface || view.surface.id !== HarbourGalaxyCitadel.ID) {
      galaxySelect(id, deeper);
      return;
    }
    const page = HarbourGalaxyCitadel.opens(id);
    if (view.surface.inside || !HarbourGalaxyCitadel.building(id)) {
      return;
    }
    if (page && !deeper) {
      go(...page);
    } else {
      galaxyEnter(id);
    }
  }
