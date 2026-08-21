"""Command line interface: `roadmap <command>`."""

from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import sys

from . import metrics, reports
from .plan import TRACKS, load_plan
from .reminders import format_reminders, reminders, to_ics
from .storage import DEFAULT_DB_PATH, STATUSES, Tracker


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat(value)


def _tracker(args: argparse.Namespace) -> Tracker:
    plan = load_plan(args.plan) if args.plan else None
    return Tracker(db_path=args.db, plan=plan)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="roadmap", description="Track the data platform career roadmap")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite database path")
    parser.add_argument("--plan", default=None, help="Alternative plan.yaml")
    parser.add_argument("--today", type=_date, default=None, help="Override today's date (YYYY-MM-DD)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Overall progress vs schedule")

    week = sub.add_parser("week", help="Show one week's plan and progress")
    week.add_argument("number", nargs="?", type=int)

    done = sub.add_parser("update", help="Update a task's status/progress/notes")
    done.add_argument("week", type=int)
    done.add_argument("track", choices=TRACKS)
    done.add_argument("--status", choices=STATUSES)
    done.add_argument("--progress", type=int)
    done.add_argument("--notes")

    log = sub.add_parser("log", help="Log hours against a track")
    log.add_argument("track", choices=TRACKS)
    log.add_argument("hours", type=float)
    log.add_argument("--day", type=_date)
    log.add_argument("--note", default="")

    german = sub.add_parser("german", help="Log a German study session")
    german.add_argument("minutes", type=int)
    german.add_argument("--activity", default="")
    german.add_argument("--day", type=_date)
    german.add_argument("--note", default="")

    apply_cmd = sub.add_parser("apply", help="Log an application")
    apply_cmd.add_argument("company")
    apply_cmd.add_argument("--role", default="")
    apply_cmd.add_argument("--country", default="")
    apply_cmd.add_argument("--link", default="")
    apply_cmd.add_argument("--date", type=_date, default=None, help="Applied date (default: today)")
    apply_cmd.add_argument("--status", default="Applied")
    apply_cmd.add_argument("--notes", default="")

    stage = sub.add_parser("stage", help="Move an application through the funnel")
    stage.add_argument("app_id", type=int)
    stage.add_argument("stage", choices=["recruiter_screen", "technical", "final", "offer"])
    stage.add_argument("--status", default=None)

    assess = sub.add_parser("assess", help="Log an assessment result")
    assess.add_argument("kind")
    assess.add_argument("topic")
    assess.add_argument("--score", type=float)
    assess.add_argument("--day", type=_date)
    assess.add_argument("--time-limit", default="")
    assess.add_argument("--weakness", default="")
    assess.add_argument("--fix-action", default="")
    assess.add_argument("--retake", type=_date, default=None)

    skill = sub.add_parser("skill", help="Update a skill's status or proof link")
    skill.add_argument("name")
    skill.add_argument("--status")
    skill.add_argument("--proof-link")

    sub.add_parser("applications", help="List applications")
    sub.add_parser("roadmap", help="Print the full roadmap")

    remind = sub.add_parser("remind", help="Show what is due, overdue or needs follow-up")
    remind.add_argument("--no-upcoming", action="store_true")

    report = sub.add_parser("report", help="Generate a markdown report")
    report.add_argument("kind", choices=["week", "status", "roadmap"], default="status", nargs="?")
    report.add_argument("--week", type=int)
    report.add_argument("--out", type=pathlib.Path)

    ics = sub.add_parser("calendar", help="Export milestones and reminders as .ics")
    ics.add_argument("--out", type=pathlib.Path, default=pathlib.Path("roadmap.ics"))

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    today = args.today or dt.date.today()

    with _tracker(args) as tracker:
        if args.command == "status":
            overall = metrics.overall_progress(tracker, today)
            print(f"{overall.plan_title}")
            print(f"Week {overall.current_week}/{overall.weeks_total} · {today.isoformat()}")
            print(f"Progress {overall.actual_progress}% vs expected {overall.expected_progress}% "
                  f"({overall.schedule_delta:+.1f} → {overall.health})")
            print(f"Tasks {overall.tasks_done}/{overall.tasks_total} · hours {overall.logged_hours:.1f}"
                  f"/{overall.planned_hours_to_date:.1f} planned to date")
            print(f"Applications {overall.applications_sent} "
                  f"(target to date {overall.application_target_to_date}) "
                  f"· screens {overall.recruiter_screens} · tech {overall.technical_interviews} "
                  f"· final {overall.final_interviews} · offers {overall.offers}")
            for phase in metrics.phase_progress(tracker):
                print(f"  Phase {phase.phase} {phase.focus:<16} {phase.progress:5.1f}% "
                      f"({phase.weeks_done}/{phase.weeks_total} weeks)")

        elif args.command == "week":
            number = args.number or tracker.plan.current_week(today).week
            wp = metrics.week_progress(tracker, number)
            week = tracker.plan.week(number)
            print(f"Week {number} ({week.start} → {week.end}) — {week.goal}")
            print(f"Progress {wp.progress}% · {wp.status} "
                  f"· apps {wp.applications_sent}/{wp.application_target} "
                  f"· hours {wp.logged_hours:.1f}/{wp.planned_hours:.0f} · German {wp.german_minutes} min")
            for row in tracker.tasks(week=number):
                print(f"  [{row['status']:<11}] {row['progress']:3d}%  {row['track']:<11} {row['title']}")

        elif args.command == "update":
            row = tracker.update_task(args.week, args.track, args.status, args.progress, args.notes)
            print(f"W{row['week']} {row['track']}: {row['status']} ({row['progress']}%)")

        elif args.command == "log":
            tracker.log_time(args.track, args.hours, args.day or today, args.note)
            print(f"Logged {args.hours}h to {args.track} on {(args.day or today).isoformat()}")

        elif args.command == "german":
            tracker.log_german(args.minutes, args.activity, args.day or today, args.note)
            print(f"Logged {args.minutes} min of German on {(args.day or today).isoformat()}")

        elif args.command == "apply":
            app_id = tracker.log_application(
                args.company,
                role=args.role,
                country=args.country,
                link=args.link,
                applied_date=(args.date or today),
                status=args.status,
                notes=args.notes,
            )
            print(f"Application #{app_id} logged for {args.company}")

        elif args.command == "stage":
            fields: dict[str, object] = {args.stage: 1}
            if args.status:
                fields["status"] = args.status
            tracker.update_application(args.app_id, **fields)
            print(f"Application #{args.app_id}: {args.stage} reached")

        elif args.command == "assess":
            assessment_id = tracker.add_assessment(
                args.kind,
                args.topic,
                day=(args.day or today),
                score=args.score,
                time_limit=args.time_limit,
                weakness=args.weakness,
                fix_action=args.fix_action,
                retake_date=args.retake,
                done=1,
            )
            print(f"Assessment #{assessment_id} logged")

        elif args.command == "skill":
            tracker.update_skill(args.name, args.status, args.proof_link)
            print(f"Skill {args.name} updated")

        elif args.command == "applications":
            for app in tracker.applications():
                stages = "".join(
                    letter if app[column] else "·"
                    for letter, column in (
                        ("S", "recruiter_screen"),
                        ("T", "technical"),
                        ("F", "final"),
                        ("O", "offer"),
                    )
                )
                print(f"#{app['id']:<3} {stages}  {app['applied_date'] or '          '}  "
                      f"{app['company']:<22} {app['role'] or '':<34} {app['status'] or ''}")

        elif args.command == "roadmap":
            print(reports.roadmap_report(tracker))

        elif args.command == "remind":
            print(format_reminders(reminders(tracker, today, include_upcoming=not args.no_upcoming)))

        elif args.command == "report":
            if args.kind == "week":
                text = reports.weekly_report(tracker, args.week, today)
            elif args.kind == "roadmap":
                text = reports.roadmap_report(tracker)
            else:
                text = reports.status_report(tracker, today)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(text, encoding="utf-8")
                print(f"wrote {args.out}")
            else:
                print(text)

        elif args.command == "calendar":
            args.out.write_text(to_ics(tracker, today), encoding="utf-8")
            print(f"wrote {args.out} — import it into Google/Outlook/Apple Calendar for reminders")

    return 0


if __name__ == "__main__":
    sys.exit(main())
