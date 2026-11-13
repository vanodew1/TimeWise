"""Fake data used until the database is connected: the logins, the date and time, and the scheduling rule.

Nothing here talks to SQL Server yet. The screens show the week of Mon 19 Oct 2026, so the demo
pretends it is 9 AM that Monday.
"""
from datetime import datetime

NOW = datetime(2026, 10, 19, 9, 0)


def fits_before_deadline(duration, now, deadline):
    """A task fits if it takes no longer than the time left before its deadline."""
    return duration <= deadline - now


class Account:
    """A user. `role` is General or Admin. Power User isn't saved as a role: you are one when at least
    one person has approved your request for access (`approved_by` lists those people)."""

    def __init__(self, name, email, role, approved_by=()):
        self.name, self.email, self.role, self.approved_by = name, email, role, tuple(approved_by)

    @property
    def first_name(self):
        return self.name.split()[0]

    @property
    def is_power_user(self):
        return bool(self.approved_by)


GENERAL, ADMIN = "General", "Admin"

# Any password works in the demo.
ACCOUNTS = [
    Account("Ali Raza", "ali@example.com", GENERAL),
    Account("Sara Khan", "sara@example.com", GENERAL, approved_by=["Ahmed Raza"]),
    Account("Hina Siddiqui", "admin@timewise.com", ADMIN),
]


def find_account(accounts, email):
    email = email.strip().lower()
    return next((a for a in accounts if a.email == email), None)
