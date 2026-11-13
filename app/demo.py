"""The Interim Demo's stand-in for the database: the demo accounts, the demo's clock and the scheduling rule.

Nothing here touches SQL Server yet. The screens show the week of Mon 19 Oct 2026, so the demo's
"now" is that Monday morning.
"""
from datetime import datetime

NOW = datetime(2026, 10, 19, 9, 0)


def fits_before_deadline(duration, now, deadline):
    """The demo's auto-schedule rule: a task fits when it is no longer than the time left before its deadline."""
    return duration <= deadline - now


class Account:
    """A user. `role` is what the account stores: General or Admin. Being a Power User is never stored:
    it follows from having at least one approved Delegation (`approved_by` lists those calendar owners)."""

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
