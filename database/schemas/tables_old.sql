CREATE TABLE IF NOT EXISTS guild (
    id INTEGER PRIMARY KEY,
    collection_minutes INTEGER NOT NULL,
    is_enabled INTEGER NOT NULL DEFAULT 1,
    log_channel_id INTEGER
);

CREATE TABLE IF NOT EXISTS channel_configs (
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    is_enabled INTEGER NOT NULL DEFAULT 1,
    last_message_id INTEGER,
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS rule_configs (
    rule_id TEXT PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    violation_criteria TEXT NOT NULL,
    action_type TEXT NOT NULL,
    action_target TEXT,
    severity INTEGER NOT NULL DEFAULT 100,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS message_batches (
    batch_id TEXT PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    message_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS moderation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    rule_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    decision_reason TEXT NOT NULL,
    confidence REAL NOT NULL,
    evidence_excerpt TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS failure_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stage TEXT NOT NULL,
    guild_id INTEGER,
    channel_id INTEGER,
    batch_id TEXT,
    error_message TEXT NOT NULL,
    context_json TEXT,
    created_at TEXT NOT NULL
);
