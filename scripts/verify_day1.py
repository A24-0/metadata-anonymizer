"""Приёмочный прогон волны 1: python scripts/verify_day1.py

Делает ровно то, что заявлено в задании, и печатает результат каждого шага.
Файлы фикстур только читаются; PDF-копия и .txt создаются в var/.
"""
from __future__ import annotations

import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app  # noqa: E402
from app import contract, registry  # noqa: E402

TESTDATA = os.path.abspath(
    os.environ.get("KIBER_TESTDATA") or os.path.join(ROOT, "var", "fixtures")
)
VAR = os.path.join(ROOT, "var")
os.makedirs(VAR, exist_ok=True)

if not os.path.isdir(TESTDATA) or len(os.listdir(TESTDATA)) < 16:
    import subprocess

    subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "make_fixtures.py"), "--out", TESTDATA],
        check=True,
    )


def head(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    failures = 0

    head("1. импорт пакета")
    print("app.__version__ =", app.__version__)
    print("app.read:", app.read.__module__ + "." + app.read.__name__)
    print("describe.formats:", sorted(app.describe()["formats"]))

    head("2. детект формата по сигнатуре (фикстуры)")
    checks = [
        ("01_jpg_full.jpg", "jpeg"),
        ("02_jpg_clean.jpg", "jpeg"),
        ("03_png_text.png", "png"),
        ("04_png_clean.png", "png"),
        ("05_pdf_full.pdf", "pdf"),
        ("07_pdf_embedded.pdf", "pdf"),
        ("16_corrupt.jpg", "jpeg"),
        ("14_empty.jpg", "jpeg"),
    ]
    for name, expected in checks:
        path = os.path.join(TESTDATA, name)
        if not os.path.exists(path):
            print(f"  SKIP {name}: нет файла")
            continue
        got = registry.detect_format(path)
        ok = got == expected
        failures += 0 if ok else 1
        print(f"  {'OK  ' if ok else 'FAIL'} {name:24s} -> {got} (ожидалось {expected})")

    head("3. обработчики и заглушечный ответ")
    for fmt, name in [("jpeg", "01_jpg_full.jpg"), ("png", "03_png_text.png"),
                      ("pdf", "05_pdf_full.pdf"), ("pdf", "07_pdf_embedded.pdf")]:
        path = os.path.join(TESTDATA, name)
        handler = registry.get_handler(path)
        result = registry.read(path)
        contract.validate_result(result)
        statuses = {f["status"] for f in result["fields"]}
        ok = (type(handler).__name__ == {"jpeg": "JpegHandler", "png": "PngHandler",
                                         "pdf": "PdfHandler"}[fmt]
              and result["file"]["format"] == fmt
              and len(result["fields"]) == (11 if fmt != "pdf" else 9)
              and result["file"]["size_bytes"] == os.path.getsize(path)
              and not any(w.startswith("stub:") for w in result["warnings"])
              and any(f["status"] == "found" for f in result["fields"]))
        failures += 0 if ok else 1
        print(f"  {'OK  ' if ok else 'FAIL'} {name:22s} handler={type(handler).__name__:12s} "
              f"format={result['file']['format']:4s} fields={len(result['fields'])} "
              f"statuses={sorted(statuses)}")
        print(f"       warnings={result['warnings']}")

    head("4. PDF, переименованный в .jpg")
    fake = os.path.join(VAR, "renamed_from_pdf.jpg")
    shutil.copyfile(os.path.join(TESTDATA, "05_pdf_full.pdf"), fake)
    got = registry.detect_format(fake)
    result = registry.read(fake)
    contract.validate_result(result)
    ok = got == "pdf" and result["file"]["format"] == "pdf" and len(result["fields"]) == 9
    failures += 0 if ok else 1
    print(f"  {'OK  ' if ok else 'FAIL'} {fake} -> {got}; file.format={result['file']['format']}; "
          f"fields={len(result['fields'])} ({[f['key'] for f in result['fields']][:3]}...)")

    head("5. .txt -> UnsupportedFormat")
    txt = os.path.join(VAR, "notes.txt")
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write("просто текст, сигнатуры нет\n")
    try:
        registry.detect_format(txt)
        print("  FAIL исключение не брошено")
        failures += 1
    except registry.UnsupportedFormat as exc:
        print(f"  OK   detect_format(txt) -> UnsupportedFormat: {exc}")
    err = registry.read(txt)
    contract.validate_result(err)
    ok = ({f["status"] for f in err["fields"]} == {"error"}
          and err["warnings"][0].startswith("unsupported_format"))
    failures += 0 if ok else 1
    print(f"  {'OK  ' if ok else 'FAIL'} registry.read(txt) без исключения: "
          f"statuses={ {f['status'] for f in err['fields']} }, warnings={err['warnings']}")

    head("6. validate_result на реальных ответах")
    for fmt, name in [("jpeg", "01_jpg_full.jpg"), ("png", "03_png_text.png"),
                      ("pdf", "05_pdf_full.pdf")]:
        result = registry.read(os.path.join(TESTDATA, name))
        try:
            contract.validate_result(result)
            print(f"  OK   {name}: validate_result прошёл")
        except contract.ContractError as exc:
            print(f"  FAIL {name}: {exc}")
            failures += 1

    head("7. validate_result на испорченных ответах")
    base = registry.read(os.path.join(TESTDATA, "01_jpg_full.jpg"))
    broken = {
        "пропущено поле": lambda r: r["fields"].pop(),
        "неизвестный статус": lambda r: r["fields"][0].update(status="ok"),
        "found без value": lambda r: r["fields"][1].update(status="found", value=None),
        "not_found с value": lambda r: r["fields"][0].update(status="not_found"),
    }
    for title, mutate in broken.items():
        candidate = json.loads(json.dumps(base))
        mutate(candidate)
        try:
            contract.validate_result(candidate)
            print(f"  FAIL {title}: ContractError не брошен")
            failures += 1
        except contract.ContractError as exc:
            print(f"  OK   {title}: ContractError({exc})")

    head("8. CLI")
    import subprocess
    for args in (["--strict"], ["--clean", "--pretty", "--strict"]):
        path = os.path.join(TESTDATA, "05_pdf_full.pdf")
        proc = subprocess.run([sys.executable, "-m", "app", path, *args],
                              cwd=ROOT, capture_output=True, text=True)
        ok = proc.returncode == 0 and '"format": "pdf"' in proc.stdout
        failures += 0 if ok else 1
        print(f"  {'OK  ' if ok else 'FAIL'} python -m app <pdf> {' '.join(args)} "
              f"-> rc={proc.returncode}, байт stdout={len(proc.stdout)}")
    proc = subprocess.run([sys.executable, "-m", "app", txt, "--strict"],
                          cwd=ROOT, capture_output=True, text=True)
    ok = proc.returncode == 2 and "unsupported_format" in proc.stdout
    failures += 0 if ok else 1
    print(f"  {'OK  ' if ok else 'FAIL'} python -m app <txt> --strict -> rc={proc.returncode}")

    print(f"\nИТОГО: {'все проверки пройдены' if failures == 0 else f'{failures} FAIL'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
