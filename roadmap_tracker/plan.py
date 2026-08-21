"""Read-only roadmap definition loaded from `data/plan.yaml`."""

from __future__ import annotations

import datetime as dt
import pathlib
from collections.abc import Iterable
from dataclasses import dataclass, field

import yaml

PACKAGE_ROOT = pathlib.Path(__file__).resolve().parent
DEFAULT_PLAN_PATH = PACKAGE_ROOT.parent / "data" / "plan.yaml"

TRACKS = ("technical", "project", "assessment", "application", "german")


@dataclass(frozen=True)
class Phase:
    phase: int
    weeks: str
    focus: str
    technical_scope: str
    deliverable: str
    application_focus: str
    german_focus: str

    @property
    def week_range(self) -> range:
        first, last = self.weeks.replace("Weeks", "").strip().split("-")
        return range(int(first), int(last) + 1)


@dataclass(frozen=True)
class PlannedTask:
    week: int
    track: str
    title: str
    definition_of_done: str
    target_hours: float


@dataclass(frozen=True)
class Week:
    week: int
    start: dt.date
    end: dt.date
    technical_focus: str
    project_task: str
    assessment_task: str
    application_target: int
    german_task: str
    german_goal: str
    german_daily: str
    german_output: str
    hours: float
    definition_of_done: str
    goal: str

    def tasks(self, hours_by_track: dict[str, float]) -> list[PlannedTask]:
        technical = hours_by_track.get("Technical Build", 10.0)
        return [
            PlannedTask(
                self.week,
                "technical",
                self.technical_focus,
                self.definition_of_done,
                technical / 2,
            ),
            PlannedTask(self.week, "project", self.project_task, self.definition_of_done, technical / 2),
            PlannedTask(
                self.week,
                "assessment",
                self.assessment_task,
                "Assessment completed and weaknesses logged",
                hours_by_track.get("Assessment/Interview", 4.0),
            ),
            PlannedTask(
                self.week,
                "application",
                f"Apply to {self.application_target} targeted roles",
                f"{self.application_target} applications logged",
                hours_by_track.get("Applications", 3.0),
            ),
            PlannedTask(
                self.week,
                "german",
                f"{self.german_task} ({self.german_daily})",
                self.german_output,
                hours_by_track.get("German", 3.0),
            ),
        ]


@dataclass(frozen=True)
class Skill:
    skill: str
    target_level: str
    status: str
    proof_required: str
    priority: str


@dataclass(frozen=True)
class Plan:
    title: str
    objective: str
    kpis: dict[str, str]
    weekly_hours_by_track: dict[str, float]
    phases: list[Phase]
    weeks: list[Week]
    skills: list[Skill]
    applications: list[dict] = field(default_factory=list)

    @property
    def start_date(self) -> dt.date:
        return min(week.start for week in self.weeks)

    @property
    def end_date(self) -> dt.date:
        return max(week.end for week in self.weeks)

    def week(self, number: int) -> Week:
        for week in self.weeks:
            if week.week == number:
                return week
        raise KeyError(f"week {number} is not part of the roadmap")

    def phase_of(self, week_number: int) -> Phase:
        for phase in self.phases:
            if week_number in phase.week_range:
                return phase
        raise KeyError(f"week {week_number} does not belong to any phase")

    def week_for_date(self, day: dt.date) -> Week | None:
        for week in self.weeks:
            if week.start <= day <= week.end:
                return week
        return None

    def current_week(self, today: dt.date | None = None) -> Week:
        """The week containing `today`, clamped to the roadmap boundaries."""
        today = today or dt.date.today()
        found = self.week_for_date(today)
        if found:
            return found
        return self.weeks[0] if today < self.start_date else self.weeks[-1]

    def planned_tasks(self, weeks: Iterable[int] | None = None) -> list[PlannedTask]:
        numbers = set(weeks) if weeks is not None else {w.week for w in self.weeks}
        tasks: list[PlannedTask] = []
        for week in self.weeks:
            if week.week in numbers:
                tasks.extend(week.tasks(self.weekly_hours_by_track))
        return tasks


def _date(value: str | dt.date) -> dt.date:
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value))


def load_plan(path: pathlib.Path | str | None = None) -> Plan:
    path = pathlib.Path(path) if path else DEFAULT_PLAN_PATH
    with pathlib.Path(path).open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    weeks = [
        Week(
            week=int(w["week"]),
            start=_date(w["start"]),
            end=_date(w["end"]),
            technical_focus=w["technical_focus"],
            project_task=w["project_task"],
            assessment_task=w["assessment_task"],
            application_target=int(w["application_target"]),
            german_task=w["german_task"],
            german_goal=w.get("german_goal") or "",
            german_daily=w.get("german_daily") or "",
            german_output=w.get("german_output") or "",
            hours=float(w["hours"]),
            definition_of_done=w["definition_of_done"],
            goal=w["goal"],
        )
        for w in raw["weeks"]
    ]

    return Plan(
        title=raw["title"],
        objective=raw["objective"],
        kpis=dict(raw.get("kpis", {})),
        weekly_hours_by_track={k: float(v) for k, v in raw.get("weekly_hours_by_track", {}).items()},
        phases=[Phase(**p) for p in raw["phases"]],
        weeks=weeks,
        skills=[Skill(**s) for s in raw["skills"]],
        applications=list(raw.get("applications", [])),
    )
