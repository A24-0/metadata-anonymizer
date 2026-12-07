from __future__ import annotations
import os
import zipfile
from typing import Any, Iterable, Sequence
from . import contract
from .base import BaseHandler
from .contract import ContractError
__all__ = ['UnsupportedFormat', 'detect_format', 'get_handler', 'read', 'clean', 'batch', 'register', 'describe', 'handlers', 'SIGNATURES', 'EXTENSION_MAP']
SIGNATURES: tuple[tuple[str, bytes], ...] = ((contract.FORMAT_JPEG, b'\xff\xd8\xff'), (contract.FORMAT_PNG, b'\x89PNG\r\n\x1a\n'), (contract.FORMAT_PDF, b'%PDF-'))
SNIFF_BYTES = 1024
EXTENSION_MAP: dict[str, str] = {'.jpg': contract.FORMAT_JPEG, '.jpeg': contract.FORMAT_JPEG, '.jpe': contract.FORMAT_JPEG, '.jfif': contract.FORMAT_JPEG, '.png': contract.FORMAT_PNG, '.pdf': contract.FORMAT_PDF}
HANDLERS: dict[str, type[BaseHandler]] = {}
COUNT_KEYS: tuple[str, ...] = (contract.FOUND, contract.NOT_FOUND, contract.REMOVED, contract.NOT_SUPPORTED, contract.ERROR)

class UnsupportedFormat(ValueError):

    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f'unsupported format: {path} ({reason})')

def _sniff(head: bytes) -> str | None:
    for fmt, sig in SIGNATURES:
        if head.startswith(sig):
            return fmt
    idx = head.find(b'%PDF-')
    if 0 <= idx < SNIFF_BYTES:
        return contract.FORMAT_PDF
    return None

def detect_format(path: str | os.PathLike[str]) -> str:
    p = os.fspath(path)
    try:
        with open(p, 'rb') as fh:
            head = fh.read(SNIFF_BYTES)
    except OSError as exc:
        raise UnsupportedFormat(p, f'cannot read: {exc.strerror or exc}') from exc
    fmt = _sniff(head)
    if fmt is not None:
        return fmt
    if head.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(p) as zf:
                if 'word/document.xml' in zf.namelist():
                    return contract.FORMAT_DOCX
        except (zipfile.BadZipFile, OSError):
            pass
    ext = os.path.splitext(p)[1].lower()
    fallback = EXTENSION_MAP.get(ext)
    if fallback is not None:
        return fallback
    detail = 'empty file' if not head else f'unknown signature {head[:8]!r}'
    raise UnsupportedFormat(p, f"{detail}, extension {ext or '<none>'!r}")

def register(handler: type[BaseHandler]) -> type[BaseHandler]:
    if not isinstance(handler, type) or not issubclass(handler, BaseHandler):
        raise TypeError('register() expects a BaseHandler subclass')
    fmt = handler.format
    if fmt not in contract.FIELD_SPECS:
        raise ContractError(f'handler {handler.__name__} declares unknown format {fmt!r}')
    if fmt in HANDLERS and HANDLERS[fmt] is not handler:
        raise ContractError(f'format {fmt!r} already registered by {HANDLERS[fmt].__name__}')
    for ext in handler.extensions:
        EXTENSION_MAP.setdefault(ext.lower(), fmt)
    HANDLERS[fmt] = handler
    return handler

def get_handler(path: str | os.PathLike[str]) -> BaseHandler:
    fmt = detect_format(path)
    try:
        cls = HANDLERS[fmt]
    except KeyError:
        raise UnsupportedFormat(os.fspath(path), f'no handler registered for {fmt}') from None
    return cls()

def read(path: str | os.PathLike[str]) -> dict[str, Any]:
    p = os.fspath(path)
    try:
        handler = get_handler(p)
    except UnsupportedFormat as exc:
        return contract.error_result(os.path.basename(p), _guess_format_for_error(p), _safe_size(p), str(exc), contract.ERROR_UNSUPPORTED_FORMAT)
    return handler.read(p)

def clean(path: str | os.PathLike[str], out_path: str | os.PathLike[str] | None=None) -> dict[str, Any]:
    p = os.fspath(path)
    try:
        handler = get_handler(p)
    except UnsupportedFormat as exc:
        return contract.error_result(os.path.basename(p), _guess_format_for_error(p), _safe_size(p), str(exc), contract.ERROR_UNSUPPORTED_FORMAT)
    return handler.clean(p, out_path=out_path)

def _counts(fields: Iterable[Any]) -> dict[str, int]:
    counts = {key: 0 for key in COUNT_KEYS}
    for item in fields:
        status = item.get('status') if isinstance(item, dict) else None
        if status in counts:
            counts[status] += 1
    return counts

def _batch_item(path: str, out_root: str, taken: set[str]) -> dict[str, Any]:
    name = os.path.basename(path)
    size_before = _safe_size(path)
    stem, ext = os.path.splitext(name)
    out_name = name
    index = 2
    while out_name.lower() in taken:
        out_name = f'{stem}__{index}{ext}'
        index += 1
    taken.add(out_name.lower())
    out_path = os.path.join(out_root, out_name)
    item: dict[str, Any] = {'path': path, 'name': name, 'format': _guess_format_for_error(path), 'ok': False, 'out_path': None, 'size_before': size_before, 'size_after': 0, 'counts': {key: 0 for key in COUNT_KEYS}, 'warnings': [], 'error': None}
    try:
        result = clean(path, out_path=out_path)
    except Exception as exc:
        item['error'] = f'{type(exc).__name__}: {exc}'
        item['counts'][contract.ERROR] = 1
        return item
    item['format'] = result['file']['format']
    item['counts'] = _counts(result.get('fields') or [])
    item['warnings'] = list(result.get('warnings') or [])
    written = os.path.exists(out_path) and size_before > 0
    if item['counts'][contract.ERROR] == 0 and written:
        item['ok'] = True
        item['out_path'] = out_path
        item['size_after'] = _safe_size(out_path)
    else:
        item['error'] = _first_error(result, item['warnings'])
        if os.path.exists(out_path) and (not written):
            try:
                os.unlink(out_path)
            except OSError:
                pass
    return item

def _first_error(result: dict[str, Any], warnings: Sequence[str]) -> str:
    for warning in warnings:
        if warning.split(':', 1)[0] in (contract.ERROR_UNSUPPORTED_FORMAT, contract.ERROR_UNREADABLE_FILE, contract.ERROR_PARSE_FAILED):
            return warning
    errors = [f['key'] for f in result.get('fields') or [] if f.get('status') == contract.ERROR]
    if errors:
        return f'{contract.ERROR_PARSE_FAILED}: ' + ', '.join(errors)
    if not warnings:
        return 'cleaned file not written'
    return warnings[0]

def batch(paths: Iterable[str | os.PathLike[str]], out_dir: str | os.PathLike[str]) -> dict[str, Any]:
    out_root = os.fspath(out_dir)
    os.makedirs(out_root, exist_ok=True)
    items = []
    taken: set[str] = set()
    for path in sorted((os.fspath(p) for p in paths)):
        items.append(_batch_item(path, out_root, taken))
    return {'out_dir': out_root, 'items': items, 'totals': {'processed': len(items), 'failed': sum((1 for item in items if not item['ok'])), 'cleaned': sum((1 for item in items if item['ok'])), 'size_before': sum((item['size_before'] for item in items)), 'size_after': sum((item['size_after'] for item in items))}}

def _guess_format_for_error(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return EXTENSION_MAP.get(ext, contract.FORMAT_JPEG)

def _safe_size(path: str) -> int:
    try:
        return os.stat(path).st_size
    except OSError:
        return 0

def describe() -> dict[str, Any]:
    return {'formats': {fmt: {'handler': HANDLERS[fmt].__name__ if fmt in HANDLERS else None, 'extensions': sorted((e for e, f in EXTENSION_MAP.items() if f == fmt)), 'fields': [{'key': k, 'label': lbl} for k, lbl in contract.FIELD_SPECS[fmt]]} for fmt in contract.FORMATS}, 'statuses': sorted(contract.STATUSES), 'signatures': {fmt: sig.hex() for fmt, sig in SIGNATURES}}

def handlers() -> Iterable[type[BaseHandler]]:
    return tuple(HANDLERS.values())
