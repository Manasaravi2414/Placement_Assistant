from __future__ import annotations

import calendar
import re
import sqlite3
from datetime import date, timedelta
from typing import Any

from . import storage, workspace


class Agent:
    name = "agent"

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class PlanningAgent(Agent):
    name = "daily-planner"

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        today = payload.get("date") or date.today().isoformat()
        baseline = workspace.read_baseline()
        previous = _latest_previous_log(today)
        tasks = [task for task in storage.list_tasks() if task["status"] != "done"]
        first_task = (previous or {}).get("tomorrow_focus") or (
            tasks[0]["title"] if tasks else
            "Timed DSA practice: attempt one fresh medium problem without viewing a solution."
        )
        academic_task = _nearest_deadline(baseline["deadlines"], today)
        plan = {
            "date": today,
            "placement_task": first_task,
            "academic_task": academic_task or "Review the next academic deadline and choose one concrete study block.",
            "microstudy": (
                "25 minutes: solve one DP or graph problem from scratch, then write the "
                "Brute → Better → Optimal approaches and time/space complexity."
            ),
            "habits": workspace.habit_names(),
            "carry_over": previous.get("tomorrow_focus", "") if previous else "",
            "market_research": (
                "Live hiring-trend research is disabled because this app makes no external calls."
            ),
        }
        return plan


class ProgressSyncAgent(Agent):
    name = "progress-sync"

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        completed_ids = payload.get("completed_task_ids", [])
        if not isinstance(completed_ids, list) or not all(
            isinstance(task_id, int) for task_id in completed_ids
        ):
            raise ValueError("completed_task_ids must be a list of integer task IDs.")
        completed: list[str] = []
        tasks = storage.list_tasks()
        title_to_id = {task["title"]: task["id"] for task in tasks}
        daily = storage.get_daily_log(payload.get("date", "")) if payload.get("date") else None
        requested_titles = (
            [line.strip() for line in daily["completed_tasks"].splitlines() if line.strip()]
            if daily
            else []
        )
        exact_title_ids = [
            title_to_id[title] for title in requested_titles if title in title_to_id
        ]
        unknown_titles = [title for title in requested_titles if title not in title_to_id]
        for task_id in dict.fromkeys([*completed_ids, *exact_title_ids]):
            task = storage.update_task(task_id, "done")
            if task:
                workspace.update_task_in_master(task)
                completed.append(task["title"])
        return {
            "completed_tasks": completed,
            "unmatched_task_notes": unknown_titles,
            "recorded_problem_ids": payload.get("problem_ids", []),
            "feedback": (
                "Only exact task-title matches were marked complete. Platform totals were not "
                "changed; update them only from a new verified or user-reported snapshot."
            ),
        }


class ProjectGapAgent(Agent):
    name = "project-gap-review"

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        baseline = workspace.read_baseline()
        reviewed: list[dict[str, Any]] = []
        feature_columns = (
            "Docker", "CI/CD", "Tests", "Redis/cache", "Auth",
            "API docs", "Deployed", "Observability", "README quality",
        )
        for project in baseline["projects"]:
            unknown = [column for column in feature_columns if not project.get(column, "").strip()]
            if not project.get("Project") or not unknown:
                continue
            recommendation = "Verify implementation and link evidence before marking as absent."
            component_list = ", ".join(unknown)
            title = f"Audit {project['Project']} readiness evidence"
            task = _get_or_add_task(
                title,
                "P2",
                f"Verify these unrecorded components: {component_list}",
            )
            for component in unknown:
                storage.save_gap(
                    project["Project"],
                    component,
                    "Recruiters expect production-readiness evidence; this tracker has no verified value yet.",
                    recommendation,
                    task_id=task["id"],
                )
            reviewed.append({
                "project": project["Project"],
                "unverified": unknown,
                "task_id": task["id"],
            })
        return {
            "projects_reviewed": len(baseline["projects"]),
            "verification_tasks": reviewed,
            "note": (
                "Blank project fields are treated as unverified, not as confirmed missing features."
            ),
        }


class WrapUpAgent(Agent):
    name = "daily-wrap-up"

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        note_date = payload.get("date") or date.today().isoformat()
        log = storage.get_daily_log(note_date) or {}
        habits = workspace.habit_names()
        checks = log.get("habit_checks", {})
        done = sum(bool(checks.get(habit)) for habit in habits)
        missed = [habit for habit in habits if not checks.get(habit)]
        pending = [
            task["title"] for task in storage.list_tasks()
            if task["status"] in {"pending", "in_progress", "blocked"}
        ]
        return {
            "date": note_date,
            "habit_compliance": f"{done}/{len(habits)}",
            "missed_habits": missed,
            "progress_summary": _progress_summary(log),
            "unresolved_tasks": pending,
            "tomorrow_focus": (
                pending[0] if pending else
                "Start with one timed, independent DSA attempt and review the next academic deadline."
            ),
        }


AGENTS: dict[str, Agent] = {
    agent.name: agent
    for agent in (PlanningAgent(), ProgressSyncAgent(), ProjectGapAgent(), WrapUpAgent())
}


def run_agent(name: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    agent = AGENTS.get(name)
    if agent is None:
        raise KeyError(f"Unknown agent: {name}")
    result = agent.run(payload or {})
    storage.record_agent_run(agent.name, result)
    return {"agent": agent.name, "result": result}


def _latest_previous_log(today: str) -> dict[str, Any] | None:
    previous_date = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    with storage.connection() as db:
        row = db.execute(
            "SELECT date FROM daily_logs WHERE date = ?",
            (previous_date,),
        ).fetchone()
    if row:
        return storage.get_daily_log(row["date"])
    markdown = workspace.read_daily_note(previous_date)
    if not markdown:
        return None
    focus = _markdown_value(markdown, "- Tomorrow's continuity focus:")
    return {"tomorrow_focus": focus} if focus else None


def _markdown_value(markdown: str, prefix: str) -> str:
    for line in markdown.splitlines():
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    return ""


def _nearest_deadline(deadlines: list[dict[str, str]], today: str) -> str:
    today_date = date.fromisoformat(today)
    candidates: list[tuple[date, str]] = []
    for item in deadlines:
        date_text = item.get("Date", "")
        year_match = re.search(r"\b(20\d{2})\b", date_text)
        year = int(year_match.group(1)) if year_match else today_date.year
        for month_name, day_text in re.findall(
            r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2})\b",
            date_text,
        ):
            month = list(calendar.month_abbr).index(month_name)
            try:
                candidate = date(year, month, int(day_text))
            except ValueError:
                continue
            if candidate < today_date and not year_match:
                candidate = date(year + 1, month, int(day_text))
            if candidate >= today_date:
                candidates.append((candidate, item.get("Deadline / exam", "Academic deadline")))
                break
    if not candidates:
        return ""
    due_date, label = min(candidates, key=lambda value: value[0])
    return f"Prepare for {label} ({due_date.isoformat()})."


def _get_or_add_task(title: str, priority: str, notes: str) -> dict[str, Any]:
    with storage.connection() as db:
        row = db.execute(
            "SELECT * FROM tasks WHERE title = ? AND priority = ? AND due_date = ''",
            (title, priority),
        ).fetchone()
    if row:
        return dict(row)
    task = storage.add_task(title, priority, notes=notes, source="project-gap-review")
    try:
        workspace.append_task_to_master(task)
    except Exception:
        storage.update_task(task["id"], "blocked")
        raise
    return task


def _progress_summary(log: dict[str, Any]) -> str:
    entries = []
    for label, key in (
        ("Problems", "problems_solved"),
        ("Code", "code_written"),
        ("Tasks", "completed_tasks"),
        ("Notes", "notes"),
    ):
        value = str(log.get(key, "")).strip()
        if value:
            entries.append(f"{label}: {value}")
    return "; ".join(entries) if entries else "No progress details have been saved for this date."
