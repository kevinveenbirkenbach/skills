"""How a cloud agent, its branch and its task text may look, on the laptop and in the cloud."""

from __future__ import annotations

BRIEF_BYTES = 6144
OWN_TOPIC = r"[a-z0-9][a-z0-9-]{0,60}"
PREFIXES = ("feature", "fix", "chore", "documentation", "agent")
OF_ROBOTS = r"(?!chore/(?:lifecycle-wave-|i18n-autotranslate))"
OWN_BRANCH = rf"{OF_ROBOTS}(?:{'|'.join(PREFIXES)})(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*(?<!\.lock))+"
