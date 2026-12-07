# -*- coding: utf-8 -*-
"""Самопроверка чекера: он обязан ЛОВИТЬ частичную очистку и потерю вложения.

Ничего в kiber_testdata не меняется: всё копируется в selftest/.
"""
import os
import shutil
import subprocess

SRC = os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata")
HERE = os.path.dirname(os.path.abspath(__file__))
ST = os.path.join(HERE, "selftest")
CHECK = os.path.join(HERE, "check_acceptance.py")
PY = "/usr/local/bin/python3"
EX = "/opt/homebrew/bin/exiftool"

shutil.rmtree(ST + "_tmp", ignore_errors=True)
os.makedirs(ST + "_tmp", exist_ok=True)
os.makedirs(ST, exist_ok=True)

# A. частичная очистка: удалён только EXIF, XMP оставлен
a = os.path.join(ST, "a_exif_only")
os.makedirs(a)
shutil.copy(os.path.join(SRC, "01_jpg_full.jpg"), os.path.join(a, "01_jpg_full.jpg"))
r = subprocess.run([EX, "-q", "-q", "-overwrite_original", "-EXIF:all=", os.path.join(a, "01_jpg_full.jpg")],
                   capture_output=True, text=True)
print("A: exiftool rc=", r.returncode, r.stderr.strip()[:200])

# B. полная очистка той же копии (контроль: чекер не должен ругаться на чистом файле)
b = os.path.join(ST, "b_full_clean")
os.makedirs(b)
shutil.copy(os.path.join(SRC, "01_jpg_full.jpg"), os.path.join(b, "01_jpg_full.jpg"))
r2 = subprocess.run([EX, "-q", "-q", "-overwrite_original", "-all=", os.path.join(b, "01_jpg_full.jpg")],
                    capture_output=True, text=True)
print("B: exiftool rc=", r2.returncode, r2.stderr.strip()[:200])

# C. вложение вычищено из PDF (имитация регресса пересборки)
c = os.path.join(ST, "c_att_lost")
os.makedirs(c)
p = os.path.join(c, "07_pdf_embedded.pdf")
shutil.copy(os.path.join(SRC, "_ref_cleaned", "07_pdf_embedded.pdf"), p)
import pikepdf
with pikepdf.open(p, allow_overwriting_input=True) as pdf:
    del pdf.Root["/Names"]
    pdf.save(p)

for name in ("a_exif_only", "b_full_clean", "c_att_lost"):
    d = os.path.join(ST, name)
    print("\n" + "#" * 70)
    print("### САМОПРОВЕРКА:", name)
    r = subprocess.run([PY, CHECK, d, "--baseline", SRC], capture_output=True, text=True)
    print(r.stdout.strip())
    print("код возврата чекера:", r.returncode)
