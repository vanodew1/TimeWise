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
    def __init__(self, name, email, role):
        self.name, self.email, self.role = name, email, role

    @property
    def first_name(self):
        return self.name.split()[0]


GENERAL, POWER, ADMIN = "General User", "Power User", "Admin"

# Any password works in the demo. Sara is a Power User because Ahmed Raza approved her request.
ACCOUNTS = [
    Account("Ali Raza", "ali@example.com", GENERAL),
    Account("Sara Khan", "sara@example.com", POWER),
    Account("Hina Siddiqui", "admin@timewise.com", ADMIN),
]


def find_account(accounts, email):
    email = email.strip().lower()
    return next((a for a in accounts if a.email == email), None)
