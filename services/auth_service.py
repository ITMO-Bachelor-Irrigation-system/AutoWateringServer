from hmac import compare_digest
import re
from time import time

from models.entities import RegistrationError
from services.credentials import hash_password, new_token, token_digest, valid_token, verify_password


SESSION_SECONDS = 86400


class AuthService:
    def __init__(self, credentials):
        self._credentials = credentials

    def register(self, email: str, password: str) -> int | None:
        email = email.strip().lower()
        if (len(email) > 255 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                or not 8 <= len(password) <= 4096):
            raise ValueError("Некорректный email или пароль")
        return self._credentials.create_owner(email, hash_password(password))

    def login(self, email: str, password: str) -> str | None:
        row = self._credentials.owner_credentials(email.strip().lower())
        if not verify_password(password, row["password_hash"] if row else None):
            return None
        token = new_token()
        now = int(time())
        self._credentials.add_session(token_digest(token), row["user_id"], now, now + SESSION_SECONDS)
        return token

    def owner(self, token: str) -> int | None:
        if not valid_token(token):
            return None
        return self._credentials.session_owner(token_digest(token), int(time()))

    def issue_device_token(self, device_id: str) -> str:
        token = new_token()
        self._credentials.set_device_digest(device_id, token_digest(token))
        return token

    def verify_device(self, device_id: str, token: object):
        digest = self._credentials.device_digest(device_id)
        if not valid_token(token) or not digest or not compare_digest(digest, token_digest(token)):
            raise RegistrationError("Не удалось аутентифицировать устройство")
