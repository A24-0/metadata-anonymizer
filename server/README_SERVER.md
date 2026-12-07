# Серверный контур «Кибер-ХиХ» (`server/`)

Приём файлов, проверка формата и лимита 20 МиБ, временное хранение, очистка метаданных
через пакет `app`, одноразовая выдача результата и гарантированное удаление файлов.

Реализация — только стандартная библиотека Python 3.11 (`http.server.ThreadingHTTPServer`,
`email.parser` для multipart, `zipfile`, `xml.etree`). Внешние зависимости не нужны:
`pip install fastapi uvicorn` в этом окружении не проходит (нет доступа к индексу пакетов),
`fastapi`/`uvicorn` в `.venv` отсутствуют.

## Запуск

```bash
cd ~/Documents/kiber-hih-day1
source .venv/bin/activate
python -m server --host 127.0.0.1 --port 8000
```

Параметры: `--host` (по умолчанию `127.0.0.1`), `--port` (`8000`), `--tmp` (корень временного
хранения; по умолчанию новый каталог в системном temp или `$KIBER_HIH_TMP`), `--ttl` (время
жизни результата в секундах, по умолчанию 3600).

Строка `listening on http://127.0.0.1:8000 max_upload_bytes=20971520 tmp=...` означает, что
сервер поднялся. Проверка живости:

```bash
curl -s http://127.0.0.1:8000/health
# {"status": "ok", "formats": ["jpeg", "png", "pdf", "docx"], "max_upload_bytes": 20971520}
```

## Эндпоинты

| Метод | Путь | Что делает |
|---|---|---|
| `POST` | `/upload` | принять файл, проверить формат и лимит, очистить метаданные, вернуть контракт + `id` + `download_url` |
| `GET` | `/result/{id}` | одноразово отдать очищенный файл с `Content-Disposition` и именем от клиента |
| `GET` | `/health` | состояние, список форматов и лимит |

### `POST /upload`

Два равноправных способа передать файл:

1. `multipart/form-data`, поле `file` с `filename`:
   ```bash
   curl -F "file=@photo.jpg;filename=photo.jpg" http://127.0.0.1:8000/upload
   ```
2. Байтовый поток: `Content-Type: application/octet-stream` и имя в query:
   ```bash
   curl -H "Content-Type: application/octet-stream" \
        --data-binary @photo.jpg \
        "http://127.0.0.1:8000/upload?name=photo.jpg"
   ```

Обязательный заголовок в обоих случаях — `Content-Length` (chunked-передача стандартным
`http.server` не поддерживается: без `Content-Length` ответ `411 length_required`).

Имя файла из запроса используется только как отображаемое имя (`file.name` в ответе и
`Content-Disposition` при скачивании). В пути на диске оно не участвует: файл кладётся как
`<tmp>/uploads/<uuid4>/upload.<ext>`, расширение выбирается по фактическому формату.

Форматы определяются по сигнатуре: JPEG `FF D8 FF`, PNG `89 50 4E 47`, PDF `%PDF-`,
DOCX — ZIP-пакет с частью `word/document.xml`. Расширение — запасной признак, когда
сигнатура не распознана. Всё прочее — `415`.

Лимит — только на вход: `MAX_UPLOAD_BYTES = 20 * 1024 * 1024` (20 971 520 байт) в
`server/config.py`. Результат после очистки может быть меньше.

Успех — `200` и JSON по контракту пакета `app` плюс два ключа:

```json
{
  "file": {"name": "photo.jpg", "format": "jpeg", "size_bytes": 95162},
  "fields": [{"key": "author", "label": "Автор", "status": "removed", "value": null, "old_value": "..."}],
  "warnings": [],
  "report": {"removed": ["author"], "absent": [], "kept": [], "partial": false},
  "id": "72616c79b88f4e428b9f3182b81a594e",
  "download_url": "/result/72616c79b88f4e428b9f3182b81a594e"
}
```

Битый или обрезанный файл — тоже `200`, но по контракту: все поля `status="error"`,
причина в `warnings`, `id` и `download_url` равны `null` (скачивать нечего).

Ошибки валидации — 4xx, тело `{"code": ..., "message": ...}`:

| Код HTTP | `code` | Когда |
|---|---|---|
| 400 | `file_part_missing` | в multipart нет части с `filename` |
| 400 | `file_name_required` | octet-stream без `?name=` |
| 400 | `empty_upload` | тело файла пустое |
| 400 | `incomplete_body` | тело короче `Content-Length` |
| 411 | `length_required` | нет `Content-Length` |
| 413 | `file_too_large` | файл больше 20 МиБ (в ответе есть `max_upload_bytes`) |
| 415 | `unsupported_format` | формат не JPG/PNG/PDF/DOCX |
| 415 | `unsupported_media_type` | `Content-Type` не multipart и не octet-stream |
| 404 | `result_not_found` | id неизвестен, истёк или уже скачан |
| 405 | `method_not_allowed` | неподходящий метод |

### `GET /result/{id}`

Отдаёт очищенный файл: `Content-Type` по формату, `Content-Disposition: attachment` с
ASCII-запасным именем и `filename*=UTF-8''...` для кириллицы, `Cache-Control: no-store`,
`X-Content-Type-Options: nosniff`. Внутренних путей сервера нет ни в теле, ни в заголовках.
Ссылка одноразовая: повторный запрос по тому же `id` — `404`.

## Удаление файлов

* Исходная загрузка и промежуточный результат очистки живут в `<tmp>/uploads/<uuid>/` и
  удаляются в `finally` **до** отправки ответа — и при успехе, и при любой ошибке
  (415, 413, исключение обработчика).
* Очищенный файл лежит в `<tmp>/results/<id>/` и удаляется после чтения в память, перед
  отправкой тела; повторное скачивание невозможно.
* Записи, оставшиеся после оборванных соединений, вычищаются по TTL при каждом запросе
  (`purge_expired`).
* Тест `server/tests/test_server.py` после каждого сценария проверяет, что под временным
  корнем нет ни одного файла.

## Ограничения stdlib-реализации

* Нет chunked transfer-encoding — клиент обязан присылать `Content-Length`.
* Нет HTTP/2 и TLS — ставить за nginx/caddy (`client_max_body_size 21m;` и
  `proxy_request_buffering on;`).
* Реестр выданных `id` хранится в памяти процесса: после рестарта незабранные результаты
  недоступны (файлы добирает TTL-очистка).
* Нет аутентификации, квот и rate-limit — это уровень reverse proxy.

## Встраивание в общий сценарий

1. Фронтенд отправляет форму на `POST /upload` (multipart, поле `file`).
2. Получает контракт: рисует список полей по `status` (`found`/`removed`/`not_found`/`error`)
   и кнопку «Скачать очищенный файл», если `download_url != null`.
3. Кнопка ведёт на `GET /result/{id}` — сервер отдаёт файл с исходным именем и сразу удаляет его.
4. Если сервер стоит за прокси, `download_url` — относительный путь; при отдельном домене
   склеивайте с базовым адресом API.
5. Обратный прокси должен пропускать тело до 21 МиБ и не буферизовать ответ дольше TTL.

Альтернатива без HTTP-сервера: те же шаги внутри процесса —

```python
from app import clean
result = clean(path, out_path=tmp_out)
```

`server/bridge.py` — тонкая обёртка: определяет формат, вызывает `app.clean(...)`,
подставляет имя клиента в `result["file"]["name"]`, валидирует ответ через
`app.validate_result(result, "clean")` и возвращает байты очищенного файла.

## Тесты

```bash
cd ~/Documents/kiber-hih-day1
source .venv/bin/activate
python -m pytest server/tests -q
```

17 тестов, реальные HTTP-запросы через `http.client` к поднятому `ThreadingHTTPServer`:
JPG multipart, PDF octet-stream с кириллическим именем, DOCX (проверяется, что в
`docProps/core.xml` после очистки нет автора), XLSX → 415, ровно 20 МиБ → 200,
20 МиБ + 1 байт → 413, битый JPEG → 200 со `status=error`, повторное скачивание → 404,
неизвестный id → 404, multipart без файла → 400, octet-stream без имени → 400,
`text/plain` → 415, отсутствие путей сервера в ответах, попытка выйти из каталога через
имя файла, `DELETE /upload` → 405, пустота временного каталога после каждого запроса.

## Раздел для README.md

```markdown
## Серверный контур (`server/`)

Без внешних зависимостей (stdlib `ThreadingHTTPServer`). Запуск из корня проекта:

    source .venv/bin/activate
    python -m server --host 127.0.0.1 --port 8000 [--tmp DIR] [--ttl 3600]

* `POST /upload` — multipart (поле `file`) или `application/octet-stream?name=<файл>`
  с обязательным `Content-Length`. JPG, PNG, PDF, DOCX; лимит 20 МиБ
  (`20 * 1024 * 1024`, только на вход). Ответ — контракт `app` плюс `id` и `download_url`;
  битый файл — 200 со `status=error`, неподдерживаемый формат — 415, превышение — 413.
* `GET /result/{id}` — одноразовая выдача очищенного файла с именем от клиента
  (`Content-Disposition`), без внутренних путей сервера.
* `GET /health` — состояние, список форматов, лимит.
* Файлы: загрузка кладётся в `<tmp>/uploads/<uuid>/`, результат — в `<tmp>/results/<id>/`;
  обе директории удаляются в `finally` (загрузка — до ответа, результат — до отправки тела),
  плюс TTL-очистка брошенных записей. Имя клиента в путях не используется.
* Подробности, коды ошибок и ограничения — `server/README_SERVER.md`.
* Тесты: `python -m pytest server/tests -q` (17 сценариев, реальные HTTP-запросы).
```
