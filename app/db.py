"""The connection to SQL Server. Every screen reads and saves through here.

Connection settings come from environment variables, so nothing secret lives in the code:

    TIMEWISE_CONN      a whole ODBC connection string (used as is if set), or
    TIMEWISE_SERVER    server name, default "localhost" (e.g. "localhost\\SQLEXPRESS" or "localhost,1433")
    TIMEWISE_DATABASE  default "TimeWise"
    TIMEWISE_USER and TIMEWISE_PASSWORD
                       a SQL Server login. Leave both out to log in with your Windows account.
    TIMEWISE_DRIVER    default "ODBC Driver 18 for SQL Server"
"""
import functools
import os
from contextlib import contextmanager

import pyodbc


class DatabaseError(Exception):
    """A database problem put in words a user can read."""


def connection_string(database=None):
    if os.environ.get("TIMEWISE_CONN"):
        return os.environ["TIMEWISE_CONN"]
    parts = {
        "DRIVER": "{%s}" % os.environ.get("TIMEWISE_DRIVER", "ODBC Driver 18 for SQL Server"),
        "SERVER": os.environ.get("TIMEWISE_SERVER", "localhost"),
        "DATABASE": database or os.environ.get("TIMEWISE_DATABASE", "TimeWise"),
        "TrustServerCertificate": "yes",
    }
    if os.environ.get("TIMEWISE_USER"):
        parts["UID"] = os.environ["TIMEWISE_USER"]
        parts["PWD"] = "{%s}" % os.environ.get("TIMEWISE_PASSWORD", "").replace("}", "}}")
    else:
        parts["Trusted_Connection"] = "yes"
    return ";".join(f"{k}={v}" for k, v in parts.items())


def connect(conn_str=None):
    """Opens a connection. Each statement saves on its own unless it runs inside `transaction`."""
    try:
        return pyodbc.connect(conn_str or connection_string(), autocommit=True, timeout=5)
    except pyodbc.Error as e:
        raise DatabaseError(f"Can't reach the TimeWise database. Check that SQL Server is running "
                            f"and the TIMEWISE_* settings in README.md. ({e.args[-1]})") from e


@contextmanager
def transaction(conn):
    """Runs the block as one transaction: COMMIT if it finishes, ROLLBACK if anything in it fails."""
    conn.autocommit = False
    try:
        yield conn.cursor()
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True


def rows(conn, sql, *params):
    """Runs a query and returns its rows (each row's columns can be read by name)."""
    return conn.cursor().execute(sql, *params).fetchall()


def one(conn, sql, *params):
    return conn.cursor().execute(sql, *params).fetchone()


def friendly_errors(error_class):
    """Decorator: a pyodbc error raised inside the function reaches the caller as `error_class`
    with a sentence the screen can show, never as a crash."""
    def wrap(function):
        @functools.wraps(function)
        def guarded(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except pyodbc.Error as e:
                raise error_class(friendly(e)) from e
        return guarded
    return wrap


# What a broken constraint means, for the messages users see instead of a crash.
FRIENDLY = {
    "UQ_AppUser_Email": "That email already has an account.",
    "CK_AppUser_WorkHours": "Work start must be before work end.",
    "CK_AppUser_Buffer": "The buffer must be between 0 and 120 minutes.",
    "CK_EventSeries_Dates": "The repeat end date can't be before the first date.",
    "CK_EventSeries_Times": "An event must end after it starts.",
    "CK_TimeBlock_Times": "A time block must end after it starts.",
    "CK_TimeBlock_SameDay": "A time block must start and end on the same day.",
    "CK_Task_Duration": "A task needs a duration of more than 0 minutes.",
    "CK_Task_Priority": "Choose Low, Medium or High priority.",
    "CK_Habit_Target": "The target must be more than 0.",
    "CK_Habit_Duration": "The habit's duration must be more than 0 minutes.",
    "CK_Habit_TimePair": "Give the habit both a start time and a duration, or neither.",
    "CK_Habit_TargetPair": "Give the target both an amount and a unit, or leave both blank.",
    "PK_HabitLog": "That habit is already logged for that day.",
    "UQ_Category_Name": "A category with that name already exists.",
    "CK_Category_Color": "Choose a valid colour for the category.",
    "CK_SystemSettings_WorkHours": "Work start must be before work end.",
    "CK_SystemSettings_Buffer": "The buffer must be between 0 and 120 minutes.",
}


def friendly(error):
    """Turns a pyodbc error into a sentence for the user."""
    text = str(error.args[-1] if error.args else error)
    for name, message in FRIENDLY.items():
        if name in text:
            return message
    return "The database refused that change, so nothing was saved. Check the database connection and try again."
