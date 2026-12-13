"""A tiny S3-compatible HTTP server for tests: the real minio client talks to it over HTTP.

Supports what the app uses: HEAD/PUT bucket, PUT/GET/HEAD/DELETE object (path style, Range reads).
`fail` lets a test make chosen requests answer with an S3 error, to prove failures are reported.
"""

import hashlib
import threading
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse


class FakeS3:
    def __init__(self, bucket: str = "fakebucket"):
        self.bucket = bucket
        self.objects: dict[str, bytes] = {}
        self.requests: list[tuple[str, str]] = []
        self.fail: dict[str, tuple[int, str]] = {}  # "GET" -> (status, S3 error code)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # silence
                pass

            def _key(self):
                parts = unquote(urlparse(self.path).path).lstrip("/").split("/", 1)
                return parts[0], (parts[1] if len(parts) > 1 else "")

            def _error(self, status, code):
                body = (f'<?xml version="1.0"?><Error><Code>{code}</Code><Message>{code}</Message>'
                        f'<Resource>{self.path}</Resource><RequestId>1</RequestId></Error>').encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/xml")
                self.send_header("Content-Length", "0" if self.command == "HEAD" else str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _guard(self):
                outer.requests.append((self.command, self.path.split("?")[0]))
                injected = outer.fail.get(self.command)
                if injected:
                    self._error(*injected)
                    return False
                return True

            def do_HEAD(self):
                if not self._guard():
                    return
                bucket, key = self._key()
                if not key:
                    self.send_response(200 if bucket == outer.bucket else 404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = outer.objects.get(key)
                if data is None:
                    return self._error(404, "NoSuchKey")
                self._object_headers(data, 200)

            def _object_headers(self, data, status):
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("ETag", '"' + hashlib.md5(data).hexdigest() + '"')
                self.send_header("Last-Modified", formatdate(usegmt=True))
                self.send_header("Content-Type", "application/octet-stream")
                self.end_headers()

            def do_GET(self):
                if not self._guard():
                    return
                _, key = self._key()
                data = outer.objects.get(key)
                if data is None:
                    return self._error(404, "NoSuchKey")
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    start, _, end = rng[6:].partition("-")
                    start = int(start)
                    end = int(end) if end else len(data) - 1
                    chunk = data[start:end + 1]
                    self._object_headers(chunk, 206)
                    self.wfile.write(chunk)
                    return
                self._object_headers(data, 200)
                self.wfile.write(data)

            def do_PUT(self):
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                if not self._guard():
                    return
                bucket, key = self._key()
                if not key:
                    self.send_response(200)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                outer.objects[key] = body
                self.send_response(200)
                self.send_header("ETag", '"' + hashlib.md5(body).hexdigest() + '"')
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_DELETE(self):
                if not self._guard():
                    return
                _, key = self._key()
                outer.objects.pop(key, None)
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def endpoint(self) -> str:
        return f"127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
