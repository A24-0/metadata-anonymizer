"""Пакетный режим: registry.batch() и CLI --batch/--out-dir/--report."""
from __future__ import annotations

import hashlib
import json
import os
import shutil

import pytest

from app import contract, registry
from app.__main__ import main

from realdata_support import data_path, have_testdata

pytestmark = pytest.mark.skipif(not have_testdata(), reason="нет набора файлов")

SUPPORTED = (
    "01_jpg_full.jpg",
    "03_png_text.png",
    "05_pdf_full.pdf",
)
BROKEN = "16_corrupt.jpg"
JUNK = ("table.xlsx", "notes.txt")


def sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


@pytest.fixture()
def mixed(tmp_path):
    root = tmp_path / "in"
    root.mkdir()
    for name in (*SUPPORTED, BROKEN):
        shutil.copyfile(data_path(name), root / name)
    (root / "table.xlsx").write_bytes(b"PK\x03\x04" + b"\x00" * 16)
    (root / "notes.txt").write_text("plain text", encoding="utf-8")
    return root


@pytest.fixture()
def clean_dir(tmp_path):
    root = tmp_path / "clean_in"
    root.mkdir()
    for name in SUPPORTED:
        shutil.copyfile(data_path(name), root / name)
    return root


def all_files(root) -> list[str]:
    out = []
    for current, _dirs, files in os.walk(str(root)):
        out.extend(os.path.join(current, name) for name in files)
    return sorted(out)


def summary_of(summary) -> dict[str, dict]:
    return {item["name"]: item for item in summary["items"]}


def test_batch_mixed_summary(mixed, tmp_path):
    paths = all_files(mixed)
    out_dir = tmp_path / "out"
    before = {p: sha256(p) for p in paths}

    summary = registry.batch(paths, out_dir)
    items = summary_of(summary)

    assert set(items) == {os.path.basename(p) for p in paths}
    assert summary["totals"]["processed"] == 6
    assert summary["totals"]["failed"] == 3
    assert summary["totals"]["cleaned"] == 3

    for name in SUPPORTED:
        item = items[name]
        assert item["ok"] is True
        assert item["out_path"] and os.path.exists(item["out_path"])
        assert item["format"] in contract.FORMATS
        assert item["counts"][contract.REMOVED] > 0
        assert item["counts"][contract.ERROR] == 0
        assert item["size_after"] == os.path.getsize(item["out_path"])

    assert items["01_jpg_full.jpg"]["format"] == "jpeg"
    assert items["03_png_text.png"]["format"] == "png"
    assert items["05_pdf_full.pdf"]["format"] == "pdf"

    assert items[BROKEN]["ok"] is False
    assert items[BROKEN]["counts"][contract.ERROR] > 0
    assert items[BROKEN]["error"]

    for name in JUNK:
        item = items[name]
        assert item["ok"] is False
        assert item["counts"][contract.ERROR] > 0
        assert contract.ERROR_UNSUPPORTED_FORMAT in item["error"]
        assert item["out_path"] is None

    assert {p: sha256(p) for p in paths} == before

    totals = summary["totals"]
    assert totals["size_before"] == sum(os.path.getsize(p) for p in paths)
    assert totals["size_after"] == sum(
        os.path.getsize(items[n]["out_path"]) for n in SUPPORTED
    )
    assert totals["size_after"] < totals["size_before"]


def test_batch_writes_out_dir_and_unique_names(mixed, tmp_path):
    out_dir = tmp_path / "nested" / "out"
    summary = registry.batch(all_files(mixed), out_dir)
    assert os.path.isdir(out_dir)
    written = sorted(os.listdir(out_dir))
    assert written == sorted(SUPPORTED)
    for item in summary["items"]:
        if item["ok"]:
            assert os.path.dirname(item["out_path"]) == str(out_dir)
    assert not any(name.startswith(".clean-") for name in written)


def test_batch_keeps_clean_result_valid(mixed, tmp_path):
    summary = registry.batch(all_files(mixed), tmp_path / "out")
    for item in summary["items"]:
        if not item["ok"]:
            continue
        result = registry.read(item["out_path"])
        contract.validate_result(result, operation="read")
        assert all(f["status"] != contract.ERROR for f in result["fields"])
        assert all(f["status"] != contract.REMOVED for f in result["fields"])


def test_cli_batch_mixed_exit_1(mixed, tmp_path, capsys):
    out_dir = tmp_path / "out"
    report = tmp_path / "report.json"
    code = main(["--batch", str(mixed), "--out-dir", str(out_dir), "--report", str(report)])
    assert code == 1

    raw = capsys.readouterr().out
    lines = [line for line in raw.splitlines() if line.strip()]
    per_file = [line for line in lines if not line.startswith("итог:")]
    assert len([line for line in per_file if "found=" in line]) == 6
    assert "01_jpg_full.jpg" in raw and "table.xlsx" in raw
    assert "error=11" in raw
    assert "-> " in raw
    assert "итог: обработано 6, ошибок 3, очищено 3" in raw
    assert "размер до/после:" in raw
    assert "отчёт:" in raw

    payload = json.loads(report.read_text(encoding="utf-8"))
    totals = payload["totals"]
    assert set(totals) == {"processed", "failed", "cleaned", "size_before", "size_after"}
    assert (totals["processed"], totals["failed"], totals["cleaned"]) == (6, 3, 3)
    assert totals["size_before"] > totals["size_after"] > 0
    assert len(payload["items"]) == 6
    assert payload["out_dir"] == str(out_dir)
    names = {item["name"] for item in payload["items"]}
    assert "table.xlsx" in names and "05_pdf_full.pdf" in names


def test_cli_batch_clean_dir_exit_0(clean_dir, tmp_path, capsys):
    out_dir = tmp_path / "out"
    code = main(["--batch", str(clean_dir), "--out-dir", str(out_dir)])
    assert code == 0
    raw = capsys.readouterr().out
    assert "итог: обработано 3, ошибок 0, очищено 3" in raw
    assert sorted(os.listdir(out_dir)) == sorted(SUPPORTED)


def test_cli_batch_without_out_dir_is_usage_error(mixed, capsys):
    assert main(["--batch", str(mixed)]) == 2
    assert "--out-dir" in capsys.readouterr().err


def test_cli_batch_missing_dir(tmp_path, capsys):
    assert main(["--batch", str(tmp_path / "nope"), "--out-dir", str(tmp_path / "out")]) == 2
    assert "не найден" in capsys.readouterr().err


def test_cli_without_path_still_usage_error(capsys):
    assert main([]) == 2
    assert "--batch" in capsys.readouterr().err
