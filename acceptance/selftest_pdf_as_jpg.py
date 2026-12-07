# -*- coding: utf-8 -*-
"""Кейс «PDF под именем .jpg»: как ведут себя exiftool, Pillow, чекер."""
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata")
D = os.path.join(HERE, "selftest", "e_pdf_as_jpg")
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)
p = os.path.join(D, "05_pdf_full.jpg")
shutil.copy(os.path.join(SRC, "05_pdf_full.pdf"), p)

r = subprocess.run(["/opt/homebrew/bin/exiftool", "-a", "-G1", "-s", p], capture_output=True, text=True)
print("exiftool rc=", r.returncode)
print(r.stdout.strip()[:1200])
from PIL import Image
try:
    Image.open(p).load()
    print("Pillow: ок (неожидано)")
except Exception as e:
    print("Pillow:", type(e).__name__, str(e)[:120])
