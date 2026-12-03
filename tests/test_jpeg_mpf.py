from __future__ import annotations

import hashlib
import io
import struct

import pytest
from PIL import Image

from app import clean, read
from app.jpeg import MPF_SIG, _walk, parse_mpf, strip_metadata_segments

from mpo_fixtures import app2_mpf, build_mpo, make_jpeg, mpf_tiff

EXIF_SIG = b"Exif\x00\x00"
XMP_SIG = b"http://ns.adobe.com/xap/1.0/\x00"
ICC_SIG = b"ICC_PROFILE\x00"


def _frame(size, artist, lat, lon, make, model, serial, with_icc=False):
    return make_jpeg(
        size, artist, lat, lon, make, model, serial, "2026:11:20 10:11:12", with_icc
    )


@pytest.fixture(scope="module")
def frames():
    first = _frame((320, 240), "ALPHA AUTHOR", 55.751244, 37.618423, "Canon", "EOS R5", "SNALPHA", True)
    second = _frame((160, 120), "BETA SECOND FRAME", 59.934280, 30.335099, "Apple", "iPhone 15 Pro", "SNBETA")
    third = _frame((96, 72), "GAMMA THIRD FRAME", 48.858370, 2.294481, "Sony", "ILCE-7M3", "SNGAMMA")
    return first, second, third


def _mpf(data):
    items, eoi = _walk(data)
    for item in items:
        if item["marker"] == 0xE2 and item["body"].startswith(MPF_SIG):
            return parse_mpf(item["body"][len(MPF_SIG):]), item, eoi
    raise AssertionError("no MPF segment")


def _pixels(data):
    result = []
    with Image.open(io.BytesIO(data)) as im:
        for index in range(getattr(im, "n_frames", 1)):
            im.seek(index)
            im.load()
            result.append((im.size, hashlib.sha256(im.convert("RGB").tobytes()).hexdigest()))
    return result


def _open_frame(data, start):
    with Image.open(io.BytesIO(data[start:])) as im:
        im.load()
        return im.size


def test_two_frames_both_open_after_clean(frames):
    first, second, _ = frames
    source = build_mpo([first, second])
    cleaned, removed, warnings = strip_metadata_segments(source)
    assert warnings == []
    assert "APP1/EXIF" in removed and "APP1/XMP" in removed
    assert _pixels(cleaned) == _pixels(source)
    assert Image.open(io.BytesIO(cleaned)).n_frames == 2


def test_second_frame_metadata_is_gone(frames):
    first, second, _ = frames
    source = build_mpo([first, second])
    cleaned, _, _ = strip_metadata_segments(source)
    assert EXIF_SIG not in cleaned
    assert XMP_SIG not in cleaned
    assert b"BETA SECOND FRAME" not in cleaned
    assert b"ALPHA AUTHOR" not in cleaned
    assert b"iPhone 15 Pro" not in cleaned


def test_icc_profile_survives_clean(frames):
    first, second, _ = frames
    source = build_mpo([first, second])
    assert source.count(ICC_SIG) == 1
    cleaned, _, _ = strip_metadata_segments(source)
    assert cleaned.count(ICC_SIG) == 1
    with Image.open(io.BytesIO(cleaned)) as im:
        assert im.info.get("icc_profile")


def test_mpf_pointers_address_both_frames_after_clean(frames):
    first, second, _ = frames
    source = build_mpo([first, second])
    cleaned, _, _ = strip_metadata_segments(source)
    mpf, item, eoi = _mpf(cleaned)
    tiff_abs = item["start"] + 4 + len(MPF_SIG)
    assert mpf.entries[0][1] == eoi
    size, offset = mpf.entries[1][1], mpf.entries[1][2]
    start = tiff_abs + offset
    assert cleaned[start:start + 2] == b"\xff\xd8"
    assert cleaned[start:start + size].endswith(b"\xff\xd9")
    assert _open_frame(cleaned, start) == (160, 120)


def test_read_shows_both_authors(tmp_path, frames):
    first, second, _ = frames
    path = tmp_path / "two.mpo.jpg"
    path.write_bytes(build_mpo([first, second]))
    result = read(str(path))
    fields = {item["key"]: item for item in result["fields"]}
    assert fields["author"]["status"] == "found"
    assert fields["author"]["value"] == "ALPHA AUTHOR"
    assert any(
        w.startswith("metadata_conflict: author") and "BETA SECOND FRAME" in w
        for w in result["warnings"]
    )
    assert any("кадр 2" in w for w in result["warnings"])


def test_clean_contract_marks_fields_removed(tmp_path, frames):
    first, second, _ = frames
    source = tmp_path / "src.mpo.jpg"
    out = tmp_path / "out.mpo.jpg"
    source.write_bytes(build_mpo([first, second]))
    result = clean(str(source), str(out))
    assert out.exists()
    fields = {item["key"]: item for item in result["fields"]}
    for key in ("author", "gps", "device_make", "device_model", "serial", "description"):
        assert fields[key]["status"] == "removed", key
    assert fields["xmp_history"]["status"] == "not_found"
    assert not any("clean_partial" in w for w in result["warnings"])


def test_embedded_second_frame_inside_app2(frames):
    first, second, _ = frames
    source = build_mpo([first, second], embedded=True)
    cleaned, removed, warnings = strip_metadata_segments(source)
    assert warnings == []
    assert b"BETA SECOND FRAME" not in cleaned
    assert _pixels(cleaned) == _pixels(source)
    mpf, item, eoi = _mpf(cleaned)
    tiff_abs = item["start"] + 4 + len(MPF_SIG)
    size, offset = mpf.entries[1][1], mpf.entries[1][2]
    start = tiff_abs + offset
    assert cleaned[start:start + 2] == b"\xff\xd8"
    assert cleaned[start:start + size].endswith(b"\xff\xd9")
    assert _open_frame(cleaned, start) == (160, 120)
    assert mpf.entries[0][1] == len(cleaned)
    assert Image.open(io.BytesIO(cleaned)).n_frames == 2


def test_three_frames_keep_offsets(frames):
    first, second, third = frames
    source = build_mpo([first, second, third])
    cleaned, _, warnings = strip_metadata_segments(source)
    assert warnings == []
    assert _pixels(cleaned) == _pixels(source)
    mpf, item, eoi = _mpf(cleaned)
    tiff_abs = item["start"] + 4 + len(MPF_SIG)
    starts = []
    for index in (1, 2):
        size, offset = mpf.entries[index][1], mpf.entries[index][2]
        start = tiff_abs + offset
        starts.append(start)
        assert cleaned[start:start + 2] == b"\xff\xd8"
        assert cleaned[start:start + size].endswith(b"\xff\xd9")
    assert starts == sorted(starts)
    assert _open_frame(cleaned, starts[1]) == (96, 72)


def test_broken_mpf_with_extra_frame_is_left_alone(frames):
    first, second, _ = frames
    source = bytearray(build_mpo([first, second]))
    pos = source.find(b"\xff\xe2")
    source[pos + 10] = 0x2B
    cleaned, removed, warnings = strip_metadata_segments(bytes(source))
    assert cleaned == bytes(source)
    assert removed == []
    assert any(w.startswith("clean_partial") and "MPF" in w for w in warnings)


def test_broken_mpf_without_extra_frame_drops_segment(frames):
    first, _, _ = frames
    tiff = bytearray(mpf_tiff([(0x030000, 0, 0)]))
    tiff[2] = 0x2B
    source = first[:2] + app2_mpf(bytes(tiff)) + first[2:]
    cleaned, removed, warnings = strip_metadata_segments(source)
    assert b"MPF\x00" not in cleaned
    assert "APP2/MPF" in removed
    assert any(w.startswith("clean_partial") and "MPF" in w for w in warnings)
    assert EXIF_SIG not in cleaned


def test_single_image_mpf_keeps_pointer_consistent(frames):
    first, second, _ = frames
    source = bytearray(build_mpo([first, second]))
    mpf, item, eoi = _mpf(bytes(source))
    tiff_abs = item["start"] + 4 + len(MPF_SIG)
    ifd = struct.unpack_from("<I", source, tiff_abs + 4)[0]
    count = struct.unpack_from("<H", source, tiff_abs + ifd)[0]
    n_pos = None
    for index in range(count):
        entry = tiff_abs + ifd + 2 + index * 12
        if struct.unpack_from("<H", source, entry)[0] == 0xB001:
            n_pos = entry + 8
    struct.pack_into("<I", source, n_pos, 1)
    struct.pack_into("<I", source, tiff_abs + mpf.entry_pos + 4, eoi)
    cleaned, _, warnings = strip_metadata_segments(bytes(source))
    assert warnings == []
    mpf2, item2, eoi2 = _mpf(cleaned)
    assert mpf2.entries[0][1] == eoi2
    assert _pixels(cleaned) == _pixels(bytes(source))


def test_bad_mpf_offset_is_repaired_from_trailing_frame(frames):
    first, second, _ = frames
    source = bytearray(build_mpo([first, second]))
    mpf, item, eoi = _mpf(bytes(source))
    tiff_abs = item["start"] + 4 + len(MPF_SIG)
    struct.pack_into("<I", source, tiff_abs + mpf.entry_pos + 16 + 8, 0x0FFFFF)
    reference = build_mpo([first, second])
    cleaned, _, warnings = strip_metadata_segments(bytes(source))
    assert any(w.startswith("mpf_offset_repaired") for w in warnings)
    mpf2, item2, eoi2 = _mpf(cleaned)
    start = item2["start"] + 4 + len(MPF_SIG) + mpf2.entries[1][2]
    assert cleaned[start:start + 2] == b"\xff\xd8"
    assert _pixels(cleaned) == _pixels(reference)


def test_plain_jpeg_with_icc_unchanged(frames):
    first = _frame((200, 150), "PLAIN", 50.0, 20.0, "Nikon", "Z6", "SNPLAIN", True)
    cleaned, removed, warnings = strip_metadata_segments(first)
    assert warnings == []
    assert sorted(removed) == ["APP1/EXIF", "APP1/XMP"]
    assert cleaned.count(ICC_SIG) == 1
    assert EXIF_SIG in first and EXIF_SIG not in cleaned
