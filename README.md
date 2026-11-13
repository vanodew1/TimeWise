# DB-Project
TimeWise, a calendar app for the Database Systems project (PyQt6 + SQL Server).

## Run the app

```
pip install -r requirements.txt
python app/main.py
```

Log in with any password as `ali@example.com` (General User), `sara@example.com` (Power User) or `admin@timewise.com` (Admin). The screens show sample data and nothing is saved yet. The demo's "now" is Mon 19 Oct 2026, 9 AM, so a task reaches No room when its deadline leaves less time than its duration.

## Folders

- `app/`: the app. `main.py` opens the screens and moves between them, `aiman_screens.py` wires the delegation and Admin screens, and `ui/` holds the 24 Qt Designer screens.
- `erd/`: the ERD submission (report, diagrams, SQL prototype and the checks that keep them in step).

## Delegation and Admin screens

`python app/main.py` opens all 24 screens: log in as Sara for the delegated calendar, or as the Admin for the Admin menu. Aiman's ten delegation and Admin screens live in `app/aiman_screens.py`; `python aiman_demo.py` still opens them on their own, without logging in. See [AIMAN_DEMO_GUIDE.md](AIMAN_DEMO_GUIDE.md) for setup, walkthrough, and handoff details.

## Database

`sql/01_create_timewise.sql` creates the 3NF schema in SQL Server and `sql/02_verify_timewise.sql` checks it. Run both in SSMS. `python -I erd/verify_erd.py` checks that the script matches the ERD and report.

## Tests

```
python app/test_app.py
python app/test_aiman_screens.py
make -C erd test
```
