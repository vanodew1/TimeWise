-- TimeWise interim demo: run this entire file in SSMS (F5).
-- Creates a new empty database schema. Never drops existing data.
-- If TimeWise already contains tables, this script stops without changing them.
-- Based on ERD_Group_6.pdf, relation schema (18 tables).
-- IMPORTANT: this is the original-report schema from main at 7498b18, tested
-- on Aiman's laptop. interim-demo revised the design in d79d2f2; this SQL is
-- not yet reconciled with that newer ERD. See AIMAN_DEMO_GUIDE.md before use.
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
        CONSTRAINT CK_AppUser_Role CHECK (role IN ('General','Power','Admin')),
        CONSTRAINT CK_AppUser_Status CHECK (status IN ('Unverified','Active','Suspended','Deleted')),
        CONSTRAINT CK_AppUser_WorkHours CHECK (work_start < work_end),
        CONSTRAINT CK_AppUser_Buffer CHECK (buffer_minutes BETWEEN 0 AND 120)
    );

    CREATE TABLE dbo.VerificationCode (
        code_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_VerificationCode PRIMARY KEY,
        user_id int NOT NULL,
        code varchar(6) NOT NULL,
        purpose varchar(6) NOT NULL,
        created_at datetime2(0) NOT NULL CONSTRAINT DF_VerificationCode_Created DEFAULT SYSUTCDATETIME(),
        expires_at datetime2(0) NOT NULL,
        used_at datetime2(0) NULL,
        CONSTRAINT FK_VerificationCode_User FOREIGN KEY (user_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT CK_VerificationCode_Purpose CHECK (purpose IN ('Verify','Reset')),
        CONSTRAINT CK_VerificationCode_Code CHECK (DATALENGTH(code) = 6 AND code COLLATE Latin1_General_100_BIN2 NOT LIKE '%[^0-9]%'),
        CONSTRAINT CK_VerificationCode_Expiry CHECK (expires_at > created_at)
    );

    CREATE TABLE dbo.UserDayOff (
        user_id int NOT NULL,
        day_id int NOT NULL,
        CONSTRAINT PK_UserDayOff PRIMARY KEY (user_id, day_id),
        CONSTRAINT FK_UserDayOff_User FOREIGN KEY (user_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_UserDayOff_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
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

    CREATE TABLE dbo.EventSeries (
        series_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_EventSeries PRIMARY KEY,
        owner_id int NOT NULL,
        frequency varchar(6) NOT NULL,
        start_date date NOT NULL,
        end_date date NOT NULL,
        start_time time(0) NOT NULL,
        end_time time(0) NOT NULL,
        CONSTRAINT FK_EventSeries_Owner FOREIGN KEY (owner_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT CK_EventSeries_Frequency CHECK (frequency IN ('Daily','Weekly')),
        CONSTRAINT CK_EventSeries_Dates CHECK (start_date <= end_date),
        CONSTRAINT CK_EventSeries_Times CHECK (start_time < end_time)
    );

    CREATE TABLE dbo.SeriesDay (
        series_id int NOT NULL,
        day_id int NOT NULL,
        CONSTRAINT PK_SeriesDay PRIMARY KEY (series_id, day_id),
        CONSTRAINT FK_SeriesDay_Series FOREIGN KEY (series_id) REFERENCES dbo.EventSeries(series_id),
        CONSTRAINT FK_SeriesDay_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
    );

    CREATE TABLE dbo.CalendarItem (
        item_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_CalendarItem PRIMARY KEY,
        owner_id int NOT NULL,
        created_by int NOT NULL,
        last_edited_by int NULL,
        category_id int NULL,
        title nvarchar(200) NOT NULL,
        item_type varchar(5) NOT NULL,
        created_at datetime2(0) NOT NULL CONSTRAINT DF_CalendarItem_Created DEFAULT SYSUTCDATETIME(),
        updated_at datetime2(0) NULL,
        CONSTRAINT FK_CalendarItem_Owner FOREIGN KEY (owner_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_CalendarItem_Creator FOREIGN KEY (created_by) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_CalendarItem_Editor FOREIGN KEY (last_edited_by) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_CalendarItem_Category FOREIGN KEY (category_id) REFERENCES dbo.Category(category_id),
        CONSTRAINT CK_CalendarItem_Type CHECK (item_type IN ('Event','Task'))
    );

    CREATE TABLE dbo.Event (
        item_id int NOT NULL CONSTRAINT PK_Event PRIMARY KEY,
        location nvarchar(200) NULL,
        series_id int NULL,
        is_detached bit NOT NULL CONSTRAINT DF_Event_Detached DEFAULT 0,
        CONSTRAINT FK_Event_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id),
        CONSTRAINT FK_Event_Series FOREIGN KEY (series_id) REFERENCES dbo.EventSeries(series_id)
    );

    CREATE TABLE dbo.Task (
        item_id int NOT NULL CONSTRAINT PK_Task PRIMARY KEY,
        deadline datetime2(0) NOT NULL,
        duration_minutes int NOT NULL,
        priority varchar(6) NOT NULL,
        status varchar(12) NOT NULL CONSTRAINT DF_Task_Status DEFAULT 'Unscheduled',
        CONSTRAINT FK_Task_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id),
        CONSTRAINT CK_Task_Duration CHECK (duration_minutes > 0),
        CONSTRAINT CK_Task_Priority CHECK (priority IN ('Low','Medium','High')),
        CONSTRAINT CK_Task_Status CHECK (status IN ('Unscheduled','Scheduled','Completed','Missed'))
    );

    CREATE TABLE dbo.TimeBlock (
        item_id int NOT NULL,
        block_no int NOT NULL,
        start_at datetime2(0) NOT NULL,
        end_at datetime2(0) NOT NULL,
        is_completed bit NOT NULL CONSTRAINT DF_TimeBlock_Completed DEFAULT 0,
        CONSTRAINT PK_TimeBlock PRIMARY KEY (item_id, block_no),
        CONSTRAINT FK_TimeBlock_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id),
        CONSTRAINT CK_TimeBlock_Number CHECK (block_no > 0),
        CONSTRAINT CK_TimeBlock_Times CHECK (start_at < end_at),
        CONSTRAINT CK_TimeBlock_SameDay CHECK (CONVERT(date,start_at) = CONVERT(date,end_at))
    );

    CREATE TABLE dbo.Habit (
        habit_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Habit PRIMARY KEY,
        owner_id int NOT NULL,
        title nvarchar(200) NOT NULL,
        frequency varchar(6) NOT NULL,
        target_amount decimal(10,2) NULL,
        target_unit nvarchar(50) NULL,
        start_time time(0) NULL,
        duration_minutes int NULL,
        is_active bit NOT NULL CONSTRAINT DF_Habit_Active DEFAULT 1,
        CONSTRAINT FK_Habit_Owner FOREIGN KEY (owner_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT CK_Habit_Frequency CHECK (frequency IN ('Daily','Weekly')),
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
        CONSTRAINT FK_HabitDay_Habit FOREIGN KEY (habit_id) REFERENCES dbo.Habit(habit_id),
        CONSTRAINT FK_HabitDay_Weekday FOREIGN KEY (day_id) REFERENCES dbo.Weekday(day_id)
    );

    CREATE TABLE dbo.HabitLog (
        habit_id int NOT NULL,
        log_date date NOT NULL,
        logged_at datetime2(0) NOT NULL CONSTRAINT DF_HabitLog_Logged DEFAULT SYSUTCDATETIME(),
        CONSTRAINT PK_HabitLog PRIMARY KEY (habit_id, log_date),
        CONSTRAINT FK_HabitLog_Habit FOREIGN KEY (habit_id) REFERENCES dbo.Habit(habit_id)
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
    CREATE UNIQUE INDEX UX_Delegation_Live ON dbo.Delegation(owner_id,delegate_id)
        WHERE status IN ('Pending','Approved');

    CREATE TABLE dbo.Notification (
        notification_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Notification PRIMARY KEY,
        recipient_id int NOT NULL,
        type varchar(20) NOT NULL,
        message nvarchar(1000) NOT NULL,
        item_id int NULL,
        delegation_id int NULL,
        is_read bit NOT NULL CONSTRAINT DF_Notification_Read DEFAULT 0,
        created_at datetime2(0) NOT NULL CONSTRAINT DF_Notification_Created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_Notification_Recipient FOREIGN KEY (recipient_id) REFERENCES dbo.AppUser(user_id),
        CONSTRAINT FK_Notification_Item FOREIGN KEY (item_id) REFERENCES dbo.CalendarItem(item_id),
        CONSTRAINT FK_Notification_Delegation FOREIGN KEY (delegation_id) REFERENCES dbo.Delegation(delegation_id),
        CONSTRAINT CK_Notification_Type CHECK (type IN ('RequestReceived','RequestApproved','RequestDenied',
            'AccessRevoked','ItemAdded','ItemChanged','ItemDeleted','TaskUnscheduled'))
    );

    -- Dynamic batches allow CREATE VIEW inside this all-or-nothing schema transaction.
    EXEC(N'CREATE VIEW dbo.vw_CalendarBlocks AS
        SELECT ci.item_id, ci.owner_id, ci.title, ci.item_type, ci.category_id,
               ci.created_by, ci.last_edited_by, tb.block_no, tb.start_at, tb.end_at,
               tb.is_completed, DATEDIFF(minute,tb.start_at,tb.end_at) AS duration_minutes
        FROM dbo.CalendarItem AS ci
        JOIN dbo.TimeBlock AS tb ON tb.item_id = ci.item_id;');

    EXEC(N'CREATE VIEW dbo.vw_BlockMinutes AS
        SELECT ci.owner_id, CONVERT(date,tb.start_at) AS [day],
               SUM(DATEDIFF_BIG(second,tb.start_at,tb.end_at)) / 60.0 AS minutes
        FROM dbo.CalendarItem AS ci
        JOIN dbo.TimeBlock AS tb ON tb.item_id = ci.item_id
        GROUP BY ci.owner_id, CONVERT(date,tb.start_at);');

    COMMIT TRANSACTION;
    PRINT 'TimeWise created: 18 empty tables and 2 views. Run 02_verify_timewise.sql next.';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;

-- Final submission work: application permissions, subtype consistency, recurring
-- occurrences, initial settings/weekday rows, scheduling, and role transitions.
-- No sample users, passwords, or application data are inserted for this interim.
-- Foreign keys use NO ACTION: history is preserved; future deletion workflows
-- must explicitly remove dependent rows or mark records inactive/deleted.
