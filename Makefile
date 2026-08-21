.PHONY: install lint test dashboard status remind report calendar

install:
	pip install -e ".[dev]"

lint:
	ruff check .

test:
	pytest -q

dashboard:
	streamlit run roadmap_tracker/app.py

status:
	python -m roadmap_tracker.cli status

remind:
	python -m roadmap_tracker.cli remind

report:
	python -m roadmap_tracker.cli report status --out reports/status.md

calendar:
	python -m roadmap_tracker.cli calendar --out reports/roadmap.ics
