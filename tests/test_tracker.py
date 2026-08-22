from __future__ import annotations

import datetime as dt
import threading

import pytest

from roadmap_tracker import metrics, reports
from roadmap_tracker.plan import TRACKS, load_plan
from roadmap_tracker.reminders import reminders, to_ics
from roadmap_tracker.storage import Tracker


@pytest.fixture()
def tracker(tmp_path) -> Tracker:
    with Tracker(db_path=tmp_path / "test.db") as tracker:
        yield tracker


def test_plan_shape():
    plan = load_plan()
    assert len(plan.weeks) == 24
    assert len(plan.phases) == 6
    assert plan.start_date == dt.date(2026, 8, 24)
    assert plan.phase_of(9).focus == "Data Processing"
    assert plan.week(1).application_target == 3


def test_seed_creates_one_task_per_track_per_week(tracker: Tracker):
    assert len(tracker.tasks()) == 24 * len(TRACKS)
    assert {row["track"] for row in tracker.tasks(week=1)} == set(TRACKS)


def test_seed_is_idempotent(tracker: Tracker):
    tracker.update_task(1, "technical", status="Done", notes="kept")
    tracker.seed()
    row = tracker.tasks(week=1, track="technical")[0]
    assert (row["status"], row["progress"], row["notes"]) == ("Done", 100, "kept")
    assert len(tracker.tasks()) == 24 * len(TRACKS)


def test_progress_derives_status(tracker: Tracker):
    assert tracker.update_task(2, "project", progress=40)["status"] == "In Progress"
    assert tracker.update_task(2, "project", progress=100)["status"] == "Done"
    with pytest.raises(ValueError):
        tracker.update_task(2, "project", progress=140)
    with pytest.raises(ValueError):
        tracker.update_task(2, "project", status="Finished")
    with pytest.raises(KeyError):
        tracker.update_task(99, "project", status="Done")


def test_tracker_is_usable_from_several_threads(tracker: Tracker):
    errors: list[BaseException] = []

    def worker(week: int) -> None:
        try:
            tracker.update_task(week, "technical", status="Done")
            metrics.week_progress(tracker, week)
        except BaseException as exc:  # noqa: BLE001 - surfaced through `errors`
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(week,)) for week in range(1, 6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert all(tracker.tasks(week=week, track="technical")[0]["status"] == "Done" for week in range(1, 6))


def test_week_progress_and_application_rate(tracker: Tracker):
    week = tracker.plan.week(1)
    for track in ("technical", "project"):
        tracker.update_task(1, track, status="Done")
    tracker.log_time("technical", 6, week.start)
    tracker.log_german(30, "A1", week.start)
    tracker.add_application("ACME", role="Data Engineer", applied_date=week.start, status="Applied")

    wp = metrics.week_progress(tracker, 1)
    assert wp.tasks_done == 2
    assert wp.progress == 40.0
    assert wp.applications_sent == 1
    assert round(wp.application_rate) == 33
    assert wp.logged_hours == 6.0
    assert wp.german_minutes == 30


def test_overall_progress_compares_against_schedule(tracker: Tracker):
    plan = tracker.plan
    today = plan.week(6).end
    behind = metrics.overall_progress(tracker, today)
    assert behind.current_week == 6
    assert behind.expected_progress == pytest.approx(25.0, abs=0.5)
    assert behind.actual_progress == 0.0
    assert behind.schedule_delta < 0
    assert behind.health == "Behind"

    for week in range(1, 13):
        for track in TRACKS:
            tracker.update_task(week, track, status="Done")
    ahead = metrics.overall_progress(tracker, today)
    assert ahead.actual_progress == 50.0
    assert ahead.health == "On track"
    assert ahead.weeks_completed == 12


def test_application_funnel_metrics(tracker: Tracker):
    app_id = tracker.add_application("Choco", applied_date=dt.date(2026, 8, 25))
    tracker.update_application(app_id, recruiter_screen=1, technical=1, status="In Process")
    overall = metrics.overall_progress(tracker, dt.date(2026, 9, 1))
    assert (overall.applications_sent, overall.recruiter_screens, overall.technical_interviews) == (1, 1, 1)
    assert overall.conversion_rate == 100.0
    with pytest.raises(ValueError):
        tracker.add_application("X", bogus=1)
    with pytest.raises(KeyError):
        tracker.update_application(999, status="X")


def test_log_application_reuses_seeded_prospect(tracker: Tracker):
    before = len(tracker.applications())
    app_id = tracker.log_application("Choco", applied_date=dt.date(2026, 8, 25), status="Applied")
    assert len(tracker.applications()) == before
    row = [a for a in tracker.applications() if a["id"] == app_id][0]
    assert row["applied_date"] == "2026-08-25"
    assert row["role"] == "Senior Data Platform Engineer"  # seeded value preserved

    new_id = tracker.log_application("Fresh GmbH", applied_date=dt.date(2026, 8, 26))
    assert new_id != app_id and len(tracker.applications()) == before + 1


def test_reminders_cover_overdue_targets_and_follow_ups(tracker: Tracker):
    plan = tracker.plan
    today = plan.week(3).start
    tracker.add_application("Stale Co", applied_date=today - dt.timedelta(days=10), status="Applied")

    items = reminders(tracker, today)
    kinds = {item.kind for item in items}
    assert {"task-overdue", "task-due", "task-upcoming", "application-target", "german-daily"} <= kinds
    assert any(i.kind == "application-follow-up" and "Stale Co" in i.title for i in items)
    assert all(i.priority in ("High", "Medium", "Low") for i in items)
    assert any(i.is_overdue for i in items)

    tracker.log_german(20, "A1", today)
    assert not any(i.kind == "german-daily" for i in reminders(tracker, today))
    assert not any(i.kind == "task-upcoming" for i in reminders(tracker, today, include_upcoming=False))


def test_assessment_retake_reminder(tracker: Tracker):
    today = dt.date(2026, 9, 10)
    tracker.add_assessment(
        "SQL mock", "windows", day=today, score=60, retake_date=today + dt.timedelta(days=3)
    )
    assert any(i.kind == "assessment-retake" for i in reminders(tracker, today))


def test_reports_render(tracker: Tracker):
    today = tracker.plan.week(2).start
    tracker.update_task(2, "german", status="Done")
    weekly = reports.weekly_report(tracker, 2, today)
    assert "Week 2 report" in weekly and "Reminders" in weekly
    status = reports.status_report(tracker, today)
    assert "Roadmap status" in status and "Application funnel" in status
    assert "Weekly plan" in reports.roadmap_report(tracker)


def test_ics_export_is_wellformed(tracker: Tracker):
    ics = to_ics(tracker, tracker.plan.start_date)
    assert ics.startswith("BEGIN:VCALENDAR") and ics.strip().endswith("END:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") >= 48


def test_skills_seeded_and_updatable(tracker: Tracker):
    assert len(tracker.skills()) == 14
    tracker.update_skill("Spark", status="In Progress", proof_link="https://example.com/repo")
    row = [s for s in tracker.skills() if s["skill"] == "Spark"][0]
    assert row["status"] == "In Progress"
    with pytest.raises(KeyError):
        tracker.update_skill("Rust", status="Planned")


def test_my_tasks_lifecycle_and_ordering(tracker: Tracker):
    today = dt.date(2026, 9, 10)
    late = tracker.add_my_task("Finish Iceberg lab", today - dt.timedelta(days=2), priority="High")
    soon = tracker.add_my_task("Update CV", today + dt.timedelta(days=1))
    undated = tracker.add_my_task("Read Databricks docs")

    assert [row["id"] for row in tracker.my_tasks(include_done=False)] == [late, soon, undated]

    row = tracker.update_my_task(soon, status="In Progress", priority="High")
    assert (row["status"], row["priority"]) == ("In Progress", "High")

    done = tracker.complete_my_task(late)
    assert done["status"] == "Done" and done["done_at"]
    assert [r["id"] for r in tracker.my_tasks(include_done=False)] == [soon, undated]
    assert [r["id"] for r in tracker.my_tasks()][-1] == late  # closed tasks sort last

    tracker.delete_my_task(undated)
    assert [r["id"] for r in tracker.my_tasks()] == [soon, late]
    with pytest.raises(KeyError):
        tracker.delete_my_task(undated)
    with pytest.raises(ValueError):
        tracker.add_my_task("bad priority", today, priority="Urgent")


def test_my_task_reminders_follow_the_target_date(tracker: Tracker):
    today = dt.date(2026, 9, 10)
    tracker.add_my_task("Overdue task", today - dt.timedelta(days=3))
    tracker.add_my_task("Due today", today)
    far = tracker.add_my_task("Far away", today + dt.timedelta(days=10), remind_days_before=2)
    tracker.add_my_task("No date")

    items = reminders(tracker, today)
    kinds = {i.kind for i in items}
    assert {"my-task-overdue", "my-task-due", "my-task-no-date"} <= kinds
    overdue = [i for i in items if i.kind == "my-task-overdue"][0]
    assert overdue.priority == "High" and overdue.is_overdue
    assert not any("Far away" in i.title for i in items)  # outside its reminder window

    # inside the window it starts nagging, and a closed task never does
    assert any("Far away" in i.title for i in reminders(tracker, today + dt.timedelta(days=9)))
    tracker.complete_my_task(far)
    assert not any("Far away" in i.title for i in reminders(tracker, today + dt.timedelta(days=9)))

    assert "My task" in reports.status_report(tracker, today)
    assert "My task: Due today" in to_ics(tracker, today)
