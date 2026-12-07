from __future__ import annotations
import os
import struct
import tempfile
from . import contract
from . import exif as exif_mod
from . import xmp as xmp_mod
from .base import BaseHandler
from .fields import FieldCollector
from .registry import register
__all__ = ['JpegHandler', 'JpegStructureError', 'MpfError', 'scan_jpeg', 'scan_jpeg_frames', 'strip_metadata_segments', 'parse_mpf', 'Mpf', 'EXIF_SIG', 'XMP_SIG', 'MPF_SIG', 'ICC_SIG']
EXIF_SIG = b'Exif\x00\x00'
XMP_SIG = b'http://ns.adobe.com/xap/1.0/\x00'
MPF_SIG = b'MPF\x00'
ICC_SIG = b'ICC_PROFILE\x00'
TAG_MPF_VERSION = 45056
TAG_MPF_IMAGES = 45057
TAG_MPF_ENTRY = 45058
TAG_MPF_UIDLIST = 45059
MPF_ENTRY_SIZE = 16
_TIFF_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
MAX_NESTED_DEPTH = 8
TAG_DESC = 270
TAG_MAKE = 271
TAG_MODEL = 272
TAG_SOFTWARE = 305
TAG_DATETIME = 306
TAG_ARTIST = 315
TAG_COPYRIGHT = 33432
TAG_DT_ORIGINAL = 36867
TAG_DT_DIGITIZED = 36868
TAG_BODY_SERIAL = 42033
GPS_LAT_REF = 1
GPS_LAT = 2
GPS_LON_REF = 3
GPS_LON = 4
GPS_ALT_REF = 5
GPS_ALT = 6
_STANDALONE = {1, 216, 217, *range(208, 216)}
_SOF = {*range(192, 208)} - {196, 200, 204}
_TRAILING = b'\x00\r\n\t '
_STRIPPED_APP = set(range(225, 240)) - {226, 238}
WARN_CLEAN_PARTIAL = 'clean_partial'
WARN_CLEAN_NO_OUT = 'clean_no_out_path'

class JpegStructureError(ValueError):
    pass

class MpfError(ValueError):
    pass

class _MpfUnreadable(Exception):
    pass

class Mpf:
    __slots__ = ('tiff', 'endian', 'entries', 'entry_pos', 'version', 'n_images')

    def __init__(self, tiff, endian, entries, entry_pos, version, n_images):
        self.tiff = tiff
        self.endian = endian
        self.entries = entries
        self.entry_pos = entry_pos
        self.version = version
        self.n_images = n_images

def _u16(data, pos, endian):
    return struct.unpack_from(endian + 'H', data, pos)[0]

def _u32(data, pos, endian):
    return struct.unpack_from(endian + 'I', data, pos)[0]

def parse_mpf(tiff: bytes) -> Mpf:
    if len(tiff) < 8:
        raise MpfError(f'MPF TIFF block too short: {len(tiff)} bytes')
    order = tiff[:2]
    if order == b'II':
        endian = '<'
    elif order == b'MM':
        endian = '>'
    else:
        raise MpfError(f'MPF byte order {order!r} is neither II nor MM')
    if _u16(tiff, 2, endian) != 42:
        raise MpfError('MPF TIFF magic is not 42')
    ifd = _u32(tiff, 4, endian)
    if ifd + 2 > len(tiff):
        raise MpfError(f'MPF IFD offset {ifd} outside TIFF block ({len(tiff)} bytes)')
    count = _u16(tiff, ifd, endian)
    if ifd + 2 + count * 12 + 4 > len(tiff):
        raise MpfError(f'MPF IFD declares {count} entries but block is {len(tiff)} bytes')
    tags = {}
    for idx in range(count):
        pos = ifd + 2 + idx * 12
        tag, typ = struct.unpack_from(endian + 'HH', tiff, pos)
        num = _u32(tiff, pos + 4, endian)
        tags[tag] = (typ, num, pos)
    if TAG_MPF_IMAGES not in tags or TAG_MPF_ENTRY not in tags:
        raise MpfError('MPF IFD lacks NumberOfImages or MPEntry tag')
    version = b''
    if TAG_MPF_VERSION in tags:
        typ, num, pos = tags[TAG_MPF_VERSION]
        if num <= 4:
            version = tiff[pos + 8:pos + 8 + num]
        else:
            start = _u32(tiff, pos + 8, endian)
            version = tiff[start:start + num]
    typ, num, pos = tags[TAG_MPF_IMAGES]
    if typ not in (3, 4) or num < 1:
        raise MpfError('MPF NumberOfImages has unexpected type')
    n_images = _u16(tiff, pos + 8, endian) if typ == 3 else _u32(tiff, pos + 8, endian)
    if not 1 <= n_images <= 1024:
        raise MpfError(f'MPF NumberOfImages={n_images} is out of range')
    typ, num, pos = tags[TAG_MPF_ENTRY]
    if typ != 7:
        raise MpfError(f'MPF MPEntry type {typ} is not UNDEFINED')
    total = MPF_ENTRY_SIZE * n_images
    if num < total:
        raise MpfError(f'MPF MPEntry declares {num} bytes, needs {total}')
    if num <= 4:
        raise MpfError('MPF MPEntry too small to be inline')
    entry_pos = _u32(tiff, pos + 8, endian)
    if entry_pos + total > len(tiff):
        raise MpfError(f'MPF MPEntry at {entry_pos} (+{total}) outside block ({len(tiff)} bytes)')
    entries = []
    physical = num // MPF_ENTRY_SIZE
    for idx in range(physical):
        attr, size, offset, dep1, dep2 = struct.unpack_from(endian + 'LLLHH', tiff, entry_pos + idx * MPF_ENTRY_SIZE)
        entries.append((attr, size, offset, dep1, dep2))
    tiff_end = ifd + 2 + count * 12 + 4
    for typ, num, pos in tags.values():
        unit = _TIFF_TYPE_SIZE.get(typ)
        if unit is None or num * unit <= 4:
            continue
        start = _u32(tiff, pos + 8, endian)
        tiff_end = max(tiff_end, start + num * unit)
    if tiff_end > len(tiff):
        raise MpfError(f'MPF values reach offset {tiff_end}, block is {len(tiff)} bytes')
    return Mpf(tiff[:tiff_end], endian, entries, entry_pos, version, n_images)

def _patch_mpf(mpf: Mpf, entries) -> bytes:
    out = bytearray(mpf.tiff)
    for idx, (attr, size, offset, dep1, dep2) in enumerate(entries):
        struct.pack_into(mpf.endian + 'LLLHH', out, mpf.entry_pos + idx * MPF_ENTRY_SIZE, attr, size, offset, dep1, dep2)
    return bytes(out)

def _walk(data: bytes):
    n = len(data)
    if not data.startswith(b'\xff\xd8'):
        raise JpegStructureError(f"no SOI marker: first bytes are {data[:4].hex() or '<empty>'}, not a JPEG")
    items = []
    i = 2
    while True:
        if i >= n:
            raise JpegStructureError(f'unexpected end of file at offset {i}')
        if data[i] != 255:
            raise JpegStructureError(f'stray byte 0x{data[i]:02x} at offset {i}: marker expected')
        k = i
        while k < n and data[k] == 255:
            k += 1
        if k >= n:
            raise JpegStructureError('file ends inside marker')
        marker = data[k]
        if marker == 217:
            items.append({'marker': marker, 'start': i, 'end': k + 1, 'body': b''})
            return (items, k + 1)
        if marker in _STANDALONE:
            items.append({'marker': marker, 'start': i, 'end': k + 1, 'body': b''})
            i = k + 1
            continue
        if k + 3 > n:
            raise JpegStructureError(f'truncated segment header at offset {k}')
        length = int.from_bytes(data[k + 1:k + 3], 'big')
        if length < 2:
            raise JpegStructureError(f'invalid segment length {length} at offset {k}')
        seg_end = k + 1 + length
        if seg_end > n:
            raise JpegStructureError(f'truncated segment 0xFF{marker:02X}: needs {seg_end - k} bytes, only {n - k} left')
        items.append({'marker': marker, 'start': i, 'end': seg_end, 'body': data[k + 3:seg_end]})
        if marker == 218:
            entropy_end = _entropy_end(data, seg_end)
            items.append({'marker': None, 'start': seg_end, 'end': entropy_end, 'body': b''})
            i = entropy_end
            continue
        i = seg_end

def _entropy_end(data: bytes, pos: int) -> int:
    n = len(data)
    while pos < n:
        idx = data.find(b'\xff', pos)
        if idx < 0 or idx + 1 >= n:
            raise JpegStructureError('image data truncated: EOI marker (FFD9) not found at end of file')
        nxt = data[idx + 1]
        if nxt == 0 or 208 <= nxt <= 215:
            pos = idx + 2
            continue
        if nxt == 255:
            pos = idx + 1
            continue
        return idx
    raise JpegStructureError('image data truncated: EOI marker (FFD9) not found at end of file')

def _skip_trailing(data: bytes, pos: int) -> int:
    while pos < len(data) and data[pos] in _TRAILING:
        pos += 1
    return pos

def _frame_extent(data: bytes, start: int) -> int | None:
    if data[start:start + 2] != b'\xff\xd8':
        return None
    try:
        _, rel = _walk(data[start:])
    except JpegStructureError:
        return None
    return start + rel

def _frame_at(data: bytes, start: int, size: int):
    if start <= 0 or start + 2 > len(data):
        return (None, None)
    if data[start:start + 2] != b'\xff\xd8':
        return (None, None)
    if size and start + size <= len(data):
        chunk = data[start:start + size]
        if chunk.rstrip(_TRAILING).endswith(b'\xff\xd9'):
            end = _frame_extent(data, start)
            if end is not None and end - start == size:
                return (chunk, start + size)
    end = _frame_extent(data, start)
    if end is None:
        return (None, None)
    return (data[start:end], end)

def _validate_trailing(data: bytes, eoi_end: int) -> list[tuple[int, int]]:
    frames = []
    pos = _skip_trailing(data, eoi_end)
    while pos < len(data):
        if data[pos:pos + 2] != b'\xff\xd8':
            raise JpegStructureError(f'stray data after EOI at offset {pos}: no SOI of an additional frame')
        end = _frame_extent(data, pos)
        if end is None:
            raise JpegStructureError(f'additional frame at offset {pos} is not a complete JPEG')
        frames.append((pos, end))
        pos = _skip_trailing(data, end)
    return frames

def scan_jpeg(data: bytes) -> tuple[bytes | None, bytes | None]:
    if not data.startswith(b'\xff\xd8'):
        raise JpegStructureError(f"no SOI marker: first bytes are {data[:4].hex() or '<empty>'}, not a JPEG")
    items, eoi_end = _walk(data)
    if not any((item['marker'] in _SOF for item in items)):
        raise JpegStructureError('no SOF marker: image parameters missing')
    if not any((item['marker'] == 218 for item in items)):
        raise JpegStructureError('no SOS marker: image data missing')
    _validate_trailing(data, eoi_end)
    return _first_meta_blocks(items)

def _first_meta_blocks(items):
    exif_block = None
    xmp_block = None
    for item in items:
        if item['marker'] != 225:
            continue
        body = item['body']
        if exif_block is None and body.startswith(EXIF_SIG):
            exif_block = body[len(EXIF_SIG):]
        elif xmp_block is None and body.startswith(XMP_SIG):
            xmp_block = body[len(XMP_SIG):]
    return (exif_block, xmp_block)

def scan_jpeg_frames(data: bytes) -> list[tuple[bytes | None, bytes | None]]:
    items, eoi_end = _walk(data)
    frames = [_first_meta_blocks(items)]
    for start, end in _validate_trailing(data, eoi_end):
        try:
            sub_items, _ = _walk(data[start:end])
        except JpegStructureError:
            continue
        frames.append(_first_meta_blocks(sub_items))
    return frames

def _segment_label(marker: int, body: bytes) -> str:
    if marker == 254:
        return 'COM'
    if marker == 225 and body.startswith(EXIF_SIG):
        return 'APP1/EXIF'
    if marker == 225 and body.startswith(XMP_SIG):
        return 'APP1/XMP'
    if marker == 225:
        return 'APP1'
    if marker == 226 and body.startswith(MPF_SIG):
        return 'APP2/MPF'
    if marker == 226 and body.startswith(ICC_SIG):
        return 'APP2/ICC'
    if marker == 237:
        return 'APP13/IPTC'
    return f'APP{marker - 224}'

def _frame_size(data: bytes) -> tuple[int, int] | None:
    n = len(data)
    i = 2
    while i + 3 < n:
        if data[i] != 255:
            return None
        k = i
        while k < n and data[k] == 255:
            k += 1
        if k >= n:
            return None
        marker = data[k]
        if marker in _STANDALONE:
            i = k + 1
            continue
        length = int.from_bytes(data[k + 1:k + 3], 'big')
        if length < 2:
            return None
        if marker in _SOF and k + 1 + length <= n:
            body = data[k + 3:k + 1 + length]
            if len(body) >= 5:
                return (int.from_bytes(body[3:5], 'big'), int.from_bytes(body[1:3], 'big'))
            return None
        if marker == 218:
            return None
        i = k + 1 + length
    return None

def _split_range(start: int, end: int, edits) -> list[tuple[int, int, dict | None]]:
    cuts = []
    for pos in sorted(edits):
        if start <= pos < end:
            cut_end = min(edits[pos]['end'], end)
            cuts.append((pos, cut_end, edits[pos]))
    parts = []
    cursor = start
    for pos, cut_end, edit in cuts:
        if pos < cursor:
            continue
        if pos > cursor:
            parts.append((cursor, pos, None))
        parts.append((pos, cut_end, edit))
        cursor = cut_end
    if cursor < end:
        parts.append((cursor, end, None))
    return parts

def _collect_edits(data, items, eoi_end, mpf, mpf_item, depth):
    edits: dict[int, dict] = {}
    removed: list[str] = []
    warnings: list[str] = []
    frames: dict[int, int] = {}
    unresolved: dict[int, int] = {}
    tiff_range = None
    if mpf is not None:
        tiff_abs = mpf_item['start'] + 4 + len(MPF_SIG)
        tiff_range = (tiff_abs, tiff_abs + len(mpf.tiff))
        edits[tiff_abs] = {'end': tiff_abs + len(mpf.tiff), 'data': mpf.tiff, 'kind': 'tiff'}
        for idx in range(1, len(mpf.entries)):
            attr, size, offset, dep1, dep2 = mpf.entries[idx]
            abs_start = tiff_abs + offset
            blob, abs_end = _frame_at(data, abs_start, size)
            if blob is None:
                unresolved[idx] = abs_start
                continue
            if abs_start in edits:
                continue
            try:
                cleaned, sub_removed, sub_warnings = _strip(blob, depth + 1)
            except (_MpfUnreadable, JpegStructureError) as exc:
                warnings.append(f'{WARN_CLEAN_PARTIAL}: кадр MPF #{idx + 1} не очищен: {exc}')
                continue
            edits[abs_start] = {'end': abs_end, 'data': cleaned, 'kind': 'bytes'}
            frames[idx] = abs_start
            removed.extend((f'кадр {idx + 1}: {name}' for name in sub_removed))
            warnings.extend(sub_warnings)
    trailing: list[int] = []
    pos = _skip_trailing(data, eoi_end)
    while pos < len(data):
        if pos in edits:
            trailing.append(pos)
            pos = _skip_trailing(data, edits[pos]['end'])
            continue
        end = _frame_extent(data, pos)
        if end is None:
            warnings.append(f'{WARN_CLEAN_PARTIAL}: после EOI есть данные, не являющиеся целым JPEG (смещение {pos}, {len(data) - pos} байт) — оставлены как есть')
            break
        try:
            cleaned, sub_removed, sub_warnings = _strip(data[pos:end], depth + 1)
        except (_MpfUnreadable, JpegStructureError) as exc:
            warnings.append(f'{WARN_CLEAN_PARTIAL}: дополнительный кадр по смещению {pos} не очищен: {exc}')
            break
        edits[pos] = {'end': end, 'data': cleaned, 'kind': 'bytes'}
        trailing.append(pos)
        removed.extend((f'кадр +{pos}: {name}' for name in sub_removed))
        warnings.extend(sub_warnings)
        pos = _skip_trailing(data, end)
    if mpf is not None:
        claimed = set(frames.values())
        spare = [start for start in trailing if start not in claimed]
        pending = [idx for idx in sorted(unresolved) if idx not in frames]
        for idx, start in zip(pending, spare):
            frames[idx] = start
            warnings.append(f'mpf_offset_repaired: кадр MPF #{idx + 1}: смещение {unresolved[idx]} не подтверждено, кадр найден после EOI на смещении {start}; указатель пересчитан')
            unresolved.pop(idx, None)
        for idx, abs_start in sorted(unresolved.items()):
            warnings.append(f'{WARN_CLEAN_PARTIAL}: кадр MPF #{idx + 1} не найден по смещению {abs_start} ({mpf.entries[idx][1]} байт) — оставлен как есть')
    return (edits, removed, warnings, frames, tiff_range)

def _strip(data: bytes, depth: int=0):
    if depth > MAX_NESTED_DEPTH:
        raise _MpfUnreadable('слишком глубокая вложенность кадров (MPF в MPF)')
    items, eoi_end = _walk(data)
    mpf = None
    mpf_item = None
    for item in items:
        if item['marker'] == 226 and item['body'].startswith(MPF_SIG):
            try:
                mpf = parse_mpf(item['body'][len(MPF_SIG):])
            except MpfError as exc:
                raise _MpfUnreadable(str(exc)) from exc
            mpf_item = item
            break
    edits, removed, warnings, frames, tiff_range = _collect_edits(data, items, eoi_end, mpf, mpf_item, depth)
    pieces: list[dict] = []
    pieces.append({'start': 0, 'end': 2, 'data': data[:2], 'kind': 'bytes'})
    for item in items:
        if item['marker'] in _STRIPPED_APP or item['marker'] == 254:
            removed.append(_segment_label(item['marker'], item['body']))
            continue
        for start, end, edit in _split_range(item['start'], item['end'], edits):
            if edit is None:
                if end > start:
                    pieces.append({'start': start, 'end': end, 'data': data[start:end], 'kind': 'bytes'})
            else:
                pieces.append({'start': start, 'end': end, 'data': edit['data'], 'kind': edit['kind']})
    pos = eoi_end
    while pos < len(data):
        nxt = _skip_trailing(data, pos)
        if nxt > pos:
            pieces.append({'start': pos, 'end': nxt, 'data': data[pos:nxt], 'kind': 'bytes'})
            pos = nxt
            continue
        edit = edits.get(pos)
        if edit is not None:
            pieces.append({'start': pos, 'end': edit['end'], 'data': edit['data'], 'kind': edit['kind']})
            pos = edit['end']
            continue
        pieces.append({'start': pos, 'end': len(data), 'data': data[pos:], 'kind': 'bytes'})
        pos = len(data)
    owners = {}
    for item in items:
        if item['marker'] is None or item['marker'] in _STANDALONE:
            continue
        owners[item['start']] = item
    for piece in pieces:
        owner = owners.get(piece['start'])
        if owner is None:
            continue
        total = sum((len(other['data']) for other in pieces if owner['start'] <= other['start'] < owner['end']))
        if total == owner['end'] - owner['start']:
            continue
        if total - 2 > 65535:
            raise JpegStructureError('segment length overflow after cleaning')
        piece['data'] = piece['data'][:2] + struct.pack('>H', total - 2) + piece['data'][4:]
    new_pos = 0
    new_start_of: dict[int, int] = {}
    mp_abs_new = None
    main_len_new = 0
    for piece in pieces:
        piece['new_start'] = new_pos
        new_start_of[piece['start']] = new_pos
        new_pos += len(piece['data'])
        if piece['kind'] == 'tiff':
            mp_abs_new = piece['new_start']
        if piece['start'] < eoi_end:
            main_len_new = new_pos
    if mpf is not None and tiff_range is not None:
        total_len = new_pos
        entries_new = []
        for idx, entry in enumerate(mpf.entries):
            attr, size, offset, dep1, dep2 = entry
            if idx == 0:
                if size == eoi_end:
                    size = main_len_new
                elif size == len(data):
                    size = total_len
                entries_new.append((attr, size, offset, dep1, dep2))
                continue
            target = frames.get(idx)
            if target is None or target not in new_start_of or mp_abs_new is None:
                entries_new.append((attr, size, offset, dep1, dep2))
                continue
            new_size = len(edits[target]['data'])
            new_offset = new_start_of[target] - mp_abs_new
            if new_offset <= 0:
                entries_new.append((attr, size, offset, dep1, dep2))
                continue
            entries_new.append((attr, new_size, new_offset, dep1, dep2))
        patched = _patch_mpf(mpf, entries_new)
        if len(patched) != len(mpf.tiff):
            raise _MpfUnreadable('размер MPF-таблицы изменился при пересчёте смещений')
        for piece in pieces:
            if piece['kind'] == 'tiff':
                piece['data'] = patched
    return (b''.join((piece['data'] for piece in pieces)), removed, warnings)

def _has_trailing(data: bytes) -> bool:
    try:
        _, eoi_end = _walk(data)
    except JpegStructureError:
        return False
    return _skip_trailing(data, eoi_end) < len(data)

def strip_metadata_segments(data: bytes) -> tuple[bytes, list[str], list[str]]:
    scan_jpeg(data)
    try:
        return _strip(data, 0)
    except _MpfUnreadable as exc:
        if _has_trailing(data):
            return (data, [], [f'{WARN_CLEAN_PARTIAL}: MPF не разобран ({exc}); файл не изменён, APP2/MPF и дополнительный кадр оставлены как есть'])
        items, _ = _walk(data)
        mpf_found = any((item['marker'] == 226 and item['body'].startswith(MPF_SIG) for item in items))
        if not mpf_found:
            return (data, [], [])
        out, removed, warnings = _strip_mpf_ignored(data, items)
        warnings.append(f'{WARN_CLEAN_PARTIAL}: MPF не разобран ({exc}); сегмент APP2/MPF удалён, дополнительных кадров в файле нет')
        return (out, removed, warnings)

def _strip_mpf_ignored(data: bytes, items):
    removed = []
    chunks = [data[:2]]
    for item in items:
        if item['marker'] in _STRIPPED_APP or item['marker'] == 254 or (item['marker'] == 226 and item['body'].startswith(MPF_SIG)):
            removed.append(_segment_label(item['marker'], item['body']))
            continue
        chunks.append(data[item['start']:item['end']])
    _, eoi_end = _walk(data)
    chunks.append(data[eoi_end:])
    return (b''.join(chunks), removed, [])

def _atomic_write(out_path: str, payload: bytes, mode_from: str | None=None) -> None:
    directory = os.path.dirname(os.path.abspath(out_path)) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.clean-', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        if mode_from is not None:
            try:
                os.chmod(tmp, os.stat(mode_from).st_mode & 511)
            except OSError:
                pass
        os.replace(tmp, out_path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

def _exif_gps(ex: exif_mod.Exif) -> tuple[str | None, str | None]:
    lat = ex.get(GPS_LAT, exif_mod.IFD_GPS)
    lon = ex.get(GPS_LON, exif_mod.IFD_GPS)
    if not lat or not lon:
        return (None, None)
    text = exif_mod.format_gps(lat, ex.text(GPS_LAT_REF, exif_mod.IFD_GPS), lon, ex.text(GPS_LON_REF, exif_mod.IFD_GPS), ex.get(GPS_ALT, exif_mod.IFD_GPS), ex.get(GPS_ALT_REF, exif_mod.IFD_GPS))
    lat_dec = exif_mod.dms_to_decimal(lat)
    lon_dec = exif_mod.dms_to_decimal(lon)
    token = f'{lat_dec:.7f},{lon_dec:.7f}' if lat_dec is not None and lon_dec is not None else None
    return (text, token)

def _xmp_gps(xp: xmp_mod.XmpPackage) -> tuple[str | None, str | None]:
    lat_raw = xp.text('exif', 'GPSLatitude')
    lon_raw = xp.text('exif', 'GPSLongitude')
    if not lat_raw or not lon_raw:
        return (None, None)
    lat = exif_mod.parse_xmp_coord(lat_raw)
    lon = exif_mod.parse_xmp_coord(lon_raw)
    if not lat or not lon:
        return (None, None)
    text = f'{lat[1]}, {lon[1]}'
    alt = xp.text('exif', 'GPSAltitude')
    if alt:
        text += f', {alt}'
    return (text, f'{lat[0]:.7f},{lon[0]:.7f}')

def _exif_text(c: FieldCollector, key: str, ex: exif_mod.Exif, tag: int, ifd: str=exif_mod.IFD0, source: str='EXIF') -> None:
    text = ex.text(tag, ifd)
    if text is None and ex.get(tag, ifd) is not None:
        c.add(key, '', source)
        return
    c.add(key, text, source)

def _xmp_text(c: FieldCollector, key: str, xp: xmp_mod.XmpPackage, prefix: str, name: str, source: str='XMP') -> None:
    text = xp.text(prefix, name)
    if text is None and xp.has(prefix, name):
        c.add(key, '', source)
        return
    c.add(key, text, source)

def collect_fields(ex: exif_mod.Exif | None, xp: xmp_mod.XmpPackage | None, fmt: str=contract.FORMAT_JPEG, collector: FieldCollector | None=None, exif_source: str='EXIF', xmp_source: str='XMP') -> FieldCollector:
    c = collector if collector is not None else FieldCollector(fmt)
    if ex:
        _exif_text(c, 'author', ex, TAG_ARTIST, source=exif_source)
        _exif_text(c, 'software', ex, TAG_SOFTWARE, source=exif_source)
        gps_text, gps_token = _exif_gps(ex)
        c.add('gps', gps_text, exif_source, token=gps_token)
        taken = ex.text(TAG_DT_ORIGINAL, exif_mod.IFD_EXIF) or ex.text(TAG_DT_DIGITIZED, exif_mod.IFD_EXIF)
        c.add_date('date_taken', taken, exif_source)
        c.add_date('date_modified', ex.text(TAG_DATETIME), exif_source)
        _exif_text(c, 'device_make', ex, TAG_MAKE, source=exif_source)
        _exif_text(c, 'device_model', ex, TAG_MODEL, source=exif_source)
        _exif_text(c, 'serial', ex, TAG_BODY_SERIAL, exif_mod.IFD_EXIF, source=exif_source)
        _exif_text(c, 'copyright', ex, TAG_COPYRIGHT, source=exif_source)
        _exif_text(c, 'description', ex, TAG_DESC, source=exif_source)
        for warning in ex.warnings:
            c.note(warning)
    if xp:
        _xmp_text(c, 'author', xp, 'dc', 'creator', source=xmp_source)
        _xmp_text(c, 'software', xp, 'xmp', 'CreatorTool', source=xmp_source)
        gps_text, gps_token = _xmp_gps(xp)
        c.add('gps', gps_text, xmp_source, token=gps_token)
        c.add_date('date_taken', xp.text('xmp', 'CreateDate') or xp.text('dcterms', 'created') or xp.text('exif', 'DateTimeOriginal'), xmp_source)
        c.add_date('date_modified', xp.text('xmp', 'ModifyDate') or xp.text('dcterms', 'modified'), xmp_source)
        _xmp_text(c, 'device_make', xp, 'tiff', 'Make', source=xmp_source)
        _xmp_text(c, 'device_model', xp, 'tiff', 'Model', source=xmp_source)
        _xmp_text(c, 'serial', xp, 'exif', 'BodySerialNumber', source=xmp_source)
        _xmp_text(c, 'copyright', xp, 'dc', 'rights', source=xmp_source)
        _xmp_text(c, 'description', xp, 'dc', 'description', source=xmp_source)
        c.add('xmp_history', xp.history(), xmp_source)
    return c

@register
class JpegHandler(BaseHandler):
    format = contract.FORMAT_JPEG
    extensions = ('.jpg', '.jpeg', '.jpe', '.jfif')

    def _collector(self, path: str) -> FieldCollector:
        with open(path, 'rb') as fh:
            data = fh.read()
        frames = scan_jpeg_frames(data)
        notes: list[str] = []
        ex: exif_mod.Exif | None = None
        xp: xmp_mod.XmpPackage | None = None
        exif_block, xmp_block = frames[0]
        if exif_block is not None:
            try:
                ex = exif_mod.parse_exif_block(exif_block)
            except exif_mod.ExifError as exc:
                notes.append(f'exif_parse_failed: {exc}')
        if xmp_block is not None:
            try:
                xp = xmp_mod.parse_xmp(xmp_block)
            except xmp_mod.XmpError as exc:
                notes.append(f'xmp_parse_failed: {exc}')
        collector = collect_fields(ex, xp, self.format)
        for index in range(1, len(frames)):
            frame_exif, frame_xmp = frames[index]
            fex = None
            fxp = None
            if frame_exif is not None:
                try:
                    fex = exif_mod.parse_exif_block(frame_exif)
                except exif_mod.ExifError as exc:
                    notes.append(f'exif_parse_failed (кадр {index + 1}): {exc}')
            if frame_xmp is not None:
                try:
                    fxp = xmp_mod.parse_xmp(frame_xmp)
                except xmp_mod.XmpError as exc:
                    notes.append(f'xmp_parse_failed (кадр {index + 1}): {exc}')
            collect_fields(fex, fxp, self.format, collector=collector, exif_source=f'EXIF/кадр {index + 1}', xmp_source=f'XMP/кадр {index + 1}')
        for note in notes:
            collector.note(note)
        return collector

    def _extract(self, path: str):
        collector = self._collector(path)
        return (collector.fields(), collector.warnings)

    def _clean(self, path: str, out_path=None):
        collector = self._collector(path)
        before = {item['key']: item for item in collector.fields()}
        warnings = list(collector.warnings)
        if out_path is None:
            warnings.append(f'{WARN_CLEAN_NO_OUT}: out_path не передан, очищенный файл не создан')
            return (collector.fields(), warnings)
        out = os.fspath(out_path)
        if os.path.abspath(out) == os.path.abspath(os.fspath(path)):
            raise ValueError('out_path совпадает с исходным файлом: оригинал не перезаписывается')
        with open(path, 'rb') as fh:
            data = fh.read()
        cleaned, removed, strip_warnings = strip_metadata_segments(data)
        for warning in strip_warnings:
            if warning not in warnings:
                warnings.append(warning)
        size_before = _frame_size(data)
        size_after = _frame_size(cleaned)
        if size_before is not None and size_after is not None and (size_before != size_after):
            raise JpegStructureError(f'frame size changed by clean: {size_before} -> {size_after}')
        _atomic_write(out, cleaned, mode_from=path)
        try:
            after = {item['key']: item for item in self._collector(out).fields()}
        except JpegStructureError as exc:
            try:
                os.unlink(out)
            except OSError:
                pass
            raise JpegStructureError(f'cleaned output is not a valid JPEG: {exc}') from exc
        fields = []
        still_present: list[str] = []
        for key, label in contract.fields_for(self.format):
            had = key in before
            has = key in after
            if had and has:
                fields.append(contract.field(key, label, contract.FOUND, after[key]['value']))
                still_present.append(key)
            elif had:
                fields.append(contract.field(key, label, contract.REMOVED, None, old_value=before[key]['value']))
            elif has:
                fields.append(contract.field(key, label, contract.FOUND, after[key]['value']))
                still_present.append(f'{key}(появилось после очистки)')
            else:
                fields.append(contract.field(key, label, contract.NOT_FOUND, None))
        if still_present:
            warnings.append(f"{WARN_CLEAN_PARTIAL}: после очистки в файле остались целевые поля {', '.join(still_present)}; вырезано сегментов: {(', '.join(removed) if removed else 'нет')}")
        return (fields, warnings)
