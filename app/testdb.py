"""For tests: a fresh TimeWise database with the sample data, on a SQL Server meant for testing.

Set TIMEWISE_TEST_CONN to an ODBC connection string for a test server (no DATABASE part). The tests
DROP and rebuild the TimeWise database there, so never point it at a server whose data you need.
Without it, database tests are skipped.
"""
import os
import unittest

import db
import setup_db

TEST_CONN = os.environ.get("TIMEWISE_TEST_CONN")
needs_db = unittest.skipUnless(TEST_CONN, "set TIMEWISE_TEST_CONN to run the database tests")


def fresh_db():
    """Rebuilds TimeWise with its sample data and returns a connection to it."""
    setup_db.build(TEST_CONN, reset=True)
    return db.connect(TEST_CONN + ";DATABASE=TimeWise")
