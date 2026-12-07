# -*- coding: utf-8 -*-
"""Проверка ИСПРАВЛЕННЫХ команд чек-листа."""
import os
import subprocess

TD = os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata")
REF = os.path.join(TD, "_ref_cleaned")
ACC = os.path.dirname(os.path.abspath(__file__))
EX = "/opt/homebrew/bin/exiftool"
PY = "/usr/local/bin/python3"


def sh(label, cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print(f"\n=== {label}\nrc={r.returncode}\nout: {(r.stdout or '').strip()[:500] or '<пусто>'}")
    if (r.stderr or "").strip():
        print("err:", r.stderr.strip()[:200])


sh("A1 08a/08b по одному",
   f"for f in 08a_jpg_empty_artist 08b_jpg_space_artist; do echo \"== $f\"; "
   f"{EX} -a -G1 -s -Artist {REF}/$f.jpg; done")
sh("A4 grep без System",
   f"{EX} -a -G1 -s {REF}/09_jpg_gps_two_places.jpg | grep -v '^\\[System\\]' | "
   f"grep -Ei 'GPS|latitude|longitude'; echo \"rc=$?\"")
sh("A4 grep без System (исходник, контроль чувствительности)",
   f"{EX} -a -G1 -s {TD}/09_jpg_gps_two_places.jpg | grep -v '^\\[System\\]' | "
   f"grep -Ei 'GPS|latitude|longitude' | head -3; echo \"rc=$?\"")
sh("D1 Error через ExifTool:Error",
   f"{EX} -a -G1 -s -j {TD}/14_empty.jpg | {PY} -c \"import json,sys;d=json.load(sys.stdin)[0];"
   f"print(d.get('ExifTool:Error'))\"")
sh("проверка «результат не скопирован из набора»",
   f"for f in {TD}/*.jpg; do n=$(basename $f); [ -f {REF}/$n ] && "
   f"[ \"$(md5 -q {REF}/$n)\" = \"$(md5 -q $f)\" ] && echo \"ИДЕНТИЧНЫ (не обработан?): $n\"; done; "
   f"echo done")
