-- TimeWise sample data: run this after 01_create_timewise.sql (in SSMS, press F5).
-- It fills the empty tables with the starting rows (weekdays, default settings, categories) and
-- realistic sample users, events, tasks, habits and delegations.
--
-- Every sample user's password is  TimeWise1!
--   admin@timewise.com  Admin
--   sara@example.com    Power User (Ahmed approved her access to his calendar)
--   ali@example.com     General User
--
-- Dates are worked out from the Monday of the current week, so the calendar always shows this
-- week and the next. It stops, and adds nothing, if TimeWise already has users.
USE TimeWise;
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
IF EXISTS (SELECT 1 FROM dbo.AppUser)
    THROW 50003, 'TimeWise already has data. No changes made.', 1;

-- Monday of this week, whatever the server's first day of the week is.
DECLARE @mon date = DATEADD(day, -((DATEPART(weekday, GETDATE()) + @@DATEFIRST - 2) % 7), CAST(GETDATE() AS date));
DECLARE @today date = CAST(GETDATE() AS date);
-- The same password for every sample user: TimeWise1!  (PBKDF2-SHA256, made by app/accounts.py)
DECLARE @pw varchar(255) = 'pbkdf2_sha256$120000$7e1bbb5ad037539da277668b650b8e67$053a0ab4832177d54022006f09edf1b426de7b85a3ba95c73a4580b20a37b8a0';

BEGIN TRY
    BEGIN TRANSACTION;

    -- Starting rows. Weekday numbers: 1 = Monday ... 7 = Sunday.
    INSERT dbo.Weekday (day_id, day_name) VALUES
        (1,N'Monday'),(2,N'Tuesday'),(3,N'Wednesday'),(4,N'Thursday'),(5,N'Friday'),(6,N'Saturday'),(7,N'Sunday');
    INSERT dbo.SystemSettings (settings_id, work_start, work_end, buffer_minutes) VALUES (1, '09:00', '17:00', 10);
    INSERT dbo.SystemDayOff (day_id) VALUES (6),(7);

    SET IDENTITY_INSERT dbo.Category ON;
    INSERT dbo.Category (category_id, name, color, is_active) VALUES
        (1,N'Work','#4F7BD9',1),(2,N'Study','#8E6CC9',1),(3,N'Personal','#3FA67A',1),
        (4,N'Health','#D9822B',1),(5,N'Family','#C9566E',1),(6,N'Errands','#9AA0A6',0);
    SET IDENTITY_INSERT dbo.Category OFF;

    SET IDENTITY_INSERT dbo.AppUser ON;
    INSERT dbo.AppUser (user_id, full_name, email, password_hash, role, status, work_start, work_end, buffer_minutes, custom_days_off) VALUES
        (1, N'Hina Siddiqui', N'admin@timewise.com', @pw, 'Admin',   'Active',     NULL, NULL, NULL, 0),
        (2, N'Ali Raza',      N'ali@example.com',    @pw, 'General', 'Active',     '08:00', '18:00', 15, 0),
        (3, N'Sara Khan',     N'sara@example.com',   @pw, 'General', 'Active',     NULL, NULL, NULL, 0),
        (4, N'Ahmed Raza',    N'ahmed@example.com',  @pw, 'General', 'Active',     NULL, NULL, NULL, 0),
        (5, N'Fatima Noor',   N'fatima@example.com', @pw, 'General', 'Active',     '10:00', '18:00', NULL, 1),
        (6, N'Bilal Ahmed',   N'bilal@example.com',  @pw, 'General', 'Active',     NULL, NULL, 5, 0),
        (7, N'Zainab Ali',    N'zainab@example.com', @pw, 'General', 'Active',     NULL, NULL, NULL, 0),
        (8, N'Usman Tariq',   N'usman@example.com',  @pw, 'General', 'Active',     NULL, NULL, NULL, 0),
        (9, N'Ayesha Malik',  N'ayesha@example.com', @pw, 'General', 'Active',     NULL, NULL, NULL, 0),
        (10,N'Hamza Iqbal',   N'hamza@example.com',  @pw, 'General', 'Suspended',  NULL, NULL, NULL, 0),
        (11,N'Maryam Shah',   N'maryam@example.com', @pw, 'General', 'Unverified', NULL, NULL, NULL, 0),
        (12,N'Omar Farooq',   N'omar@timewise.com',  @pw, 'Admin',   'Active',     NULL, NULL, NULL, 0);
    SET IDENTITY_INSERT dbo.AppUser OFF;
    -- Fatima works Tuesday to Saturday.
    INSERT dbo.UserDayOff (user_id, day_id) VALUES (5,1),(5,7);

    INSERT dbo.VerificationCode (user_id, code, purpose, created_at, used_at) VALUES
        (2,'482913','Verify',DATEADD(day,-30,SYSUTCDATETIME()),DATEADD(day,-30,SYSUTCDATETIME())),
        (3,'190427','Verify',DATEADD(day,-28,SYSUTCDATETIME()),DATEADD(day,-28,SYSUTCDATETIME())),
        (2,'771204','Reset', DATEADD(day,-3,SYSUTCDATETIME()), DATEADD(day,-3,SYSUTCDATETIME())),
        (11,'550318','Verify',DATEADD(day,-1,SYSUTCDATETIME()), NULL);

    -- A weekly lecture for Ali on Mondays and Wednesdays, this week and next.
    SET IDENTITY_INSERT dbo.EventSeries ON;
    INSERT dbo.EventSeries (series_id, start_date, end_date, start_time, end_time) VALUES
        (1, @mon, DATEADD(day, 11, @mon), '11:00', '12:30');
    SET IDENTITY_INSERT dbo.EventSeries OFF;
    INSERT dbo.SeriesDay (series_id, day_id) VALUES (1,1),(1,3);

    -- Every calendar item. Items 101-114 are events, 201-213 are tasks.
    SET IDENTITY_INSERT dbo.CalendarItem ON;
    INSERT dbo.CalendarItem (item_id, owner_id, created_by, last_edited_by, category_id, title, updated_at) VALUES
        (101,2,2,NULL,1,N'Team sync',NULL),
        (102,2,2,NULL,2,N'CS355 lecture',NULL),
        (103,2,2,NULL,2,N'CS355 lecture',NULL),
        (104,2,2,NULL,2,N'CS355 lecture',NULL),
        (105,2,2,NULL,2,N'CS355 lecture',NULL),
        (106,2,2,NULL,4,N'Dentist appointment',NULL),
        (107,2,2,NULL,3,N'Gym',NULL),
        (108,2,2,NULL,1,N'Budget review',NULL),
        (109,3,3,NULL,1,N'Client call',NULL),
        (110,3,3,NULL,4,N'Yoga class',NULL),
        (111,4,4,NULL,1,N'Board meeting',NULL),
        (112,4,3,3,1,N'Site visit',SYSUTCDATETIME()),
        (113,5,5,NULL,2,N'Chemistry lab',NULL),
        (114,6,6,NULL,3,N'Football practice',NULL),
        (201,2,2,NULL,1,N'Finish quarterly report',NULL),
        (202,2,2,NULL,2,N'DB project report',NULL),
        (203,2,2,NULL,2,N'Read chapter 7',NULL),
        (204,2,2,NULL,1,N'Submit expense claim',NULL),
        (205,3,3,NULL,1,N'Prepare slides',NULL),
        (206,4,3,3,1,N'Review contracts',SYSUTCDATETIME()),
        (207,5,5,NULL,2,N'Write lab report',NULL),
        (208,6,6,NULL,3,N'Plan team kit order',NULL),
        (209,7,7,NULL,2,N'Revise for midterm',NULL),
        (210,8,8,NULL,1,N'Update CV',NULL),
        (211,9,9,NULL,1,N'Prepare budget sheet',NULL),
        (212,3,3,NULL,5,N'Book family dinner',NULL),
        (213,2,2,NULL,4,N'Renew gym membership',NULL);
    SET IDENTITY_INSERT dbo.CalendarItem OFF;

    INSERT dbo.Event (item_id, location, series_id, is_detached) VALUES
        (101,N'Room 2',NULL,0),(102,N'C-007',1,0),(103,N'C-007',1,0),(104,N'C-007',1,0),(105,N'C-007',1,0),
        (106,N'City Dental Clinic',NULL,0),(107,N'Campus gym',NULL,0),(108,N'Room 4',NULL,0),
        (109,N'Online',NULL,0),(110,N'Studio B',NULL,0),(111,N'Head office',NULL,0),(112,N'Site 3',NULL,0),
        (113,N'Lab 2',NULL,0),(114,N'Sports ground',NULL,0);

    -- Task deadlines: (item, days after this Monday, time). Item 204's deadline was last Friday.
    INSERT dbo.Task (item_id, deadline, duration_minutes, priority)
    SELECT item_id, CAST(CAST(DATEADD(day, d, @mon) AS datetime) + CAST(t AS datetime) AS datetime2(0)), mins, pri
    FROM (VALUES (201,4,'18:00',240,'High'),(202,3,'17:00',120,'High'),(203,7,'12:00',90,'Medium'),
                 (204,-3,'17:00',30,'Low'),(205,2,'17:00',120,'Medium'),(206,4,'17:00',180,'High'),
                 (207,4,'12:00',120,'Medium'),(208,8,'17:00',60,'Low'),(209,9,'17:00',300,'High'),
                 (210,10,'12:00',90,'Medium'),(211,3,'17:00',150,'High'),(212,4,'17:00',30,'Low'),
                 (213,11,'17:00',30,'Low')) AS v(item_id, d, t, mins, pri);

    -- Time blocks: (item, block, days after this Monday, start, end, done).
    INSERT dbo.TimeBlock (item_id, block_no, start_at, end_at, is_completed)
    SELECT item_id, block_no,
           CAST(CAST(DATEADD(day, d, @mon) AS datetime) + CAST(s AS datetime) AS datetime2(0)),
           CAST(CAST(DATEADD(day, d, @mon) AS datetime) + CAST(e AS datetime) AS datetime2(0)), done
    FROM (VALUES (101,1,0,'09:30','10:00',0),(102,1,0,'11:00','12:30',0),(103,1,2,'11:00','12:30',0),
                 (104,1,7,'11:00','12:30',0),(105,1,9,'11:00','12:30',0),(106,1,3,'15:00','16:00',0),
                 (107,1,1,'17:30','18:30',0),(108,1,1,'14:00','15:30',0),(109,1,0,'10:00','11:00',0),
                 (110,1,2,'18:00','19:00',0),(111,1,1,'10:00','12:00',0),(112,1,3,'13:00','16:00',0),
                 (113,1,2,'09:00','12:00',0),(114,1,4,'16:00','17:30',0),
                 (201,1,1,'09:00','11:00',1),(201,2,2,'14:00','16:00',0),(202,1,0,'13:00','15:00',1),
                 (205,1,1,'09:00','11:00',0),(206,1,2,'09:00','12:00',0),(207,1,3,'10:00','12:00',0),
                 (208,1,7,'14:00','15:00',0),(209,1,7,'09:00','12:00',0),(209,2,8,'09:00','11:00',0),
                 (210,1,8,'13:00','14:30',0),(211,1,1,'13:00','15:30',1),(212,1,2,'15:00','15:30',0))
         AS v(item_id, block_no, d, s, e, done);

    -- Habits (Module 4) and the days they were done.
    SET IDENTITY_INSERT dbo.Habit ON;
    INSERT dbo.Habit (habit_id, owner_id, title, target_amount, target_unit, start_time, duration_minutes, is_active) VALUES
        (1,2,N'Morning run',3,N'km','07:00',30,1),
        (2,2,N'Read',20,N'pages',NULL,NULL,1),
        (3,2,N'Drink water',8,N'glasses',NULL,NULL,1),
        (4,3,N'Meditate',NULL,NULL,'06:30',15,1),
        (5,5,N'Practice Urdu',NULL,NULL,NULL,NULL,0);
    SET IDENTITY_INSERT dbo.Habit OFF;
    INSERT dbo.HabitDay (habit_id, day_id) VALUES
        (1,1),(1,3),(1,5),(2,1),(2,2),(2,3),(2,4),(2,5),(2,6),(2,7),
        (3,1),(3,2),(3,3),(3,4),(3,5),(3,6),(3,7),(4,1),(4,2),(4,3),(4,4),(4,5),(5,6);
    -- Habit logs, counted back from today so the streaks are alive whenever this script is run.
    -- Each habit is logged on the days it is due between from_day and to_day (days from today),
    -- except for an optional gap that breaks the streak. Weekdays: 1 = Monday ... 7 = Sunday.
    --   Morning run (Mon/Wed/Fri): three weeks, with a missed stretch 9 to 11 days ago.
    --   Read (daily): the last six days including today. Drink water (daily): the last two days.
    --   Meditate (Mon to Fri): the last six days, not yet today. Practice Urdu is inactive.
    WITH n AS (SELECT number AS k FROM master.dbo.spt_values WHERE type = 'P' AND number <= 40),
         habit_range AS (SELECT * FROM (VALUES (1,-20,0,-11,-9),(2,-5,0,1,0),(3,-2,-1,1,0),(4,-6,-1,1,0),(5,-20,-8,1,0))
                         AS v(habit_id, from_day, to_day, gap_from, gap_to)),
         due_days AS (SELECT r.habit_id, r.from_day + n.k AS day_offset, DATEADD(day, r.from_day + n.k, @today) AS dt,
                             r.gap_from, r.gap_to
                      FROM habit_range AS r JOIN n ON n.k <= r.to_day - r.from_day)
    INSERT dbo.HabitLog (habit_id, log_date)
    SELECT due_days.habit_id, due_days.dt
    FROM due_days JOIN dbo.HabitDay AS hd ON hd.habit_id = due_days.habit_id
         AND hd.day_id = ((DATEPART(weekday, due_days.dt) + @@DATEFIRST - 2) % 7) + 1
    WHERE due_days.day_offset NOT BETWEEN due_days.gap_from AND due_days.gap_to;

    -- Delegations (Module 5): Sara manages Ahmed's calendar, so she is a Power User.
    SET IDENTITY_INSERT dbo.Delegation ON;
    INSERT dbo.Delegation (delegation_id, owner_id, delegate_id, permission, status, message, requested_at, responded_at, ended_at) VALUES
        (1,4,3,'Edit','Approved',N'I can help book your meetings.',DATEADD(day,-20,SYSUTCDATETIME()),DATEADD(day,-19,SYSUTCDATETIME()),NULL),
        (2,4,2,'View','Pending', N'Could I see your week to plan our project?',DATEADD(day,-1,SYSUTCDATETIME()),NULL,NULL),
        (3,2,5,'Edit','Denied',  NULL,DATEADD(day,-10,SYSUTCDATETIME()),DATEADD(day,-9,SYSUTCDATETIME()),NULL),
        (4,3,7,'View','Approved',N'To plan our study group.',DATEADD(day,-8,SYSUTCDATETIME()),DATEADD(day,-8,SYSUTCDATETIME()),NULL),
        (5,9,8,'Edit','Revoked', NULL,DATEADD(day,-40,SYSUTCDATETIME()),DATEADD(day,-39,SYSUTCDATETIME()),DATEADD(day,-5,SYSUTCDATETIME())),
        (6,3,2,'View','Pending', N'So I can see when you are free.',DATEADD(hour,-5,SYSUTCDATETIME()),NULL,NULL);
    SET IDENTITY_INSERT dbo.Delegation OFF;

    -- Each notification has its own time, counted back from now, so they read like a real week.
    INSERT dbo.Notification (recipient_id, type, item_id, delegation_id, is_read, created_at) VALUES
        (4,'RequestReceived',NULL,1,1,DATEADD(day,-20,SYSUTCDATETIME())),
        (3,'RequestApproved',NULL,1,1,DATEADD(day,-19,SYSUTCDATETIME())),
        (4,'ItemAdded',112,1,0,DATEADD(hour,-52,SYSUTCDATETIME())),
        (4,'ItemChanged',206,1,0,DATEADD(hour,-27,SYSUTCDATETIME())),
        (4,'RequestReceived',NULL,2,0,DATEADD(hour,-24,SYSUTCDATETIME())),
        (5,'RequestDenied',NULL,3,1,DATEADD(day,-9,SYSUTCDATETIME())),
        (8,'AccessRevoked',NULL,5,1,DATEADD(day,-5,SYSUTCDATETIME())),
        (3,'RequestReceived',NULL,6,0,DATEADD(hour,-5,SYSUTCDATETIME())),
        (2,'TaskUnscheduled',203,NULL,0,DATEADD(hour,-2,SYSUTCDATETIME()));

    COMMIT TRANSACTION;
    PRINT 'Sample data loaded. Every sample password is TimeWise1!';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
