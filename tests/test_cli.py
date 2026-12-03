"""CLI: python -m app <файл> [--clean] [--pretty] [--strict]."""
from __future__ import annotations

import json
import os
import shutil

import pytest

from app.__main__ import main


def make(tmp_path, name, payload):
    p = tmp_path / name
    p.write_bytes(payload)
    return str(p)


from realdata_support import DATA_DIR as TESTDATA, have_testdata


def test_cli_read_ok(tmp_path, capsys):
    """Реальный JPEG: CLI отдаёт валидный ответ и код 0."""
    source = os.path.join(TESTDATA, "02_jpg_clean.jpg")
    if not have_testdata():
        pytest.skip("testdata not available")
    p = str(tmp_path / "a.jpg")
    shutil.copyfile(source, p)
    assert main([p, "--strict"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["file"]["format"] == "jpeg"
    assert len(out["fields"]) == 11


def test_cli_pretty_and_clean(tmp_path, capsys):
    p = make(tmp_path, "a.pdf", b"%PDF-1.5\n")
    assert main([p, "--clean", "--pretty", "--strict"]) == 0
    raw = capsys.readouterr().out
    assert "\n  " in raw
    out = json.loads(raw)
    assert out["file"]["format"] == "pdf"
    assert len(out["fields"]) == 9


def test_cli_unsupported_exit_2(tmp_path, capsys):
    p = make(tmp_path, "a.txt", b"hello")
    assert main([p, "--strict"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["warnings"][0].startswith("unsupported_format")


def test_cli_missing_file_exit_2(tmp_path, capsys):
    assert main([str(tmp_path / "nope.jpg")]) == 2
    assert "не найден" in capsys.readouterr().err
