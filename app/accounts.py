"""Module 1, Accounts: sign up, verify email, log in, reset a password, personal settings.

Every function takes an open connection (db.connect()) and reads or saves through SQL.
A problem the user can fix raises AccountError with the message to show them.
"""
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import time

import db

ITERATIONS = 120_000
CODE_MINUTES = 15  # a verification or reset code works for 15 minutes after it is made
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ADMIN = "Admin"


class AccountError(Exception):
    """Something the user typed or chose can't be accepted. The message says what to fix."""


def hash_password(password, salt=None):
    """PBKDF2-SHA256 with a random salt, stored as 'pbkdf2_sha256$iterations$salt$hash'."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS).hex()
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest}"


def check_password(password, stored):
    try:
        _, iterations, salt, digest = stored.split("$")
        attempt = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
    except ValueError:
        return False
    return hmac.compare_digest(attempt, digest)


@dataclass
class User:
    """The person logged in. Power User isn't stored: they are one if vw_PowerUser lists them."""
    user_id: int
    name: str
    email: str
    role: str
    is_power_user: bool

    @property
    def first_name(self):
        return self.name.split()[0]

    @property
    def is_admin(self):
        return self.role == ADMIN


def clean_email(email):
    return email.strip().lower()


def check_new_password(password, confirm):
    if len(password) < 8:
        raise AccountError("Use a password of at least 8 characters.")
    if password != confirm:
        raise AccountError("The two passwords don't match.")


def load_user(conn, user_id):
    row = db.one(conn, """SELECT u.user_id, u.full_name, u.email, u.role,
                                 CASE WHEN p.user_id IS NULL THEN 0 ELSE 1 END AS is_power
                          FROM dbo.AppUser AS u LEFT JOIN dbo.vw_PowerUser AS p ON p.user_id = u.user_id
                          WHERE u.user_id = ?""", user_id)
    return User(row.user_id, row.full_name, row.email, row.role, bool(row.is_power))


@db.friendly_errors(AccountError)
def log_in(conn, email, password):
    row = db.one(conn, "SELECT user_id, password_hash, status FROM dbo.AppUser WHERE email = ?",
                 clean_email(email))
    if row is None or not check_password(password, row.password_hash):
        raise AccountError("That email and password don't match an account.")
    if row.status == "Unverified":
        raise AccountError("Verify your email before logging in. Use Register again to get a new code.")
    if row.status in ("Suspended", "Deleted"):
        raise AccountError(f"This account is {row.status.lower()}. Contact an Admin.")
    return load_user(conn, row.user_id)


def new_code(cur, user_id, purpose):
    code = f"{secrets.randbelow(1_000_000):06d}"
    cur.execute("INSERT INTO dbo.VerificationCode (user_id, code, purpose) VALUES (?, ?, ?)",
                user_id, code, purpose)
    return code


@db.friendly_errors(AccountError)
def register(conn, name, email, password, confirm):
    """Saves a new, Unverified General User and returns the 6-digit code that verifies them.

    Signing up again with an email that was never verified replaces the details and sends a new code.
    """
    name, email = name.strip(), clean_email(email)
    if not name or not email:
        raise AccountError("Enter your full name and email.")
    if not EMAIL.match(email):
        raise AccountError("That doesn't look like an email address.")
    check_new_password(password, confirm)
    with db.transaction(conn) as cur:
        row = cur.execute("SELECT user_id, status FROM dbo.AppUser WITH (UPDLOCK, HOLDLOCK) WHERE email = ?",
                          email).fetchone()
        if row is not None and row.status != "Unverified":
            raise AccountError("That email already has an account.")
        if row is None:
            user_id = cur.execute("""INSERT INTO dbo.AppUser (full_name, email, password_hash)
                                     OUTPUT INSERTED.user_id VALUES (?, ?, ?)""",
                                  name, email, hash_password(password)).fetchval()
        else:
            user_id = row.user_id
            cur.execute("UPDATE dbo.AppUser SET full_name = ?, password_hash = ? WHERE user_id = ?",
                        name, hash_password(password), user_id)
        return new_code(cur, user_id, "Verify")


@db.friendly_errors(AccountError)
def resend_code(conn, email, purpose="Verify"):
    row = db.one(conn, "SELECT user_id FROM dbo.AppUser WHERE email = ?", clean_email(email))
    if row is None:
        raise AccountError("No account uses that email.")
    with db.transaction(conn) as cur:
        return new_code(cur, row.user_id, purpose)


def use_code(cur, email, code, purpose):
    """Marks the newest matching, unused, unexpired code as used and returns its user_id."""
    row = cur.execute(f"""SELECT TOP 1 vc.code_id, vc.user_id
                          FROM dbo.VerificationCode AS vc WITH (UPDLOCK)
                          JOIN dbo.AppUser AS u ON u.user_id = vc.user_id
                          WHERE u.email = ? AND vc.code = ? AND vc.purpose = ? AND vc.used_at IS NULL
                            AND vc.created_at >= DATEADD(minute, -{CODE_MINUTES}, SYSUTCDATETIME())
                          ORDER BY vc.created_at DESC""", clean_email(email), code.strip(), purpose).fetchone()
    if row is None:
        raise AccountError(f"That code is wrong, used already, or more than {CODE_MINUTES} minutes old.")
    cur.execute("UPDATE dbo.VerificationCode SET used_at = SYSUTCDATETIME() WHERE code_id = ?", row.code_id)
    return row.user_id


@db.friendly_errors(AccountError)
def verify_email(conn, email, code):
    with db.transaction(conn) as cur:
        user_id = use_code(cur, email, code, "Verify")
        cur.execute("UPDATE dbo.AppUser SET status = 'Active' WHERE user_id = ? AND status = 'Unverified'", user_id)


@db.friendly_errors(AccountError)
def request_reset(conn, email):
    """Returns a reset code for an Active account (shown on screen, since TimeWise sends no email)."""
    row = db.one(conn, "SELECT user_id, status FROM dbo.AppUser WHERE email = ?", clean_email(email))
    if row is None or row.status != "Active":
        raise AccountError("No active account uses that email.")
    with db.transaction(conn) as cur:
        return new_code(cur, row.user_id, "Reset")


@db.friendly_errors(AccountError)
def reset_password(conn, email, code, password, confirm):
    check_new_password(password, confirm)
    with db.transaction(conn) as cur:
        user_id = use_code(cur, email, code, "Reset")
        cur.execute("UPDATE dbo.AppUser SET password_hash = ? WHERE user_id = ?", hash_password(password), user_id)


# ----- Personal settings: a user's own working hours, buffer and days off, or the Admin's defaults

@dataclass
class WorkRules:
    work_start: time
    work_end: time
    buffer_minutes: int
    days_off: set  # weekday numbers, 1 = Monday ... 7 = Sunday


def defaults(conn):
    s = db.one(conn, "SELECT work_start, work_end, buffer_minutes FROM dbo.SystemSettings WHERE settings_id = 1")
    days = {r.day_id for r in db.rows(conn, "SELECT day_id FROM dbo.SystemDayOff")}
    return WorkRules(s.work_start, s.work_end, s.buffer_minutes, days)


def own_settings(conn, user_id):
    """The user's own values; None where they use the default. days_off is None unless custom_days_off."""
    u = db.one(conn, "SELECT work_start, work_end, buffer_minutes, custom_days_off FROM dbo.AppUser WHERE user_id = ?",
               user_id)
    days = ({r.day_id for r in db.rows(conn, "SELECT day_id FROM dbo.UserDayOff WHERE user_id = ?", user_id)}
            if u.custom_days_off else None)
    return WorkRules(u.work_start, u.work_end, u.buffer_minutes, days)


def work_rules(conn, user_id):
    """The rules auto-schedule follows for this user: their own values, else the Admin's defaults."""
    own, default = own_settings(conn, user_id), defaults(conn)
    return WorkRules(own.work_start or default.work_start, own.work_end or default.work_end,
                     default.buffer_minutes if own.buffer_minutes is None else own.buffer_minutes,
                     default.days_off if own.days_off is None else own.days_off)


@db.friendly_errors(AccountError)
def save_settings(conn, user_id, work_start, work_end, buffer_minutes, days_off):
    """Saves personal settings. Pass None for a value to go back to the default.
    Both work times must be given together or both left blank."""
    if (work_start is None) != (work_end is None):
        raise AccountError("Give both a work start and a work end, or leave both blank.")
    if work_start is not None and work_start >= work_end:
        raise AccountError("Work start must be before work end.")
    if buffer_minutes is not None and not 0 <= buffer_minutes <= 120:
        raise AccountError("The buffer must be between 0 and 120 minutes.")
    if days_off is not None and len(days_off) == 7:
        raise AccountError("Leave at least one working day.")
    with db.transaction(conn) as cur:
        cur.execute("""UPDATE dbo.AppUser SET work_start = ?, work_end = ?, buffer_minutes = ?, custom_days_off = ?
                       WHERE user_id = ?""", work_start, work_end, buffer_minutes, days_off is not None, user_id)
        cur.execute("DELETE FROM dbo.UserDayOff WHERE user_id = ?", user_id)
        for day in sorted(days_off or ()):
            cur.execute("INSERT INTO dbo.UserDayOff (user_id, day_id) VALUES (?, ?)", user_id, day)
