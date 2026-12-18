
const $ = (id) => document.getElementById(id);
let pyodide;
let currentText = "";
let userFileSelected = false;
let result = null;
let currentTab = "reject";
let busy = true;
let runtimeAttempt = 0;
const MAX_TABLE_ROWS = 250; // The downloads always hold every row.

function setBusy(value) {
  busy = value;
  for (const id of ["file", "model", "sample", "validate", "template"]) $(id).disabled = value;
  $("dropzone").setAttribute("aria-disabled", String(value));
}

function summaryData() {
  const { valid_rows, rejected_rows, rejects_csv, valid_csv, ...summary } = result;
  return summary;
}

function downloadFile(name, contents, mime) {
  const blob = new Blob([contents], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url; anchor.download = name; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
setBusy(true);

const setStatus = (status) => { $("status").textContent = status; };
const setValue = (id, value) => { $(id).textContent = String(value); };

function presentTable(rows, keys, errorColumn) {
  const container = $("table-container");
  container.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "No records in this category.";
    container.append(empty);
    return;
  }
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const header = document.createElement("tr");
  for (const key of keys) {
    const th = document.createElement("th"); th.textContent = key; header.append(th);
  }
  thead.append(header); table.append(thead);
  const tbody = document.createElement("tbody");
  for (const row of rows.slice(0, MAX_TABLE_ROWS)) {
    const tr = document.createElement("tr");
    for (const key of keys) {
      const cell = document.createElement("td");
      cell.textContent = row[key] == null ? "—" : String(row[key]);
      if (key === errorColumn) cell.className = "error-cell";
      cell.title = cell.textContent;
      tr.append(cell);
    }
    tbody.append(tr);
  }
  table.append(tbody); container.append(table);
}

function clearResult(message = "Load a sample or select your own CSV to see the data quality report.") {
  result = null;
  for (const id of ["rows-read", "rows-valid", "rows-rejected", "rows-loaded"]) setValue(id, "—");
  setValue("deduped", "Duplicates dropped: —");
  setValue("errors", "Errors: —");
  setValue("result-label", "READY TO TEST");
  setValue("row-caption", "Row-level errors include the field and reason.");
  for (const id of ["download", "download-valid", "download-summary"]) $(id).disabled = true;
  const empty = document.createElement("div");
  empty.className = "empty";
  empty.textContent = message;
  $("table-container").replaceChildren(empty);
}

function failInput(message) {
  currentText = "";
  userFileSelected = false;
  setValue("filename", "No feed loaded");
  clearResult(message);
  setStatus(message);
}

function shownNote(count) {
  return count > MAX_TABLE_ROWS ? ` · showing the first ${MAX_TABLE_ROWS}, download for all` : "";
}

function errorSummary() {
  const counts = Object.entries(result.error_counts_by_type || {}).sort((a, b) => b[1] - a[1]);
  if (!counts.length) return "Errors: 0";
  const [type, count] = counts[0];
  return `Errors: ${result.rejected_rows.length} · most common ${type} (${count})`;
}

function renderTab(tab) {
  currentTab = tab;
  for (const name of ["reject", "valid", "json"]) {
    $(name + "-tab").classList.toggle("active", name === tab);
    $(name + "-tab").setAttribute("aria-selected", name === tab ? "true" : "false");
  }
  if (!result) return;
  if (tab === "reject") {
    presentTable(result.rejected_rows, ["source_row_number", "field", "error_type", "error_message", "raw_value"], "error_message");
    setValue("row-caption", `${result.rejected_rows.length} detailed error record(s), one per error${shownNote(result.rejected_rows.length)}`);
  } else if (tab === "valid") {
    presentTable(result.valid_rows, Object.keys(result.valid_rows[0] || {}));
    setValue("row-caption", `${result.rows_valid} rows accepted by Pydantic${shownNote(result.rows_valid)}`);
  } else {
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(summaryData(), null, 2);
    $("table-container").replaceChildren(pre);
    setValue("row-caption", "Machine-readable batch metrics");
  }
}

async function validate() {
  if (!pyodide || !currentText) return;
  clearResult("Validation is running…");
  setValue("result-label", "VALIDATING");
  setBusy(true);
  setStatus("Running Pydantic checks…");
  // Yield one paint frame before synchronous Python processing.
  await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
  try {
    pyodide.globals.set("csv_text", currentText);
    pyodide.globals.set("selected_model", $("model").value);
    const json = pyodide.runPython("from etlguard.browser_demo import validate_csv; validate_csv(csv_text, selected_model)");
    result = JSON.parse(json);
    setValue("rows-read", result.rows_read);
    setValue("rows-valid", result.rows_valid);
    setValue("rows-rejected", result.rows_rejected);
    setValue("rows-loaded", result.rows_loaded_sqlite);
    setValue("deduped", `Duplicates dropped: ${result.duplicates_dropped}`);
    setValue("errors", errorSummary());
    setValue("result-label", "VALIDATED LOCALLY");
    for (const id of ["download", "download-valid", "download-summary"]) $(id).disabled = false;
    renderTab("reject");
    setStatus("Validation complete");
  } catch (error) {
    console.error(error);
    clearResult("Validation failed. Check the selected CSV and schema, then try again.");
    setValue("result-label", "VALIDATION ERROR");
    setStatus(`Validation error: ${(String(error.message || error).match(/^[A-Za-z]+(?:Error|Exception):[^\n]*/m)?.[0] || String(error.message || error)).slice(0, 180)}`);
  } finally {
    pyodide.globals.delete("csv_text");
    pyodide.globals.delete("selected_model");
    setBusy(false);
  }
}

async function sample() {
  if (!pyodide) return;
  setBusy(true);
  const model = $("model").value.toLowerCase();
  try {
    const response = await fetch(`samples/${model}s_messy.csv`);
    if (!response.ok) throw new Error("Sample missing");
    currentText = await response.text();
    userFileSelected = false;
    setValue("filename", `${model}s_messy.csv (synthetic sample)`);
    await validate();
  } catch (error) { failInput(`Could not load sample: ${String(error.message || error)}`); }
  finally { setBusy(false); }
}

async function loadFile(file) {
  if (!file || !pyodide || busy) return;
  if (!file.name.toLowerCase().endsWith(".csv")) { failInput("Select a .csv file"); return; }
  if (file.size > 5_000_000) { failInput("Browser demo accepts CSV files up to 5 MB"); return; }
  setBusy(true);
  setStatus("Reading CSV…");
  try {
    currentText = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
    if (!currentText.trim()) throw new Error("The selected CSV is empty");
    userFileSelected = true;
    setValue("filename", file.name);
    await validate();
  } catch (error) {
    failInput(`Could not read CSV: ${String(error.message || error)}`);
  } finally { setBusy(false); }
}

$("dropzone").addEventListener("click", () => { if (!busy) $("file").click(); });
$("dropzone").addEventListener("keydown", (e) => { if (!busy && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); $("file").click(); } });
$("file").addEventListener("change", (e) => loadFile(e.target.files[0]));
$("dropzone").addEventListener("dragover", (e) => { e.preventDefault(); $("dropzone").classList.add("dragging"); });
$("dropzone").addEventListener("dragleave", (e) => {
  // Moving over the icon or text inside the zone fires dragleave too; keep the highlight.
  if (!$("dropzone").contains(e.relatedTarget)) $("dropzone").classList.remove("dragging");
});
$("dropzone").addEventListener("drop", (e) => { e.preventDefault(); $("dropzone").classList.remove("dragging"); loadFile(e.dataTransfer.files[0]); });
$("sample").addEventListener("click", sample);
$("validate").addEventListener("click", validate);
$("model").addEventListener("change", () => userFileSelected ? validate() : sample());
for (const tab of ["reject", "valid", "json"]) $(tab + "-tab").addEventListener("click", () => renderTab(tab));
$("download").addEventListener("click", () => {
  if (result) downloadFile(`etlguard_${result.model.toLowerCase()}_rejects.csv`, "\ufeff" + result.rejects_csv, "text/csv;charset=utf-8");
});
$("download-valid").addEventListener("click", () => {
  if (result) downloadFile(`etlguard_${result.model.toLowerCase()}_valid.csv`, "\ufeff" + result.valid_csv, "text/csv;charset=utf-8");
});
$("download-summary").addEventListener("click", () => {
  if (result) downloadFile(`etlguard_${result.model.toLowerCase()}_summary.json`, JSON.stringify(summaryData(), null, 2), "application/json");
});
$("template").addEventListener("click", () => {
  if (!pyodide || busy) return;
  pyodide.globals.set("selected_model", $("model").value);
  try {
    const template = pyodide.runPython("from etlguard.browser_demo import schema_template; schema_template(selected_model)");
    downloadFile(`etlguard_${$("model").value.toLowerCase()}_template.csv`, template, "text/csv;charset=utf-8");
  } finally { pyodide.globals.delete("selected_model"); }
});

async function startRuntime() {
  setBusy(true);
  $("retry-runtime").hidden = true;
  clearResult("Loading Python. The first visit downloads the runtime and may take a moment.");
  try {
    setStatus("Loading Pyodide runtime…");
    const { loadPyodide } = await import(`https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.mjs?attempt=${runtimeAttempt++}`);
    pyodide = await loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/" });
    setStatus("Loading Pydantic v2 and SQLite…");
    await pyodide.loadPackage(["pydantic", "sqlite3"]);
    const response = await fetch("etlguard_core.zip");
    if (!response.ok) throw new Error("Python core bundle unavailable");
    pyodide.FS.writeFile("/tmp/etlguard_core.zip", new Uint8Array(await response.arrayBuffer()));
    pyodide.runPython("import sys; sys.path.insert(0, '/tmp/etlguard_core.zip')");
    setStatus("Python engine ready");
    await sample();
  } catch (error) {
    pyodide = undefined;
    setBusy(true);
    setStatus(`Could not start browser Python: ${String(error).slice(0, 140)}`);
    $("retry-runtime").hidden = false;
  }
}
$("retry-runtime").addEventListener("click", startRuntime);
await startRuntime();
