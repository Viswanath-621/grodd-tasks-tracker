-- =====================================================================
-- GRODD TASKS TRACKER - SQL SERVER SETUP SCRIPT
-- Run this in SSMS (SQL Server Management Studio)
-- =====================================================================

IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = N'GroddTasksDB')
BEGIN
    CREATE DATABASE GroddTasksDB;
END
GO

USE GroddTasksDB;
GO

-- 1. Tasks Table
IF OBJECT_ID(N'dbo.Tasks', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Tasks (
        TaskID INT IDENTITY(1,1) PRIMARY KEY,
        TaskDate DATE NOT NULL,
        TaskTime VARCHAR(5) NOT NULL,          -- Format: 'HH:mm' (24-hour)
        Title NVARCHAR(255) NOT NULL,
        IsDone BIT NOT NULL DEFAULT 0,
        OverrideStrike BIT NOT NULL DEFAULT 0,
        IsAlerted BIT NOT NULL DEFAULT 0,
        CreatedAt DATETIME DEFAULT GETDATE()
    );
END
GO

-- 2. User Settings Table (Stores selected Avatar Theme)
IF OBJECT_ID(N'dbo.AppSettings', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.AppSettings (
        SettingKey NVARCHAR(50) PRIMARY KEY,
        SettingValue NVARCHAR(100) NOT NULL
    );

    INSERT INTO dbo.AppSettings (SettingKey, SettingValue)
    VALUES ('AvatarTheme', N'🎲 Random Mix (Dynamic)');
END
GO

-- 3. Seed Sample Tasks for Today (Only if table is empty)
IF NOT EXISTS (SELECT 1 FROM dbo.Tasks)
BEGIN
    DECLARE @Today DATE = CAST(GETDATE() AS DATE);
    INSERT INTO dbo.Tasks (TaskDate, TaskTime, Title, IsDone, OverrideStrike, IsAlerted)
    VALUES
        (@Today, '03:30', N'Wake up', 1, 0, 1),
        (@Today, '05:00', N'Home pooja', 1, 0, 1),
        (@Today, '06:00', N'Srinu pooja', 1, 0, 1),
        (@Today, '08:00', N'Breakfast', 1, 0, 1),
        (@Today, '08:30', N'Read book', 1, 0, 1),
        (@Today, '09:00', N'Office WFH login', 0, 0, 0),
        (@Today, '12:00', N'Call with QA for signoff and raise ICMs', 0, 0, 0),
        (@Today, '13:00', N'Lunch', 0, 0, 0),
        (@Today, '15:30', N'Shashank call', 0, 0, 0),
        (@Today, '16:00', N'Sparjan call', 0, 0, 0),
        (@Today, '17:00', N'Evng pooja', 0, 0, 0),
        (@Today, '19:00', N'Office WFH login', 0, 0, 0),
        (@Today, '19:30', N'Pod 1 call', 0, 0, 0),
        (@Today, '19:45', N'Pod 3 call', 0, 0, 0),
        (@Today, '20:00', N'SRN rotation call (Harika)', 0, 0, 0),
        (@Today, '21:00', N'Dinner', 0, 0, 0),
        (@Today, '21:30', N'Read book', 0, 0, 0),
        (@Today, '22:00', N'Sleep', 0, 0, 0);
END
GO
