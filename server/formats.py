from __future__ import annotations
import os
import unicodedata
import zipfile
from .config import ALLOWED_FORMATS, FORMAT_EXTENSIONS
SNIFF_BYTES = 1024
SIGNATURES = (('jpeg', b'\xff\xd8\xff'), ('png', b'\x89PNG\r\n\x1a\n'), ('pdf', b'%PDF-'))
EXTENSION_FORMATS = {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.jpe': 'jpeg', '.jfif': 'jpeg', '.png': 'png', '.pdf': 'pdf', '.docx': 'docx'}

class UnsupportedFormat(ValueError):

    def __init__(self, message: str) -> None:
        super().__init__(message)

def _is_docx(path: str) -> bool:
    if not zipfile.is_zipfile(path):
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
    except (OSError, zipfile.BadZipFile):
        return False
    return 'word/document.xml' in names

def sniff(path: str) -> str | None:
    with open(path, 'rb') as handle:
        head = handle.read(SNIFF_BYTES)
    for fmt, signature in SIGNATURES:
        if head.startswith(signature):
            return fmt
    if 0 <= head.find(b'%PDF-') < SNIFF_BYTES:
        return 'pdf'
    if head.startswith(b'PK\x03\x04') and _is_docx(path):
        return 'docx'
    return None

def detect(path: str) -> str:
    try:
        fmt = sniff(path)
    except OSError as exc:
        raise UnsupportedFormat(f'cannot read uploaded file: {exc.strerror or exc}') from None
    if fmt is None:
        ext = os.path.splitext(path)[1].lower()
        fmt = EXTENSION_FORMATS.get(ext)
    if fmt is None or fmt not in ALLOWED_FORMATS:
        raise UnsupportedFormat('unsupported file format; allowed: ' + ', '.join(ALLOWED_FORMATS))
    return fmt

def detect_named(path: str, client_name: str) -> str:
    try:
        fmt = sniff(path)
    except OSError as exc:
        raise UnsupportedFormat(f'cannot read uploaded file: {exc.strerror or exc}') from None
    if fmt is not None and fmt in ALLOWED_FORMATS:
        return fmt
    ext = os.path.splitext(client_name)[1].lower()
    fmt = EXTENSION_FORMATS.get(ext)
    if fmt is None or fmt not in ALLOWED_FORMATS:
        raise UnsupportedFormat('unsupported file format; allowed: ' + ', '.join(ALLOWED_FORMATS))
    return fmt

def safe_client_name(raw: str) -> str:
    name = str(raw).replace('\\', '/').split('/')[-1]
    name = name.replace('\x00', '')
    name = ''.join((ch for ch in name if unicodedata.category(ch)[0] != 'C' or ch == '\t'))
    name = name.replace('\r', '').replace('\n', '').strip().strip('.')
    if not name:
        name = 'file'
    stem, ext = os.path.splitext(name)
    if len(stem) > 180:
        stem = stem[:180]
    return stem + ext[:16]

def extension_for(fmt: str) -> str:
    return FORMAT_EXTENSIONS[fmt]
