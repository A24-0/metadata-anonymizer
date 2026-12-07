from __future__ import annotations

import hashlib
import os
import xml.etree.ElementTree as ET
import zipfile

import pytest

from app import clean, contract, read, registry
from app.docx import DocxHandler

NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_CORE = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_DCTERMS = "http://purl.org/dc/terms/"
NS_APP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"

CONTENT_TYPES_BASE = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="{NS_CT}">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
{{extra}}</Types>"""

ROOT_RELS_BASE = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{NS_REL}">
<Relationship Id="rId1" Type="{NS_OFFICE}/officeDocument" Target="word/document.xml"/>
{{extra}}</Relationships>"""

DOCUMENT_XML = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{NS_W}"><w:body><w:p><w:r><w:t>Тестовый документ</w:t></w:r></w:p></w:body></w:document>"""

CORE_FULL = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="{NS_CORE}" xmlns:dc="{NS_DC}" xmlns:dcterms="{NS_DCTERMS}" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>Секретный отчёт</dc:title>
<dc:subject>Внутренняя тема</dc:subject>
<dc:creator>Карабаш Михаил</dc:creator>
<cp:keywords>конфиденциально,тест</cp:keywords>
<cp:lastModifiedBy>Редактор Второй</cp:lastModifiedBy>
<cp:revision>7</cp:revision>
<dcterms:created xsi:type="dcterms:W3CDTF">2024-03-01T10:00:00Z</dcterms:created>
<dcterms:modified xsi:type="dcterms:W3CDTF">2024-03-05T18:30:00Z</dcterms:modified>
</cp:coreProperties>"""

CORE_EMPTY = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="{NS_CORE}" xmlns:dc="{NS_DC}" xmlns:dcterms="{NS_DCTERMS}">
<dc:creator></dc:creator>
<cp:lastModifiedBy/>
</cp:coreProperties>"""

APP_FULL = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="{NS_APP}" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
<Application>Microsoft Office Word</Application>
<Company>ООО Кибер</Company>
<TotalTime>42</TotalTime>
<Pages>3</Pages>
</Properties>"""

FIELDS = [
    "author", "last_modified_by", "created", "modified", "company",
    "title", "subject", "keywords", "revision", "total_time",
]


def write_zip(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return str(path)


def make_docx(tmp_path, name="doc.docx", core=CORE_FULL, app=APP_FULL):
    ct_extra = ""
    rels_extra = ""
    entries = [
        ("word/document.xml", DOCUMENT_XML),
    ]
    if core is not None:
        entries.append(("docProps/core.xml", core))
        ct_extra += (
            '<Override PartName="/docProps/core.xml" '
            'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        )
        rels_extra += (
            f'<Relationship Id="rId2" Type="{NS_REL}/metadata/core-properties" '
            'Target="docProps/core.xml"/>'
        )
    if app is not None:
        entries.append(("docProps/app.xml", app))
        ct_extra += (
            '<Override PartName="/docProps/app.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        )
        rels_extra += (
            f'<Relationship Id="rId3" Type="{NS_OFFICE}/extended-properties" '
            'Target="docProps/app.xml"/>'
        )
    entries = [
        ("[Content_Types].xml", CONTENT_TYPES_BASE.format(extra=ct_extra)),
        ("_rels/.rels", ROOT_RELS_BASE.format(extra=rels_extra)),
        *entries,
    ]
    return write_zip(tmp_path / name, entries)


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def by_key(result):
    return {f["key"]: f for f in result["fields"]}


def test_detect_docx_by_signature_and_extension(tmp_path):
    path = make_docx(tmp_path)
    assert registry.detect_format(path) == contract.FORMAT_DOCX
    fake = tmp_path / "renamed.bin"
    fake.write_bytes(open(path, "rb").read())
    assert registry.detect_format(str(fake)) == contract.FORMAT_DOCX
    assert isinstance(registry.get_handler(path), DocxHandler)


def test_field_spec_order_is_fixed():
    assert [k for k, _ in contract.fields_for("docx")] == FIELDS
    assert len(contract.fields_for("docx")) == 10


def test_read_full_set(tmp_path):
    path = make_docx(tmp_path)
    result = read(path)
    contract.validate_result(result, operation="read")
    assert result["file"]["format"] == "docx"
    got = by_key(result)
    assert got["author"]["value"] == "Карабаш Михаил"
    assert got["last_modified_by"]["value"] == "Редактор Второй"
    assert got["created"]["value"] == "2024-03-01T10:00:00+00:00"
    assert got["modified"]["value"] == "2024-03-05T18:30:00+00:00"
    assert got["company"]["value"] == "ООО Кибер"
    assert got["title"]["value"] == "Секретный отчёт"
    assert got["subject"]["value"] == "Внутренняя тема"
    assert got["keywords"]["value"] == "конфиденциально,тест"
    assert got["revision"]["value"] == "7"
    assert got["total_time"]["value"] == "42"
    assert all(f["status"] == contract.FOUND for f in result["fields"])
    assert result["warnings"] == []


def test_clean_removes_only_service_props(tmp_path):
    path = make_docx(tmp_path)
    out = str(tmp_path / "clean.docx")
    before_sha = sha(path)
    result = clean(path, out_path=out)

    contract.validate_result(result, operation="clean")
    assert sha(path) == before_sha, "оригинал изменился"
    assert os.path.exists(out) and sha(out) != before_sha

    removed = by_key(result)
    assert [k for k, v in removed.items() if v["status"] == contract.REMOVED] == FIELDS
    assert removed["author"]["old_value"] == "Карабаш Михаил"
    assert removed["created"]["old_value"] == "2024-03-01T10:00:00+00:00"
    assert result["report"]["partial"] is False
    assert any(w.startswith("sha256_before: ") for w in result["warnings"])
    assert any(w.startswith("sha256_after: ") for w in result["warnings"])
    assert any("clean_verified" in w and "zipfile" in w for w in result["warnings"])

    again = read(out)
    contract.validate_result(again, operation="read")
    assert all(f["status"] == contract.NOT_FOUND for f in again["fields"])

    with zipfile.ZipFile(out) as zf:
        assert "word/document.xml" in zf.namelist()
        assert "docProps/core.xml" in zf.namelist()
        for name in zf.namelist():
            if name.endswith(".xml") or name.endswith(".rels"):
                ET.fromstring(zf.read(name))
        doc = zf.read("word/document.xml")
    with zipfile.ZipFile(path) as zf:
        original_doc = zf.read("word/document.xml")
        original_ct = zf.read("[Content_Types].xml")
    assert doc == original_doc
    with zipfile.ZipFile(out) as zf:
        assert zf.read("[Content_Types].xml") == original_ct


def test_clean_keeps_other_app_props(tmp_path):
    path = make_docx(tmp_path)
    out = str(tmp_path / "clean.docx")
    clean(path, out_path=out)
    with zipfile.ZipFile(out) as zf:
        root = ET.fromstring(zf.read("docProps/app.xml"))
        names = {c.tag.split("}")[-1] for c in root}
        assert "Company" not in names and "TotalTime" not in names
        assert "Application" in names and "Pages" in names


def test_clean_opens_in_python_docx(tmp_path):
    docx = pytest.importorskip("docx")
    path = make_docx(tmp_path)
    out = str(tmp_path / "clean.docx")
    clean(path, out_path=out)
    document = docx.Document(out)
    assert document.paragraphs[0].text == "Тестовый документ"


def test_clean_opens_in_python_docx_when_fixture_built_by_it(tmp_path):
    docx = pytest.importorskip("docx")
    path = str(tmp_path / "src.docx")
    document = docx.Document()
    document.add_paragraph("Привет из python-docx")
    cp = document.core_properties
    cp.author = "Карабаш Михаил"
    cp.last_modified_by = "Редактор"
    cp.title = "Черновик"
    cp.subject = "Тема"
    cp.keywords = "a,b"
    cp.revision = 5
    cp.comments = "комментарий"
    document.save(path)

    before = read(path)
    contract.validate_result(before, operation="read")
    assert by_key(before)["author"]["value"] == "Карабаш Михаил"

    out = str(tmp_path / "src.clean.docx")
    result = clean(path, out_path=out)
    contract.validate_result(result, operation="clean")
    assert by_key(result)["author"]["status"] == contract.REMOVED
    docx.Document(out)
    assert all(f["status"] == contract.NOT_FOUND for f in read(out)["fields"])


def test_no_props_docx(tmp_path):
    path = make_docx(tmp_path, core=None, app=None)
    result = read(path)
    contract.validate_result(result, operation="read")
    assert all(f["status"] == contract.NOT_FOUND for f in result["fields"])
    assert any("docx_no_properties" in w for w in result["warnings"])

    out = str(tmp_path / "clean.docx")
    result = clean(path, out_path=out)
    contract.validate_result(result, operation="clean")
    assert all(f["status"] == contract.NOT_FOUND for f in result["fields"])
    assert os.path.exists(out)
    with zipfile.ZipFile(out) as zf:
        ET.fromstring(zf.read("word/document.xml"))


def test_empty_values_are_not_found(tmp_path):
    path = make_docx(tmp_path, core=CORE_EMPTY, app=APP_FULL)
    result = read(path)
    contract.validate_result(result, operation="read")
    got = by_key(result)
    assert got["author"]["status"] == contract.NOT_FOUND
    assert got["last_modified_by"]["status"] == contract.NOT_FOUND
    assert got["company"]["status"] == contract.FOUND


@pytest.mark.parametrize(
    "payload,name",
    [
        (b"this is definitely not a zip\n" * 4, "broken.docx"),
        (b"", "empty.docx"),
        (b"PK\x03\x04truncated", "truncated.docx"),
    ],
)
def test_broken_files_all_error_and_original_untouched(tmp_path, payload, name):
    path = tmp_path / name
    path.write_bytes(payload)
    digest = sha(str(path))

    result = read(str(path))
    contract.validate_result(result, operation="read")
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert result["file"]["format"] == "docx"

    out = str(tmp_path / ("out-" + name))
    cleaned = clean(str(path), out_path=out)
    contract.validate_result(cleaned, operation="clean")
    assert {f["status"] for f in cleaned["fields"]} == {contract.ERROR}
    assert not os.path.exists(out)
    assert sha(str(path)) == digest


def test_valid_zip_without_document_is_error(tmp_path):
    path = write_zip(tmp_path / "plain.docx", [("hello.txt", "hi")])
    result = read(path)
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert "word/document.xml" in result["warnings"][0]


def test_clean_rejects_same_out_path(tmp_path):
    path = make_docx(tmp_path)
    digest = sha(path)
    result = clean(path, out_path=path)
    contract.validate_result(result, operation="clean")
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert sha(path) == digest
