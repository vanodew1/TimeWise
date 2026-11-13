-- TimeWise: open this file in SSMS and press F5 to run all of it.
-- It makes the empty TimeWise tables. It never deletes anything: if TimeWise
-- already has tables, it stops and changes nothing.
--
-- This is the design from ERD_Group_6.pdf: 18 tables, 23 links between tables,
-- 4 views and 2 triggers.
--
-- Each fact is saved in one place only. Things the other data already tells us
-- are worked out when needed instead of saved:
--   who is a Power User   -> anyone with an approved access request (vw_PowerUser)
--   a task's status       -> its time blocks and deadline (vw_TaskProgress)
--   event or task         -> whether the item has a row in Event or in Task
--   when a code runs out  -> 15 minutes after it was made
--   a notification's text -> its type, item and access request
--   "daily"               -> all seven days ticked in SeriesDay / HabitDay
--   who owns a series     -> whoever owns its events
USE master;
GO
IF DB_ID(N'TimeWise') IS NULL
    EXEC(N'CREATE DATABASE TimeWise;');
GO
USE TimeWise;
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
IF DB_NAME() <> N'TimeWise'
    THROW 50001, 'Wrong database. Select TimeWise before running the schema.', 1;
IF EXISTS (SELECT 1 FROM sys.tables WHERE is_ms_shipped = 0)
    THROW 50002, 'TimeWise already contains tables. No changes made. Run 02_verify_timewise.sql to inspect it.', 1;

BEGIN TRY
    BEGIN TRANSACTION;

    CREATE TABLE dbo.Weekday (
        day_id int NOT NULL CONSTRAINT PK_Weekday PRIMARY KEY,
        day_name nvarchar(9) NOT NULL CONSTRAINT UQ_Weekday_Name UNIQUE,
        CONSTRAINT CK_Weekday_Id CHECK (day_id BETWEEN 1 AND 7)
    );

    CREATE TABLE dbo.AppUser (
        user_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_AppUser PRIMARY KEY,
        full_name nvarchar(150) NOT NULL,
        email nvarchar(254) NOT NULL CONSTRAINT UQ_AppUser_Email UNIQUE,
        password_hash varchar(255) NOT NULL,
        role varchar(10) NOT NULL CONSTRAINT DF_AppUser_Role DEFAULT 'General',
        status varchar(12) NOT NULL CONSTRAINT DF_AppUser_Status DEFAULT 'Unverified',
        created_at datetime2(0) NOT NULL CONSTRAINT DF_AppUser_Created DEFAULT SYSUTCDATETIME(),
        work_start time(0) NULL,
        work_end time(0) NULL,
        buffer_minutes int NULL,
        custom_days_off bit NOT NULL CONSTRAINT DF_AppUser_DaysOff DEFAULT 0,
        CONSTRAINT CK_AppUser_Role CHECK (role IN ('General','Admin')),
        CONSTRAINT CK_AppUser_Status CHECK (status IN ('Unverified','Active','Suspended','Deleted')),
        CONSTRAINT CK_AppUser_WorkHours CHECK (work_start < work_end),
        CONSTRAINT CK_AppUser_Buffer CHECK (buffer_minutes BETWEEN 0 AND 120)
    );

    CREATE TABLE dbo.UserDayOff (
        user_id int NOT NULL,
        day_id int NOT NULL,
        CONSTRAINT PK_UserDayOff PRIMARY KEY (user_id, day_id),
        CONSTRAINT FK_UserDayOff_User FOREIGN KEY (user_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_UserDayOff_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
    );

    -- A code works for 15 minutes after created_at.
    CREATE TABLE dbo.VerificationCode (
        code_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_VerificationCode PRIMARY KEY,
        user_id int NOT NULL,
        code varchar(6) NOT NULL,
        purpose varchar(6) NOT NULL,
        created_at datetime2(0) NOT NULL CONSTRAINT DF_VerificationCode_Created DEFAULT SYSUTCDATETIME(),
        used_at datetime2(0) NULL,
        CONSTRAINT FK_VerificationCode_User FOREIGN KEY (user_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT CK_VerificationCode_Purpose CHECK (purpose IN ('Verify','Reset')),
        CONSTRAINT CK_VerificationCode_Code CHECK (DATALENGTH(code) = 6 AND code COLLATE Latin1_General_100_BIN2 NOT LIKE '%[^0-9]%')
    );

    CREATE TABLE dbo.SystemSettings (
        settings_id int NOT NULL CONSTRAINT PK_SystemSettings PRIMARY KEY,
        work_start time(0) NOT NULL,
        work_end time(0) NOT NULL,
        buffer_minutes int NOT NULL,
        CONSTRAINT CK_SystemSettings_Singleton CHECK (settings_id = 1),
        CONSTRAINT CK_SystemSettings_WorkHours CHECK (work_start < work_end),
        CONSTRAINT CK_SystemSettings_Buffer CHECK (buffer_minutes BETWEEN 0 AND 120)
    );

    CREATE TABLE dbo.SystemDayOff (
        day_id int NOT NULL CONSTRAINT PK_SystemDayOff PRIMARY KEY,
        CONSTRAINT FK_SystemDayOff_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
    );

    CREATE TABLE dbo.Category (
        category_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Category PRIMARY KEY,
        name nvarchar(100) NOT NULL CONSTRAINT UQ_Category_Name UNIQUE,
        color varchar(7) NOT NULL,
        is_active bit NOT NULL CONSTRAINT DF_Category_Active DEFAULT 1,
        CONSTRAINT CK_Category_Color CHECK (DATALENGTH(color) = 7 AND LEFT(color,1) = '#'
            AND SUBSTRING(color,2,6) COLLATE Latin1_General_100_BIN2 NOT LIKE '%[^0-9A-Fa-f]%')
    );

    -- A repeating event. Its owner is whoever owns its events; its days are in SeriesDay.
    CREATE TABLE dbo.EventSeries (
        series_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_EventSeries PRIMARY KEY,
        start_date date NOT NULL,
        end_date date NOT NULL,
        start_time time(0) NOT NULL,
        end_time time(0) NOT NULL,
        CONSTRAINT CK_EventSeries_Dates CHECK (start_date <= end_date),
        CONSTRAINT CK_EventSeries_Times CHECK (start_time < end_time)
    );

    CREATE TABLE dbo.SeriesDay (
        series_id int NOT NULL,
        day_id int NOT NULL,
        CONSTRAINT PK_SeriesDay PRIMARY KEY (series_id, day_id),
        CONSTRAINT FK_SeriesDay_Series FOREIGN KEY (series_id) REFERENCES dbo.EventSeries(series_id) ON DELETE CASCADE,
        CONSTRAINT FK_SeriesDay_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
    );

    -- Anything on a calendar. It's an event if Event has its row, or a task if Task does.
    CREATE TABLE dbo.CalendarItem (
        item_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_CalendarItem PRIMARY KEY,
        owner_id int NOT NULL,
        created_by int NOT NULL,
        last_edited_by int NULL,
        category_id int NULL,
        title nvarchar(200) NOT NULL,
        created_at datetime2(0) NOT NULL CONSTRAINT DF_CalendarItem_Created DEFAULT SYSUTCDATETIME(),
        updated_at datetime2(0) NULL,
        CONSTRAINT FK_CalendarItem_Owner FOREIGN KEY (owner_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_CalendarItem_Creator FOREIGN KEY (created_by) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_CalendarItem_Editor FOREIGN KEY (last_edited_by) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_CalendarItem_Category FOREIGN KEY (category_id) REFERENCES dbo.Category(category_id)
    );

    CREATE TABLE dbo.Event (
        item_id int NOT NULL CONSTRAINT PK_Event PRIMARY KEY,
        location nvarchar(200) NULL,
        series_id int NULL,
        is_detached bit NOT NULL CONSTRAINT DF_Event_Detached DEFAULT 0,
        CONSTRAINT FK_Event_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id) ON DELETE CASCADE,
        CONSTRAINT FK_Event_Series FOREIGN KEY (series_id) REFERENCES dbo.EventSeries(series_id) ON DELETE SET NULL
    );

    -- No status column: Unscheduled, Scheduled, Completed or Missed is worked out by vw_TaskProgress.
    CREATE TABLE dbo.Task (
        item_id int NOT NULL CONSTRAINT PK_Task PRIMARY KEY,
        deadline datetime2(0) NOT NULL,
        duration_minutes int NOT NULL,
        priority varchar(6) NOT NULL,
        CONSTRAINT FK_Task_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id) ON DELETE CASCADE,
        CONSTRAINT CK_Task_Duration CHECK (duration_minutes > 0),
        CONSTRAINT CK_Task_Priority CHECK (priority IN ('Low','Medium','High'))
    );

    -- The times an item takes up. An event has one; a task can be split into several.
    CREATE TABLE dbo.TimeBlock (
        item_id int NOT NULL,
        block_no int NOT NULL,
        start_at datetime2(0) NOT NULL,
        end_at datetime2(0) NOT NULL,
        is_completed bit NOT NULL CONSTRAINT DF_TimeBlock_Completed DEFAULT 0,
        CONSTRAINT PK_TimeBlock PRIMARY KEY (item_id, block_no),
        CONSTRAINT FK_TimeBlock_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id) ON DELETE CASCADE,
        CONSTRAINT CK_TimeBlock_Number CHECK (block_no > 0),
        CONSTRAINT CK_TimeBlock_Times CHECK (start_at < end_at),
        CONSTRAINT CK_TimeBlock_SameDay CHECK (CONVERT(date,start_at) = CONVERT(date,end_at))
    );

    -- A habit's days are in HabitDay.
    CREATE TABLE dbo.Habit (
        habit_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Habit PRIMARY KEY,
        owner_id int NOT NULL,
        title nvarchar(200) NOT NULL,
        target_amount int NULL,
        target_unit nvarchar(50) NULL,
        start_time time(0) NULL,
        duration_minutes int NULL,
        is_active bit NOT NULL CONSTRAINT DF_Habit_Active DEFAULT 1,
        CONSTRAINT FK_Habit_Owner FOREIGN KEY (owner_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT CK_Habit_Target CHECK (target_amount > 0),
        CONSTRAINT CK_Habit_Duration CHECK (duration_minutes > 0),
        CONSTRAINT CK_Habit_TimePair CHECK ((start_time IS NULL AND duration_minutes IS NULL)
            OR (start_time IS NOT NULL AND duration_minutes IS NOT NULL)),
        CONSTRAINT CK_Habit_TargetPair CHECK ((target_amount IS NULL AND target_unit IS NULL)
            OR (target_amount IS NOT NULL AND target_unit IS NOT NULL))
    );

    CREATE TABLE dbo.HabitDay (
        habit_id int NOT NULL,
        day_id int NOT NULL,
        CONSTRAINT PK_HabitDay PRIMARY KEY (habit_id, day_id),
        CONSTRAINT FK_HabitDay_Habit FOREIGN KEY (habit_id) REFERENCES dbo.Habit(habit_id) ON DELETE CASCADE,
        CONSTRAINT FK_HabitDay_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
    );

    -- One row for each day the habit was done.
    CREATE TABLE dbo.HabitLog (
        habit_id int NOT NULL,
        log_date date NOT NULL,
        logged_at datetime2(0) NOT NULL CONSTRAINT DF_HabitLog_Logged DEFAULT SYSUTCDATETIME(),
        CONSTRAINT PK_HabitLog PRIMARY KEY (habit_id, log_date),
        CONSTRAINT FK_HabitLog_Habit FOREIGN KEY (habit_id) REFERENCES dbo.Habit(habit_id) ON DELETE CASCADE
    );

    CREATE TABLE dbo.Delegation (
        delegation_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Delegation PRIMARY KEY,
        owner_id int NOT NULL,
        delegate_id int NOT NULL,
        permission varchar(4) NOT NULL,
        status varchar(8) NOT NULL CONSTRAINT DF_Delegation_Status DEFAULT 'Pending',
        message nvarchar(1000) NULL,
        requested_at datetime2(0) NOT NULL CONSTRAINT DF_Delegation_Requested DEFAULT SYSUTCDATETIME(),
        responded_at datetime2(0) NULL,
        ended_at datetime2(0) NULL,
        CONSTRAINT FK_Delegation_Owner FOREIGN KEY (owner_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_Delegation_Delegate FOREIGN KEY (delegate_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT CK_Delegation_Permission CHECK (permission IN ('View','Edit')),
        CONSTRAINT CK_Delegation_Status CHECK (status IN ('Pending','Approved','Denied','Revoked')),
        CONSTRAINT CK_Delegation_DifferentUsers CHECK (owner_id <> delegate_id)
    );
    -- Two people can have only one open request or access at a time. Old ones stay as history.
    CREATE UNIQUE INDEX UX_Delegation_Live ON dbo.Delegation(owner_id,delegate_id)
        WHERE status IN ('Pending','Approved');

    -- No message column: the text is made from the type, the item and the people involved.
    CREATE TABLE dbo.Notification (
        notification_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Notification PRIMARY KEY,
        recipient_id int NOT NULL,
        type varchar(20) NOT NULL,
        item_id int NULL,
        delegation_id int NULL,
        is_read bit NOT NULL CONSTRAINT DF_Notification_Read DEFAULT 0,
        created_at datetime2(0) NOT NULL CONSTRAINT DF_Notification_Created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_Notification_Recipient FOREIGN KEY (recipient_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_Notification_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id) ON DELETE SET NULL,
        CONSTRAINT FK_Notification_Delegation FOREIGN KEY (delegation_id) REFERENCES dbo.Delegation(delegation_id),
        CONSTRAINT CK_Notification_Type CHECK (type IN ('RequestReceived','RequestApproved','RequestDenied',
            'AccessRevoked','ItemAdded','ItemChanged','ItemDeleted','TaskUnscheduled'))
    );

    -- SQL Server won't make views and triggers mid-script, so EXEC runs each one
    -- separately. They still all succeed or all fail together.

    -- A Power User is anyone with at least one approved access request.
    EXEC(N'CREATE VIEW dbo.vw_PowerUser AS
        SELECT DISTINCT delegate_id AS user_id
        FROM dbo.Delegation
        WHERE status = ''Approved'';');

    -- How many of each task's time blocks are done. With the deadline, this gives its status.
    EXEC(N'CREATE VIEW dbo.vw_TaskProgress AS
        SELECT t.item_id, t.deadline, COUNT(tb.block_no) AS blocks,
               COALESCE(SUM(CAST(tb.is_completed AS int)), 0) AS blocks_done
        FROM dbo.Task AS t
        LEFT JOIN dbo.TimeBlock AS tb ON tb.item_id = t.item_id
        GROUP BY t.item_id, t.deadline;');

    -- Every booked time with its item, and whether that item is an event or a task.
    EXEC(N'CREATE VIEW dbo.vw_CalendarBlocks AS
        SELECT ci.item_id, ci.owner_id, ci.title,
               CASE WHEN e.item_id IS NOT NULL THEN ''Event'' ELSE ''Task'' END AS item_type,
               ci.category_id, ci.created_by, ci.last_edited_by, tb.block_no, tb.start_at, tb.end_at,
               tb.is_completed, DATEDIFF(minute,tb.start_at,tb.end_at) AS duration_minutes
        FROM dbo.CalendarItem AS ci
        JOIN dbo.TimeBlock AS tb ON tb.item_id = ci.item_id
        LEFT JOIN dbo.Event AS e ON e.item_id = ci.item_id;');

    -- Minutes booked per person per day, for spotting overloaded days.
    EXEC(N'CREATE VIEW dbo.vw_BlockMinutes AS
        SELECT ci.owner_id, CONVERT(date,tb.start_at) AS [day],
               SUM(DATEDIFF_BIG(second,tb.start_at,tb.end_at)) / 60.0 AS minutes
        FROM dbo.CalendarItem AS ci
        JOIN dbo.TimeBlock AS tb ON tb.item_id = ci.item_id
        GROUP BY ci.owner_id, CONVERT(date,tb.start_at);');

    -- An Admin can't be given access to someone's calendar.
    EXEC(N'CREATE TRIGGER dbo.trg_NoAdminDelegate ON dbo.Delegation AFTER INSERT, UPDATE AS
    BEGIN
        SET NOCOUNT ON;
        IF EXISTS (SELECT 1 FROM inserted AS i
                   JOIN dbo.AppUser AS u ON u.user_id = i.delegate_id
                   WHERE u.role = ''Admin'')
            THROW 50020, ''Admins cannot be delegates.'', 1;
    END;');

    -- When a user is suspended or deleted, any access they gave or got ends.
    EXEC(N'CREATE TRIGGER dbo.trg_UserStatusEndsDelegations ON dbo.AppUser AFTER UPDATE AS
    BEGIN
        SET NOCOUNT ON;
        IF NOT UPDATE(status) RETURN;
        UPDATE d SET status = ''Revoked'', ended_at = SYSUTCDATETIME()
        FROM dbo.Delegation AS d
        JOIN inserted AS i ON i.user_id IN (d.owner_id, d.delegate_id)
        WHERE i.status IN (''Suspended'',''Deleted'') AND d.status = ''Approved'';
        UPDATE d SET status = ''Denied'', responded_at = SYSUTCDATETIME()
        FROM dbo.Delegation AS d
        JOIN inserted AS i ON i.user_id IN (d.owner_id, d.delegate_id)
        WHERE i.status IN (''Suspended'',''Deleted'') AND d.status = ''Pending'';
    END;');

    COMMIT TRANSACTION;
    PRINT 'TimeWise created: 18 empty tables, 4 views and 2 triggers. Run 02_verify_timewise.sql next.';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;

-- Left for the final submission: logins and permissions, repeating events, the
-- starting rows (weekdays, default settings) and scheduling. No sample data is added.
-- Deleting a calendar item also deletes its Event/Task row and time blocks, and
-- removes it from notifications. Users, access requests and categories are never
-- deleted, only marked Deleted, Revoked or hidden, so their history stays.
