"use strict";

const state = { overview: null, editingHabitId: null, username: "" };
const titles = {
  overview: "Overview",
  tasks: "Tasks",
  problems: "Problem log",
  daily: "Daily plan",
  habits: "Habits",
  profile: "Profile"
};
const localToday = new Date();
const today = `${localToday.getFullYear()}-${String(localToday.getMonth() + 1).padStart(2, "0")}-${String(localToday.getDate()).padStart(2, "0")}`;
const $ = (selector, root = document) => root.querySelector(selector);
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) }
  });
  const payload = await response.json();
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/api/auth/")) showAuthScreen(false, "");
    throw new Error(payload.error || `Request failed (${response.status}).`);
  }
  return payload;
}

function notify(message, error = false) {
  const node = $("#notice");
  node.textContent = message;
  node.classList.toggle("error", error);
  node.classList.toggle("visible", Boolean(message));
  if (message) window.setTimeout(() => node.classList.remove("visible"), 6000);
}

function showView(name) {
  document.querySelectorAll(".view").forEach((view) => view.classList.toggle("active", view.id === `view-${name}`));
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
  $("#page-title").textContent = titles[name] || titles.overview;
}

function renderStats(data) {
  const stats = [
    ["LeetCode solved", data.leetcode["Total solved"] || "—", "Platform count · not independent-solve count"],
    ["LeetCode rating", data.leetcode["Contest rating"] || "—", "Latest recorded snapshot"],
    ["Codeforces rating", data.codeforces["Current rating"] || "—", `${data.codeforces["Contests played"] || "—"} contests recorded`],
    ["Projects tracked", String(data.projects.length), "Build evidence, not just stack keywords"]
  ];
  const grid = $("#stats-grid");
  grid.replaceChildren();
  for (const [label, value, note] of stats) {
    const card = el("article", "stat-card");
    card.append(el("p", "eyebrow", label), el("strong", "stat-value", value), el("small", "muted", note));
    grid.append(card);
  }
}

function renderTasks(tasks, target) {
  target.replaceChildren();
  if (!tasks.length) {
    target.append(el("p", "empty-state", "No tasks yet. Add one to start building your plan."));
    return;
  }
  for (const task of tasks) {
    const row = el("div", "task-row");
    const content = el("div", "task-content");
    const title = el("strong", "task-title", task.title);
    if (task.status === "done") title.classList.add("completed");
    content.append(title);
    const metadata = [task.priority, task.status.replace("_", " "), task.due_date].filter(Boolean).join(" · ");
    content.append(el("small", "muted", metadata));
    if (task.notes) content.append(el("small", "task-note", task.notes));
    const status = document.createElement("select");
    status.className = "status-select";
    for (const value of ["pending", "in_progress", "blocked", "done"]) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value.replace("_", " ");
      option.selected = task.status === value;
      status.append(option);
    }
    status.setAttribute("aria-label", `Status for ${task.title}`);
    status.addEventListener("change", async () => {
      try {
        await request(`/api/tasks/${task.id}`, { method: "POST", body: JSON.stringify({ status: status.value }) });
        await load();
        notify("Task status saved to your local tracker.");
      } catch (error) {
        notify(error.message, true);
      }
    });
    row.append(content, status);
    target.append(row);
  }
}

function renderDeadlines(deadlines) {
  const target = $("#overview-deadlines");
  target.replaceChildren();
  for (const item of deadlines.slice(0, 5)) {
    const row = el("div", "deadline-row");
    row.append(el("strong", "", item["Deadline / exam"]), el("small", "muted", item.Date));
    target.append(row);
  }
  if (!deadlines.length) target.append(el("p", "empty-state", "No academic dates are recorded."));
}

function renderProjects(projects) {
  const target = $("#project-list");
  target.replaceChildren();
  for (const project of projects) {
    const item = el("div", "project-row");
    const main = el("div");
    main.append(el("strong", "", project.Project));
    main.append(el("small", "muted", project.Status || "Status not recorded"));
    item.append(main, el("span", "project-stack", project.Stack || "Stack not recorded"));
    target.append(item);
  }
}

function renderProblems(problems) {
  const target = $("#problem-list");
  target.replaceChildren();
  if (!problems.length) {
    target.append(el("p", "empty-state", "No problem records yet. Log a problem with its approaches and complexity."));
    return;
  }
  for (const problem of problems) {
    const card = el("article", "problem-card");
    const heading = el("div", "problem-heading");
    const name = el("div");
    name.append(el("strong", "", problem.title), el("small", "muted", `${problem.platform}${problem.pattern ? ` · ${problem.pattern}` : ""}`));
    const link = el("a", "text-button", "Open problem ↗");
    link.href = problem.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    heading.append(name, link);
    card.append(heading);
    const approaches = el("div", "approaches");
    for (const [label, key] of [["Brute", "brute"], ["Better", "better"], ["Optimal", "optimal"]]) {
      const approach = el("div", "approach-card");
      approach.append(el("span", "approach-label", label));
      approach.append(el("p", "", problem[`${key}_notes`] || "Not recorded"));
      const complexity = [problem[`${key}_time`], problem[`${key}_space`]].filter(Boolean).join(" time · ");
      approach.append(el("small", "muted", complexity ? `${complexity} space` : "Complexity not recorded"));
      approaches.append(approach);
    }
    card.append(approaches);
    target.append(card);
  }
}

function renderHabits(habits, checks = {}) {
  const target = $("#habit-list");
  target.replaceChildren();
  for (const habit of habits) {
    const name = typeof habit === "string" ? habit : habit.name;
    const label = el("label", "habit-check");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = `habit:${name}`;
    input.checked = Boolean(checks[name]);
    label.append(input, el("span", "", name));
    if (typeof habit !== "string" && habit.target) label.append(el("small", "habit-target", habit.target));
    target.append(label);
  }
  if (!habits.length) target.append(el("p", "empty-state", "Add your daily habits in Placement_Prep/profile.md."));
}

function renderHabitManager(habits) {
  const target = $("#habit-manager");
  target.replaceChildren();
  for (const habit of habits) {
    const row = el("div", `task-row${habit.active ? "" : " habit-archived"}`);
    const details = el("div", "task-content");
    details.append(el("strong", "task-title", habit.name));
    details.append(el("small", "muted", `${habit.active ? "Active" : "Archived"}${habit.target ? ` · ${habit.target}` : ""}`));
    row.append(details);
    if (habit.active) {
      const actions = el("div", "habit-actions");
      const edit = el("button", "button button-outline", "Edit");
      edit.type = "button";
      edit.addEventListener("click", () => {
        state.editingHabitId = habit.id;
        const form = $("#habit-form");
        form.elements.namedItem("name").value = habit.name;
        form.elements.namedItem("target").value = habit.target;
        $("#habit-form-title").textContent = "Edit habit";
        $("#habit-save-button").textContent = "Update habit";
        $("#habit-cancel-button").hidden = false;
        showView("habits");
        form.elements.namedItem("name").focus();
      });
      const archive = el("button", "button button-outline", "Archive");
      archive.type = "button";
      archive.addEventListener("click", async () => {
        try {
          await request(`/api/habits/${habit.id}`, { method: "DELETE" });
          await load();
          notify("Habit archived. Previous check-ins are preserved.");
        } catch (error) {
          notify(error.message, true);
        }
      });
      actions.append(edit, archive);
      row.append(actions);
    } else {
      const restore = el("button", "button button-outline", "Restore");
      restore.type = "button";
      restore.addEventListener("click", async () => {
        try {
          await request(`/api/habits/${habit.id}/restore`, { method: "POST", body: "{}" });
          await load();
          notify("Habit restored to your daily check-ins.");
        } catch (error) {
          notify(error.message, true);
        }
      });
      row.append(restore);
    }
    target.append(row);
  }
  if (!habits.length) target.append(el("p", "empty-state", "No habits yet. Add one to start daily check-ins."));
}

function renderProfile(data) {
  $("#profile-username").textContent = `Signed in as ${state.username}`;
  const profile = data.profile;
  const cards = [
    ["Name", profile.Name],
    ["College", profile.College],
    ["Branch / major", profile["Branch / major"]],
    ["Graduation year", profile["Graduation year"]],
    ["Placement target", profile["Placement date / season"]],
    ["Daily study hours", profile["Daily study hours available"]],
    ["Target companies", data.target_companies],
    ["Target roles", data.target_roles],
    ["Preparation focus", data.preparation_focus],
    ["LeetCode baseline", `${data.leetcode["Total solved"] || "Not recorded"} solved · ${data.leetcode.Easy || "—"} Easy / ${data.leetcode.Medium || "—"} Medium / ${data.leetcode.Hard || "—"} Hard · rating ${data.leetcode["Contest rating"] || "—"}`],
    ["Codeforces baseline", `Rating ${data.codeforces["Current rating"] || "Not recorded"} · ${data.codeforces["Contests played"] || "—"} contests`]
  ];
  const target = $("#profile-details");
  target.replaceChildren();
  for (const [label, value] of cards) {
    const card = el("div", "profile-item");
    card.append(el("span", "eyebrow", label), el("p", "", value || "Not recorded"));
    target.append(card);
  }
}

function fillDaily(log = {}) {
  const form = $("#daily-form");
  for (const key of ["placement_task", "academic_task", "microstudy", "problems_solved", "code_written", "completed_tasks", "notes", "progress_summary", "tomorrow_focus"]) {
    form.elements.namedItem(key).value = log[key] || "";
  }
  renderHabits(state.overview?.habits || [], log.habit_checks || {});
}

async function loadDaily() {
  const result = await request(`/api/daily/${$("#daily-date").value}`);
  fillDaily(result.daily || {});
}

async function load() {
  const data = await request("/api/overview");
  state.overview = data;
  renderStats(data);
  renderTasks(data.tasks.filter((task) => task.status !== "done").slice(0, 5), $("#overview-tasks"));
  renderTasks(data.tasks, $("#task-list"));
  renderDeadlines(data.deadlines);
  renderProjects(data.projects);
  renderProblems(data.problems);
  renderHabits(data.habits);
  const habits = await request("/api/habits");
  renderHabitManager(habits.habits);
  renderProfile(data);
  if (!$("#daily-date").value) $("#daily-date").value = today;
  if (!$("#coding-date").value) $("#coding-date").value = today;
  await loadDaily();
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function dailyValues() {
  const values = formValues($("#daily-form"));
  const checks = {};
  $("#habit-list").querySelectorAll('input[type="checkbox"]').forEach((input) => {
    checks[input.name.slice("habit:".length)] = input.checked;
  });
  return { ...values, date: $("#daily-date").value, habit_checks: checks };
}

async function runAgent(name, payload = {}) {
  return request(`/api/agents/${name}`, { method: "POST", body: JSON.stringify(payload) });
}

$("#today-label").textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }).toUpperCase();
document.querySelectorAll(".nav-item").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
document.querySelectorAll("[data-go]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.go)));
$("#refresh-button").addEventListener("click", () => load().then(() => notify("Workspace refreshed.")).catch((error) => notify(error.message, true)));

$("#task-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await request("/api/tasks", { method: "POST", body: JSON.stringify(formValues(event.currentTarget)) });
    event.currentTarget.reset();
    await load();
    notify("Task added to SQLite and Tasks/master.md.");
  } catch (error) {
    notify(error.message, true);
  }
});

$("#problem-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await request("/api/problems", { method: "POST", body: JSON.stringify(formValues(event.currentTarget)) });
    event.currentTarget.reset();
    await load();
    notify("Problem and Brute → Better → Optimal notes saved locally.");
  } catch (error) {
    notify(error.message, true);
  }
});

$("#coding-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await request("/api/coding-snapshots", {
      method: "POST",
      body: JSON.stringify(formValues(event.currentTarget))
    });
    event.currentTarget.reset();
    $("#coding-date").value = today;
    await load();
    notify("Coding snapshot saved to SQLite and Placement_Prep/coding_profiles.md.");
  } catch (error) {
    notify(error.message, true);
  }
});

$("#daily-start-button").addEventListener("click", async () => {
  try {
    const { result } = await runAgent("daily-planner", { date: $("#daily-date").value });
    const current = dailyValues();
    fillDaily({ ...current, ...result, habit_checks: current.habit_checks });
    notify(`Plan ready. ${result.market_research}`);
  } catch (error) {
    notify(error.message, true);
  }
});

$("#start-button").addEventListener("click", async () => {
  showView("daily");
  try {
    const { result } = await runAgent("daily-planner", { date: $("#daily-date").value || today });
    fillDaily({ ...result, habit_checks: {} });
    notify(`Plan ready. ${result.market_research}`);
  } catch (error) {
    notify(error.message, true);
  }
});

$("#wrap-up-button").addEventListener("click", async () => {
  try {
    const values = dailyValues();
    await request("/api/daily", { method: "POST", body: JSON.stringify(values) });
    const sync = await runAgent("progress-sync", { date: values.date });
    const { result } = await runAgent("daily-wrap-up", { date: values.date });
    const form = $("#daily-form");
    form.elements.namedItem("progress_summary").value = result.progress_summary;
    form.elements.namedItem("tomorrow_focus").value = result.tomorrow_focus;
    notify(`Habit score ${result.habit_compliance}. ${sync.result.feedback} Save to persist wrap-up.`);
  } catch (error) {
    notify(error.message, true);
  }
});

$("#daily-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await request("/api/daily", { method: "POST", body: JSON.stringify(dailyValues()) });
    notify(result.markdown_warning || "Daily note saved to SQLite and Daily_Notes.");
  } catch (error) {
    notify(error.message, true);
  }
});

$("#habit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = formValues(form);
  const editingId = state.editingHabitId;
  try {
    await request(editingId ? `/api/habits/${editingId}` : "/api/habits", {
      method: "POST",
      body: JSON.stringify(values)
    });
    resetHabitForm();
    await load();
    notify(editingId ? "Habit updated." : "Habit added to your daily check-ins.");
  } catch (error) {
    notify(error.message, true);
  }
});

function resetHabitForm() {
  state.editingHabitId = null;
  $("#habit-form").reset();
  $("#habit-form-title").textContent = "Add a habit";
  $("#habit-save-button").textContent = "Save habit";
  $("#habit-cancel-button").hidden = true;
}

$("#habit-cancel-button").addEventListener("click", resetHabitForm);
$("#daily-date").addEventListener("change", () => loadDaily().catch((error) => notify(error.message, true)));
$("#gap-review-button").addEventListener("click", async () => {
  try {
    const { result } = await runAgent("project-gap-review");
    await load();
    const taskCount = result.verification_tasks.length;
    notify(`${taskCount} project verification task(s) recorded. Blank features were not assumed missing.`);
  } catch (error) {
    notify(error.message, true);
  }
});

function showAuthScreen(setupRequired, message) {
  $("#app-shell").classList.add("hidden");
  $("#auth-screen").classList.remove("hidden");
  $("#setup-form").hidden = !setupRequired;
  $("#login-form").hidden = setupRequired;
  $("#auth-title").textContent = setupRequired ? "Set up your account" : "Welcome back";
  $("#auth-eyebrow").textContent = setupRequired ? "FIRST-TIME SETUP" : "PRIVATE WORKSPACE";
  $("#auth-copy").textContent = setupRequired
    ? "Create your local sign-in. Your password is never sent to an external service."
    : "Sign in to your local placement workspace.";
  $("#auth-error").textContent = message;
}

async function enterWorkspace(username) {
  state.username = username || "";
  $("#signed-in-user").textContent = state.username;
  $("#auth-screen").classList.add("hidden");
  $("#app-shell").classList.remove("hidden");
  await load();
}

async function initializeAuth() {
  try {
    const session = await request("/api/session");
    if (session.authenticated) {
      await enterWorkspace(session.username);
      return;
    }
    const bootstrap = await request("/api/bootstrap");
    showAuthScreen(bootstrap.setup_required, "");
    if (bootstrap.setup_required) {
      $("#setup-form").elements.namedItem("username").value = bootstrap.profile_name || "";
    }
  } catch (error) {
    showAuthScreen(false, `Could not connect to the local assistant: ${error.message}`);
  }
}

$("#setup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await request("/api/auth/setup", {
      method: "POST",
      body: JSON.stringify(formValues(event.currentTarget))
    });
    event.currentTarget.reset();
    await enterWorkspace(result.username);
  } catch (error) {
    $("#auth-error").textContent = error.message;
  }
});

$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(formValues(event.currentTarget))
    });
    event.currentTarget.reset();
    await enterWorkspace(result.username);
  } catch (error) {
    $("#auth-error").textContent = error.message;
  }
});

$("#logout-button").addEventListener("click", async () => {
  try {
    await request("/api/auth/logout", { method: "POST", body: "{}" });
    state.username = "";
    showAuthScreen(false, "");
    $("#login-form").reset();
    $("#login-form").elements.namedItem("username").focus();
  } catch (error) {
    notify(error.message, true);
  }
});

initializeAuth();
