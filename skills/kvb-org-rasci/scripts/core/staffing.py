from __future__ import annotations

ORDER = "RASCI"


def letters_of(*parts: str) -> str:
    return "".join(letter for letter in ORDER if any(letter in part for part in parts))


def vacant(roles: dict[str, str]) -> str:
    """Returns:
        Those of R and A that nobody holds.
    """
    return "".join(letter for letter in "RA" if not any(letter in held for held in roles.values()))


def filled(roles: dict[str, str], agent: str) -> dict[str, str]:
    """Returns:
        The roles with the vacant() letters given to agent.
    """
    return {**roles, agent: letters_of(vacant(roles), *(held for name, held in roles.items() if name == agent))}


def moved(roles: dict[str, str], party: str, letters: str) -> dict[str, str]:
    """Returns:
        The roles with party holding letters, none when empty; an A is taken
        from whoever held it, as a task has one.
    """
    others = {name: held.replace("A", "") if "A" in letters else held for name, held in roles.items() if name != party}
    return {name: held for name, held in {**others, party: letters_of(letters)}.items() if held}
