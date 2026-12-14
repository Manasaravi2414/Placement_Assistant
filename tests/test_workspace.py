import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from placement_assistant import workspace


class WorkspaceTests(unittest.TestCase):
    def test_baseline_reads_existing_metrics_projects_habits_and_deadlines(self):
        baseline = workspace.read_baseline()

        self.assertEqual(baseline["profile"]["Name"], "Bommagani Manasa")
        self.assertEqual(baseline["leetcode"]["Total solved"], "414")
        self.assertEqual(baseline["codeforces"]["Contests played"], "7")
        self.assertEqual(len(baseline["habits"]), 3)
        self.assertGreaterEqual(len(baseline["projects"]), 5)
        self.assertTrue(baseline["deadlines"])
        self.assertNotIn("[coding_profiles.md]", baseline["preparation_focus"])

    def test_daily_note_uses_template_and_does_not_overwrite_handwritten_notes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            note_dir = Path(temp_dir)
            template = workspace._read(workspace.TEMPLATE_FILE)
            with patch.object(workspace, "DAILY_DIR", note_dir):
                saved = workspace.write_daily_note(
                    "2026-12-14",
                    {
                        "placement_task": "Timed graph practice",
                        "academic_task": "Review CIE topics",
                        "microstudy": "25 minutes: BFS",
                        "habit_checks": {"Book reading": True},
                    },
                    ["Book reading"],
                )
                note_path = note_dir / "2026-12-14.md"
                generated = note_path.read_text(encoding="utf-8")
                self.assertTrue(saved)
                self.assertIn("Timed graph practice", generated)
                self.assertIn("| Book reading | x | |", generated)
                self.assertEqual(workspace._read(workspace.TEMPLATE_FILE), template)

                note_path.write_text("# Hand-written note\nDo not replace.", encoding="utf-8")
                saved = workspace.write_daily_note(
                    "2026-12-14", {"placement_task": "Changed"}, ["Book reading"]
                )
                self.assertFalse(saved)
                self.assertEqual(
                    note_path.read_text(encoding="utf-8"),
                    "# Hand-written note\nDo not replace.",
                )

    def test_date_validation_rejects_noncanonical_dates(self):
        self.assertTrue(workspace.valid_iso_date("2026-12-14"))
        self.assertFalse(workspace.valid_iso_date("14-12-2026"))
        self.assertFalse(workspace.valid_iso_date("2026-02-30"))

    def test_master_parser_does_not_import_done_section_as_open_tasks(self):
        markdown = """# Tasks

## P0: Placement-Critical

| Task | Status | Due date | Source / notes |
|---|---|---|---|
| Practice trees | pending | 2026-12-20 | |

## Done (Recent)

| Completed date | Task | Outcome / notes |
|---|---|---|
| 2026-12-10 | Old task | done |
"""
        with patch.object(workspace, "_read", return_value=markdown):
            tasks = workspace._master_tasks()

        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "Practice trees")

    def test_new_coding_snapshot_is_read_as_the_latest_markdown_row(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            coding_file = Path(temp_dir) / "coding.md"
            coding_file.write_text(
                """# Coding Profiles

## LeetCode

| Date | Total solved | Easy | Medium | Hard | Contest rating |
|---|---:|---:|---:|---:|---:|
| 2026-12-01 | 400 | 275 | 120 | 5 | 1600 |

## Codeforces

| Date | Current rating | Max rating | Contests played |
|---|---:|---:|---:|
| 2026-12-01 | 980 | 1000 | 6 |

## Activity Log

| Date | What changed | Verified source / notes |
|---|---|---|
""",
                encoding="utf-8",
            )
            with patch.object(workspace, "CODING_FILE", coding_file):
                workspace.append_coding_snapshot({
                    "date": "2026-12-14",
                    "leetcode_total": 414,
                    "leetcode_easy": 283,
                    "leetcode_medium": 125,
                    "leetcode_hard": 6,
                    "leetcode_rating": 1642,
                    "codeforces_rating": 994,
                    "codeforces_max_rating": 1000,
                    "codeforces_contests": 7,
                })
                with patch.object(workspace, "PROFILE_FILE", Path(temp_dir) / "profile.md"):
                    (Path(temp_dir) / "profile.md").write_text(
                        "| Field | Baseline |\n|---|---|\n| Name | Test |\n",
                        encoding="utf-8",
                    )
                    baseline = workspace.read_baseline()

        self.assertEqual(baseline["leetcode"]["Total solved"], "414")
        self.assertEqual(baseline["codeforces"]["Current rating"], "994")


if __name__ == "__main__":
    unittest.main()
