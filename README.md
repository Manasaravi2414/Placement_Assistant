# Placement Assistant

A local-first placement-preparation dashboard with focused planning, progress-sync,
project-review, and wrap-up agents. Your existing Markdown profile and trackers
remain in place; operational tasks, problem notes, agent runs, and daily form data
are stored in a local SQLite database. Daily notes and task changes are also
written to the existing Markdown trackers. The dashboard includes first-run
account setup, sign-in, a profile view, manual task entry, and habit management.

## Run

From the project directory:

```powershell
py -m placement_assistant
```

Then open <http://127.0.0.1:8765>. Stop the server with `Ctrl+C`.

The app uses only the Python standard library. The database is created at
`data/placement_assistant.sqlite3` on first run. Set `PLACEMENT_ASSISTANT_DB` to
choose a different local database path.

## Local authentication

On first launch, create a local account with a password of at least 12 characters.
The username field is pre-filled from the profile name and can be changed. Passwords
are stored as salted PBKDF2-HMAC-SHA256 hashes; the app stores only a hash of each
random session token. Sessions expire after 12 hours and can be ended with Log out.
Sign-in attempts are rate-limited per local client.

If you forget the password, run this in the workspace terminal:

```powershell
py -m placement_assistant --reset-password
```

This prompts locally and invalidates existing sessions. There is no password-reset
HTTP endpoint.

Authentication is intended only for this single-user, loopback-only app. The server
binds to `127.0.0.1`; do not expose it on a network or use it as an Internet-facing
service. State-changing requests require a matching local Origin, and session
cookies are HttpOnly and SameSite=Strict.

## Tasks, habits, and profile

Tasks can be entered manually under **Tasks** and are synchronized to
`Tasks/master.md`. Add, edit, archive, or restore habits under **Habits**;
daily check-ins remain editable on the daily plan and habit changes update the
daily-habits table in `Placement_Prep/profile.md`. Archived habit records and
previous daily notes are preserved. **Profile** shows values loaded from the
existing profile and coding tracker; edit those files to change baseline targets.

## Agents

- **Daily planner**: chooses a pending task and the nearest recorded academic date.
- **Progress sync**: marks explicitly selected task IDs or exact task-title matches
  from the daily log; it never guesses from partial text and keeps metrics honest.
- **Project gap reviewer**: creates evidence-verification tasks for blank project
  fields; blank values are never treated as confirmed missing components.
- **Wrap-up coach**: scores the recorded habit checks and suggests continuity.

LeetCode and GeeksforGeeks problem entries retain a link, pattern, Brute → Better
→ Optimal notes, and time/space complexity. Problem totals are not inferred from
these entries.
Coding snapshots can be entered in the dashboard and are appended to
`Placement_Prep/coding_profiles.md`.

## Privacy and LLM integration

The server binds to `127.0.0.1`, uses local SQLite, and makes no external API
calls. The `LLMProvider` protocol and `.env` config loader in
`placement_assistant/llm.py` are integration points only; no Groq/OpenAI adapter
is enabled. Selecting a provider without an adapter fails explicitly and makes
no network request. `.env.example` documents configuration names and must not be
copied with real keys into source control.

Live hiring research is not included; the planner explicitly reports this rather
than presenting offline suggestions as current market research.

## Validation

```powershell
py -m unittest discover -s tests -v
```
