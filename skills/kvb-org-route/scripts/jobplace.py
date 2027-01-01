from __future__ import annotations

from itertools import takewhile

AUTO = "auto"
NOWHERE = "none"
PASSED = "passed"


def offers(place: dict) -> set[str]:
    """Args:
        place: a job place of the matrix: offers, what its machine can do,
            and smoke, the outcome of the smoke test per offer that has to be
            proven first.

    Returns:
        What the place offers now: an offer whose smoke test has not passed
        is left out.
    """
    smoke = place.get("smoke") or {}
    return {offer for offer in place["offers"] if offer not in smoke or smoke[offer] == PASSED}


def lacking(name: str, place: dict, needs: list[str]) -> str:
    """Returns:
        Why the place cannot run a job with these needs, naming the first one
        it lacks; "" when it offers them all.
    """
    missing = next((need for need in needs if need not in offers(place)), None)
    if missing is None:
        return ""
    return f"{name} has no passed smoke test for {missing}" if missing in place["offers"] else f"{name} offers no {missing}"


def checked(places: dict, wanted: str, needs: list[str]) -> None:
    """Args:
        places: the matrix's jobs.
        wanted: the class's effective job place.
        needs: what the job needs of its machine.

    Raises:
        LookupError: a need or a wanted place the matrix does not know.
    """
    known = sorted({offer for place in places.values() for offer in place["offers"]})
    if unknown := next((need for need in needs if need not in known), None):
        raise LookupError(f"unknown need {unknown!r}; known: {', '.join(known)}")
    if wanted not in (AUTO, *places):
        raise LookupError(f"unknown job place {wanted!r}; known: {', '.join((AUTO, *places))}")


def job_place(matrix: dict, wanted: str, needs: list[str]) -> tuple[str, str]:
    """Args:
        matrix: the routing matrix, whose jobs lists the job places in the
            order auto tries them.
        wanted: the class's effective job place, auto or one of jobs.
        needs: what the job needs of its machine.

    Returns:
        Where the job runs and why: the wanted place while it offers every
        need, else the first place that does; NOWHERE when none does.

    Raises:
        LookupError: as checked().
    """
    checked(matrix["jobs"], wanted, needs)
    asked = f"needs {', '.join(needs)}" if needs else "needs nothing special"
    refused = {name: lacking(name, place, needs) for name, place in matrix["jobs"].items()}
    if refused.get(wanted) == "":
        return wanted, f"set, {asked}"
    found = next((name for name, why in refused.items() if not why), NOWHERE)
    tried = [wanted] if wanted != AUTO else [*takewhile(lambda name: name != found, refused)]
    return found, "; ".join([asked, *(refused[name] for name in tried)])
