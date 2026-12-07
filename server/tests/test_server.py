from __future__ import annotations
import http.client
import json
import os
import re
import sys
import threading
import uuid
import zipfile
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from app import validate_result
from server.config import MAX_UPLOAD_BYTES
from server.http import create_server
FIXTURES = ROOT / 'var' / 'fixtures'
ID_RE = re.compile('^[0-9a-f]{32}$')
NS_CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
NS_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
NS_W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS_OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS_CORE = 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties'
NS_DC = 'http://purl.org/dc/elements/1.1/'
NS_DCTERMS = 'http://purl.org/dc/terms/'
NS_APP = 'http://schemas.openxmlformats.org/officeDocument/2006/extended-properties'
DOCX_PARTS = {'[Content_Types].xml': f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="{NS_CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>', '_rels/.rels': f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{NS_REL}"><Relationship Id="rId1" Type="{NS_OFFICE}/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="{NS_REL}/metadata/core-properties" Target="docProps/core.xml"/><Relationship Id="rId3" Type="{NS_OFFICE}/extended-properties" Target="docProps/app.xml"/></Relationships>', 'word/document.xml': f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{NS_W}"><w:body><w:p><w:r><w:t>Договор</w:t></w:r></w:p></w:body></w:document>', 'docProps/core.xml': f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="{NS_CORE}" xmlns:dc="{NS_DC}" xmlns:dcterms="{NS_DCTERMS}" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:creator>Карабаш Михаил</dc:creator><cp:lastModifiedBy>Редактор</cp:lastModifiedBy><dcterms:created xsi:type="dcterms:W3CDTF">2024-03-01T10:00:00Z</dcterms:created></cp:coreProperties>', 'docProps/app.xml': f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="{NS_APP}" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>Microsoft Office Word</Application><Company>ООО Кибер</Company></Properties>'}

def make_docx(path: Path) -> bytes:
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, payload in DOCX_PARTS.items():
            archive.writestr(name, payload)
    return path.read_bytes()

def read_fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()

def multipart(name: str, data: bytes) -> tuple[bytes, str]:
    boundary = '----kiber' + uuid.uuid4().hex
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode('utf-8')
    tail = f'\r\n--{boundary}--\r\n'.encode('ascii')
    return (head + data + tail, f'multipart/form-data; boundary={boundary}')

@pytest.fixture()
def server(tmp_path):
    tmp_root = tmp_path / 'tmp'
    instance = create_server('127.0.0.1', 0, str(tmp_root))
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    try:
        yield (instance, instance.server_address[1], tmp_root)
    finally:
        instance.shutdown()
        instance.server_close()
        thread.join(timeout=5)

def post(port: int, path: str, body: bytes, content_type: str) -> tuple[int, dict, bytes]:
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=120)
    try:
        connection.request('POST', path, body=body, headers={'Content-Type': content_type, 'Content-Length': str(len(body))})
        response = connection.getresponse()
        payload = response.read()
        return (response.status, dict(response.getheaders()), payload)
    finally:
        connection.close()

def get(port: int, path: str) -> tuple[int, dict, bytes]:
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=120)
    try:
        connection.request('GET', path)
        response = connection.getresponse()
        payload = response.read()
        return (response.status, dict(response.getheaders()), payload)
    finally:
        connection.close()

def upload_multipart(port: int, name: str, data: bytes):
    body, content_type = multipart(name, data)
    return post(port, '/upload', body, content_type)

def json_of(payload: bytes) -> dict:
    return json.loads(payload.decode('utf-8'))

def contract_part(result: dict) -> dict:
    return {key: result[key] for key in ('file', 'fields', 'warnings', 'report') if key in result}

def by_key(result: dict) -> dict:
    return {item['key']: item for item in result['fields']}

def files_under(root: Path) -> list[str]:
    return [os.path.join(base, name) for base, _dirs, names in os.walk(root) for name in names]

def test_limit_is_20_mib():
    assert MAX_UPLOAD_BYTES == 20 * 1024 * 1024

def test_health_reports_limit(server):
    _instance, port, _tmp = server
    status, _headers, body = get(port, '/health')
    payload = json_of(body)
    assert status == 200
    assert payload['max_upload_bytes'] == MAX_UPLOAD_BYTES
    assert 'docx' in payload['formats']

def test_jpeg_multipart_roundtrip(server):
    _instance, port, tmp_root = server
    source = read_fixture('01_jpg_full.jpg')
    status, headers, body = upload_multipart(port, 'photo.jpg', source)
    result = json_of(body)
    assert status == 200
    validate_result(contract_part(result), 'clean')
    assert result['file']['name'] == 'photo.jpg'
    assert result['file']['format'] == 'jpeg'
    assert result['file']['size_bytes'] == len(source)
    assert ID_RE.fullmatch(result['id'])
    assert result['download_url'] == '/result/' + result['id']
    assert files_under(tmp_root / 'uploads') == []
    status, headers, blob = get(port, result['download_url'])
    assert status == 200
    assert headers['Content-Type'] == 'image/jpeg'
    assert headers['Content-Disposition'].startswith('attachment;')
    assert 'filename="photo.jpg"' in headers['Content-Disposition']
    assert blob.startswith(b'\xff\xd8\xff')
    assert files_under(tmp_root) == []

def test_pdf_octet_stream_with_name(server):
    _instance, port, tmp_root = server
    source = read_fixture('05_pdf_full.pdf')
    status, _headers, body = post(port, '/upload?name=%D0%BE%D1%82%D1%87%D1%91%D1%82.pdf', source, 'application/octet-stream')
    result = json_of(body)
    assert status == 200
    validate_result(contract_part(result), 'clean')
    assert result['file']['format'] == 'pdf'
    assert result['file']['name'] == 'отчёт.pdf'
    status, headers, blob = get(port, result['download_url'])
    assert status == 200
    assert headers['Content-Type'] == 'application/pdf'
    assert "filename*=UTF-8''%D0%BE%D1%82%D1%87%D1%91%D1%82.pdf" in headers['Content-Disposition']
    assert blob.startswith(b'%PDF-')
    assert files_under(tmp_root) == []

def test_docx_upload_and_clean(server, tmp_path):
    _instance, port, tmp_root = server
    source = make_docx(tmp_path / 'src.docx')
    status, _headers, body = upload_multipart(port, 'договор.docx', source)
    result = json_of(body)
    assert status == 200
    validate_result(contract_part(result), 'clean')
    assert result['file']['format'] == 'docx'
    assert result['file']['name'] == 'договор.docx'
    assert by_key(result)['author']['status'] == 'removed'
    status, headers, blob = get(port, result['download_url'])
    assert status == 200
    assert headers['Content-Type'] == 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    assert blob[:4] == b'PK\x03\x04'
    cleaned = tmp_path / 'cleaned.docx'
    cleaned.write_bytes(blob)
    with zipfile.ZipFile(cleaned) as archive:
        core = archive.read('docProps/core.xml').decode('utf-8')
    assert 'Карабаш' not in core
    assert files_under(tmp_root) == []

def test_xlsx_rejected_415(server, tmp_path):
    _instance, port, tmp_root = server
    path = tmp_path / 'table.xlsx'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('xl/workbook.xml', '<workbook/>')
    status, headers, body = upload_multipart(port, 'table.xlsx', path.read_bytes())
    payload = json_of(body)
    assert status == 415
    assert payload['code'] == 'unsupported_format'
    assert 'allowed' in payload['message']
    assert files_under(tmp_root) == []

def test_exactly_20_mib_accepted(server):
    _instance, port, _tmp = server
    source = read_fixture('01_jpg_full.jpg')
    oversize = source + b'\x00' * (MAX_UPLOAD_BYTES - len(source))
    assert len(oversize) == MAX_UPLOAD_BYTES
    status, _headers, _body = upload_multipart(port, 'big.jpg', oversize)
    assert status == 200

def test_20_mib_plus_one_rejected_413(server):
    _instance, port, tmp_root = server
    source = read_fixture('01_jpg_full.jpg')
    oversize = source + b'\x00' * (MAX_UPLOAD_BYTES + 1 - len(source))
    assert len(oversize) == MAX_UPLOAD_BYTES + 1
    status, _headers, body = upload_multipart(port, 'big.jpg', oversize)
    payload = json_of(body)
    assert status == 413
    assert payload['code'] == 'file_too_large'
    assert payload['max_upload_bytes'] == MAX_UPLOAD_BYTES
    assert files_under(tmp_root) == []

def test_broken_jpeg_is_200_with_error_status(server):
    _instance, port, tmp_root = server
    status, _headers, body = upload_multipart(port, 'broken.jpg', b'\xff\xd8\xff' + b'garbage' * 500)
    result = json_of(body)
    assert status == 200
    assert all((item['status'] == 'error' for item in result['fields']))
    assert result['warnings']
    assert result['id'] is None
    assert result['download_url'] is None
    assert files_under(tmp_root) == []

def test_second_download_is_404(server):
    _instance, port, _tmp = server
    _status, _headers, body = upload_multipart(port, 'photo.jpg', read_fixture('02_jpg_clean.jpg'))
    url = json_of(body)['download_url']
    first_status, _headers, _blob = get(port, url)
    second_status, _headers, second_body = get(port, url)
    assert first_status == 200
    assert second_status == 404
    assert json_of(second_body)['code'] == 'result_not_found'

def test_unknown_result_id_is_404(server):
    _instance, port, _tmp = server
    status, _headers, body = get(port, '/result/' + '0' * 32)
    assert status == 404
    assert json_of(body)['code'] == 'result_not_found'

def test_multipart_without_file_part_is_400(server):
    _instance, port, _tmp = server
    boundary = '----kiber' + uuid.uuid4().hex
    body = f'--{boundary}\r\nContent-Disposition: form-data; name="comment"\r\n\r\nhello\r\n--{boundary}--\r\n'.encode('utf-8')
    status, _headers, payload = post(port, '/upload', body, f'multipart/form-data; boundary={boundary}')
    assert status == 400
    assert json_of(payload)['code'] == 'file_part_missing'

def test_octet_stream_requires_name(server):
    _instance, port, _tmp = server
    status, _headers, body = post(port, '/upload', read_fixture('02_jpg_clean.jpg'), 'application/octet-stream')
    assert status == 400
    assert json_of(body)['code'] == 'file_name_required'

def test_other_content_type_is_415(server):
    _instance, port, _tmp = server
    status, _headers, body = post(port, '/upload', b'hello', 'text/plain')
    assert status == 415
    assert json_of(body)['code'] == 'unsupported_media_type'

def test_no_server_paths_leaked(server):
    _instance, port, tmp_root = server
    status, _headers, body = upload_multipart(port, 'photo.jpg', read_fixture('01_jpg_full.jpg'))
    result = json_of(body)
    assert status == 200
    status, headers, _blob = get(port, result['download_url'])
    assert status == 200
    haystack = body.decode('utf-8') + ' '.join(headers.values())
    assert str(tmp_root) not in haystack
    assert str(tmp_root.parent) not in haystack
    assert 'uploads' not in haystack
    assert 'payload' not in haystack

def test_client_filename_cannot_escape_result_name(server):
    _instance, port, _tmp = server
    status, _headers, body = upload_multipart(port, '../../etc/passwd.jpg', read_fixture('02_jpg_clean.jpg'))
    result = json_of(body)
    assert status == 200
    assert result['file']['name'] == 'passwd.jpg'
    status, headers, _blob = get(port, result['download_url'])
    assert status == 200
    assert 'passwd.jpg' in headers['Content-Disposition']

def test_unsupported_method_is_405(server):
    _instance, port, _tmp = server
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        connection.request('DELETE', '/upload')
        response = connection.getresponse()
        payload = response.read()
    finally:
        connection.close()
    assert response.status == 405
    assert json_of(payload)['code'] == 'method_not_allowed'
