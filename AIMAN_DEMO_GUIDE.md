# Aiman's interim handoff

Ten linked delegation and Admin mockups, plus the SQL Server scripts created and verified on Aiman's laptop. This handoff keeps Ibad's `app/main.py` unchanged; base-app integration remains a separate step.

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

## SQL Server: reconciliation needed before the combined demo

`sql/01_create_timewise.sql` preserves the original-report SQL Server schema that Aiman ran in SSMS: 18 tables, 18 primary keys, 24 foreign keys, and two views. `sql/02_verify_timewise.sql` inspects its columns and relationships and checks object counts and enabled/trusted foreign keys. It does not insert sample data. The creation script never drops existing tables and stops if the database already contains tables.

**This schema matches the report on main at `7498b18`, not the newer normalized report/design introduced on interim-demo in `d79d2f2`.** The handoff branch preserves the newer ERD, glossary, and SQLite prototype without changing them. Their differences must be reconciled as part of Ibad's assigned SQL-versus-ERD review before presenting them together:

| Original SQL delivered here | Newer interim-demo design |
| --- | --- |
| AppUser.role can store Power | Power User follows from approved Delegations; only General/Admin are stored |
| VerificationCode.expires_at is stored | Expiry is derived from created_at |
| CalendarItem.item_type is stored | Type follows from the Event/Task row |
| EventSeries.owner_id and frequency are stored | Owner follows from its Events; weekdays use SeriesDay |
| Task.status is stored | Progress and deadline determine status |
| Habit.frequency is stored | Chosen days use HabitDay |
| Notification.message is stored | Display text is derived from type and related records |
| EventSeries has an owner foreign key: 24 FKs total | Removing EventSeries.owner_id leaves 23 FKs |

The SQL comments deliberately flag this version boundary. Do not run an unreviewed replacement or delete Aiman's existing database to reconcile it. The schema and verification expectations should change together when the group agrees on the current design.

## Integration with Ibad at the end

The base app's `TimeWise.open_role_screen` is the existing integration point. It is intentionally unchanged by this handoff. Use one QApplication and keep an `AimanScreens` instance alive if reusing this controller. Call `open_screen(screen_name)` for one of the ten names in `POWER_SCREENS` and `ADMIN_SCREENS`. Adapt Demo home, parent ownership, close, and logout behavior to the shared navigation; its standalone home is not a substitute for the signed-in dashboard. Keep authorization and role routing in the shared app when integrating.

Review the schema difference above and verify all 24 screens in the combined app before the presentation. The standalone controller currently offers all ten screens to the presenter; it does not enforce role restrictions.

## Validation

```bat
.venv\Scripts\python.exe app/test_aiman_screens.py
.venv\Scripts\python.exe app/test_app.py
```

The UI tests run offscreen. SQL Server execution and object counts were confirmed by Aiman in SSMS before this handoff; the checks are specific to the original schema. No database server, local credentials, `.venv`, or temporary screenshots are included in Git.
