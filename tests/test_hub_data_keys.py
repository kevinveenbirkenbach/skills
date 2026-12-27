from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import closing
from unittest import mock

from hub_case import HubCase
from hub_support import OPTIONS, RASCI
from kvb_orchestrator.optionscores import METRICS
from review_support import store_module
from test_aware import SCRIPTS
from test_hub_data_view import ANSWERS, PAGE_HARNESS, probe
from test_hub_gates import gates
from test_hub_match_focus import KEYBOARD, esc_probed
from test_security import SECURITY

AUDIT = "audit/audit"
DECLARED = PAGE_HARNESS + "console.log(JSON.stringify(context.declared));"
KEYS_PROBE = PAGE_HARNESS + "console.log(JSON.stringify({keys: answers.cases.map(([table, columns]) => context.keyColumns(table, columns))}));"
DRAWER_PROBE = PAGE_HARNESS + r"""(async () => {
  const screen = context.dataScreen();
  await tick();
  const drawer = vm.runInContext("({open: dataDrawerOpen, close: closeDataDrawer})", context);
  const find = (key) => screen.every().filter((node) => key in node.attrs);
  const aside = screen.every().find((node) => node.attrs.class === "data-drawer");
  const head = (column) => find("data-column").find((node) => node.tag === "th" && node.attrs["data-column"] === column);
  const state = () => ({open: drawer.open(), hidden: aside.hidden, rows: find("data-row").map((row) => [row.attrs["data-key"], row.attrs["aria-expanded"]]), note: head("note").attrs.class, asked: asked.length});
  aside.isConnected = true;
  head("note").children[0].fire("click");
  const shut = state();
  find("data-row")[1].fire("click");
  const opened = state();
  aside.isConnected = false;
  const away = drawer.open();
  aside.isConnected = true;
  drawer.close();
  console.log(JSON.stringify({shut, opened, away, closed: state()}));
})().catch((error) => console.log(JSON.stringify({crash: String(error.stack)})));"""


def aware_store():
    spec = importlib.util.spec_from_file_location("aware_store_for_data_keys", SCRIPTS / "aware_store.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def misfits(declared: dict[str, list[str]], tables: dict[str, list[str]], keys: int) -> dict[str, list[str]]:
    """Args:
        declared: per <store>/<table> the key columns the page declares.
        tables: per <store>/<table> the columns /api/data answers.
        keys: how many key columns a table declares.

    Returns:
        Per table what breaks the declaration: an entry that names other than
        keys distinct columns or a column its table lacks, and a table of at
        least keys columns without an entry, which maps to [].
    """
    wrong = {table: names for table, names in declared.items() if len(names) != keys or len(set(names)) != keys or not set(names) <= set(tables.get(table, []))}
    return {**wrong, **{table: [] for table, columns in tables.items() if len(columns) >= keys and table not in declared}}


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDeclaredKeyColumns(HubCase):
    @classmethod
    def setUpClass(cls):
        cls.declared = probe({}, "", DECLARED)

    def built(self) -> dict[str, list[str]]:
        """Returns:
            Per <store>/<table> the columns /api/data answers once every hub
            store holds a row written by the product code that writes it.
        """
        hub = self.httpd.hub
        files = {name: file for name, (file, _) in hub.stores().items()}
        with closing(gates.opened(files["gates"], True, self.kept)):
            pass
        with store_module().opened(files["review"]):
            pass
        with mock.patch.dict(os.environ, {"AWARE_DB": str(files["aware"])}):
            aware_store().connect().close()
        hub.record_harnesses(json.dumps({"installed": list(hub.settings.get()["review"]["harnesses"])}).encode())
        label = OPTIONS[0]["label"]
        asked = self.tool("decision_request", {"question": "Which columns stay wide?", "options": OPTIONS, "agent": "Skills", "recommended": label, "scores": {label: {METRICS[0]: {"value": 90, "reason": "fixture"}}}})
        self.assertFalse(asked["isError"], asked)
        env = {**os.environ, "AGENTS_COUNCIL_ROOT": str(self.council), "XDG_STATE_HOME": str(self.council.parent), "HOME": str(self.council.parent)}
        subprocess.run([sys.executable, str(RASCI), "set", "t1", "--status", "queued"], env=env, capture_output=True, text=True, timeout=60, check=True)
        repo = self.council.parent / "repo"
        repo.mkdir()
        self.git(repo, "init", "-q")
        accepted = ["accept", "--repo", str(repo), "--rule", "B101", "--path", "app.py", "--sha1", "0" * 40, "--reason", "fixture"]
        subprocess.run([sys.executable, str(SECURITY), *accepted], env=env, capture_output=True, text=True, timeout=60, check=True)
        tables = {}
        for name in files:
            status, _, body = self.get(f"/api/data?db={name}")
            self.assertEqual(status, 200, body)
            tables.update({f"{name}/{table}": page["columns"] for table, page in json.loads(body)["tables"].items()})
        return tables

    def test_every_table_declares_three_key_columns_it_holds(self):
        tables = self.built()
        self.assertEqual({table.split("/")[0] for table in tables}, set(self.httpd.hub.stores()))
        self.assertEqual(misfits(self.declared["tables"], tables, self.declared["keys"]), {})

    def test_negative_control_a_table_with_four_key_columns_or_none_fails_the_check(self):
        tables = self.built()
        declared = self.declared["tables"]
        four = [*declared[AUDIT], next(column for column in tables[AUDIT] if column not in declared[AUDIT])]
        self.assertEqual(misfits({**declared, AUDIT: four}, tables, self.declared["keys"]), {AUDIT: four})
        undeclared = {table: names for table, names in declared.items() if table != AUDIT}
        self.assertEqual(misfits(undeclared, tables, self.declared["keys"]), {AUDIT: []})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestKeyColumnFallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        found = probe({}, "", DECLARED)
        cls.declared = found["tables"][AUDIT]
        cls.front = [f"extra{index}" for index in range(found["keys"])]

    def keys(self, *cases: tuple[str, list[str]]) -> list[list[str]]:
        return probe({"cases": cases}, "", KEYS_PROBE)["keys"]

    def test_a_declared_column_the_table_lacks_gives_its_place_to_the_front_column_in_table_order(self):
        lacking = [*self.front, *self.declared[1:]]
        self.assertEqual(self.keys((AUDIT, lacking)), [[self.front[0], *self.declared[1:]]])

    def test_negative_control_the_whole_table_shows_its_declared_columns_and_a_table_without_entry_its_front(self):
        whole = [*self.front, *self.declared]
        self.assertEqual(self.keys((AUDIT, whole), ("nowhere/none", whole)), [self.declared, whole[: len(self.front)]])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestEscReachesTheDrawer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = KEYBOARD.read_text(encoding="utf-8")
        cls.data = esc_probed(cls.source)

    def test_esc_from_the_page_body_closes_the_open_data_drawer_alone(self):
        self.assertEqual(self.data["drawer"], ["close drawer"])

    def test_negative_control_a_menu_above_the_drawer_closes_first_and_without_the_drawer_layer_esc_quits_focus_mode(self):
        self.assertEqual(self.data["drawerUnderMenu"], ["close menus"])
        mutated = self.source.replace("} else if (dataDrawerOpen()) {", "} else if (false) {", 1)
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(esc_probed(mutated)["drawer"], ["quit focus"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDrawerClose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe(ANSWERS, "", DRAWER_PROBE)

    def test_closing_the_open_drawer_keeps_the_rows_widened_column_and_page(self):
        opened, closed = self.data["opened"], self.data["closed"]
        self.assertEqual((opened["open"], opened["hidden"]), (True, False))
        self.assertEqual([expanded for _, expanded in opened["rows"]], ["false", "true", "false"])
        self.assertEqual((closed["open"], closed["hidden"]), (False, True))
        self.assertEqual(closed["rows"], [[key, "false"] for key, _ in opened["rows"]])
        self.assertEqual((opened["note"], closed["note"]), ("data-wide", "data-wide"))
        self.assertEqual(closed["asked"], opened["asked"])

    def test_negative_control_no_open_row_or_a_drawer_off_the_page_leaves_esc_to_the_other_layers(self):
        self.assertEqual((self.data["shut"]["open"], self.data["shut"]["hidden"]), (False, True))
        self.assertFalse(self.data["away"])


if __name__ == "__main__":
    unittest.main()
