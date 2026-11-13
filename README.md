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

## Tests

```
python app/test_app.py
make -C erd test
```
