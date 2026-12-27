from __future__ import annotations

import unittest

import jinja2
from hub_support import HUB
from kvb_orchestrator.hub import environment


class TestTemplatesParse(unittest.TestCase):
    def test_every_template_parses_as_jinja(self):
        env = environment(HUB / "templates")
        broken = []
        for name in env.list_templates():
            try:
                env.parse(env.loader.get_source(env, name)[0])
            except jinja2.TemplateSyntaxError as error:
                broken.append(f"{name}:{error.lineno}: {error.message}")
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
