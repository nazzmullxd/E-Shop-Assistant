-- Phase 6 Part 10: shared privacy-preserving authentication rate-limit buckets.
-- Subjects are HMAC digests; raw IP addresses, emails, usernames and tokens are never stored.
CREATE TABLE auth_rate_limit_buckets (
    key_digest CHAR(64) PRIMARY KEY,
    scope VARCHAR(80) NOT NULL,
    hit_count INTEGER NOT NULL CHECK (hit_count > 0),
    window_started_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_auth_rate_limit_buckets_expiry
    ON auth_rate_limit_buckets (expires_at);
CREATE INDEX idx_auth_rate_limit_buckets_scope_updated
    ON auth_rate_limit_buckets (scope, updated_at);
