from __future__ import annotations

import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from . import storage


ROOT = Path(__file__).resolve().parents[1]
PROFILE_FILE = ROOT / "Placement_Prep" / "profile.md"
CODING_FILE = ROOT / "Placement_Prep" / "coding_profiles.md"
GAPS_FILE = ROOT / "Placement_Prep" / "gap_analysis.md"
MASTER_FILE = ROOT / "Tasks" / "master.md"
TEMPLATE_FILE = ROOT / "Daily_Notes" / "_template.md"
DAILY_DIR = ROOT / "Daily_Notes"
NOTE_START = "<!-- placement-assistant:start -->"
NOTE_END = "<!-- placement-assistant:end -->"


def _read(path: Path) -> str:
    if not path.is_file():
        return ""
    with path.open("r", encoding="utf-8", newline="") as file:
        return file.read()


def _write(path: Path, content: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        file.write(content)


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _tables(markdown: str) -> list[tuple[list[str], list[list[str]]]]:
    lines = markdown.splitlines()
    tables: list[tuple[list[str], list[list[str]]]] = []
    index = 0
    while index + 1 < len(lines):
        if lines[index].lstrip().startswith("|") and re.match(
            r"^\s*\|?[\s:|-]+\|?\s*$", lines[index + 1]
        ):
            headers = _cells(lines[index])
            rows: list[list[str]] = []
            index += 2
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                row = _cells(lines[index])
                if len(row) == len(headers):
                    rows.append(row)
                index += 1
            tables.append((headers, rows))
        else:
            index += 1
    return tables


def read_baseline() -> dict[str, Any]:
    profile = _read(PROFILE_FILE)
    coding = _read(CODING_FILE)
    profile_tables = _tables(profile)
    profile_fields = (
        {row[0]: row[1] for row in profile_tables[0][1] if len(row) >= 2}
        if profile_tables and profile_tables[0][1]
        else {}
    )

    habits: list[str] = []
    habit_section = profile.split("### Daily Habits", 1)
    if len(habit_section) == 2:
        habit_table = _tables(habit_section[1])
        if habit_table:
            habits = [row[0] for row in habit_table[0][1] if row and row[0]]

    deadlines: list[dict[str, str]] = []
    deadline_section = profile.split("### Upcoming Academic Deadlines", 1)
    if len(deadline_section) == 2:
        deadline_table = _tables(deadline_section[1])
        if deadline_table:
            headers, rows = deadline_table[0]
            deadlines = [dict(zip(headers, row)) for row in rows]

    coding_tables = _tables(coding)
    leetcode: dict[str, str] = {}
    codeforces: dict[str, str] = {}
    projects: list[dict[str, str]] = []
    for headers, rows in coding_tables:
        if headers[:2] == ["Date", "Total solved"] and rows:
            leetcode = dict(zip(headers, rows[0]))
        elif headers[:2] == ["Date", "Current rating"] and rows:
            codeforces = dict(zip(headers, rows[0]))
        elif headers and headers[0] == "Project":
            projects = [dict(zip(headers, row)) for row in rows]

    return {
        "profile": profile_fields,
        "target_companies": _section_text(profile, "### Target Companies"),
        "target_roles": _section_text(profile, "### Target Role Types"),
        "preparation_focus": _section_text(profile, "### Preparation Focus Areas"),
        "habits": habits,
        "deadlines": deadlines,
        "leetcode": leetcode,
        "codeforces": codeforces,
        "projects": projects,
    }


def _section_text(markdown: str, heading: str) -> str:
    section = markdown.split(heading, 1)
    if len(section) < 2:
        return ""
    lines = []
    for line in section[1].splitlines():
        if line.startswith("#"):
            break
        line = line.strip()
        if not line and lines:
            break
        if line:
            lines.append(line)
    return " ".join(lines)


def habit_names() -> list[str]:
    all_habits = storage.list_habits(active_only=False)
    if not all_habits:
        return read_baseline()["habits"]
    return [habit["name"] for habit in all_habits if habit["active"]]


def sync_habits_to_profile() -> None:
    content = _read(PROFILE_FILE)
    heading = "### Daily Habits"
    section_start = content.find(heading)
    if section_start < 0:
        raise ValueError(f"Daily habits section was not found in {PROFILE_FILE}.")
    next_heading = content.find("\n### ", section_start + len(heading))
    section_end = next_heading if next_heading >= 0 else len(content)
    segment = content[section_start:section_end]
    lines = segment.splitlines(keepends=True)
    separator = next(
        (i for i, line in enumerate(lines) if line.lstrip().startswith("|") and _is_separator(line)),
        None,
    )
    if separator is None:
        raise ValueError(f"Daily habits table was not found in {PROFILE_FILE}.")
    rows = [
        f"| {_md(habit['name'])} | {_md(habit['target'] or 'Not specified')} |\n"
        for habit in storage.list_habits(active_only=True)
    ]
    table_end = separator + 1
    while table_end < len(lines) and lines[table_end].lstrip().startswith("|"):
        table_end += 1
    lines[separator + 1:table_end] = rows
    updated = "".join(lines)
    _write(PROFILE_FILE, content[:section_start] + updated + content[section_end:])


def _master_tasks() -> list[dict[str, str]]:
    markdown = _read(MASTER_FILE)
    lines = markdown.splitlines()
    current_priority = ""
    tasks: list[dict[str, str]] = []
    for index, line in enumerate(lines):
        heading = re.match(r"^## (P[0-3]):", line)
        if heading:
            current_priority = heading.group(1)
            continue
        if line.startswith("## "):
            current_priority = ""
            continue
        if not current_priority or not line.lstrip().startswith("|"):
            continue
        if index == 0 or re.match(r"^\s*\|?[\s:|-]+\|?\s*$", line):
            continue
        row = _cells(line)
        if len(row) < 3 or row[0].lower() in {"task", "---"} or not row[0]:
            continue
        if not _is_separator(lines[index - 1]):
            continue
        title, status = row[0], row[1].lower().replace(" ", "_")
        if status not in {"pending", "in_progress", "done", "blocked"}:
            status = "pending"
        due_date = row[2] if row[2] not in {"—", "-"} else ""
        tasks.append({
            "title": title,
            "priority": current_priority,
            "due_date": due_date,
            "status": status,
            "notes": "Imported from Tasks/master.md",
        })
    return tasks


def _is_separator(line: str) -> bool:
    return bool(re.match(r"^\s*\|?[\s:|-]+\|?\s*$", line))


def import_master_tasks() -> None:
    tasks = _master_tasks()
    if not tasks:
        return
    timestamp = storage.now_iso()
    with storage.connection() as db:
        for task in tasks:
            db.execute(
                """
                INSERT OR IGNORE INTO tasks (
                    title, priority, due_date, status, notes, source, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'master.md', ?, ?)
                """,
                (
                    task["title"], task["priority"], task["due_date"], task["status"],
                    task["notes"], timestamp, timestamp,
                ),
            )


def append_task_to_master(task: dict[str, Any]) -> None:
    content = _read(MASTER_FILE)
    if not content:
        raise FileNotFoundError(f"Task tracker not found: {MASTER_FILE}")
    lines = content.splitlines(keepends=True)
    target_heading = f"## {task['priority']}:"
    section_start = next(
        (i for i, line in enumerate(lines) if line.startswith(target_heading)), None
    )
    if section_start is None:
        raise ValueError(f"Task section {task['priority']} was not found in master.md.")
    section_end = next(
        (i for i in range(section_start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    separator = next(
        (
            i for i in range(section_start + 1, section_end)
            if lines[i].lstrip().startswith("|") and _is_separator(lines[i])
        ),
        None,
    )
    if separator is None:
        raise ValueError(f"Task table for {task['priority']} was not found in master.md.")
    header = _cells(lines[separator - 1])
    values = {
        "task": task["title"],
        "status": task["status"].replace("_", " "),
        "due date": task["due_date"] or "—",
        "source / notes": task["notes"],
        "project / gap reference": task["notes"],
    }
    row = "| " + " | ".join(
        values.get(name.lower(), "").replace("|", r"\|").replace("\n", " ")
        for name in header
    ) + " |\n"
    lines.insert(separator + 1, row)
    _write(MASTER_FILE, "".join(lines))


def update_task_in_master(task: dict[str, Any]) -> None:
    content = _read(MASTER_FILE)
    lines = content.splitlines(keepends=True)
    target_heading = f"## {task['priority']}:"
    section_start = next(
        (i for i, line in enumerate(lines) if line.startswith(target_heading)), None
    )
    if section_start is None:
        return
    section_end = next(
        (i for i in range(section_start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    for index in range(section_start + 1, section_end):
        if not lines[index].lstrip().startswith("|"):
            continue
        cells = _cells(lines[index])
        if len(cells) < 3 or cells[0] != task["title"]:
            continue
        if index == 0 or not _is_separator(lines[index - 1]):
            continue
        cells[1] = task["status"].replace("_", " ")
        if cells[1] == "in progress":
            cells[1] = "in_progress"
        lines[index] = "| " + " | ".join(cells) + " |\n"
        _write(MASTER_FILE, "".join(lines))
        return


def append_gap_to_markdown(gap: dict[str, str]) -> None:
    content = _read(GAPS_FILE)
    lines = content.splitlines(keepends=True)
    separator = next(
        (i for i, line in enumerate(lines) if line.lstrip().startswith("|") and _is_separator(line)),
        None,
    )
    if separator is None:
        raise ValueError(f"Gap-analysis table was not found in {GAPS_FILE}.")
    values = (
        date.today().isoformat(),
        gap["project"],
        gap["component"],
        gap["relevance"],
        gap["recommendation"],
        gap.get("status", "needs verification"),
    )
    row = "| " + " | ".join(_md(value) for value in values) + " |\n"
    lines.insert(separator + 1, row)
    _write(GAPS_FILE, "".join(lines))


def append_coding_snapshot(snapshot: dict[str, Any]) -> None:
    coding = _read(CODING_FILE)
    if not coding:
        raise FileNotFoundError(f"Coding profile not found: {CODING_FILE}")
    changes: list[tuple[str, list[str]]] = []
    if snapshot.get("leetcode_total") is not None:
        changes.append((
            "## LeetCode",
            [
                snapshot["date"],
                str(snapshot["leetcode_total"]),
                str(snapshot["leetcode_easy"]),
                str(snapshot["leetcode_medium"]),
                str(snapshot["leetcode_hard"]),
                str(snapshot["leetcode_rating"]) if snapshot.get("leetcode_rating") is not None else "",
            ],
        ))
    if snapshot.get("codeforces_rating") is not None:
        changes.append((
            "## Codeforces",
            [
                snapshot["date"],
                str(snapshot["codeforces_rating"]),
                str(snapshot["codeforces_max_rating"]) if snapshot.get("codeforces_max_rating") is not None else "",
                str(snapshot["codeforces_contests"]),
            ],
        ))
    for section, values in changes:
        coding = _append_row_to_section(coding, section, values)
    if changes:
        coding = _append_row_to_section(
            coding,
            "## Activity Log",
            [snapshot["date"], "Coding metrics updated", "User-reported in the local assistant"],
        )
    _write(CODING_FILE, coding)


def _append_row_to_section(markdown: str, section: str, values: list[str]) -> str:
    section_start = markdown.find(section)
    if section_start < 0:
        raise ValueError(f"Section {section} was not found in the coding profile.")
    next_heading = markdown.find("\n## ", section_start + len(section))
    section_end = next_heading if next_heading >= 0 else len(markdown)
    segment = markdown[section_start:section_end]
    lines = segment.splitlines(keepends=True)
    separator = next(
        (i for i, line in enumerate(lines) if line.lstrip().startswith("|") and _is_separator(line)),
        None,
    )
    if separator is None:
        raise ValueError(f"Table for {section} was not found in the coding profile.")
    row = "| " + " | ".join(_md(value) for value in values) + " |\n"
    lines.insert(separator + 1, row)
    updated = "".join(lines)
    return markdown[:section_start] + updated + markdown[section_end:]


def _replace_table_rows(markdown: str, section: str, rows: list[str]) -> str:
    section_start = markdown.find(section)
    if section_start < 0:
        return markdown
    next_heading = markdown.find("\n## ", section_start + len(section))
    section_end = next_heading if next_heading >= 0 else len(markdown)
    segment = markdown[section_start:section_end]
    lines = segment.splitlines()
    table_header = next(
        (i for i, line in enumerate(lines) if line.lstrip().startswith("|")), None
    )
    if table_header is None or table_header + 1 >= len(lines):
        return markdown
    table_end = table_header + 2
    while table_end < len(lines) and lines[table_end].lstrip().startswith("|"):
        table_end += 1
    lines[table_header + 2:table_end] = rows
    updated = "\n".join(lines)
    return markdown[:section_start] + updated + markdown[section_end:]


def _md(value: Any) -> str:
    return str(value or "").replace("|", r"\|").replace("\r", " ").replace("\n", "<br>")


def _note_content(note_date: str, values: dict[str, Any], habits: list[str]) -> str:
    template = _read(TEMPLATE_FILE)
    if not template:
        raise FileNotFoundError(f"Daily note template not found: {TEMPLATE_FILE}")
    content = template.replace("# Daily Note — YYYY-MM-DD", f"# Daily Note — {note_date}")
    content = content.replace("| Core placement task | |", f"| Core placement task | {_md(values.get('placement_task'))} |")
    content = content.replace("| Academic task | |", f"| Academic task | {_md(values.get('academic_task'))} |")
    content = content.replace(
        "| Micro-study topic (20–30 min) | |",
        f"| Micro-study topic (20–30 min) | {_md(values.get('microstudy'))} |",
    )
    habit_rows = [
        f"| {_md(habit)} | {'x' if values.get('habit_checks', {}).get(habit) else ' '} | |"
        for habit in habits
    ]
    content = _replace_table_rows(content, "## Habit check-ins", habit_rows)
    replacements = {
        "- Problems solved (count, difficulty, pattern):": "- Problems solved (count, difficulty, pattern): " + _md(values.get("problems_solved")),
        "- Code written:": "- Code written: " + _md(values.get("code_written")),
        "- Tasks completed:": "- Tasks completed: " + _md(values.get("completed_tasks")),
        "- Notes:": "- Notes: " + _md(values.get("notes")),
        "- Habit compliance: _done / total_": "- Habit compliance: " + _md(values.get("habit_compliance", "_done / total_")),
        "- Missed habits:": "- Missed habits: " + _md(values.get("missed_habits")),
        "- Progress toward placement prep:": "- Progress toward placement prep: " + _md(values.get("progress_summary")),
        "- Unresolved items to carry to `Tasks/master.md`:": "- Unresolved items to carry to `Tasks/master.md`: " + _md(values.get("unresolved_tasks")),
        "- Tomorrow's continuity focus:": "- Tomorrow's continuity focus: " + _md(values.get("tomorrow_focus")),
    }
    for old, new in replacements.items():
        content = content.replace(old, new)
    return content.rstrip() + "\n"


def write_daily_note(note_date: str, values: dict[str, Any], habits: list[str]) -> bool:
    note_path = DAILY_DIR / f"{note_date}.md"
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    current = _read(note_path)
    generated = NOTE_START + "\n" + _note_content(note_date, values, habits) + NOTE_END
    if not current:
        _write(note_path, generated + "\n")
        return True
    if NOTE_START not in current or NOTE_END not in current:
        return False
    start = current.index(NOTE_START)
    end = current.index(NOTE_END, start) + len(NOTE_END)
    _write(note_path, current[:start] + generated + current[end:])
    return True


def read_daily_note(note_date: str) -> str:
    return _read(DAILY_DIR / f"{note_date}.md")


def valid_iso_date(value: str) -> bool:
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False
