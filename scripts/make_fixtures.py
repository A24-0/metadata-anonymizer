"""Детерминированный генератор набора из 16 файлов для приёмки.

Значения полей берутся из acceptance/expected.json (секция files[*].before).
Сеть не используется, случайности нет: повторный запуск даёт те же файлы.

    python scripts/make_fixtures.py [--out DIR]

Каталог по умолчанию — var/fixtures (переопределяется KIBER_FIXTURES).
"""
from __future__ import annotations

import io
import json
import os
import struct
import sys
import zlib
from pathlib import Path

import piexif
import pikepdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT_DEFAULT = ROOT / "var" / "fixtures"
EXPECTED_PATH = ROOT / "acceptance" / "expected.json"

JPEG_W, JPEG_H = 800, 600
PNG_W, PNG_H = 640, 480

XMP_SIG = b"http://ns.adobe.com/xap/1.0/\x00"

XMP_HEAD = (
    '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
    '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="TestGen 1.0">'
    '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    '<rdf:Description rdf:about=""'
    ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
    ' xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
    ' xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"'
    ' xmlns:exif="http://ns.adobe.com/exif/1.0/"'
    ' xmlns:tiff="http://ns.adobe.com/tiff/1.0/"'
    ' xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/">'
)
XMP_TAIL = "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end=\"w\"?>"


def load_expected() -> dict:
    with open(EXPECTED_PATH, encoding="utf-8") as fh:
        return json.load(fh)["files"]


def exp(files: dict, name: str, tag: str) -> str:
    before = files[name]["before"]
    if tag not in before:
        raise KeyError(f"{name}: в expected.json нет {tag}")
    return before[tag]


def gradient(w: int, h: int, seed: int) -> Image.Image:
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        row = ((y * 5 + seed * 7) % 256, (y * 3 + seed) % 256)
        for x in range(w):
            px[x, y] = ((x * 3 + seed) % 256, row[0], (x + y + seed) % 256)
    return im


def parse_dms(text: str) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    """'55 deg 45\\' 20.97" N' -> рационалы для GPS-IFD."""
    body = text.replace('"', " ").replace("deg", " ").replace("'", " ")
    parts = [p for p in body.replace(",", " ").split() if p]
    deg, minutes, seconds = int(parts[0]), int(parts[1]), float(parts[2])
    return ((deg, 1), (minutes, 1), (int(round(seconds * 100)), 100))


def parse_hemisphere(text: str) -> str:
    return text.strip()[-1].upper()


def xmp_coord(text: str) -> str:
    """'55 deg 45\\' 20.97" N' -> '55,45,20.97N' (форма, читаемая app/exif.py)."""
    body = text.replace('"', " ").replace("deg", " ").replace("'", " ")
    parts = [p for p in body.replace(",", " ").split() if p]
    return f"{parts[0]},{parts[1]},{parts[2]}{parts[3].upper()}"


def xmp_dates(value: str) -> str:
    return value.replace(":", "-", 2).replace(" ", "T")


def xmp_packet(props: list[tuple[str, str]], seq: tuple[str, ...] = ()) -> bytes:
    inner = []
    for name, value in props:
        if name in seq:
            inner.append(
                f"<{name}><rdf:Seq><rdf:li>{value}</rdf:li></rdf:Seq></{name}>"
            )
        else:
            inner.append(f"<{name}>{value}</{name}>")
    return (XMP_HEAD + "".join(inner) + XMP_TAIL).encode("utf-8")


def app1(segment_body: bytes) -> bytes:
    return b"\xff\xe1" + struct.pack(">H", len(segment_body) + 2) + segment_body


def exif_segment(zeroth: dict, exif: dict | None = None, gps: dict | None = None) -> bytes:
    payload = piexif.dump(
        {
            "0th": zeroth,
            "Exif": exif or {},
            "GPS": gps or {},
            "1st": {},
            "thumbnail": None,
        }
    )
    return app1(payload)  # piexif.dump уже отдаёт "Exif\0\0" + TIFF


def xmp_segment(props: list[tuple[str, str]], seq: tuple[str, ...] = ()) -> bytes:
    return app1(XMP_SIG + xmp_packet(props, seq))


def jpeg_bytes(
    image: Image.Image,
    segments: list[bytes],
    quality: int = 88,
) -> bytes:
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=quality, subsampling=2, optimize=False)
    data = buf.getvalue()
    return data[:2] + b"".join(segments) + data[2:]


def pad_to_exact(data: bytes, target: int) -> bytes:
    """Добить JPEG до точного размера COM-сегментами сразу после SOI."""
    need = target - len(data)
    if need < 0:
        raise ValueError(f"база уже {len(data)} байт, цель {target}")
    units: list[int] = []
    full, rem = divmod(need, 65537)
    while rem and rem < 5:
        if full == 0:
            raise ValueError(f"не добить ровно {need} байт COM-сегментами")
        full -= 1
        rem += 65537
    units.extend([65537] * full)
    if rem:
        units.append(rem)
    filler = b"".join(
        b"\xff\xfe" + struct.pack(">H", unit - 2) + b"\x00" * (unit - 4) for unit in units
    )
    out = data[:2] + filler + data[2:]
    assert len(out) == target, (len(out), target)
    return out


def png_chunk(ctype: bytes, body: bytes) -> bytes:
    return (
        struct.pack(">I", len(body))
        + ctype
        + body
        + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)
    )


def png_with_chunks(image: Image.Image, chunks: list[tuple[bytes, bytes]]) -> bytes:
    buf = io.BytesIO()
    image.save(buf, "PNG")
    data = buf.getvalue()
    pos = 8
    head = bytearray(data[:8])
    ihdr_len = int.from_bytes(data[pos:pos + 4], "big")
    ihdr_end = pos + 8 + ihdr_len + 4
    head += data[pos:ihdr_end]
    rest = data[ihdr_end:]
    insert = b"".join(png_chunk(ctype, body) for ctype, body in chunks)
    return bytes(head) + insert + rest


def itxt(keyword: str, text: str) -> bytes:
    """iTXt без сжатия: keyword\0 flag\0 method\0 lang\0 translated\0 UTF-8 текст."""
    return (
        keyword.encode("latin-1")
        + b"\x00\x00\x00\x00\x00"
        + text.encode("utf-8")
    )


def pdf_page(pdf: pikepdf.Pdf, font, lines: list[str]):
    page = pdf.add_blank_page(page_size=(595, 842))
    page.Resources = pikepdf.Dictionary(
        {"/Font": pikepdf.Dictionary({"/F1": font})}
    )
    text = ["BT", "/F1 14 Tf", "72 780 Td", "16 TL"]
    for index, line in enumerate(lines):
        if index:
            text.append("T*")
        text.append(f"({line}) Tj")
    text.append("ET")
    page.Contents = pdf.make_stream("\n".join(text).encode("ascii"))
    return page


def build_pdf(path: Path, files: dict, embedded: bool) -> None:
    name = "07_pdf_embedded.pdf" if embedded else "05_pdf_full.pdf"
    source = "05_pdf_full.pdf"  # у 07 в expected.json только часть /Info
    pdf = pikepdf.new()
    font = pdf.make_indirect(
        pikepdf.Dictionary(
            {
                "/Type": pikepdf.Name("/Font"),
                "/Subtype": pikepdf.Name("/Type1"),
                "/BaseFont": pikepdf.Name("/Helvetica"),
            }
        )
    )
    title = exp(files, source, "PDF:Title")
    subject = exp(files, source, "PDF:Subject")
    pdf_page(pdf, font, ["Kiber-HiH test document", "page 1", "Title: contract sample"])
    pdf_page(pdf, font, ["Kiber-HiH test document", "page 2", "Subject: metadata cleaning"])

    with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
        meta["dc:title"] = title
        meta["dc:creator"] = [exp(files, source, "PDF:Author")]
        meta["dc:description"] = subject
        meta["pdf:Keywords"] = exp(files, source, "PDF:Keywords")
        meta["xmp:CreatorTool"] = exp(files, source, "PDF:Creator")
        meta["xmp:CreateDate"] = "2024-07-15T14:32:11+03:00"
        meta["xmp:ModifyDate"] = "2024-09-01T09:15:00+03:00"

    pdf.docinfo["/Title"] = title
    pdf.docinfo["/Author"] = exp(files, source, "PDF:Author")
    pdf.docinfo["/Creator"] = exp(files, source, "PDF:Creator")
    pdf.docinfo["/Producer"] = exp(files, source, "PDF:Producer")
    pdf.docinfo["/Subject"] = subject
    pdf.docinfo["/Keywords"] = exp(files, source, "PDF:Keywords")
    pdf.docinfo["/CreationDate"] = "D:20240715143211+03'00'"
    pdf.docinfo["/ModDate"] = "D:20240901091500+03'00'"

    if embedded:
        size = files[name]["attachments"]["secret_note.txt"]
        body = ("Служебная записка к договору. " * 32).encode("utf-8")[:size]
        body = body.ljust(size, b".")
        assert len(body) == size
        pdf.attachments["secret_note.txt"] = pikepdf.AttachedFileSpec(
            pdf,
            body,
            mime_type="text/plain",
            filename="secret_note.txt",
            description="secret note",
        )

    pdf.save(path, deterministic_id=True, object_stream_mode=pikepdf.ObjectStreamMode.disable)


def jpeg_full(files: dict, seed: int) -> bytes:
    """01-подобный JPEG: EXIF IFD0 + Exif-IFD + GPS + XMP APP1."""
    name = "01_jpg_full.jpg"
    zeroth = {
        piexif.ImageIFD.ImageDescription: exp(files, name, "EXIF:ImageDescription").encode(),
        piexif.ImageIFD.Make: exp(files, name, "EXIF:Make").encode(),
        piexif.ImageIFD.Model: exp(files, name, "EXIF:Model").encode(),
        piexif.ImageIFD.Software: exp(files, name, "EXIF:Software").encode(),
        piexif.ImageIFD.DateTime: exp(files, name, "EXIF:ModifyDate").encode(),
        piexif.ImageIFD.Artist: exp(files, name, "EXIF:Artist").encode(),
        piexif.ImageIFD.Copyright: exp(files, name, "EXIF:Copyright").encode(),
        piexif.ImageIFD.XPComment: b"\xff\xfe"
        + exp(files, name, "EXIF:XPComment").encode("utf-16-le"),
    }
    exif = {
        piexif.ExifIFD.DateTimeOriginal: exp(files, name, "EXIF:DateTimeOriginal").encode(),
        piexif.ExifIFD.DateTimeDigitized: exp(files, name, "EXIF:CreateDate").encode(),
        piexif.ExifIFD.BodySerialNumber: exp(files, name, "EXIF:SerialNumber").encode(),
        piexif.ExifIFD.LensModel: exp(files, name, "EXIF:LensModel").encode(),
    }
    lat_text = exp(files, name, "EXIF:GPSLatitude")
    lon_text = exp(files, name, "EXIF:GPSLongitude")
    alt_value = float(
        exp(files, name, "EXIF:GPSAltitude").replace(" m", "").replace(" Above Sea Level", "")
    )
    gps = {
        piexif.GPSIFD.GPSLatitudeRef: parse_hemisphere(lat_text).encode(),
        piexif.GPSIFD.GPSLatitude: parse_dms(lat_text),
        piexif.GPSIFD.GPSLongitudeRef: parse_hemisphere(lon_text).encode(),
        piexif.GPSIFD.GPSLongitude: parse_dms(lon_text),
        piexif.GPSIFD.GPSAltitudeRef: 0,
        piexif.GPSIFD.GPSAltitude: (int(round(alt_value * 10)), 10),
        piexif.GPSIFD.GPSDateStamp: exp(files, name, "EXIF:GPSDateStamp").encode(),
        piexif.GPSIFD.GPSTimeStamp: tuple(
            (int(part), 1) for part in exp(files, name, "EXIF:GPSTimeStamp").split(":")
        ),
    }
    props = [
        ("dc:creator", exp(files, name, "XMP-dc:Creator")),
        ("dc:description", exp(files, name, "XMP-dc:Description")),
        ("dc:rights", exp(files, name, "XMP-dc:Rights")),
        ("xmp:CreatorTool", exp(files, name, "XMP-xmp:CreatorTool")),
        ("xmp:CreateDate", xmp_dates(exp(files, name, "XMP-xmp:CreateDate"))),
        ("xmp:ModifyDate", xmp_dates(exp(files, name, "XMP-xmp:ModifyDate"))),
    ]
    return jpeg_bytes(
        gradient(JPEG_W, JPEG_H, seed),
        [exif_segment(zeroth, exif, gps), xmp_segment(props, ("dc:creator",))],
    )


def jpeg_09(files: dict) -> bytes:
    name = "09_jpg_gps_two_places.jpg"
    lat_text = exp(files, name, "EXIF:GPSLatitude")
    lon_text = exp(files, name, "EXIF:GPSLongitude")
    gps = {
        piexif.GPSIFD.GPSLatitudeRef: parse_hemisphere(lat_text).encode(),
        piexif.GPSIFD.GPSLatitude: parse_dms(lat_text),
        piexif.GPSIFD.GPSLongitudeRef: parse_hemisphere(lon_text).encode(),
        piexif.GPSIFD.GPSLongitude: parse_dms(lon_text),
    }
    props = [
        ("exif:GPSLatitude", xmp_coord(exp(files, name, "XMP-exif:GPSLatitude"))),
        ("exif:GPSLongitude", xmp_coord(exp(files, name, "XMP-exif:GPSLongitude"))),
    ]
    return jpeg_bytes(
        gradient(JPEG_W, JPEG_H, 2),
        [exif_segment({piexif.ImageIFD.Make: b"Canon"}, None, gps), xmp_segment(props)],
    )


def jpeg_10(files: dict) -> bytes:
    name = "10_jpg_xmp_only.jpg"
    props = [
        ("dc:creator", exp(files, name, "XMP-dc:Creator")),
        ("dc:rights", exp(files, name, "XMP-dc:Rights")),
        ("dc:description", exp(files, name, "XMP-dc:Description")),
        ("xmp:CreatorTool", exp(files, name, "XMP-xmp:CreatorTool")),
        ("xmp:CreateDate", "2024-07-15T14:32:11+03:00"),
        ("xmp:ModifyDate", "2024-09-01T09:15:00+03:00"),
        ("photoshop:City", "Москва"),
        ("exif:GPSLatitude", xmp_coord(exp(files, name, "XMP-exif:GPSLatitude"))),
        ("exif:GPSLongitude", "37,37,2.28E"),
    ]
    return jpeg_bytes(gradient(JPEG_W, JPEG_H, 3), [xmp_segment(props, ("dc:creator",))])


def jpeg_artist(files: dict, name: str, artist_bytes: bytes, seed: int) -> bytes:
    zeroth = {
        piexif.ImageIFD.Make: exp(files, name, "EXIF:Make").encode(),
        piexif.ImageIFD.Model: b"Canon EOS R5",
        piexif.ImageIFD.Artist: artist_bytes,
    }
    return jpeg_bytes(gradient(JPEG_W, JPEG_H, seed), [exif_segment(zeroth)])


def jpeg_padded(files: dict, name: str, seed: int) -> bytes:
    return pad_to_exact(jpeg_full(files, seed), files[name]["size_bytes"])


def corrupt_jpeg(size: int) -> bytes:
    """SOI + пустой APP0 + мусор: сигнатура JPEG есть, структуры нет."""
    head = b"\xff\xd8\xff\xe0\x00\x02"
    out = bytearray(head)
    state = 0x12345678
    while len(out) < size:
        state = (state * 1103515245 + 12345) & 0xFFFFFFFF
        out.append((state >> 16) & 0xFF)
    return bytes(out[:size])


def build(out_dir: Path) -> list[str]:
    files = load_expected()
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []

    def write(name: str, payload: bytes) -> None:
        (out_dir / name).write_bytes(payload)
        written.append(name)

    data01 = jpeg_full(files, 1)
    write("01_jpg_full.jpg", data01)

    write(
        "02_jpg_clean.jpg",
        jpeg_bytes(gradient(JPEG_W, JPEG_H, 4), []),
    )

    name03 = "03_png_text.png"
    image03 = gradient(PNG_W, PNG_H, 5)
    text_chunks = [
        (b"iTXt", itxt("Author", exp(files, name03, "PNG:Author"))),
        (b"tEXt", f"Copyright\x00{exp(files, name03, 'PNG:Copyright')}".encode("latin-1")),
        (b"iTXt", itxt("Description", exp(files, name03, "PNG:Description"))),
        (b"tEXt", f"Software\x00{exp(files, name03, 'PNG:Software')}".encode("latin-1")),
        (b"iTXt", itxt("Disclaimer", "Служебный документ")),
        (b"iTXt", itxt("Creation Time", exp(files, name03, "PNG:CreationTime"))),
    ]
    write(name03, png_with_chunks(image03, text_chunks))

    write("04_png_clean.png", png_with_chunks(gradient(PNG_W, PNG_H, 6), []))

    build_pdf(out_dir / "05_pdf_full.pdf", files, embedded=False)
    written.append("05_pdf_full.pdf")

    pdf = pikepdf.new()
    font = pdf.make_indirect(
        pikepdf.Dictionary(
            {
                "/Type": pikepdf.Name("/Font"),
                "/Subtype": pikepdf.Name("/Type1"),
                "/BaseFont": pikepdf.Name("/Helvetica"),
            }
        )
    )
    pdf_page(pdf, font, ["Clean control document", "page 1"])
    pdf_page(pdf, font, ["Clean control document", "page 2"])
    pdf.save(
        out_dir / "06_pdf_clean.pdf",
        deterministic_id=True,
        object_stream_mode=pikepdf.ObjectStreamMode.disable,
    )
    written.append("06_pdf_clean.pdf")

    build_pdf(out_dir / "07_pdf_embedded.pdf", files, embedded=True)
    written.append("07_pdf_embedded.pdf")

    write("08a_jpg_empty_artist.jpg", jpeg_artist(files, "08a_jpg_empty_artist.jpg", b"\x00", 7))
    write(
        "08b_jpg_space_artist.jpg",
        jpeg_artist(files, "08b_jpg_space_artist.jpg", b"   \x00", 8),
    )
    write("09_jpg_gps_two_places.jpg", jpeg_09(files))
    write("10_jpg_xmp_only.jpg", jpeg_10(files))
    write("11_jpg_20mb_exact.jpg", jpeg_padded(files, "11_jpg_20mb_exact.jpg", 11))
    write("12_jpg_20mb_plus.jpg", jpeg_padded(files, "12_jpg_20mb_plus.jpg", 12))

    (out_dir / "14_empty.jpg").write_bytes(b"")
    written.append("14_empty.jpg")

    write("15_truncated.jpg", data01[: len(data01) // 3])
    write("16_corrupt.jpg", corrupt_jpeg(files["16_corrupt.jpg"]["size_bytes"]))
    return written


def main(argv: list[str]) -> int:
    out_dir = OUT_DEFAULT
    args = list(argv[1:])
    if "--out" in args:
        index = args.index("--out")
        out_dir = Path(args[index + 1]).resolve()
    env = os.environ.get("KIBER_FIXTURES")
    if env and "--out" not in args:
        out_dir = Path(env).expanduser().resolve()

    written = build(out_dir)
    for name in written:
        print(f"{name}\t{(out_dir / name).stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
