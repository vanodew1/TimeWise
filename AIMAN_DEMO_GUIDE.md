# Aiman's interim handoff

Ten linked delegation and Admin mockups, plus the SQL Server scripts for the 3NF schema. The screens now open inside the base app (`app/main.py`) too; the standalone launcher below still works.

## Run the standalone screens

From this repository's root in Command Prompt:

```bat
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-demo.txt
.venv\Scripts\python.exe aiman_demo.py
```

After setup, double-click `START_AIMAN_DEMO.bat`. The launcher uses the shared `app/ui` Designer files, `app/theme.py`, and `app/icons`; it does not need a nested reference repository. The category button keeps its original `addButton` object name, with Aiman's updated visible label.

The screens show sample content. Actions explain their planned behavior; they do not save data, grant permissions, authenticate a user, or execute a scheduling transaction. The Demo permission menu is a presenter control, not a security mechanism.

## Walkthrough

1. Open Request access. Use Delegation -> Manage requests -> My delegates to show the owner's side of the flow.
2. Use Screens -> Delegation -> Delegated calendar. Editing starts disabled. Use Demo permission -> Edit, click Schedule a task, then Cancel.
3. Use Screens -> Delegation -> Notifications, then Demo home.
4. Open Manage users -> Create Admin -> Cancel. Use Admin -> Working hours -> Cancel, then Admin -> Task categories.

Every assigned screen is also directly reachable from the standalone launcher.

## SQL Server: the 3NF schema

`sql/01_create_timewise.sql` creates the 3NF schema from `erd/ERD_Group_6.pdf`: 18 tables, 18 primary keys, 23 foreign keys, 4 views and 2 triggers. It is the SQL Server version of `erd/prototype/PROTOTYPE_schema.sql`, and `python -I erd/verify_erd.py` fails if their tables, columns, keys or foreign keys differ. It inserts no data, never drops anything, and stops if the database already has tables.

`sql/02_verify_timewise.sql` only reads. It lists the columns, keys and foreign keys, then fails if the counts are wrong or if any column removed for 3NF is still there.

### Replacing the old database

Aiman's first version (from the report on `main`) stored 8 facts that other rows already decide, which is what broke 3NF. They are now worked out instead:

| Removed from the old script | Worked out from |
| --- | --- |
| `AppUser.role` allowing Power | `vw_PowerUser`: anyone with an approved delegation |
| `VerificationCode.expires_at` | 15 minutes after `created_at` |
| `CalendarItem.item_type` | whether the item has an Event or a Task row (`vw_CalendarBlocks` shows it) |
| `EventSeries.owner_id` (and its foreign key) | the owner of the series' events |
| `EventSeries.frequency`, `Habit.frequency` | the weekdays in `SeriesDay` / `HabitDay` (daily = all seven) |
| `Task.status` | `vw_TaskProgress` and the deadline |
| `Notification.message` | the notification's type, item and delegation |

New since the old script: `vw_PowerUser`, `vw_TaskProgress`, a trigger that stops an Admin being a delegate, a trigger that ends a user's delegations when they are suspended or deleted, and the cascades from the design (deleting a calendar item removes its Event/Task row and time blocks; deleting a series or habit removes its weekdays and logs).

The old database is empty, so nothing is lost. In SSMS:

1. Run `USE master; DROP DATABASE TimeWise;`
2. Run `sql/01_create_timewise.sql` (F5).
3. Run `sql/02_verify_timewise.sql`. It ends with "Object counts, foreign keys, triggers and 3NF columns passed."

## Integration with the base app

`app/aiman_screens.py` holds the ten screens' wiring. `aiman_demo.py` at the repo root is a thin launcher for it.

In `app/main.py`, logging in creates `AimanScreens(host=tw)`, and `TimeWise.open_role_screen` calls its `open_screen`. In this mode:

- The base app's menus decide who sees what: Delegation and Notifications for everyone, Delegated calendar for Power Users, the Admin menu for Admins.
- There is no launcher, Screens menu or Demo home. Close and Back shut the screen and leave the Dashboard open.
- Log out and Exit go through the base app and close every window. The next login gets fresh screens.
- Add Event on the delegated calendar opens the base app's event form.

The Demo permission menu stays as a presenter control on the delegated calendar.

## Validation

```bat
.venv\Scripts\python.exe app/test_aiman_screens.py
.venv\Scripts\python.exe app/test_app.py
```

The UI tests run offscreen. The 3NF SQL Server scripts still need a run in SSMS (see above); `erd/verify_erd.py` checks offline that they match the design. No database server, local credentials, `.venv`, or temporary screenshots are included in Git.
