-- Loyalty sample schema (SQL Server). Idempotent. Points are an append-only ledger; balance is derived.
IF DB_ID('LoyaltyDb') IS NULL CREATE DATABASE LoyaltyDb;
GO
USE LoyaltyDb;
GO
IF OBJECT_ID('dbo.PointsLedger') IS NULL
CREATE TABLE dbo.PointsLedger (
  Id bigint IDENTITY PRIMARY KEY,
  CustomerId nvarchar(64) NOT NULL,
  OrderId nvarchar(64) NULL,
  Points int NOT NULL,
  Reason nvarchar(32) NOT NULL,
  CreatedUtc datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_PointsLedger_Order')
CREATE UNIQUE INDEX UX_PointsLedger_Order ON dbo.PointsLedger (CustomerId, OrderId) WHERE OrderId IS NOT NULL;
GO
