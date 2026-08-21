from __future__ import annotations

from roadmap_tracker.cli import main


def run(capsys, tmp_path, *args: str) -> str:
    assert main(["--db", str(tmp_path / "cli.db"), "--today", "2026-09-08", *args]) == 0
    return capsys.readouterr().out


def test_status_and_week(capsys, tmp_path):
    out = run(capsys, tmp_path, "status")
    assert "Week 3/24" in out and "Phase 1" in out
    assert "Week 3" in run(capsys, tmp_path, "week")
    assert "Week 1" in run(capsys, tmp_path, "week", "1")


def test_update_log_and_report_flow(capsys, tmp_path):
    assert "Done (100%)" in run(capsys, tmp_path, "update", "3", "technical", "--status", "Done")
    assert "Logged 3.0h" in run(capsys, tmp_path, "log", "technical", "3")
    assert "Logged 25 min" in run(capsys, tmp_path, "german", "25", "--activity", "A1")
    assert "logged for GFT" in run(capsys, tmp_path, "apply", "GFT", "--role", "Senior DPE")
    assert "recruiter_screen reached" in run(capsys, tmp_path, "stage", "1", "recruiter_screen")
    assert "Assessment #1 logged" in run(capsys, tmp_path, "assess", "SQL mock", "joins", "--score", "70")
    assert "Skill Spark updated" in run(capsys, tmp_path, "skill", "Spark", "--status", "In Progress")
    assert "GFT" in run(capsys, tmp_path, "applications")
    assert "Roadmap status" in run(capsys, tmp_path, "report", "status")
    assert "Week 3 report" in run(capsys, tmp_path, "report", "week", "--week", "3")


def test_remind_and_calendar(capsys, tmp_path):
    assert "[High]" in run(capsys, tmp_path, "remind")
    out = run(capsys, tmp_path, "calendar", "--out", str(tmp_path / "roadmap.ics"))
    assert "wrote" in out and (tmp_path / "roadmap.ics").read_text().startswith("BEGIN:VCALENDAR")


def test_report_written_to_file(capsys, tmp_path):
    target = tmp_path / "out" / "status.md"
    run(capsys, tmp_path, "report", "status", "--out", str(target))
    assert "Roadmap status" in target.read_text()
