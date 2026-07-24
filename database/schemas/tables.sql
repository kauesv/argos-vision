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
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, channel_id, log_type),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_provider_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    organization TEXT NOT NULL,
    api_key TEXT NOT NULL,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, organization),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_model_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    provider_config_id BIGINT NOT NULL,
    model TEXT NOT NULL,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (provider_config_id) REFERENCES ai_analysis_provider_config(id) ON DELETE CASCADE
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
    severity TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(id, guild_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_channel_rule (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    rule_id BIGINT NOT NULL,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(id, guild_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (guild_id, channel_id) REFERENCES ai_analysis_channel_config(guild_id, channel_id) ON DELETE CASCADE,
    FOREIGN KEY (rule_id, guild_id) REFERENCES ai_analysis_rule_config(id, guild_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_action_config (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    name TEXT NOT NULL CONSTRAINT ck_ai_analysis_action_config_name_not_empty CHECK (NULLIF(TRIM(name), '') IS NOT NULL),
    action_type TEXT NOT NULL CONSTRAINT ck_ai_analysis_action_config_action_type CHECK (
        action_type IN ('ban', 'kick', 'add_role', 'remove_role', 'delete_violation_messages', 'notification', 'mute')
    ),

    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(id, guild_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_ban_config (
    action_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    delete_message_seconds INTEGER NOT NULL CHECK (delete_message_seconds BETWEEN 0 AND 604800),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (action_id, guild_id) REFERENCES ai_analysis_action_config(id, guild_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_mute_config (
    action_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    duration_seconds INTEGER NOT NULL CHECK (duration_seconds BETWEEN 1 AND 2419200),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (action_id, guild_id) REFERENCES ai_analysis_action_config(id, guild_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_role_action_config (
    action_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    role_id BIGINT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (action_id, guild_id) REFERENCES ai_analysis_action_config(id, guild_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_notification_config (
    action_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    message_template TEXT NOT NULL CHECK (NULLIF(TRIM(message_template), '') IS NOT NULL),
    delivery TEXT NOT NULL DEFAULT 'dm' CHECK (delivery IN ('dm', 'channel')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (action_id, guild_id) REFERENCES ai_analysis_action_config(id, guild_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_rule_action (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    rule_id BIGINT NOT NULL,
    action_id BIGINT NOT NULL,
    execution_order INTEGER NOT NULL CHECK (execution_order > 0),
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (rule_id, guild_id) REFERENCES ai_analysis_rule_config(id, guild_id) ON DELETE CASCADE,                         
    FOREIGN KEY (action_id, guild_id) REFERENCES ai_analysis_action_config(id, guild_id) ON DELETE CASCADE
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
    log_message_id TEXT NULL,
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

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_log_channel_message_batches_enabled
    ON ai_analysis_log_channel_config (guild_id, log_type)
    WHERE log_type = 'message_batches' AND is_enabled = TRUE AND deleted_at IS NULL;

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

CREATE INDEX IF NOT EXISTS idx_ai_analysis_channel_rule_guild_channel
    ON ai_analysis_channel_rule (guild_id, channel_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_channel_rule_guild_rule
    ON ai_analysis_channel_rule (guild_id, rule_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_action_config_guild_id
    ON ai_analysis_action_config (guild_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_ban_config_guild_id
    ON ai_analysis_ban_config (guild_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_mute_config_guild_id
    ON ai_analysis_mute_config (guild_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_role_action_config_guild_id
    ON ai_analysis_role_action_config (guild_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_notification_config_guild_id
    ON ai_analysis_notification_config (guild_id);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_rule_action_guild_rule_order
    ON ai_analysis_rule_action (guild_id, rule_id, execution_order);

CREATE INDEX IF NOT EXISTS idx_ai_analysis_rule_action_guild_action
    ON ai_analysis_rule_action (guild_id, action_id);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_rule_action_active_action
    ON ai_analysis_rule_action (guild_id, rule_id, action_id)
    WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_rule_action_active_order
    ON ai_analysis_rule_action (guild_id, rule_id, execution_order)
    WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_channel_rule_active
    ON ai_analysis_channel_rule (guild_id, channel_id, rule_id)
    WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_action_config_active_name
    ON ai_analysis_action_config (guild_id, name)
    WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_model_config_active_provider_model
    ON ai_analysis_model_config (provider_config_id, model)
    WHERE deleted_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_analysis_model_config_one_enabled
    ON ai_analysis_model_config (guild_id)
    WHERE is_enabled = TRUE AND deleted_at IS NULL;
