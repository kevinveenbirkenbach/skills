"""Lifts single declarations out of a page template, so a probe can run them alone."""

from __future__ import annotations

import re


def extracted(source: str, names: tuple[str, ...]) -> str:
    """Args:
        source: a page-*.js template.
        names: its top-level constants and functions to lift out.

    Returns:
        Their source, each const turned into a var so the probe sees it and can put a stub in its place.
    """
    parts = []
    for name in names:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:(?:async )?function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)
