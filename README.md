# Roadmap Tracker

Task, job-application and roadmap tracker for the **Data Platform Career Plan (24 weeks + German track)**.
The plan itself comes from `data/plan.yaml` (generated from the original spreadsheet); everything you *do*
against the plan lives in a local SQLite database, so the roadmap stays the source of truth and your
execution is measured against it.

What it gives you:

- **Roadmap** — 6 phases / 24 weeks, imported exactly as planned (technical, project, assessment,
  application and German tracks per week).
- **Task tracking** — 5 tasks per week (120 total) with status, progress %, notes and definition of done.
- **My tasks** — your own tasks (outside the plan) with a target date, priority and status; each one
  reminds you from `remind_days_before` until it is done, and lands in the calendar export.
- **Job tracking** — application funnel (applied → recruiter screen → technical → final → offer) with
  weekly application targets.
- **Reminders** — what's due this week, what slipped, application follow-ups after 7 silent days,
  assessment retakes, and the daily German nudge. Exportable as `.ics` with alarms.
- **Reports** — markdown weekly review, roadmap status (progress vs schedule), and the full roadmap.
- **Measurement** — actual progress vs *expected* progress for today's date, so you always know whether
  you are ahead or behind, per phase and per track.

## Install

```bash
pip install -e ".[dev]"     # or: make install
```

## CLI

```bash
roadmap status                      # progress vs schedule, phase breakdown, funnel
roadmap week                        # current week's tasks (or: roadmap week 7)
roadmap update 3 technical --status Done
roadmap update 3 project --progress 60 --notes "validator done, logs pending"
roadmap todo add "Rebuild CV" --due 2026-09-20 --priority High --remind-days 3
roadmap todo list                   # open tasks with days left / days late (--all includes done)
roadmap todo edit 1 --status "In Progress" --due 2026-09-25
roadmap todo done 1                 # or: roadmap todo rm 1
roadmap log technical 2.5           # log hours
roadmap german 30 --activity "A1 basics"
roadmap apply "Choco" --role "Senior Data Platform Engineer" --country Germany
roadmap stage 2 recruiter_screen    # move application #2 through the funnel
roadmap assess "SQL mock" "window functions" --score 70 --weakness "SCD2" --retake 2026-10-05
roadmap skill Spark --status "In Progress" --proof-link https://github.com/...
roadmap remind                      # what to do now
roadmap report status --out reports/status.md
roadmap report week --week 3
roadmap calendar --out reports/roadmap.ics
```

Tracks are `technical`, `project`, `assessment`, `application`, `german`. Statuses are
`Not Started`, `In Progress`, `Done`, `Blocked`, `Skipped`. `--progress` alone infers the status
(0 → Not Started, 1-99 → In Progress, 100 → Done).

The database lives at `~/.roadmap_tracker/tracker.db`; override with `--db`. Any date-sensitive command
accepts `--today YYYY-MM-DD`, which is handy for reviewing a past week.

## Dashboard

```bash
make dashboard        # streamlit run roadmap_tracker/app.py
```

Tabs: this week (update tasks, log hours/German), my tasks (add/edit/close your own tasks with target
dates), reminders (+ `.ics` download), roadmap, applications, assessments, German track, skills and
reports.

## Reminders on a schedule

`scripts/daily_reminder.sh` prints (and optionally mails) the current reminders — point cron at it:

```cron
0 8 * * * /path/to/tracker/scripts/daily_reminder.sh >> ~/.roadmap_tracker/reminders.log 2>&1
```

For phone/desktop notifications instead, export the calendar and import it once per phase:
`roadmap calendar --out roadmap.ics` (week start, week review and every open reminder, each with a
9-hours-before alarm).

## How progress is measured

- **Week progress** = mean progress % of that week's 5 tasks. A week is `Done` when all 5 tasks are
  `Done`/`Skipped`, `Missed` when it ended untouched.
- **Phase progress** = mean of its 4 week progresses.
- **Expected progress** = elapsed weeks ÷ 24, from the plan start date (2026-08-24).
- **Schedule delta** = actual − expected → `On track` (≥ 0), `Slightly behind` (≥ −10), `Behind`.
- **Funnel** counts applications with an applied date and each stage flag; screen rate = screens ÷ applied.
- **Hours** compare logged time per track against the plan's 20 h/week split
  (technical 10, assessment 4, applications 3, German 3).

## Re-importing the plan

If the spreadsheet changes, regenerate the plan and re-seed (existing task state is preserved):

```bash
python scripts/import_plan.py path/to/data_platform_plan_tracking_with_german.xlsx
```

## Development

```bash
make lint    # ruff
make test    # pytest
```
