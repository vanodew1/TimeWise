# DB-Project
TimeWise, a calendar app for the Database Systems project (PyQt6 + SQL Server).

## Run the app

```
pip install -r requirements.txt
python app/main.py
```

Log in with any password as `ali@example.com` (General User), `sara@example.com` (Power User) or `admin@timewise.com` (Admin). The screens show sample data and nothing is saved yet. The demo's "now" is Mon 19 Oct 2026, 9 AM, so a task reaches No room when its deadline leaves less time than its duration.

## Folders

- `app/`: the app. `main.py` opens the screens and moves between them, and `ui/` holds the 24 Qt Designer screens.
- `erd/`: the ERD submission (report, diagrams, SQL prototype and the checks that keep them in step).

## Aiman's standalone interim screens

Run `python aiman_demo.py` for the ten delegation and Admin mockups. They use the shared Designer files but are not yet connected to the base app. See [AIMAN_DEMO_GUIDE.md](AIMAN_DEMO_GUIDE.md) for setup, walkthrough, and handoff details. The SQL Server scripts in `sql/` preserve Aiman's original-report database; the guide identifies differences that must be reconciled with the newer ERD before presenting the combined work.

## Tests

```
python app/test_app.py
make -C erd test
```
