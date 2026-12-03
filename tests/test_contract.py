"""Контракт: поля, порядок, build_result, error_result, validate_result."""
from __future__ import annotations

import copy

import pytest

from app import contract


def ok_result(fmt=contract.FORMAT_JPEG):
    spec = contract.fields_for(fmt)
    fields = [contract.field(k, lbl, contract.FOUND, f"value of {k}") for k, lbl in spec[:2]]
    return contract.build_result("photo.jpg", fmt, 123, fields, ["note"])


def test_field_counts_and_order():
    assert len(contract.fields_for("jpeg")) == 11
    assert len(contract.fields_for("png")) == 11
    assert len(contract.fields_for("pdf")) == 9
    assert [k for k, _ in contract.fields_for("jpeg")] == [
        "author", "software", "gps", "date_taken", "date_modified",
        "device_make", "device_model", "serial", "copyright",
        "description", "xmp_history",
    ]
    assert [k for k, _ in contract.fields_for("pdf")] == [
        "author", "creator", "producer", "created", "modified",
        "title", "subject", "keywords", "xmp_creator_tool",
    ]


def test_build_fills_missing_with_not_found():
    result = contract.build_result(
        "a.jpg", "jpeg", 10, [contract.field("author", "Автор", "found", "Ivan")]
    )
    assert len(result["fields"]) == 11
    assert result["fields"][0]["status"] == "found"
    assert all(f["status"] == "not_found" and f["value"] is None
               for f in result["fields"][1:])
    contract.validate_result(result)


def test_build_rejects_unknown_key_duplicate_and_bad_status():
    with pytest.raises(contract.ContractError):
        contract.build_result("a.jpg", "jpeg", 1, [{"key": "nope", "status": "found", "value": "x"}])
    with pytest.raises(contract.ContractError):
        contract.build_result(
            "a.jpg", "jpeg", 1,
            [{"key": "author", "status": "not_found"}, {"key": "author", "status": "not_found"}],
        )
    with pytest.raises(contract.ContractError):
        contract.field("author", "Автор", "weird")
    with pytest.raises(contract.ContractError):
        contract.build_result("a.jpg", "gif", 1)


def test_error_result_all_error_and_warning():
    result = contract.error_result("bad.jpg", "jpeg", 5, "Truncated: 12 bytes", contract.ERROR_PARSE_FAILED)
    contract.validate_result(result)
    assert {f["status"] for f in result["fields"]} == {contract.ERROR}
    assert all(f["value"] is None for f in result["fields"])
    assert result["warnings"] == ["parse_failed: Truncated: 12 bytes"]


def test_validate_passes_stub_results():
    """Ответы всех трёх заглушек проходят валидатор."""
    import os

    from app import read
    from realdata_support import DATA_DIR as testdata, have_testdata

    if not have_testdata():
        pytest.skip("testdata not available")
    samples = {
        "jpeg": "01_jpg_full.jpg",
        "png": "03_png_text.png",
        "pdf": "05_pdf_full.pdf",
    }
    checked = 0
    for fmt, fname in samples.items():
        path = os.path.join(testdata, fname)
        if not os.path.exists(path):
            continue
        result = read(path)
        contract.validate_result(result)
        assert result["file"]["format"] == fmt
        checked += 1
    if checked == 0:
        # без фикстур проверяем хотя бы сборку по спецификации
        spec = contract.fields_for("jpeg")
        contract.validate_result(
            contract.build_result("x.jpg", "jpeg", 1,
                                  [contract.field(spec[0][0], spec[0][1], "found", "v")])
        )


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda r: r["fields"].pop(), id="missing-field"),
        pytest.param(lambda r: r["fields"].append(dict(r["fields"][0])), id="duplicate-field"),
        pytest.param(lambda r: r["fields"].reverse(), id="wrong-order"),
        pytest.param(lambda r: r["fields"][0].update(status="ok"), id="unknown-status"),
        pytest.param(lambda r: r["fields"][1].update(status="found", value=None), id="found-without-value"),
        pytest.param(lambda r: r["fields"][0].update(status="not_found"), id="not_found-with-value"),
        pytest.param(lambda r: r["fields"][0].update(value=123), id="found-non-string-value"),
        pytest.param(lambda r: r["file"].update(format="gif"), id="unknown-format"),
        pytest.param(lambda r: r["file"].update(size_bytes="10"), id="size-not-int"),
        pytest.param(lambda r: r.pop("warnings"), id="no-warnings"),
        pytest.param(lambda r: r.update(warnings="oops"), id="warnings-not-list"),
        pytest.param(lambda r: r.update(extra=1), id="extra-top-level-key"),
        pytest.param(lambda r: r["fields"][0].update(label="Другое"), id="label-mismatch"),
    ],
)
def test_validate_rejects_broken_result(mutate):
    result = copy.deepcopy(ok_result())
    mutate(result)
    with pytest.raises(contract.ContractError):
        contract.validate_result(result)
