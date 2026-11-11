-- PROTOTYPE, wipe me. Throwaway SQLite version of the TimeWise schema,
-- used only to act out the tricky cases before drawing the ERD.
-- The real build will be SQL Server; types are kept close to that.
-- 3NF: every fact is stored once. Anything other rows already decide (Power User, task status,
-- event or task, a code's expiry, a notification's text, "daily") is worked out by a view or query.
PRAGMA foreign_keys = ON;

CREATE TABLE Weekday (
  day_id   INTEGER PRIMARY KEY CHECK (day_id BETWEEN 1 AND 7),  -- 1 = Monday
  day_name TEXT NOT NULL UNIQUE
);

CREATE TABLE AppUser (
  user_id        INTEGER PRIMARY KEY,
  full_name      TEXT NOT NULL,
  email          TEXT NOT NULL UNIQUE,
  password_hash  TEXT NOT NULL,
  role           TEXT NOT NULL DEFAULT 'General' CHECK (role IN ('General','Admin')),  -- Power: vw_PowerUser
  status         TEXT NOT NULL DEFAULT 'Unverified'
                 CHECK (status IN ('Unverified','Active','Suspended','Deleted')),
  created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- personal overrides; NULL means "use the system default"
  work_start     TEXT,
  work_end       TEXT,
  buffer_minutes INTEGER CHECK (buffer_minutes BETWEEN 0 AND 120),
  custom_days_off INTEGER NOT NULL DEFAULT 0 CHECK (custom_days_off IN (0,1)),
  CHECK (work_start IS NULL OR work_end IS NULL OR work_start < work_end)
);

CREATE TABLE UserDayOff (
  user_id INTEGER NOT NULL REFERENCES AppUser(user_id),
  day_id  INTEGER NOT NULL REFERENCES Weekday(day_id),
  PRIMARY KEY (user_id, day_id)
);

CREATE TABLE VerificationCode (
  code_id    INTEGER PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES AppUser(user_id),
  code       TEXT NOT NULL,
  purpose    TEXT NOT NULL CHECK (purpose IN ('Verify','Reset')),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,  -- a code lasts 15 minutes from here
  used_at    TEXT
);

CREATE TABLE SystemSettings (
  settings_id    INTEGER PRIMARY KEY CHECK (settings_id = 1),  -- exactly one row
  work_start     TEXT NOT NULL,
  work_end       TEXT NOT NULL,
  buffer_minutes INTEGER NOT NULL CHECK (buffer_minutes BETWEEN 0 AND 120),
  CHECK (work_start < work_end)
);

CREATE TABLE SystemDayOff (
  day_id INTEGER PRIMARY KEY REFERENCES Weekday(day_id)
);

CREATE TABLE Category (
  category_id INTEGER PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,
  color       TEXT NOT NULL,
  is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

-- Its owner is the owner of its events; its weekdays are in SeriesDay (daily = all seven).
CREATE TABLE EventSeries (
  series_id   INTEGER PRIMARY KEY,
  start_date  TEXT NOT NULL,
  end_date    TEXT NOT NULL,
  start_time  TEXT NOT NULL,
  end_time    TEXT NOT NULL,
  CHECK (start_date <= end_date),
  CHECK (start_time < end_time)
);

CREATE TABLE SeriesDay (
  series_id INTEGER NOT NULL REFERENCES EventSeries(series_id) ON DELETE CASCADE,
  day_id    INTEGER NOT NULL REFERENCES Weekday(day_id),
  PRIMARY KEY (series_id, day_id)
);

-- Supertype: everything that sits on a calendar. It is an event or a task by which table has its row.
CREATE TABLE CalendarItem (
  item_id        INTEGER PRIMARY KEY,
  owner_id       INTEGER NOT NULL REFERENCES AppUser(user_id),
  created_by     INTEGER NOT NULL REFERENCES AppUser(user_id),
  last_edited_by INTEGER REFERENCES AppUser(user_id),
  category_id    INTEGER REFERENCES Category(category_id),
  title          TEXT NOT NULL,
  created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     TEXT
);

CREATE TABLE Event (
  item_id     INTEGER PRIMARY KEY REFERENCES CalendarItem(item_id) ON DELETE CASCADE,
  location    TEXT,
  series_id   INTEGER REFERENCES EventSeries(series_id) ON DELETE SET NULL,
  is_detached INTEGER NOT NULL DEFAULT 0 CHECK (is_detached IN (0,1))  -- edited on its own
);

CREATE TABLE Task (
  item_id          INTEGER PRIMARY KEY REFERENCES CalendarItem(item_id) ON DELETE CASCADE,
  deadline         TEXT NOT NULL,
  duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
  priority         TEXT NOT NULL CHECK (priority IN ('Low','Medium','High'))
);  -- status (Unscheduled, Scheduled, Completed, Missed) comes from vw_TaskProgress and the deadline

-- Weak entity: the time slots an item occupies (events: 1, tasks: 1..n)
CREATE TABLE TimeBlock (
  item_id      INTEGER NOT NULL REFERENCES CalendarItem(item_id) ON DELETE CASCADE,
  block_no     INTEGER NOT NULL,
  start_at     TEXT NOT NULL,
  end_at       TEXT NOT NULL,
  is_completed INTEGER NOT NULL DEFAULT 0 CHECK (is_completed IN (0,1)),
  PRIMARY KEY (item_id, block_no),
  CHECK (start_at < end_at),
  CHECK (date(start_at) = date(end_at))
);

-- Its weekdays are in HabitDay (daily = all seven).
CREATE TABLE Habit (
  habit_id         INTEGER PRIMARY KEY,
  owner_id         INTEGER NOT NULL REFERENCES AppUser(user_id),
  title            TEXT NOT NULL,
  target_amount    INTEGER CHECK (target_amount > 0),
  target_unit      TEXT,
  start_time       TEXT,
  duration_minutes INTEGER CHECK (duration_minutes > 0),
  is_active        INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
  CHECK ((start_time IS NULL) = (duration_minutes IS NULL)),
  CHECK ((target_amount IS NULL) = (target_unit IS NULL))
);

CREATE TABLE HabitDay (
  habit_id INTEGER NOT NULL REFERENCES Habit(habit_id) ON DELETE CASCADE,
  day_id   INTEGER NOT NULL REFERENCES Weekday(day_id),
  PRIMARY KEY (habit_id, day_id)
);

-- Weak entity: one row per day the habit was done
CREATE TABLE HabitLog (
  habit_id  INTEGER NOT NULL REFERENCES Habit(habit_id) ON DELETE CASCADE,
  log_date  TEXT NOT NULL,
  logged_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (habit_id, log_date)
);

CREATE TABLE Delegation (
  delegation_id INTEGER PRIMARY KEY,
  owner_id      INTEGER NOT NULL REFERENCES AppUser(user_id),
  delegate_id   INTEGER NOT NULL REFERENCES AppUser(user_id),
  permission    TEXT NOT NULL CHECK (permission IN ('View','Edit')),
  status        TEXT NOT NULL DEFAULT 'Pending'
                CHECK (status IN ('Pending','Approved','Denied','Revoked')),
  message       TEXT,
  requested_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  responded_at  TEXT,
  ended_at      TEXT,
  CHECK (owner_id <> delegate_id)
);
-- only one live request/access per pair; old rows stay as history
CREATE UNIQUE INDEX ux_delegation_live ON Delegation(owner_id, delegate_id)
  WHERE status IN ('Pending','Approved');

-- The text is built from the type, the item and the other person in the delegation.
CREATE TABLE Notification (
  notification_id INTEGER PRIMARY KEY,
  recipient_id    INTEGER NOT NULL REFERENCES AppUser(user_id),
  type            TEXT NOT NULL CHECK (type IN
                  ('RequestReceived','RequestApproved','RequestDenied','AccessRevoked',
                   'ItemAdded','ItemChanged','ItemDeleted','TaskUnscheduled')),
  item_id         INTEGER REFERENCES CalendarItem(item_id) ON DELETE SET NULL,
  delegation_id   INTEGER REFERENCES Delegation(delegation_id),
  is_read         INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0,1)),
  created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Admins don't act as assistants
CREATE TRIGGER trg_no_admin_delegate BEFORE INSERT ON Delegation
WHEN (SELECT role FROM AppUser WHERE user_id = NEW.delegate_id) = 'Admin'
BEGIN
  SELECT RAISE(ABORT, 'Admins cannot be delegates');
END;

-- User suspended or deleted: their delegations end
CREATE TRIGGER trg_owner_status AFTER UPDATE OF status ON AppUser
WHEN NEW.status IN ('Suspended','Deleted')
BEGIN
  UPDATE Delegation SET status = 'Revoked', ended_at = CURRENT_TIMESTAMP
   WHERE (owner_id = NEW.user_id OR delegate_id = NEW.user_id) AND status = 'Approved';
  UPDATE Delegation SET status = 'Denied', responded_at = CURRENT_TIMESTAMP
   WHERE (owner_id = NEW.user_id OR delegate_id = NEW.user_id) AND status = 'Pending';
END;

-- Booked block minutes per user per day; the overload check adds timed habits on top
CREATE VIEW vw_BlockMinutes AS
SELECT ci.owner_id, date(tb.start_at) AS day,
       SUM((julianday(tb.end_at) - julianday(tb.start_at)) * 1440) AS minutes
  FROM TimeBlock tb JOIN CalendarItem ci ON ci.item_id = tb.item_id
 GROUP BY ci.owner_id, date(tb.start_at);

-- A Power User is anyone with at least one approved delegation
CREATE VIEW vw_PowerUser AS
SELECT DISTINCT delegate_id AS user_id FROM Delegation WHERE status = 'Approved';

-- How far each task has got; its status follows from this and its deadline
CREATE VIEW vw_TaskProgress AS
SELECT t.item_id, t.deadline, COUNT(tb.block_no) AS blocks,
       COALESCE(SUM(tb.is_completed), 0) AS blocks_done
  FROM Task t LEFT JOIN TimeBlock tb ON tb.item_id = t.item_id
 GROUP BY t.item_id, t.deadline;
