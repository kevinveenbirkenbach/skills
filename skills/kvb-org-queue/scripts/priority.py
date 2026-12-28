from __future__ import annotations

import re

ABSOLUTE = "absolute"
FLEXIBLE = "flexible"
NORMAL = "normal"
MODES = (ABSOLUTE, FLEXIBLE, NORMAL)
STRICTNESS = {NORMAL: 0, FLEXIBLE: 1, ABSOLUTE: 2}
JOB = "job"
KEY = "priority_rules"
LEGACY = "priority_agents"
FLEXIBLE_AGENTS = frozenset({"Skills"})
MATCHERS = ("agent", "kind", "subkind")
PLAIN = (NORMAL, None)
PROFILES = "priority_profiles"
LEADS, KEEPS_RANK = "leads", "keeps_rank"
PAST_BAND, RESERVE, QUEUE = "past_band", "reserve", "queue"
BESIDE, ALONE = "beside", "alone"
ORDERS = (KEEPS_RANK, LEADS)
ADMITS = (QUEUE, RESERVE, PAST_BAND)
OTHERS = (BESIDE, ALONE)
STYLES = ("solid", "dashed", "dotted")
WIDTHS = (1, 4)
KNOBS = ("name", "order", "admit", "others", "ring")
RING = ("colour", "style", "width")
PROFILE_NAME = re.compile(r"(?![- ])[A-Za-z0-9 _-]{1,32}(?<! )")
COLOUR = re.compile(r"#[0-9a-f]{6}")
PRESETS = (
    {"name": ABSOLUTE, "order": LEADS, "admit": PAST_BAND, "others": BESIDE, "ring": {"colour": "#d4a017", "style": "solid", "width": 2}},
    {"name": FLEXIBLE, "order": LEADS, "admit": RESERVE, "others": BESIDE, "ring": {"colour": "#3b82f6", "style": "dashed", "width": 2}},
)
PRESET_NAMES = tuple(p["name"] for p in PRESETS)
NEVER_GO = "presets reset, never go"
ORDER_WORDS = {LEADS: "Leads the queue", KEEPS_RANK: "Keeps its rank"}
ADMIT_WORDS = {PAST_BAND: "starts past band and slots", RESERVE: "reserves its footprint as a head", QUEUE: "reserves nothing and starts within the band"}
OTHERS_WORDS = {BESIDE: "others start beside it within the band.", ALONE: "every job without a profile waits for it."}


def profiles(cfg: dict) -> list[dict]:
    """Returns:
        priority_profiles of cfg with every preset of PRESETS present: a
        stored preset keeps its edited knobs, a missing one comes back as
        shipped, ahead of the own profiles (requirement 285 decision 11).
    """
    stored = cfg.get(PROFILES)
    stored = [p for p in stored if isinstance(p, dict)] if isinstance(stored, list) else []
    named = {p.get("name"): p for p in stored}
    return [*(named.get(p["name"], p) for p in PRESETS), *(p for p in stored if p.get("name") not in PRESET_NAMES)]


def by_name(cfg: dict) -> dict[str, dict]:
    return {p["name"]: p for p in profiles(cfg)}


def modes(cfg: dict) -> tuple[str, ...]:
    return (*(p["name"] for p in profiles(cfg)), NORMAL)


def strictness(named: dict[str, dict]) -> dict[str, tuple[int, int]]:
    """Args:
        named: by_name() of the config.

    Returns:
        {mode: (admission rank, others rank)}: past_band over reserve over
        queue, then alone over beside; NORMAL lowest (decision 9).
    """
    return {**{name: (ADMITS.index(p["admit"]), OTHERS.index(p["others"])) for name, p in named.items()}, NORMAL: (-1, -1)}


def named_badly(profile: object, seen: set[str]) -> str | None:
    """Args:
        profile: one entry of the config's PROFILES list.
        seen: the names of the profiles before it.

    Returns:
        Why profile has other keys than KNOBS or a name profile_problem()
        refuses, None when it has neither fault.
    """
    if not isinstance(profile, dict) or set(profile) != set(KNOBS):
        return f"{PROFILES} holds {profile!r}, no {{{', '.join(KNOBS)}}} profile"
    name = profile["name"]
    if not isinstance(name, str) or not PROFILE_NAME.fullmatch(name) or name == NORMAL:
        return f"{PROFILES} holds the name {name!r}: 1 to 32 letters, digits, space, _ or -, never {NORMAL}"
    return f"{PROFILES} names {name} twice" if name in seen else None


def ring_drawn(ring: dict) -> bool:
    """Args:
        ring: a dict with exactly the keys of RING.

    Returns:
        Whether its colour is `#rrggbb`, its style one of STYLES and its
        width a whole px from WIDTHS[0] to WIDTHS[1].
    """
    colour, width = ring["colour"], ring["width"]
    if not isinstance(colour, str) or not COLOUR.fullmatch(colour) or ring["style"] not in STYLES:
        return False
    return isinstance(width, int) and not isinstance(width, bool) and WIDTHS[0] <= width <= WIDTHS[1]


def knobs_problem(profile: dict) -> str | None:
    """Args:
        profile: a profile named_badly() passed.

    Returns:
        Why one of its knobs or its ring is none profile_problem() takes,
        None when all are.
    """
    name, ring = profile["name"], profile["ring"]
    for knob, words in (("order", ORDERS), ("admit", ADMITS), ("others", OTHERS)):
        if profile[knob] not in words:
            return f"{PROFILES} {name}: {knob} is one of {', '.join(words)}"
    if not isinstance(ring, dict) or set(ring) != set(RING):
        return f"{PROFILES} {name}: ring is {{{', '.join(RING)}}}"
    if not ring_drawn(ring):
        return f"{PROFILES} {name}: ring colour #rrggbb, style one of {', '.join(STYLES)}, width {WIDTHS[0]} to {WIDTHS[1]} px"
    return None


def profile_problem(raw: object) -> str | None:
    """Returns:
        Why raw is no list of {name, order, admit, others, ring: {colour,
        style, width}} profiles with names PROFILE_NAME matches, none of
        them NORMAL nor twice, each knob one of its words, colour `#rrggbb`,
        style one of STYLES and width a whole px from WIDTHS[0] to
        WIDTHS[1]; None when it is one or unset.
    """
    if raw is None:
        return None
    if not isinstance(raw, list):
        return f"{PROFILES} is no list of profiles"
    seen: set[str] = set()
    for profile in raw:
        found = named_badly(profile, seen) or knobs_problem(profile)
        if found is not None:
            return found
        seen.add(profile["name"])
    return None


def sentence(profile: dict) -> str:
    """Returns:
        What the profile does in one line, from its knobs, e.g. `Leads the
        queue, starts past band and slots; others start beside it within
        the band.`
    """
    return f"{ORDER_WORDS[profile['order']]}, {ADMIT_WORDS[profile['admit']]}; {OTHERS_WORDS[profile['others']]}"


def profile_set(listed: list[dict], profile: dict, old: str | None = None) -> list[dict]:
    """Returns:
        listed with profile in place of the one named old (a rename) or of
        its own name, else appended.
    """
    replaced = old or profile["name"]
    at = next((index for index, p in enumerate(listed) if p["name"] == replaced), None)
    if at is None:
        return [*listed, profile]
    return [*listed[:at], profile, *listed[at + 1 :]]


def look_clash(listed: list[dict], profile: dict, old: str | None = None) -> str | None:
    """Args:
        listed: the profiles before the change.
        profile: the profile being set.
        old: the name it had before a rename, None otherwise.

    Returns:
        The name of another profile whose ring has the same colour and line
        style (requirement 305 decision 9: a ring reads without its name),
        None when none has.
    """
    own = {old or profile["name"], profile["name"]}
    look = (profile["ring"]["colour"], profile["ring"]["style"])
    return next((p["name"] for p in listed if p["name"] not in own and (p["ring"]["colour"], p["ring"]["style"]) == look), None)


def profile_removed(listed: list[dict], name: str) -> tuple[list[dict], bool]:
    kept = [p for p in listed if p["name"] != name]
    return kept, len(kept) != len(listed)


def profiles_reset(listed: list[dict]) -> list[dict]:
    """Returns:
        listed with every preset back to its PRESETS knobs, the own profiles
        kept in their order.
    """
    return [*(dict(p) for p in PRESETS), *(p for p in listed if p["name"] not in PRESET_NAMES)]


def renamed_rules(rules: list[dict], old: str, new: str) -> list[dict]:
    return [{**rule, "mode": new} if rule.get("mode") == old else rule for rule in rules]


def matchers(rule: dict) -> dict[str, str]:
    return {field: rule[field] for field in MATCHERS if rule.get(field) is not None}


def worded(named: dict[str, str]) -> bool:
    return bool(named) and all(isinstance(value, str) and value for value in named.values())


def rule_problem(rule: object, known: tuple[str, ...]) -> str | None:
    """Args:
        rule: one entry of the config's priority_rules.
        known: the modes it may name.

    Returns:
        Why problem() refuses the rule by itself, None when it does not.
    """
    if not isinstance(rule, dict) or set(rule) - {*MATCHERS, "mode"} or rule.get("mode") not in known:
        return f"{KEY} holds {rule!r}, no {{agent?, kind?, subkind?, mode}} rule with mode {', '.join(known)}"
    named = matchers(rule)
    if len(named) != len(set(rule) - {"mode"}) or not worded(named):
        return f"{KEY} holds {rule!r}: name agent, kind or subkind, each a non-empty string"
    if "subkind" in named and "kind" not in named:
        return f"{KEY} holds {rule!r}: a subkind needs its kind"
    return None


def problem(rules: object, known: tuple[str, ...] = MODES) -> str | None:
    """Args:
        rules: the config's priority_rules.
        known: the modes a rule may name: modes() of the config, MODES
            without profiles.

    Returns:
        Why rules is no list of {agent?, kind?, subkind?, mode} rules with
        at least one matcher, each a non-empty string, a subkind only beside
        a kind, mode one of known and no two rules with the same matchers;
        None when it is one.
    """
    if not isinstance(rules, list):
        return f"{KEY} is no list of rules"
    seen = set()
    for rule in rules:
        found = rule_problem(rule, known)
        if found is not None:
            return found
        key = tuple(sorted(matchers(rule).items()))
        if key in seen:
            return f"{KEY} names {label(rule)} twice"
        seen.add(key)
    return None


def matches(rule: dict, entry: dict) -> bool:
    """Args:
        rule: a priority rule.
        entry: a queue entry; name is its agent, kind its base kind and
            subkind `<kind>/<sub>` or None.
    """
    named = matchers(rule)
    if "agent" in named and named["agent"] != entry.get("name"):
        return False
    if "kind" in named and named["kind"] != entry.get("kind"):
        return False
    return "subkind" not in named or entry.get("subkind") == f"{named['kind']}/{named['subkind']}"


def specificity(rule: dict) -> int:
    return len(matchers(rule))


def label(rule: dict) -> str:
    """Returns:
        The rule's matchers as `agent=<a> kind=<k>[/<s>]`, the parts it
        names in that order.
    """
    named = matchers(rule)
    kind = named.get("kind")
    if kind is not None and "subkind" in named:
        kind = f"{kind}/{named['subkind']}"
    return " ".join(part for part in (
        None if "agent" not in named else f"agent={named['agent']}", None if kind is None else f"kind={kind}",
    ) if part)


def resolve(entry: dict, rules: list[dict], own: str | None,
            strict: dict[str, tuple[int, ...] | int] | None = None) -> tuple[str, str | None]:
    """Args:
        entry: a queue entry.
        rules: the config's priority_rules.
        own: the job's own mode, from its override record, else None.
        strict: {mode: strictness} (strictness() of the config), STRICTNESS
            when None.

    Returns:
        (the mode, the deciding rule's label(), JOB for own, None when no
        rule matches): own first, else the most specific matching rule, the
        strictest among equally specific ones, else PLAIN.
    """
    if own is not None:
        return own, JOB
    found = [rule for rule in rules if matches(rule, entry)]
    if not found:
        return PLAIN
    ranks = STRICTNESS if strict is None else strict
    best = max(found, key=lambda rule: (specificity(rule), ranks[rule["mode"]]))
    return best["mode"], label(best)


def ported(legacy: list, rules: list) -> list[dict]:
    """Args:
        legacy: the agent names of LEGACY.
        rules: the rules of KEY.

    Returns:
        A rule per name of legacy no rule of rules matches alone, as
        migrated() adds it.
    """
    have = {tuple(sorted(matchers(rule).items())) for rule in rules if isinstance(rule, dict)}
    return [
        {"agent": name, "mode": FLEXIBLE if name in FLEXIBLE_AGENTS else ABSOLUTE}
        for name in dict.fromkeys(legacy) if isinstance(name, str) and name and (("agent", name),) not in have
    ]


def migrated(cfg: dict) -> dict:
    """Returns:
        cfg without LEGACY, each agent name it listed added to KEY as
        {agent, mode}: FLEXIBLE for FLEXIBLE_AGENTS, else ABSOLUTE, unless a
        rule of that agent alone exists; cfg itself without LEGACY.
    """
    if LEGACY not in cfg:
        return cfg
    legacy = cfg[LEGACY] if isinstance(cfg[LEGACY], list) else []
    rules = list(cfg.get(KEY) or [])
    return {**{k: v for k, v in cfg.items() if k != LEGACY}, KEY: [*rules, *ported(legacy, rules)]}


def upserted(rules: list[dict], rule: dict) -> list[dict]:
    """Returns:
        rules with rule in place of the one with the same matchers, else
        appended.
    """
    named = matchers(rule)
    kept = [r for r in rules if matchers(r) != named]
    at = next((index for index, r in enumerate(rules) if matchers(r) == named), len(kept))
    return [*kept[:at], rule, *kept[at:]]


def removed(rules: list[dict], named: dict[str, str]) -> tuple[list[dict], bool]:
    """Returns:
        (rules without the rule whose matchers are named, whether one was
        there).
    """
    kept = [r for r in rules if matchers(r) != named]
    return kept, len(kept) != len(rules)
