# 406 - Host Stations

## User Story

As the operator, I want every server I run to be a space station on the inner orbit of the sun whose deploys use it, with deploy ships flying to it from their planets, and docking at it to show me its services, its deploy logs and its health, so that I see my hardware next to the software it carries and start a deploy or a restart from the place it concerns, as a Match card like every other lever.

The world is 394, the ships and the view from above 395. The workstation is not a station: it is the citadel's engine room (396). Walking on a station is 398, its levers are cards (399), their cost preview 404.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Hosts are stations**: every host of the operator's computer inventory and every Infinito.Nexus deploy target is one station. It orbits, in the inner orbit, the sun whose inventory lists it. A host that several suns deploy to stands at the sun of the inventory that lists it; ships from other suns' planets fly across to it. Rejected: stations in free space between the suns, because a host would then belong to nobody at a glance.
2. **The workstation is the engine room**: the machine the hub runs on appears in the citadel (396 decision 3) and not as a station, so it is never drawn twice.
3. **Where hosts come from**: a new server module `orchestrator/kvb_orchestrator/galaxy_hosts.py` reads two sources named in a signed hub setting: the computer-inventory repository (`git.veen.world/kevinveenbirkenbach/computer-inventory`) for the machines and their hardware, and the inventory files of the Infinito.Nexus checkouts for the deploy targets and the applications assigned to each.
4. **Names, never values**: the reader parses inventory files with a YAML parser and takes host names, group names and application names only. It never returns a variable's value and never reads vaulted content, so no credential of an inventory can reach the feed. Rejected: line-based extraction, because cutting inventory lines by a separator has printed vault text before.
5. **Station types**: four models (407): a server, a cluster for a host that manages a swarm, a storage station for backup targets, and a small node for single-board machines. The type follows the host's inventory groups and its hardware class; a host that fits none is a server.
6. **Docking**: flying close to a station or stepping onto its dock (398) opens its deck: one bay per application assigned to the host, a plaque with the hardware of the inventory (CPU, RAM, disks), the health lamp, and the log desk.
7. **Health from what the hub knows**: a station's lamp is green when the last deploy job to it succeeded, red when it failed, amber while one runs, dark without a record, each with the job's age. In addition a host client, run by a timer outside the sandbox like the GitHub client, fetches the public status address of each application that names one and writes the result to `hosts-health.json` in the council directory; a bay shows its application's last probe. The hub opens no shell on a host.
8. **Logs are the hub's deploy logs**: the log desk lists the queue's logs of the deploy jobs to this host and opens one through the queue's signed log opening as the queue tab does today (112, the queue log routes in `orchestrator/kvb_orchestrator/handler.py`). Logs living on the server itself are out of scope.
9. **Deploy ships**: a running deploy job is a ship from its planet to the job's target station (395 decisions 5 and 6). The target is taken from the job's command by the deploy row's own host argument; a deploy job whose target cannot be read is a ship that waits at its planet's release harbour, labelled "target unknown".
10. **Restart and deploy only as cards**: "deploy to this station" on a planet's release harbour or at a dock, and "restart" on a bay, open the Match card of a signed operator row through the queue (399 decision 2, 279). A station has no switch that acts by itself.
11. **Stable slots**: stations take slots on the inner orbit under the rule of 394 decision 4; a host removed from the inventories leaves its slot empty.
12. **Assets before code**: implemented only after the station models of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, station models of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no models" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📒 A · Host reader"]
        A1["🗂️ galaxy_hosts.py: inventory names, hardware, applications"] --> A2["🔒 YAML parser, names only, no vault"]
        A2 --> A3{"🧪 Unit and integration green, Security reviews the reader?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🛰️ B · Stations"]
        B1["🪐 Stations on the inner orbit, four types"] --> B2["🚀 Deploy ships to their target"]
        B2 --> B3{"🧪 Unit and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots of his real hosts?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["⚓ C · Docking"]
        C1["🧰 Deck: bays, plaque, health lamp, log desk"] --> C2["🃏 Deploy and restart as cards"]
        C2 --> C3{"🧪 Integration and e2e green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator docks and starts a real deploy card: feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Host reader

- [x] An inventory fixture with three hosts in two groups yields three stations with their groups and applications (unit).
- [x] A fixture inventory carrying a vaulted value and a plain password variable yields an answer in which neither the vault text nor the password occurs (unit: the count of both markers in the serialised answer is zero).
- [x] An inventory file that is not valid YAML yields no station from that file and one entry in `hosts_errors` naming the file, never its content (unit).
- [x] A host present in both sources is one station carrying hardware from the computer inventory and applications from the deploy inventory (unit).
- [x] The host the hub runs on is absent from `stations` (unit with the host name fixture).
- [x] Without the signed setting naming the sources, `stations` is empty and the feed says `hosts: "not configured"` (integration).

### Stations

- [x] Every station of the feed has `sun` set to the sun of the inventory that lists it and a slot on the inner orbit (unit).
- [x] A swarm manager, a backup target, a single-board machine and a plain host yield the four types cluster, storage, node and server (unit over four fixtures).
- [x] Removing a host from the fixture leaves every other station's `orbit` unchanged (unit).
- [x] A running deploy job naming a known host shows one ship between its planet and that station (unit, shared with 395) (`tests/test_hub_galaxy_ships.py` `test_a_running_deploy_with_a_known_target_is_one_ship_from_its_planet_to_that_station`).
- [x] A deploy job whose target cannot be read shows a waiting ship labelled "target unknown" (unit).

### Docking

- [x] A station's deck lists one bay per application of the host and the plaque's CPU, RAM and disk lines from the inventory (e2e against the fixture) (`tests/e2e/test_harbour_galaxy_stations_e2e.py` `test_a_station_at_z1_docks_to_its_deck_with_one_bay_per_application_and_the_hardware_plaque`).
- [x] The lamp is green, red, amber and dark for a last deploy that succeeded, failed, is running and is not recorded (unit over four cases).
- [ ] A bay whose application has a probe result shows that result and its age; one without shows "no probe" (unit). Open: the host client that writes `hosts-health.json` is not built, so only the reader passes, against a fixture.
- [x] The log desk lists the deploy jobs to this host from the queue history, newest first (integration).
- [x] Opening a log from the desk goes through the queue's signed log opening: without the proof the read route answers its refusal (integration).
- [ ] "Deploy to this station" opens a Match card of an operator row naming that host and sends nothing before the signature (e2e over the request log).
- [ ] "Restart" on a bay opens a card naming host and application (e2e).
- [x] The Harbour page opens no connection to any host of the inventory: its network log shows requests to the hub only (e2e) (`tests/e2e/test_harbour_galaxy_stations_e2e.py` `test_the_harbour_page_opens_no_connection_to_any_host_of_the_inventory`).

### Tests

- Unit:
  - [x] Inventory parsing with names only, merge of the two sources, types, slots, lamp states, target reading.
- Integration:
  - [x] `stations` in the feed from fixture inventories; the unconfigured case; log desk against queue history; signed log opening.
- E2E:
  - [ ] In CI: a station at Z1, docking, bays and plaque, deploy and restart cards, the network log.
