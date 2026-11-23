"use strict";

/* Line ranges and helpers for attached files.
   A snippet attached from a file keeps its whole text only in browser
   memory (frag.full); what travels to the server is frag.code, which is
   the chosen segment (frag.from / frag.to, counted from 1 and
   inclusive). The pure functions do not touch the DOM. */

var ATTACHMENT_LIMITS = {
  maxFiles: 30,                // cap of snippets in the send
  maxTotalBytes: 1024 * 1024,  // cap of total text in the send
  warnLines: 2000,             // more lines: unchecked by default
  warnBytes: 200 * 1024,       // more bytes: unchecked by default
  maxCandidates: 300           // supported files read at once
};

// Folder names that are ignored (lowercase).
var IGNORED_FOLDERS = [
  "build", ".git", ".gradle", ".idea", "node_modules", "pods", "deriveddata"
];

function normalizeNewlines(text) {
  return text.replace(/\r\n?/g, "\n");
}

function countLines(text) {
  if (!text) { return 0; }
  var n = text.split("\n").length;
  return text.charAt(text.length - 1) === "\n" ? n - 1 : n;
}

function formatSize(bytes) {
  if (bytes < 1024) { return bytes + " B"; }
  if (bytes < 1024 * 1024) { return (bytes / 1024).toFixed(1) + " KB"; }
  return (bytes / (1024 * 1024)).toFixed(2) + " MB";
}

// Base name: without folders (folder names can also be sensitive and
// are never sent).
function baseName(path) {
  var parts = String(path).split(/[\\\/]/);
  return parts[parts.length - 1];
}

function extensionOf(name) {
  var i = String(name || "").lastIndexOf(".");
  return i > 0 ? name.slice(i).toLowerCase() : "";
}

function isSupportedExtension(name) {
  return supportedExtensions().indexOf(extensionOf(name)) !== -1;
}

// relative path like "folder/sub/File.kt" (webkitRelativePath). The root
// folder chosen by the human is not ignored even if it is called "build".
function inIgnoredFolder(relativePath) {
  var parts = String(relativePath || "").split("/");
  parts.pop();
  parts.shift();
  return parts.some(function (part) {
    return IGNORED_FOLDERS.indexOf(part.toLowerCase()) !== -1;
  });
}

function lineSegment(full, from, to) {
  if (from === null || from === undefined) { return full; }
  var lines = full.split("\n");
  if (full.charAt(full.length - 1) === "\n") { lines.pop(); }
  return lines.slice(from - 1, to).join("\n");
}

/* Reads "from" and "to" (texts). Empty = no limit on that side.
   Returns {from, to, error}; from and to are null if the range covers
   the whole file. */
function parseRange(fromText, toText, total) {
  var f = String(fromText).trim();
  var e = String(toText).trim();
  if ((f && !/^\d+$/.test(f)) || (e && !/^\d+$/.test(e))) {
    return { error: t("range.integers") };
  }
  var from = f ? parseInt(f, 10) : 1;
  var to = e ? parseInt(e, 10) : total;
  if (from < 1 || to > total || from > to) {
    return { error: t("range.bounds", { total: total }) };
  }
  if (from === 1 && to === total) { return { from: null, to: null }; }
  return { from: from, to: to };
}

function isAttachment(frag) {
  return typeof frag.full === "string";
}

// Range text for the chip, for example "120-160" (or "" if it is whole).
function rangeText(frag) {
  if (!isAttachment(frag) || frag.from === null || frag.from === undefined) {
    return "";
  }
  return frag.from + "-" + frag.to;
}

function chipDetail(frag) {
  var lines = countLines(frag.code || "");
  var range = rangeText(frag);
  var linesText = t("range.lines", { count: lines });
  return range ? range + " (" + linesText + ")" : linesText;
}

/* ---- Range fields of the snippet dialog ---- */

// Called when the dialog opens: shows the range only for attachments.
function prepareRangeDialog(frag) {
  var attached = !!frag && isAttachment(frag);
  $("frag-range").hidden = !attached;
  $("frag-code").readOnly = attached;
  if (!attached) { return; }
  var total = countLines(frag.full);
  $("frag-from").value = frag.from === null ? "" : String(frag.from);
  $("frag-to").value = frag.to === null ? "" : String(frag.to);
  $("frag-from").max = String(total);
  $("frag-to").max = String(total);
  $("frag-range-note").textContent = t("range.note", { total: total });
}

// Validates the range fields of the dialog; returns {from, to, error}.
function readRangeDialog(frag) {
  return parseRange($("frag-from").value, $("frag-to").value,
    countLines(frag.full));
}

// Refreshes the shown segment when "from" or "to" change.
function updateDialogSegment() {
  if (!editingFrag || !isAttachment(editingFrag)) { return; }
  var range = readRangeDialog(editingFrag);
  $("error-frag").textContent = range.error || "";
  if (!range.error) {
    $("frag-code").value =
      lineSegment(editingFrag.full, range.from, range.to);
  }
}

function applyRange(frag, range) {
  frag.from = range.from;
  frag.to = range.to;
  frag.code = lineSegment(frag.full, range.from, range.to);
}
