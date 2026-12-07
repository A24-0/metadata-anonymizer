# МАТРИЦА ПРИЁМКИ Дня 1 — «файл → ожидание до/после → факт прогона exiftool»

Собрано скриптом `gen_matrix.py` из фактических файлов:

- `dumps_before/*.txt` — вывод `exiftool -a -G1 -s` по исходникам;
- `dumps_after/*.txt` — то же по `_ref_cleaned/`;
- `run_before.json`, `run_after.json` — машинный результат `check_acceptance.py`;
- `expected.json` — ожидания набора (скопирован из тестового набора без изменений).

Исходники: `/Users/hryshutsinamail.ru/.hermes/cache/scratch/kiber_testdata`

Эталон: `/Users/hryshutsinamail.ru/.hermes/cache/scratch/kiber_testdata/_ref_cleaned`

Политика полей в этой матрице — ровно та же функция `is_target()`, что и в чекере, поэтому «факт» в таблице и вердикт чекера не могут разойтись между собой.

## 1. Целевые поля: ожидание «до» → факт «до» → «после»

| Файл | Ожидание «до» (expected.json) | Факт «до»: нарушений (группы) | Ожидание «после» | Факт «после» |
|---|---|---|---|---|
| `01_jpg_full.jpg` | 23: Artist, Copyright, ImageDescription, Software, Make, Model, SerialNumber, LensModel … +15 | 32 (Composite:5, ExifIFD:4, GPS:9, IFD0:8, XMP-dc:3, XMP-xmp:3) | EXIF:Artist, EXIF:Copyright, EXIF:Software, EXIF:DateTimeOriginal, EXIF:GPS*, XMP:* | **0 (чисто)** |
| `02_jpg_clean.jpg` | пусто (контроль) | 0 | любые целевые поля | **0 (чисто)** |
| `03_png_text.png` | 5: PNG:Author, PNG:Copyright, PNG:Description, PNG:Software, PNG:CreationTime | 6 (PNG:6) | PNG:Author, PNG:Copyright, PNG:Description, PNG:Software, PNG:CreationTime | **0 (чисто)** |
| `04_png_clean.png` | пусто (контроль) | 0 | любые целевые поля | **0 (чисто)** |
| `05_pdf_full.pdf` | 12: PDF:Title, PDF:Author, PDF:Creator, PDF:Producer, PDF:CreationDate, PDF:ModDate, PDF:Subject, PDF:Keywords … +4 | 15 (PDF:8, XMP-dc:3, XMP-pdf:1, XMP-xmp:3) | PDF:Author, PDF:Creator, PDF:Producer, PDF:CreationDate, PDF:ModDate, PDF:Title, PDF: | **0 (чисто)** |
| `06_pdf_clean.pdf` | пусто (контроль) | 0 | любые целевые поля | **0 (чисто)** |
| `07_pdf_embedded.pdf` | 3: PDF:Author, PDF:Producer, вложения | 15 (PDF:8, XMP-dc:3, XMP-pdf:1, XMP-xmp:3) | PDF:Author, PDF:Creator, PDF:Producer, PDF:Title, PDF:Subject, PDF:Keywords, XMP:* | **0 (чисто)** |
| `08a_jpg_empty_artist.jpg` | 3: Artist, Make, Model | 3 (IFD0:3) | EXIF:Artist (тега быть не должно) | **0 (чисто)** |
| `08b_jpg_space_artist.jpg` | 2: Artist, Make | 3 (IFD0:3) | EXIF:Artist (тега быть не должно, даже если значение — пробелы) | **0 (чисто)** |
| `09_jpg_gps_two_places.jpg` | 4: GPSLatitude, GPSLongitude, exif:GPSLatitude, exif:GPSLongitude | 12 (Composite:5, GPS:5, XMP-exif:2) | EXIF:GPSLatitude, EXIF:GPSLongitude, XMP-exif:GPS* | **0 (чисто)** |
| `10_jpg_xmp_only.jpg` | 5: dc:Creator, dc:Rights, dc:Description, xmp:CreatorTool, exif:GPSLatitude | 12 (Composite:3, XMP-dc:3, XMP-exif:2, XMP-photoshop:1, XMP-xmp:3) | XMP:*, любые EXIF-теги | **0 (чисто)** |
| `11_jpg_20mb_exact.jpg` | 2: Artist, GPSLatitude | 32 (Composite:5, ExifIFD:4, GPS:9, IFD0:8, XMP-dc:3, XMP-xmp:3) | EXIF:Artist, EXIF:GPS*, XMP:* | **0 (чисто)** |
| `12_jpg_20mb_plus.jpg` | 1: Artist | 32 (Composite:5, ExifIFD:4, GPS:9, IFD0:8, XMP-dc:3, XMP-xmp:3) | — | **0 (чисто)** |
| `14_empty.jpg` | пусто (контроль) | 1 (ExifTool:1) | — | нет файла в эталоне |
| `15_truncated.jpg` | 1: Artist | 32 (Composite:5, ExifIFD:4, GPS:9, IFD0:8, XMP-dc:3, XMP-xmp:3) | — | нет файла в эталоне |
| `16_corrupt.jpg` | пусто (контроль) | 1 (ExifTool:1) | — | нет файла в эталоне |

«Факт до» = число тегов, которые чекер считает нарушениями (это не число строк дампа: технические `File:ImageWidth`, `PDF:PageCount`, `JFIF:*`, `Composite:ImageSize` в счёт не входят). Строки `ExifTool:*` в «факте до» — это поля `Error`/`Warning` от exiftool, которые чекер трактует как нарушение структуры файла (14 и 16).

## 2. Открываемость файла

| Файл | Ожидание | Факт Pillow / pypdf | Факт sips | Вердикт чекера |
|---|---|---|---|---|
| `01_jpg_full.jpg` (до) | файл открывается, 800x600, JPEG | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `01_jpg_full.jpg` (после) | файл открывается, 800x600, JPEG | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `02_jpg_clean.jpg` (до) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `02_jpg_clean.jpg` (после) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `03_png_text.png` (до) | файл открывается, 640x480 | Pillow: ок, 640x480 RGB PNG | sips:  ок 640x480 | ок |
| `03_png_text.png` (после) | файл открывается, 640x480 | Pillow: ок, 640x480 RGB PNG | sips:  ок 640x480 | ок |
| `04_png_clean.png` (до) | файл открывается | Pillow: ок, 640x480 RGB PNG | sips:  ок 640x480 | ок |
| `04_png_clean.png` (после) | файл открывается | Pillow: ок, 640x480 RGB PNG | sips:  ок 640x480 | ок |
| `05_pdf_full.pdf` (до) | файл открывается, 2 страницы, текст читается | pypdf: страниц=2, текста=204 симв. | — | ок |
| `05_pdf_full.pdf` (после) | файл открывается, 2 страницы, текст читается | pypdf: страниц=2, текста=204 симв. | — | ок |
| `06_pdf_clean.pdf` (до) | файл открывается, 2 страницы | pypdf: страниц=2, текста=204 симв. | — | ок |
| `06_pdf_clean.pdf` (после) | файл открывается, 2 страницы | pypdf: страниц=2, текста=204 симв. | — | ок |
| `07_pdf_embedded.pdf` (до) | файл открывается, вложение secret_note.txt на месте, 208 бай | pypdf: страниц=2, текста=204 симв. | — | ок |
| `07_pdf_embedded.pdf` (после) | файл открывается, вложение secret_note.txt на месте, 208 бай | pypdf: страниц=2, текста=204 симв. | — | ок |
| `08a_jpg_empty_artist.jpg` (до) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `08a_jpg_empty_artist.jpg` (после) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `08b_jpg_space_artist.jpg` (до) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `08b_jpg_space_artist.jpg` (после) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `09_jpg_gps_two_places.jpg` (до) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `09_jpg_gps_two_places.jpg` (после) | файл открывается | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `10_jpg_xmp_only.jpg` (до) | файл открывается (после удаления единственного APP1 сегмента | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `10_jpg_xmp_only.jpg` (после) | файл открывается (после удаления единственного APP1 сегмента | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `11_jpg_20mb_exact.jpg` (до) | файл открывается, 800x600 | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `11_jpg_20mb_exact.jpg` (после) | файл открывается, 800x600 | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `12_jpg_20mb_plus.jpg` (до) | ожидаемая реакция: понятная ошибка про размер, файл НЕ очища | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `12_jpg_20mb_plus.jpg` (после) | ожидаемая реакция: понятная ошибка про размер, файл НЕ очища | Pillow: ок, 800x600 RGB JPEG | sips:  ок 800x600 | ок |
| `14_empty.jpg` (до) | ожидаемая реакция: ошибка «пустой файл», не падение сервиса | Pillow: UnidentifiedImageError: cannot identify image file '/Users/hryshutsinamail.ru/.hermes/cache/scratch/kiber_testdata/14_empty.jpg' | sips:  размеры не получены | ПРОВАЛ: [открытие] изображение не декодируется: Pillow: Unidentified |
| `15_truncated.jpg` (до) | ожидаемая реакция: ошибка декодирования или явное предупрежд | Pillow: OSError: image file is truncated (32 bytes not processed) | sips:  ок 800x600 | ПРОВАЛ: [открытие] изображение не декодируется: Pillow: OSError: ima |
| `16_corrupt.jpg` (до) | ожидаемая реакция: ошибка формата | Pillow: UnidentifiedImageError: cannot identify image file '/Users/hryshutsinamail.ru/.hermes/cache/scratch/kiber_testdata/16_corrupt.jpg' | sips:  размеры не получены | ПРОВАЛ: [открытие] изображение не декодируется: Pillow: Unidentified |

## 3. Вложения PDF

| Файл | Ожидание (expected.json) | Факт «до» | Факт «после» |
|---|---|---|---|
| `05_pdf_full.pdf` | — | нет вложений | нет вложений |
| `06_pdf_clean.pdf` | — | нет вложений | нет вложений |
| `07_pdf_embedded.pdf` | {'secret_note.txt': 208} | {'secret_note.txt': 208} | {'secret_note.txt': 208} |

## 4. Итоги прогонов (фактические коды возврата)

| Прогон | Каталог | Файлов | С нарушениями | Нарушений | Код возврата |
|---|---|---|---|---|---|
| «до» (исходники) | `kiber_testdata` | 16 | 13 | 199 | **1** |
| «после» (эталон) | `_ref_cleaned` | 13 | 0 | 0 | **0** |

## 5. Расхождения и замечания

Автоматическая сверка `expected.json` с фактическим дампом «до» расхождений не выявила: каждое поле, которое набор ожидает увидеть до очистки, реально присутствует в файле.

### 5.1. Расхождения между ожиданиями набора и фактом (не подгонялись)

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

