-- 0002_recovery_call_summary.sql — add a separate free-text summary column
-- The transcript holds the raw conversation; summary holds Fonio's short recap.

ALTER TABLE recovery_call ADD COLUMN summary TEXT;
