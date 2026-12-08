from __future__ import annotations
import json
import logging
import os
import re
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, quote, urlparse
from . import bridge, formats
from .config import ALLOWED_FORMATS, MAX_UPLOAD_BYTES, MIMETYPES, MULTIPART_OVERHEAD_BYTES, default_tmp_root
from .storage import ID_PATTERN, Store
LOG = logging.getLogger('kiber_hih.server')
RESULT_ROUTE = re.compile('/result/([0-9a-f]{32})')
WEB_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web'))
STATIC_ROUTES = {'/': ('index.html', 'text/html; charset=utf-8'), '/index.html': ('index.html', 'text/html; charset=utf-8'), '/docs.html': ('docs.html', 'text/html; charset=utf-8'), '/faq.html': ('faq.html', 'text/html; charset=utf-8'), '/about.html': ('about.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'application/javascript; charset=utf-8'), '/styles.css': ('styles.css', 'text/css; charset=utf-8'), '/logo.png': ('logo.png', 'image/png'), '/favicon.png': ('favicon.png', 'image/png'), '/apple-touch-icon.png': ('apple-touch-icon.png', 'image/png')}

class ApiError(Exception):

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

def parse_multipart(body: bytes, content_type: str) -> tuple[str, bytes]:
    try:
        header = content_type.encode('latin-1')
    except UnicodeEncodeError:
        raise ApiError(400, 'invalid_content_type', 'Content-Type must be latin-1 encodable') from None
    try:
        message = BytesParser(policy=policy.default).parsebytes(b'Content-Type: ' + header + b'\r\nMIME-Version: 1.0\r\n\r\n' + body)
    except Exception:
        raise ApiError(400, 'invalid_multipart', 'multipart body could not be parsed') from None
    if not message.is_multipart():
        raise ApiError(400, 'invalid_multipart', 'expected multipart/form-data body')
    for part in message.iter_parts():
        filename = part.get_filename()
        if filename is None:
            continue
        payload = part.get_payload(decode=True)
        return (str(filename), payload if payload is not None else b'')
    raise ApiError(400, 'file_part_missing', 'multipart body has no file part')

def ascii_filename(name: str, fmt: str) -> str:
    fallback = name.encode('ascii', 'ignore').decode('ascii').strip()
    if not fallback or fallback.startswith('.'):
        fallback = 'download' + formats.extension_for(fmt)
    return fallback

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'KiberHiH/0.1'
    sys_version = ''

    @property
    def store(self) -> Store:
        return self.server.store

    def do_GET(self) -> None:
        self._dispatch('GET')

    def do_POST(self) -> None:
        self._dispatch('POST')

    def do_HEAD(self) -> None:
        self._dispatch('HEAD')

    def do_PUT(self) -> None:
        self._dispatch('PUT')

    def do_DELETE(self) -> None:
        self._dispatch('DELETE')

    def log_message(self, fmt: str, *args: Any) -> None:
        LOG.info('%s %s', self.address_string(), fmt % args)

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            self.store.purge_expired()
            if method == 'POST' and path == '/upload':
                self._upload(parsed.query)
                return
            match = RESULT_ROUTE.fullmatch(path)
            if match and method in ('GET', 'HEAD'):
                self._result(match.group(1), method)
                return
            if path == '/health' and method in ('GET', 'HEAD'):
                self._health(method)
                return
            if path in STATIC_ROUTES and method in ('GET', 'HEAD'):
                self._static(STATIC_ROUTES[path], method)
                return
            if path == '/upload' or path in STATIC_ROUTES or path == '/health' or RESULT_ROUTE.fullmatch(path):
                raise ApiError(405, 'method_not_allowed', f'{method} is not allowed for {path}')
            raise ApiError(404, 'not_found', f'no route for {path}')
        except ApiError as exc:
            self._error(exc)
        except formats.UnsupportedFormat as exc:
            self._error(ApiError(415, 'unsupported_format', str(exc)))
        except Exception:
            LOG.exception('unhandled error for %s %s', method, self.path)
            self._error(ApiError(500, 'internal_error', 'internal server error'))

    def _health(self, method: str) -> None:
        payload = {'status': 'ok', 'formats': list(ALLOWED_FORMATS), 'max_upload_bytes': MAX_UPLOAD_BYTES}
        self._json(200, payload, method == 'HEAD')

    def _upload(self, query: str) -> None:
        content_type = self.headers.get('Content-Type') or ''
        lower = content_type.lower()
        body = self._body(MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES)
        if lower.startswith('multipart/form-data'):
            filename, data = parse_multipart(body, content_type)
        elif lower.startswith('application/octet-stream') or not lower:
            data = body
            raw_name = (parse_qs(query).get('name') or [None])[0]
            if raw_name is None:
                raise ApiError(400, 'file_name_required', 'octet-stream uploads need ?name=<filename>')
            filename = raw_name
        else:
            raise ApiError(415, 'unsupported_media_type', 'use multipart/form-data or application/octet-stream?name=<filename>')
        if not data:
            raise ApiError(400, 'empty_upload', 'uploaded file is empty')
        if len(data) > MAX_UPLOAD_BYTES:
            raise ApiError(413, 'file_too_large', f'file exceeds the {MAX_UPLOAD_BYTES} byte limit')
        name = formats.safe_client_name(filename)
        _uid, workdir = self.store.begin_upload()
        try:
            payload, result_id = self._process_upload(workdir, data, name)
        finally:
            self.store.end_upload(workdir)
        try:
            self._json(200, payload)
        except BaseException:
            if result_id is not None:
                self.store.discard(result_id)
            raise

    def _process_upload(self, workdir: str, data: bytes, name: str) -> tuple[dict, str | None]:
        source = os.path.join(workdir, 'upload.bin')
        with open(source, 'wb') as handle:
            handle.write(data)
        fmt = formats.detect_named(source, name)
        target = os.path.join(workdir, 'upload' + formats.extension_for(fmt))
        os.replace(source, target)
        result, blob, fmt = bridge.process(target, name, fmt)
        payload = dict(result)
        if blob is None:
            payload['id'] = None
            payload['download_url'] = None
            return (payload, None)
        result_id, _path = self.store.put_result(blob, name, fmt)
        payload['id'] = result_id
        payload['download_url'] = f'/result/{result_id}'
        return (payload, result_id)

    def _result(self, rid: str, method: str) -> None:
        meta = self.store.claim(rid)
        if meta is None:
            raise ApiError(404, 'result_not_found', 'result is unknown, expired or already downloaded')
        try:
            with open(meta['path'], 'rb') as handle:
                blob = handle.read()
        finally:
            self.store.discard(rid)
        name = meta['filename']
        disposition = 'attachment; filename="' + ascii_filename(name, meta['format']).replace('"', '') + '"; filename*=UTF-8\'\'' + quote(name, safe='')
        self.send_response(200)
        self.send_header('Content-Type', meta['mime'])
        self.send_header('Content-Length', str(len(blob)))
        self.send_header('Content-Disposition', disposition)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if method != 'HEAD':
            self.wfile.write(blob)

    def _static(self, spec: tuple[str, str], method: str) -> None:
        name, content_type = spec
        path = os.path.join(WEB_ROOT, name)
        if not os.path.isfile(path):
            raise ApiError(404, 'not_found', f'no static file {name}')
        with open(path, 'rb') as handle:
            blob = handle.read()
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(blob)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if method != 'HEAD':
            self.wfile.write(blob)

    def _body(self, limit: int) -> bytes:
        raw = self.headers.get('Content-Length')
        if raw is None:
            self.close_connection = True
            raise ApiError(411, 'length_required', 'Content-Length header is required')
        try:
            length = int(raw)
        except ValueError:
            raise ApiError(400, 'invalid_length', 'Content-Length must be an integer') from None
        if length < 0:
            raise ApiError(400, 'invalid_length', 'Content-Length must be non-negative')
        if length > limit:
            self.close_connection = True
            raise ApiError(413, 'file_too_large', f'body exceeds the {MAX_UPLOAD_BYTES} byte file limit')
        data = self.rfile.read(length)
        if len(data) != length:
            self.close_connection = True
            raise ApiError(400, 'incomplete_body', 'request body ended early')
        return data

    def _json(self, status: int, payload: dict, head_only: bool=False) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _error(self, exc: ApiError) -> None:
        payload = {'code': exc.code, 'message': exc.message, 'max_upload_bytes': MAX_UPLOAD_BYTES if exc.status == 413 else None}
        payload = {k: v for k, v in payload.items() if v is not None}
        self._json(exc.status, payload)

def create_server(host: str='127.0.0.1', port: int=0, tmp_root: str | None=None, ttl_seconds: int | None=None) -> ThreadingHTTPServer:
    from .config import RESULT_TTL_SECONDS
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.store = Store(tmp_root or default_tmp_root(), ttl_seconds or RESULT_TTL_SECONDS)
    return server
