"""Приёмка: контракт на всех 16 файлах, неизменность набора и отчёт по expected.json.

Здесь три вещи, которые не зависят от конкретной реализации ридеров:
1) форма ответа на каждом реальном файле (все поля, фиксированный порядок,
   допустимые статусы, value только при found, формат по сигнатуре);
2) read()+clean() не меняют ни одного байта исходного набора (sha256);
3) сверка с expected.json — как ОТЧЁТ с печатью расхождений, без падения.
"""
from __future__ import annotations

import hashlib
import os

import pytest

from app import contract, read, clean

from realdata_support import (
    DATA_DIR,
    FILES,
    check_contract,
    coord_values,
    data_path,
    date_digits,
    exiftool_tags,
    have_testdata,
    load_expected,
    norm,
    skip_reason,
    sniff_format,
    tag,
)

pytestmark = pytest.mark.skipif(
    not have_testdata(),
    reason=skip_reason(),
)


# --- 1. контракт на каждом файле ---------------------------------------------


@pytest.mark.parametrize("name", FILES)
def test_contract_on_each_real_file(name):
    path = data_path(name)
    result = read(path)

    check_contract(result, path)

    expected_format = sniff_format(path)
    assert result["file"]["format"] == expected_format, (
        f"{name}: формат {result['file']['format']!r}, по сигнатуре {expected_format!r}"
    )
    assert [f["key"] for f in result["fields"]] == [k for k, _ in contract.fields_for(expected_format)]
    assert all(isinstance(w, str) and w for w in result["warnings"])


# --- 11. набор не меняется ----------------------------------------------------


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_read_and_clean_do_not_modify_testdata(tmp_path):
    """Пункт 11: модули только читают — sha256 всех 16 файлов до и после."""
    before = {name: sha256(data_path(name)) for name in FILES}

    out_dir = tmp_path / "cleaned"
    out_dir.mkdir()
    for name in FILES:
        path = data_path(name)
        read(path)  # не должен падать и не должен писать
        clean(path, out_path=out_dir / f"{name}.out")

    after = {name: sha256(data_path(name)) for name in FILES}
    changed = [name for name in FILES if before[name] != after[name]]
    assert changed == [], f"изменены исходные файлы набора: {changed}"

    # clean() не должен писать рядом с оригиналом
    stray = [n for n in os.listdir(DATA_DIR) if n.startswith(tuple(f"{f}." for f in FILES))]
    assert stray == [], f"clean() создал файлы в каталоге набора: {stray}"


# --- 12. отчёт по expected.json ----------------------------------------------

#: Ожидания набора пишутся «человеческими» именами групп, exiftool — своими.
_EXIF_EXIF_IFD = {"SerialNumber", "LensModel", "DateTimeOriginal", "CreateDate"}
_PDF_RENAME = {"CreationDate": "CreateDate", "ModDate": "ModifyDate"}
_BROKEN = {"14_empty.jpg", "15_truncated.jpg", "16_corrupt.jpg"}
_PLACEHOLDER_FILES = {"08a_jpg_empty_artist.jpg", "08b_jpg_space_artist.jpg"}
_DATE_KEYS = {"date_taken", "date_modified", "created", "modified"}

#: Ожидаемый тег -> ключ целевого поля контракта (None = вне контракта).
_FIELD_OF_TAG: dict[str, dict[str, str]] = {
    "jpeg": {
        "EXIF:Artist": "author", "XMP-dc:Creator": "author",
        "EXIF:Software": "software", "XMP-xmp:CreatorTool": "software",
        "EXIF:GPSLatitude": "gps", "EXIF:GPSLongitude": "gps",
        "XMP-exif:GPSLatitude": "gps", "XMP-exif:GPSLongitude": "gps",
        "EXIF:DateTimeOriginal": "date_taken",
        "EXIF:ModifyDate": "date_modified",
        "EXIF:Make": "device_make", "EXIF:Model": "device_model",
        "EXIF:SerialNumber": "serial",
        "EXIF:Copyright": "copyright", "XMP-dc:Rights": "copyright",
        "EXIF:ImageDescription": "description", "XMP-dc:Description": "description",
    },
    "png": {
        "PNG:Author": "author", "PNG:Software": "software",
        "PNG:Copyright": "copyright", "PNG:Description": "description",
        "PNG:CreationTime": "date_modified",
    },
    "pdf": {
        "PDF:Title": "title", "XMP-dc:Title": "title",
        "PDF:Author": "author", "XMP-dc:Creator": "author",
        "PDF:Creator": "creator",
        "PDF:Producer": "producer",
        "PDF:CreationDate": "created", "XMP-xmp:CreateDate": "created",
        "PDF:ModDate": "modified", "XMP-xmp:ModifyDate": "modified",
        "PDF:Subject": "subject", "XMP-dc:Description": "subject",
        "PDF:Keywords": "keywords", "XMP-pdf:Keywords": "keywords",
        "XMP-xmp:CreatorTool": "xmp_creator_tool",
    },
}


def format_of(name: str) -> str:
    if name.lower().endswith(".pdf"):
        return "pdf"
    if name.lower().endswith(".png"):
        return "png"
    return "jpeg"


def field_of_tag(name: str, expected_tag: str) -> str | None:
    return _FIELD_OF_TAG[format_of(name)].get(expected_tag)


def resolve_expected_tag(expected_tag: str) -> str | None:
    if ":" not in expected_tag:
        return None
    group, name = expected_tag.split(":", 1)
    if group == "EXIF":
        if name.startswith("GPS"):
            return f"GPS:{name}"
        return f"{'ExifIFD' if name in _EXIF_EXIF_IFD else 'IFD0'}:{name}"
    if group == "PDF":
        return f"PDF:{_PDF_RENAME.get(name, name)}"
    return expected_tag


def same_value(expected, actual, key: str) -> bool:
    """Сравнение «по смыслу»: даты по цифрам, GPS по координатам, ключевые слова по частям."""
    exp, act = norm(expected), norm(actual)
    if not act:
        return False
    if key in _DATE_KEYS:
        de, da = date_digits(expected), date_digits(actual)
        if len(de) >= 8 and len(da) >= 8:
            return de == da
    if key == "gps":
        exp_vals, act_vals = coord_values(expected), coord_values(actual)
        if exp_vals and act_vals:
            return any(
                abs(a - e) <= 0.001 for e in exp_vals for a in act_vals
            )
    if key == "keywords":
        parts = [p.strip() for p in exp.replace(";", ",").split(",") if p.strip()]
        return bool(parts) and all(p.lower() in act.lower() for p in parts)
    return exp == act or exp in act


def expected_report() -> tuple[list[str], list[str], int]:
    """(расхождения, замечания, число проверенных файлов)."""
    expected = load_expected()
    diffs: list[str] = []
    notes: list[str] = []
    checked = 0

    for name in FILES:
        spec = expected["files"].get(name)
        if spec is None:
            diffs.append(f"{name}: нет записи в expected.json")
            continue
        path = data_path(name)
        tags = exiftool_tags(path)
        result = read(path)
        result_fields = {f["key"]: f for f in result["fields"]}
        before = spec.get("before") or {}

        if name in _BROKEN:
            statuses = {f["status"] for f in result["fields"]}
            if statuses != {contract.ERROR}:
                diffs.append(f"{name}: ожидался отказ (все error), получено {sorted(statuses)}")
            checked += 1
            continue

        if not before:
            found = [f["key"] for f in result["fields"] if f["status"] == contract.FOUND]
            if found:
                diffs.append(f"{name}: ожидалось «ни одного целевого поля», сервис отдал {found}")
            checked += 1
            continue

        expected_by_key: dict[str, list[str]] = {}
        for expected_tag, expected_value in before.items():
            if expected_tag == "вложения":
                try:
                    import pikepdf

                    with pikepdf.open(path) as pdf:
                        names = list(pdf.attachments.keys())
                except Exception as exc:  # noqa: BLE001 — отчёт не падает
                    diffs.append(f"{name}: не открыть вложения: {exc}")
                    continue
                if expected_value not in names:
                    diffs.append(f"{name}: вложение {expected_value!r} не найдено, есть {names}")
                continue

            resolved = resolve_expected_tag(expected_tag)
            raw = tag(tags, resolved) if resolved else None
            if isinstance(raw, list):
                raw = ", ".join(str(x) for x in raw)
            key = field_of_tag(name, expected_tag)

            if name in _PLACEHOLDER_FILES and expected_tag == "EXIF:Artist":
                # в expected.json значение описано словами — сверяем пустоту тега
                if raw is None:
                    diffs.append(f"{name}: тег Artist в файле отсутствует (набор не тот)")
                elif norm(raw) != "":
                    diffs.append(f"{name}: ожидался пустой Artist, в файле {raw!r}")
                if result_fields["author"]["status"] == contract.FOUND:
                    diffs.append(
                        f"{name}: сервис считает пустой Artist найденным "
                        f"({result_fields['author']['value']!r})"
                    )
                continue

            if raw is None:
                diffs.append(f"{name}: {expected_tag} → {resolved} отсутствует в выводе exiftool")
                continue
            if key is None:
                notes.append(
                    f"{name}: {expected_tag}={raw!r} — вне контракта (нет целевого ключа), "
                    "в отчёт сервиса попасть не может"
                )
                continue

            if not same_value(expected_value, raw, key):
                diffs.append(
                    f"{name}: НАБОР↔exiftool {resolved}: expected {expected_value!r}, факт {raw!r}"
                )
            expected_by_key.setdefault(key, []).append(expected_value)

        # одно поле может собираться из двух источников (EXIF и XMP) с разными
        # значениями — достаточно совпадения с любым из ожидаемых набором
        for key, wanted in expected_by_key.items():
            field = result_fields[key]
            if field["status"] != contract.FOUND:
                diffs.append(f"{name}: СЕРВИС не отдал поле {key} (ожидалось одно из {wanted})")
            elif not any(same_value(w, field["value"], key) for w in wanted):
                diffs.append(
                    f"{name}: СЕРВИС {key}={field['value']!r}, ожидалось одно из {wanted}"
                )

        checked += 1

    return diffs, notes, checked


def test_expected_json_report():
    """Не падает на расхождениях: печатает их списком и пишет отчёт в var/reports/."""
    diffs, notes, checked = expected_report()

    lines = [f"=== Сверка с expected.json: проверено файлов {checked} из {len(FILES)} ==="]
    if diffs:
        lines.append(f"Расхождений: {len(diffs)}")
        lines.extend(f"  ! {line}" for line in diffs)
    else:
        lines.append("Расхождений нет")
    if notes:
        lines.append(f"Замечаний (вне контракта): {len(notes)}")
        lines.extend(f"  ~ {line}" for line in notes)
    report = "\n".join(lines)
    print("\n" + report)

    report_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "var", "reports", "expected_diff.txt",
    )
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(report + "\n")

    assert f"проверено файлов {checked}" in report
    assert checked == len(FILES), f"сверка покрыла {checked} файлов вместо {len(FILES)}"
