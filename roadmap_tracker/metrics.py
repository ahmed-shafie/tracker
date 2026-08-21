"""Progress measurement: how the actual execution compares to the roadmap."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .plan import TRACKS, Plan
from .storage import Tracker

TRACK_TO_HOUR_BUDGET = {
    "technical": "Technical Build",
    "project": "Technical Build",
    "assessment": "Assessment/Interview",
    "application": "Applications",
    "german": "German",
}


@dataclass
class WeekProgress:
    week: int
    start: dt.date
    end: dt.date
    phase: int
    goal: str
    progress: float
    status: str
    tasks_done: int
    tasks_total: int
    progress_by_track: dict[str, float]
    application_target: int
    applications_sent: int
    planned_hours: float
    logged_hours: float
    german_minutes: int

    @property
    def application_rate(self) -> float:
        if self.application_target == 0:
            return 100.0
        return min(100.0, 100.0 * self.applications_sent / self.application_target)


@dataclass
class PhaseProgress:
    phase: int
    focus: str
    weeks: str
    deliverable: str
    progress: float
    weeks_done: int
    weeks_total: int


@dataclass
class OverallProgress:
    plan_title: str
    today: dt.date
    current_week: int
    weeks_elapsed: float
    weeks_total: int
    actual_progress: float
    expected_progress: float
    schedule_delta: float
    weeks_completed: int
    tasks_done: int
    tasks_total: int
    logged_hours: float
    planned_hours_to_date: float
    applications_sent: int
    application_target_to_date: int
    recruiter_screens: int
    technical_interviews: int
    final_interviews: int
    offers: int
    german_minutes: int

    @property
    def health(self) -> str:
        if self.schedule_delta >= 0:
            return "On track"
        if self.schedule_delta >= -10:
            return "Slightly behind"
        return "Behind"

    @property
    def conversion_rate(self) -> float:
        if self.applications_sent == 0:
            return 0.0
        return 100.0 * self.recruiter_screens / self.applications_sent


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 1) if values else 0.0


def week_progress(tracker: Tracker, week_number: int) -> WeekProgress:
    plan: Plan = tracker.plan
    week = plan.week(week_number)
    tasks = tracker.tasks(week=week_number)
    progresses = [float(t["progress"]) for t in tasks]
    done = sum(1 for t in tasks if t["status"] in ("Done", "Skipped"))
    applications = [
        app for app in tracker.applications_between(week.start, week.end) if app["applied_date"]
    ]
    logged = tracker.hours_by_track(week.start, week.end)
    progress = _mean(progresses)

    if done == len(tasks) and tasks:
        status = "Done"
    elif progress > 0:
        status = "In Progress"
    elif dt.date.today() > week.end:
        status = "Missed"
    else:
        status = "Not Started"

    return WeekProgress(
        week=week_number,
        start=week.start,
        end=week.end,
        phase=plan.phase_of(week_number).phase,
        goal=week.goal,
        progress=progress,
        status=status,
        tasks_done=done,
        tasks_total=len(tasks),
        progress_by_track={t["track"]: float(t["progress"]) for t in tasks},
        application_target=week.application_target,
        applications_sent=len(applications),
        planned_hours=week.hours,
        logged_hours=round(sum(logged.values()), 1),
        german_minutes=tracker.german_minutes(week.start, week.end),
    )


def all_week_progress(tracker: Tracker) -> list[WeekProgress]:
    return [week_progress(tracker, week.week) for week in tracker.plan.weeks]


def phase_progress(tracker: Tracker) -> list[PhaseProgress]:
    weeks = {wp.week: wp for wp in all_week_progress(tracker)}
    out = []
    for phase in tracker.plan.phases:
        numbers = list(phase.week_range)
        values = [weeks[n].progress for n in numbers if n in weeks]
        out.append(
            PhaseProgress(
                phase=phase.phase,
                focus=phase.focus,
                weeks=phase.weeks,
                deliverable=phase.deliverable,
                progress=_mean(values),
                weeks_done=sum(1 for n in numbers if n in weeks and weeks[n].status == "Done"),
                weeks_total=len(numbers),
            )
        )
    return out


def weeks_elapsed(plan: Plan, today: dt.date | None = None) -> float:
    today = today or dt.date.today()
    if today < plan.start_date:
        return 0.0
    days = (min(today, plan.end_date) - plan.start_date).days + 1
    return round(min(days / 7, float(len(plan.weeks))), 2)


def overall_progress(tracker: Tracker, today: dt.date | None = None) -> OverallProgress:
    plan = tracker.plan
    today = today or dt.date.today()
    weeks = all_week_progress(tracker)
    elapsed = weeks_elapsed(plan, today)
    expected = round(100.0 * elapsed / len(plan.weeks), 1)
    actual = _mean([w.progress for w in weeks])

    apps = tracker.applications()
    sent = [a for a in apps if a["applied_date"]]
    target_to_date = sum(w.application_target for w in weeks if w.end <= today)
    logged = tracker.hours_by_track()
    tasks = tracker.tasks()

    return OverallProgress(
        plan_title=plan.title,
        today=today,
        current_week=plan.current_week(today).week,
        weeks_elapsed=elapsed,
        weeks_total=len(plan.weeks),
        actual_progress=actual,
        expected_progress=expected,
        schedule_delta=round(actual - expected, 1),
        weeks_completed=sum(1 for w in weeks if w.status == "Done"),
        tasks_done=sum(1 for t in tasks if t["status"] in ("Done", "Skipped")),
        tasks_total=len(tasks),
        logged_hours=round(sum(logged.values()), 1),
        planned_hours_to_date=round(elapsed * float(plan.kpis.get("Hours / Week", 20)), 1),
        applications_sent=len(sent),
        application_target_to_date=target_to_date,
        recruiter_screens=sum(1 for a in apps if a["recruiter_screen"]),
        technical_interviews=sum(1 for a in apps if a["technical"]),
        final_interviews=sum(1 for a in apps if a["final"]),
        offers=sum(1 for a in apps if a["offer"]),
        german_minutes=tracker.german_minutes(plan.start_date, plan.end_date),
    )


def track_progress(tracker: Tracker) -> dict[str, float]:
    """Average progress per track across the whole roadmap."""
    tasks = tracker.tasks()
    return {
        track: _mean([float(t["progress"]) for t in tasks if t["track"] == track]) for track in TRACKS
    }


def skill_progress(tracker: Tracker) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in tracker.skills():
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return counts
