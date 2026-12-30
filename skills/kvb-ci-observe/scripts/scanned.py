FIELDS = ".[] | {number, rule: .rule.id, tags: .rule.tags, severity: .rule.security_severity_level, path: .most_recent_instance.location.path, line: .most_recent_instance.location.start_line, category: .most_recent_instance.category}"
QUALITY = "quality/"
STYLE = (
    "architecture.", "clean.", "convention.", "spot.", "test.",
    "coding.all-imported-name", "coding.env-value-whitespace", "coding.implicit-namespace", "coding.import-both-forms", "coding.import-order",
    "coding.mixed-tuple-return", "coding.unused-import", "coding.unused-local",
)
WAIVER = "clean.refused-waiver"


def styled(rule: str) -> bool:
    """Returns:
        Whether a rule of the Quality tool, whose alerts carry no tag, only
        judges how code is written: one of a family or a name in STYLE. The
        other rules of coding. run linters that also find holes, such as a
        script injection in a workflow, and WAIVER may hide one.
    """
    return rule.startswith(STYLE) and rule != WAIVER


def label(item: dict) -> str:
    """Args:
        item: a row of FIELDS.

    Returns:
        The label of a code scanning alert, its rule behind "style" when it is
        styled() and its category starts with QUALITY, under which only the
        Quality tool uploads, or its tool tagged it maintainability, behind
        "security" when that one is marked as security all the same, behind
        "scan" when another tool's rule only has such a name, else behind
        "codeql".
    """
    rule, tags = str(item["rule"]), item["tags"] if isinstance(item.get("tags"), list) else []
    named = styled(rule) and str(item.get("category")).startswith(QUALITY)
    if not named and "maintainability" not in tags:
        return f"{'scan' if styled(rule) else 'codeql'} {rule}"
    marked = item.get("severity") is not None or "security" in tags
    return f"{'security' if marked else 'style'} {rule}"


def quiet(said: str) -> bool:
    """Args:
        said: a label track.py printed or keeps.

    Returns:
        Whether it names a rule on style, also a styled() one kept behind
        "codeql" from before label() told them apart.
    """
    kind, _, rule = said.partition(" ")
    return kind == "style" or kind == "codeql" and styled(rule)


def raised(before: str, now: str) -> bool:
    """Args:
        before: the label kept of an alert.
        now: the one it has in this answer.

    Returns:
        Whether it named a rule on style and does not anymore.
    """
    return quiet(before) and not quiet(now)
