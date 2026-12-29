from __future__ import annotations

import sys
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from kvb_orchestrator.hub import Hub


def shared_names(whole: type) -> dict[str, list[str]]:
    """Returns:
        Each name more than one part of whole defines, with those parts; the
        first hides the others without a word.
    """
    owners = defaultdict(list)
    for part in whole.__mro__[1:-1]:
        for name in vars(part):
            if not name.startswith("__") and name != "_abc_impl":
                owners[name].append(part.__name__)
    return {name: parts for name, parts in owners.items() if len(parts) > 1}


class TestHubParts(unittest.TestCase):
    def test_no_part_of_the_hub_hides_a_method_of_another(self):
        self.assertEqual(shared_names(Hub), {})

    def test_a_hidden_method_is_named_with_both_parts(self):
        one, two = type("One", (), {"go": None}), type("Two", (), {"go": None, "stay": None})
        self.assertEqual(shared_names(type("Whole", (one, two), {})), {"go": ["One", "Two"]})


if __name__ == "__main__":
    unittest.main()
