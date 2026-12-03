"""Реальные файлы набора: что сервис ОБЯЗАН показать по факту, а не по заглушке.

Эталон значений — фактический вывод exiftool (-a -G1 -s -j) через subprocess.
Тесты написаны против контракта (app/contract.py, CONTRACT.md) и expected.json,
а не против текущей реализации: на волне 1 (заглушки) часть из них КРАСНАЯ,
и это ожидаемо — они фиксируют приёмку, а не текущее состояние.

Набор берётся из KIBER_TESTDATA либо <проект>/var/fixtures (только читается).
"""
from __future__ import annotations

import os
import shutil

import pytest

from app import contract, read, clean

from realdata_support import (
    DATA_DIR,
    FILES,
    ISO_DATETIME,
    by_key,
    check_contract,
    coord_pairs,
    data_path,
    date_digits,
    exif_gps_pairs,
    exiftool_tags,
    found_values,
    have_testdata,
    has_point,
    is_found,
    norm,
    skip_reason,
    status,
    tag,
    value,
    warn_count,
)

pytestmark = pytest.mark.skipif(
    not have_testdata(),
    reason=skip_reason(),
)


# --- 01: полный JPEG ----------------------------------------------------------


def test_01_full_jpeg_matches_exiftool():
    """01_jpg_full: author/software/gps/serial/date_taken/make/model — как в файле."""
    path = data_path("01_jpg_full.jpg")
    tags = exiftool_tags(path)
    result = read(path)
    check_contract(result, path)

    for key in ("author", "software", "gps", "serial", "date_taken", "device_make", "device_model"):
        assert is_found(result, key), f"{key}: должен быть found (в файле тег есть)"

    # author: EXIF Artist либо XMP dc:creator — оба в файле заполнены
    author = norm(value(result, "author"))
    candidates = [norm(tag(tags, "IFD0:Artist")), norm(tag(tags, "XMP-dc:Creator"))]
    assert author in candidates, (
        f"author={author!r}, в файле Artist={candidates[0]!r} / XMP Creator={candidates[1]!r}"
    )

    software = norm(value(result, "software"))
    candidates = [norm(tag(tags, "IFD0:Software")), norm(tag(tags, "XMP-xmp:CreatorTool"))]
    assert software in candidates, (
        f"software={software!r}, в файле Software={candidates[0]!r} / CreatorTool={candidates[1]!r}"
    )

    assert norm(value(result, "serial")) == norm(tag(tags, "ExifIFD:SerialNumber")), (
        f"serial={value(result, 'serial')!r}, exiftool SerialNumber={tag(tags, 'ExifIFD:SerialNumber')!r}"
    )
    assert norm(value(result, "device_make")) == norm(tag(tags, "IFD0:Make"))
    assert norm(value(result, "device_model")) == norm(tag(tags, "IFD0:Model"))

    exif_taken = date_digits(tag(tags, "ExifIFD:DateTimeOriginal"))
    assert exif_taken, "в файле нет ExifIFD:DateTimeOriginal — набор повреждён"
    assert date_digits(value(result, "date_taken")) == exif_taken, (
        f"date_taken={value(result, 'date_taken')!r} != exiftool {tag(tags, 'ExifIFD:DateTimeOriginal')!r}"
    )

    expected_gps = exif_gps_pairs(tags)
    assert expected_gps, "в файле нет GPS в EXIF — набор повреждён"
    lat, lon = expected_gps[0]
    assert has_point(coord_pairs(value(result, "gps")), lat, lon), (
        f"gps={value(result, 'gps')!r} не содержит {lat:.6f}/{lon:.6f} из EXIF"
    )


# --- 03/05: PNG и PDF с метаданными ------------------------------------------


def test_03_png_text_matches_exiftool():
    """03_png_text: текстовые чанки PNG читаются и совпадают с exiftool."""
    path = data_path("03_png_text.png")
    tags = exiftool_tags(path)
    result = read(path)
    check_contract(result, path)

    assert result["file"]["format"] == contract.FORMAT_PNG
    assert norm(value(result, "author")) == norm(tag(tags, "PNG:Author")), (
        f"author={value(result, 'author')!r}, exiftool PNG:Author={tag(tags, 'PNG:Author')!r}"
    )
    assert norm(value(result, "software")) == norm(tag(tags, "PNG:Software"))
    assert norm(value(result, "copyright")) == norm(tag(tags, "PNG:Copyright"))
    assert norm(value(result, "description")) == norm(tag(tags, "PNG:Description"))
    assert is_found(result, "date_modified"), "PNG CreationTime (tIME) должен попасть в date_modified"


# --- 02 / 04 / 06: чистые контроли -------------------------------------------

@pytest.mark.parametrize(
    "name",
    ["02_jpg_clean.jpg", "04_png_clean.png", "06_pdf_clean.pdf"],
)
def test_clean_controls_have_no_fields(name):
    """Чистые файлы: ни одного found, и ни одной ошибки (это не битый вход)."""
    path = data_path(name)
    tags = exiftool_tags(path)
    # эталон: exiftool тоже не видит целевых тегов
    assert not [k for k in tags if k.split(":")[-1] in {
        "Artist", "Creator", "Rights", "Description", "Software", "Make", "Model",
        "SerialNumber", "DateTimeOriginal", "CreateDate", "ModifyDate", "Author",
        "Title", "Subject", "Keywords", "Producer", "CreationTime",
    }], f"набор противоречит ожиданию: в {name} есть целевые теги {sorted(tags)}"

    result = read(path)
    check_contract(result, path)

    not_found = [f["key"] for f in result["fields"] if f["status"] != contract.NOT_FOUND]
    assert not_found == [], f"{name}: ожидались только not_found, получено {not_found}"


# --- 08a / 08b: пустой и пробельный Artist -----------------------------------


@pytest.mark.parametrize("name", ["08a_jpg_empty_artist.jpg", "08b_jpg_space_artist.jpg"])
def test_blank_artist_is_not_found(name):
    """Тег Artist есть, значение пустое/пробельное → not_found, а не found."""
    path = data_path(name)
    tags = exiftool_tags(path)

    # ловушка подтверждена фактическим выводом: тег присутствует, значение пустое
    assert "IFD0:Artist" in tags, f"{name}: ожидался присутствующий тег Artist"
    assert norm(tag(tags, "IFD0:Artist")) == "", (
        f"{name}: набор изменился — Artist={tag(tags, 'IFD0:Artist')!r}"
    )

    result = read(path)
    check_contract(result, path)  # found с пробельным value здесь тоже упадёт

    assert status(result, "author") == contract.NOT_FOUND, (
        f"{name}: пустой/пробельный Artist не должен считаться found, "
        f"получено {status(result, 'author')}={value(result, 'author')!r}"
    )
    blank_found = [k for k in found_values(result) if norm(k) == ""]
    assert blank_found == []


# --- 09: GPS в EXIF и в XMP --------------------------------------------------


def test_09_gps_from_exif_and_xmp_both_visible():
    """09: координаты в двух источниках и они РАЗНЫЕ — обе пары должны быть видны."""
    path = data_path("09_jpg_gps_two_places.jpg")
    tags = exiftool_tags(path)
    result = read(path)
    check_contract(result, path)

    exif_pairs = exif_gps_pairs(tags)
    xmp_lat = tag(tags, "XMP-exif:GPSLatitude")
    xmp_lon = tag(tags, "XMP-exif:GPSLongitude")
    assert exif_pairs and xmp_lat and xmp_lon, "набор повреждён: нет одной из пар GPS"
    xmp_pairs = coord_pairs(f"{xmp_lat}, {xmp_lon}")
    assert xmp_pairs, f"не разобрать XMP GPS {xmp_lat!r}/{xmp_lon!r}"

    (exif_lat, exif_lon) = exif_pairs[0]
    (xmp_lat_d, xmp_lon_d) = xmp_pairs[0]
    assert (round(exif_lat, 3), round(exif_lon, 3)) != (round(xmp_lat_d, 3), round(xmp_lon_d, 3)), (
        "набор должен содержать РАЗНЫЕ координаты в EXIF и XMP"
    )

    assert is_found(result, "gps"), "gps: должен быть found"
    pairs = coord_pairs(value(result, "gps"))
    assert has_point(pairs, exif_lat, exif_lon), (
        f"gps={value(result, 'gps')!r} потерял координаты EXIF {exif_lat:.6f}/{exif_lon:.6f}"
    )
    assert has_point(pairs, xmp_lat_d, xmp_lon_d), (
        f"gps={value(result, 'gps')!r} потерял координаты XMP {xmp_lat_d:.6f}/{xmp_lon_d:.6f} — "
        "конфликт источников не виден"
    )


# --- 10: только XMP ----------------------------------------------------------


def test_10_xmp_only_values_found():
    """10: EXIF-блока нет вообще, значения берутся из XMP."""
    path = data_path("10_jpg_xmp_only.jpg")
    tags = exiftool_tags(path)
    assert not [k for k in tags if k.startswith(("IFD0:", "ExifIFD:", "GPS:"))], (
        "набор изменился: в 10_jpg_xmp_only появился EXIF"
    )

    result = read(path)
    check_contract(result, path)

    assert norm(value(result, "author")) == norm(tag(tags, "XMP-dc:Creator"))
    assert norm(value(result, "software")) == norm(tag(tags, "XMP-xmp:CreatorTool"))
    assert norm(value(result, "copyright")) == norm(tag(tags, "XMP-dc:Rights"))
    assert norm(value(result, "description")) == norm(tag(tags, "XMP-dc:Description"))

    xmp_pairs = coord_pairs(f"{tag(tags, 'XMP-exif:GPSLatitude')}, {tag(tags, 'XMP-exif:GPSLongitude')}")
    lat, lon = xmp_pairs[0]
    assert has_point(coord_pairs(value(result, "gps")), lat, lon, tol=0.01), (
        f"gps={value(result, 'gps')!r} не содержит XMP-координат {lat:.6f}/{lon:.6f}"
    )


# --- 05: PDF /Info + XMP -----------------------------------------------------


def test_05_pdf_info_and_xmp_read_iso_dates():
    """/Info и XMP прочитаны; даты — в ISO; keywords не теряются."""
    path = data_path("05_pdf_full.pdf")
    tags = exiftool_tags(path)
    result = read(path)
    check_contract(result, path)
    assert result["file"]["format"] == contract.FORMAT_PDF

    # оба источника в файле реально есть
    assert tag(tags, "PDF:Producer"), "набор: /Info пуст"
    assert tag(tags, "XMP-xmp:CreatorTool"), "набор: XMP-пакет пуст"

    assert norm(value(result, "author")) == norm(tag(tags, "PDF:Author"))
    assert norm(value(result, "creator")) == norm(tag(tags, "PDF:Creator"))
    assert norm(value(result, "producer")) == norm(tag(tags, "PDF:Producer")), (
        "producer есть только в /Info — значит /Info не прочитан целиком"
    )
    assert norm(value(result, "title")) == norm(tag(tags, "PDF:Title"))
    assert norm(value(result, "subject")) == norm(tag(tags, "PDF:Subject"))
    assert norm(value(result, "xmp_creator_tool")) == norm(tag(tags, "XMP-xmp:CreatorTool")), (
        "xmp_creator_tool есть только в XMP — значит XMP не прочитан"
    )

    keywords = norm(value(result, "keywords"))
    for word in ("договор", "тест", "конфиденциально"):
        assert word in keywords, f"keywords={keywords!r} потеряли {word!r}"

    for key, pdf_tag in (("created", "PDF:CreateDate"), ("modified", "PDF:ModifyDate")):
        raw = value(result, key)
        assert is_found(result, key), f"{key}: должен быть found"
        assert ISO_DATETIME.match(raw or ""), f"{key}={raw!r} — не ISO-8601"
        assert date_digits(raw) == date_digits(tag(tags, pdf_tag)), (
            f"{key}={raw!r} не соответствует {pdf_tag}={tag(tags, pdf_tag)!r}"
        )


# --- 07: вложение ------------------------------------------------------------


def test_07_pdf_embedded_warning_exactly_once():
    """Вложение найдено ровно один раз: одно предупреждение, поля читаются."""
    path = data_path("07_pdf_embedded.pdf")

    pikepdf = pytest.importorskip("pikepdf")
    with pikepdf.open(path) as pdf:
        names = list(pdf.attachments.keys())
        blobs = {n: bytes(pdf.attachments[n].get_file().read_bytes()) for n in names}
    assert names == ["secret_note.txt"], f"набор изменился: вложения {names}"
    assert len(blobs["secret_note.txt"]) == 208

    tags = exiftool_tags(path)
    result = read(path)
    check_contract(result, path)

    assert warn_count(result, contract.WARN_PDF_EMBEDDED) == 1, (
        f"ожидалось ровно одно предупреждение {contract.WARN_PDF_EMBEDDED!r}, "
        f"warnings={result['warnings']!r}"
    )
    assert norm(value(result, "author")) == norm(tag(tags, "PDF:Author"))
    assert norm(value(result, "producer")) == norm(tag(tags, "PDF:Producer"))


# --- 14 / 15 / 16: битые файлы -----------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["14_empty.jpg", "15_truncated.jpg", "16_corrupt.jpg"],
)
def test_broken_files_all_error_without_exception(name):
    """Битый файл: исключения нет, все поля error, причина — в warnings."""
    path = data_path(name)

    result = read(path)  # исключение здесь = провал теста
    check_contract(result, path)

    assert {f["status"] for f in result["fields"]} == {contract.ERROR}, (
        f"{name}: ожидались все поля error, получено "
        f"{sorted({f['status'] for f in result['fields']})}"
    )
    assert all(f["value"] is None for f in result["fields"])
    assert result["warnings"], f"{name}: причина не попала в warnings"
    assert result["warnings"][0].split(":")[0] in {
        contract.ERROR_PARSE_FAILED,
        contract.ERROR_UNREADABLE_FILE,
        contract.ERROR_UNSUPPORTED_FORMAT,
    }, f"{name}: warnings без стабильного кода: {result['warnings'][0]!r}"

    # clean() тоже не должен падать и не должен молча отдавать «успех» на битье
    cleaned = clean(path)
    check_contract(cleaned, path)
    if {f["status"] for f in cleaned["fields"]} != {contract.ERROR}:
        assert cleaned["warnings"], (
            f"{name}: clean() вернул не-error без предупреждения — «успешно очищенный» битый файл"
        )


def test_exiftool_return_code_is_not_a_validity_signal():
    """Ловушка: на 14/16 exiftool молчит кодом возврата, судить надо по тегам."""
    empty_tags = exiftool_tags(data_path("14_empty.jpg"))
    assert "ExifTool:Error" in empty_tags, "ожидалось поле Error на пустом файле"
    assert not [k for k in empty_tags if k.split(":")[-1] in {"Artist", "Creator", "Author"}]

    corrupt_tags = exiftool_tags(data_path("16_corrupt.jpg"))
    assert "ExifTool:Warning" in corrupt_tags
    target = [
        k for k in corrupt_tags
        if k.split(":")[-1] in {"Artist", "Creator", "Author", "Title", "Software"}
    ]
    assert target == [], f"на битом 16 появились целевые теги: {target}"


# --- неподдерживаемый формат и PDF под .jpg ---------------------------------


def test_unsupported_file_returns_error_result(tmp_path):
    fake = tmp_path / "note.txt"
    fake.write_text("это не изображение и не pdf\n", encoding="utf-8")

    result = read(str(fake))  # без исключения
    check_contract(result, str(fake))
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert any(w.startswith(contract.ERROR_UNSUPPORTED_FORMAT) for w in result["warnings"]), (
        f"warnings={result['warnings']!r}"
    )


def test_pdf_named_as_jpg_is_detected_as_pdf(tmp_path):
    """Формат — по сигнатуре: PDF с расширением .jpg читается как pdf."""
    fake = tmp_path / "fake.jpg"
    shutil.copyfile(data_path("05_pdf_full.pdf"), fake)
    assert fake.read_bytes()[:5] == b"%PDF-"

    result = read(str(fake))
    check_contract(result, str(fake))
    assert result["file"]["format"] == contract.FORMAT_PDF, (
        f"PDF под именем .jpg распознан как {result['file']['format']!r}"
    )
    assert [f["key"] for f in result["fields"]] == [k for k, _ in contract.PDF_FIELDS]
    assert by_key(result)["title"]["key"] == "title"


# --- сводка по всем 16 файлам: нет исключений -------------------------------


def test_all_files_read_without_exception():
    for name in FILES:
        path = data_path(name)
        result = read(path)
        check_contract(result, path)
        assert os.path.getsize(path) == os.stat(path).st_size
