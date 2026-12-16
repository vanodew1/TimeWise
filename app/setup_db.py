"""Creates the TimeWise database and loads the sample data, without opening SSMS.

    python app/setup_db.py            makes TimeWise; stops, changing nothing, if it already has tables
    python app/setup_db.py --reset    drops TimeWise first, then makes it again (all data is lost)

It runs the same files you would run in SSMS: sql/01_create_timewise.sql, then sql/03_sample_data.sql.
Connection settings are the TIMEWISE_* variables described in db.py and README.md.
"""
import re
import sys
from pathlib import Path

import pyodbc

sys.path.insert(0, str(Path(__file__).parent))
import db  # noqa: E402

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SCRIPTS = ["01_create_timewise.sql", "03_sample_data.sql"]


def run_script(conn, path):
    """Runs a .sql file the way SSMS does: each part between GO lines is sent on its own."""
    text = Path(path).read_text(encoding="utf-8")
    for batch in re.split(r"^\s*GO\s*$", text, flags=re.MULTILINE | re.IGNORECASE):
        if batch.strip():
            cur = conn.cursor()
            cur.execute(batch)
            while cur.nextset():  # step through every result, so an error part-way is raised
                pass


def build(conn_str, reset=False):
    """Makes TimeWise on the server `conn_str` points at, with its sample data."""
    conn = pyodbc.connect(conn_str, autocommit=True)
    try:
        if reset:
            conn.cursor().execute("USE master; IF DB_ID(N'TimeWise') IS NOT NULL BEGIN "
                                  "ALTER DATABASE TimeWise SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
                                  "DROP DATABASE TimeWise; END")
        for name in SCRIPTS:
            run_script(conn, SQL_DIR / name)
    finally:
        conn.close()


def main():
    try:
        build(db.connection_string(database="master"), reset="--reset" in sys.argv)
    except pyodbc.Error as e:
        sys.exit(f"Nothing was changed. SQL Server said: {e.args[-1]}\n"
                 "If TimeWise already exists, run again with --reset to rebuild it (its data is lost).")
    print("TimeWise is ready, with its sample data. Log in details are in README.md.")


if __name__ == "__main__":
    main()
