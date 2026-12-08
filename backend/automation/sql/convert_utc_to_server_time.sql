/*
  One-time conversion: existing UTC timestamps -> server local time (Central).

  From now on the app stores every time as the server's own wall-clock time
  (settings.USE_TZ = False). Rows written before that are mixed:
    - claims_data.processed_date, rule_engine.created_at and
      rule_engine_scheduledjob.created_at/updated_at were always UTC
      (Django auto_now / auto_now_add).
    - rule_engine_processed.processed_at is mostly already Central time
      (datetime.now()), but runs saved with timezone.now() are UTC.
      Those are found by comparing with the run's first claim: if they are
      within 20 minutes of each other, both are UTC.

  HOW TO RUN
    1. Stop the backend and the scheduler (so no new rows arrive mid-way).
    2. Run the PREVIEW section and check the numbers.
    3. Run the UPDATE section. It is one transaction: it rolls back on error.
    4. Deploy the new code (USE_TZ = False) and start the services again.
  Run it ONCE only: a second run would shift the same rows again.

  'Central Standard Time' is the Windows zone name for US Central and handles
  CST/CDT automatically. The expression works whether the columns are
  datetime2 or datetimeoffset: the stored wall clock is read as UTC, converted
  to Central, and written back as a plain wall-clock value.
*/

USE [automation];
GO

/* ---------------- PREVIEW ---------------- */
SELECT TOP (20)
       id, processed_date AS stored_utc,
       CAST(CAST(processed_date AS datetime2) AT TIME ZONE 'UTC'
            AT TIME ZONE 'Central Standard Time' AS datetime2) AS becomes_central
FROM dbo.claims_data
ORDER BY id DESC;

SELECT p.id, p.rule_name, p.processed_at AS stored, c.first_claim AS first_claim_utc
FROM dbo.rule_engine_processed p
JOIN (SELECT rule_engine_id, MIN(CAST(processed_date AS datetime2)) AS first_claim
      FROM dbo.claims_data GROUP BY rule_engine_id) c
  ON c.rule_engine_id = CAST(p.id AS varchar(255))
WHERE ABS(DATEDIFF(MINUTE, CAST(p.processed_at AS datetime2), c.first_claim)) <= 20
ORDER BY p.id DESC;   -- these runs are UTC and will be converted
GO

/* ---------------- UPDATE ---------------- */
SET XACT_ABORT ON;
BEGIN TRANSACTION;

-- 1) Runs stored in UTC (decided BEFORE claims_data is converted).
UPDATE p
SET processed_at = CAST(CAST(p.processed_at AS datetime2) AT TIME ZONE 'UTC'
                        AT TIME ZONE 'Central Standard Time' AS datetime2)
FROM dbo.rule_engine_processed p
JOIN (SELECT rule_engine_id, MIN(CAST(processed_date AS datetime2)) AS first_claim
      FROM dbo.claims_data GROUP BY rule_engine_id) c
  ON c.rule_engine_id = CAST(p.id AS varchar(255))
WHERE ABS(DATEDIFF(MINUTE, CAST(p.processed_at AS datetime2), c.first_claim)) <= 20;

-- 2) Claims: always UTC.
UPDATE dbo.claims_data
SET processed_date = CAST(CAST(processed_date AS datetime2) AT TIME ZONE 'UTC'
                          AT TIME ZONE 'Central Standard Time' AS datetime2);

-- 3) Other auto timestamps: always UTC.
UPDATE dbo.rule_engine
SET created_at = CAST(CAST(created_at AS datetime2) AT TIME ZONE 'UTC'
                      AT TIME ZONE 'Central Standard Time' AS datetime2);

UPDATE dbo.rule_engine_scheduledjob
SET created_at = CAST(CAST(created_at AS datetime2) AT TIME ZONE 'UTC'
                      AT TIME ZONE 'Central Standard Time' AS datetime2),
    updated_at = CAST(CAST(updated_at AS datetime2) AT TIME ZONE 'UTC'
                      AT TIME ZONE 'Central Standard Time' AS datetime2);

COMMIT TRANSACTION;
GO
