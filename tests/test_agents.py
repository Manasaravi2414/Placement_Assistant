import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from placement_assistant import agents, storage


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_patch = patch.object(
            storage, "DATABASE_PATH", Path(self.temp_dir.name) / "agents.sqlite3"
        )
        self.database_patch.start()
        storage.initialize_database()

    def tearDown(self):
        self.database_patch.stop()
        self.temp_dir.cleanup()

    def test_planner_uses_pending_task_and_nearest_known_deadline_offline(self):
        storage.add_task("Finish graph review", "P0")
        with patch(
            "placement_assistant.agents.workspace.read_baseline",
            return_value={
                "habits": ["Reading"],
                "deadlines": [
                    {"Deadline / exam": "Later exam", "Date": "Jan 10, 2027"},
                    {"Deadline / exam": "CIE", "Date": "Dec 28, 2026"},
                ],
            },
        ):
            result = agents.PlanningAgent().run({"date": "2026-12-14"})

        self.assertEqual(result["placement_task"], "Finish graph review")
        self.assertIn("2026-12-28", result["academic_task"])
        self.assertIn("no external calls", result["market_research"])

    def test_planner_carries_forward_yesterdays_focus_before_open_queue(self):
        storage.add_task("Normal queue task", "P1")
        storage.save_daily_log(
            "2026-12-13",
            {"tomorrow_focus": "Continue yesterday's unresolved graph practice", "habit_checks": {}},
        )
        with patch(
            "placement_assistant.agents.workspace.read_baseline",
            return_value={"habits": [], "deadlines": []},
        ):
            result = agents.PlanningAgent().run({"date": "2026-12-14"})

        self.assertEqual(
            result["placement_task"],
            "Continue yesterday's unresolved graph practice",
        )

    def test_wrap_up_does_not_mark_tasks_done_from_free_text(self):
        task = storage.add_task("Practice graphs", "P0")
        storage.save_daily_log(
            "2026-12-14",
            {"completed_tasks": "I completed a different item.", "habit_checks": {}},
        )
        with patch(
            "placement_assistant.agents.workspace.read_baseline",
            return_value={"habits": []},
        ):
            result = agents.WrapUpAgent().run({"date": "2026-12-14"})

        self.assertEqual(result["unresolved_tasks"], ["Practice graphs"])
        self.assertEqual(storage.list_tasks()[0]["status"], task["status"])

    def test_progress_sync_requires_exact_task_title_match(self):
        task = storage.add_task("Practice graphs", "P0")
        storage.save_daily_log(
            "2026-12-14",
            {"completed_tasks": "Practice graphs extra context", "habit_checks": {}},
        )
        partial = agents.ProgressSyncAgent().run({"date": "2026-12-14"})
        self.assertEqual(partial["completed_tasks"], [])
        self.assertEqual(storage.list_tasks()[0]["status"], task["status"])

        storage.save_daily_log(
            "2026-12-15",
            {"completed_tasks": "Practice graphs", "habit_checks": {}},
        )
        exact = agents.ProgressSyncAgent().run({"date": "2026-12-15"})
        self.assertEqual(exact["completed_tasks"], ["Practice graphs"])
        self.assertEqual(storage.list_tasks()[0]["status"], "done")


if __name__ == "__main__":
    unittest.main()
