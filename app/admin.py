"""Module 6, Admin setup: manage users, create an Admin, default working hours, task categories.

Every function takes an open connection (db.connect()) and the logged-in `user`, reads or saves
through SQL, and starts by checking in the database that the user is an active Admin, so a lower
role is refused here and not only by the menus. A problem the user can fix raises AdminError
with the message to show them, and nothing is saved.
"""
import re

import accounts
import db

# The colours the Categories screen offers, by the name shown to the Admin.
COLOURS = {"Blue": "#4F7BD9", "Green": "#3FA67A", "Orange": "#D9822B", "Purple": "#8E6CC9",
           "Red": "#C9566E", "Grey": "#9AA0A6"}
HEX_COLOUR = re.compile(r"^#[0-9A-Fa-f]{6}$")
ACTIONS = {"suspend": ("Active", "Suspended"), "reactivate": ("Suspended", "Active"),
           "delete": (None, "Deleted")}


class AdminError(Exception):
    """A change that can't be made. The message says why; nothing was saved."""


def check_admin(conn, user):
    """Refuses anyone who is not an Active Admin in the database right now."""
    row = db.one(conn, "SELECT 1 FROM dbo.AppUser WHERE user_id = ? AND role = 'Admin' AND status = 'Active'",
                 user.user_id)
    if row is None:
        raise AdminError("Only an Admin can do that.")


def like(text):
    """A LIKE pattern that finds `text` anywhere, treating % and _ as ordinary characters."""
    return "%" + re.sub(r"([\\%_\[])", r"\\\1", text.strip()) + "%"


# ----- Manage users

def role_label(role, is_power):
    return "Admin" if role == "Admin" else ("Power User" if is_power else "General User")


@db.friendly_errors(AdminError)
def list_users(conn, user, search="", role="All roles", status="Any status"):
    """Accounts as (user_id, name, email, role, status), filtered by a search for name, email or
    user ID, a role (Admin, Power User or General User) and a status. Role comes from vw_PowerUser."""
    check_admin(conn, user)
    search = search.strip()
    wanted_id = search.lstrip("Uu")
    rows = db.rows(conn, """
        SELECT user_id, full_name, email, role_label, status FROM (
            SELECT u.user_id, u.full_name, u.email, u.status,
                   CASE WHEN u.role = 'Admin' THEN 'Admin'
                        WHEN p.user_id IS NOT NULL THEN 'Power User' ELSE 'General User' END AS role_label
            FROM dbo.AppUser AS u LEFT JOIN dbo.vw_PowerUser AS p ON p.user_id = u.user_id) AS x
        WHERE (? = '' OR full_name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\'
               OR CAST(user_id AS varchar(10)) = ?)
          AND (? = 'All roles' OR role_label = ?)
          AND (? = 'Any status' OR status = ?)
        ORDER BY user_id""", search, like(search), like(search), wanted_id, role, role, status, status)
    return [tuple(r) for r in rows]


@db.friendly_errors(AdminError)
def change_status(conn, user, target_id, action):
    """Suspend an Active account, reactivate a Suspended one, or mark any account Deleted.
    Deleting keeps the account and its history. The database then ends the account's delegations
    (trg_UserStatusEndsDelegations). Returns the new status."""
    check_admin(conn, user)
    if action not in ACTIONS:
        raise AdminError("Choose Suspend, Reactivate or Delete.")
    needed, new_status = ACTIONS[action]
    if target_id == user.user_id:
        raise AdminError("You can't change your own account. Ask another Admin.")
    with db.transaction(conn) as cur:
        row = cur.execute("SELECT status FROM dbo.AppUser WITH (UPDLOCK, HOLDLOCK) WHERE user_id = ?",
                          target_id).fetchone()
        if row is None:
            raise AdminError("That account no longer exists.")
        if row.status == "Deleted":
            raise AdminError("That account is already deleted.")
        if needed is not None and row.status != needed:
            raise AdminError(f"Only a{'n' if needed == 'Active' else ''} {needed} account can be "
                             f"{'suspended' if action == 'suspend' else 'reactivated'}. "
                             f"This one is {row.status}.")
        cur.execute("UPDATE dbo.AppUser SET status = ? WHERE user_id = ?", new_status, target_id)
    return new_status


@db.friendly_errors(AdminError)
def create_admin(conn, user, name, email, temp_password):
    """Makes an Active Admin account with a temporary password. Only an Admin can do this."""
    check_admin(conn, user)
    name, email = name.strip(), accounts.clean_email(email)
    if not name or not email:
        raise AdminError("Enter the new Admin's full name and email.")
    if len(name) > 150:
        raise AdminError("Use a shorter name (up to 150 characters).")
    if not accounts.EMAIL.match(email):
        raise AdminError("That doesn't look like an email address.")
    if len(temp_password) < 8:
        raise AdminError("Use a temporary password of at least 8 characters.")
    with db.transaction(conn) as cur:
        if cur.execute("SELECT 1 FROM dbo.AppUser WITH (UPDLOCK, HOLDLOCK) WHERE email = ?", email).fetchone():
            raise AdminError("That email already has an account.")
        return cur.execute("""INSERT INTO dbo.AppUser (full_name, email, password_hash, role, status)
                              OUTPUT INSERTED.user_id VALUES (?, ?, ?, 'Admin', 'Active')""",
                           name, email, accounts.hash_password(temp_password)).fetchval()


# ----- Default working hours

def work_defaults(conn, user):
    check_admin(conn, user)
    return accounts.defaults(conn)


@db.friendly_errors(AdminError)
def save_work_defaults(conn, user, work_start, work_end, buffer_minutes, days_off):
    """Saves the system working hours, buffer and days off that every user falls back on.
    The settings row and the days off are saved together or not at all."""
    check_admin(conn, user)
    if work_start is None or work_end is None:
        raise AdminError("Give both a start time and an end time.")
    if work_start >= work_end:
        raise AdminError("Work start must be before work end.")
    if not 0 <= buffer_minutes <= 120:
        raise AdminError("The buffer must be between 0 and 120 minutes.")
    days_off = set(days_off)
    if not days_off <= set(range(1, 8)):
        raise AdminError("Days off must be Monday to Sunday.")
    if len(days_off) == 7:
        raise AdminError("Leave at least one working day.")
    with db.transaction(conn) as cur:
        cur.execute("""UPDATE dbo.SystemSettings SET work_start = ?, work_end = ?, buffer_minutes = ?
                       WHERE settings_id = 1""", work_start, work_end, buffer_minutes)
        cur.execute("DELETE FROM dbo.SystemDayOff")
        for day in sorted(days_off):
            cur.execute("INSERT INTO dbo.SystemDayOff (day_id) VALUES (?)", day)


# ----- Task categories

def colour_name(hex_colour):
    """The name the Admin picks for a colour, or the hex code if it isn't one of the six."""
    return next((n for n, h in COLOURS.items() if h.lower() == hex_colour.lower()), hex_colour)


@db.friendly_errors(AdminError)
def categories(conn, user, search="", show_hidden=False):
    """Categories as (category_id, name, color, is_active). Hidden ones are listed only if asked."""
    check_admin(conn, user)
    rows = db.rows(conn, """SELECT category_id, name, color, is_active FROM dbo.Category
                            WHERE (? = '' OR name LIKE ? ESCAPE '\\') AND (is_active = 1 OR ? = 1)
                            ORDER BY name""", search.strip(), like(search), int(show_hidden))
    return [(r.category_id, r.name, r.color, bool(r.is_active)) for r in rows]


def check_category(name, colour):
    if not name.strip():
        raise AdminError("Give the category a name.")
    if len(name.strip()) > 100:
        raise AdminError("Use a shorter category name (up to 100 characters).")
    if not HEX_COLOUR.match(colour):
        raise AdminError("Choose a colour for the category.")


@db.friendly_errors(AdminError)
def add_category(conn, user, name, colour):
    check_admin(conn, user)
    check_category(name, colour)
    with db.transaction(conn) as cur:
        return cur.execute("INSERT INTO dbo.Category (name, color) OUTPUT INSERTED.category_id VALUES (?, ?)",
                           name.strip(), colour).fetchval()


@db.friendly_errors(AdminError)
def edit_category(conn, user, category_id, name, colour):
    check_admin(conn, user)
    check_category(name, colour)
    with db.transaction(conn) as cur:
        if cur.execute("UPDATE dbo.Category SET name = ?, color = ? WHERE category_id = ?",
                       name.strip(), colour, category_id).rowcount == 0:
            raise AdminError("That category no longer exists.")


@db.friendly_errors(AdminError)
def set_category_active(conn, user, category_id, active):
    """Hides a category (active=False) or shows it again. Nothing is deleted, so items keep their label."""
    check_admin(conn, user)
    with db.transaction(conn) as cur:
        if cur.execute("UPDATE dbo.Category SET is_active = ? WHERE category_id = ?",
                       int(active), category_id).rowcount == 0:
            raise AdminError("That category no longer exists.")
