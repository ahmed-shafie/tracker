"""Streamlit dashboard: `streamlit run roadmap_tracker/app.py`."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from roadmap_tracker import metrics, reports
from roadmap_tracker.plan import TRACKS
from roadmap_tracker.reminders import reminders, to_ics
from roadmap_tracker.storage import PRIORITIES, STATUSES, Tracker


@st.cache_resource
def get_tracker() -> Tracker:
    return Tracker()


def main() -> None:
    st.set_page_config(page_title="Roadmap Tracker", page_icon="🗺️", layout="wide")
    tracker = get_tracker()
    plan = tracker.plan
    today = st.sidebar.date_input("Today", value=dt.date.today())
    overall = metrics.overall_progress(tracker, today)

    st.title(plan.title)
    st.caption(plan.objective)

    cols = st.columns(5)
    cols[0].metric("Week", f"{overall.current_week}/{overall.weeks_total}")
    cols[1].metric("Progress", f"{overall.actual_progress}%", f"{overall.schedule_delta:+.1f} vs plan")
    cols[2].metric("Applications", overall.applications_sent, f"target {overall.application_target_to_date}")
    cols[3].metric("Interviews", overall.technical_interviews, f"{overall.recruiter_screens} screens")
    cols[4].metric("Hours logged", f"{overall.logged_hours:.0f}", f"plan {overall.planned_hours_to_date:.0f}")
    st.progress(
        min(1.0, overall.actual_progress / 100),
        text=f"{overall.health} — expected {overall.expected_progress}%",
    )

    open_my_tasks = tracker.my_tasks(include_done=False)
    tab_week, tab_mine, tab_reminders, tab_roadmap, tab_apps, tab_assess, tab_de, tab_skills, tab_reports = (
        st.tabs(
            [
                "This week",
                f"My tasks ({len(open_my_tasks)})",
                "Reminders",
                "Roadmap",
                "Applications",
                "Assessments",
                "German",
                "Skills",
                "Reports",
            ]
        )
    )

    with tab_week:
        number = st.number_input(
            "Week", min_value=1, max_value=len(plan.weeks), value=overall.current_week, step=1
        )
        week = plan.week(int(number))
        wp = metrics.week_progress(tracker, int(number))
        st.write(f"**{week.start} → {week.end}** · Phase {wp.phase} · Goal: {week.goal}")
        st.caption(f"Definition of done: {week.definition_of_done}")
        c1, c2, c3 = st.columns(3)
        c1.metric("Week progress", f"{wp.progress}%", wp.status)
        c2.metric("Applications", f"{wp.applications_sent}/{wp.application_target}")
        c3.metric("German minutes", wp.german_minutes)

        for row in tracker.tasks(week=int(number)):
            with st.expander(f"{row['track']} — {row['title']} ({row['status']}, {row['progress']}%)"):
                st.caption(f"Definition of done: {row['definition_of_done']}")
                status = st.selectbox(
                    "Status", STATUSES, index=STATUSES.index(row["status"]), key=f"s{number}{row['track']}"
                )
                progress = st.slider(
                    "Progress", 0, 100, int(row["progress"]), 5, key=f"p{number}{row['track']}"
                )
                notes = st.text_area("Notes", row["notes"] or "", key=f"n{number}{row['track']}")
                if st.button("Save", key=f"b{number}{row['track']}"):
                    # "Done" always means 100%, matching the CLI, whatever the slider still shows.
                    saved_progress = None if status == "Done" else progress
                    tracker.update_task(int(number), row["track"], status, saved_progress, notes)
                    st.success("Saved")
                    st.rerun()

        st.subheader("Log hours")
        with st.form("log_hours"):
            track = st.selectbox("Track", TRACKS)
            hours = st.number_input("Hours", 0.5, 24.0, 2.0, 0.5)
            note = st.text_input("Note", "")
            if st.form_submit_button("Log"):
                tracker.log_time(track, float(hours), today, note)
                st.success(f"Logged {hours}h to {track}")
                st.rerun()

        st.subheader("Log German study")
        with st.form("log_german"):
            minutes = st.number_input("Minutes", 5, 240, 30, 5)
            activity = st.text_input("Activity", week.german_daily or week.german_task)
            if st.form_submit_button("Log German"):
                tracker.log_german(int(minutes), activity, today)
                st.success(f"Logged {minutes} min")
                st.rerun()

    with tab_mine:
        st.subheader("Add a task")
        with st.form("new_my_task", clear_on_submit=True):
            c1, c2, c3 = st.columns([3, 1, 1])
            title = c1.text_input("Task")
            due = c2.date_input("Target date", value=today + dt.timedelta(days=7))
            priority = c3.selectbox("Priority", PRIORITIES, index=1)
            detail = st.text_input("Detail (optional)")
            c4, c5 = st.columns(2)
            track = c4.selectbox("Track (optional)", ["", *TRACKS])
            remind_days = c5.number_input("Remind days before", 0, 30, 2, 1)
            if st.form_submit_button("Add task"):
                if not title.strip():
                    st.warning("Give the task a title")
                else:
                    tracker.add_my_task(
                        title,
                        target_date=due,
                        priority=priority,
                        detail=detail,
                        track=track,
                        remind_days_before=int(remind_days),
                    )
                    st.rerun()

        st.subheader("Open tasks")
        if not open_my_tasks:
            st.info("No open tasks. Add one above and it will show up in Reminders and the calendar.")
        for row in open_my_tasks:
            due_date = dt.date.fromisoformat(row["target_date"]) if row["target_date"] else None
            days_left = (due_date - today).days if due_date else None
            if days_left is None:
                when = "no target date"
            elif days_left < 0:
                when = f"{abs(days_left)} day(s) late"
            elif days_left == 0:
                when = "due today"
            else:
                when = f"due in {days_left} day(s)"
            label = f"#{row['id']} · {row['title']} — {when} [{row['priority']}, {row['status']}]"
            with st.expander(label, expanded=days_left is not None and days_left <= 0):
                if row["detail"]:
                    st.caption(row["detail"])
                e1, e2, e3 = st.columns(3)
                new_status = e1.selectbox(
                    "Status", STATUSES, index=STATUSES.index(row["status"]), key=f"ms{row['id']}"
                )
                new_due = e2.date_input("Target date", value=due_date or today, key=f"md{row['id']}")
                new_priority = e3.selectbox(
                    "Priority",
                    PRIORITIES,
                    index=PRIORITIES.index(row["priority"]),
                    key=f"mp{row['id']}",
                )
                b1, b2, b3 = st.columns(3)
                if b1.button("Save", key=f"msave{row['id']}"):
                    tracker.update_my_task(
                        int(row["id"]),
                        status=new_status,
                        target_date=new_due,
                        priority=new_priority,
                    )
                    st.rerun()
                if b2.button("Mark done", key=f"mdone{row['id']}"):
                    tracker.complete_my_task(int(row["id"]))
                    st.rerun()
                if b3.button("Delete", key=f"mdel{row['id']}"):
                    tracker.delete_my_task(int(row["id"]))
                    st.rerun()

        finished = [r for r in tracker.my_tasks() if r["status"] in ("Done", "Skipped")]
        if finished:
            with st.expander(f"Finished ({len(finished)})"):
                st.dataframe(
                    pd.DataFrame([dict(r) for r in finished])[
                        ["id", "title", "target_date", "priority", "status", "done_at"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )

    with tab_reminders:
        items = reminders(tracker, today)
        if not items:
            st.success("Nothing due — you are clear for today.")
        for item in items:
            line = f"**{item.title}** — {item.detail}" if item.detail else f"**{item.title}**"
            due = f" _(due {item.due})_" if item.due else ""
            if item.priority == "High" or item.is_overdue:
                st.error(line + due)
            elif item.priority == "Medium":
                st.warning(line + due)
            else:
                st.info(line + due)
        st.download_button("Download calendar (.ics)", to_ics(tracker, today), "roadmap.ics", "text/calendar")

    with tab_roadmap:
        st.dataframe(
            pd.DataFrame([p.__dict__ for p in metrics.phase_progress(tracker)]),
            use_container_width=True,
            hide_index=True,
        )
        weeks_df = pd.DataFrame(
            [
                {
                    "week": w.week,
                    "start": w.start,
                    "phase": w.phase,
                    "goal": w.goal,
                    "progress": w.progress,
                    "status": w.status,
                    "apps": f"{w.applications_sent}/{w.application_target}",
                    "hours": w.logged_hours,
                }
                for w in metrics.all_week_progress(tracker)
            ]
        )
        st.dataframe(weeks_df, use_container_width=True, hide_index=True)
        st.bar_chart(weeks_df.set_index("week")["progress"])

    with tab_apps:
        with st.form("new_app"):
            st.write("Log an application")
            company = st.text_input("Company")
            role = st.text_input("Role")
            country = st.text_input("Country", "Germany")
            link = st.text_input("Link")
            applied = st.date_input("Applied date", value=today)
            if st.form_submit_button("Add") and company:
                tracker.log_application(
                    company, role=role, country=country, link=link, applied_date=applied, status="Applied"
                )
                st.success(f"Added {company}")
                st.rerun()
        apps = pd.DataFrame([dict(row) for row in tracker.applications()])
        if not apps.empty:
            st.dataframe(apps, use_container_width=True, hide_index=True)
            app_id = st.selectbox("Application", apps["id"])
            stage = st.selectbox("Mark stage reached", ["recruiter_screen", "technical", "final", "offer"])
            status = st.text_input("Status", "In Process")
            if st.button("Update funnel"):
                tracker.update_application(int(app_id), **{stage: 1, "status": status})
                st.success("Updated")
                st.rerun()

    with tab_assess:
        with st.form("new_assessment"):
            kind = st.text_input("Type", "SQL mock")
            topic = st.text_input("Topic")
            score = st.number_input("Score", 0.0, 100.0, 0.0, 1.0)
            weakness = st.text_input("Weakness")
            fix_action = st.text_input("Fix action")
            retake = st.date_input("Retake date", value=today + dt.timedelta(days=14))
            if st.form_submit_button("Add assessment") and topic:
                tracker.add_assessment(
                    kind,
                    topic,
                    day=today,
                    score=float(score),
                    weakness=weakness,
                    fix_action=fix_action,
                    retake_date=retake,
                    done=1,
                )
                st.success("Logged")
                st.rerun()
        assessments = pd.DataFrame([dict(row) for row in tracker.assessments()])
        if not assessments.empty:
            st.dataframe(assessments, use_container_width=True, hide_index=True)

    with tab_de:
        german_df = pd.DataFrame(
            [
                {
                    "week": w.week,
                    "goal": plan.week(w.week).german_goal,
                    "task": plan.week(w.week).german_task,
                    "output": plan.week(w.week).german_output,
                    "minutes_logged": w.german_minutes,
                }
                for w in metrics.all_week_progress(tracker)
            ]
        )
        st.dataframe(german_df, use_container_width=True, hide_index=True)

    with tab_skills:
        skills = pd.DataFrame([dict(row) for row in tracker.skills()])
        st.dataframe(skills, use_container_width=True, hide_index=True)
        skill = st.selectbox("Skill", skills["skill"])
        new_status = st.selectbox("Status", ["Planned", "In Progress", "Proven", "Blocked"])
        proof = st.text_input("Proof link")
        if st.button("Update skill"):
            tracker.update_skill(skill, new_status, proof)
            st.success("Updated")
            st.rerun()

    with tab_reports:
        kind = st.radio("Report", ["Status", "This week", "Roadmap"], horizontal=True)
        if kind == "Status":
            text = reports.status_report(tracker, today)
        elif kind == "This week":
            text = reports.weekly_report(tracker, None, today)
        else:
            text = reports.roadmap_report(tracker)
        st.download_button("Download markdown", text, f"{kind.lower().replace(' ', '_')}_report.md")
        st.markdown(text)


main()
