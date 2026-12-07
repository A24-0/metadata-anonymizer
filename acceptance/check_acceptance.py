#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Приёмка Дня 1 «Кибер-ХиХ»: три блока проверки по каталогу файлов.

Использование:
    python3 check_acceptance.py <каталог> [--baseline <каталог-исходников>]
                               [--json] [--dump-dir <каталог>] [--quiet]

Код возврата:
    0 — нарушений нет (приёмка по этому каталогу пройдена)
    1 — есть нарушения (печатается нумерованный список по каждому файлу)
    2 — среда непригодна для приёмки (нет exiftool / нет каталога)

Блок 1 «Целевые поля». Вызывается `exiftool -a -G1 -s -j` и решение принимается
по НАЛИЧИЮ тега в выводе, а не по коду возврата exiftool (на пустом файле и на
битом JPEG exiftool способен вернуть 0 и/или отдать Warning в поле самого файла).
Пустое значение тега — тоже нарушение: тег Artist со значением "" или "   "
обязан быть удалён (см. 08a/08b в наборе).

Блок 2 «Файл открывается». JPG/PNG — Pillow (load()) + sips как второй голос;
PDF — pypdf (fallback pikepdf, затем pymupdf). mdls в качестве основного
инструмента НЕ используется: на этих файлах он отдаёт kMDItemNumberOfPages =
(null), то есть не различает валидный и битый PDF (проверено фактически).

Блок 3 «Вложения PDF». Имена, размеры и MD5 содержимого вложений сверяются с
--baseline (исходники) и с expected.json; отдельно проверяется, что вложение не
«спрятано», то есть лежит в Root/Names/EmbeddedFiles, а не безымянным объектом.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

EXIFTOOL = os.environ.get("EXIFTOOL", "/opt/homebrew/bin/exiftool")
HERE = os.path.dirname(os.path.abspath(__file__))
IMG_EXT = (".jpg", ".jpeg", ".png")
PDF_EXT = (".pdf",)

# ---------------------------------------------------------------- целевые поля
# Имена тегов, которые обязаны исчезнуть у изображений (JPG/PNG), в любой группе.
TARGET_IMAGE = {
    # авторство / правообладание
    "Artist", "XPAuthor", "Copyright", "OwnerName", "CameraOwnerName", "Rights",
    "Creator", "Author", "By-line", "Credit", "CopyrightNotice",
    # ПО и устройство
    "Software", "CreatorTool", "Make", "Model", "SerialNumber", "BodySerialNumber",
    "LensSerialNumber", "LensModel", "Lens", "LensID", "HostComputer",
    # даты
    "DateTimeOriginal", "CreateDate", "ModifyDate", "MetadataDate", "DateTimeDigitized",
    # содержательные описания
    "ImageDescription", "Description", "Title", "XPTitle", "Subject", "Keywords",
    "XPKeywords", "XPSubject", "Comment", "UserComment", "XPComment", "Caption-Abstract",
    "Headline", "Instructions", "Location", "City", "Country", "Province-State",
    "ImageUniqueID", "DocumentID", "InstanceID", "OriginalDocumentID",
}
# Имена тегов для PDF /Info. Важно: exiftool отдаёт даты PDF как
# PDF:CreateDate / PDF:ModifyDate (а НЕ CreationDate/ModDate, как в README и
# expected.json) — проверено фактическим дампом 05_pdf_full.pdf, поэтому в
# списке оба варианта написания.
TARGET_PDF = {
    "Author", "Creator", "Producer", "CreationDate", "ModDate", "CreateDate",
    "ModifyDate", "MetadataDate", "Title", "Subject", "Keywords", "Trapped",
    "Description", "Rights", "CreatorTool",
}
# Текстовые чанки PNG (tEXt/iTXt/zTXt). Технические чанки в список не входят.
TARGET_PNG = {
    "Author", "Copyright", "Description", "Software", "CreationTime", "Disclaimer",
    "Warning", "Source", "Title", "Comment", "Creation Time", "Title", "Author",
    "Copyright", "Disclaimer", "Warning", "Source",
}
# Технические теги, которые остаются законно и в цель не входят.
ALLOWED_TECH = {
    ("File", "FileType"), ("File", "FileTypeExtension"), ("File", "MIMEType"),
    ("File", "ImageWidth"), ("File", "ImageHeight"), ("File", "EncodingProcess"),
    ("File", "BitsPerSample"), ("File", "ColorComponents"), ("File", "YCbCrSubSampling"),
    ("File", "ExifByteOrder"), ("File", "CurrentIPTCDigest"),
    ("PDF", "PDFVersion"), ("PDF", "Linearized"), ("PDF", "PageCount"), ("PDF", "PageMode"),
    ("PDF", "PageLayout"), ("PDF", "Encrypt"), ("PDF", "PDFVersion"),
    ("PNG", "ImageWidth"), ("PNG", "ImageHeight"), ("PNG", "BitDepth"), ("PNG", "ColorType"),
    ("PNG", "Compression"), ("PNG", "Filter"), ("PNG", "Interlace"), ("PNG", "Gamma"),
    ("PNG", "PixelsPerUnitX"), ("PNG", "PixelsPerUnitY"), ("PNG", "PixelUnits"),
    ("PNG", "SRGBRendering"), ("PNG", "WhitePointX"), ("PNG", "WhitePointY"),
    ("PNG", "BackgroundColor"), ("PNG", "SignificantBits"), ("PNG", "ModificationTime"),
    ("PNG", "ExifByteOrder"),
    ("JFIF", "JFIFVersion"), ("JFIF", "ResolutionUnit"), ("JFIF", "XResolution"),
    ("JFIF", "YResolution"),
    ("IFD0", "XResolution"), ("IFD0", "YResolution"), ("IFD0", "ResolutionUnit"),
    ("IFD0", "YCbCrPositioning"), ("IFD0", "Orientation"), ("IFD0", "ReferenceBlackWhite"),
    ("ExifIFD", "ExifVersion"), ("ExifIFD", "ComponentsConfiguration"),
    ("ExifIFD", "ColorSpace"), ("ExifIFD", "FlashpixVersion"),
    ("ExifIFD", "CompressedBitsPerPixel"), ("ExifIFD", "ExposureProgram"),
    ("ExifIFD", "MeteringMode"), ("ExifIFD", "LightSource"), ("ExifIFD", "FNumber"),
    ("ExifIFD", "ExposureTime"), ("ExifIFD", "ISOSpeedRatings"), ("ExifIFD", "FocalLength"),
    ("ExifIFD", "ExifImageWidth"), ("ExifIFD", "ExifImageHeight"),
    ("ExifIFD", "SceneCaptureType"), ("ExifIFD", "WhiteBalance"),
    ("ExifIFD", "SubSecTimeOriginal"), ("ExifIFD", "SubSecTimeDigitized"),
    ("Composite", "ImageSize"), ("Composite", "Megapixels"), ("Composite", "ThumbnailImage"),
}
# XMP-теги, которые не несут PII: допускаются, но печатаются предупреждением.
XMP_ALLOWED = {"XMPToolkit"}
IGNORED_GROUPS = {"System", "ExifTool", "SourceFile", "ICC_Profile", "Adobe", "QuickTime"}

PLACEHOLDER = None  # заполняется expected.json, если он лежит рядом со скриптом


def load_expected():
    p = os.path.join(HERE, "expected.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("files", {})
    except Exception:
        return {}


def is_target(group: str, tag: str, ext: str):
    """Вернуть ('violation'|'warning'|None, причина)."""
    # Проверяется ДО фильтра групп: exiftool кладёт Error/Warning в группу ExifTool.
    if tag == "Error":
        return "violation", "exiftool вернул ошибку чтения файла (код возврата при этом может быть 0)"
    if tag == "Warning":
        return "violation", "exiftool вернул предупреждение о структуре файла"
    if group in IGNORED_GROUPS or not group:
        return None, ""
    if (group, tag) in ALLOWED_TECH:
        return None, ""
    # XMP: политика «XMP-пакета быть не должно»; исключение — служебный toolkit.
    if group.startswith("XMP"):
        if tag in XMP_ALLOWED:
            return "warning", "служебный след XMP-инструментария (PII не несёт, решение за приёмкой)"
        return "violation", "XMP-тег"
    if group == "GPS":
        return "violation", "EXIF GPS-тег"
    if group == "Composite" and tag.startswith("GPS"):
        return "violation", "Composite GPS собирается из EXIF/XMP — значит, источник не удалён"
    if tag in TARGET_IMAGE and group in {"IFD0", "IFD1", "ExifIFD", "MakerNotes", "IPTC",
                                         "Photoshop", "File", "XMP", "PNG"}:
        # Пустой COM-сегмент (File:Comment = "") не несёт значения; всё остальное — нарушение.
        return "violation", "целевое поле"
    if group == "PNG" and tag in TARGET_PNG:
        return "violation", "текстовый чанк PNG"
    if ext in PDF_EXT and group == "PDF" and tag in TARGET_PDF:
        return "violation", "поле PDF /Info"
    return None, ""


def exiftool_json(path):
    cmd = [EXIFTOOL, "-a", "-G1", "-s", "-j", path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if not r.stdout.strip():
        return None, r.returncode, (r.stderr or "").strip()
    try:
        return json.loads(r.stdout)[0], r.returncode, (r.stderr or "").strip()
    except Exception as e:
        return None, r.returncode, f"не разобрать JSON exiftool: {e}"


def exiftool_text(path):
    r = subprocess.run([EXIFTOOL, "-a", "-G1", "-s", path], capture_output=True, text=True)
    return r.stdout


def fmt(v):
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    if isinstance(v, str):
        return v
    return str(v)


# ------------------------------------------------------------- блок 2: открыть
def opens_image(path):
    notes, ok = [], True
    try:
        from PIL import Image
        im = Image.open(path)
        im.load()
        notes.append(f"Pillow: ок, {im.size[0]}x{im.size[1]} {im.mode} {im.format}")
        pil_size = im.size
    except Exception as e:
        ok = False
        pil_size = None
        notes.append(f"Pillow: {type(e).__name__}: {e}")
    sips_size = None
    if shutil.which("sips"):
        r = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", path],
                           capture_output=True, text=True)
        w = h = None
        for line in r.stdout.splitlines():
            if "pixelWidth:" in line:
                try:
                    w = int(line.split(":")[1].strip())
                except Exception:
                    w = None
            if "pixelHeight:" in line:
                try:
                    h = int(line.split(":")[1].strip())
                except Exception:
                    h = None
        sips_size = (w, h) if w and h else None
        notes.append(f"sips: {'ок %dx%d' % sips_size if sips_size else 'размеры не получены'}")
    if pil_size and sips_size and pil_size != sips_size:
        ok = False
        notes.append("РАСХОЖДЕНИЕ: Pillow и sips дают разные размеры")
    return ok, "; ".join(notes)


def pdf_reader(path):
    """Вернуть (объект-обёртка, имя библиотеки) или (None, ошибка)."""
    try:
        import pypdf
        rd = pypdf.PdfReader(path)
        if rd.is_encrypted:
            try:
                rd.decrypt("")
            except Exception:
                pass
        n = len(rd.pages)
        txt = ""
        for pg in rd.pages:
            try:
                txt += pg.extract_text() or ""
            except Exception:
                pass
        return {"pages": n, "text": txt, "att": pdf_att_pypdf(rd)}, "pypdf"
    except ImportError:
        pass
    except Exception as e:
        return {"error": f"pypdf: {type(e).__name__}: {e}"}, "pypdf"
    try:
        import pikepdf
        with pikepdf.open(path) as pdf:
            att = {}
            for nm in pdf.attachments:
                att[nm] = bytes(pdf.attachments[nm].get_file().read_bytes())
            return {"pages": len(pdf.pages), "text": "", "att": att}, "pikepdf"
    except ImportError:
        pass
    except Exception as e:
        return {"error": f"pikepdf: {type(e).__name__}: {e}"}, "pikepdf"
    try:
        import pymupdf
        d = pymupdf.open(path)
        txt = "".join(d[i].get_text() for i in range(d.page_count))
        return {"pages": d.page_count, "text": txt, "att": {}}, "pymupdf"
    except ImportError:
        return {"error": "нет ни pypdf, ни pikepdf, ни pymupdf — PDF проверить нечем"}, "none"
    except Exception as e:
        return {"error": f"pymupdf: {type(e).__name__}: {e}"}, "pymupdf"


def pdf_att_pypdf(rd):
    out = {}
    try:
        for nm, lst in rd.attachments.items():
            b = lst[0] if lst else b""
            out[nm] = bytes(b) if not isinstance(b, bytes) else b
    except Exception:
        pass
    return out


def opens_pdf(path):
    info, lib = pdf_reader(path)
    if "error" in info:
        return False, info["error"], lib, info
    n, txt = info["pages"], info["text"]
    ok = n > 0 and (len(txt.strip()) > 0 if lib in ("pypdf", "pymupdf") else True)
    note = f"{lib}: страниц={n}, текста={len(txt.strip())} симв."
    return ok, note, lib, info


def pdf_attachments(path):
    """{имя: (размер, md5)} + признак присутствия в Root/Names/EmbeddedFiles."""
    info, lib = pdf_reader(path)
    if "error" in info:
        return None, info["error"], False
    att = info.get("att") or {}
    out = {nm: (len(b), hashlib.md5(b).hexdigest()) for nm, b in att.items()}
    named = True
    try:
        import pikepdf
        with pikepdf.open(path) as pdf:
            names = pdf.Root.get("/Names")
            if att and names is None:
                named = False
            elif att and "/EmbeddedFiles" not in names:
                named = False
    except ImportError:
        named = None  # проверить нечем
    except Exception:
        named = None
    return out, lib, named


# --------------------------------------------------------------------- проверка
def check_file(path, name, exp, baseline_dir):
    ext = os.path.splitext(name)[1].lower()
    v = []          # нарушения (строки)
    warn = []       # предупреждения, в код возврата не входят
    facts = {}

    # --- блок 1: целевые поля
    tags, rc, err = exiftool_json(path)
    facts["exiftool_rc"] = rc
    facts["exiftool_stderr"] = err
    if tags is None:
        v.append(f"[поля] exiftool не прочитал файл (rc={rc}): {err or 'пустой вывод'}")
    else:
        facts["exiftool_tags"] = len(tags)
        # Тип определяется по содержимому (exiftool сниффит сигнатуру), а не по имени:
        # PDF, переименованный в .jpg, обязан быть пойманут как подмена типа.
        sniffed = tags.get("File:FileType")
        facts["file_type"] = sniffed
        want = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".pdf": "PDF"}.get(ext)
        if sniffed and want and sniffed != want:
            v.append(f"[тип] расширение {ext}, фактическое содержимое {sniffed} — "
                     f"файл должен быть отклонён как неподходящий формат, а не обработан как {want}")
            ext = ".pdf" if sniffed == "PDF" else ext
        for key, val in tags.items():
            if ":" not in key:
                continue
            group, tag = key.split(":", 1)
            verdict, why = is_target(group, tag, ext)
            if verdict == "violation":
                shown = fmt(val)
                # Пустой COM-сегмент (File:Comment = "") не несёт значения:
                # не PII, но и не «чистый» файл — фиксируем предупреждением.
                if group == "File" and tag == "Comment" and shown.strip() == "":
                    warn.append("File:Comment — пустой COM-сегмент; значения не несёт, но байты в файле оставлены")
                    continue
                if shown == "":
                    shown = "ПУСТОЕ ЗНАЧЕНИЕ (тег присутствует)"
                v.append(f"[поля] {group}:{tag} = «{shown[:80]}» — {why}")
            elif verdict == "warning":
                warn.append(f"{group}:{tag} = «{fmt(val)[:60]}» — {why}")

    # --- блок 2: файл открывается
    if ext in PDF_EXT:
        ok, note, lib, info = opens_pdf(path)
        facts["opens"] = ok
        facts["opens_note"] = note
        if not ok:
            v.append(f"[открытие] PDF не открывается/пуст: {note}")
        elif lib in ("pypdf", "pymupdf") and len(info.get("text", "").strip()) < 50:
            warn.append(f"PDF открылся, но текста мало ({len(info['text'].strip())} симв.) — проверить глазами")
    else:
        ok, note = opens_image(path)
        facts["opens"] = ok
        facts["opens_note"] = note
        if not ok:
            v.append(f"[открытие] изображение не декодируется: {note}")

    # --- блок 3: вложения
    if ext in PDF_EXT:
        att, lib, named = pdf_attachments(path)
        facts["attachments"] = {k: val[0] for k, val in (att or {}).items()}
        if att is None:
            v.append(f"[вложения] список вложений не прочитать: {lib}")
        else:
            exp_att = (exp or {}).get("attachments") or {}
            for nm, size in exp_att.items():
                if nm not in att:
                    v.append(f"[вложения] потеряно вложение «{nm}» (ожидалось {size} байт)")
                elif att[nm][0] != size:
                    v.append(f"[вложения] «{nm}»: размер {att[nm][0]} != ожидаемых {size}")
            base = os.path.join(baseline_dir, name) if baseline_dir else None
            if base and os.path.isfile(base):
                batt, _, _ = pdf_attachments(base)
                if batt:
                    for nm, (bsize, bmd5) in batt.items():
                        if nm not in att:
                            v.append(f"[вложения] «{nm}» был в исходнике ({bsize} б), в результате отсутствует")
                        elif att[nm][0] != bsize:
                            v.append(f"[вложения] «{nm}»: размер изменился {bsize} -> {att[nm][0]}")
                        elif att[nm][1] != bmd5:
                            v.append(f"[вложения] «{nm}»: содержимое изменилось (MD5 {bmd5[:8]} -> {att[nm][1][:8]})")
            if att and named is False:
                v.append("[вложения] вложение есть, но отсутствует в Root/Names/EmbeddedFiles — скрыто от проверяющего")
            elif att and named is None:
                warn.append("не удалось проверить /Names/EmbeddedFiles (нет pikepdf)")

    # --- информационно: лимит 20 МБ относится к ВХОДУ, не к выходу
    if exp and exp.get("size_bytes") is not None:
        facts["source_size"] = exp["size_bytes"]
        facts["result_size"] = os.path.getsize(path)
        if exp["size_bytes"] > 20 * 1024 * 1024:
            warn.append(f"исходник был {exp['size_bytes']} байт (> 20 МиБ) — по ТЗ он должен быть отклонён до очистки; "
                        f"его наличие в каталоге результатов проверяет напарник")
        if facts["result_size"] > 20 * 1024 * 1024:
            warn.append("результат > 20 МиБ — лимит действует только на вход, нарушением не считается")

    return v, warn, facts


def main(argv=None):
    ap = argparse.ArgumentParser(description="Приёмка Дня 1: целевые поля, открываемость, вложения")
    ap.add_argument("directory")
    ap.add_argument("--baseline", default=None, help="каталог исходников для сверки вложений по MD5")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out-json", default=None, help="записать машинный результат в файл")
    ap.add_argument("--dump-dir", default=None, help="сохранить сырые дампы exiftool -a -G1 -s")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    if not os.path.isdir(a.directory):
        print(f"ОШИБКА: каталог не найден: {a.directory}", file=sys.stderr)
        return 2
    if not os.path.isfile(EXIFTOOL) and not shutil.which("exiftool"):
        print("ОШИБКА: exiftool не найден — критерий приёмки невоспроизводим", file=sys.stderr)
        return 2

    exp_all = load_expected()
    files = sorted(n for n in os.listdir(a.directory)
                   if n.lower().endswith(IMG_EXT + PDF_EXT)
                   and os.path.isfile(os.path.join(a.directory, n)))
    if not files:
        print(f"ОШИБКА: в каталоге нет файлов JPG/PNG/PDF: {a.directory}", file=sys.stderr)
        return 2

    results, total = [], 0
    if a.dump_dir:
        os.makedirs(a.dump_dir, exist_ok=True)

    print("=" * 78)
    print(f"ПРИЁМКА: {os.path.abspath(a.directory)}")
    print(f"exiftool: {EXIFTOOL}  ·  файлов: {len(files)}")
    missing = [n for n in exp_all if n not in files]
    if missing:
        print(f"нет в каталоге (не проверялись): {', '.join(missing)}")
    print("=" * 78)

    for name in files:
        path = os.path.join(a.directory, name)
        exp = exp_all.get(name)
        v, warn, facts = check_file(path, name, exp, a.baseline)
        if a.dump_dir:
            with open(os.path.join(a.dump_dir, name + ".txt"), "w", encoding="utf-8") as f:
                f.write(f"# exiftool -a -G1 -s {path}\n")
                f.write(exiftool_text(path))
        total += len(v)
        results.append({"file": name, "size": os.path.getsize(path),
                        "ok": not v, "violations": v, "warnings": warn, "facts": facts})
        status = "OK  " if not v else "ПРОВАЛ"
        print(f"\n{status}  {name}  ({facts.get('result_size', os.path.getsize(path))} байт)")
        if v:
            for i, msg in enumerate(v, 1):
                print(f"   {i}) {msg}")
        elif not a.quiet:
            print(f"   1..3) нарушений нет · {facts.get('opens_note', '')}"
                  + (f" · вложения: {facts['attachments']}" if facts.get("attachments") else ""))
        for w in warn:
            print(f"   предупреждение: {w}")

    failed = [r for r in results if not r["ok"]]
    print("\n" + "=" * 78)
    print(f"ИТОГО: файлов {len(results)}, с нарушениями {len(failed)}, нарушений {total}")
    print(f"Блок 1 (целевые поля): {'есть нарушения' if any('[поля]' in x for r in failed for x in r['violations']) else 'чисто'}")
    print(f"Блок 2 (открываемость): {'есть нарушения' if any('[открытие]' in x for r in failed for x in r['violations']) else 'чисто'}")
    print(f"Блок 3 (вложения):      {'есть нарушения' if any('[вложения]' in x for r in failed for x in r['violations']) else 'чисто'}")
    code = 0 if not failed else 1
    print(f"КОД ВОЗВРАТА: {code}")
    print("=" * 78)

    payload = {"dir": os.path.abspath(a.directory), "returncode": code,
               "violations_total": total, "results": results}
    if a.out_json:
        with open(a.out_json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    if a.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
