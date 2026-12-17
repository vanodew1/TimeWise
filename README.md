# DB-Project
TimeWise, a calendar app for the Database Systems project (PyQt6 + SQL Server). All data is stored and read with SQL.

## 1. Create the database

In SSMS, open and run (F5) these files in order:

1. `sql/01_create_timewise.sql`: the 3NF schema (18 tables, keys, CHECK constraints, 4 views, 2 triggers).
2. `sql/03_sample_data.sql`: the starting rows and sample data. Dates are set around the current week.
3. Optional: `sql/02_verify_timewise.sql` checks the schema.

To start again with fresh sample data, run `USE master; DROP DATABASE TimeWise;` and repeat steps 1 and 2.

You can also do it without SSMS: `python app/setup_db.py` (add `--reset` to drop and rebuild).

## 2. Connection settings

The app connects with ODBC Driver 18 for SQL Server. By default it uses `localhost` and your Windows login. To change that, set environment variables before running:

| Variable | Default | Example |
| --- | --- | --- |
| `TIMEWISE_SERVER` | `localhost` | `localhost\SQLEXPRESS` or `localhost,1433` |
| `TIMEWISE_USER` / `TIMEWISE_PASSWORD` | Windows login | `sa` / your password |
| `TIMEWISE_DATABASE` | `TimeWise` | |
| `TIMEWISE_CONN` | | a full ODBC connection string, used as is |

In Command Prompt, for example: `set TIMEWISE_SERVER=localhost\SQLEXPRESS`

## 3. Run the app

```
pip install -r requirements.txt
python app/main.py
```

## Test logins

Every sample user's password is `TimeWise1!`.

| Role | Email |
| --- | --- |
| Admin | `admin@timewise.com` |
| Power User (Ahmed approved her Edit access) | `sara@example.com` |
| General User | `ali@example.com` |

`hamza@example.com` is suspended and `maryam@example.com` is unverified, so both are refused at login.

## What each part does

- Module 1, Accounts (`app/accounts.py`): register, verify email with a 6-digit code, log in, reset a password, and personal settings (working hours, buffer, days off). Passwords are stored as salted PBKDF2-SHA256 hashes. TimeWise sends no email, so codes are shown on screen.
- Module 2, Events and Tasks (`app/items.py`): the Dashboard week read from `vw_CalendarBlocks`, add/edit/delete events (one-off, daily or weekly series), clash warnings, overloaded days, task details, marking and splitting time blocks.
- Module 3, Auto-scheduling (`app/scheduler.py`, `items.book_task`): finds the earliest free gap before the deadline inside working hours, splitting into blocks of 30 minutes or more if needed. Confirming runs one transaction over CalendarItem, Task and TimeBlock. A clash or a block past the deadline rolls the whole transaction back.
- Modules 4 to 6, Habits, Delegation and Admin (Aiman): `app/aiman_screens.py`. `python aiman_demo.py` opens those ten screens on their own, without logging in. See [AIMAN_DEMO_GUIDE.md](AIMAN_DEMO_GUIDE.md) for her handoff notes and the 3NF changes to the SQL.

## Folders

- `app/`: the app. `main.py` opens the screens and moves between them, and `ui/` holds the 24 Qt Designer screens.
- `sql/`: the SQL Server scripts.
- `erd/`: the ERD submission (report, diagrams, SQL prototype and the checks that keep them in step).

## Tests

The database tests DROP and rebuild `TimeWise` on the server named in `TIMEWISE_TEST_CONN`, so point it at a test server, never one whose data you need. Leave out the `DATABASE` part. Without it, the database tests are skipped.

```
set TIMEWISE_TEST_CONN=DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,14333;UID=sa;PWD={...};TrustServerCertificate=yes
python app/test_scheduler.py
python app/test_accounts.py
python app/test_items.py
python app/test_app.py
python app/test_aiman_screens.py
make -C erd test
```
