"""Описание HTTP API для Swagger UI и генераторов клиентов OpenAPI."""
from mobile_api.application import COMMANDS
from services.auth_service import SESSION_SECONDS


def ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def object_schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties)}


def array(items):
    return {"type": "array", "items": items}


def integer(minimum, maximum):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def response(description, schema):
    return {"description": description, "content": {"application/json": {"schema": schema}}}


def request(schema, **media):
    return {"required": True, "content": {"application/json": {"schema": schema, **media}}}


TEXT = {"type": "string"}
ID = {"type": "integer", "format": "int64", "minimum": 1}
DATE = {"type": "string", "format": "date-time"}
PERCENT = {"type": "number", "minimum": 0, "maximum": 100}
DEVICE_ID = {"type": "string", "minLength": 1, "maxLength": 100}

DEVICE = {
    "name": "id", "in": "path", "required": True, "schema": DEVICE_ID,
    "description": "Идентификатор устройства из GET /devices.", "example": "esp32_004b123c136c",
}
COMMAND_ID = {"name": "command_id", "in": "path", "required": True, "schema": ID}
IDEMPOTENCY_KEY = {
    "name": "Idempotency-Key", "in": "header", "required": True,
    "description": "Новый UUID для каждого действия. Повтори тот же ключ при сетевом сбое.",
    "schema": {"type": "string", "pattern": r"^[A-Za-z0-9._~-]{1,128}$"},
    "example": "9e766d67-80ef-4e44-92e2-95548821836e",
}
UNAUTHORIZED = response("Токен отсутствует, неверный или просрочен.", ref("Error"))
NOT_FOUND = response("Устройство или команда недоступны.", ref("Error"))
INTERNAL_ERROR = response("Внутренняя ошибка сервера.", ref("Error"))
JSON_ERRORS = {
    "400": response("Неверный JSON или параметры запроса.", ref("Error")),
    "408": response("Истекло время ожидания тела запроса.", ref("Error")),
    "413": response("Тело запроса превышает 16 КиБ.", ref("Error")),
    "415": response("Ожидается Content-Type: application/json.", ref("Error")),
}

SCHEDULE = {
    **object_schema({
        "hour": integer(0, 23),
        "minute": integer(0, 59),
        "days": {
            **array({"type": "string", "enum": [
                "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
            ]}),
            "minItems": 1, "maxItems": 7, "uniqueItems": True,
        },
    }),
    "additionalProperties": False,
}

COMMAND_FIELDS = {
    "plant_number": {**integer(1, 3), "example": 1},
    "mode": {**integer(0, 3), "description": "0 — вручную, 1 — расписание, 2 — влажность, 3 — оба."},
    "percent": integer(0, 100),
    "value": {**integer(1, 2147483647), "description": "Значение в единицах контроллера."},
    "schedules": {**array(SCHEDULE), "maxItems": 64},
}
COMMAND_NAMES = {name: "Command" + name.title().replace("-", "") for name in COMMANDS}
COMMAND_SCHEMAS = {
    COMMAND_NAMES[name]: {
        **object_schema({
            "type": {"type": "string", "enum": [name]},
            **{field: COMMAND_FIELDS[field] for field in fields},
        }),
        "additionalProperties": False,
    }
    for name, (fields, _) in COMMANDS.items()
}
COMMAND_EXAMPLES = {
    "soil": {"summary": "Запросить влажность почвы", "value": {"type": "soil", "plant_number": 1}},
    "air": {"summary": "Запросить показания воздуха", "value": {"type": "air"}},
    "water": {"summary": "Запустить полив", "value": {"type": "water", "plant_number": 1}},
    "stop": {"summary": "Остановить полив", "value": {"type": "stop"}},
    "schedule": {"summary": "Заменить расписание", "value": {
        "type": "schedule", "plant_number": 1,
        "schedules": [{"hour": 7, "minute": 30, "days": ["monday", "thursday"]}],
    }},
}

OPENAPI = {
    "openapi": "3.0.3",
    "info": {
        "title": "Автополив API",
        "version": "1.0.0",
        "description": "Выполни POST /login, скопируй access_token и введи его в Authorize. "
                       "Затем открой GET /devices, чтобы узнать ID своего устройства.",
    },
    "security": [{"BearerAuth": []}],
    "paths": {
        "/login": {"post": {
            "tags": ["Аккаунт"], "summary": "Войти как владелец", "operationId": "login", "security": [],
            "requestBody": request(ref("LoginRequest")),
            "responses": {
                "200": response("Токен для остальных запросов.", ref("LoginResponse")),
                "401": response("Неверный email или пароль.", ref("Error")),
                **JSON_ERRORS, "500": INTERNAL_ERROR,
            },
        }},
        "/devices": {"get": {
            "tags": ["Устройства"], "summary": "Получить свои устройства", "operationId": "listDevices",
            "responses": {
                "200": response("Устройства владельца и состояние подключения.", object_schema({
                    "devices": array(ref("Device")),
                })),
                "401": UNAUTHORIZED, "500": INTERNAL_ERROR,
            },
        }},
        "/devices/{id}/readings": {
            "parameters": [DEVICE],
            "get": {
                "tags": ["Устройства"], "summary": "Посмотреть историю показаний", "operationId": "listReadings",
                "description": "До 20 сохранённых измерений воздуха и 20 измерений почвы. "
                               "Для нового замера отправь команду air или soil.",
                "responses": {
                    "200": response("История измерений.", object_schema({
                        "air": array(ref("AirReading")), "soil": array(ref("SoilReading")),
                    })),
                    "401": UNAUTHORIZED, "404": NOT_FOUND, "500": INTERNAL_ERROR,
                },
            },
        },
        "/devices/{id}/commands": {
            "parameters": [DEVICE],
            "post": {
                "tags": ["Команды"], "summary": "Отправить команду устройству", "operationId": "sendCommand",
                "parameters": [IDEMPOTENCY_KEY],
                "requestBody": request(
                    {"oneOf": [ref(name) for name in COMMAND_NAMES.values()]}, examples=COMMAND_EXAMPLES
                ),
                "responses": {
                    "202": response("Текущее состояние команды. Статус sent означает отправку.", ref("CommandStatus")),
                    **JSON_ERRORS, "401": UNAUTHORIZED, "404": NOT_FOUND,
                    "409": response("Устройство отключено или неактивно, слот недоступен "
                                    "либо Idempotency-Key использован для другой команды.", ref("Error")),
                    "500": INTERNAL_ERROR,
                },
            },
        },
        "/devices/{id}/commands/{command_id}": {
            "parameters": [DEVICE, COMMAND_ID],
            "get": {
                "tags": ["Команды"], "summary": "Проверить статус команды", "operationId": "getCommandStatus",
                "description": "Полив подтверждён, когда устройство прислало подходящий waterResult.",
                "responses": {
                    "200": response("Текущее состояние команды.", ref("CommandStatus")),
                    "401": UNAUTHORIZED, "404": NOT_FOUND, "500": INTERNAL_ERROR,
                },
            },
        },
    },
    "components": {
        "securitySchemes": {"BearerAuth": {
            "type": "http", "scheme": "bearer", "description": "access_token из ответа POST /login.",
        }},
        "schemas": {
            "Error": object_schema({"error": TEXT}),
            "LoginRequest": {
                **object_schema({
                    "email": {**TEXT, "minLength": 1, "maxLength": 255, "example": "demo@example.test"},
                    "password": {**TEXT, "minLength": 1, "maxLength": 4096, "format": "password"},
                }),
                "additionalProperties": False,
            },
            "LoginResponse": object_schema({
                "access_token": TEXT, "token_type": {"type": "string", "enum": ["Bearer"]},
                "expires_in": {"type": "integer", "example": SESSION_SECONDS},
            }),
            "Device": object_schema({
                "device_id": DEVICE_ID, "user_id": ID, "name": TEXT,
                "is_active": {"type": "boolean"}, "online": {"type": "boolean"},
                "last_seen_at": {**DATE, "nullable": True},
            }),
            "AirReading": object_schema({
                "env_id": ID, "temperature": {"type": "number", "nullable": True, "description": "°C"},
                "humidity": {**PERCENT, "nullable": True, "description": "%"}, "measured_at": DATE,
            }),
            "SoilReading": object_schema({
                "reading_id": ID, "plant_id": ID, "plant_number": integer(1, 3), "name": TEXT,
                "moisture": {**PERCENT, "description": "%"}, "measured_at": DATE,
            }),
            "CommandStatus": object_schema({
                "command_id": ID, "command_type": TEXT, "plant_id": {**ID, "nullable": True},
                "status": {"type": "string", "enum": ["created", "sent", "confirmed", "failed", "unknown"]},
                "sent_at": {**DATE, "nullable": True}, "executed_at": {**DATE, "nullable": True},
            }),
            **COMMAND_SCHEMAS,
        },
    },
}
