-- Run this after 01_create_timewise.sql. It only looks; it changes nothing.
-- It checks the database matches the design in ERD_Group_6.pdf.
USE TimeWise;
GO
SET NOCOUNT ON;
IF DB_NAME() <> N'TimeWise'
    THROW 50001, 'Wrong database. Select TimeWise first.', 1;

-- Should show: 18 tables, 18 primary keys, 23 foreign keys, 4 views, 2 triggers.
SELECT DB_NAME() AS database_name,
    (SELECT COUNT(*) FROM sys.tables WHERE is_ms_shipped = 0) AS table_count,
    (SELECT COUNT(*) FROM sys.key_constraints WHERE type = 'PK') AS primary_key_count,
    (SELECT COUNT(*) FROM sys.foreign_keys) AS foreign_key_count,
    (SELECT COUNT(*) FROM sys.views WHERE is_ms_shipped = 0) AS view_count,
    (SELECT COUNT(*) FROM sys.triggers WHERE parent_class = 1) AS trigger_count;

-- Every column, its type, whether it numbers itself, and whether it can be empty.
SELECT t.name AS table_name, c.column_id, c.name AS column_name,
    ty.name AS data_type,
    CASE WHEN ty.name IN ('nvarchar','nchar') AND c.max_length <> -1
         THEN c.max_length / 2 ELSE c.max_length END AS max_length,
    c.precision, c.scale, c.is_nullable, c.is_identity
FROM sys.tables AS t
JOIN sys.columns AS c ON c.object_id = t.object_id
JOIN sys.types AS ty ON ty.user_type_id = c.user_type_id
WHERE t.is_ms_shipped = 0
ORDER BY t.name, c.column_id;

-- Each table's primary key. Keys made of two columns take two rows.
SELECT OBJECT_NAME(k.parent_object_id) AS table_name,
    k.name AS primary_key, c.name AS column_name, ic.key_ordinal
FROM sys.key_constraints AS k
JOIN sys.index_columns AS ic ON ic.object_id = k.parent_object_id
    AND ic.index_id = k.unique_index_id
JOIN sys.columns AS c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
WHERE k.type = 'PK'
ORDER BY table_name, ic.key_ordinal;

-- Every link between tables. The last two columns should both be 0 (link switched on and checked).
SELECT fk.name AS foreign_key,
    OBJECT_NAME(fk.parent_object_id) AS child_table,
    COL_NAME(fkc.parent_object_id,fkc.parent_column_id) AS child_column,
    OBJECT_NAME(fk.referenced_object_id) AS parent_table,
    COL_NAME(fkc.referenced_object_id,fkc.referenced_column_id) AS parent_column,
    fk.delete_referential_action_desc AS on_delete,
    fk.is_disabled, fk.is_not_trusted
FROM sys.foreign_keys AS fk
JOIN sys.foreign_key_columns AS fkc ON fkc.constraint_object_id = fk.object_id
ORDER BY child_table, foreign_key;

DBCC CHECKCONSTRAINTS WITH ALL_CONSTRAINTS;

IF (SELECT COUNT(*) FROM sys.tables WHERE is_ms_shipped = 0) <> 18
    THROW 50010, 'Expected exactly 18 tables.', 1;
IF (SELECT COUNT(*) FROM sys.key_constraints WHERE type = 'PK') <> 18
    THROW 50011, 'Expected exactly 18 primary keys.', 1;
IF (SELECT COUNT(*) FROM sys.foreign_keys) <> 23
    THROW 50012, 'Expected exactly 23 foreign keys.', 1;
IF EXISTS (SELECT 1 FROM sys.foreign_keys WHERE is_disabled = 1 OR is_not_trusted = 1)
    THROW 50013, 'A foreign key is disabled or untrusted.', 1;
IF (SELECT COUNT(*) FROM sys.views WHERE is_ms_shipped = 0) <> 4
    THROW 50014, 'Expected exactly 4 views.', 1;
IF (SELECT COUNT(*) FROM sys.triggers WHERE parent_class = 1 AND is_disabled = 0) <> 2
    THROW 50015, 'Expected exactly 2 enabled triggers.', 1;

-- Fail if any of the old columns we removed are still there.
IF EXISTS (SELECT 1 FROM sys.columns
           WHERE (object_id = OBJECT_ID(N'dbo.VerificationCode') AND name = 'expires_at')
              OR (object_id = OBJECT_ID(N'dbo.CalendarItem') AND name = 'item_type')
              OR (object_id = OBJECT_ID(N'dbo.EventSeries') AND name IN ('owner_id','frequency'))
              OR (object_id = OBJECT_ID(N'dbo.Task') AND name = 'status')
              OR (object_id = OBJECT_ID(N'dbo.Habit') AND name = 'frequency')
              OR (object_id = OBJECT_ID(N'dbo.Notification') AND name = 'message'))
    THROW 50016, 'A column removed for 3NF is still there. This is the old schema: drop TimeWise and run 01_create_timewise.sql again.', 1;
IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = 'CK_AppUser_Role'
           AND definition LIKE '%Power%')
    THROW 50017, 'AppUser.role still allows Power. A Power User comes from vw_PowerUser.', 1;

PRINT 'Object counts, foreign keys, triggers and 3NF columns passed. Review the results above.';
