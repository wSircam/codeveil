"use strict";

/* Snippets: fragment chips and the floating edit dialog.
   Each chip is an attachment; pressing it reopens the dialog with its
   content. The dialog serves both to create and to edit. A snippet
   whose file name is already in the send merges into the existing one:
   one block per file. Snippets attached from files (ranges.js,
   attachments.js) also keep the whole text in frag.full and a line
   range (frag.from / frag.to). */

var editingFrag = null; // fragment being edited, or null if it is new

/* supportedExtensions() lives in profiles.js: those of the chat profile. */

function fillTypeSelector(name) {
  var selector = $("frag-type");
  var extensions = supportedExtensions();
  selector.textContent = "";
  extensions.forEach(function (ext) {
    var option = el("option", ext);
    option.value = ext;
    selector.appendChild(option);
  });
  var current = extensionOf(name);
  selector.value = extensions.indexOf(current) >= 0 ? current : extensions[0];
}

function openFragmentDialog(frag) {
  editingFrag = frag || null;
  fillTypeSelector(frag ? frag.filename : "");
  $("error-frag").textContent = "";
  if (frag) {
    $("fragment-dialog-title").textContent = t("snippet.editTitle");
    $("btn-frag-done").textContent = t("common.save");
    $("btn-frag-remove").hidden = false;
    $("frag-name").value = frag.filename || "";
    $("frag-code").value = frag.code || "";
  } else {
    $("fragment-dialog-title").textContent = t("snippet.newTitle");
    $("btn-frag-done").textContent = t("snippet.add");
    $("btn-frag-remove").hidden = true;
    $("frag-name").value = "";
    $("frag-code").value = "";
  }
  prepareRangeDialog(frag);
  $("dialog-fragment").showModal();
  $("frag-name").focus();
}

function closeFragmentDialog() {
  var dialog = $("dialog-fragment");
  if (dialog.open) { dialog.close(); }
  editingFrag = null;
}

function saveFragment() {
  var name = $("frag-name").value.trim();
  var code = $("frag-code").value;
  if (!name) {
    $("error-frag").textContent = t("snippet.nameRequired");
    $("frag-name").focus();
    return;
  }
  var finalName = name.indexOf(".") > 0 ?
    name : name + $("frag-type").value;
  // Only the extensions of the chat profile: another one cannot be sent.
  if (supportedExtensions().indexOf(extensionOf(finalName)) < 0) {
    $("error-frag").textContent =
      t("snippet.onlyExtensions", { list: supportedExtensions().join(", ") });
    $("frag-name").focus();
    return;
  }
  var range = null;
  if (editingFrag && isAttachment(editingFrag)) {
    range = readRangeDialog(editingFrag);
    if (range.error) {
      $("error-frag").textContent = range.error;
      return;
    }
  }
  if (editingFrag) {
    if (fragmentNamed(finalName, editingFrag)) {
      $("error-frag").textContent = t("snippet.duplicateName");
      $("frag-name").focus();
      return;
    }
    editingFrag.filename = finalName;
    if (range) { applyRange(editingFrag, range); } else { editingFrag.code = code; }
  } else {
    var existing = fragmentNamed(finalName, null);
    if (existing) {
      // Same file: appended to the existing content in a single block.
      existing.code = existing.code ?
        existing.code + "\n\n" + code : code;
      // It becomes fixed text: a range over the original no longer makes sense.
      delete existing.full;
      delete existing.from;
      delete existing.to;
    } else {
      state.fragments.push({
        filename: finalName,
        label: "",
        code: code,
        mode: "auto"
      });
    }
  }
  closeFragmentDialog();
  renderFragments();
}

// Fragment of the send with that file name (case-insensitive).
function fragmentNamed(name, except) {
  var found = null;
  state.fragments.forEach(function (frag) {
    if (frag !== except &&
        frag.filename.toLowerCase() === name.toLowerCase()) {
      found = frag;
    }
  });
  return found;
}

/* Chips on screen per fragment: only the new ones animate when entering
   and the removed one animates when leaving before redrawing. */
var chipsByFragment = new Map();

function removeFragment(frag) {
  var index = state.fragments.indexOf(frag);
  var hadFocus = document.activeElement &&
    $("fragments-container").contains(document.activeElement);
  state.fragments = state.fragments.filter(function (other) { return other !== frag; });
  closeFragmentDialog();
  var chip = chipsByFragment.get(frag);
  var finish = function () {
    renderFragments();
    if (hadFocus) { focusNearbyChip(index); }
  };
  if (!chip || !chip.isConnected || reducedMotion()) { finish(); return; }
  chip.classList.add("chip-leaving");
  var done = false;
  var once = function () { if (!done) { done = true; finish(); } };
  chip.addEventListener("animationend", once);
  setTimeout(once, 250); // in case the animation does not run
}

/* After removing with the X button, the focus goes to the nearby chip or to Add. */
function focusNearbyChip(index) {
  var buttons = $("fragments-container").querySelectorAll(".chip-open");
  if (buttons.length) {
    buttons[Math.min(index, buttons.length - 1)].focus();
  } else {
    $("btn-add-attachment").focus();
  }
}

function renderFragments() {
  var container = $("fragments-container");
  container.textContent = "";
  var previous = chipsByFragment;
  chipsByFragment = new Map();
  state.fragments.forEach(function (frag) {
    var chip = el("div", "", "chip-snippet");
    if (!previous.has(frag)) { chip.classList.add("chip-new"); }
    chipsByFragment.set(frag, chip);
    var open = el("button", "", "chip-open");
    open.type = "button";
    open.appendChild(el("span", frag.filename || "", "chip-name"));
    open.appendChild(el("span", chipDetail(frag), "chip-detail"));
    open.addEventListener("click", function () { openFragmentDialog(frag); });
    chip.appendChild(open);
    var remove = el("button", "X", "chip-remove");
    remove.type = "button";
    remove.setAttribute("aria-label", t("snippet.removeLabel", { name: frag.filename || "" }));
    remove.addEventListener("click", function () { removeFragment(frag); });
    chip.appendChild(remove);
    container.appendChild(chip);
  });
  renderImages(container);
  if (!state.fragments.length && !state.images.length) {
    container.appendChild(el("p", t("snippet.noAttachments"), "note"));
  }
}
