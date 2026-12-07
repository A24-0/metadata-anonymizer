# -*- coding: utf-8 -*-
"""Проверка, что старый чекер набора пропускает пустой Artist, а новый — нет."""
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata")
D = os.path.join(HERE, "selftest", "d_empty_artist")
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)
p = os.path.join(D, "08a_jpg_empty_artist.jpg")
shutil.copy(os.path.join(SRC, "02_jpg_clean.jpg"), p)

r = subprocess.run(["/opt/homebrew/bin/exiftool", "-q", "-q", "-overwrite_original",
                    "-Artist= ", "-Make=", "-Model=", p], capture_output=True, text=True)
print("запись Artist=пробел: rc=", r.returncode, r.stderr.strip()[:200])

d = subprocess.run(["/opt/homebrew/bin/exiftool", "-a", "-G1", "-s",
                    "-Artist", "-Make", "-Model", p], capture_output=True, text=True)
print("дамп целевых тегов:", repr(d.stdout))

print("\n--- СТАРЫЙ чекер (check_acceptance.py из набора) ---")
o = subprocess.run(["/usr/local/bin/python3", os.path.join(SRC, "check_acceptance.py"), D],
                   capture_output=True, text=True)
print(o.stdout.strip())
print("код возврата:", o.returncode)

print("\n--- НОВЫЙ чекер (acceptance/check_acceptance.py) ---")
n = subprocess.run(["/usr/local/bin/python3", os.path.join(HERE, "check_acceptance.py"), D],
                   capture_output=True, text=True)
print(n.stdout.strip())
print("код возврата:", n.returncode)
