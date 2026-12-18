"""Module 5, Delegation: ask for access to someone's calendar, approve or revoke it, see their
calendar, schedule a task on it, and read the notifications this produces.

Every function takes an open connection (db.connect()) and the logged-in `user`, and reads or saves
through SQL. A Delegation row is one request and grant: Pending, then Approved or Denied, and later
Revoked. Rows are never deleted, so old requests stay as history. A Power User is anyone with an
approved Delegation (vw_PowerUser), so approving or revoking changes who is one without any role column.

A problem the user can fix raises DelegationError (or ItemError from items.py) with the message to
show them, and nothing is saved.
"""
from datetime import timezone

import accounts
import db
import items

PERMISSIONS = {"View Only": "View", "Edit": "Edit"}   # the screen's words, and what the database stores
MAX_MESSAGE = 1000


class DelegationError(Exception):
    """A change that can't be made. The message says why; nothing was saved."""


def permission_label(permission):
    return "View Only" if permission == "View" else "Edit"


def local(moment):
    """A database time (UTC) as the user's local time."""
    return moment.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None) if moment else None


def check_active(conn, user):
    """Refuses a user whose account isn't Active in the database right now."""
    row = db.one(conn, "SELECT role, status FROM dbo.AppUser WHERE user_id = ?", user.user_id)
    if row is None or row.status != "Active":
        raise DelegationError("Your account isn't active.")
    return row


def add_notification(cur, recipient_id, kind, delegation_id, item_id=None):
    cur.execute("INSERT INTO dbo.Notification (recipient_id, type, item_id, delegation_id) VALUES (?, ?, ?, ?)",
                recipient_id, kind, item_id, delegation_id)


# ----- Request access (the Delegate's side)

@db.friendly_errors(DelegationError)
def request_access(conn, user, owner_email, permission, message=""):
    """Asks an owner for View Only or Edit access to their calendar, and notifies them.
    The request and the owner's notification are saved together or not at all."""
    row = check_active(conn, user)
    if row.role == "Admin":
        raise DelegationError("An Admin can't be a delegate.")
    email = accounts.clean_email(owner_email)
    if not email:
        raise DelegationError("Enter the owner's email.")
    if permission not in PERMISSIONS:
        raise DelegationError("Choose View Only or Edit.")
    message = message.strip()
    if len(message) > MAX_MESSAGE:
        raise DelegationError(f"Keep the message under {MAX_MESSAGE} characters.")
    owner = db.one(conn, "SELECT user_id, full_name FROM dbo.AppUser WHERE email = ? AND status = 'Active'", email)
    if owner is None:
        raise DelegationError("No active account uses that email.")
    if owner.user_id == user.user_id:
        raise DelegationError("You can't ask for access to your own calendar.")
    with db.transaction(conn) as cur:
        live = cur.execute("""SELECT status FROM dbo.Delegation WITH (UPDLOCK, HOLDLOCK)
                              WHERE owner_id = ? AND delegate_id = ? AND status IN ('Pending', 'Approved')""",
                           owner.user_id, user.user_id).fetchone()
        if live is not None:
            raise DelegationError(f"You already have {'access to' if live.status == 'Approved' else 'a pending request for'}"
                                  f" {owner.full_name}'s calendar.")
        # Delegation has triggers, so SQL Server wants the new id through OUTPUT ... INTO.
        delegation_id = cur.execute("""SET NOCOUNT ON;
                                       DECLARE @new TABLE (id int);
                                       INSERT INTO dbo.Delegation (owner_id, delegate_id, permission, message)
                                       OUTPUT INSERTED.delegation_id INTO @new VALUES (?, ?, ?, ?);
                                       SELECT id FROM @new;""",
                                    owner.user_id, user.user_id, PERMISSIONS[permission], message or None).fetchval()
        add_notification(cur, owner.user_id, "RequestReceived", delegation_id)
        return delegation_id


def my_requests(conn, user):
    """The requests this user sent, newest first, as (delegation_id, owner, permission, status, sent_on)."""
    return [(r.delegation_id, r.owner, permission_label(r.permission), r.status, local(r.requested_at))
            for r in db.rows(conn, """SELECT d.delegation_id, o.full_name AS owner, d.permission, d.status, d.requested_at
                                      FROM dbo.Delegation AS d JOIN dbo.AppUser AS o ON o.user_id = d.owner_id
                                      WHERE d.delegate_id = ? ORDER BY d.requested_at DESC, d.delegation_id DESC""",
                             user.user_id)]


@db.friendly_errors(DelegationError)
def cancel_request(conn, user, delegation_id):
    """Withdraws the user's own Pending request. It stays in their list as Revoked."""
    check_active(conn, user)
    with db.transaction(conn) as cur:
        row = cur.execute("""SELECT delegate_id, status FROM dbo.Delegation WITH (UPDLOCK, HOLDLOCK)
                             WHERE delegation_id = ?""", delegation_id).fetchone()
        if row is None or row.delegate_id != user.user_id:
            raise DelegationError("That isn't one of your requests.")
        if row.status != "Pending":
            raise DelegationError(f"Only a Pending request can be cancelled. This one is {row.status}.")
        cur.execute("UPDATE dbo.Delegation SET status = 'Revoked', ended_at = SYSUTCDATETIME() WHERE delegation_id = ?",
                    delegation_id)


# ----- Manage requests and My delegates (the owner's side)

def incoming_requests(conn, user):
    """Pending requests for this user's calendar, as (delegation_id, from, permission, sent_on, message)."""
    return [(r.delegation_id, r.sender, permission_label(r.permission), local(r.requested_at), r.message or "")
            for r in db.rows(conn, """SELECT d.delegation_id, s.full_name AS sender, d.permission, d.requested_at, d.message
                                      FROM dbo.Delegation AS d JOIN dbo.AppUser AS s ON s.user_id = d.delegate_id
                                      WHERE d.owner_id = ? AND d.status = 'Pending'
                                      ORDER BY d.requested_at, d.delegation_id""", user.user_id)]


@db.friendly_errors(DelegationError)
def respond(conn, user, delegation_id, approve):
    """The owner approves or denies a Pending request, and the delegate is notified.
    Approving makes the delegate a Power User. Returns the new status."""
    check_active(conn, user)
    with db.transaction(conn) as cur:
        row = cur.execute("""SELECT d.owner_id, d.delegate_id, d.status, u.status AS delegate_status
                             FROM dbo.Delegation AS d WITH (UPDLOCK, HOLDLOCK)
                             JOIN dbo.AppUser AS u ON u.user_id = d.delegate_id
                             WHERE d.delegation_id = ?""", delegation_id).fetchone()
        if row is None or row.owner_id != user.user_id:
            raise DelegationError("That isn't a request for your calendar.")
        if row.status != "Pending":
            raise DelegationError(f"That request is already {row.status.lower()}.")
        if approve and row.delegate_status != "Active":
            raise DelegationError("That person's account is no longer active, so you can't approve them.")
        status = "Approved" if approve else "Denied"
        cur.execute("UPDATE dbo.Delegation SET status = ?, responded_at = SYSUTCDATETIME() WHERE delegation_id = ?",
                    status, delegation_id)
        add_notification(cur, row.delegate_id, "RequestApproved" if approve else "RequestDenied", delegation_id)
        return status


def my_delegates(conn, user):
    """People with approved access to this user's calendar, as (delegation_id, delegate, permission, since)."""
    return [(r.delegation_id, r.delegate, permission_label(r.permission), local(r.responded_at))
            for r in db.rows(conn, """SELECT d.delegation_id, s.full_name AS delegate, d.permission, d.responded_at
                                      FROM dbo.Delegation AS d JOIN dbo.AppUser AS s ON s.user_id = d.delegate_id
                                      WHERE d.owner_id = ? AND d.status = 'Approved'
                                      ORDER BY d.responded_at, d.delegation_id""", user.user_id)]


def owned_approved(cur, user, delegation_id):
    """Locks and returns the owner's own Approved delegation, or says why not."""
    row = cur.execute("""SELECT owner_id, delegate_id, permission, status FROM dbo.Delegation WITH (UPDLOCK, HOLDLOCK)
                         WHERE delegation_id = ?""", delegation_id).fetchone()
    if row is None or row.owner_id != user.user_id:
        raise DelegationError("That isn't someone with access to your calendar.")
    if row.status != "Approved":
        raise DelegationError(f"That access is already {row.status.lower()}.")
    return row


@db.friendly_errors(DelegationError)
def change_permission(conn, user, delegation_id, permission):
    """The owner changes a delegate between View Only and Edit. It takes effect at once."""
    check_active(conn, user)
    if permission not in PERMISSIONS:
        raise DelegationError("Choose View Only or Edit.")
    with db.transaction(conn) as cur:
        row = owned_approved(cur, user, delegation_id)
        if row.permission == PERMISSIONS[permission]:
            raise DelegationError(f"They already have {permission} access.")
        cur.execute("UPDATE dbo.Delegation SET permission = ? WHERE delegation_id = ?",
                    PERMISSIONS[permission], delegation_id)


@db.friendly_errors(DelegationError)
def revoke(conn, user, delegation_id):
    """The owner ends a delegate's access at once, and the delegate is notified. If it was their only
    approved access they stop being a Power User."""
    check_active(conn, user)
    with db.transaction(conn) as cur:
        row = owned_approved(cur, user, delegation_id)
        cur.execute("UPDATE dbo.Delegation SET status = 'Revoked', ended_at = SYSUTCDATETIME() WHERE delegation_id = ?",
                    delegation_id)
        add_notification(cur, row.delegate_id, "AccessRevoked", delegation_id)


# ----- The delegated calendar and Delegated scheduling

def calendars(conn, user):
    """Calendars this user may open as a delegate, as (owner_id, owner_name, 'View' or 'Edit')."""
    return [(r.owner_id, r.full_name, r.permission)
            for r in db.rows(conn, """SELECT d.owner_id, o.full_name, d.permission
                                      FROM dbo.Delegation AS d JOIN dbo.AppUser AS o ON o.user_id = d.owner_id
                                      WHERE d.delegate_id = ? AND d.status = 'Approved' AND o.status = 'Active'
                                      ORDER BY o.full_name""", user.user_id)]


def access_level(conn, user, owner_id):
    """'Owner', 'Edit', 'View', or None: what this user may do on that calendar, read from the database."""
    if user.user_id == owner_id:
        return "Owner"
    row = db.one(conn, """SELECT permission FROM dbo.Delegation
                          WHERE owner_id = ? AND delegate_id = ? AND status = 'Approved'""", owner_id, user.user_id)
    return row.permission if row else None


def check_can_view(conn, user, owner_id):
    if access_level(conn, user, owner_id) is None:
        raise DelegationError("You don't have access to that calendar.")


def week(conn, user, owner_id, monday):
    """The owner's week of Time blocks. Needs approved access (View or Edit) to that calendar."""
    check_can_view(conn, user, owner_id)
    return items.week(conn, owner_id, monday)


def plan(conn, user, owner_id, deadline, duration_minutes, start=None):
    """Where the task would go on the OWNER's calendar, using their working hours and buffer. Nothing is
    saved. Returns the blocks, or [] if it doesn't fit before the deadline."""
    if access_level(conn, user, owner_id) not in ("Edit", "Owner"):
        raise DelegationError("You need Edit access to schedule on this calendar.")
    return items.plan_task(conn, owner_id, deadline, duration_minutes, allow_split=True, start=start) or []


def schedule_task(conn, user, owner_id, title, deadline, duration_minutes, priority, blocks, category_id=None):
    """THE TRANSACTION SCREEN (Delegated scheduling). Returns the new task's item_id.

    items.book_task runs it as one transaction:
      1. BEGIN, then re-check that this Delegate still has approved Edit access (Delegation row locked)
      2. INSERT CalendarItem and Task, created_by = the delegate
      3. For each block: re-check, with the calendar locked, that it doesn't overlap anything and ends by
         the deadline, then INSERT the TimeBlock
      4. INSERT a Notification for the owner
      5. COMMIT. If the access ended, a clash appeared, or any step fails: ROLLBACK, and nothing is saved.
    """
    if not blocks:
        raise DelegationError("There is no free time to book. Change the deadline or the duration.")
    if user.user_id == owner_id:
        raise DelegationError("This is for scheduling on someone else's calendar. Use your Dashboard.")
    return items.book_task(conn, user, owner_id, title, deadline, duration_minutes, priority, category_id, blocks)


# ----- Notifications

def describe(kind, owner, delegate, permission, title):
    """The sentence for a notification, made from its type and the rows it points at. Nothing is stored."""
    title = f"'{title}'" if title else "an item"
    perm = permission_label(permission) if permission else ""
    return {
        "RequestReceived": f"{delegate} asked for {perm} access to your calendar",
        "RequestApproved": f"{owner} approved your request for {perm} access",
        "RequestDenied": f"{owner} denied your request for {perm} access",
        "AccessRevoked": f"{owner} ended your access to their calendar",
        "ItemAdded": f"{delegate} added {title} to your calendar",
        "ItemChanged": f"{delegate} changed {title} on your calendar",
        "ItemDeleted": f"{delegate} deleted {title} from your calendar",
        "TaskUnscheduled": f"TimeWise couldn't fit {title} before its deadline",
    }[kind]


def request_behind(conn, user, notification_id):
    """The request a notification is about, as (delegation_id, status, sender, permission), or None.
    It lets 'Open' say what happened to a request that is no longer waiting."""
    r = db.one(conn, """SELECT d.delegation_id, d.status, s.full_name AS sender, d.permission
                        FROM dbo.Notification AS n JOIN dbo.Delegation AS d ON d.delegation_id = n.delegation_id
                        JOIN dbo.AppUser AS s ON s.user_id = d.delegate_id
                        WHERE n.notification_id = ? AND n.recipient_id = ?""", notification_id, user.user_id)
    return None if r is None else (r.delegation_id, r.status, r.sender, permission_label(r.permission))


def notifications(conn, user, search="", unread_only=False):
    """This user's notifications, newest first, as (notification_id, when, is_read, text, type, item_id,
    item_kind)."""
    rows = db.rows(conn, """
        SELECT n.notification_id, n.created_at, n.is_read, n.type, n.item_id, n.delegation_id,
               ci.title, d.permission, o.full_name AS owner, s.full_name AS delegate,
               CASE WHEN ci.item_id IS NULL THEN NULL
                    WHEN EXISTS (SELECT 1 FROM dbo.Event AS e WHERE e.item_id = ci.item_id) THEN 'Event'
                    ELSE 'Task' END AS item_kind
        FROM dbo.Notification AS n
        LEFT JOIN dbo.CalendarItem AS ci ON ci.item_id = n.item_id
        LEFT JOIN dbo.Delegation AS d ON d.delegation_id = n.delegation_id
        LEFT JOIN dbo.AppUser AS o ON o.user_id = d.owner_id
        LEFT JOIN dbo.AppUser AS s ON s.user_id = d.delegate_id
        WHERE n.recipient_id = ? AND (n.is_read = 0 OR ? = 0)
        ORDER BY n.created_at DESC, n.notification_id DESC""", user.user_id, int(unread_only))
    found = []
    needle = search.strip().lower()
    for r in rows:
        text = describe(r.type, r.owner, r.delegate, r.permission, r.title)
        if needle and needle not in text.lower():
            continue
        found.append((r.notification_id, local(r.created_at), bool(r.is_read), text, r.type, r.item_id, r.item_kind))
    return found


def unread_count(conn, user):
    return db.one(conn, "SELECT COUNT(*) AS n FROM dbo.Notification WHERE recipient_id = ? AND is_read = 0",
                  user.user_id).n


@db.friendly_errors(DelegationError)
def mark_read(conn, user, notification_id=None):
    """Marks one of the user's notifications read, or all of them when notification_id is None."""
    with db.transaction(conn) as cur:
        cur.execute("""UPDATE dbo.Notification SET is_read = 1
                       WHERE recipient_id = ? AND (? IS NULL OR notification_id = ?)""",
                    user.user_id, notification_id, notification_id)
