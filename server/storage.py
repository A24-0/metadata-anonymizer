from __future__ import annotations
import json
import os
import re
import shutil
import threading
import time
import uuid
from .config import FORMAT_EXTENSIONS, MIMETYPES, RESULT_TTL_SECONDS
ID_PATTERN = re.compile('[0-9a-f]{32}')

class Store:

    def __init__(self, root: str, ttl_seconds: int=RESULT_TTL_SECONDS) -> None:
        self.root = os.path.abspath(root)
        self.uploads = os.path.join(self.root, 'uploads')
        self.results = os.path.join(self.root, 'results')
        os.makedirs(self.uploads, mode=448, exist_ok=True)
        os.makedirs(self.results, mode=448, exist_ok=True)
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._claimed: dict[str, dict] = {}

    def begin_upload(self) -> tuple[str, str]:
        uid = uuid.uuid4().hex
        path = os.path.join(self.uploads, uid)
        os.makedirs(path, mode=448)
        return (uid, path)

    def end_upload(self, path: str) -> None:
        shutil.rmtree(path, ignore_errors=True)

    def put_result(self, blob: bytes, filename: str, fmt: str) -> tuple[str, str]:
        rid = uuid.uuid4().hex
        directory = os.path.join(self.results, rid)
        os.makedirs(directory, mode=448)
        path = os.path.join(directory, 'payload' + FORMAT_EXTENSIONS[fmt])
        with open(path, 'wb') as handle:
            handle.write(blob)
        meta = {'path': path, 'filename': filename, 'mime': MIMETYPES[fmt], 'format': fmt, 'size': len(blob), 'created': time.time()}
        with open(os.path.join(directory, 'meta.json'), 'w', encoding='utf-8') as handle:
            json.dump({k: v for k, v in meta.items() if k != 'path'}, handle)
        with self._lock:
            self._claimed[rid] = meta
        return (rid, path)

    def claim(self, rid: str) -> dict | None:
        if not ID_PATTERN.fullmatch(rid):
            return None
        with self._lock:
            meta = self._claimed.pop(rid, None)
        if meta is None:
            return None
        if time.time() - meta['created'] > self.ttl_seconds:
            self.discard(rid)
            return None
        if not os.path.exists(meta['path']):
            return None
        return meta

    def discard(self, rid: str) -> None:
        with self._lock:
            self._claimed.pop(rid, None)
        shutil.rmtree(os.path.join(self.results, rid), ignore_errors=True)

    def purge_expired(self) -> None:
        now = time.time()
        with self._lock:
            expired = [rid for rid, meta in self._claimed.items() if now - meta['created'] > self.ttl_seconds]
        for rid in expired:
            self.discard(rid)
        try:
            entries = list(os.scandir(self.results))
        except OSError:
            return
        for entry in entries:
            with self._lock:
                known = entry.name in self._claimed
            if known:
                continue
            try:
                if now - entry.stat().st_mtime > self.ttl_seconds:
                    shutil.rmtree(entry.path, ignore_errors=True)
            except OSError:
                continue

    def files(self) -> list[str]:
        found = []
        for base, _dirs, names in os.walk(self.root):
            for name in names:
                found.append(os.path.join(base, name))
        return found

    def is_empty(self) -> bool:
        return not self.files()
