from __future__ import annotations
import hashlib
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import Any
from . import contract
from .base import BaseHandler
from .registry import register
CORE_PART = 'docProps/core.xml'
APP_PART = 'docProps/app.xml'
DOCUMENT_PART = 'word/document.xml'
NS_DC = 'http://purl.org/dc/elements/1.1/'
NS_CP = 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties'
NS_DCTERMS = 'http://purl.org/dc/terms/'
NS_APP = 'http://schemas.openxmlformats.org/officeDocument/2006/extended-properties'
NS_VT = 'http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes'
CORE_TAGS: tuple[tuple[str, str, str], ...] = (('author', NS_DC, 'creator'), ('last_modified_by', NS_CP, 'lastModifiedBy'), ('created', NS_DCTERMS, 'created'), ('modified', NS_DCTERMS, 'modified'), ('title', NS_DC, 'title'), ('subject', NS_DC, 'subject'), ('keywords', NS_CP, 'keywords'), ('revision', NS_CP, 'revision'))
APP_TAGS: tuple[tuple[str, str], ...] = (('company', 'Company'), ('total_time', 'TotalTime'))
REMOVE_FROM_CORE: frozenset[str] = frozenset({f'{{{ns}}}{tag}' for _, ns, tag in CORE_TAGS})
REMOVE_FROM_APP: frozenset[str] = frozenset((f'{{{NS_APP}}}{tag}' for _, tag in APP_TAGS))
DATE_KEYS: frozenset[str] = frozenset({'created', 'modified'})
ISO_RE = re.compile('^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(\\.\\d+)?(Z|[+-]\\d{2}:\\d{2})$')
for prefix, uri in (('cp', NS_CP), ('dc', NS_DC), ('dcterms', NS_DCTERMS)):
    ET.register_namespace(prefix, uri)

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def iso_date(text: str) -> str:
    value = text.strip()
    if ISO_RE.match(value):
        return value[:-1] + '+00:00' if value.endswith('Z') else value
    return value

def local(tag: str) -> tuple[str, str]:
    if tag.startswith('{'):
        ns, _, name = tag[1:].partition('}')
        return (ns, name)
    return ('', tag)

def read_part(zf: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        data = zf.read(name)
    except KeyError:
        return None
    return ET.fromstring(data)

def parse_props(zf: zipfile.ZipFile) -> dict[str, str]:
    found: dict[str, str] = {}
    core = read_part(zf, CORE_PART)
    if core is not None:
        by_tag = {(ns, tag): key for key, ns, tag in CORE_TAGS}
        for child in core:
            ns, tag = local(child.tag)
            key = by_tag.get((ns, tag))
            if key is None:
                continue
            text = ''.join(child.itertext()).strip()
            if text:
                found[key] = iso_date(text) if key in DATE_KEYS else text
    app = read_part(zf, APP_PART)
    if app is not None:
        by_tag = {f'{{{NS_APP}}}{tag}': key for key, tag in APP_TAGS}
        for child in app:
            key = by_tag.get(child.tag)
            if key is None:
                continue
            text = ''.join(child.itertext()).strip()
            if text:
                found[key] = text
    return found

def strip_core(root: ET.Element) -> None:
    for child in list(root):
        if child.tag in REMOVE_FROM_CORE:
            root.remove(child)

def strip_app(root: ET.Element) -> None:
    for child in list(root):
        if child.tag in REMOVE_FROM_APP:
            root.remove(child)

def serialize(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding='UTF-8', xml_declaration=True)

def open_package(path: str) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(path, 'r')
    except zipfile.BadZipFile as exc:
        raise ValueError(f'not a ZIP/DOCX package: {exc}') from exc
    return zf

def verify_package(out: str) -> list[str]:
    notes: list[str] = []
    with zipfile.ZipFile(out, 'r') as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f'broken zip entry after clean: {bad}')
        names = zf.namelist()
        if DOCUMENT_PART not in names:
            raise ValueError('word/document.xml missing after clean')
        xml_parts = [n for n in names if n.endswith('.xml') or n.endswith('.rels')]
        for name in xml_parts:
            ET.fromstring(zf.read(name))
        notes.append(f'clean_verified: zipfile перечитал {len(names)} записей, XML-частей {len(xml_parts)} — все well-formed')
    try:
        import docx as _docx
        document = _docx.Document(out)
        notes.append(f"clean_verified: python-docx {getattr(_docx, '__version__', '?')} открыл файл, параграфов {len(document.paragraphs)}")
    except ImportError:
        pass
    except Exception as exc:
        notes.append(f'python_docx_open_failed: {type(exc).__name__}: {exc} (zip/XML проверка пройдена)')
    return notes

@register
class DocxHandler(BaseHandler):
    format = contract.FORMAT_DOCX
    extensions = ('.docx',)

    def _extract(self, path: str) -> tuple[list[dict[str, Any]], list[str]]:
        size = self.size_of(path)
        if size == 0:
            raise ValueError('empty file: 0 bytes')
        warnings: list[str] = []
        with open_package(path) as zf:
            names = zf.namelist()
            if DOCUMENT_PART not in names:
                raise ValueError('not a DOCX package: word/document.xml not found')
            if CORE_PART not in names and APP_PART not in names:
                warnings.append('docx_no_properties: docProps/core.xml и docProps/app.xml отсутствуют')
            values = parse_props(zf)
        out: list[dict[str, Any]] = []
        for key, label in self.field_spec():
            value = values.get(key)
            if value:
                out.append(contract.field(key, label, contract.FOUND, value))
            else:
                out.append(contract.field(key, label, contract.NOT_FOUND))
        return (out, warnings)

    def _clean(self, path: str, out_path: str | os.PathLike[str] | None=None) -> tuple[list[dict[str, Any]], list[str]]:
        fields, warnings = self._extract(path)
        if out_path is None:
            warnings.append('clean_no_out_path: out_path не передан, очищенный файл не создан')
            return (fields, warnings)
        out = os.fspath(out_path)
        if os.path.abspath(out) == os.path.abspath(path):
            raise ValueError('out_path совпадает с исходным файлом: оригинал не перезаписывается')
        sha_before = sha256_file(path)
        directory = os.path.dirname(os.path.abspath(out)) or '.'
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.clean-', suffix='.docx', dir=directory)
        os.close(fd)
        try:
            with zipfile.ZipFile(path, 'r') as src:
                names = src.namelist()
                core = read_part(src, CORE_PART)
                app = read_part(src, APP_PART)
                if core is not None:
                    strip_core(core)
                if app is not None:
                    strip_app(app)
                new_core = serialize(core) if core is not None else None
                new_app = serialize(app) if app is not None else None
                with zipfile.ZipFile(tmp, 'w') as dst:
                    dst.comment = src.comment
                    for info in src.infolist():
                        if info.filename == CORE_PART and new_core is not None:
                            payload = new_core
                        elif info.filename == APP_PART and new_app is not None:
                            payload = new_app
                        else:
                            payload = src.read(info.filename)
                        dst.writestr(info, payload)
            try:
                os.chmod(tmp, os.stat(path).st_mode & 511)
            except OSError:
                pass
            warnings.extend(verify_package(tmp))
            os.replace(tmp, out)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        sha_after = sha256_file(out)
        warnings.append(f'sha256_before: {sha_before}')
        warnings.append(f'sha256_after: {sha_after}')
        cleaned, _ = self._extract(out)
        removed: list[dict[str, Any]] = []
        for before, after in zip(fields, cleaned):
            if before['status'] == contract.FOUND and after['status'] == contract.NOT_FOUND:
                removed.append(contract.field(before['key'], before['label'], contract.REMOVED, old_value=before['value']))
            else:
                removed.append(after)
        return (removed, warnings)
