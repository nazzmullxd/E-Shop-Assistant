-- Phase 6 Part 11: indexes for paginated authentication event history.
-- Existing audit_logs rows and data are preserved.

BEGIN;

CREATE INDEX idx_audit_logs_action_created
    ON audit_logs (action, created_at DESC);

CREATE INDEX idx_audit_logs_actor_created
    ON audit_logs (actor_user_id, created_at DESC);

COMMIT;
