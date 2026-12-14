import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from placement_assistant import auth, server, storage, workspace


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.db_patch = patch.object(storage, "DATABASE_PATH", root / "assistant.sqlite3")
        self.master_patch = patch.object(workspace, "MASTER_FILE", root / "master.md")
        self.coding_patch = patch.object(workspace, "CODING_FILE", root / "coding.md")
        self.profile_patch = patch.object(workspace, "PROFILE_FILE", root / "profile.md")
        self.iterations_patch = patch.object(auth, "PASSWORD_ITERATIONS", 100_000)
        self.db_patch.start()
        self.master_patch.start()
        self.coding_patch.start()
        self.profile_patch.start()
        self.iterations_patch.start()
        workspace.MASTER_FILE.write_text(
            """# Master To-Do

## P0: Placement-Critical

| Task | Status | Due date | Source / notes |
|---|---|---|---|

## P1: Academic

| Task | Status | Due date | Source / notes |
|---|---|---|---|

## P2: Project Upgrades

| Task | Status | Due date | Project / gap reference |
|---|---|---|---|

## P3: Backlog / Later

| Task | Status | Due date | Source / notes |
|---|---|---|---|
""",
            encoding="utf-8",
        )
        workspace.CODING_FILE.write_text(
            """# Coding Profiles

## LeetCode

| Date | Total solved | Easy | Medium | Hard | Contest rating |
|---|---:|---:|---:|---:|---:|

## Codeforces

| Date | Current rating | Max rating | Contests played |
|---|---:|---:|---:|

## Activity Log

| Date | What changed | Verified source / notes |
|---|---|---|
""",
            encoding="utf-8",
        )
        workspace.PROFILE_FILE.write_text(
            """# Profile

| Field | Baseline |
|---|---|
| Name | Test User |

### Daily Habits

| Habit | Daily target |
|---|---|
| Read | 10 minutes |

### Upcoming Academic Deadlines

| Deadline / exam | Date | Notes |
|---|---|---|
""",
            encoding="utf-8",
        )
        storage.initialize_database()
        storage.seed_habits(workspace.read_baseline()["habits"])
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.AssistantHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.session_cookie = ""
        self._post("/api/auth/setup", {
            "username": "Test User",
            "password": "a secure local password",
            "confirm_password": "a secure local password",
        })

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.master_patch.stop()
        self.coding_patch.stop()
        self.profile_patch.stop()
        self.iterations_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_task_create_and_status_update_sync_to_markdown(self):
        task = self._post("/api/tasks", {
            "title": "Revise graph traversal",
            "priority": "P0",
            "due_date": "2026-12-20",
            "notes": "Timed practice",
        })
        self.assertEqual(task["task"]["status"], "pending")
        self.assertIn("Revise graph traversal", workspace.MASTER_FILE.read_text(encoding="utf-8"))

        updated = self._post(f"/api/tasks/{task['task']['id']}", {"status": "done"})
        self.assertEqual(updated["task"]["status"], "done")
        self.assertIn(
            "| Revise graph traversal | done |",
            workspace.MASTER_FILE.read_text(encoding="utf-8"),
        )

    def test_problem_url_must_match_supported_platform(self):
        with self.assertRaises(HTTPError) as error:
            self._post("/api/problems", {
                "platform": "LeetCode",
                "title": "Example",
                "url": "https://example.com/problem",
                "optimal_notes": "Hash map",
            })
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_coding_snapshot_updates_database_and_markdown(self):
        result = self._post("/api/coding-snapshots", {
            "date": "2026-12-14",
            "leetcode_total": "414",
            "leetcode_easy": "283",
            "leetcode_medium": "125",
            "leetcode_hard": "6",
            "leetcode_rating": "1642",
        })

        self.assertEqual(result["snapshot"]["leetcode_total"], 414)
        coding = workspace.CODING_FILE.read_text(encoding="utf-8")
        self.assertIn("| 2026-12-14 | 414 | 283 | 125 | 6 | 1642 |", coding)
        self.assertIsNone(result["snapshot"]["codeforces_rating"])

    def test_authentication_requires_login_and_invalidates_session_on_logout(self):
        request = Request(self.base_url + "/api/tasks")
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 401)
        error.exception.close()

        self._post("/api/auth/logout", {})
        session = self._get("/api/session")
        self.assertFalse(session["authenticated"])
        self.assertTrue(storage.has_auth_user())

        result = self._post("/api/auth/login", {
            "username": "Test User",
            "password": "a secure local password",
        })
        self.assertTrue(result["authenticated"])
        self.assertEqual(self._get("/api/session")["username"], "Test User")
        user = storage.get_auth_user()
        self.assertNotEqual(user["password_hash"], "a secure local password")

    def test_manual_habit_add_edit_and_archive_sync_to_profile(self):
        original = self._get("/api/habits")["habits"][0]
        created = self._post("/api/habits", {"name": "Read a book", "target": "20 minutes"})
        self.assertEqual(created["habit"]["target"], "20 minutes")
        self.assertIn("| Read a book | 20 minutes |", workspace.PROFILE_FILE.read_text(encoding="utf-8"))

        updated = self._post(
            f"/api/habits/{created['habit']['id']}",
            {"name": "Read a book daily", "target": "30 minutes"},
        )
        self.assertEqual(updated["habit"]["name"], "Read a book daily")
        self._delete(f"/api/habits/{created['habit']['id']}")
        profile = workspace.PROFILE_FILE.read_text(encoding="utf-8")
        self.assertNotIn("Read a book daily", profile)
        self.assertIn(original["name"], profile)
        self._post(f"/api/habits/{created['habit']['id']}/restore", {})
        self.assertIn(
            "Read a book daily",
            workspace.PROFILE_FILE.read_text(encoding="utf-8"),
        )

    def test_state_changing_request_requires_same_origin(self):
        request = Request(
            self.base_url + "/api/tasks",
            data=json.dumps({"title": "Blocked", "priority": "P0"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Origin": "http://evil.example",
                "Cookie": self.session_cookie,
            },
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 403)
        error.exception.close()
        self.assertEqual(storage.list_tasks(), [])

    def _post(self, path, body):
        request = Request(
            self.base_url + path,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Origin": self.base_url,
                **({"Cookie": self.session_cookie} if self.session_cookie else {}),
            },
            method="POST",
        )
        with urlopen(request, timeout=3) as response:
            if response.headers.get("Set-Cookie"):
                self.session_cookie = response.headers["Set-Cookie"].split(";", 1)[0]
            return json.loads(response.read().decode("utf-8"))

    def _get(self, path):
        request = Request(
            self.base_url + path,
            headers={"Cookie": self.session_cookie} if self.session_cookie else {},
        )
        with urlopen(request, timeout=3) as response:
            return json.loads(response.read().decode("utf-8"))

    def _delete(self, path):
        request = Request(
            self.base_url + path,
            headers={"Origin": self.base_url, "Cookie": self.session_cookie},
            method="DELETE",
        )
        with urlopen(request, timeout=3) as response:
            return json.loads(response.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
