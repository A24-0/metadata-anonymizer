# -*- coding: utf-8 -*-
"""Фактическая проверка команд, которые попали в CHECKKLIST.md."""
import os
import subprocess

TD = os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata")
REF = os.path.join(TD, "_ref_cleaned")
ACC = os.path.dirname(os.path.abspath(__file__))
EX = "/opt/homebrew/bin/exiftool"
PY = "/usr/local/bin/python3"


def sh(label, cmd, show=600):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print(f"\n=== {label}\n$ {cmd}\nrc={r.returncode}")
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    print("out:", (out[:show] if out else "<пусто>"))
    if err:
        print("err:", err[:300])
    return r


sh("A1 ref/01 целевые EXIF",
   f"{EX} -a -G1 -s -Artist -Copyright -ImageDescription -XPComment -Make -Model -Software "
   f"-SerialNumber -LensModel -DateTimeOriginal -CreateDate -ModifyDate {REF}/01_jpg_full.jpg")
sh("A1 ref/08a+08b Artist",
   f"{EX} -a -G1 -s -Artist {REF}/08a_jpg_empty_artist.jpg {REF}/08b_jpg_space_artist.jpg")
sh("A2 ref/03 PNG чанки",
   f"{EX} -a -G1 -s -PNG:all {REF}/03_png_text.png | grep -Ei "
   "'author|copyright|description|software|comment|disclaimer|warning|title|source|creation'")
sh("A3 ref/01 XMP",
   f"{EX} -a -G1 -s -XMP:all {REF}/01_jpg_full.jpg")
sh("A4 ref/09 GPS",
   f"{EX} -a -G1 -s -GPS:all -XMP-exif:all -Composite:GPSLatitude -Composite:GPSLongitude "
   f"-Composite:GPSPosition -Composite:GPSAltitude -Composite:GPSDateTime {REF}/09_jpg_gps_two_places.jpg")
sh("A4 grep GPS/H/H",
   f"{EX} -a -G1 -s {REF}/09_jpg_gps_two_places.jpg | grep -Ei 'GPS|lat|long'")
sh("A5 ref/10 всё кроме служебного",
   f"{EX} -a -G1 -s {REF}/10_jpg_xmp_only.jpg | grep -Ev '^\\[(System|ExifTool|File|JFIF|Composite)\\]'")
sh("A6 ref/05 PDF:all",
   f"{EX} -a -G1 -s -PDF:all {REF}/05_pdf_full.pdf")
sh("A6 ref/07 PDF:all",
   f"{EX} -a -G1 -s -PDF:all {REF}/07_pdf_embedded.pdf")
sh("A7 ref/05 XMP",
   f"{EX} -a -G1 -s -XMP:all {REF}/05_pdf_full.pdf")
sh("A7 /Metadata",
   f"{PY} -c \"import pikepdf,sys;d=pikepdf.open(sys.argv[1]);print('/Metadata' in d.Root)\" {REF}/05_pdf_full.pdf")
sh("B2 pypdf pages/text",
   f"{PY} -c \"import pypdf,sys;r=pypdf.PdfReader(sys.argv[1]);t=''.join((p.extract_text() or '') for p in r.pages);print(len(r.pages), len(t))\" {REF}/05_pdf_full.pdf")
sh("C1 вложения",
   f"{PY} -c \"import pikepdf,sys;d=pikepdf.open(sys.argv[1]);print({{k:len(bytes(d.attachments[k].get_file().read_bytes())) for k in d.attachments}})\" {REF}/07_pdf_embedded.pdf")
sh("C3 /Names",
   f"{PY} -c \"import pikepdf,sys;d=pikepdf.open(sys.argv[1]);n=d.Root.get('/Names');print('EmbeddedFiles' if (n is not None and '/EmbeddedFiles' in n) else 'НЕТ')\" {REF}/07_pdf_embedded.pdf")
sh("D1 Error пустого",
   f"{EX} -a -G1 -s -j {TD}/14_empty.jpg | {PY} -c \"import json,sys;d=json.load(sys.stdin)[0];print(d.get('Error'))\"")
sh("D2 -all= на обрезанном",
   f"{EX} -all= -o /tmp/tr_verify.jpg {TD}/15_truncated.jpg")
sh("D2 Pillow на обрезанном",
   f"{PY} -c \"from PIL import Image;Image.open('{TD}/15_truncated.jpg').load()\"")
sh("D4 FileType подмены",
   f"{EX} -a -G1 -s -FileType {ACC}/selftest/e_pdf_as_jpg/05_pdf_full.jpg")
sh("E1 ref/02 прочие теги",
   f"{EX} -a -G1 -s {REF}/02_jpg_clean.jpg | grep -Ev '^\\[(System|ExifTool|File|JFIF|Composite)\\]'")
sh("0 версии библиотек",
   f"{PY} -c 'import pypdf,pikepdf,pymupdf,PIL;print(pypdf.__version__,pikepdf.__version__,pymupdf.__version__,PIL.__version__)'")
sh("0 md5 набора",
   f"(cd {TD} && md5 -q *.jpg *.png *.pdf | head -20) ; (cd {TD} && md5 -r *.jpg *.png *.pdf)")
