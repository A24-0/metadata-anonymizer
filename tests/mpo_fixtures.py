from __future__ import annotations

import io
import struct

import piexif
from PIL import Image, ImageCms

MPF_SIG = b"MPF\x00"


def gradient(w, h, seed):
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x * 3 + seed) % 256, (y * 5 + seed * 7) % 256, (x + y + seed) % 256)
    return im


def _dms(value):
    value = abs(value)
    deg = int(value)
    minutes = int((value - deg) * 60)
    seconds = int(round(((value - deg) * 60 - minutes) * 60 * 100))
    return ((deg, 1), (minutes, 1), (seconds, 100))


def _exif(artist, lat, lon, make, model, when, serial):
    zeroth = {
        piexif.ImageIFD.Make: make.encode(),
        piexif.ImageIFD.Model: model.encode(),
        piexif.ImageIFD.Artist: artist.encode(),
        piexif.ImageIFD.Software: b"kiber-mpo-test",
        piexif.ImageIFD.DateTime: when,
        piexif.ImageIFD.Copyright: ("(c) " + artist).encode(),
        piexif.ImageIFD.ImageDescription: ("frame by " + artist).encode(),
    }
    exif = {
        piexif.ExifIFD.DateTimeOriginal: when,
        piexif.ExifIFD.DateTimeDigitized: when,
        piexif.ExifIFD.BodySerialNumber: serial.encode(),
    }
    gps = {
        piexif.GPSIFD.GPSLatitudeRef: b"N" if lat >= 0 else b"S",
        piexif.GPSIFD.GPSLatitude: _dms(lat),
        piexif.GPSIFD.GPSLongitudeRef: b"E" if lon >= 0 else b"W",
        piexif.GPSIFD.GPSLongitude: _dms(lon),
        piexif.GPSIFD.GPSAltitudeRef: 0,
        piexif.GPSIFD.GPSAltitude: (120, 1),
    }
    return piexif.dump({"0th": zeroth, "Exif": exif, "GPS": gps, "1st": {}, "thumbnail": None})


def _xmp(artist, lat, lon, when):
    return (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about=""'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
        ' xmlns:exif="http://ns.adobe.com/exif/1.0/">'
        "<dc:creator><rdf:Seq><rdf:li>%s</rdf:li></rdf:Seq></dc:creator>"
        "<xmp:CreatorTool>kiber-mpo-test</xmp:CreatorTool>"
        "<xmp:CreateDate>%s</xmp:CreateDate>"
        "<exif:GPSLatitude>%.6f,0%s</exif:GPSLatitude>"
        "<exif:GPSLongitude>%.6f,0%s</exif:GPSLongitude>"
        "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end=\"w\"?>"
    ) % (
        artist, when,
        abs(lat), "N" if lat >= 0 else "S",
        abs(lon), "E" if lon >= 0 else "W",
    )


def make_jpeg(size, artist, lat, lon, make, model, serial, when, with_icc=False):
    im = gradient(size[0], size[1], len(artist) + size[1])
    kwargs = {"exif": _exif(artist, lat, lon, make, model, when, serial)}
    if with_icc:
        kwargs["icc_profile"] = ImageCms.ImageCmsProfile(
            ImageCms.createProfile("sRGB")
        ).tobytes()
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90, **kwargs)
    data = buf.getvalue()
    payload = b"http://ns.adobe.com/xap/1.0/\x00" + _xmp(
        artist, lat, lon, when.replace(":", "-", 2).replace(" ", "T")
    ).encode("utf-8")
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return data[:2] + app1 + data[2:]


def mpf_tiff(entries):
    ifd_len = 2 + 3 * 12 + 4
    mp_data_offset = 8 + ifd_len
    body = struct.pack("<H", 3)
    body += struct.pack("<HH", 0xB000, 7) + struct.pack("<I", 4) + b"0100"
    body += struct.pack("<HHI", 0xB001, 4, 1) + struct.pack("<I", len(entries))
    body += struct.pack("<HHII", 0xB002, 7, 16 * len(entries), mp_data_offset)
    body += struct.pack("<I", 0)
    data = bytearray(b"II\x2a\x00" + struct.pack("<I", 8) + body)
    assert len(data) == mp_data_offset
    for attr, size, offset in entries:
        data += struct.pack("<LLLHH", attr, size, offset, 0, 0)
    return bytes(data)


def app2_mpf(tiff, extra=b""):
    payload = MPF_SIG + tiff + extra
    return b"\xff\xe2" + struct.pack(">H", len(payload) + 2) + payload


MPF_ABS = 10


def build_mpo(images, embedded=False):
    dummy = mpf_tiff([(0x030000, 0, 0)] + [(0x000000, 0, 0)] * (len(images) - 1))
    first0 = images[0][:2] + app2_mpf(dummy) + images[0][2:]
    size1 = len(first0)
    if embedded:
        body = images[0][:2] + app2_mpf(dummy, images[1]) + images[0][2:]
        entries = [(0x030000, len(body), 0), (0x000000, len(images[1]), len(dummy))]
    else:
        entries = [(0x030000, size1, 0)]
        offset = size1
        for blob in images[1:]:
            entries.append((0x000000, len(blob), offset - MPF_ABS))
            offset += len(blob)
    tiff = mpf_tiff(entries)
    assert len(tiff) == len(dummy)
    if embedded:
        out = images[0][:2] + app2_mpf(tiff, images[1]) + images[0][2:]
        assert len(out) == len(body)
        return out
    first = images[0][:2] + app2_mpf(tiff) + images[0][2:]
    assert len(first) == size1
    return first + b"".join(images[1:])
