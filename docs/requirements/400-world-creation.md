# 400 - World Creation

## User Story

As the operator, I want to make new things where they will live: right-click empty space to link an account as a new sun, right-click a sun to found a new repository as a planet with its first requirement, right-click a planet to open a branch as a moon, each as one signed Match card, so that starting a product is one gesture in the galaxy instead of a walk through three websites and a terminal.

The world is 394, the view in which one clicks 395. Every creation is a card under the rules of 399; the first requirement of a new planet becomes its first build order (401).

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **New sun by linking**: a right-click on empty space at Z0 offers "link an account". The card asks for the forge (GitHub, Gitea or Forgejo, GitLab), the account or organisation and a token or an app installation. The secret goes through the hub's existing connect flow into the keyring (169, 191; `orchestrator/kvb_orchestrator/connecting.py` and `connections.py`); the galaxy feed, the radio and every log carry the account's name only. The sun appears in the next free slot (394 decision 4) once the link is verified by one read of the forge.
2. **New organisation or user on the own forge**: on the operator's Infinito.Nexus Gitea or Forgejo the card can create the organisation or user through that forge's API before linking it. GitHub organisations cannot be created by API, so for GitHub the menu offers linking only and says why. Rejected: opening the forge's website in a tab for the creation, because the step would leave the signed path.
3. **New planet on a sun**: a right-click on a sun offers "new planet". The card takes the repository's name, an optional template and the title of its first requirement. The creation is a signed operator row that runs pkgmgr's create, as the Harbour's build menu does for a new pier today (`add_pier()` and `CREATE` in `orchestrator/kvb_orchestrator/harbour_steer.py`). Until the row ends, the planet stands in its new slot as a construction site, as the pier does today (`building()` in the same file).
4. **First requirement**: when the row has ended and the checkout exists, the title given on the card becomes the planet's first build order (401), shown as the first construction site beside the requirement library. Nothing is written into the new repository by the galaxy itself; the build order's own card does that.
5. **New moon on a planet**: a right-click on a planet offers "new moon". The card takes the branch name and its base (the default branch unless another moon is chosen) and creates the branch in the planet's checkout through a signed operator row. The moon appears at distance 0 beside its base.
6. **Checked before the card**: a name that breaks the forge's or the repository's naming rule (for repositories the pattern `REPO` in `harbour_steer.py`), or that already exists on that sun or planet, is refused in the naming field with its reason, before any card is built.
7. **A ghost while naming**: while the card is open, a translucent body stands in the slot the new thing will take. No existing body moves, before or after.
8. **All signed**: every creation above is a Match card signed with the passkey (399). The card carries the cost preview of 404.
9. **Out of scope now**: deploying a whole new forge instance from the galaxy; creating GitHub organisations; unlinking a sun (the account controls of the hub keep that; a sun whose link is gone stays in its slot as `linked: false` while it has planets).
10. **Assets before code**: implemented only after the assets of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, assets of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no assets" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["☀️ A · Suns"]
        A1["🔗 Link card: forge, account, secret to the keyring"] --> A2["🏛️ Create organisation or user on the own Gitea"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator links a test organisation: feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🪐 B · Planets"]
        B1["🧱 New planet: signed pkgmgr create row, construction site"] --> B2["📜 First requirement becomes build order one"]
        B2 --> B3{"🧪 Integration and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🌙 C · Moons"]
        C1["🌿 New moon: signed branch row"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback on the three gestures?"}
        CF -- "✏️ changes" --> A1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Suns

- [ ] A right-click on empty space at Z0 lists "link an account"; the same click on a body does not (e2e).
      Open: linking an account reaches a forge outside this hub; the work of
      1 January 2027 takes no new outside service. The same holds for the
      whole section.
- [ ] The link card for GitHub offers no "create organisation" control and shows the sentence that GitHub offers no API for it (e2e).
- [ ] The link card for the operator's Gitea offers "create organisation" and "create user" (e2e).
- [ ] After a signed link with a stubbed forge, `/api/galaxy` lists the new sun with `linked: true` in the lowest free slot, and every older sun's `orbit` is unchanged (integration).
- [ ] The token typed into the card appears in no file under the council directory, in no radio file and in no hub log of the run (integration: a search for the fixture token counts zero hits and prints the count only).
- [ ] A link whose verifying read fails leaves no sun and shows the forge's error class on the card (integration with a 401 stub).
- [ ] A signed "create organisation" calls the stubbed Gitea API once with the given name and links the result (integration).

### Planets

- [x] A right-click on a sun lists "new planet" (e2e).
      Evidence: `tests/e2e/test_galaxy_levers_e2e.py`
      `test_a_right_click_on_a_sun_creates_a_planet_that_stands_as_a_construction_site_on_a_phone`
      and `_on_a_desktop`, by mouse and by the menu key.
- [x] The signed card adds one operator row whose command is pkgmgr's create for `<host>/<owner>/<name>` of that sun (integration on the row).
      Evidence: the same test reads the row: pkgmgr's create for that
      account. The row waits for the passkey, which the form asks for at
      once (decision 3).
- [x] While that row is open, `/api/galaxy` lists the planet with `building: true` in a slot no other planet holds (integration).
      Evidence: `tests/test_hub_galaxy_newborn.py`
      `test_a_repository_whose_creation_runs_is_a_planet_under_construction_in_a_slot_of_its_own_and_keeps_it`.
- [x] A name failing the repository pattern or equal to an existing planet of the sun disables the card's accept and shows the reason (e2e over both cases).
      Evidence: the same browser test over a bad and a taken name;
      `test_the_form_takes_exactly_the_names_the_hub_takes_and_none_that_stands`
      holds the page's rule to the hub's.
- [ ] After the row has ended and the tree lists the checkout, the planet's surface shows one construction site titled with the card's first requirement (integration, with 401).
      Open: the form takes the name only; a first requirement would need a
      place to wait until the checkout stands.
- [x] A row that failed leaves the slot marked as a failed site with the row's link, and no planet (integration).
      Evidence: `tests/test_hub_galaxy_newborn.py`
      `test_a_creation_that_failed_leaves_its_slot_as_a_plot_with_its_row_and_no_planet`;
      in the browser
      `test_a_creation_that_failed_stays_as_a_plot_whose_row_opens_on_a_phone`
      and `_on_a_desktop`.

### Moons

- [ ] A right-click on a planet lists "new moon" (e2e).
      Open: the branch is made by a command of package-manager, another
      repository (scope rule of `AGENTS.md`). The same holds for the whole
      section.
- [ ] The signed card adds one operator row that creates the named branch from the chosen base in the planet's checkout (integration against a fixture repository: the branch exists afterwards and points at the base's commit).
- [ ] The new moon appears with distance 0 and no older moon's `orbit` changes (integration).
- [ ] A branch name that already exists on the planet disables accept with the reason (e2e).

### Ghost and signing

- [ ] While a creation card is open, one translucent body stands in the slot the feed later reports for the created thing (e2e comparing the ghost's slot with the later feed).
      Open: no ghost is drawn while the name is typed.
- [ ] Closing the card without an answer removes the ghost and changes no state file (integration, directory digest).
- [ ] None of the three creations sends its action before the passkey proof (e2e over the request log, per creation).
      Open: the new planet adds its waiting row before the passkey, as
      decision 3 takes over from the bay; the command itself runs only after
      it.

### Tests

- Unit:
  - [ ] Name checks, slot choice for the ghost, the menu's offers per forge kind.
- Integration:
  - [ ] Link, organisation creation, planet row, branch row and the failure cases against stubbed forges and a fixture checkout.
- E2E:
  - [ ] In CI: the three right-click offers, the GitHub link-only card, disabled accepts, the ghost, no request before the proof.
