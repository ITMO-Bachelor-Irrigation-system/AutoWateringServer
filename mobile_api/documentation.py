"""Публичная спецификация и локальные ресурсы Swagger UI."""
import json
from pathlib import Path

import yaml


DIRECTORY = Path(__file__).with_name("swagger")
SPECIFICATION_PATH = Path(__file__).with_name("openapi.yaml")
with SPECIFICATION_PATH.open(encoding="utf-8") as specification_file:
    specification = yaml.safe_load(specification_file)
if not isinstance(specification, dict):
    raise ValueError("openapi.yaml должен содержать объект спецификации OpenAPI")
SPECIFICATION = json.dumps(specification, ensure_ascii=False, allow_nan=False).encode("utf-8")
ASSETS = {
    "/docs": ("index.html", "text/html; charset=utf-8"),
    "/docs/initialize.js": ("initialize.js", "text/javascript; charset=utf-8"),
    "/docs/swagger-ui-bundle.js": ("swagger-ui-bundle.js", "text/javascript; charset=utf-8"),
    "/docs/swagger-ui.css": ("swagger-ui.css", "text/css; charset=utf-8"),
}
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; img-src 'self' data:; font-src 'self' data:; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def documentation_response(path):
    if path in ("/", "/docs/"):
        return 302, "text/plain; charset=utf-8", b"", {"Location": "/docs"}
    if path == "/openapi.json":
        return 200, "application/json; charset=utf-8", SPECIFICATION, {}
    if path in ASSETS:
        filename, content_type = ASSETS[path]
        headers = {"Content-Security-Policy": POLICY} if path == "/docs" else {}
        return 200, content_type, (DIRECTORY / filename).read_bytes(), headers
    return None
