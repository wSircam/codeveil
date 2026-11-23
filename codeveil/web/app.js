"use strict";

/* Startup: wiring of the interface listeners. The logic lives in
   core.js, chats.js, snippets.js and preview.js. */

function init() {
  /* "New chat": opens a draft chat ready to write (it is not created on
     disk until the first send; chats.js). */
  $("btn-new-chat").addEventListener("click", function () {
    openDraft();
    $("message").focus();
  });
  $("draft-profile").addEventListener("change", changeDraftProfile);

  /* Chat header: copy path and starter message. Renaming and editing the
     goal are in the "..." menu of each chat of the list. */
  $("btn-copy-path").addEventListener("click", function () {
    if (state.chat) { copyWithNotice($("btn-copy-path"), state.chat.workspace_path || ""); }
  });
  $("btn-copy-starter").addEventListener("click", function () {
    if (state.chat) { copyWithNotice($("btn-copy-starter"), state.chat.starter_message || ""); }
  });
  $("btn-edit-save").addEventListener("click", saveChatEdit);
  $("btn-edit-cancel").addEventListener("click", closeEditDialog);
  $("btn-edit-close").addEventListener("click", closeEditDialog);
  $("btn-delete-confirm").addEventListener("click", confirmDeleteChat);
  $("btn-delete-cancel").addEventListener("click", closeDeleteDialog);
  $("btn-delete-close").addEventListener("click", closeDeleteDialog);

  /* Snippets: floating dialog and chips. */
  $("btn-frag-done").addEventListener("click", saveFragment);
  $("btn-frag-remove").addEventListener("click", function () {
    if (editingFrag) { removeFragment(editingFrag); }
  });
  $("btn-frag-close").addEventListener("click", closeFragmentDialog);
  $("dialog-fragment").addEventListener("close", function () {
    editingFrag = null;
  });

  initAttachments();
  initArchived();
  initMenuViews();

  /* Sending. */
  $("btn-review").addEventListener("click", function () {
    review().catch(function (error) { $("send-error").textContent = error.message; });
  });
  $("btn-send-direct").addEventListener("click", function () {
    sendDirect().catch(function (error) { $("send-error").textContent = error.message; });
  });
  $("btn-send").addEventListener("click", function () {
    send($("risk-checkbox").checked, null);
  });
  $("btn-rebuild").addEventListener("click", function () {
    rebuild().catch(function (error) { $("send-error").textContent = error.message; });
  });
  initRebuild();
  initBlocks();
  initSettings();
  initStartup();
  $("btn-back-to-edit").addEventListener("click", hidePreview);
  $("btn-copy-text").addEventListener("click", function () {
    copyWithNotice($("btn-copy-text"), state.previewText || "");
  });
  $("preview-terms").addEventListener("input", searchTerms);

  /* Ctrl+Enter (or Cmd+Enter) in the message: Review, which shows the
     obfuscated text before sending. */
  $("message").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      if (!$("btn-review").disabled) { $("btn-review").click(); }
    }
  });

  initColumns();
  document.addEventListener("localechange", relabelPage);

  renderTimeline(); // empty initial state until the config loads
  renderPanel(); // menu sections: "(choose a chat)"
  // The page opens a new draft chat directly.
  loadConfig().then(function () {
    openDraft();
    return refreshList();
  }).catch(function (error) {
    $("send-error").textContent = error.message;
  });
}

/* After a language change (Settings > Appearance): the static texts are
   already translated (i18n.js); the texts built by JS are rebuilt. */
function relabelPage() {
  buildAttachMenu();
  if (state.config) {
    paintWorkspaceFolder();
    var previous = $("model-selector").value;
    fillModelSelector();
    if (previous && Array.prototype.some.call($("model-selector").options, function (o) {
      return o.value === previous;
    })) {
      $("model-selector").value = previous;
    }
  }
  if (state.chat) {
    paintChat();
  } else {
    renderTimeline();
    renderPanel();
  }
  renderList();
  if (!$("preview-panel").hidden && state.preview) {
    $("preview-note").textContent = t("preview.note");
    renderPreviewSegments(state.preview);
    renderReview(state.preview.report, "preview-review");
    searchTerms();
  }
  if ($("dialog-block").open && blockViewer.data) { renderBlock(); }
  relabelSettings();
}

/* ------------------------------------------------------------------ */
/* Collapsible columns                                                 */
/* ------------------------------------------------------------------ */

var NARROW_MENU = "(max-width: 1100px)";
var NARROW_PANEL = "(max-width: 820px)";

function matches(query) {
  return !!(window.matchMedia && window.matchMedia(query).matches);
}

/* Mirrors the body classes in aria-expanded and inert: a hidden column
   takes no focus and the screen reader does not read it. */
function syncColumns() {
  var body = document.body.classList;
  var menuVisible = !body.contains("menu-hidden");
  var panelVisible = !body.contains("panel-hidden");
  $("btn-menu").setAttribute("aria-expanded", String(menuVisible));
  $("btn-panel").setAttribute("aria-expanded", String(panelVisible));
  $("side-menu").inert = !menuVisible;
  $("right-panel").inert = !panelVisible;
}

/* On narrow screens the columns float: Esc or a click outside closes
   them, and choosing a chat closes the menu. */
function closeFloating(event) {
  if (document.querySelector("dialog[open]")) { return; }
  var target = event && event.target;
  var inside = function (id) { return target && $(id).contains(target); };
  var body = document.body.classList;
  if (matches(NARROW_MENU) && !body.contains("menu-hidden") &&
      !inside("side-menu") && !inside("btn-menu")) {
    body.add("menu-hidden");
  }
  if (matches(NARROW_PANEL) && !body.contains("panel-hidden") &&
      !inside("right-panel") && !inside("btn-panel")) {
    body.add("panel-hidden");
  }
}

function initColumns() {
  var body = document.body.classList;
  $("btn-menu").setAttribute("aria-controls", "side-menu");
  $("btn-panel").setAttribute("aria-controls", "right-panel");
  $("btn-menu").addEventListener("click", function () { body.toggle("menu-hidden"); });
  $("btn-panel").addEventListener("click", function () { body.toggle("panel-hidden"); });
  body.add("panel-hidden");
  initPanelWidth();
  if (matches(NARROW_MENU)) { body.add("menu-hidden"); }
  syncColumns();
  // Every class change (buttons, review(), closeFloating) goes through here.
  new MutationObserver(syncColumns)
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { closeFloating(null); }
  });
  $("layout").addEventListener("click", closeFloating);
  ["chat-list", "archived-list"].forEach(function (id) {
    $(id).addEventListener("click", function (event) {
      if (matches(NARROW_MENU) && event.target.closest(".chat-button")) {
        body.add("menu-hidden");
      }
    });
  });

  // The column transitions turn on after the first paint, so the
  // initial state is not animated.
  setTimeout(function () { body.add("ready"); }, 100);
}

initI18n();
initTokens();
init();
