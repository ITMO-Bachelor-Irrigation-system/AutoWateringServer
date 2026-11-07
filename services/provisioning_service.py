"""Первоначальное наполнение: владелец, устройство и растение. Без API авторизации."""
import hashlib
import secrets


class ProvisioningService:
    def __init__(self, users, devices, plants):
        self._users = users
        self._devices = devices
        self._plants = plants

    def add_user(self, email: str, password: str, full_name: str | None) -> int:
        email = email.strip().lower()
        if not email or "@" not in email:
            raise ValueError("Укажи почту владельца")
        if not password:
            raise ValueError("Пароль не должен быть пустым")
        salt = secrets.token_hex(16)
        iterations = 600000
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations).hex()
        encoded = f"pbkdf2_sha256${iterations}${salt}${digest}"
        return self._users.create(email, encoded, full_name)

    def add_device(self, device_id: str, user_id: int, name: str):
        if not 1 <= len(device_id) <= 100 or not name.strip():
            raise ValueError("Нужны device_id длиной 1..100 и название устройства")
        self._devices.create(device_id, user_id, name)

    def add_plant(self, device_id: str, number: int, name: str) -> int:
        if number not in (1, 2, 3) or not name.strip():
            raise ValueError("Нужны номер слота 1..3 и название растения")
        return self._plants.create(device_id, number, name)

    def users(self):
        return self._users.list_all()
