"""Run by medusa's own interpreter.

Returns:
    The folder of the medusa package it imports, one line per place, nothing without one.
"""

import importlib.util

spec = importlib.util.find_spec("medusa")
print(*(spec.submodule_search_locations or []) if spec else [], sep="\n")
