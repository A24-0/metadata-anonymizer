# -*- coding: utf-8 -*-
"""Сборка MATRIX.md из ФАКТИЧЕСКИХ данных прогонов (dumps_*, run_*.json, expected.json).

Ничего не досочиняется: если ожидание не подтвердилось — строка помечается и
попадает в раздел «Расхождения».
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from check_acceptance import is_target  # noqa: E402  (та же политика полей)

SRC = os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata")
REF = os.path.join(SRC, "_ref_cleaned")


def parse_dump(path):
    out = {}
    if not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            m = re.match(r"^\[([^\]]+)\]\s+(\S+)\s+:\s?(.*)$", line.rstrip("\n"))
            if m:
                out[(m.group(1), m.group(2))] = m.group(3)
    return out


def targets(tags, ext):
    """Целевые теги (нарушения) по той же политике, что в чекере."""
    res = []
    for (g, t), v in tags.items():
        verdict, why = is_target(g, t, ext)
        if verdict == "violation":
            if g == "File" and t == "Comment" and not v.strip():
                continue
            res.append((g, t, v, why))
    return res


def exp_items(exp):
    """Ожидания «до» в виде списка (метка, проверка)."""
    out = []
    for k, v in (exp.get("before") or {}).items():
        out.append((k, str(v)))
    return out


ALIAS = {"PDF:CreationDate": "PDF:CreateDate", "PDF:ModDate": "PDF:ModifyDate"}

MANUAL = """### 5.1. Расхождения между ожиданиями набора и фактом (не подгонялись)

1. **Имена PDF-дат.** `expected.json` и README §3 называют поля `PDF:CreationDate` / `PDF:ModDate`,
   а exiftool 13.55 фактически печатает `PDF:CreateDate` / `PDF:ModifyDate`
   (см. `dumps_before/05_pdf_full.pdf.txt`). Значения при этом на месте и совпадают с ожидаемыми
   (`2024:07:15 14:32:11+03:00` / `2024:09:01 09:15:00+03:00`). Чекер держит в списке целевых оба
   написания, иначе PDF-даты проходили бы как «чисто».
2. **Код возврата exiftool на пустом файле.** README §3 и §5 утверждают, что `14_empty.jpg` даёт
   `Error: File is empty` при **rc=0**. Фактически (`exiftool -a -G1 -s -j`) rc=**1**, а `Error`
   лежит в самом JSON. Вывод README «rc=0 ≠ файл валиден» остаётся верным, но конкретная цифра —
   нет; проверять надо поле `Error`/`Warning`, что чекер и делает.
3. **`sips` не различает валидный и битый файл.** На `14_empty.jpg` и `16_corrupt.jpg` `sips`
   возвращает **rc=0**, пишет `not a valid file` в stderr и отдаёт `pixelWidth: <nil>`; на
   `15_truncated.jpg` — rc=0 и «честные» 800x600, хотя Pillow падает с `image file is truncated`.
   Поэтому `sips` в чекере — только второй голос, решение принимает Pillow.
4. **`mdls` для PDF бесполезен на этом наборе.** `mdls -name kMDItemNumberOfPages` отдаёт
   `(null)` для `05`, `06`, `07` и в исходниках, и в эталоне (файлы не проиндексированы).
   В качестве основного средства выбран `pypdf`: `05/06/07` → 2 страницы, 204 символа текста.
5. **Интерпретатор.** `pypdf 6.21.4`, `pikepdf 10.18.2`, `PyMuPDF 1.28.2`, `Pillow 13.0.0` стоят
   только в `/usr/local/bin/python3` (Python 3.12.7). В `python3.11` — лишь Pillow 12.3.0;
   в `/opt/homebrew/bin/python3` и `/usr/bin/python3` нет ничего из перечисленного. README §1
   перечисляет версии, не указывая интерпретатор, — воспроизвести прогон «просто python3» не
   получится.
6. **Эталон не покрывает негативные входы.** В `_ref_cleaned/` 13 файлов; `14_empty.jpg`,
   `15_truncated.jpg`, `16_corrupt.jpg` отсутствуют. Прогон по эталону не может доказать, что
   сервис отклоняет битые файлы (чекер так и печатает: «нет в каталоге (не проверялись)»).
7. **Эталон содержит очищенный `12_jpg_20mb_plus.jpg`** (150 563 байта из 20 972 544). По ТЗ файл
   должен быть отклонён ДО очистки, то есть лимит 20 МиБ в эталонном наборе не смоделирован.
   Для чекера это предупреждение, а не провал: лимит — зона напарника и проверяется на загрузчике.
8. **Файлы эталона схлопываются побайтово.** `01`, `11`, `12` в `_ref_cleaned/` имеют один MD5
   (`222b6df9…`), `02`, `08a`, `08b`, `09`, `10` — другой (`821f4f9d…`, совпадает с MD5
   `02_jpg_clean.jpg` из README). Это ожидаемо: исходники различались только метаданными, после
   `-all=` остаётся один и тот же JPEG-поток. Практический вывод: по хешу нельзя доказать, что
   обработан «тот самый» файл, — только по имени.
9. **Опечатка в `15_truncated.jpg`:** `IFD0:ImageDescription = "Sлужебная фотография"` — первая
   буква латинская `S`, в `01_jpg_full.jpg` там кириллическая «С» и другой текст. На проверку не
   влияет; набор не менялся, поэтому фиксируется как есть.
10. **Старый чекер набора пропускает пустые целевые теги.** Его условие `if tag in allowed and
    str(v).strip()` отбрасывает тег с пустым значением. Проверено: файл с единственным
    `Artist` = пробел старый чекер оценивает как «чисто», код **0**; новый — как нарушение, код
    **1** (см. `runs/selftest_empty_artist.log`). На полном наборе старый чекер всё равно ловит
    `08a/08b`, но только за счёт `Make`/`Model`, то есть по случайности.

### 5.2. Решения, принятые в чекере (зафиксированы, а не спрятаны)

- **`XMPToolkit`** (`XMP-x:XMPToolkit`) — предупреждение, а не нарушение: PII не несёт, но факт
  наличия XMP-пакета показывает. В эталоне его нет ни в одном файле, поэтому на прогон «после» это
  не влияет. Если приёмка решит «XMP-пакета быть не должно вовсе» — правило меняется одной строкой
  (`XMP_ALLOWED`).
- **Пустой COM-сегмент** (`File:Comment = ""` в `11`/`12`) — предупреждение: значения не несёт,
  но байты в файле оставлены; на размер результата это и есть та «набивка» до 20 МиБ.
- **Лимит 20 МиБ** проверяется только как информационное поле: чекер не считает нарушением
  результат > 20 МиБ (лимит — на вход) и не требует, чтобы размер результата совпал с исходным.
- **Тип файла определяется по содержимому** (`File:FileType` от exiftool), а не по расширению:
  PDF под именем `.jpg` ловится отдельным нарушением `[тип]` (проверено, `runs/selftest_pdf_as_jpg.log`).
"""



def match_expected(label, tags):
    """Есть ли ожидаемое поле в фактическом дампе. Возвращает (bool, факт)."""
    if label == "вложения":
        return None, ""
    if ":" in label:
        grp, tag = label.split(":", 1)
    else:
        grp, tag = "", label
    if tag.endswith("*"):
        pref = tag[:-1]
        hits = [(g, t, v) for (g, t), v in tags.items() if t.startswith(pref)]
        return bool(hits), (", ".join(f"{g}:{t}" for g, t, _ in hits) or "нет")
    if grp == "EXIF":
        groups = {"IFD0", "IFD1", "ExifIFD", "GPS", "File", "MakerNotes"}
        hits = [(g, t, v) for (g, t), v in tags.items() if g in groups and t == tag]
    else:
        hits = [(g, t, v) for (g, t), v in tags.items() if g == grp and t == tag]
        if not hits and label in ALIAS:
            ag, at = ALIAS[label].split(":", 1)
            hits = [(g, t, v) for (g, t), v in tags.items() if g == ag and t == at]
    if not hits:
        return False, "нет"
    return True, " = ".join([f"{g}:{t} «{v[:40]}»" for g, t, v in hits])


def main():
    exp_all = json.load(open(os.path.join(HERE, "expected.json"), encoding="utf-8"))["files"]
    rb = json.load(open(os.path.join(HERE, "run_before.json"), encoding="utf-8"))
    ra = json.load(open(os.path.join(HERE, "run_after.json"), encoding="utf-8"))
    fb = {r["file"]: r for r in rb["results"]}
    fa = {r["file"]: r for r in ra["results"]}

    issues = []
    L = []
    L.append("# МАТРИЦА ПРИЁМКИ Дня 1 — «файл → ожидание до/после → факт прогона exiftool»\n")
    L.append("Собрано скриптом `gen_matrix.py` из фактических файлов:\n")
    L.append("- `dumps_before/*.txt` — вывод `exiftool -a -G1 -s` по исходникам;")
    L.append("- `dumps_after/*.txt` — то же по `_ref_cleaned/`;")
    L.append("- `run_before.json`, `run_after.json` — машинный результат `check_acceptance.py`;")
    L.append("- `expected.json` — ожидания набора (скопирован из тестового набора без изменений).\n")
    L.append(f"Исходники: `{SRC}`\n")
    L.append(f"Эталон: `{REF}`\n")
    L.append("Политика полей в этой матрице — ровно та же функция `is_target()`, что и в чекере, "
             "поэтому «факт» в таблице и вердикт чекера не могут разойтись между собой.\n")

    # ---------------------------------------------------------------- таблица 1
    L.append("## 1. Целевые поля: ожидание «до» → факт «до» → «после»\n")
    L.append("| Файл | Ожидание «до» (expected.json) | Факт «до»: нарушений (группы) | Ожидание «после» | Факт «после» |")
    L.append("|---|---|---|---|---|")
    for name in sorted(exp_all):
        exp = exp_all[name]
        tags_b = parse_dump(os.path.join(HERE, "dumps_before", name + ".txt"))
        tags_a = parse_dump(os.path.join(HERE, "dumps_after", name + ".txt"))
        ext = os.path.splitext(name)[1].lower()
        tb = targets(tags_b, ext)
        ta = targets(tags_a, ext)
        # ожидание «до»: перечислить поля, а не только их число
        items = exp_items(exp)
        names = [lbl for lbl, _v in items]
        if not names:
            exp_short = "пусто (контроль)"
        else:
            shown = ", ".join(n.replace("EXIF:", "").replace("XMP-", "") for n in names[:8])
            more = f" … +{len(names) - 8}" if len(names) > 8 else ""
            exp_short = f"{len(names)}: {shown}{more}"
        # проверка ожиданий
        miss = []
        for label, _val in items:
            ok, fact = match_expected(label, tags_b)
            if ok is False:
                miss.append(f"{label} — НЕ НАЙДЕН")
        fact_short = f"{len(tb)}"
        if tb:
            gs = {}
            for g, _t, _v, _w in tb:
                gs[g] = gs.get(g, 0) + 1
            fact_short += " (" + ", ".join(f"{k}:{v}" for k, v in sorted(gs.items())) + ")"
        after_exp = ", ".join(exp.get("after_must_be_absent") or []) or "—"
        if name in fa:
            ta = targets(tags_a, ext)
            fact_after = f"**{len(ta)}**" if ta else "**0 (чисто)**"
        else:
            fact_after = "нет файла в эталоне"
        mark = "" if not miss else " ⚠"
        L.append(f"| `{name}`{mark} | {exp_short} | {fact_short} | {after_exp[:85]} | {fact_after} |")
        for m in miss:
            issues.append(f"`{name}`: в дампе «до» {m}, хотя expected.json это ожидает")

    L.append("\n«Факт до» = число тегов, которые чекер считает нарушениями (это не число строк дампа: "
             "технические `File:ImageWidth`, `PDF:PageCount`, `JFIF:*`, `Composite:ImageSize` в счёт "
             "не входят). Строки `ExifTool:*` в «факте до» — это поля `Error`/`Warning` от exiftool, "
             "которые чекер трактует как нарушение структуры файла (14 и 16).\n")

    # ---------------------------------------------------------------- таблица 2
    L.append("## 2. Открываемость файла\n")
    L.append("| Файл | Ожидание | Факт Pillow / pypdf | Факт sips | Вердикт чекера |")
    L.append("|---|---|---|---|---|")
    for name in sorted(exp_all):
        for tag, facts, res in (("до", fb.get(name), "исходник"), ("после", fa.get(name), "эталон")):
            if not facts:
                continue
            note = facts["facts"].get("opens_note", "")
            pil = note.split("; sips:")[0]
            sips = ("sips: " + note.split("; sips:")[1]) if "; sips:" in note else "—"
            v = [x for x in facts["violations"] if x.startswith("[открытие]")]
            exp_txt = ", ".join(exp_all[name].get("must_survive") or [])[:60]
            L.append(f"| `{name}` ({tag}) | {exp_txt} | {pil} | {sips} | "
                     f"{'ПРОВАЛ: ' + v[0][:60] if v else 'ок'} |")

    # ---------------------------------------------------------------- таблица 3
    L.append("\n## 3. Вложения PDF\n")
    L.append("| Файл | Ожидание (expected.json) | Факт «до» | Факт «после» |")
    L.append("|---|---|---|---|")
    for name in sorted(exp_all):
        exp = exp_all[name]
        att_exp = exp.get("attachments")
        if not att_exp and ".pdf" not in name:
            continue
        bb = (fb.get(name) or {}).get("facts", {}).get("attachments")
        aa = (fa.get(name) or {}).get("facts", {}).get("attachments")

        def att_txt(x, missing="—"):
            if x is None:
                return missing
            return "нет вложений" if not x else str(x)
        L.append(f"| `{name}` | {att_exp or '—'} | {att_txt(bb)} | "
                 f"{att_txt(aa, 'нет файла в эталоне')} |")

    # ---------------------------------------------------------------- итоги
    L.append("\n## 4. Итоги прогонов (фактические коды возврата)\n")
    L.append("| Прогон | Каталог | Файлов | С нарушениями | Нарушений | Код возврата |")
    L.append("|---|---|---|---|---|---|")
    for lbl, r in (("«до» (исходники)", rb), ("«после» (эталон)", ra)):
        nf = sum(1 for x in r["results"] if not x["ok"])
        L.append(f"| {lbl} | `{os.path.basename(r['dir'])}` | {len(r['results'])} | {nf} | "
                 f"{r['violations_total']} | **{r['returncode']}** |")

    L.append("\n## 5. Расхождения и замечания\n")
    if issues:
        L.append("Автоматически найденные расхождения «expected.json ↔ фактический дамп»:\n")
        for i in issues:
            L.append(f"- {i}")
    else:
        L.append("Автоматическая сверка `expected.json` с фактическим дампом «до» расхождений не выявила: "
                 "каждое поле, которое набор ожидает увидеть до очистки, реально присутствует в файле.")
    L.append("")
    L.append(MANUAL)

    with open(os.path.join(HERE, "MATRIX.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("MATRIX.md записан; строк:", len(L))
    print("автоматических расхождений:", len(issues))
    for i in issues:
        print("  -", i)


if __name__ == "__main__":
    main()
