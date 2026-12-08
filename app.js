const MAX_BYTES = 20 * 1024 * 1024;
const ALLOWED = [".jpg", ".jpeg", ".png", ".pdf", ".docx"];

const el = (id) => document.getElementById(id);

const state = {
  file: null,
  result: null,
  objectUrl: null,
};

const WARNING_TEXT = {
  pdf_has_embedded_files_not_cleaned: "В PDF есть вложенные файлы. Они не очищаются и остаются внутри документа.",
  clean_partial: "Часть полей не удалось удалить, файл остался работоспособным.",
  clean_no_out_path: "Очищенная копия не записана.",
  unsupported_format: "Формат файла не поддерживается.",
  parse_failed: "Файл повреждён, прочитать служебные поля не удалось.",
  empty_value: "Поле в файле присутствовало, но значение пустое.",
  metadata_conflict: "Значение есть в нескольких источниках и они расходятся.",
  mpf_offset_repaired: "Указатели второго кадра были повреждены и пересчитаны.",
  docx_no_properties: "В документе нет блока служебных свойств.",
  pdf_empty_document: "PDF не содержит объектов, метаданных в нём нет.",
  pdf_attachments: "Вложение",
  unreadable_file: "Файл не читается.",
};

const formatSize = (bytes) => {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
  return `${(bytes / 1024 / 1024).toFixed(2)} МБ`;
};

const setError = (message) => {
  const box = el("error-box");
  if (!message) {
    box.hidden = true;
    box.textContent = "";
    return;
  }
  box.hidden = false;
  box.textContent = message;
};

const setProgress = (on) => {
  el("progress").hidden = !on;
  el("submit-btn").disabled = on || !state.file;
};

const pickFile = (file) => {
  setError("");
  if (!file) return;
  const name = file.name.toLowerCase();
  if (!ALLOWED.some((ext) => name.endsWith(ext))) {
    setError("Поддерживаются JPG, PNG, PDF и DOCX. Этот файл не подойдёт.");
    return;
  }
  if (file.size > MAX_BYTES) {
    setError(`Файл ${formatSize(file.size)} больше лимита 20 МБ.`);
    return;
  }
  if (file.size === 0) {
    setError("Файл пустой.");
    return;
  }
  state.file = file;
  el("drop-hint").hidden = true;
  el("file-chip").hidden = false;
  el("file-name").textContent = file.name;
  el("file-size").textContent = formatSize(file.size);
  el("submit-btn").disabled = false;
};

const resetFile = () => {
  state.file = null;
  el("file-input").value = "";
  el("drop-hint").hidden = false;
  el("file-chip").hidden = true;
  el("submit-btn").disabled = true;
  setError("");
};

const cellFor = (field, phase) => {
  const tr = document.createElement("tr");
  const label = document.createElement("td");
  label.textContent = field.label;
  const value = document.createElement("td");

  if (phase === "before") {
    if (field.status === "found" || field.status === "removed") {
      value.textContent = field.old_value || field.value || "—";
    } else if (field.status === "error") {
      tr.className = "is-error";
      value.textContent = "ошибка чтения";
    } else {
      tr.className = "is-empty";
      value.textContent = "не найдено";
    }
  } else {
    if (field.status === "removed") {
      const badge = document.createElement("span");
      badge.className = "badge badge--removed";
      badge.textContent = "удалено";
      value.appendChild(badge);
      tr.className = "is-removed";
    } else if (field.status === "found") {
      value.textContent = field.value || "—";
      const badge = document.createElement("span");
      badge.className = "badge badge--kept";
      badge.textContent = "осталось";
      value.appendChild(badge);
    } else if (field.status === "error") {
      tr.className = "is-error";
      value.textContent = "не прочитано";
    } else {
      tr.className = "is-empty";
      value.textContent = "не найдено";
    }
  }

  tr.append(label, value);
  return tr;
};

const renderResult = (data) => {
  const before = el("before-body");
  const after = el("after-body");
  before.replaceChildren();
  after.replaceChildren();

  (data.fields || []).forEach((field) => {
    before.appendChild(cellFor(field, "before"));
    after.appendChild(cellFor(field, "after"));
  });

  const removed = data.report ? data.report.removed.length : (data.fields || []).filter((f) => f.status === "removed").length;
  const absent = data.report ? data.report.absent.length : (data.fields || []).filter((f) => f.status === "not_found").length;
  const kept = data.report ? data.report.kept.length : (data.fields || []).filter((f) => f.status === "found").length;
  const failed = (data.fields || []).filter((f) => f.status === "error").length;

  const summary = el("summary");
  summary.replaceChildren();
  const chips = [
    ["удалено", removed, "chip--ok"],
    ["не найдено", absent, ""],
    ["осталось", kept, kept ? "chip--warn" : ""],
  ];
  if (failed) chips.push(["ошибок", failed, "chip--warn"]);
  chips.forEach(([label, value, cls]) => {
    const chip = document.createElement("span");
    chip.className = `chip ${cls}`.trim();
    chip.innerHTML = `<strong>${value}</strong> ${label}`;
    summary.appendChild(chip);
  });

  const warnBox = el("warnings");
  const warnList = el("warnings-list");
  warnList.replaceChildren();
  const warnings = data.warnings || [];
  if (warnings.length) {
    warnings.forEach((raw) => {
      const code = String(raw).split(":")[0].trim();
      const detail = String(raw).split(":").slice(1).join(":").trim();
      const text = WARNING_TEXT[code];
      const li = document.createElement("li");
      if (text) {
        const span = document.createElement("span");
        span.textContent = text + " ";
        li.appendChild(span);
        if (detail) {
          const code_el = document.createElement("code");
          code_el.textContent = detail;
          li.appendChild(code_el);
        }
      } else {
        li.textContent = raw;
      }
      warnList.appendChild(li);
    });
    warnBox.hidden = false;
  } else {
    warnBox.hidden = true;
  }

  const title = el("result-title");
  const sub = el("result-sub");
  const hasErrors = failed > 0;
  title.textContent = hasErrors ? "Файл прочитать не удалось" : "Очистка завершена";
  sub.textContent = `${data.file.name} · ${data.file.format.toUpperCase()} · ${formatSize(data.file.size_bytes)}`;

  el("raw-json").textContent = JSON.stringify(data, null, 2);
  el("download-btn").disabled = !data.download_url;
  el("download-btn").textContent = data.download_url ? "Скачать очищенный файл" : "Скачивание недоступно";
  el("result").hidden = false;
  el("result").scrollIntoView({ behavior: "smooth", block: "start" });
};

const submit = async (event) => {
  event.preventDefault();
  if (!state.file) return;
  if (/github\.io$/.test(location.hostname)) {
    setError("Это статическая демонстрация: серверная часть на GitHub Pages не запущена.");
    return;
  }
  setError("");
  setProgress(true);
  const body = new FormData();
  body.append("file", state.file, state.file.name);

  try {
    const response = await fetch("/upload", { method: "POST", body });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = payload.message || `Сервер ответил кодом ${response.status}`;
      setError(message);
      return;
    }
    state.result = payload;
    renderResult(payload);
  } catch (error) {
    setError("Сервер недоступен. Проверьте, что он запущен, и попробуйте снова.");
  } finally {
    setProgress(false);
  }
};

const download = async () => {
  const data = state.result;
  if (!data || !data.download_url) return;
  const button = el("download-btn");
  button.disabled = true;
  button.textContent = "Готовим файл…";
  try {
    const response = await fetch(data.download_url);
    if (!response.ok) throw new Error(String(response.status));
    const blob = await response.blob();
    if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
    state.objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = state.objectUrl;
    link.download = data.file.name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    button.textContent = "Скачать ещё раз";
  } catch (error) {
    setError("Файл уже забран или устарел. Загрузите его заново.");
    button.textContent = "Скачивание недоступно";
    return;
  } finally {
    button.disabled = false;
  }
};

const init = () => {
  const input = el("file-input");
  const isStaticHost = /github\.io$/.test(location.hostname);
  if (isStaticHost) {
    const note = el("demo-note");
    note.hidden = false;
    el("submit-btn").disabled = true;
    el("submit-btn").textContent = "Демо без сервера";
  }

  const zone = el("upload-form");

  el("browse").addEventListener("click", (event) => {
    event.stopPropagation();
    input.click();
  });
  zone.addEventListener("click", (event) => {
    if (event.target.closest("button") || event.target.closest("input")) return;
    input.click();
  });
  input.addEventListener("change", () => pickFile(input.files[0]));

  ["dragenter", "dragover"].forEach((type) => {
    zone.addEventListener(type, (event) => {
      event.preventDefault();
      zone.classList.add("is-over");
    });
  });
  ["dragleave", "drop"].forEach((type) => {
    zone.addEventListener(type, (event) => {
      event.preventDefault();
      zone.classList.remove("is-over");
    });
  });
  zone.addEventListener("drop", (event) => {
    const file = event.dataTransfer && event.dataTransfer.files[0];
    if (file) pickFile(file);
  });

  el("clear-file").addEventListener("click", (event) => {
    event.stopPropagation();
    resetFile();
    el("result").hidden = true;
  });

  el("upload-form").addEventListener("submit", submit);
  el("download-btn").addEventListener("click", download);
};

document.addEventListener("DOMContentLoaded", init);
