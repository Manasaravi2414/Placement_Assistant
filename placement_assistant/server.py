from __future__ import annotations

import json
import ipaddress
import re
import sqlite3
import sys
import time
from collections import defaultdict, deque
from getpass import getpass
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from . import agents, auth, storage, workspace


WEB_ROOT = Path(__file__).resolve().parents[1] / "web"
MAX_BODY_BYTES = 1_000_000
TASK_STATUSES = {"pending", "in_progress", "done", "blocked"}
PRIORITIES = {"P0", "P1", "P2", "P3"}
PROBLEM_FIELDS = (
    "platform", "title", "url", "pattern",
    "brute_notes", "brute_time", "brute_space",
    "better_notes", "better_time", "better_space",
    "optimal_notes", "optimal_time", "optimal_space",
)
AUTH_PUBLIC_PATHS = {"/api/bootstrap", "/api/session", "/api/auth/setup", "/api/auth/login", "/api/auth/logout"}
LOGIN_WINDOW_SECONDS = 900
LOGIN_ATTEMPT_LIMIT = 5
LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


class AssistantHandler(BaseHTTPRequestHandler):
    server_version = "PlacementAssistant/1.0"

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        try:
            if not self._valid_local_host():
                self._error(403, "This app accepts only local browser requests.")
                return
            if path == "/api/bootstrap":
                baseline = workspace.read_baseline()
                self._json(200, {
                    "setup_required": not storage.has_auth_user(),
                    "profile_name": baseline["profile"].get("Name", ""),
                })
                return
            if path == "/api/session":
                user = storage.get_auth_user()
                authenticated = self._authenticated()
                self._json(200, {
                    "setup_required": user is None,
                    "authenticated": authenticated,
                    "username": user["username"] if user and authenticated else "",
                })
                return
            if path.startswith("/api/") and not self._authenticated():
                self._error(401, "Please log in to continue.")
                return
            if path == "/api/overview":
                baseline = workspace.read_baseline()
                snapshot = storage.latest_coding_snapshot()
                if snapshot:
                    metric_fields = {
                        "Total solved": "leetcode_total",
                        "Easy": "leetcode_easy",
                        "Medium": "leetcode_medium",
                        "Hard": "leetcode_hard",
                        "Contest rating": "leetcode_rating",
                    }
                    for label, field in metric_fields.items():
                        if snapshot.get(field) is not None:
                            baseline["leetcode"][label] = str(snapshot[field])
                    codeforces_fields = {
                        "Current rating": "codeforces_rating",
                        "Max rating": "codeforces_max_rating",
                        "Contests played": "codeforces_contests",
                    }
                    for label, field in codeforces_fields.items():
                        if snapshot.get(field) is not None:
                            baseline["codeforces"][label] = str(snapshot[field])
                self._json(200, {
                    "profile": baseline["profile"],
                    "target_companies": baseline["target_companies"],
                    "target_roles": baseline["target_roles"],
                    "preparation_focus": baseline["preparation_focus"],
                    "habits": storage.list_habits(active_only=True),
                    "deadlines": baseline["deadlines"],
                    "leetcode": baseline["leetcode"],
                    "codeforces": baseline["codeforces"],
                    "projects": baseline["projects"],
                    "tasks": storage.list_tasks(),
                    "problems": storage.list_problems(),
                    "gaps": storage.list_gaps(),
                })
            elif path == "/api/tasks":
                self._json(200, {"tasks": storage.list_tasks()})
            elif path == "/api/habits":
                self._json(200, {"habits": storage.list_habits(active_only=False)})
            elif path == "/api/problems":
                self._json(200, {"problems": storage.list_problems()})
            elif path.startswith("/api/daily/"):
                note_date = path.rsplit("/", 1)[-1]
                if not workspace.valid_iso_date(note_date):
                    self._error(400, "Date must use YYYY-MM-DD format.")
                else:
                    self._json(200, {"daily": storage.get_daily_log(note_date)})
            else:
                self._static(path)
        except (OSError, sqlite3.Error, ValueError) as error:
            self._error(500, str(error))

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        try:
            if not self._valid_local_host():
                self._error(403, "This app accepts only local browser requests.")
                return
            if not self._valid_same_origin():
                self._error(403, "Request origin was not accepted.")
                return
            if path not in AUTH_PUBLIC_PATHS and not self._authenticated():
                self._error(401, "Please log in to continue.")
                return
            body = self._body()
            if path == "/api/auth/setup":
                self._setup_account(body)
            elif path == "/api/auth/login":
                self._login(body)
            elif path == "/api/auth/logout":
                self._logout()
            elif path == "/api/tasks":
                self._create_task(body)
            elif path.startswith("/api/tasks/"):
                self._change_task_status(path, body)
            elif path == "/api/habits":
                self._create_habit(body)
            elif re.fullmatch(r"/api/habits/\d+/restore", path):
                self._restore_habit(path)
            elif path.startswith("/api/habits/"):
                self._update_habit(path, body)
            elif path == "/api/problems":
                self._create_problem(body)
            elif path == "/api/coding-snapshots":
                self._create_coding_snapshot(body)
            elif path == "/api/daily":
                self._save_daily(body)
            elif path.startswith("/api/agents/"):
                self._run_agent(path, body)
            else:
                self._error(404, "Route not found.")
        except ValueError as error:
            self._error(400, str(error))
        except sqlite3.IntegrityError:
            self._error(409, "A matching record already exists.")
        except (OSError, sqlite3.Error) as error:
            self._error(500, str(error))

    def do_DELETE(self) -> None:
        path = urlsplit(self.path).path
        try:
            if not self._valid_local_host():
                self._error(403, "This app accepts only local browser requests.")
                return
            if not self._valid_same_origin():
                self._error(403, "Request origin was not accepted.")
                return
            if not self._authenticated():
                self._error(401, "Please log in to continue.")
                return
            match = re.fullmatch(r"/api/habits/(\d+)", path)
            if not match:
                self._error(404, "Route not found.")
                return
            habit = storage.archive_habit(int(match.group(1)))
            if habit is None:
                self._error(404, "Habit not found.")
                return
            workspace.sync_habits_to_profile()
            self._json(200, {"habit": habit})
        except (OSError, sqlite3.Error, ValueError) as error:
            self._error(500, str(error))

    def log_message(self, format_string: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {format_string % args}")

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request body length.") from error
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("Request body must be smaller than 1 MB.")
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Request body must be valid JSON.") from error
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object.")
        return value

    def _create_task(self, body: dict[str, Any]) -> None:
        title = _text(body, "title", required=True, maximum=300)
        priority = _text(body, "priority", required=True)
        if priority not in PRIORITIES:
            raise ValueError("Priority must be P0, P1, P2, or P3.")
        due_date = _text(body, "due_date", maximum=10)
        if due_date and not workspace.valid_iso_date(due_date):
            raise ValueError("Due date must use YYYY-MM-DD format.")
        task = storage.add_task(
            title,
            priority,
            due_date=due_date,
            notes=_text(body, "notes", maximum=2000),
        )
        try:
            workspace.append_task_to_master(task)
        except Exception:
            storage.delete_task(task["id"])
            raise
        self._json(201, {"task": task})

    def _create_habit(self, body: dict[str, Any]) -> None:
        name = _text(body, "name", required=True, maximum=100)
        target = _text(body, "target", maximum=200)
        habit = storage.add_habit(name, target)
        workspace.sync_habits_to_profile()
        self._json(201, {"habit": habit})

    def _update_habit(self, path: str, body: dict[str, Any]) -> None:
        match = re.fullmatch(r"/api/habits/(\d+)", path)
        if not match:
            self._error(404, "Route not found.")
            return
        name = _text(body, "name", required=True, maximum=100)
        target = _text(body, "target", maximum=200)
        habit = storage.update_habit(int(match.group(1)), name, target)
        if habit is None:
            self._error(404, "Habit not found.")
            return
        workspace.sync_habits_to_profile()
        self._json(200, {"habit": habit})

    def _restore_habit(self, path: str) -> None:
        match = re.fullmatch(r"/api/habits/(\d+)/restore", path)
        if not match:
            self._error(404, "Route not found.")
            return
        habit = storage.restore_habit(int(match.group(1)))
        if habit is None:
            self._error(404, "Habit not found.")
            return
        workspace.sync_habits_to_profile()
        self._json(200, {"habit": habit})

    def _setup_account(self, body: dict[str, Any]) -> None:
        if storage.has_auth_user():
            self._error(409, "Account setup is already complete. Log in instead.")
            return
        username = auth.validate_username(_text(body, "username", required=True, maximum=64))
        password = _secret(body, "password")
        confirmation = _secret(body, "confirm_password")
        if password != confirmation:
            raise ValueError("Passwords do not match.")
        salt, password_hash, iterations = auth.hash_password(password)
        if not storage.create_auth_user(username, salt, password_hash, iterations):
            self._error(409, "Account setup is already complete. Log in instead.")
            return
        token, _ = auth.create_session()
        self._json(
            201,
            {"authenticated": True, "username": username},
            cookie=self._session_cookie(token),
        )

    def _login(self, body: dict[str, Any]) -> None:
        client = self.client_address[0]
        attempts = LOGIN_ATTEMPTS[client]
        now = time.monotonic()
        while attempts and now - attempts[0] > LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= LOGIN_ATTEMPT_LIMIT:
            self._error(429, "Too many sign-in attempts. Wait 15 minutes and try again.")
            return
        username = _text(body, "username", required=True, maximum=64)
        password = _secret(body, "password")
        user = storage.get_auth_user()
        if user is None or user["username"].casefold() != username.casefold():
            auth.verify_password(password, None)
            attempts.append(now)
            self._error(401, "Username or password is incorrect.")
            return
        if not auth.verify_password(password, user):
            attempts.append(now)
            self._error(401, "Username or password is incorrect.")
            return
        LOGIN_ATTEMPTS.pop(client, None)
        token, _ = auth.create_session()
        self._json(
            200,
            {"authenticated": True, "username": user["username"]},
            cookie=self._session_cookie(token),
        )

    def _logout(self) -> None:
        token = self._session_token()
        if token:
            storage.delete_auth_session(auth.token_hash(token))
        self._json(200, {"authenticated": False}, cookie=self._session_cookie(""))

    def _session_token(self) -> str:
        cookie_header = self.headers.get("Cookie", "")
        cookies = SimpleCookie()
        try:
            cookies.load(cookie_header)
        except CookieError:
            return ""
        morsel = cookies.get("pa_session")
        return morsel.value if morsel else ""

    def _authenticated(self) -> bool:
        token = self._session_token()
        return bool(token and storage.get_auth_session(auth.token_hash(token)))

    def _session_cookie(self, token: str) -> str:
        max_age = auth.SESSION_HOURS * 60 * 60 if token else 0
        return f"pa_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"

    def _valid_local_host(self) -> bool:
        host_header = self.headers.get("Host", "")
        try:
            host = urlsplit("//" + host_header).hostname
            remote = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        return host in {"127.0.0.1", "localhost"} and remote.is_loopback

    def _valid_same_origin(self) -> bool:
        origin = self.headers.get("Origin", "")
        host = self.headers.get("Host", "")
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return False
        return parsed.scheme == "http" and parsed.netloc.lower() == host.lower()

    def _change_task_status(self, path: str, body: dict[str, Any]) -> None:
        match = re.fullmatch(r"/api/tasks/(\d+)", path)
        if not match:
            self._error(404, "Route not found.")
            return
        status = _text(body, "status", required=True)
        if status not in TASK_STATUSES:
            raise ValueError("Status must be pending, in_progress, done, or blocked.")
        task = storage.update_task(int(match.group(1)), status)
        if task:
            workspace.update_task_in_master(task)
            self._json(200, {"task": task})
        else:
            self._error(404, "Task not found.")

    def _create_problem(self, body: dict[str, Any]) -> None:
        problem = {field: _text(body, field, maximum=5000) for field in PROBLEM_FIELDS}
        if problem["platform"] not in {"LeetCode", "GeeksforGeeks"}:
            raise ValueError("Platform must be LeetCode or GeeksforGeeks.")
        if not problem["title"]:
            raise ValueError("Problem title is required.")
        if not _valid_problem_url(problem["platform"], problem["url"]):
            raise ValueError("Enter a valid LeetCode or GeeksforGeeks problem URL.")
        if not problem["optimal_notes"]:
            raise ValueError("Record the optimal approach or explain why it is not known yet.")
        self._json(201, {"problem": storage.add_problem(problem)})

    def _create_coding_snapshot(self, body: dict[str, Any]) -> None:
        snapshot_date = _text(body, "date", required=True, maximum=10)
        if not workspace.valid_iso_date(snapshot_date):
            raise ValueError("Date must use YYYY-MM-DD format.")
        numeric_fields = (
            "leetcode_total", "leetcode_easy", "leetcode_medium", "leetcode_hard",
            "leetcode_rating", "codeforces_rating", "codeforces_max_rating",
            "codeforces_contests",
        )
        snapshot: dict[str, Any] = {"date": snapshot_date}
        for field in numeric_fields:
            raw_value = body.get(field, "")
            if raw_value in (None, ""):
                snapshot[field] = None
                continue
            if not isinstance(raw_value, (str, int)) or isinstance(raw_value, bool):
                raise ValueError(f"{field} must be a non-negative integer.")
            try:
                value = int(raw_value)
            except ValueError as error:
                raise ValueError(f"{field} must be a non-negative integer.") from error
            if value < 0 or value > 1_000_000_000:
                raise ValueError(f"{field} must be between 0 and 1,000,000,000.")
            snapshot[field] = value
        leetcode_fields = (
            "leetcode_total", "leetcode_easy", "leetcode_medium", "leetcode_hard",
        )
        leetcode_supplied = any(snapshot[field] is not None for field in (*leetcode_fields, "leetcode_rating"))
        codeforces_supplied = any(
            snapshot[field] is not None
            for field in ("codeforces_rating", "codeforces_max_rating", "codeforces_contests")
        )
        if leetcode_supplied and any(snapshot[field] is None for field in leetcode_fields):
            raise ValueError("When recording LeetCode, enter total, easy, medium, and hard counts.")
        if codeforces_supplied and any(
            snapshot[field] is None for field in ("codeforces_rating", "codeforces_contests")
        ):
            raise ValueError("When recording Codeforces, enter current rating and contests played.")
        if not leetcode_supplied and not codeforces_supplied:
            raise ValueError("Enter at least one LeetCode or Codeforces snapshot.")
        saved = storage.add_coding_snapshot(snapshot)
        try:
            workspace.append_coding_snapshot(saved)
        except Exception:
            storage.delete_coding_snapshot(saved["id"])
            raise
        self._json(201, {"snapshot": saved})

    def _save_daily(self, body: dict[str, Any]) -> None:
        note_date = _text(body, "date", required=True, maximum=10)
        if not workspace.valid_iso_date(note_date):
            raise ValueError("Date must use YYYY-MM-DD format.")
        values = {key: value for key, value in body.items() if key != "date"}
        saved = storage.save_daily_log(note_date, values)
        habits = workspace.habit_names()
        checks = saved["habit_checks"]
        completed_habits = sum(bool(checks.get(habit)) for habit in habits)
        values_for_note = {
            **saved,
            "habit_compliance": f"{completed_habits}/{len(habits)}",
            "missed_habits": ", ".join(habit for habit in habits if not checks.get(habit)) or "None",
            "unresolved_tasks": ", ".join(
                task["title"] for task in storage.list_tasks()
                if task["status"] in {"pending", "in_progress", "blocked"}
            ) or "None",
        }
        markdown_saved = workspace.write_daily_note(note_date, values_for_note, habits)
        self._json(200, {
            "daily": saved,
            "markdown_saved": markdown_saved,
            "markdown_warning": (
                "" if markdown_saved else
                "The database was updated, but this date already has a hand-written Markdown note. "
                "It was left untouched to protect your edits."
            ),
        })

    def _run_agent(self, path: str, body: dict[str, Any]) -> None:
        name = unquote(path.rsplit("/", 1)[-1])
        previous_gaps = {
            (gap["project"], gap["component"]) for gap in storage.list_gaps()
        }
        try:
            result = agents.run_agent(name, body)
        except KeyError:
            self._error(404, "Agent not found.")
            return
        if name == "project-gap-review":
            existing = previous_gaps
            for item in result["result"]["verification_tasks"]:
                project = item["project"]
                for component in item["unverified"]:
                    if (project, component) in existing:
                        continue
                    gap = next(gap for gap in storage.list_gaps()
                               if gap["project"] == project and gap["component"] == component)
                    workspace.append_gap_to_markdown(gap)
                    existing.add((project, component))
        self._json(200, result)

    def _static(self, path: str) -> None:
        relative = "index.html" if path in {"/", ""} else path.lstrip("/")
        if relative not in {"index.html", "app.js", "styles.css"}:
            self._error(404, "Page not found.")
            return
        file_path = WEB_ROOT / relative
        try:
            content = file_path.read_bytes()
        except FileNotFoundError:
            self._error(404, "Web interface files are missing.")
            return
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
        }[file_path.suffix]
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
        )
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _json(self, status: int, value: dict[str, Any], cookie: str = "") -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
        )
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})


def _text(
    payload: dict[str, Any],
    key: str,
    required: bool = False,
    maximum: int = 1000,
) -> str:
    value = payload.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{key} is required.")
    if len(value) > maximum:
        raise ValueError(f"{key} must be no more than {maximum} characters.")
    return value


def _secret(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key, "")
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} is required.")
    if len(value) > 1024:
        raise ValueError(f"{key} must be no more than 1024 characters.")
    return value


def _valid_problem_url(platform: str, value: str) -> bool:
    match = re.fullmatch(r"https?://([^/]+)/.+", value)
    if not match:
        return False
    host = match.group(1).lower().split(":")[0]
    allowed = {
        "LeetCode": {"leetcode.com", "www.leetcode.com"},
        "GeeksforGeeks": {"geeksforgeeks.org", "www.geeksforgeeks.org"},
    }
    return host in allowed[platform]


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    storage.initialize_database()
    workspace.import_master_tasks()
    storage.seed_habits(workspace.read_baseline()["habits"])
    server = ThreadingHTTPServer((host, port), AssistantHandler)
    print(f"Placement Assistant running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Placement Assistant.")
    finally:
        server.server_close()


def reset_account_password() -> None:
    storage.initialize_database()
    user = storage.get_auth_user()
    if user is None:
        raise RuntimeError("No account exists yet. Start the app and complete first-run setup.")
    username = input(f"Username [{user['username']}]: ").strip() or user["username"]
    password = getpass("New password (minimum 12 characters): ")
    confirmation = getpass("Confirm new password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    auth.reset_password(username, password)
    print("Password updated. Existing sessions have been signed out.")


def main() -> None:
    if sys.argv[1:] == ["--reset-password"]:
        reset_account_password()
        return
    if sys.argv[1:]:
        raise SystemExit("Usage: py -m placement_assistant [--reset-password]")
    serve()


if __name__ == "__main__":
    main()
