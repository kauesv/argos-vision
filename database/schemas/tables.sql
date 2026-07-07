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
