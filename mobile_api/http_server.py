"""Адаптер HTTP для JSON-запросов приложения."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import socket
from threading import Thread

from mobile_api.application import ApiError
from mobile_api.documentation import documentation_response


MAX_BODY = 16384


class RequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle(documentation=True)

    def do_HEAD(self):
        path = self.path.partition("?")[0]
        if path == "/openapi.json" or path == "/" or path == "/docs" or path.startswith("/docs/"):
            self._handle(documentation=True)
        else:
            self.send_error(501)

    def do_POST(self):
        self._handle()

    def _handle(self, documentation=False):
        try:
            page = documentation_response(self.path.partition("?")[0]) if documentation else None
            if page is None:
                status, body = self.server.application.handle(self.command, self.path, self.headers, self._read_json)
        except ApiError as error:
            page = None
            status, body = error.status, {"error": error.code}
        except Exception:
            page = None
            logging.exception("Ошибка обработки HTTP-запроса")
            status, body = 500, {"error": "internal_error"}

        if page is None:
            encoded = json.dumps(body, ensure_ascii=False).encode()
            page = status, "application/json; charset=utf-8", encoded, {}
        self._respond(*page)

    def _respond(self, status, content_type, encoded, headers):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(encoded)

    def _read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "expected_json")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or self.headers.get("Transfer-Encoding"):
            raise ApiError(400, "invalid_content_length")
        raw_length = lengths[0]
        if not raw_length.isascii() or not raw_length.isdigit():
            raise ApiError(400, "invalid_content_length")
        length_digits = raw_length.lstrip("0")
        if len(length_digits) > len(str(MAX_BODY)) or (length_digits and int(length_digits) > MAX_BODY):
            raise ApiError(413, "request_too_large")
        try:
            length = int(length_digits or "0")
            payload = self.rfile.read(length)
            if len(payload) != length:
                raise ApiError(400, "incomplete_body")
            return json.loads(payload.decode("utf-8"))
        except TimeoutError as error:
            raise ApiError(408, "request_timeout") from error
        except (ValueError, RecursionError) as error:
            raise ApiError(400, "invalid_json") from error

    def log_message(self, *_):
        # Тела запросов, заголовки и URL не пишутся в журнал.
        pass


class APIHTTPServer(ThreadingHTTPServer):
    def __init__(self, address, application, tls=None):
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        self.application = application
        self.tls = tls
        super().__init__(address, RequestHandler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        if self.tls is not None:
            try:
                connection = self.tls.wrap_socket(connection, server_side=True, do_handshake_on_connect=False)
            except Exception:
                connection.close()
                raise
        return connection, address


def start_api(host, port, application, tls=None):
    server = APIHTTPServer((host, port), application, tls)
    worker = Thread(target=server.serve_forever, name="mobile-api")
    worker.start()
    return server, worker
