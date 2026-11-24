"use strict";

/* Attach files or a project folder.
   Reading happens 100% in the browser (File.text()): the server receives
   no paths and does not read the disk. The supported files are listed in
   a dialog with checkboxes; each chosen file becomes a snippet (chip)
   whose name is the base name (without folders) and which keeps the
   whole text in memory so a line range can be chosen later (ranges.js). */

var attRows = []; // one per file listed in the selection dialog

function initAttachments() {
  buildAttachMenu();
  initImages();
  ["att-input-files", "att-input-folder"].forEach(function (id) {
    $(id).addEventListener("change", function () {
      var files = Array.prototype.slice.call($(id).files);
      $(id).value = ""; // allows choosing the same again
      processFiles(files).catch(function (error) {
        $("send-error").textContent = error.message;
      });
    });
  });
  $("btn-att-all").addEventListener("click", function () { checkAll(true); });
  $("btn-att-none").addEventListener("click", function () { checkAll(false); });
  $("btn-att-cancel").addEventListener("click", closeAttachmentsDialog);
  $("btn-att-close").addEventListener("click", closeAttachmentsDialog);
  $("btn-att-add").addEventListener("click", addSelected);
  $("frag-from").addEventListener("input", updateDialogSegment);
  $("frag-to").addEventListener("input", updateDialogSegment);
}

/* A single "+" button with the attach menu (menu.js), at the bottom left
   of the compose box; it opens upwards. Called again when
   the language changes: its labels are set when it is created. */
function buildAttachMenu() {
  var holder = $("attach-menu");
  var previous = $("btn-add-attachment");
  var disabled = !!(previous && previous.disabled);
  holder.textContent = "";
  var menu = actionMenu("attach", [
    { text: t("attach.folder"), action: function () { $("att-input-folder").click(); } },
    { text: t("attach.files"), action: function () {
      $("att-input-files").accept = supportedExtensions().join(",");
      $("att-input-files").click();
    } },
    { text: t("attach.snippet"), action: function () { openFragmentDialog(null); } },
    { text: t("attach.image"), action: function () { $("att-input-images").click(); } }
  ], { text: "+", title: t("attach.title"), id: "btn-add-attachment",
       label: t("attach.label"), className: "attach-menu menu-up menu-start" });
  holder.appendChild(menu);
  $("btn-add-attachment").disabled = disabled;
}

function closeAttachmentsDialog() {
  var dialog = $("dialog-attachments");
  if (dialog.open) { dialog.close(); }
}

/* ---- Classify and read ---- */

function classifyFiles(files) {
  var result = { candidates: [], ignored: 0, unsupported: 0 };
  files.forEach(function (file) {
    if (inIgnoredFolder(file.webkitRelativePath)) {
      result.ignored += 1;
    } else if (!isSupportedExtension(file.name)) {
      result.unsupported += 1;
    } else {
      result.candidates.push(file);
    }
  });
  return result;
}

async function readFile(file) {
  var rel = file.webkitRelativePath || "";
  var parts = rel.split("/");
  parts.pop();
  var row = {
    name: baseName(file.name),
    location: parts.join("/"), // only shown on this page
    text: "", lines: null, bytes: file.size,
    checked: false, blocker: "", notice: "", nodes: null
  };
  if (file.size > ATTACHMENT_LIMITS.maxTotalBytes) {
    row.blocker = t("attach.overTotal", { size: formatSize(ATTACHMENT_LIMITS.maxTotalBytes) });
    return row;
  }
  try {
    row.text = normalizeNewlines(await file.text());
  } catch (error) {
    row.blocker = t("attach.unreadable");
    return row;
  }
  if (row.text.indexOf("\u0000") !== -1) {
    row.blocker = t("attach.notText");
    row.text = "";
    return row;
  }
  row.lines = countLines(row.text);
  return row;
}

function computeNotices(rows) {
  var count = {};
  rows.forEach(function (row) {
    var key = row.name.toLowerCase();
    count[key] = (count[key] || 0) + 1;
  });
  rows.forEach(function (row) {
    var notices = [];
    var large = row.lines > ATTACHMENT_LIMITS.warnLines ||
      row.bytes > ATTACHMENT_LIMITS.warnBytes;
    if (large && !row.blocker) {
      notices.push(t("attach.large", {
        lines: ATTACHMENT_LIMITS.warnLines, size: formatSize(ATTACHMENT_LIMITS.warnBytes)
      }));
    }
    if (count[row.name.toLowerCase()] > 1) {
      notices.push(t("attach.sameName"));
    }
    row.notice = row.blocker ? row.blocker : notices.join(" ");
    row.checked = !large && !row.blocker;
  });
}

async function processFiles(files) {
  $("send-error").textContent = "";
  if (!files.length) { return; }
  var result = classifyFiles(files);
  var exts = supportedExtensions().join(", ");
  if (!result.candidates.length) {
    $("send-error").textContent = t("attach.noneSupported", { list: exts, total: files.length });
    return;
  }
  if (result.candidates.length > ATTACHMENT_LIMITS.maxCandidates) {
    $("send-error").textContent = t("attach.tooMany", {
      found: result.candidates.length, max: ATTACHMENT_LIMITS.maxCandidates
    });
    return;
  }
  var rows = await Promise.all(result.candidates.map(readFile));
  rows.sort(function (a, b) {
    return a.name.toLowerCase().localeCompare(b.name.toLowerCase()) ||
      a.location.localeCompare(b.location);
  });
  computeNotices(rows);
  openAttachmentsDialog(rows, result, files.length, exts);
}

/* ---- Selection dialog ---- */

function openAttachmentsDialog(rows, result, total, exts) {
  attRows = rows;
  $("att-summary").textContent = t("attach.summary", {
    total: total, list: exts, supported: rows.length, other: result.unsupported,
    folders: IGNORED_FOLDERS.join("/, "), ignored: result.ignored
  });
  var withLocation = rows.some(function (row) { return row.location; });
  $("att-col-location").hidden = !withLocation;
  var body = $("att-body");
  body.textContent = "";
  rows.forEach(function (row, i) {
    body.appendChild(buildRow(row, i, withLocation));
  });
  $("error-att").textContent = "";
  evaluateSelection();
  $("dialog-attachments").showModal();
  rows[0].nodes.check.focus();
}

function buildRow(row, i, withLocation) {
  var tr = document.createElement("tr");
  var cell = function () { var td = document.createElement("td"); tr.appendChild(td); return td; };
  var check = document.createElement("input");
  check.type = "checkbox";
  check.checked = row.checked;
  check.disabled = !!row.blocker;
  check.setAttribute("aria-label", t("attach.includeLabel", { number: i + 1, name: row.name }));
  check.addEventListener("change", function () {
    row.checked = check.checked;
    evaluateSelection();
  });
  cell().appendChild(check);
  var input = document.createElement("input");
  input.type = "text";
  input.value = row.name;
  input.spellcheck = false;
  input.disabled = !!row.blocker;
  input.setAttribute("aria-label", t("attach.nameLabel", { number: i + 1 }));
  input.addEventListener("input", function () {
    row.name = input.value;
    evaluateSelection();
  });
  cell().appendChild(input);
  cell().textContent = row.lines === null ? "-" : String(row.lines);
  cell().textContent = formatSize(row.bytes);
  if (withLocation) { cell().textContent = row.location || "-"; }
  var notices = cell();
  var notice = el("span", row.notice, "notice");
  var error = el("span", "", "error");
  notices.appendChild(notice);
  notices.appendChild(document.createTextNode(" "));
  notices.appendChild(error);
  row.nodes = { check: check, input: input, error: error };
  return tr;
}

function checkAll(value) {
  attRows.forEach(function (row) {
    if (row.blocker) { return; }
    row.checked = value;
    row.nodes.check.checked = value;
  });
  evaluateSelection();
}

/* Name error of a checked row, or "". `used` counts the names of the
   checked rows. */
function nameError(row, used) {
  var name = row.name.trim();
  if (!name) { return t("attach.nameRequired"); }
  if (/[\\\/]/.test(name)) { return t("attach.noFolders"); }
  if (!isSupportedExtension(name)) {
    return t("attach.unsupportedExtension", { list: supportedExtensions().join(", ") });
  }
  if (used[name.toLowerCase()] > 1) {
    return t("attach.repeatedName");
  }
  if (fragmentNamed(name, null)) {
    return t("attach.snippetExists");
  }
  return "";
}

/* Checks names and caps, paints the errors and enables "Add". */
function evaluateSelection() {
  var checked = attRows.filter(function (row) { return row.checked; });
  var used = {};
  checked.forEach(function (row) {
    var key = row.name.trim().toLowerCase();
    used[key] = (used[key] || 0) + 1;
  });
  var hasError = false;
  attRows.forEach(function (row) {
    var text = row.checked ? nameError(row, used) : "";
    row.nodes.error.textContent = text;
    hasError = hasError || !!text;
  });
  var bytes = checked.reduce(function (sum, row) { return sum + row.bytes; }, 0);
  state.fragments.forEach(function (frag) { bytes += (frag.code || "").length; });
  var count = checked.length + state.fragments.length;
  var message = t("attach.status", {
    checked: checked.length, count: count, max: ATTACHMENT_LIMITS.maxFiles,
    size: formatSize(bytes), maxSize: formatSize(ATTACHMENT_LIMITS.maxTotalBytes)
  });
  var blocker = "";
  if (!checked.length) { blocker = t("attach.checkOne"); }
  else if (count > ATTACHMENT_LIMITS.maxFiles) {
    blocker = t("attach.tooManySnippets", { max: ATTACHMENT_LIMITS.maxFiles });
  } else if (bytes > ATTACHMENT_LIMITS.maxTotalBytes) {
    blocker = t("attach.tooMuchText", { size: formatSize(ATTACHMENT_LIMITS.maxTotalBytes) });
  } else if (hasError) { blocker = t("attach.fixNames"); }
  $("att-status").textContent = message + (blocker ? " " + blocker : "");
  $("btn-att-add").disabled = !!blocker;
  return !blocker;
}

function addSelected() {
  if (!evaluateSelection()) { return; }
  attRows.filter(function (row) { return row.checked; }).forEach(function (row) {
    state.fragments.push({
      filename: row.name.trim(),
      label: "",
      code: row.text,
      mode: "auto",
      full: row.text, // memory only; code travels to the server
      from: null,
      to: null
    });
  });
  attRows = [];
  closeAttachmentsDialog();
  renderFragments();
}
