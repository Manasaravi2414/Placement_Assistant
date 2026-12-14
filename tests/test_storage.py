import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from placement_assistant import storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "assistant.sqlite3"
        self.database_patch = patch.object(storage, "DATABASE_PATH", self.database_path)
        self.database_patch.start()
        storage.initialize_database()

    def tearDown(self):
        self.database_patch.stop()
        self.temp_dir.cleanup()

    def test_daily_log_round_trip_keeps_habit_checks_and_fields(self):
        saved = storage.save_daily_log(
            "2026-12-14",
            {
                "placement_task": "Attempt a fresh graph problem",
                "habit_checks": {"Book reading": True, "Phone scrolling": False},
                "problems_solved": "1 medium, graph",
            },
        )

        self.assertEqual(saved["placement_task"], "Attempt a fresh graph problem")
        self.assertEqual(
            saved["habit_checks"],
            {"Book reading": True, "Phone scrolling": False},
        )
        self.assertEqual(saved["problems_solved"], "1 medium, graph")

    def test_problem_record_requires_explicit_platform_and_stores_each_approach(self):
        record = storage.add_problem({
            "platform": "LeetCode",
            "title": "Two Sum",
            "url": "https://leetcode.com/problems/two-sum/",
            "pattern": "hashing",
            "brute_notes": "Check every pair",
            "brute_time": "O(n^2)",
            "brute_space": "O(1)",
            "better_notes": "Sort then scan",
            "better_time": "O(n log n)",
            "better_space": "O(1)",
            "optimal_notes": "Store complements in a map",
            "optimal_time": "O(n)",
            "optimal_space": "O(n)",
        })

        self.assertEqual(record["optimal_notes"], "Store complements in a map")
        self.assertEqual(record["optimal_time"], "O(n)")
        self.assertEqual(storage.list_problems()[0]["url"], record["url"])

    def test_coding_snapshot_round_trip_keeps_unsupplied_values_empty(self):
        snapshot = storage.add_coding_snapshot({
            "date": "2026-12-14",
            "leetcode_total": 414,
            "leetcode_easy": 283,
            "leetcode_medium": 125,
            "leetcode_hard": 6,
            "leetcode_rating": 1642,
            "codeforces_rating": None,
            "codeforces_max_rating": None,
            "codeforces_contests": None,
        })

        self.assertEqual(storage.latest_coding_snapshot()["leetcode_total"], 414)
        self.assertIsNone(snapshot["codeforces_rating"])


if __name__ == "__main__":
    unittest.main()
