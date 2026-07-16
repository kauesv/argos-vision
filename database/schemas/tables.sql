CREATE TABLE IF NOT EXISTS guild (
    id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    url_invite TEXT NULL,
    url_logo TEXT NULL,
    owner_id BIGINT NOT NULL,
    count_member INTEGER NULL,
    preferred_locale TEXT,
    date_time_created TIMESTAMPTZ NULL,
    ai_analysis_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_analysis_log_channel_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    log_type TEXT NOT NULL,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, channel_id, log_type),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_platform_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    organization TEXT NOT NULL,
    model TEXT NOT NULL,
    api_key TEXT NOT NULL,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, organization),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_channel_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    collection_minutes INTEGER NOT NULL,
    last_message_at TIMESTAMPTZ NULL,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, channel_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_rule_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    rule_type TEXT NOT NULL,
    violation_description TEXT NOT NULL,
    action_type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_batch (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    queue_name TEXT NULL,
    source_batch_id BIGINT NULL,
    start_message_at TIMESTAMPTZ NULL,
    end_message_at TIMESTAMPTZ NULL,
    message_count INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'processed', 'failed')),
    trigger_type TEXT NOT NULL DEFAULT 'unknown' CHECK (trigger_type IN ('scheduled', 'manual_reprocess', 'retry', 'unknown')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    rq_job_id TEXT NULL,
    error_type TEXT NULL,
    error_message TEXT NULL,
    processing_started_at TIMESTAMPTZ NULL,
    finished_at TIMESTAMPTZ NULL,
    processed_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (source_batch_id) REFERENCES ai_analysis_batch(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_batch_rq_job_id
    ON ai_analysis_batch (rq_job_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_batch_guild_id_id_desc
    ON ai_analysis_batch (guild_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_batch_status
    ON ai_analysis_batch (status);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_batch_guild_id_status
    ON ai_analysis_batch (guild_id, status);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_batch_queue_name
    ON ai_analysis_batch (queue_name);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_batch_source_batch_id
    ON ai_analysis_batch (source_batch_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_channel_config_guild_id_channel_id
    ON ai_analysis_channel_config (guild_id, channel_id);
