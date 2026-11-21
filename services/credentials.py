"""Проверка пароля владельца и генерация токенов."""
import hashlib
import hmac
import re
import secrets

PASSWORD_ITERATIONS = 600000
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def valid_token(token: object) -> bool:
    return isinstance(token, str) and TOKEN_PATTERN.fullmatch(token) is not None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str | None) -> bool:
    # Выполняем PBKDF2 и для неизвестной учётной записи.
    salt = bytes(16)
    expected = bytes(32)
    parsed = False
    if encoded:
        try:
            algorithm, iterations, salt_hex, digest_hex = encoded.split("$")
            if algorithm == "pbkdf2_sha256" and int(iterations) == PASSWORD_ITERATIONS:
                candidate_salt = bytes.fromhex(salt_hex)
                candidate_digest = bytes.fromhex(digest_hex)
                if len(candidate_salt) == 16 and len(candidate_digest) == 32:
                    salt, expected = candidate_salt, candidate_digest
                    parsed = True
        except ValueError:
            pass
    calculated = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return hmac.compare_digest(calculated, expected) and parsed
