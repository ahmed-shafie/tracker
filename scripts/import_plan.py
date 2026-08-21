"""Convert the career plan spreadsheet into `data/plan.yaml`.

Usage:
    python scripts/import_plan.py path/to/data_platform_plan_tracking_with_german.xlsx
"""

from __future__ import annotations

import argparse
import pathlib
import sys

import openpyxl
import yaml


def rows(ws) -> list[tuple]:
    return [r for r in ws.iter_rows(values_only=True)]


def table(ws, header_row: int = 0) -> list[dict]:
    data = rows(ws)
    header = [str(h) for h in data[header_row]]
    out = []
    for raw in data[header_row + 1 :]:
        if all(v is None or str(v).strip() == "" for v in raw):
            continue
        out.append({header[i]: raw[i] for i in range(len(header))})
    return out


def build_plan(path: pathlib.Path) -> dict:
    wb = openpyxl.load_workbook(path, data_only=False)

    dash = rows(wb["Dashboard"])
    kpis = {}
    for row in dash[5:]:
        if row[0] and row[1]:
            kpis[str(row[0])] = str(row[1])
    hours = {}
    for row in dash[5:]:
        if row[6] and row[7]:
            hours[str(row[6])] = float(row[7])

    phases = [
        {
            "phase": int(r["Phase"]),
            "weeks": r["Weeks"],
            "focus": r["Main Focus"],
            "technical_scope": r["Technical Scope"],
            "deliverable": r["Project Deliverable"],
            "application_focus": r["Application Focus"],
            "german_focus": r["German Focus"],
        }
        for r in table(wb["Roadmap"])
    ]

    german = {int(r["Week"]): r for r in table(wb["German Track"])}

    weeks = []
    for r in table(wb["Weekly Plan"]):
        number = int(r["Week"])
        g = german.get(number, {})
        weeks.append(
            {
                "week": number,
                "start": str(r["Start"]),
                "end": str(r["End"]),
                "technical_focus": r["Technical Focus"],
                "project_task": r["Project Task"],
                "assessment_task": r["Assessment Task"],
                "application_target": int(r["Application Target"]),
                "german_task": r["German Task"],
                "german_goal": g.get("Main Language Goal"),
                "german_daily": g.get("Daily Task"),
                "german_output": g.get("Output"),
                "hours": float(r["Hours"]),
                "definition_of_done": r["Definition of Done"],
                "goal": r["Week Goal"],
            }
        )

    skills = [
        {
            "skill": r["Skill"],
            "target_level": r["Target Level"],
            "status": r["Current Status"],
            "proof_required": r["Proof Required"],
            "priority": r["Priority"],
        }
        for r in table(wb["Skill Matrix"])
    ]

    applications = [
        {
            "company": r["Company"],
            "country": r["Country"],
            "role": r["Role"],
            "notes": r["Reason / Notes"],
            "next_action": r["Next Action"],
        }
        for r in table(wb["Application Tracker"])
        if r["Company"]
    ]

    return {
        "title": str(dash[0][0]),
        "objective": str(dash[2][0]),
        "kpis": kpis,
        "weekly_hours_by_track": hours,
        "phases": phases,
        "weeks": weeks,
        "skills": skills,
        "applications": applications,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=pathlib.Path)
    parser.add_argument(
        "--out",
        type=pathlib.Path,
        default=pathlib.Path(__file__).resolve().parents[1] / "data" / "plan.yaml",
    )
    args = parser.parse_args(argv)

    plan = build_plan(args.workbook)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(plan, fh, sort_keys=False, allow_unicode=True, width=100)
    print(f"wrote {args.out} ({len(plan['weeks'])} weeks, {len(plan['phases'])} phases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
