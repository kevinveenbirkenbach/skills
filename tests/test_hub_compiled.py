from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import HUB
from kvb_orchestrator.hub import environment


class TestCompiledTemplates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.templates = Path(folder.name)
        self.page = self.templates / "page.j2"
        self.page.write_text("first {{ word }}", encoding="utf-8")

    def render(self, env) -> str:
        return env.get_template("page.j2").render(word="text")

    def test_a_second_hub_renders_the_first_hubs_compiled_code_without_compiling_again(self):
        self.assertEqual(self.render(environment(self.templates)), "first text")
        second = environment(self.templates)
        with mock.patch.object(second, "compile", side_effect=AssertionError("compiled twice")):
            self.assertEqual(self.render(second), "first text")

    def test_the_hub_environment_lists_the_templates_of_the_hub_folder(self):
        self.assertIn("app.js.j2", environment(HUB / "templates").list_templates())

    def test_an_edited_template_compiles_again_and_renders_its_new_text(self):
        self.assertEqual(self.render(environment(self.templates)), "first text")
        self.page.write_text("second {{ word }}", encoding="utf-8")
        edited = environment(self.templates)
        with mock.patch.object(edited, "compile", wraps=edited.compile) as compiled:
            self.assertEqual(self.render(edited), "second text")
        self.assertEqual(compiled.call_count, 1)


if __name__ == "__main__":
    unittest.main()
