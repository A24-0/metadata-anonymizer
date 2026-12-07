"""Отчёт до/после очистки: old_value у removed и блок report в clean()."""
from __future__ import annotations

import copy
import os

import pytest

from app import clean, contract, read

from realdata_support import (
    FILES,
    by_key,
    check_contract,
    data_path,
    have_testdata,
)

pytestmark = pytest.mark.skipif(not have_testdata(), reason="нет набора файлов")

SAMPLES = {
    "jpeg": "01_jpg_full.jpg",
    "png": "03_png_text.png",
    "pdf": "05_pdf_full.pdf",
}

SWEEP = (
    "01_jpg_full.jpg",
    "02_jpg_clean.jpg",
    "08a_jpg_empty_artist.jpg",
    "09_jpg_gps_two_places.jpg",
    "10_jpg_xmp_only.jpg",
    "03_png_text.png",
    "04_png_clean.png",
    "05_pdf_full.pdf",
    "06_pdf_clean.pdf",
    "07_pdf_embedded.pdf",
)


def cleaned(name: str, tmp_path) -> tuple[dict, dict, str]:
    path = data_path(name)
    out = os.path.join(str(tmp_path), name + ".clean")
    before = read(path)
    result = clean(path, out_path=out)
    return before, result, out


@pytest.mark.parametrize("fmt,name", sorted(SAMPLES.items()))
def test_clean_has_old_value_and_report(fmt, name, tmp_path):
    before, result, _ = cleaned(name, tmp_path)

    assert result["file"]["format"] == fmt
    contract.validate_result(result, operation="clean")
    assert "report" in result

    statuses = {f["status"] for f in result["fields"]}
    assert contract.REMOVED in statuses, f"{name}: чистка ничего не удалила"

    bkey = by_key(before)
    for item in result["fields"]:
        assert "old_value" in item
        if item["status"] == contract.REMOVED:
            assert isinstance(item["old_value"], str) and item["old_value"]
            assert item["value"] is None
            assert item["old_value"] == bkey[item["key"]]["value"]
        else:
            assert item["old_value"] is None
    contract.validate_result(result)


@pytest.mark.parametrize("fmt,name", sorted(SAMPLES.items()))
def test_report_matches_field_statuses(fmt, name, tmp_path):
    _, result, _ = cleaned(name, tmp_path)
    report = result["report"]

    assert set(report) == {"removed", "absent", "kept", "partial"}
    for key, status in (
        ("removed", contract.REMOVED),
        ("absent", contract.NOT_FOUND),
        ("kept", contract.FOUND),
    ):
        expected = [f["key"] for f in result["fields"] if f["status"] == status]
        assert report[key] == expected
    assert report["partial"] is bool(report["kept"])
    covered = set(report["removed"]) | set(report["absent"]) | set(report["kept"])
    assert covered <= {k for k, _ in contract.fields_for(fmt)}


@pytest.mark.parametrize("fmt,name", sorted(SAMPLES.items()))
def test_read_has_no_report_and_no_old_value(fmt, name, tmp_path):
    before = read(data_path(name))
    contract.validate_result(before, operation="read")
    assert "report" not in before
    assert all("old_value" not in f for f in before["fields"])


def test_clean_without_out_path_still_reports(tmp_path):
    path = data_path("01_jpg_full.jpg")
    result = clean(path)
    contract.validate_result(result, operation="clean")
    report = result["report"]
    assert report["removed"] == []
    assert report["partial"] is True
    assert report["kept"] == [f["key"] for f in result["fields"] if f["status"] == "found"]


def test_old_shape_without_extension_is_still_valid(tmp_path):
    _, result, _ = cleaned("01_jpg_full.jpg", tmp_path)
    legacy = copy.deepcopy(result)
    legacy.pop("report")
    for item in legacy["fields"]:
        old = item.pop("old_value")
        if old is not None:
            item["value"] = None
    contract.validate_result(legacy)

    broken_read = copy.deepcopy(read(data_path("01_jpg_full.jpg")))
    broken_read["fields"][0].update(status="not_found", value=None)
    contract.validate_result(broken_read)


def test_every_removed_key_keeps_its_value(tmp_path):
    for name in SWEEP:
        before, result, _ = cleaned(name, tmp_path)
        check_contract(result, data_path(name))
        contract.validate_result(result, operation="clean")
        bkey = by_key(before)
        removed = [f["key"] for f in result["fields"] if f["status"] == contract.REMOVED]
        assert result["report"]["removed"] == removed, name
        for key in removed:
            assert result["report"]["removed"].count(key) == 1
            assert by_key(result)[key]["old_value"] == bkey[key]["value"], (name, key)


def clean_shaped(fmt=contract.FORMAT_JPEG) -> dict:
    spec = contract.fields_for(fmt)
    plan = []
    for index, (key, _) in enumerate(spec):
        if index == 0:
            plan.append({"key": key, "status": contract.REMOVED})
        elif index == 1:
            plan.append({"key": key, "status": contract.FOUND})
        else:
            plan.append({"key": key, "status": contract.NOT_FOUND})
    fields = []
    for key, label in spec:
        status = next(item["status"] for item in plan if item["key"] == key)
        if status == contract.REMOVED:
            fields.append(contract.field(key, label, status, None, old_value="было"))
        elif status == contract.FOUND:
            fields.append(contract.field(key, label, status, "осталось"))
        else:
            fields.append(contract.field(key, label, status))
    return contract.build_result(
        "x.jpg", fmt, 10, fields, ["note"], report=contract.report_for(plan)
    )


def test_validator_rejects_old_value_outside_removed():
    result = clean_shaped()
    result["fields"][1]["old_value"] = "лишнее"
    with pytest.raises(contract.ContractError):
        contract.validate_result(result)

    result = clean_shaped()
    result["fields"][2].update(status=contract.NOT_FOUND, old_value="фантом")
    with pytest.raises(contract.ContractError):
        contract.validate_result(result)

    result = clean_shaped()
    result["fields"][0]["old_value"] = ""
    with pytest.raises(contract.ContractError):
        contract.validate_result(result)

    result = clean_shaped()
    del result["fields"][0]["old_value"]
    contract.validate_result(result, operation="clean")
    contract.validate_result(result)


def test_validator_rejects_report_in_read():
    result = read(data_path("01_jpg_full.jpg"))
    result["report"] = {"removed": [], "absent": [], "kept": [], "partial": False}
    with pytest.raises(contract.ContractError):
        contract.validate_result(result, operation="read")


def test_validator_requires_report_in_clean():
    result = clean_shaped()
    result.pop("report")
    with pytest.raises(contract.ContractError):
        contract.validate_result(result, operation="clean")


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda r: r["report"].update(kept=[], partial=True), id="partial-without-kept"),
        pytest.param(lambda r: r["report"].update(partial=False), id="kept-without-partial"),
        pytest.param(
            lambda r: r["report"].update(
                removed=[], absent=r["report"]["absent"] + r["report"]["removed"]
            ),
            id="removed-moved-to-absent",
        ),
        pytest.param(
            lambda r: r["report"]["kept"].append(r["report"]["removed"][0]), id="key-twice"
        ),
        pytest.param(lambda r: r["report"].pop("absent"), id="missing-report-key"),
        pytest.param(lambda r: r["report"].update(extra=1), id="extra-report-key"),
        pytest.param(lambda r: r["report"].update(partial="no"), id="partial-not-bool"),
        pytest.param(lambda r: r["report"].update(removed="author"), id="removed-not-list"),
        pytest.param(lambda r: r.update(report=None), id="report-not-object"),
        pytest.param(lambda r: r["report"]["removed"].append("nope"), id="unknown-key"),
    ],
)
def test_validator_rejects_inconsistent_report(mutate):
    result = clean_shaped()
    mutate(result)
    with pytest.raises(contract.ContractError):
        contract.validate_result(result, operation="clean")


def test_builder_refuses_removed_without_old_value():
    spec = contract.fields_for("jpeg")
    with pytest.raises(contract.ContractError):
        contract.build_result(
            "x.jpg",
            "jpeg",
            1,
            [contract.field(spec[0][0], spec[0][1], contract.REMOVED)],
            report={"removed": [spec[0][0]], "absent": [], "kept": [], "partial": False},
        )
