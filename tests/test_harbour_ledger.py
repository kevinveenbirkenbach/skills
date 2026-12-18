from __future__ import annotations

import copy
import json
import re
import unittest

from hub_support import REPO_ROOT

RECORD = REPO_ROOT / "docs" / "harbour-art"
LEDGER = RECORD / "BUDGET.md"
JOBS = RECORD / "models-jobs.json"
PLAN = REPO_ROOT / "docs" / "requirements" / "407-galaxy-asset-plan.md"
SECTION = "## Galaxy asset plan (requirement 407)"
CLOSING_CARD = "afd3284d"
PICTURE_AND_3D = ("gpt_image_2_6", "hyper3d_rodin_v2_5_fast_image_to_3d", "3d_rigging")
PROBED_ROWS = range(2, 14)
CARD = re.compile(r"[0-9a-f]{8,16}")
JOB = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RESERVE_REASON = re.compile(r"\(reserve(?::|,) \S[^)]*\)")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
COLUMNS = ("date", "row", "batch", "items", "settings", "each", "credits", "total")


def section(text: str) -> list[str]:
    """Args:
        text: BUDGET.md.

    Returns:
        The non-empty lines of the 407 section, its heading excluded.
    """
    lines = text.splitlines()
    start = lines.index(SECTION) + 1
    end = next((index for index in range(start, len(lines)) if lines[index].startswith("## ")), len(lines))
    return [line for line in lines[start:end] if line.strip()]


def rows(lines: list[str]) -> list[dict]:
    """Returns:
        The section's batch lines as {date, row, batch, items, settings,
        each, credits, total}, numbers as floats, rows as the set of
        ledger rows each line pays for.
    """
    found = []
    for line in lines:
        if not DATE.match(line.strip("| ")):
            continue
        cells = dict(zip(COLUMNS, (cell.strip() for cell in line.strip().strip("|").split("|")), strict=True))
        found.append({**cells, "row": covered(cells["row"]), **{key: float(cells[key]) for key in ("items", "each", "credits", "total")}})
    return found


def covered(text: str) -> set[int]:
    """Args:
        text: a row cell such as "3-8, 11-13" or "9, 10".

    Returns:
        Every ledger row it names.
    """
    found: set[int] = set()
    for part in text.split(","):
        low, _, high = part.strip().partition("-")
        found.update(range(int(low), int(high or low) + 1))
    return found


def plan_number(pattern: str) -> float:
    return float(re.search(pattern, PLAN.read_text(encoding="utf-8")).group(1))


def cap() -> float:
    return plan_number(r"\| Cap \| [^|]+\| [^|]+\| [^|]+\| (\d+) \|")


def floor() -> float:
    return plan_number(r"balance read after the last batch is at or above (\d+) credits")


def arithmetic(found: list[dict]) -> list[str]:
    """Returns:
        The batch lines whose credits are not items times each, or whose
        running total is not the line before's plus its credits.
    """
    problems, before = [], 0.0
    for one in found:
        if abs(one["items"] * one["each"] - one["credits"]) > 1e-9 or abs(one["total"] - before - one["credits"]) > 1e-9:
            problems.append(one["batch"])
        before = one["total"]
    return problems


def video(found: list[dict]) -> list[str]:
    """Returns:
        The batch lines whose model is not a picture or 3D model of the
        plan, or that name a video anywhere.
    """
    return [one["batch"] for one in found if one["settings"].split(",")[0] not in PICTURE_AND_3D or "video" in " ".join(str(value) for value in one.values()).lower()]


def unreasoned(found: list[dict]) -> list[str]:
    """Returns:
        The batch lines that draw on the reserve without naming why.
    """
    return [one["batch"] for one in found if "reserve" in one["batch"].lower() and not RESERVE_REASON.search(one["batch"])]


def unprobed(found: list[dict]) -> list[int]:
    """Returns:
        The rows of PROBED_ROWS without a probe line, or with another batch
        before or dated earlier than their first probe line.
    """
    problems = []
    for row in PROBED_ROWS:
        lines = [(index, one) for index, one in enumerate(found) if row in one["row"]]
        probes = [(index, one) for index, one in lines if one["batch"].startswith("Probe")]
        if not probes or lines[0][0] != probes[0][0] or any(one["date"] < probes[0][1]["date"] for _, one in lines):
            problems.append(row)
    return problems


def balance(lines: list[str]) -> float | None:
    match = re.fullmatch(r"Account balance read after the last batch: ([\d.]+) credits\..*", lines[-1])
    return float(match.group(1)) if match else None


def restored(lines: list[str]) -> str | None:
    match = re.match(r"Higgsfield connection restored (\d{4}-\d{2}-\d{2})", lines[0])
    return match.group(1) if match else None


def ledger() -> list[str]:
    return section(LEDGER.read_text(encoding="utf-8"))


def jobs() -> dict:
    return json.loads(JOBS.read_text(encoding="utf-8"))


def cardless(data: dict) -> list[str]:
    """Returns:
        The batches of the job file without a review card id and its answer.
    """
    return [batch["name"] for batch in data["batches"] if not (isinstance(batch.get("review_card"), str) and CARD.fullmatch(batch["review_card"]) and batch.get("review_answer"))]


def bad_items(data: dict) -> list[str]:
    """Returns:
        The items without a job id or file, and the rejected takes without
        a reason or still feeding a model.
    """
    problems = []
    for batch in data["batches"]:
        for key, item in batch["items"].items():
            notes = item.get("notes", "")
            rejected = notes.startswith("REJECTED")
            if not JOB.fullmatch(item.get("job", "")) or not item.get("file") or (rejected and (not notes.removeprefix("REJECTED:").strip() or "model" in item)):
                problems.append(key)
    return problems


class TestLedger(unittest.TestCase):
    def test_the_rows_sum_to_the_running_total_and_it_stays_inside_the_plans_cap(self):
        found = rows(ledger())
        self.assertTrue(found)
        self.assertEqual(arithmetic(found), [])
        self.assertLessEqual(found[-1]["total"], cap())

    def test_negative_control_a_changed_credits_cell_breaks_the_sum(self):
        found = rows(ledger())
        found[3]["credits"] += 1
        self.assertEqual(arithmetic(found), [found[3]["batch"]])

    def test_every_batch_names_its_items_settings_and_credits_and_the_section_ends_with_a_balance_read(self):
        found = rows(ledger())
        self.assertTrue(all(one["batch"] and one["settings"] and one["items"] > 0 and one["each"] > 0 for one in found))
        self.assertIsNotNone(balance(ledger()))

    def test_the_balance_after_the_last_batch_stays_at_or_above_the_plans_floor(self):
        self.assertGreaterEqual(balance(ledger()), floor())

    def test_no_batch_names_a_video_model(self):
        self.assertEqual(video(rows(ledger())), [])

    def test_negative_control_a_video_model_or_job_is_found(self):
        found = rows(ledger())
        found[0]["settings"] = "kling_video_v3, 5 s"
        found[1]["batch"] = "Turntable video of the probes"
        self.assertEqual(video(found), [found[0]["batch"], found[1]["batch"]])

    def test_every_draw_on_the_reserve_names_its_reason(self):
        found = rows(ledger())
        self.assertTrue(any("reserve" in one["batch"] for one in found))
        self.assertEqual(unreasoned(found), [])

    def test_negative_control_a_reserve_line_without_a_reason_fails(self):
        found = rows(ledger())
        found[0]["batch"] = "Picture retake (reserve)"
        self.assertEqual(unreasoned(found), ["Picture retake (reserve)"])

    def test_each_of_the_rows_2_to_13_has_a_probe_line_before_its_other_batches(self):
        self.assertEqual(unprobed(rows(ledger())), [])

    def test_negative_control_a_batch_before_its_rows_probe_is_found(self):
        found = rows(ledger())
        moved = next(index for index, one in enumerate(found) if one["batch"].startswith("Buildings from the angle sets"))
        found.insert(0, found.pop(moved))
        self.assertEqual(unprobed(found), [2])

    def test_the_first_batch_is_dated_after_the_higgsfield_connection_was_restored(self):
        lines = ledger()
        self.assertIsNotNone(restored(lines))
        self.assertGreaterEqual(rows(lines)[0]["date"], restored(lines))


class TestJobFile(unittest.TestCase):
    def test_every_batch_carries_its_review_card_and_answer_or_the_closing_card(self):
        data = jobs()
        self.assertEqual(cardless(data), [])
        self.assertTrue(any(batch["review_card"] == CLOSING_CARD for batch in data["batches"]))

    def test_negative_control_a_batch_without_a_card_or_answer_is_found(self):
        data = copy.deepcopy(jobs())
        data["batches"][0]["review_card"] = None
        data["batches"][1]["review_answer"] = ""
        self.assertEqual(cardless(data), [data["batches"][0]["name"], data["batches"][1]["name"]])

    def test_the_job_files_credits_add_up_to_the_ledgers_running_total(self):
        self.assertEqual(sum(batch["credits"] for batch in jobs()["batches"]), rows(ledger())[-1]["total"])

    def test_every_item_has_its_job_and_file_and_every_rejected_take_its_reason(self):
        data = jobs()
        self.assertTrue(any(item.get("notes", "").startswith("REJECTED") for batch in data["batches"] for item in batch["items"].values()))
        self.assertEqual(bad_items(data), [])

    def test_negative_control_a_rejected_take_without_reason_or_feeding_a_model_is_found(self):
        data = copy.deepcopy(jobs())
        rejected = [(batch, key) for batch in data["batches"] for key, item in batch["items"].items() if item.get("notes", "").startswith("REJECTED")]
        rejected[0][0]["items"][rejected[0][1]]["notes"] = "REJECTED:"
        rejected[1][0]["items"][rejected[1][1]]["model"] = "interior-signal-mast"
        self.assertEqual(bad_items(data), [rejected[0][1], rejected[1][1]])


if __name__ == "__main__":
    unittest.main()
