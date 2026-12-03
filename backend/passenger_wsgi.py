import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from main import app


def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")
    query_string = environ.get("QUERY_STRING", "").encode("latin-1")
    root_path = environ.get("SCRIPT_NAME", "")
    scheme = environ.get("wsgi.url_scheme", "https")
    server = (
        environ.get("SERVER_NAME", "localhost"),
        int(environ.get("SERVER_PORT", 443)),
    )

    headers = []
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            header_name = key[5:].replace("_", "-").lower().encode("latin-1")
            headers.append((header_name, value.encode("latin-1")))
        elif key in ("CONTENT_TYPE", "CONTENT_LENGTH") and value:
            header_name = key.replace("_", "-").lower().encode("latin-1")
            headers.append((header_name, value.encode("latin-1")))

    body_bytes = b""
    wsgi_input = environ.get("wsgi.input")
    if wsgi_input:
        try:
            content_length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            content_length = 0
        body_bytes = wsgi_input.read(content_length) if content_length > 0 else wsgi_input.read()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": environ.get("SERVER_PROTOCOL", "HTTP/1.1").split("/")[-1],
        "method": method,
        "scheme": scheme,
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": query_string,
        "root_path": root_path,
        "headers": headers,
        "server": server,
    }

    response_status = "500 Internal Server Error"
    response_headers = []
    response_body = []
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal response_status, response_headers
        if message["type"] == "http.response.start":
            status_code = message["status"]
            response_status = f"{status_code} OK" if status_code == 200 else str(status_code)
            response_headers = [
                (k.decode("latin-1"), v.decode("latin-1"))
                for k, v in message.get("headers", [])
            ]
        elif message["type"] == "http.response.body":
            response_body.append(message.get("body", b""))

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(app(scope, receive, send))
    finally:
        loop.close()

    start_response(response_status, response_headers)
    return response_body