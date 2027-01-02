from __future__ import annotations

import argparse
import json
import os
import time

from kvbq_common import (
    HISTORY_SHOWN,
    KIND_SETTINGS,
    NUMBER,
    ORDER,
    ORDER_RULES,
    OVERBOOK_KEY,
    OVERRIDES,
    PERCENT_KEYS,
    REVIEW_KIND,
    SETTINGS,
    SLOT_LIMITS,
    STRATEGY,
    SYS,
    THERMAL_LIMITS,
    fail,
    history,
    hubrows,
    ladders,
    lightgate,
    pausing,
    priorities,
    shortlane,
    strategies,
    swapgate,
    watch,
)
from kvbq_heat import (
    HEAT_KEYS,
    KEY,
    LEGACY_KEYS,
    MAPS,
    gate_of,
    gate_state,
    in_force,
    shipped,
    thermal_state,
)
from kvbq_learning import history_rows, limits, taught
from kvbq_overrides import live_overrides, steered
from kvbq_settings import (
    caps,
    config,
    config_problem,
    key_problem,
    migrated,
    order_rule,
    rules_of,
    write_config,
)
from kvbq_store import read_store, store


def learnings(cfg: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict], rows: list[dict]) -> dict:
    """Args:
        cfg: the config.
        signatures: the signature map of history.learn().
        kinds: the kind map of history.learn().
        rows: the history rows (history.read()).

    Returns:
        kinds: {kind: its learned values (history.kind_stats() with light
        and ram_cap, runs 0 for a kind without rows), slot_limit and
        slot_source (history.slot_limits())}; signatures: one object per
        learned kind and signature with its values; budget_percent,
        ram_cap_percent, load_limits (in_force()) and slot_limits of the
        config; thermal: thermal_state(); history:
        the last HISTORY_SHOWN rows by end; table: control_rows(), one row
        per kind and subkind; overrides: every override in force (the
        OVERRIDES steered() put on kinds), each with the learned value of
        its scope.
    """
    light, ram_caps = hubrows.light_kinds(cfg), cfg.get(history.RAM_CAP, {})
    unknown = history.kind_stats([], cfg["load_limits"])
    table = control_rows(cfg, kinds)
    by_scope = {row["kind"]: row for row in table}
    records = [r for stats in kinds.values() for r in stats.get(OVERRIDES, [])]
    return {
        "kinds": {
            kind: {**{k: v for k, v in (kinds.get(kind) or {**unknown, "light": kind in light, "ram_cap": ram_caps.get(kind)}).items() if k != OVERRIDES},
                   "slot_limit": limit, "slot_source": source}
            for kind, (limit, source) in limits(cfg, kinds, []).items()
        },
        "table": table,
        OVERRIDES: [{**r, "learned": by_scope.get(r["scope"], {}).get(r["field"], {}).get("learned")} for r in sorted(records, key=lambda r: r["at"])],
        "signatures": [
            {"kind": kind, "signature": name, **stats}
            for (kind, name), stats in sorted(signatures.items(), key=lambda item: item[0][::-1]) if kind != history.ANY_KIND
        ],
        "budget_percent": cfg["budget_percent"], history.RAM_CAP: ram_caps, "load_limits": in_force(cfg), SLOT_LIMITS: caps(cfg), "thermal": thermal_state(cfg, SYS),
        "history": sorted(rows, key=lambda row: row["end"])[-HISTORY_SHOWN:],
    }


def control_rows(cfg: dict, kinds: dict[str, dict]) -> list[dict]:
    """
    Args:
      cfg: the config; its slot_limits caps.
      kinds: steered() kinds with their LAYERS and OVERRIDES.

    Returns:
      One row per kind of limits() and per subkind layer, sorted by name:
      {kind (a kind or `<kind>/<sub>`), base, runs, source (the layer
      history.layer_for() picks for it, None without one), slots, ram,
      cpu: {learned, override (the record whose scope names the row, no
      job or repository), effective (the override, else for ram and cpu
      the learned value, for slots the config cap, None while only the
      band binds)}, history (the weighted run history of the row's own
      layer: {id, end, ram, cpu, weight}, oldest first)}.
    """
    names = {(kind, kind) for kind in limits(cfg, kinds, [])}
    names |= {(stats["kind"], stats["base"]) for base in kinds for stats in kinds[base].get(history.LAYERS, []) if stats["layer"] == "subkind"}
    rows = []
    for name, base in sorted(names):
        layers = kinds.get(base, {}).get(history.LAYERS, [])
        sub = name if "/" in name else None
        own = next((s for s in layers if s["layer"] == ("subkind" if sub else "kind") and s["kind"] == name), None)
        source = history.layer_for(layers, base, sub, None, None)
        records = [r for r in kinds.get(base, {}).get(OVERRIDES, []) if r["scope"] == name and not r.get("job") and not r.get("repository")]
        learned_values = {"slots": None, "ram": None, "cpu": None} if source is None else {
            "slots": source["limit"], "ram": source["ram_share"], "cpu": source["cpu_share"]}
        row = {"kind": name, "base": base, "runs": 0 if own is None else own["runs"], "source": None if source is None else source["layer"],
               "history": [] if own is None else own["history"]}
        for field in ("slots", "ram", "cpu"):
            record = next((r for r in records if r["field"] == field), None)
            fallback = caps(cfg).get(name) if field == "slots" else learned_values[field]
            row[field] = {"learned": learned_values[field], "override": record, "effective": fallback if record is None else record["value"]}
        rows.append(row)
    return rows


def cmd_learned(_: argparse.Namespace) -> int:
    cfg = config()
    now = time.time()
    signatures, kinds = taught(cfg, now)
    data = read_store()
    records = live_overrides(data.get(OVERRIDES), now, {e["id"] for e in data.get("entries", [])})
    rows = history_rows()
    found = learnings(cfg, signatures, steered(kinds, records, cfg["load_limits"]), rows) | controls_of(cfg, data, now)
    print(json.dumps({**found, "late_waits": shortlane.late_waits(rows, now)}, indent=1))
    return 0


def controls_of(cfg: dict, data: dict, now: float) -> dict:
    """Returns:
        The queue controls `learned --json` adds for the hub, each section
        keyed like its `config set` keys: strategy {name, label, changed
        (the keys off its preset), order, backfill 0|1, presets}, policy
        {name: value} and policy_bounds {name: [low, high]} (requirement
        334), priority_profiles with their sentence and preset flag (285
        decision 11), priority_ladder (ladders.shown(), 335), pause, the
        pausing.settings(), paused, the record in force or None (322),
        swap, swapgate.summary() of this reading (327 decision 5), and
        thermal_gate, gate_state() of the store (410 decision 7).
    """
    ship = shipped()
    return {
        "thermal_gate": gate_state(cfg, data, SYS, now),
        STRATEGY: {"name": strategies.name_of(cfg), "label": strategies.label(cfg, ship), "changed": strategies.changed_keys(cfg, ship),
                   ORDER: order_rule(cfg), strategies.BACKFILL: int(strategies.backfill(cfg)), "presets": strategies.presets(ship)},
        strategies.POLICY_KEY: strategies.policy(cfg),
        "policy_bounds": {name: [low, high] for name, (_, low, high) in strategies.POLICY.items()},
        priorities.PROFILES: [{**p, "sentence": priorities.sentence(p), "preset": p["name"] in priorities.PRESET_NAMES}
                              for p in priorities.profiles(cfg)],
        ladders.KEY: ladders.shown(cfg),
        pausing.KEY: pausing.settings(cfg),
        "paused": pausing.record(data, now),
        "swap": swapgate.summary(swapgate.read(watch.ROOT, cfg, now)),
    }


def stored_config() -> dict:
    """Returns:
        The config file as it stands, checked like every reader checks it;
        fail() on a missing, linked, unusable or incomplete file, so a
        change never builds on the SHIPPED fallback.
    """
    if watch.CONFIG.is_symlink():
        fail(f"{watch.CONFIG} is a link; change its target by hand")
    try:
        cfg = watch.load_config()
        checked = None if cfg is None else watch.checked_config(cfg)
    except watch.UNUSABLE as error:
        fail(f"{watch.CONFIG} is unusable ({error}); fix it by hand first")
    if checked is None:
        fail(f"no config at {watch.CONFIG}")
    problem = config_problem(checked)
    if problem is not None:
        fail(problem)
    return checked


def setting_keys(cfg: dict) -> list[str]:
    return [*(f"{section}.{name}" for section, names in SETTINGS.items() for name in names),
            *(f"{section}.{kind}" for section in KIND_SETTINGS for kind in {REVIEW_KIND: None, **cfg["slot_need_gb"]}),
            f"{STRATEGY}.{strategies.BACKFILL}", *strategies.POLICY_KEYS, *(f"{pausing.KEY}.{name}" for name in pausing.SETTINGS)]


def bound_problem(key: str, value: float) -> str | None:
    """Returns:
        Why value does not fit key beyond config_problem(): a slot limit is
        a whole number, the light-run nice level one of
        lightgate.NICE_LEVELS, every other setting lies above 0 and a load
        limit percentage at most 100; None when it fits. The core floor
        and ceiling are checked by config_problem() (sizing_problem()), the
        temperature cap and held_nice, which may be 0, by heat_problem().
    """
    if key.startswith(f"{SLOT_LIMITS}."):
        return None if isinstance(value, int) else f"{key} takes a whole number of slots"
    if key == f"load_limits.{lightgate.NICE_KEY}":
        levels = lightgate.NICE_LEVELS
        return None if isinstance(value, int) and value in levels else f"{key} takes a whole nice level from {levels[0]} to {levels[-1]}"
    if key in (f"load_limits.{name}" for name in (*HEAT_KEYS, OVERBOOK_KEY)) or key.partition(".")[0] in (STRATEGY, strategies.POLICY_KEY, pausing.KEY):
        return None
    if value <= 0:
        return f"{key} must lie above 0"
    return f"{key} is a percentage up to 100" if key in PERCENT_KEYS and value > 100 else None


def changed_config(cfg: dict, key: str, text: str) -> dict:
    """Args:
        cfg: the config file's content.
        key: `<section>.<name>`, one of setting_keys() or strategy.order;
            strategy, which writes every value of the named preset
            (strategies.applied(), requirement 334); priority_ladder
            (ladders.parsed(), requirement 335).
        text: the new value, a plain decimal number, for strategy.order one
            of ORDER_RULES, for strategy one of strategies.PRESET_NAMES, for
            priority_ladder the soft steps in order.

    Returns:
        cfg with key set to the value; fail() on an unknown key, a value
        that is no number or one the config check refuses, the bound named,
        and on a pause.* key set from an agent session (requirement 322
        decision 12).
    """
    if key.partition(".")[0] == pausing.KEY and os.environ.get("CLAUDE_CODE_SESSION_ID"):
        fail(f"{key} is the operator's setting: only a signed hub change through the runner sets it")
    if key == STRATEGY:
        if text not in strategies.PRESET_NAMES:
            fail(f"{key} is one of {', '.join(strategies.PRESET_NAMES)}")
        return checked_change(strategies.applied(cfg, text, shipped()))
    if key == ladders.KEY:
        ladder = ladders.parsed(text)
        if isinstance(ladder, str):
            fail(ladder)
        return checked_change({**cfg, ladders.KEY: ladder})
    if key == f"{STRATEGY}.{ORDER}":
        if text not in ORDER_RULES:
            fail(f"{key} is one of {', '.join(ORDER_RULES)}")
        return {**cfg, STRATEGY: {**cfg.get(STRATEGY, {}), ORDER: text}}
    if key not in setting_keys(cfg):
        fail(f"{key} is no setting config set changes; one of {', '.join([*setting_keys(cfg), f'{STRATEGY}.{ORDER}', STRATEGY, ladders.KEY])}")
    if not NUMBER.fullmatch(text):
        fail(f"{text!r} is no plain decimal number")
    value = float(text) if "." in text else int(text)
    section, _, name = key.partition(".")
    changed = {**cfg, section: {**cfg.get(section, {}), name: value}}
    problem = config_problem(changed) or bound_problem(key, value)
    if problem is not None:
        fail(problem)
    return changed


def checked_change(changed: dict) -> dict:
    problem = config_problem(changed)
    if problem is not None:
        fail(problem)
    return changed


def config_change(cfg: dict, pairs: list[tuple[str, str]]) -> dict:
    """Args:
        cfg: the config file's content.
        pairs: (key, new value) of one `config set`: one key as for
            changed_config(), or one or more settings under
            load_limits.thermal (thermal_change()).

    Returns:
        thermal_change() for keys under load_limits.thermal, else
        changed_config(); fail() on several keys that are not all thermal
        values, and on load_limits.temp_cap_c or light_span_c while the
        config sets load_limits.thermal, which replaced them (requirement
        410 decision 6).
    """
    thermal = [key.startswith(f"load_limits.{KEY}.") for key, _ in pairs]
    if all(thermal):
        return thermal_change(cfg, pairs)
    if len(pairs) > 1:
        fail(f"only load_limits.{KEY} values change together in one config set; set the others one at a time")
    key, text = pairs[0]
    if key in {f"load_limits.{name}" for name in LEGACY_KEYS} and KEY in cfg.get("load_limits", {}):
        fail(f"{key} gives way to load_limits.{KEY}, which this config sets: change the upper and lower values of its hold and light steps instead")
    return changed_config(cfg, key, text)


def placed(tree: dict, path: list[str], value: float) -> dict:
    """Returns:
        A copy of tree with value at path, every map on the way copied or
        made.
    """
    head, *rest = path
    return {**tree, head: placed(tree.get(head, {}), rest, value) if rest else value}


def with_metrics(thermal: dict, steps: dict) -> dict:
    """Args:
        thermal: load_limits.thermal with its new values.
        steps: Gate.steps before them.

    Returns:
        thermal with every metric of steps its own step lacks now
        (strategies.over_steps()) written out, so naming max beside the
        shipped second, or second beside an own max, takes neither away.
    """
    after = strategies.over_steps(shipped()[KEY], thermal)
    lost = [([step, side, metric], value) for step, sides in steps.items() for side, values in sides.items() for metric, value in values.items() if metric not in after[step][side]]
    for path, value in lost:
        thermal = placed(thermal, path, value)
    return thermal


def thermal_change(cfg: dict, pairs: list[tuple[str, str]]) -> dict:
    """Returns:
        migrated() cfg with each plain decimal number text at its key,
        load_limits.thermal.polls or load_limits.thermal.<step>.<side>.<metric>,
        all at once and then the config check, which names the bound, the
        upper a lower must stay below or the side a metric lacks; fail() on
        a bound, an unknown setting, a map or no number, the reason named
        (key_problem()).
    """
    base = migrated(cfg)
    limits = base.get("load_limits", {})
    thermal = limits.get(KEY, {})
    for key, text in pairs:
        path = key.split(".")[2:]
        problem = key_problem(path)
        if problem is not None:
            fail(problem)
        if path in MAPS:
            fail(f"{key} is a map; set one of its values")
        if not NUMBER.fullmatch(text):
            fail(f"{text!r} is no plain decimal number")
        thermal = placed(thermal, path, float(text) if "." in text else int(text))
    return checked_change({**base, "load_limits": {**limits, KEY: with_metrics(thermal, gate_of(base).steps)}})


def cmd_config(args: argparse.Namespace) -> int:
    if len(args.more) % 2:
        fail("config set takes a value after every key")
    pairs = [(args.key, args.value), *zip(args.more[::2], args.more[1::2], strict=True)]
    changed = config_change(stored_config(), pairs)
    write_config(changed)
    with store() as data:
        data[THERMAL_LIMITS] = gate_of(changed).steps
    print(f"config {', '.join(f'{key} = {value}' for key, value in pairs)}; strategy {strategies.label(changed, shipped())}")
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    """
    Args:
      args: verb set writes the profile name with its knobs (a --rename
        renames it and every rule naming it), rm drops an own profile (a
        preset exits 2 with priorities.NEVER_GO, a profile a rule names
        exits 2 through the config check), reset restores the presets,
        list prints every profile with its sentence (requirement 285
        decision 11).
    """
    if args.verb == "list":
        listed_profiles = [{**p, "sentence": priorities.sentence(p), "preset": p["name"] in priorities.PRESET_NAMES}
                           for p in priorities.profiles(config())]
        print(json.dumps(listed_profiles, indent=1) if args.json else "\n".join(f"{p['name']}\t{p['sentence']}" for p in listed_profiles))
        return 0
    cfg = priorities.migrated(stored_config())
    current = priorities.profiles(cfg)
    rules = rules_of(cfg)
    if args.verb == "set":
        name = args.rename or args.name
        if args.rename and args.name in priorities.PRESET_NAMES:
            fail(f"{args.name} is a preset; {priorities.NEVER_GO}, so it keeps its name")
        if args.rename and args.rename in {p["name"] for p in current}:
            fail(f"a profile {args.rename} exists already")
        profile = {"name": name, "order": args.order, "admit": args.admit, "others": args.others,
                   "ring": {"colour": args.colour, "style": args.style, "width": args.width}}
        clash = priorities.look_clash(current, profile, args.name if args.rename else None)
        if clash is not None:
            fail(f"{clash} already wears a {args.style} {args.colour} ring; pick another colour or line style")
        changed = priorities.profile_set(current, profile, args.name if args.rename else None)
        rules = priorities.renamed_rules(rules, args.name, name) if args.rename else rules
        shown = f"{name}: {priorities.sentence(profile)}"
    elif args.verb == "rm":
        if args.name in priorities.PRESET_NAMES:
            fail(f"{args.name} is a preset: {priorities.NEVER_GO}")
        changed, found = priorities.profile_removed(current, args.name)
        if not found:
            fail(f"no profile {args.name}; `queue.py priority profile list` shows them")
        shown = f"{args.name} removed"
    else:
        changed, shown = priorities.profiles_reset(current), "presets reset"
    write_config(checked_change({**cfg, priorities.PROFILES: changed, priorities.KEY: rules}))
    print(f"profile {shown}")
    return 0


def cmd_priority(args: argparse.Namespace) -> int:
    if args.action == "profile":
        return cmd_profile(args)
    if args.action == "list":
        rules = rules_of(config())
        print(json.dumps(rules, indent=1) if args.json else "\n".join(f"{priorities.label(r)}\t{r['mode']}" for r in rules))
        return 0
    named = {field: value for field in priorities.MATCHERS if (value := getattr(args, field)) is not None}
    if not named:
        fail("name at least one of --agent, --kind and --subkind")
    if "subkind" in named and ("kind" not in named or not history.SUBKIND_NAME.fullmatch(named["subkind"])):
        fail("--subkind needs --kind and is lower case letters, digits, _ and -")
    cfg = priorities.migrated(stored_config())
    if args.action == "set" and args.mode not in priorities.modes(cfg):
        fail(f"--mode is one of {', '.join(priorities.modes(cfg))}")
    rules = rules_of(cfg)
    if args.action == "set":
        changed = priorities.upserted(rules, {**named, "mode": args.mode})
    else:
        changed, found = priorities.removed(rules, named)
        if not found:
            print(f"priority {priorities.label(named)}: no such rule, nothing removed")
            return 0
    updated = {**cfg, priorities.KEY: changed}
    problem = config_problem(updated)
    if problem is not None:
        fail(problem)
    write_config(updated)
    print(f"priority {priorities.label(named)}: " + (args.mode if args.action == "set" else "removed"))
    return 0
