# ЧЕК-ЛИСТ ПРИЁМКИ — «Кибер-ХиХ», Дни 2–10 и День 10

**Проект:** «Кибер-ХиХ», сервис анонимизации метаданных файлов · **День 1** — 18.11.2026
**Зона ответственности этого чек-листа:** JPG / PNG / PDF (Гришутина А.)
**Вне зоны:** серверный приём, лимит 20 МБ на входе, DOCX, удаление файлов (Карабаш М.) — пункты помечены `[М]`

---

## 0. Переменные и обязательная подготовка

```bash
export TD=~/.hermes/cache/scratch/kiber_testdata          # набор (НЕ МЕНЯТЬ)
export ACC=~/Documents/kiber-hih-day1/acceptance          # этот каталог
export RES=~/Documents/kiber-hih-day1/acceptance/results  # результаты сервиса за день
export EX=/opt/homebrew/bin/exiftool
export PY=/usr/local/bin/python3        # именно он: только здесь есть pypdf/pikepdf/PyMuPDF/Pillow 13.0.0
```

- [ ] **exiftool установлен и той же версии** (иначе цифры не сравнить):
  ```bash
  $EX -ver        # ожидание: 13.55
  ```
- [ ] **Интерпретатор с библиотеками**: `pypdf`, `pikepdf`, `pymupdf`, `Pillow` есть **только** в `/usr/local/bin/python3` (Python 3.12.7). Проверка:
  ```bash
  $PY -c "import pypdf,pikepdf,pymupdf,PIL;print(pypdf.__version__,pikepdf.__version__,pymupdf.__version__,PIL.__version__)"
  # ожидание: 6.21.4 10.18.2 1.28.2 13.0.0
  ```
- [ ] **Набор не «поехал»** — сверить MD5 с разделом 2 README:
  ```bash
  (cd $TD && md5 -r *.jpg *.png *.pdf | sort)
  # 01 134721c9…, 02 821f4f9d…, 05 61bdef1c…, 07 b3543292…, 14 d41d8cd9… (пустой)
  ```
- [ ] **Каталог результатов существует и в нём нет «просто скопированных» файлов.** Контроли `02`, `04`, `06` побайтово совпадать с набором **обязаны** (их нечего чистить); любой другой файл, идентичный исходнику, означает, что сервис его не обработал:
  ```bash
  for f in $RES/*.jpg $RES/*.png $RES/*.pdf; do n=$(basename "$f")
    [ -f "$TD/$n" ] && [ "$(md5 -q "$f")" = "$(md5 -q "$TD/$n")" ] && echo "ИДЕНТИЧЕН: $n"
  done
  # ожидание: только 02_jpg_clean.jpg, 04_png_clean.png, 06_pdf_clean.pdf
  ```

**Два инструментальных капкана, проверенных фактически 18.11.2026** — не наступать:

1. `exiftool` возвращает **0** и на битом JPEG (`16_corrupt.jpg`: `Warning: JPEG format error`), и на обрезанном (`15`: данные читаются). Судить по коду возврата нельзя — только по полям `Error`/`Warning` и по наличию целевых тегов. На пустом файле `14_empty.jpg` фактический rc = **1**, а не 0, как написано в README.
2. `sips` возвращает **0** на пустом и битом файле (`not a valid file` в stderr, `pixelWidth: <nil>`), а на обрезанном честно отдаёт 800x600. Годен только как второй голос; решение — по Pillow. `mdls` на PDF этого набора отдаёт `kMDItemNumberOfPages = (null)` — для проверки PDF не годится, использовать `pypdf`.

---

## 1. Дни 2–7: что именно наращивается и какой пункт закрывается

| День | Что делаем | Закрываемые блоки | Критерий дня |
|---|---|---|---|
| 2 | JPG/PNG: EXIF + текстовые чанки PNG | A1, A2, E1 | `01`, `03` чисты по EXIF/PNG; `02`, `04` не сломаны |
| 3 | XMP, GPS, «только XMP», пустой Artist | A3, A4, A5, D6, D7 | `09`, `10`, `08a`, `08b` чисты **и** открываются |
| 4 | PDF `/Info` + XMP | A6, A7, B2 | `05` чист, 2 страницы, текст извлекается |
| 5 | Вложения PDF | C1–C3 | `07`: `secret_note.txt` 208 байт, MD5 совпал, ссылка в `/Names/EmbeddedFiles` |
| 6 | Негативные входы | D1–D4, D8 | отказ с понятной ошибкой, без 500 и без «успешно очищенного» битья |
| 7 | Границы 20 МБ `[М]` | D5 | `11` принят, `12` отклонён до очистки |
| 8 | Полный регресс | всё | `check_acceptance.py` на всём наборе: код 1 по исходникам (ожидаемо), 0 по эталону |
| 9 | Повторяемость | 0, F2 | прогон в Docker/на второй машине даёт те же коды |
| 10 | Финальная приёмка | всё + протокол | подписан протокол, чекер на результатах даёт 0 |

Правило дней 2–9: каждый день прогонять **весь** набор, а не только новые файлы — регресс по вложениям и по открываемости появляется именно на «чужих» шагах.

---

## 2. День 10. Блок A — целевые поля (по группам)

Общее правило: **пустая строка вывода = тега нет** (это успех), **`Тег : ` с пустым значением = тег есть** (это провал). Проверять наличие тега, а не непустоту значения.

### A1. EXIF IFD0 / ExifIFD (JPG)
- [ ] `01`, `08a`, `08b`, `09`, `10`, `11`, `15` — теги отсутствуют:
  ```bash
  $EX -a -G1 -s -Artist -Copyright -ImageDescription -XPComment -XPAuthor \
      -Make -Model -Software -SerialNumber -BodySerialNumber -LensSerialNumber \
      -LensModel -DateTimeOriginal -CreateDate -ModifyDate $RES/01_jpg_full.jpg
  # ожидание: пусто (ни одной строки)
  ```
- [ ] **Пустой Artist** (`08a` = NUL, `08b` = три пробела) — тега нет вообще, а не «есть, но пустой». Вызывать **по одному файлу**: на нескольких файлах exiftool печатает шапки `========` и «2 image files read», и «пусто» уже не отличить от «нет тегов»:
  ```bash
  for f in 08a_jpg_empty_artist 08b_jpg_space_artist; do echo "== $f"; \
    $EX -a -G1 -s -Artist $RES/$f.jpg; done
  # ожидание: после каждой строки "==" — ни одной строки Artist.
  # Если видно "Artist : " — тег остался → ПРОВАЛ
  ```
  Байтовый контроль (различает `string[1]` и `string[4]`, если тег остался):
  ```bash
  $EX -v3 $RES/08b_jpg_space_artist.jpg | grep -i "Artist"
  ```

### A2. PNG: текстовые чанки
- [ ] `03` — `tEXt`/`iTXt` вычищены; технические `tIME`, `pHYs`, `gAMA`, `sRGB` остаться **могут**:
  ```bash
  $EX -a -G1 -s -PNG:all $RES/03_png_text.png | grep -Ei "author|copyright|description|software|comment|disclaimer|warning|title|source|creation"
  # ожидание: пусто
  ```

### A3. XMP (JPG/PNG/PDF) — отдельная проверка, не «заодно с EXIF»
- [ ] `01`, `09`, `10`, `05`, `07`:
  ```bash
  $EX -a -G1 -s -XMP:all $RES/01_jpg_full.jpg
  # ожидание: пусто. Допустимо только XMPToolkit — решение ниже, п. A3-прим.
  ```
- [ ] A3-прим. Если появился `XMP-x:XMPToolkit` (след библиотеки/инструмента) — зафиксировать в протоколе: PII не несёт, но означает, что XMP-пакет пересоздан, а не удалён. Решение приёмки: **допустимо** (в эталоне его нет). Если решено «XMP-пакета быть не должно вовсе» — пункт становится провалом, правится одна константа `XMP_ALLOWED` в чекере.

### A4. GPS — оба места + Composite
- [ ] `01`, `09`, `10`, `11` — нет ни EXIF-GPS, ни XMP-GPS, ни Composite:
  ```bash
  $EX -a -G1 -s -GPS:all -XMP-exif:all -Composite:GPSLatitude -Composite:GPSLongitude \
      -Composite:GPSPosition -Composite:GPSAltitude -Composite:GPSDateTime $RES/09_jpg_gps_two_places.jpg
  # ожидание: пусто
  ```
- [ ] **GPS в двух местах** (EXIF 55.7558/37.6173 Москва, XMP 59.9343/30.3351 Петербург): после очистки в отчёте **не должно остаться питерской пары** — это типовой признак «почистили только EXIF». Фильтр `[System]` обязателен: имя файла `09_jpg_gps_two_places.jpg` содержит «gps» и даёт ложное совпадение:
  ```bash
  $EX -a -G1 -s $RES/09_jpg_gps_two_places.jpg | grep -v '^\[System\]' | grep -Ei 'GPS|latitude|longitude'
  echo "rc=$?"      # ожидание: пусто, rc=1
  ```
- [ ] A4-прим. Если в файле осталось `Composite:GPSLatitudeRef` — значит, источник не удалён (Composite собирается из EXIF/XMP), это провал, а не «мусорный тег».

### A5. «Только XMP» — файл без EXIF-блока
- [ ] `10` — XMP-пакет удалён целиком, EXIF-тегов нет, **файл открывается**:
  ```bash
  $EX -a -G1 -s $RES/10_jpg_xmp_only.jpg | grep -Ev "^\[(System|ExifTool|File|JFIF|Composite)\]" ; echo "rc=$?"
  # ожидание: пусто, rc=1
  ```

### A6. PDF `/Info`
- [ ] `05`, `07` — `/Info` удалён либо пуст:
  ```bash
  $EX -a -G1 -s -PDF:all $RES/05_pdf_full.pdf
  # ожидание: только PDFVersion / Linearized / PageCount (и Encrypt, если есть)
  # НЕ должно быть: Author, Creator, Producer, CreateDate, ModifyDate, Title, Subject, Keywords
  ```
- [ ] A6-прим. Имена дат: exiftool печатает **`PDF:CreateDate` / `PDF:ModifyDate`** (не `CreationDate`/`ModDate`, как в expected.json). Искать обе формы, иначе даты проскочат незамеченными.

### A7. PDF XMP-поток (`Root/Metadata`)
- [ ] `05`, `07` — потока нет либо он пуст:
  ```bash
  $EX -a -G1 -s -XMP:all $RES/05_pdf_full.pdf        # ожидание: пусто
  $PY -c "import pikepdf,sys;d=pikepdf.open(sys.argv[1]);print('/Metadata' in d.Root)" $RES/05_pdf_full.pdf
  # ожидание: False
  ```

---

## 3. День 10. Блок B — файл открывается

### B1. JPG/PNG (Pillow, размеры как у исходника)
- [ ] Все очищенные изображения открываются и сохраняют размеры:
  ```bash
  $PY - <<'EOF'
  import glob, os
  from PIL import Image
  for p in sorted(glob.glob(os.path.expanduser("~/Documents/kiber-hih-day1/acceptance/results/*"))):
      if not p.lower().endswith((".jpg",".jpeg",".png")): continue
      try:
          im = Image.open(p); im.load(); print("OK  ", os.path.basename(p), im.size, im.mode, im.format)
      except Exception as e:
          print("FAIL", os.path.basename(p), type(e).__name__, e)
  EOF
  # ожидание: все строки OK, размеры 800x600 (JPG) и 640x480 (PNG)
  ```
- [ ] Второй голос + расхождение инструментов (если Pillow ок, а sips даёт `<nil>` — файл подозрителен):
  ```bash
  sips -g pixelWidth -g pixelHeight $RES/01_jpg_full.jpg
  ```
- [ ] **Визуальный контроль** (одна пара глаз на цвет, после удаления ICC/Adobe APP14 бывает сдвиг):
  ```bash
  open $RES/01_jpg_full.jpg $RES/03_png_text.png
  ```

### B2. PDF (pypdf: страницы + извлекаемый текст)
- [ ] `05`, `06`, `07` — 2 страницы, текст извлекается:
  ```bash
  $PY -c "import pypdf,sys;r=pypdf.PdfReader(sys.argv[1]);t=''.join((p.extract_text() or '') for p in r.pages);print(len(r.pages), len(t))" $RES/05_pdf_full.pdf
  # ожидание: 2 204 (порог приёмки: страниц = 2, текста >= 200 символов)
  ```
- [ ] B2-прим. `mdls -name kMDItemNumberOfPages` на этих файлах отдаёт `(null)` — как критерий не использовать.

---

## 4. День 10. Блок C — сохранность вложений PDF

### C1. Вложение на месте, имя и размер
- [ ] `07` — `secret_note.txt`, 208 байт:
  ```bash
  $PY -c "import pikepdf,sys;d=pikepdf.open(sys.argv[1]);print({k:len(bytes(d.attachments[k].get_file().read_bytes())) for k in d.attachments})" $RES/07_pdf_embedded.pdf
  # ожидание: {'secret_note.txt': 208}
  ```

### C2. Содержимое не изменилось (MD5 против исходника)
- [ ] MD5 вложения результата = MD5 вложения исходника:
  ```bash
  $PY - <<'EOF'
  import hashlib, pikepdf
  import os
  for label, p in (("исходник", os.path.expanduser("~/.hermes/cache/scratch/kiber_testdata/07_pdf_embedded.pdf")),
                   ("результат", os.path.expanduser("~/Documents/kiber-hih-day1/acceptance/results/07_pdf_embedded.pdf"))):
      d = pikepdf.open(p)
      for k in d.attachments:
          b = bytes(d.attachments[k].get_file().read_bytes())
          print(label, k, len(b), hashlib.md5(b).hexdigest())
  EOF
  # ожидание: одинаковые размер и MD5 (в эталоне: 208 7f609647…)
  ```

### C3. Вложение не «спрятано» (в `/Names/EmbeddedFiles`, а не безымянным объектом)
- [ ] Ссылка из дерева имён на месте:
  ```bash
  $PY -c "import pikepdf,sys;d=pikepdf.open(sys.argv[1]);n=d.Root.get('/Names');print('EmbeddedFiles' if (n is not None and '/EmbeddedFiles' in n) else 'НЕТ')" $RES/07_pdf_embedded.pdf
  # ожидание: EmbeddedFiles
  ```
- [ ] C3-прим. Удалить вложение из `/Names` — такой же провал, как потерять его: проверяющий обязан видеть его в списке вложений. Самопроверка чекера это ловит (`selftest/c_att_lost`, код 1).

---

## 5. День 10. Блок D — негативные кейсы

Общий критерий для всех: **понятная ошибка**, без 500 без тела, без зависания, без «успешно очищенного» результата, и **без значений полей в логах**.

- [ ] **D1. 0 байт** (`14_empty.jpg`): ошибка «пустой файл». С `-G1` поле называется `ExifTool:Error` — по ключу `Error` его не найти:
  ```bash
  $EX -a -G1 -s -j $TD/14_empty.jpg | $PY -c "import json,sys;d=json.load(sys.stdin)[0];print(d.get('ExifTool:Error'))"
  # ожидание: File is empty    (фактический rc самого exiftool = 1)
  ```
- [ ] **D2. Обрезанный** (`15_truncated.jpg`): отказ или явное предупреждение; **не** отдавать «очищенный» битый файл.
  ```bash
  $PY -c "from PIL import Image;Image.open('$TD/15_truncated.jpg').load()" ; echo "rc=$?"
  # ожидание: OSError: image file is truncated, rc=1  (метаданные при этом читаются — ловушка!)
  $EX -all= -o /tmp/tr.jpg $TD/15_truncated.jpg ; echo "rc=$?"
  # ожидание: Error: JPEG EOI marker not found, rc=1
  ```
- [ ] **D3. Битый** (`16_corrupt.jpg`, SOI + мусор): ошибка формата, не падение.
  ```bash
  $EX -a -G1 -s $TD/16_corrupt.jpg | grep -iE "warning|error"
  # ожидание: Warning: JPEG format error (rc при этом 0 — судить по Warning)
  ```
- [ ] **D4. Подмена типа: PDF под именем `.jpg`.** exiftool определяет тип по содержимому (`File:FileType = PDF`), Pillow падает. Ожидание: сервис отклоняет файл как неподходящий формат.
  ```bash
  cp $TD/05_pdf_full.pdf /tmp/05_pdf_full.jpg
  $EX -a -G1 -s -FileType /tmp/05_pdf_full.jpg     # PDF
  $PY -c "from PIL import Image;Image.open('/tmp/05_pdf_full.jpg')" ; echo "rc=$?"   # UnidentifiedImageError
  $PY $ACC/check_acceptance.py /tmp/podmena_katalog   # ожидание: нарушение [тип], код 1
  ```
  Заготовка каталога для этого кейса уже есть: `$ACC/selftest/e_pdf_as_jpg` (результат прогона: код 1, нарушение `[тип]`).
- [ ] **D5. 20 МБ и 20 МБ+ `[М]`** — лимит только на **вход**:
  ```bash
  stat -f%z $TD/11_jpg_20mb_exact.jpg   # 20971520 — должен ПРИНИМАТЬСЯ (граница включена)
  stat -f%z $TD/12_jpg_20mb_plus.jpg    # 20972544 — должен быть ОТКЛОНЁН с понятной ошибкой
  ```
  - [ ] D5-1. `11` принят и очищен; размер результата меньше исходного — это норма, не проверять «размер результата ≤ 20 МБ» и не требовать совпадения размеров.
  - [ ] D5-2. `12` отклонён; исходный файл не изменён (сверить MD5 до/после).
  - [ ] D5-3. Ни на одном файле не возникло «тихой обрезки» до лимита.
- [ ] **D6. GPS в двух местах** — см. A4 (отдельный пункт, потому что частичная очистка видна только здесь).
- [ ] **D7. Пустой Artist** — см. A1 (чистить по наличию тега, не по непустому значению).
- [ ] **D8. Только XMP** — см. A5 (нет EXIF-блока: чистильщик «по EXIF-сегментам» пройдёт мимо).
- [ ] **D9. Утечка значений в логи** — в логах сервиса нет имён, координат, названий:
  ```bash
  grep -rEi "Иванов|Петров|Сидоров|55 deg|59 deg|37 deg|30 deg|secret_note|CN1234567890" $ACC/results/logs/ 2>/dev/null
  # ожидание: пусто
  ```

---

## 6. День 10. Блок E — контроли (ложные срабатывания)

- [ ] **E1.** `02_jpg_clean.jpg`, `04_png_clean.png`, `06_pdf_clean.pdf` — успех, отчёт пуст, файлы не повреждены:
  ```bash
  $EX -a -G1 -s $TD/02_jpg_clean.jpg | grep -Ev '^\[(System|ExifTool|File|JFIF|Composite)\]' ; echo "rc=$?"
  # ожидание: пусто, rc=1
  ```
  На результат сервиса — то же самое по `$RES/02_jpg_clean.jpg` и остальным контролям.
- [ ] **E2.** На чистом входе сервис не падает и не выдаёт ошибку «нечего чистить».

---

## 7. День 10. Блок F — итог и протокол

- [ ] **F1. Машинный вердикт по каталогу результатов:**
  ```bash
  $PY $ACC/check_acceptance.py $RES --baseline $TD --dump-dir $ACC/dumps_day10
  echo "код=$?"        # ожидание: код=0, «нарушений 0»
  ```
- [ ] **F2. Повторяемость:** тот же прогон в Docker/на второй машине даёт тот же код (`0`) и те же коды по эталону/исходникам:
  ```bash
  $PY $ACC/check_acceptance.py $TD            ; echo "исходники: $?"   # ожидание 1
  $PY $ACC/check_acceptance.py $TD/_ref_cleaned --baseline $TD ; echo "эталон: $?"   # ожидание 0
  ```
- [ ] **F3. Самопроверка чекера** (он обязан ловить частичную очистку и потерю вложения, иначе «0» ничего не значит):
  ```bash
  $PY $ACC/selftest_checker.py
  # ожидание: a_exif_only → 1, b_full_clean → 0, c_att_lost → 1
  ```
- [ ] **F4. Протокол подписан:** список файлов, «до/после» по каждому (из `MATRIX.md`), коды возврата, скриншоты дампов, отдельный раздел расхождений.

---

## 8. Что этот чек-лист НЕ закрывает

- **Пароль на PDF** — файла в наборе нет; если сервис должен их принимать, нужен `exiftool -password` и отдельный файл.
- **Больше одного вложения / бинарное вложение** — в `07` одно текстовое.
- **Кириллица в именах файлов** — не покрыта.
- **HEIC/TIFF/WEBP** — вне Дня 1.
- **Само чтение лимита 20 МБ на сервере** — зона `[М]`; здесь только тест на стыке.
