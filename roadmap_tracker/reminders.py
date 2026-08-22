"""Reminders: what is due now, what slipped, and what needs a follow-up."""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from .storage import Tracker

FOLLOW_UP_DAYS = 7
STALE_APPLICATION_STATUSES = ("Rejected", "Withdrawn", "Offer", "Closed")


@dataclass
class Reminder:
    kind: str
    priority: str
    due: dt.date | None
    title: str
    detail: str = ""
    reference: dt.date = field(default_factory=dt.date.today)

    @property
    def is_overdue(self) -> bool:
        return self.due is not None and self.due < self.reference


def _task_reminders(tracker: Tracker, today: dt.date) -> list[Reminder]:
    plan = tracker.plan
    current = plan.current_week(today)
    out: list[Reminder] = []

    for row in tracker.tasks():
        if row["status"] in ("Done", "Skipped"):
            continue
        week = plan.week(row["week"])
        if week.end < today:
            out.append(
                Reminder(
                    kind="task-overdue",
                    priority="High",
                    due=week.end,
                    title=f"W{week.week} {row['track']}: {row['title']}",
                    detail=f"{row['progress']}% done, ended {week.end.isoformat()} — reschedule or skip",
                    reference=today,
                )
            )
        elif week.week == current.week:
            out.append(
                Reminder(
                    kind="task-due",
                    priority="Medium" if row["progress"] else "High",
                    due=week.end,
                    title=f"W{week.week} {row['track']}: {row['title']}",
                    detail=f"Definition of done: {row['definition_of_done']}",
                    reference=today,
                )
            )
        elif week.week == current.week + 1:
            out.append(
                Reminder(
                    kind="task-upcoming",
                    priority="Low",
                    due=week.end,
                    title=f"W{week.week} {row['track']}: {row['title']}",
                    detail="Starts next week",
                    reference=today,
                )
            )
    return out


def _my_task_reminders(tracker: Tracker, today: dt.date) -> list[Reminder]:
    """Reminders for the tasks the user declared themselves, driven by their target date."""
    out: list[Reminder] = []
    for row in tracker.my_tasks(include_done=False):
        title = f"My task #{row['id']}: {row['title']}"
        detail = row["detail"] or ""
        if not row["target_date"]:
            out.append(
                Reminder(
                    kind="my-task-no-date",
                    priority="Low",
                    due=None,
                    title=title,
                    detail=detail or "No target date set — give it one",
                    reference=today,
                )
            )
            continue
        due = dt.date.fromisoformat(row["target_date"])
        days_left = (due - today).days
        if days_left < 0:
            out.append(
                Reminder(
                    kind="my-task-overdue",
                    priority="High",
                    due=due,
                    title=title,
                    detail=f"{abs(days_left)} day(s) late ({row['status']}) — {detail}".strip(" —"),
                    reference=today,
                )
            )
        elif days_left <= max(0, int(row["remind_days_before"])):
            out.append(
                Reminder(
                    kind="my-task-due",
                    priority="High" if days_left == 0 or row["priority"] == "High" else "Medium",
                    due=due,
                    title=title,
                    detail=("Due today" if days_left == 0 else f"Due in {days_left} day(s)")
                    + (f" — {detail}" if detail else ""),
                    reference=today,
                )
            )
    return out


def _application_reminders(tracker: Tracker, today: dt.date) -> list[Reminder]:
    plan = tracker.plan
    current = plan.current_week(today)
    out: list[Reminder] = []

    sent_this_week = [
        a for a in tracker.applications_between(current.start, current.end) if a["applied_date"]
    ]
    missing = current.application_target - len(sent_this_week)
    if missing > 0:
        out.append(
            Reminder(
                kind="application-target",
                priority="High" if today >= current.end - dt.timedelta(days=2) else "Medium",
                due=current.end,
                title=f"Send {missing} more application(s) this week",
                detail=f"{len(sent_this_week)}/{current.application_target} logged for week {current.week}",
                reference=today,
            )
        )

    for app in tracker.applications():
        if not app["applied_date"]:
            if app["next_action"]:
                out.append(
                    Reminder(
                        kind="application-next-action",
                        priority="Low",
                        due=None,
                        title=f"{app['company']}: {app['next_action']}",
                        detail=app["notes"] or "",
                        reference=today,
                    )
                )
            continue
        applied = dt.date.fromisoformat(app["applied_date"])
        age = (today - applied).days
        if (
            age >= FOLLOW_UP_DAYS
            and not app["recruiter_screen"]
            and (app["status"] or "") not in STALE_APPLICATION_STATUSES
        ):
            out.append(
                Reminder(
                    kind="application-follow-up",
                    priority="Medium",
                    due=applied + dt.timedelta(days=FOLLOW_UP_DAYS),
                    title=f"Follow up with {app['company']} ({app['role'] or 'role'})",
                    detail=f"Applied {age} days ago, no recruiter screen yet",
                    reference=today,
                )
            )
    return out


def _assessment_reminders(tracker: Tracker, today: dt.date) -> list[Reminder]:
    out: list[Reminder] = []
    for row in tracker.assessments():
        if row["retake_date"] and not row["done"]:
            due = dt.date.fromisoformat(row["retake_date"])
            if due <= today + dt.timedelta(days=7):
                out.append(
                    Reminder(
                        kind="assessment-retake",
                        priority="High" if due <= today else "Medium",
                        due=due,
                        title=f"Retake: {row['kind']} — {row['topic']}",
                        detail=row["fix_action"] or row["weakness"] or "",
                        reference=today,
                    )
                )
    return out


def _german_reminders(tracker: Tracker, today: dt.date) -> list[Reminder]:
    plan = tracker.plan
    current = plan.current_week(today)
    if tracker.german_minutes(today, today) > 0:
        return []
    return [
        Reminder(
            kind="german-daily",
            priority="Medium",
            due=today,
            title=f"German today: {current.german_daily or current.german_task}",
            detail=f"Week goal: {current.german_goal or current.german_task} → {current.german_output}",
            reference=today,
        )
    ]


PRIORITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def reminders(
    tracker: Tracker, today: dt.date | None = None, include_upcoming: bool = True
) -> list[Reminder]:
    today = today or dt.date.today()
    items = (
        _task_reminders(tracker, today)
        + _my_task_reminders(tracker, today)
        + _application_reminders(tracker, today)
        + _assessment_reminders(tracker, today)
        + _german_reminders(tracker, today)
    )
    if not include_upcoming:
        items = [item for item in items if item.kind != "task-upcoming"]
    return sorted(items, key=lambda r: (PRIORITY_ORDER[r.priority], r.due or dt.date.max))


def format_reminders(items: list[Reminder]) -> str:
    if not items:
        return "Nothing due — you are clear for today."
    lines = []
    for item in items:
        due = item.due.isoformat() if item.due else "no date"
        flag = " (OVERDUE)" if item.is_overdue else ""
        lines.append(f"[{item.priority}] {due}{flag} — {item.title}")
        if item.detail:
            lines.append(f"    {item.detail}")
    return "\n".join(lines)


def _ics_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def to_ics(tracker: Tracker, today: dt.date | None = None) -> str:
    """Export week milestones and reminders as an importable calendar."""
    today = today or dt.date.today()
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//roadmap-tracker//EN",
        "CALSCALE:GREGORIAN",
    ]

    def event(start: dt.date, summary: str, description: str) -> None:
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uuid.uuid4()}@roadmap-tracker",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{(start + dt.timedelta(days=1)).strftime('%Y%m%d')}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(description)}",
                "BEGIN:VALARM",
                "TRIGGER:-PT9H",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_ics_escape(summary)}",
                "END:VALARM",
                "END:VEVENT",
            ]
        )

    for week in tracker.plan.weeks:
        phase = tracker.plan.phase_of(week.week)
        event(
            week.start,
            f"W{week.week} start — {week.technical_focus}",
            f"Phase {phase.phase} ({phase.focus})\nProject: {week.project_task}\n"
            f"Assessment: {week.assessment_task}\nApplications: {week.application_target}\n"
            f"German: {week.german_task}",
        )
        event(
            week.end,
            f"W{week.week} review — {week.goal}",
            f"Definition of done: {week.definition_of_done}\nRun: roadmap report week {week.week}",
        )

    for row in tracker.my_tasks(include_done=False):
        if row["target_date"]:
            event(
                dt.date.fromisoformat(row["target_date"]),
                f"[{row['priority']}] My task: {row['title']}",
                f"{row['detail'] or ''}\nStatus: {row['status']}",
            )

    for item in reminders(tracker, today, include_upcoming=False):
        if item.due:
            event(item.due, f"[{item.priority}] {item.title}", item.detail)

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
