"""Общие помощники для тестов на реальном наборе файлов.

Каталог набора: переменная окружения KIBER_TESTDATA, иначе <проект>/var/fixtures
(генерируется scripts/make_fixtures.py из acceptance/expected.json).
Если файлов нет — набор создаётся на месте одним запуском генератора.

Эталон значений берётся из фактического вывода exiftool (-a -G1 -s -j),
а не из ожиданий «на память»: если набор и exiftool расходятся — это видно.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

from app import contract

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERATOR = os.path.join(PROJECT_ROOT, "scripts", "make_fixtures.py")

#: Набор: KIBER_TESTDATA или var/fixtures внутри проекта (воспроизводимо).
DATA_DIR = os.path.abspath(
    os.environ.get("KIBER_TESTDATA") or os.path.join(PROJECT_ROOT, "var", "fixtures")
)
EXPECTED_JSON = os.environ.get("KIBER_EXPECTED") or os.path.join(
    PROJECT_ROOT, "acceptance", "expected.json"
)
EXIFTOOL = "/opt/homebrew/bin/exiftool"

#: Все 16 файлов набора.
FILES = (
    "01_jpg_full.jpg",
    "02_jpg_clean.jpg",
    "03_png_text.png",
    "04_png_clean.png",
    "05_pdf_full.pdf",
    "06_pdf_clean.pdf",
    "07_pdf_embedded.pdf",
    "08a_jpg_empty_artist.jpg",
    "08b_jpg_space_artist.jpg",
    "09_jpg_gps_two_places.jpg",
    "10_jpg_xmp_only.jpg",
    "11_jpg_20mb_exact.jpg",
    "12_jpg_20mb_plus.jpg",
    "14_empty.jpg",
    "15_truncated.jpg",
    "16_corrupt.jpg",
)

PNG_SIG = b"\x89PNG\r\n\x1a\n"
JPEG_SIG = b"\xff\xd8\xff"


def data_path(name: str) -> str:
    return os.path.join(DATA_DIR, name)


def missing_files() -> list[str]:
    return [n for n in FILES if not os.path.exists(data_path(n))]


_generation_tried = False
_generation_error = ""


def generate_testdata() -> bool:
    """Запустить генератор набора в DATA_DIR. True — набор на месте."""
    global _generation_error
    if not os.path.exists(GENERATOR):
        _generation_error = f"нет генератора {GENERATOR}"
        return False
    env = dict(os.environ, KIBER_FIXTURES=DATA_DIR)
    try:
        proc = subprocess.run(
            [sys.executable, GENERATOR],
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _generation_error = f"генератор не запустился: {exc}"
        return False
    if proc.returncode != 0:
        _generation_error = (proc.stderr or proc.stdout).strip()[-400:]
        return False
    return not missing_files()


def have_testdata() -> bool:
    """Набор на месте; если нет — одна попытка сгенерировать его."""
    global _generation_tried
    if not missing_files():
        return True
    if _generation_tried:
        return False
    _generation_tried = True
    return generate_testdata()


def skip_reason() -> str:
    hint = f"запустите: python {os.path.relpath(GENERATOR, PROJECT_ROOT)}"
    if _generation_error:
        hint += f" (генератор: {_generation_error})"
    return (
        f"нет набора файлов в {DATA_DIR} — {hint} "
        "или укажите каталог через KIBER_TESTDATA"
    )


# --- exiftool ----------------------------------------------------------------


def exiftool_path() -> str | None:
    if os.path.exists(EXIFTOOL):
        return EXIFTOOL
    return shutil.which("exiftool")


def exiftool_tags(path: str) -> dict:
    """Фактический вывод exiftool как {'Группа:Тег': значение}.

    Наличие тега определяется ТОЛЬКО по ключу словаря. Код возврата exiftool
    для пустого/битого файла недостоверен (14_empty.jpg: rc=0 и поле
    ExifTool:Error; 16_corrupt.jpg: rc=0 и Warning), поэтому rc здесь
    возвращается отдельно и в проверках не используется как признак успеха.
    """
    exe = exiftool_path()
    if exe is None:
        raise RuntimeError("exiftool не найден: тесты на реальных файлах невозможны")
    proc = subprocess.run(
        [exe, "-a", "-G1", "-s", "-j", os.fspath(path)],
        capture_output=True,
        text=True,
        timeout=180,
    )
    tags: dict = {}
    if proc.stdout.strip():
        try:
            docs = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:  # набор повреждён — лучше упасть явно
            raise AssertionError(f"exiftool вернул не-JSON: {exc}: {proc.stdout[:300]!r}")
        if docs:
            tags = {k: v for k, v in docs[0].items() if k != "SourceFile"}
    return tags


def tag(tags: dict, name: str):
    """Значение тега по имени 'Группа:Тег' или None, если тега нет."""
    return tags.get(name)


# --- нормализация -------------------------------------------------------------


def norm(value) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    return re.sub(r"\s+", " ", text).strip()


def date_digits(value) -> str:
    """YYYYMMDDHHMMSS из любой записи даты (ISO, EXIF, PDF D:...)."""
    return "".join(re.findall(r"\d+", str(value or "")))[:14]


ISO_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$"
)

_DMS = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:°|deg)\s*(\d+(?:\.\d+)?)\s*['’′]\s*"
    r"(\d+(?:\.\d+)?)\s*[\"”″]?\s*([NSEWnsew])?"
)


def coord_values(text) -> list[float]:
    """Плоский список градусов из строки (DMS или десятичные), без разбиения на пары."""
    values: list[float] = []
    for m in _DMS.finditer(str(text or "")):
        value = float(m.group(1)) + float(m.group(2)) / 60 + float(m.group(3)) / 3600
        ref = (m.group(4) or "").upper()
        values.append(-value if ref in ("S", "W") else value)
    if not values:
        values = [float(x) for x in re.findall(r"-?\d{1,3}\.\d+", str(text or ""))]
    return values


def coord_pairs(text) -> list[tuple[float, float]]:
    """Все пары (широта, долгота) из строки — DMS или десятичные градусы."""
    raw = coord_values(text)
    return [(raw[i], raw[i + 1]) for i in range(0, len(raw) - 1, 2)]


def has_point(pairs, lat: float, lon: float, tol: float = 0.01) -> bool:
    return any(abs(a - lat) <= tol and abs(b - lon) <= tol for a, b in pairs)


def exif_gps_pairs(tags: dict) -> list[tuple[float, float]]:
    """GPS из EXIF-блока по фактическому выводу exiftool."""
    if tag(tags, "Composite:GPSPosition"):
        return coord_pairs(tag(tags, "Composite:GPSPosition"))
    lat, lon = tag(tags, "GPS:GPSLatitude"), tag(tags, "GPS:GPSLongitude")
    if not lat or not lon:
        return []
    lat_ref = norm(tag(tags, "GPS:GPSLatitudeRef"))
    lon_ref = norm(tag(tags, "GPS:GPSLongitudeRef"))
    return coord_pairs(f"{lat} {lat_ref[:1]}, {lon} {lon_ref[:1]}")


# --- ответ сервиса ------------------------------------------------------------


def fields(result: dict) -> list[dict]:
    return result["fields"]


def by_key(result: dict) -> dict[str, dict]:
    return {f["key"]: f for f in result["fields"]}


def status(result: dict, key: str) -> str:
    return by_key(result)[key]["status"]


def value(result: dict, key: str):
    return by_key(result)[key]["value"]


def found_values(result: dict) -> list[str]:
    return [f["value"] for f in result["fields"] if f["status"] == contract.FOUND]


def is_found(result: dict, key: str) -> bool:
    return status(result, key) == contract.FOUND


def has_value_containing(result: dict, needle: str) -> bool:
    needle_n = norm(needle)
    return any(needle_n and needle_n in norm(v) for v in found_values(result))


def warn_count(result: dict, warning: str) -> int:
    return sum(1 for w in result["warnings"] if w == warning or w.startswith(warning))


def check_contract(result: dict, path: str) -> None:
    """Пункт 1: ответ соответствует контракту и фактическому файлу."""
    contract.validate_result(result)  # ContractError при любом нарушении

    assert result["file"]["name"] == os.path.basename(path)
    assert result["file"]["size_bytes"] == os.path.getsize(path), (
        "size_bytes должен быть размером исходного файла"
    )

    spec = contract.fields_for(result["file"]["format"])
    expected_keys = [k for k, _ in spec]
    assert [f["key"] for f in result["fields"]] == expected_keys, "поля не в фиксированном порядке"
    assert len(result["fields"]) == len(spec), "не все поля формата присутствуют"

    for item in result["fields"]:
        assert item["status"] in contract.STATUSES
        if item["status"] == contract.FOUND:
            assert isinstance(item["value"], str) and item["value"].strip(), (
                f"{item['key']}: found с пустым/пробельным значением"
            )
        else:
            assert item["value"] is None, f"{item['key']}: value только при found"


def sniff_format(path: str) -> str:
    """Фактический формат по сигнатуре (независимо от app.registry)."""
    with open(path, "rb") as fh:
        head = fh.read(1024)
    if head.startswith(JPEG_SIG):
        return contract.FORMAT_JPEG
    if head.startswith(PNG_SIG):
        return contract.FORMAT_PNG
    if b"%PDF-" in head:
        return contract.FORMAT_PDF
    ext = os.path.splitext(path)[1].lower()
    return {
        ".jpg": contract.FORMAT_JPEG,
        ".jpeg": contract.FORMAT_JPEG,
        ".jpe": contract.FORMAT_JPEG,
        ".jfif": contract.FORMAT_JPEG,
        ".png": contract.FORMAT_PNG,
        ".pdf": contract.FORMAT_PDF,
    }.get(ext, contract.FORMAT_JPEG)


def load_expected() -> dict:
    with open(EXPECTED_JSON, encoding="utf-8") as fh:
        return json.load(fh)
