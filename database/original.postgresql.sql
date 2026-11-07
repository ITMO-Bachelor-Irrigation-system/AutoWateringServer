CREATE SCHEMA IF NOT EXISTS autowatering;
SET search_path TO autowatering, public;

CREATE TABLE users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name VARCHAR(150),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOWa(),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE devices (
    device_id VARCHAR(100) PRIMARY KEY,
    user_id BIGINT NOT NULL,
    name VARCHAR(100) NOT NULL,
    location VARCHAR(150),
    mac_address VARCHAR(17) UNIQUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_seen_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_devices_user
        FOREIGN KEY (user_id)
        REFERENCES users(user_id)
        ON DELETE RESTRICT
);

CREATE TABLE plants (
    plant_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id VARCHAR(100) NOT NULL,
    plant_number SMALLINT NOT NULL,
    name VARCHAR(100) NOT NULL,
    species VARCHAR(100),
    location VARCHAR(150),
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    CONSTRAINT fk_plants_device
        FOREIGN KEY (device_id)
        REFERENCES devices(device_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_device_plant_number
        UNIQUE (device_id, plant_number),

    CONSTRAINT uq_plant_device
        UNIQUE (plant_id, device_id),

    CONSTRAINT chk_plant_number
        CHECK (plant_number BETWEEN 1 AND 3)
);

-- 4. для растений
CREATE TABLE plant_settings (
    plant_id BIGINT PRIMARY KEY,
    watering_mode SMALLINT NOT NULL DEFAULT 0,
    moisture_threshold SMALLINT,
    max_watering_time INTEGER,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_settings_plant
        FOREIGN KEY (plant_id)
        REFERENCES plants(plant_id)
        ON DELETE CASCADE,

    CONSTRAINT chk_watering_mode
        CHECK (watering_mode BETWEEN 0 AND 3),

    CONSTRAINT chk_moisture_threshold
        CHECK (
            moisture_threshold IS NULL
            OR moisture_threshold BETWEEN 0 AND 100
        ),

    CONSTRAINT chk_max_watering_time
        CHECK (
            max_watering_time IS NULL
            OR max_watering_time > 0
        )
);

-- 5. Расписания полива
CREATE TABLE watering_schedules (
    schedule_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plant_id BIGINT NOT NULL,
    start_time TIME NOT NULL,
    duration_seconds INTEGER NOT NULL,
    days_of_week SMALLINT[] NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    CONSTRAINT fk_schedules_plant
        FOREIGN KEY (plant_id)
        REFERENCES plants(plant_id)
        ON DELETE CASCADE,

    CONSTRAINT chk_schedule_duration
        CHECK (duration_seconds > 0),

    CONSTRAINT chk_schedule_days
        CHECK (
            cardinality(days_of_week) BETWEEN 1 AND 7
            AND days_of_week <@ ARRAY[1,2,3,4,5,6,7]::SMALLINT[]
            AND array_position(days_of_week, NULL) IS NULL
        )
);

-- 6. Измерения влажности почвы
CREATE TABLE soil_readings (
    reading_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plant_id BIGINT NOT NULL,
    moisture NUMERIC(5,2) NOT NULL,
    measured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_soil_plant
        FOREIGN KEY (plant_id)
        REFERENCES plants(plant_id)
        ON DELETE CASCADE,

    CONSTRAINT chk_soil_moisture
        CHECK (moisture BETWEEN 0 AND 100)
);

-- 7. Измерения температуры и влажности воздуха
CREATE TABLE environment_readings (
    env_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id VARCHAR(100) NOT NULL,
    temperature NUMERIC(5,2),
    humidity NUMERIC(5,2),
    measured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_environment_device
        FOREIGN KEY (device_id)
        REFERENCES devices(device_id)
        ON DELETE CASCADE,

    CONSTRAINT chk_air_humidity
        CHECK (humidity BETWEEN 0 AND 100)
);

-- 8. Команды контроллеру
CREATE TABLE device_commands (
    command_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id VARCHAR(100) NOT NULL,
    plant_id BIGINT,
    command_type VARCHAR(50) NOT NULL,
    parameters JSONB NOT NULL DEFAULT '{}'::JSONB,
    status VARCHAR(30) NOT NULL DEFAULT 'created',
    sent_at TIMESTAMPTZ,
    executed_at TIMESTAMPTZ,
    error_message TEXT,

    CONSTRAINT fk_commands_device
        FOREIGN KEY (device_id)
        REFERENCES devices(device_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_commands_plant_device
        FOREIGN KEY (plant_id, device_id)
        REFERENCES plants(plant_id, device_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_command_status
        CHECK (
            status IN (
                'created',
                'sent',
                'confirmed',
                'failed',
                'unknown'
            )
        ),

    CONSTRAINT chk_command_parameters
        CHECK (jsonb_typeof(parameters) = 'object'),

    CONSTRAINT chk_command_execution_time
        CHECK (
            executed_at IS NULL
            OR (sent_at IS NOT NULL AND executed_at >= sent_at)
        )
);

-- 9. События полива
CREATE TABLE watering_events (
    event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plant_id BIGINT NOT NULL,
    command_id BIGINT,
    schedule_id BIGINT,
    triggered_by VARCHAR(30) NOT NULL,
    start_time TIMESTAMPTZ,
    end_time TIMESTAMPTZ,
    volume NUMERIC(10,2),
    status VARCHAR(30) NOT NULL DEFAULT 'unknown',
    reason TEXT,

    CONSTRAINT fk_events_plant
        FOREIGN KEY (plant_id)
        REFERENCES plants(plant_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_events_command
        FOREIGN KEY (command_id)
        REFERENCES device_commands(command_id)
        ON DELETE SET NULL,

    CONSTRAINT fk_events_schedule
        FOREIGN KEY (schedule_id)
        REFERENCES watering_schedules(schedule_id)
        ON DELETE SET NULL,

    CONSTRAINT chk_triggered_by
        CHECK (
            triggered_by IN (
                'manual',
                'schedule',
                'moisture'
            )
        ),

    CONSTRAINT chk_watering_status
        CHECK (
            status IN (
                'requested',
                'confirmed',
                'failed',
                'unknown'
            )
        ),

    CONSTRAINT chk_watering_volume
        CHECK (volume IS NULL OR volume >= 0),

    CONSTRAINT chk_watering_time
        CHECK (
            end_time IS NULL
            OR (start_time IS NOT NULL AND end_time >= start_time)
        )
);

-- 10. Уведомления
CREATE TABLE notification_logs (
    notification_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL,
    plant_id BIGINT,
    type VARCHAR(50) NOT NULL,
    message TEXT NOT NULL,
    sent_at TIMESTAMPTZ,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,

    CONSTRAINT fk_notifications_user
        FOREIGN KEY (user_id)
        REFERENCES users(user_id)
        ON DELETE CASCADE,

    CONSTRAINT fk_notifications_plant
        FOREIGN KEY (plant_id)
        REFERENCES plants(plant_id)
        ON DELETE SET NULL
);

-- Индексы
CREATE INDEX idx_devices_user
    ON devices(user_id);

CREATE INDEX idx_plants_device
    ON plants(device_id);

CREATE INDEX idx_schedules_plant
    ON watering_schedules(plant_id);

CREATE INDEX idx_soil_plant_time
    ON soil_readings(plant_id, measured_at DESC);

CREATE INDEX idx_environment_device_time
    ON environment_readings(device_id, measured_at DESC);

CREATE INDEX idx_commands_device_time
    ON device_commands(device_id, sent_at DESC);

CREATE INDEX idx_commands_plant_device
    ON device_commands(plant_id, device_id);

CREATE INDEX idx_events_plant_time
    ON watering_events(plant_id, start_time DESC);

CREATE INDEX idx_events_command
    ON watering_events(command_id);

CREATE INDEX idx_events_schedule
    ON watering_events(schedule_id);

CREATE INDEX idx_notifications_user
    ON notification_logs(user_id);

CREATE INDEX idx_notifications_plant
    ON notification_logs(plant_id);
