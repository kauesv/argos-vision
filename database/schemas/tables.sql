CREATE TABLE IF NOT EXISTS guild (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    url_invite TEXT NULL,
    url_logo TEXT NULL,
    owner_id INTEGER NOT NULL,
    count_member INTEGER NULL,
    preferred_locale TEXT,
    date_time_created TEXT NOT NULL,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE CHECK (is_enabled IN (0,1)),
    deleted_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_analysis_log_channel_config (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    log_type TEXT NOT NULL,
    deleted_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, channel_id, log_type),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_platform_config (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    organization TEXT NOT NULL,
    model TEXT NOT NULL,
    api_key TEXT NOT NULL,
    deleted_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, organization),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_channel_config (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    collection_minutes INTEGER NOT NULL,
    last_message_at TEXT NOT NULL,
    deleted_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, channel_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_rule_config (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    rule_type TEXT NOT NULL,
    violation_description TEXT NOT NULL,
    action_type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
    deleted_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_analysis_batch (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    queue_name TEXT NULL,
    source_batch_id INTEGER NULL,
    start_message_at TEXT NULL,
    end_message_at TEXT NULL,
    message_count INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'processed', 'failed')),
    trigger_type TEXT NOT NULL DEFAULT 'unknown' CHECK (trigger_type IN ('scheduled', 'manual_reprocess', 'retry', 'unknown')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    rq_job_id TEXT NULL,
    error_type TEXT NULL,
    error_message TEXT NULL,
    processing_started_at TEXT NULL,
    finished_at TEXT NULL,
    processed_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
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
