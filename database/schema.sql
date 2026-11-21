-- SQLite-адаптация предоставленной PostgreSQL-схемы, 10 исходных таблиц.
-- Массив days_of_week и JSONB parameters хранятся в TEXT с проверкой JSON.
-- Все даты, создаваемые приложением/значениями по умолчанию, используют UTC+03:00.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE CHECK (length(email) <= 255),
    password_hash TEXT NOT NULL,
    full_name TEXT CHECK (full_name IS NULL OR length(full_name) <= 150),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+03:00','now','+3 hours')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY NOT NULL CHECK (length(device_id) BETWEEN 1 AND 100),
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL CHECK (length(name) <= 100),
    location TEXT CHECK (location IS NULL OR length(location) <= 150),
    mac_address TEXT UNIQUE CHECK (mac_address IS NULL OR length(mac_address) <= 17),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    last_seen_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+03:00','now','+3 hours')),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS plants (
    plant_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    plant_number INTEGER NOT NULL CHECK (typeof(plant_number) = 'integer' AND plant_number BETWEEN 1 AND 3),
    name TEXT NOT NULL CHECK (length(name) <= 100),
    species TEXT CHECK (species IS NULL OR length(species) <= 100),
    location TEXT CHECK (location IS NULL OR length(location) <= 150),
    description TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE RESTRICT,
    UNIQUE (device_id, plant_number),
    UNIQUE (plant_id, device_id)
);

CREATE TABLE IF NOT EXISTS plant_settings (
    plant_id INTEGER PRIMARY KEY NOT NULL,
    watering_mode INTEGER NOT NULL DEFAULT 0 CHECK (typeof(watering_mode) = 'integer' AND watering_mode BETWEEN 0 AND 3),
    moisture_threshold INTEGER CHECK (moisture_threshold IS NULL OR (typeof(moisture_threshold) = 'integer' AND moisture_threshold BETWEEN 0 AND 100)),
    max_watering_time INTEGER CHECK (max_watering_time IS NULL OR (typeof(max_watering_time) = 'integer' AND max_watering_time BETWEEN 1 AND 2147483647)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+03:00','now','+3 hours')),
    FOREIGN KEY (plant_id) REFERENCES plants(plant_id) ON DELETE CASCADE
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS watering_schedules (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    plant_id INTEGER NOT NULL,
    start_time TEXT NOT NULL CHECK (julianday('2000-01-01T' || start_time) IS NOT NULL),
    duration_seconds INTEGER NOT NULL CHECK (typeof(duration_seconds) = 'integer' AND duration_seconds BETWEEN 1 AND 2147483647),
    days_of_week TEXT NOT NULL CHECK (
        CASE WHEN json_valid(days_of_week) THEN
            json_type(days_of_week) = 'array'
            AND json_array_length(days_of_week) BETWEEN 1 AND 7
        ELSE 0 END
    ),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    FOREIGN KEY (plant_id) REFERENCES plants(plant_id) ON DELETE CASCADE
);

-- SQLite CHECK не допускает подзапрос с json_each; элементы массива проверяют триггеры.
CREATE TRIGGER IF NOT EXISTS check_schedule_days_insert
BEFORE INSERT ON watering_schedules
WHEN CASE WHEN json_valid(NEW.days_of_week) THEN EXISTS (
    SELECT 1 FROM json_each(NEW.days_of_week)
    WHERE type <> 'integer' OR value NOT BETWEEN 1 AND 7
) ELSE 0 END
BEGIN
    SELECT RAISE(ABORT, 'days_of_week must contain integers 1..7');
END;

CREATE TRIGGER IF NOT EXISTS check_schedule_days_update
BEFORE UPDATE OF days_of_week ON watering_schedules
WHEN CASE WHEN json_valid(NEW.days_of_week) THEN EXISTS (
    SELECT 1 FROM json_each(NEW.days_of_week)
    WHERE type <> 'integer' OR value NOT BETWEEN 1 AND 7
) ELSE 0 END
BEGIN
    SELECT RAISE(ABORT, 'days_of_week must contain integers 1..7');
END;

CREATE TABLE IF NOT EXISTS soil_readings (
    reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
    plant_id INTEGER NOT NULL,
    moisture NUMERIC(5,2) NOT NULL CHECK (typeof(moisture) IN ('integer','real') AND moisture BETWEEN 0 AND 100),
    measured_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+03:00','now','+3 hours')),
    FOREIGN KEY (plant_id) REFERENCES plants(plant_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS environment_readings (
    env_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    temperature NUMERIC(5,2) CHECK (temperature IS NULL OR (typeof(temperature) IN ('integer','real') AND temperature BETWEEN -999.99 AND 999.99)),
    humidity NUMERIC(5,2),
    measured_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+03:00','now','+3 hours')),
    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE,
    CHECK (humidity IS NULL OR (typeof(humidity) IN ('integer','real') AND humidity BETWEEN 0 AND 100))
);

CREATE TABLE IF NOT EXISTS device_commands (
    command_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    plant_id INTEGER,
    command_type TEXT NOT NULL CHECK (length(command_type) <= 50),
    parameters TEXT NOT NULL DEFAULT '{}' CHECK (
        CASE WHEN json_valid(parameters) THEN json_type(parameters) = 'object' ELSE 0 END
    ),
    status TEXT NOT NULL DEFAULT 'created'
        CHECK (status IN ('created','sent','confirmed','failed','unknown')),
    sent_at TEXT,
    executed_at TEXT,
    error_message TEXT,
    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE RESTRICT,
    FOREIGN KEY (plant_id, device_id) REFERENCES plants(plant_id, device_id) ON DELETE RESTRICT,
    CHECK (executed_at IS NULL OR (
        sent_at IS NOT NULL AND julianday(executed_at) IS NOT NULL
        AND julianday(sent_at) IS NOT NULL AND julianday(executed_at) >= julianday(sent_at)
    ))
);

CREATE TABLE IF NOT EXISTS watering_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    plant_id INTEGER NOT NULL,
    command_id INTEGER,
    schedule_id INTEGER,
    triggered_by TEXT NOT NULL CHECK (triggered_by IN ('manual','schedule','moisture')),
    start_time TEXT,
    end_time TEXT,
    volume NUMERIC(10,2),
    status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (status IN ('requested','confirmed','failed','unknown')),
    reason TEXT,
    FOREIGN KEY (plant_id) REFERENCES plants(plant_id) ON DELETE RESTRICT,
    FOREIGN KEY (command_id) REFERENCES device_commands(command_id) ON DELETE SET NULL,
    FOREIGN KEY (schedule_id) REFERENCES watering_schedules(schedule_id) ON DELETE SET NULL,
    CHECK (volume IS NULL OR (typeof(volume) IN ('integer','real') AND volume BETWEEN 0 AND 99999999.99)),
    CHECK (end_time IS NULL OR (
        start_time IS NOT NULL AND julianday(end_time) IS NOT NULL
        AND julianday(start_time) IS NOT NULL AND julianday(end_time) >= julianday(start_time)
    ))
);

CREATE TABLE IF NOT EXISTS notification_logs (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    plant_id INTEGER,
    type TEXT NOT NULL CHECK (length(type) <= 50),
    message TEXT NOT NULL,
    sent_at TEXT,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0,1)),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (plant_id) REFERENCES plants(plant_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_devices_user ON devices(user_id);
CREATE INDEX IF NOT EXISTS idx_plants_device ON plants(device_id);
CREATE INDEX IF NOT EXISTS idx_schedules_plant ON watering_schedules(plant_id);
CREATE INDEX IF NOT EXISTS idx_soil_plant_time ON soil_readings(plant_id, measured_at DESC);
CREATE INDEX IF NOT EXISTS idx_environment_device_time ON environment_readings(device_id, measured_at DESC);
CREATE INDEX IF NOT EXISTS idx_commands_device_time ON device_commands(device_id, sent_at DESC);
CREATE INDEX IF NOT EXISTS idx_commands_plant_device ON device_commands(plant_id, device_id);
CREATE INDEX IF NOT EXISTS idx_events_plant_time ON watering_events(plant_id, start_time DESC);
CREATE INDEX IF NOT EXISTS idx_events_command ON watering_events(command_id);
CREATE INDEX IF NOT EXISTS idx_events_schedule ON watering_events(schedule_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notification_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_notifications_plant ON notification_logs(plant_id);

-- Восстановленный журнал входящих сообщений, дополнение к десяти исходным таблицам.
CREATE TABLE IF NOT EXISTS device_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    command TEXT NOT NULL CHECK (length(command) > 0),
    data TEXT NOT NULL,
    received_at TEXT NOT NULL,
    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_device_messages_device_id
    ON device_messages(device_id, message_id);

CREATE TABLE IF NOT EXISTS device_credentials (
    device_id TEXT PRIMARY KEY NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    token_digest TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_sessions (
    token_digest TEXT PRIMARY KEY NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_sessions_expiry ON api_sessions(expires_at);

CREATE TABLE IF NOT EXISTS device_command_requests (
    device_id TEXT NOT NULL REFERENCES devices(device_id) ON DELETE RESTRICT,
    request_key TEXT NOT NULL,
    command_id INTEGER NOT NULL UNIQUE REFERENCES device_commands(command_id) ON DELETE CASCADE,
    PRIMARY KEY (device_id, request_key)
) WITHOUT ROWID;
