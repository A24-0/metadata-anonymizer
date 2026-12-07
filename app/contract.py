from __future__ import annotations
from typing import Any, Iterable, Mapping, Sequence
FOUND = 'found'
NOT_FOUND = 'not_found'
REMOVED = 'removed'
NOT_SUPPORTED = 'not_supported'
ERROR = 'error'
STATUSES: frozenset[str] = frozenset({FOUND, NOT_FOUND, REMOVED, NOT_SUPPORTED, ERROR})
FORMAT_JPEG = 'jpeg'
FORMAT_PNG = 'png'
FORMAT_PDF = 'pdf'
FORMAT_DOCX = 'docx'
FORMATS: tuple[str, ...] = (FORMAT_JPEG, FORMAT_PNG, FORMAT_PDF, FORMAT_DOCX)
IMAGE_FIELDS: tuple[tuple[str, str], ...] = (('author', 'Автор'), ('software', 'Программа'), ('gps', 'Геометка'), ('date_taken', 'Дата съёмки'), ('date_modified', 'Дата изменения'), ('device_make', 'Производитель устройства'), ('device_model', 'Модель устройства'), ('serial', 'Серийный номер'), ('copyright', 'Правообладатель'), ('description', 'Описание'), ('xmp_history', 'История изменений XMP'))
PDF_FIELDS: tuple[tuple[str, str], ...] = (('author', 'Автор'), ('creator', 'Создатель'), ('producer', 'Производитель файла'), ('created', 'Дата создания'), ('modified', 'Дата изменения'), ('title', 'Заголовок'), ('subject', 'Тема'), ('keywords', 'Ключевые слова'), ('xmp_creator_tool', 'Инструмент XMP'))
DOCX_FIELDS: tuple[tuple[str, str], ...] = (('author', 'Автор'), ('last_modified_by', 'Кем изменён'), ('created', 'Дата создания'), ('modified', 'Дата изменения'), ('company', 'Организация'), ('title', 'Заголовок'), ('subject', 'Тема'), ('keywords', 'Ключевые слова'), ('revision', 'Ревизия'), ('total_time', 'Общее время редактирования'))
FIELD_SPECS: dict[str, tuple[tuple[str, str], ...]] = {FORMAT_JPEG: IMAGE_FIELDS, FORMAT_PNG: IMAGE_FIELDS, FORMAT_PDF: PDF_FIELDS, FORMAT_DOCX: DOCX_FIELDS}
FIELD_SOURCES: dict[str, dict[str, str]] = {FORMAT_JPEG: {'author': 'EXIF IFD0 Artist / XMP dc:creator', 'software': 'EXIF IFD0 Software / XMP xmp:CreatorTool', 'gps': 'EXIF GPS-IFD (0x8825) / XMP exif:GPS*', 'date_taken': 'EXIF Exif-IFD (0x8769) DateTimeOriginal', 'date_modified': 'EXIF IFD0 DateTime', 'device_make': 'EXIF IFD0 Make', 'device_model': 'EXIF IFD0 Model', 'serial': 'EXIF Exif-IFD BodySerialNumber', 'copyright': 'EXIF IFD0 Copyright / XMP dc:rights', 'description': 'EXIF IFD0 ImageDescription / XMP dc:description', 'xmp_history': 'XMP xmpMM:History (APP1 xap/1.0)'}, FORMAT_PNG: {'author': 'tEXt/zTXt/iTXt Author / eXIf Artist', 'software': 'tEXt/iTXt Software / eXIf Software', 'gps': 'eXIf GPS-IFD', 'date_taken': 'eXIf DateTimeOriginal', 'date_modified': 'tIME / eXIf DateTime', 'device_make': 'eXIf Make', 'device_model': 'eXIf Model', 'serial': 'eXIf BodySerialNumber', 'copyright': 'tEXt/iTXt Copyright', 'description': 'tEXt/iTXt Description', 'xmp_history': 'iTXt XML:com.adobe.xmp → xmpMM:History'}, FORMAT_PDF: {'author': '/Info /Author, XMP dc:creator', 'creator': '/Info /Creator, XMP xmp:CreatorTool', 'producer': '/Info /Producer, XMP pdf:Producer', 'created': '/Info /CreationDate, XMP xmp:CreateDate', 'modified': '/Info /ModDate, XMP xmp:ModifyDate', 'title': '/Info /Title, XMP dc:title', 'subject': '/Info /Subject, XMP dc:description', 'keywords': '/Info /Keywords, XMP pdf:Keywords', 'xmp_creator_tool': 'XMP xmp:CreatorTool'}, FORMAT_DOCX: {'author': 'docProps/core.xml dc:creator', 'last_modified_by': 'docProps/core.xml cp:lastModifiedBy', 'created': 'docProps/core.xml dcterms:created', 'modified': 'docProps/core.xml dcterms:modified', 'company': 'docProps/app.xml Company', 'title': 'docProps/core.xml dc:title', 'subject': 'docProps/core.xml dc:subject', 'keywords': 'docProps/core.xml cp:keywords', 'revision': 'docProps/core.xml cp:revision', 'total_time': 'docProps/app.xml TotalTime'}}
WARN_PDF_EMBEDDED = 'pdf_has_embedded_files_not_cleaned'
WARN_STUB_PREFIX = 'stub:'
ERROR_UNSUPPORTED_FORMAT = 'unsupported_format'
ERROR_UNREADABLE_FILE = 'unreadable_file'
ERROR_PARSE_FAILED = 'parse_failed'
ERROR_CONTRACT_VIOLATION = 'contract_violation'

class ContractError(ValueError):
    pass

def fields_for(fmt: str) -> tuple[tuple[str, str], ...]:
    try:
        return FIELD_SPECS[fmt]
    except KeyError:
        raise ContractError(f'unknown format: {fmt!r}') from None

def field_spec(fmt: str) -> dict[str, str]:
    return dict(fields_for(fmt))
REPORT_KEY = 'report'
REPORT_REMOVED = 'removed'
REPORT_ABSENT = 'absent'
REPORT_KEPT = 'kept'
REPORT_PARTIAL = 'partial'
REPORT_KEYS: tuple[str, ...] = (REPORT_REMOVED, REPORT_ABSENT, REPORT_KEPT, REPORT_PARTIAL)

def field(key: str, label: str, status: str, value: str | None=None, old_value: str | None=None) -> dict[str, Any]:
    if status not in STATUSES:
        raise ContractError(f'unknown status {status!r} for field {key!r}')
    item: dict[str, Any] = {'key': key, 'label': label, 'status': status, 'value': value}
    if old_value is not None:
        if status != REMOVED:
            raise ContractError(f'field {key!r} has old_value with status={status}; old_value только у removed')
        if not isinstance(old_value, str) or not old_value:
            raise ContractError(f'field {key!r} old_value must be a non-empty string')
        item['old_value'] = old_value
    return item

def report_for(fields: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    keys_by_status: dict[str, list[str]] = {}
    for item in fields:
        status = item.get('status')
        key = item.get('key')
        if isinstance(key, str):
            keys_by_status.setdefault(str(status), []).append(key)
    kept = keys_by_status.get(FOUND, [])
    return {REPORT_REMOVED: keys_by_status.get(REMOVED, []), REPORT_ABSENT: keys_by_status.get(NOT_FOUND, []), REPORT_KEPT: kept, REPORT_PARTIAL: bool(kept)}

def build_result(name: str, fmt: str, size_bytes: int, fields: Iterable[Mapping[str, Any]]=(), warnings: Iterable[str]=(), report: Mapping[str, Any] | bool | None=None) -> dict[str, Any]:
    spec = fields_for(fmt)
    provided: dict[str, Mapping[str, Any]] = {}
    for item in fields:
        key = item.get('key')
        if key not in dict(spec):
            raise ContractError(f'unknown field key {key!r} for format {fmt!r}')
        if key in provided:
            raise ContractError(f'duplicate field {key!r}')
        provided[key] = item
    with_report = report is not None
    out: list[dict[str, Any]] = []
    for key, label in spec:
        item = provided.get(key)
        if item is None:
            out.append(_result_field(key, label, NOT_FOUND, None, None, with_report))
            continue
        status = item.get('status')
        if status not in STATUSES:
            raise ContractError(f'unknown status {status!r} for field {key!r}')
        value = item.get('value')
        old_value = item.get('old_value')
        if status == FOUND and (not value):
            raise ContractError(f'field {key!r} has status=found without value')
        if status != FOUND and value is not None:
            raise ContractError(f'field {key!r} has status={status} with value')
        if old_value is not None:
            if status != REMOVED:
                raise ContractError(f'field {key!r} has old_value with status={status}; old_value только у removed')
            if not isinstance(old_value, str) or not old_value:
                raise ContractError(f'field {key!r} old_value must be a non-empty string')
        if with_report and status == REMOVED and (not old_value):
            raise ContractError(f'field {key!r} status=removed without old_value in clean result')
        out.append(_result_field(key, label, status, value, old_value, with_report))
    result: dict[str, Any] = {'file': {'name': name, 'format': fmt, 'size_bytes': size_bytes}, 'fields': out, 'warnings': list(warnings)}
    if with_report:
        result[REPORT_KEY] = report_for(out) if report is True else validate_report(report, out)
    return result

def _result_field(key: str, label: str, status: str, value: str | None, old_value: str | None, with_report: bool) -> dict[str, Any]:
    item: dict[str, Any] = {'key': key, 'label': label, 'status': status, 'value': value}
    if with_report:
        item['old_value'] = old_value if status == REMOVED else None
    return item

def validate_report(report: Any, fields: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not isinstance(report, Mapping):
        raise ContractError(f'report must be an object, got {type(report).__name__}')
    if set(report) != set(REPORT_KEYS):
        raise ContractError(f'report keys must be {list(REPORT_KEYS)}, got {sorted(report)}')
    expected = report_for(fields)
    for key in (REPORT_REMOVED, REPORT_ABSENT, REPORT_KEPT):
        value = report[key]
        if not isinstance(value, list) or not all((isinstance(v, str) for v in value)):
            raise ContractError(f'report.{key} must be a list of field keys')
        if len(set(value)) != len(value):
            raise ContractError(f'report.{key} contains duplicate keys')
        if value != expected[key]:
            raise ContractError(f'report.{key} disagrees with field statuses: {value} != {expected[key]}')
    partial = report[REPORT_PARTIAL]
    if not isinstance(partial, bool):
        raise ContractError(f'report.partial must be bool, got {partial!r}')
    if partial != bool(expected[REPORT_KEPT]):
        raise ContractError(f'report.partial={partial} but kept={expected[REPORT_KEPT]}')
    return dict(report)

def error_result(name: str, fmt: str, size_bytes: int, message: str, code: str=ERROR_PARSE_FAILED, with_report: bool=False) -> dict[str, Any]:
    warnings = [f'{code}: {message}']
    fields = [{'key': key, 'label': label, 'status': ERROR, 'value': None} for key, label in fields_for(fmt)]
    result: dict[str, Any] = {'file': {'name': name, 'format': fmt, 'size_bytes': size_bytes}, 'fields': fields, 'warnings': warnings}
    if with_report:
        result[REPORT_KEY] = report_for(fields)
    return result

def validate_result(result: Any, operation: str | None=None) -> None:
    if not isinstance(result, dict):
        raise ContractError(f'result must be dict, got {type(result).__name__}')
    if operation not in (None, 'read', 'clean'):
        raise ContractError(f"operation must be 'read', 'clean' or None, got {operation!r}")
    has_report = REPORT_KEY in result
    if operation == 'read' and has_report:
        raise ContractError('read() must not contain a report block')
    if operation == 'clean' and (not has_report):
        raise ContractError('clean() must contain a report block')
    extra = set(result) - {'file', 'fields', 'warnings', REPORT_KEY}
    if extra:
        raise ContractError(f'unexpected top-level keys: {sorted(extra)}')
    for key in ('file', 'fields', 'warnings'):
        if key not in result:
            raise ContractError(f'missing top-level key {key!r}')
    file_info = result['file']
    if not isinstance(file_info, dict):
        raise ContractError('file must be an object')
    fkeys = set(file_info)
    if fkeys != {'name', 'format', 'size_bytes'}:
        raise ContractError(f'file keys must be name/format/size_bytes, got {sorted(fkeys)}')
    if not isinstance(file_info['name'], str) or not file_info['name']:
        raise ContractError('file.name must be a non-empty string')
    fmt = file_info['format']
    if fmt not in FIELD_SPECS:
        raise ContractError(f'file.format must be one of {list(FORMATS)}, got {fmt!r}')
    size = file_info['size_bytes']
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ContractError(f'file.size_bytes must be int >= 0, got {size!r}')
    if not isinstance(result['warnings'], list):
        raise ContractError('warnings must be a list')
    for w in result['warnings']:
        if not isinstance(w, str) or not w:
            raise ContractError(f'warnings items must be non-empty strings, got {w!r}')
    fields = result['fields']
    if not isinstance(fields, list):
        raise ContractError('fields must be a list')
    spec = fields_for(fmt)
    expected_keys = [k for k, _ in spec]
    got_keys = [f.get('key') if isinstance(f, dict) else None for f in fields]
    missing = [k for k in expected_keys if k not in got_keys]
    if missing:
        raise ContractError(f'missing fields for {fmt}: {missing}')
    if got_keys != expected_keys:
        raise ContractError(f'fields must be exactly {expected_keys} in that order, got {got_keys}')
    labels = dict(spec)
    for item in fields:
        if not isinstance(item, dict):
            raise ContractError(f'field must be an object, got {type(item).__name__}')
        if set(item) not in ({'key', 'label', 'status', 'value'}, {'key', 'label', 'status', 'value', 'old_value'}):
            raise ContractError(f'field keys must be key/label/status/value[/old_value], got {sorted(item)}')
        key, label, status, value = (item['key'], item['label'], item['status'], item['value'])
        if label != labels[key]:
            raise ContractError(f'label mismatch for {key!r}: {label!r} != {labels[key]!r}')
        if status not in STATUSES:
            raise ContractError(f'unknown status {status!r} for field {key!r}')
        if status == FOUND:
            if not isinstance(value, str) or not value:
                raise ContractError(f'field {key!r} status=found requires non-empty string value')
        elif value is not None:
            raise ContractError(f'field {key!r} status={status} must have value=None')
        if 'old_value' in item:
            old_value = item['old_value']
            if status == REMOVED:
                if not isinstance(old_value, str) or not old_value:
                    raise ContractError(f'field {key!r} status=removed requires non-empty string old_value')
            elif old_value is not None:
                raise ContractError(f'field {key!r} status={status} must have old_value=None')
    if has_report:
        validate_report(result[REPORT_KEY], fields)
