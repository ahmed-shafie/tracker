"""Markdown reports: weekly review, roadmap status, and application funnel."""

from __future__ import annotations

import datetime as dt

from . import metrics
from .reminders import format_reminders, reminders
from .storage import Tracker


def _bar(percent: float, width: int = 20) -> str:
    filled = int(round(width * max(0.0, min(100.0, percent)) / 100))
    return "█" * filled + "·" * (width - filled)


def _due_label(target_date: str | None, today: dt.date) -> str:
    if not target_date:
        return "no date"
    days = (dt.date.fromisoformat(target_date) - today).days
    if days < 0:
        return f"{abs(days)}d late"
    return "today" if days == 0 else f"{days}d"


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def weekly_report(tracker: Tracker, week_number: int | None = None, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    plan = tracker.plan
    number = week_number or plan.current_week(today).week
    week = plan.week(number)
    phase = plan.phase_of(number)
    wp = metrics.week_progress(tracker, number)

    rows = []
    for row in tracker.tasks(week=number):
        rows.append(
            [
                row["track"],
                row["title"],
                row["status"],
                f"{row['progress']}%",
                row["definition_of_done"],
                row["notes"] or "",
            ]
        )

    logged = tracker.hours_by_track(week.start, week.end)
    hours_rows = [
        [track, f"{hours:.1f}"] for track, hours in sorted(logged.items(), key=lambda kv: -kv[1])
    ] or [["—", "0.0"]]

    return f"""# Week {number} report — {week.start.isoformat()} to {week.end.isoformat()}

**Phase {phase.phase}: {phase.focus}** · Week goal: {week.goal}

- Progress: `{_bar(wp.progress)}` {wp.progress}% ({wp.tasks_done}/{wp.tasks_total} tasks closed) — {wp.status}
- Applications: {wp.applications_sent}/{wp.application_target} ({wp.application_rate:.0f}% of target)
- Hours: {wp.logged_hours:.1f} logged / {wp.planned_hours:.0f} planned
- German: {wp.german_minutes} minutes logged ({week.german_goal or week.german_task})

## Tasks
{_table(["Track", "Task", "Status", "Progress", "Definition of done", "Notes"], rows)}

## Hours by track
{_table(["Track", "Hours"], hours_rows)}

## Definition of done for the week
{week.definition_of_done}

## Reminders
```
{format_reminders([r for r in reminders(tracker, today) if r.kind != "task-upcoming"])}
```
"""


def status_report(tracker: Tracker, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    overall = metrics.overall_progress(tracker, today)
    phases = metrics.phase_progress(tracker)
    tracks = metrics.track_progress(tracker)
    weeks = metrics.all_week_progress(tracker)

    phase_rows = [
        [
            f"{p.phase}",
            p.weeks,
            p.focus,
            f"`{_bar(p.progress, 12)}` {p.progress}%",
            f"{p.weeks_done}/{p.weeks_total}",
            p.deliverable,
        ]
        for p in phases
    ]
    track_rows = [[track, f"`{_bar(value, 12)}` {value}%"] for track, value in tracks.items()]
    week_rows = [
        [
            f"{w.week}",
            w.start.isoformat(),
            f"{w.progress}%",
            w.status,
            f"{w.applications_sent}/{w.application_target}",
            f"{w.logged_hours:.1f}/{w.planned_hours:.0f}",
        ]
        for w in weeks
    ]
    my_task_rows = [
        [
            f"#{row['id']}",
            row["title"],
            row["target_date"] or "—",
            row["priority"],
            row["status"],
            _due_label(row["target_date"], today),
        ]
        for row in tracker.my_tasks(include_done=False)
    ] or [["—", "No personal tasks open", "—", "—", "—", "—"]]
    skill_rows = [
        [row["skill"], row["target_level"], row["status"], row["priority"], row["proof_link"] or ""]
        for row in tracker.skills()
    ]

    return f"""# Roadmap status — {overall.plan_title}

_As of {today.isoformat()} · week {overall.current_week}/{overall.weeks_total}_

## Headline
- Actual progress: `{_bar(overall.actual_progress)}` **{overall.actual_progress}%**
- Expected by now: `{_bar(overall.expected_progress)}` {overall.expected_progress}%
- Schedule delta: **{overall.schedule_delta:+.1f} pts → {overall.health}**
- Tasks closed: {overall.tasks_done}/{overall.tasks_total} · weeks completed: {overall.weeks_completed}
- Hours: {overall.logged_hours:.1f} logged / {overall.planned_hours_to_date:.1f} planned to date
- German: {overall.german_minutes} minutes total

## Application funnel
{_table(
    ["Applications", "Target to date", "Recruiter screens", "Technical", "Final", "Offers", "Screen rate"],
    [[
        str(overall.applications_sent),
        str(overall.application_target_to_date),
        str(overall.recruiter_screens),
        str(overall.technical_interviews),
        str(overall.final_interviews),
        str(overall.offers),
        f"{overall.conversion_rate:.0f}%",
    ]],
)}

## My tasks (open)
{_table(["ID", "Task", "Target date", "Priority", "Status", "Due in"], my_task_rows)}

## Phases
{_table(["Phase", "Weeks", "Focus", "Progress", "Weeks done", "Deliverable"], phase_rows)}

## Tracks
{_table(["Track", "Progress"], track_rows)}

## Skill matrix
{_table(["Skill", "Target", "Status", "Priority", "Proof"], skill_rows)}

## Weeks
{_table(["Week", "Start", "Progress", "Status", "Applications", "Hours"], week_rows)}
"""


def roadmap_report(tracker: Tracker) -> str:
    plan = tracker.plan
    rows = [
        [
            f"{p.phase}",
            p.weeks,
            p.focus,
            p.technical_scope,
            p.deliverable,
            p.application_focus,
            p.german_focus,
        ]
        for p in plan.phases
    ]
    week_rows = [
        [
            f"{w.week}",
            f"{w.start.isoformat()} → {w.end.isoformat()}",
            w.technical_focus,
            w.project_task,
            w.assessment_task,
            str(w.application_target),
            w.german_task,
        ]
        for w in plan.weeks
    ]
    return f"""# {plan.title}

{plan.objective}

{_table(["KPI", "Value"], [[k, v] for k, v in plan.kpis.items()])}

## Phases
{_table(["Phase", "Weeks", "Focus", "Technical scope", "Deliverable", "Applications", "German"], rows)}

## Weekly plan
{_table(["Week", "Dates", "Technical", "Project", "Assessment", "Apps", "German"], week_rows)}
"""
