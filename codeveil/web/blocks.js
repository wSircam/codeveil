"use strict";

/* Chat fragments: dialog with the versions of a fragment that were sent.
   Each version is shown with the REAL names (the server restores it
   with the chat map); "As sent" shows the obfuscated text that travelled
   and "Changes" the line diff against the previous stored version (built
   by the server with difflib). The data is requested on open:
   GET /api/chats/<id>/blocks/<block_id>. */

var blockViewer = { data: null, index: 0, view: "code" };

/* "v2 - message 3" (or only "v2" if the version has no message). */
function versionLabel(version) {
  if (version.message) { return t("block.versionMessage", { n: version.n, message: version.message }); }
  return "v" + version.n;
}

/* Lines to show in the chosen view: [{className, text}]. In "changes"
   the prefix (+, -) goes with the color so as not to depend on it alone. */
function viewLines(version, view) {
  if (!version) { return []; }
  if (view === "sent") {
    return [{ className: "", text: version.sent || "" }];
  }
  if (view === "changes" && version.changes) {
    return version.changes.map(function (change) {
      if (change.type === "added") { return { className: "diff-added", text: "+ " + change.text }; }
      if (change.type === "removed") { return { className: "diff-removed", text: "- " + change.text }; }
      if (change.type === "skip") { return { className: "diff-skip", text: "  ... " + serverText(change.text) }; }
      return { className: "", text: "  " + change.text };
    });
  }
  return [{ className: "", text: version.code || "" }];
}

/* Text of the current view (for "Copy"). */
function viewText(version, view) {
  return viewLines(version, view).map(function (line) { return line.text; }).join("\n");
}

async function openBlock(chatId, block) {
  var dialog = $("dialog-block");
  $("block-title").textContent = block.filename_real +
    (block.label ? " [" + block.label + "]" : "");
  $("error-block").textContent = "";
  $("block-versions").textContent = "";
  $("block-code").textContent = t("common.loading");
  blockViewer = { data: null, index: 0, view: "code" };
  if (!dialog.open) { dialog.showModal(); }
  try {
    var data = await api("GET", "/api/chats/" + chatId + "/blocks/" +
      encodeURIComponent(block.block_id));
    blockViewer.data = data;
    blockViewer.index = Math.max(0, (data.versions || []).length - 1);
    renderBlock();
  } catch (error) {
    $("block-code").textContent = "";
    $("error-block").textContent = error.message;
  }
}

function renderBlock() {
  var versions = (blockViewer.data && blockViewer.data.versions) || [];
  var current = versions[blockViewer.index] || null;
  var container = $("block-versions");
  container.textContent = "";
  versions.forEach(function (version, index) {
    var button = el("button", versionLabel(version), "version-button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(index === blockViewer.index));
    button.addEventListener("click", function () {
      blockViewer.index = index;
      renderBlock();
    });
    container.appendChild(button);
  });
  // "Changes" only if there is a previous stored version.
  var hasChanges = !!(current && current.changes);
  var changesRadio = document.querySelector('input[name="block-view"][value="changes"]');
  changesRadio.disabled = !hasChanges;
  if (!hasChanges && blockViewer.view === "changes") { blockViewer.view = "code"; }
  document.querySelectorAll('input[name="block-view"]').forEach(function (radio) {
    radio.checked = radio.value === blockViewer.view;
  });
  var note = "";
  if (!current) {
    note = t("block.noVersions");
  } else if (blockViewer.view === "sent") {
    note = t("block.sentNote");
  } else if (blockViewer.view === "changes") {
    note = t("block.changesNote");
  } else if (!hasChanges && versions.length > 1) {
    note = t("block.firstVersionNote");
  }
  $("block-note").textContent = note;
  var pre = $("block-code");
  pre.textContent = "";
  viewLines(current, blockViewer.view).forEach(function (line, index) {
    if (index > 0) { pre.appendChild(document.createTextNode("\n")); }
    if (line.className) {
      pre.appendChild(el("span", line.text, line.className));
    } else {
      pre.appendChild(document.createTextNode(line.text));
    }
  });
}

function closeBlock() {
  var dialog = $("dialog-block");
  if (dialog.open) { dialog.close(); }
}

function initBlocks() {
  $("btn-block-close").addEventListener("click", closeBlock);
  $("btn-block-close-foot").addEventListener("click", closeBlock);
  $("btn-block-copy").addEventListener("click", function () {
    var versions = (blockViewer.data && blockViewer.data.versions) || [];
    copyWithNotice($("btn-block-copy"),
      viewText(versions[blockViewer.index], blockViewer.view));
  });
  document.querySelectorAll('input[name="block-view"]').forEach(function (radio) {
    radio.addEventListener("change", function () {
      if (radio.checked) {
        blockViewer.view = radio.value;
        renderBlock();
      }
    });
  });
}
