"""Реестр: сигнатуры, подмена расширения, unsupported, read/clean, обработка ошибок."""
from __future__ import annotations

import os

import pytest

from app import contract, registry
from app.base import BaseHandler
from realdata_support import DATA_DIR as TESTDATA, have_testdata


def make(tmp_path, name: str, payload: bytes) -> str:
    p = tmp_path / name
    p.write_bytes(payload)
    return str(p)


@pytest.mark.parametrize(
    "name,payload,fmt",
    [
        ("a.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 32, "jpeg"),
        ("a.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "png"),
        ("a.pdf", b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n", "pdf"),
        # PDF с мусором перед заголовком — тоже pdf
        ("b.pdf", b"junk\n%PDF-1.4\n", "pdf"),
        # расширение врёт: содержимое важнее
        ("fake.jpg", b"%PDF-1.7\n%test\n", "pdf"),
        # расширение — запасной вариант: пустой файл с .png
        ("empty.png", b"", "png"),
    ],
)
def test_detect_format(tmp_path, name, payload, fmt):
    assert registry.detect_format(make(tmp_path, name, payload)) == fmt


def test_unsupported_txt_raises(tmp_path):
    p = make(tmp_path, "notes.txt", b"just text, no signature\n")
    with pytest.raises(registry.UnsupportedFormat) as exc:
        registry.detect_format(p)
    assert "notes.txt" in str(exc.value)
    with pytest.raises(registry.UnsupportedFormat):
        registry.get_handler(p)


def test_missing_file_raises_unsupported(tmp_path):
    with pytest.raises(registry.UnsupportedFormat):
        registry.detect_format(str(tmp_path / "nope.jpg"))


def test_read_unsupported_returns_error_result_no_raise(tmp_path):
    p = make(tmp_path, "notes.txt", b"plain text")
    result = registry.read(p)
    contract.validate_result(result)
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert result["warnings"][0].startswith(contract.ERROR_UNSUPPORTED_FORMAT)


def test_get_handler_types(tmp_path):
    for name, payload, cls in [
        ("a.jpg", b"\xff\xd8\xff" + b"\x00" * 8, "JpegHandler"),
        ("a.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 8, "PngHandler"),
        ("a.pdf", b"%PDF-1.5\n", "PdfHandler"),
    ]:
        assert type(registry.get_handler(make(tmp_path, name, payload))).__name__ == cls


def test_describe_shape():
    d = registry.describe()
    assert set(d["formats"]) == {"jpeg", "png", "pdf", "docx"}
    assert len(d["formats"]["pdf"]["fields"]) == 9
    assert len(d["formats"]["jpeg"]["fields"]) == 11
    assert d["formats"]["jpeg"]["handler"] == "JpegHandler"


def test_read_real_testdata_is_valid():
    """Реальный JPEG: ответ валиден, значения прочитаны, заглушечных меток нет."""
    path = os.path.join(TESTDATA, "01_jpg_full.jpg")
    if not have_testdata():
        pytest.skip("testdata not available")
    result = registry.read(path)
    contract.validate_result(result)
    assert result["file"]["format"] == "jpeg"
    assert result["file"]["size_bytes"] == os.path.getsize(path)
    assert not any(w.startswith(contract.WARN_STUB_PREFIX) for w in result["warnings"])
    assert result["fields"][0]["status"] == contract.FOUND


def test_clean_writes_result_and_keeps_original(tmp_path):
    """Дни 2-3: clean() пишет очищенный файл в out_path, оригинал не меняется."""
    path = os.path.join(TESTDATA, "01_jpg_full.jpg")
    if not have_testdata():
        pytest.skip("testdata not available")
    before = open(path, "rb").read()
    out = tmp_path / "cleaned.jpg"
    result = registry.clean(path, out_path=out)
    contract.validate_result(result)
    assert open(path, "rb").read() == before
    assert out.exists(), "Дни 2-3: очищенный файл должен быть записан в out_path"
    assert out.read_bytes() != before
    assert any(f["status"] == contract.REMOVED for f in result["fields"])
    assert "file_not_written_day1" not in result["warnings"]


class BoomHandler(BaseHandler):
    format = "jpeg"
    extensions = (".boom",)

    def _extract(self, path):
        raise ValueError("cannot parse EXIF: bad offset")


def test_base_turns_exception_into_error_statuses(tmp_path):
    p = make(tmp_path, "a.boom", b"\xff\xd8\xff" + b"\x00" * 8)
    result = BoomHandler().read(p)
    contract.validate_result(result)
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert "cannot parse EXIF" in result["warnings"][0]
    assert "ValueError" in result["warnings"][0]


def test_register_rejects_bad_handlers():
    with pytest.raises(TypeError):
        registry.register(object)  # type: ignore[arg-type]

    class Bad(BaseHandler):
        format = "gif"

    with pytest.raises(contract.ContractError):
        registry.register(Bad)


def test_real_pdf_reader_reports_embedded_warning():
    path = os.path.join(TESTDATA, "07_pdf_embedded.pdf")
    if not have_testdata():
        pytest.skip("testdata not available")
    result = registry.read(path)
    contract.validate_result(result)
    # реальный ридер открыл файл и обязан сообщить о вложении (День 1: не чистим)
    assert contract.WARN_PDF_EMBEDDED in result["warnings"]
    detail = [w for w in result["warnings"] if w.startswith("pdf_attachments:")]
    assert detail and "secret_note.txt" in detail[0] and "208 bytes" in detail[0]
