"use strict";

/* Settings: navigable sections (ARIA tabs) and the unsaved changes
   notice. The pure functions (nextSection and sectionForError) do not
   touch the DOM. There is no global "Save": the notice on close only
   appears if a provider or model card is open with changes
   (settings_providers.js). */

var SETTINGS_SECTIONS = ["providers", "network", "chats", "appearance", "privacy"];
var KEY_SETTINGS_SECTION = "codeveil.settings.section";
var KEY_SETTINGS_SIZE = "codeveil.settings.size";
var SETTINGS_MIN_SIZE = { width: 520, height: 420 };

/* Saved size fitted to the current window, or null if it does not fit
   (pure: does not touch the DOM). */
function validSettingsSize(saved, windowWidth, windowHeight) {
  if (!saved || typeof saved.width !== "number" || typeof saved.height !== "number") {
    return null;
  }
  var maxWidth = windowWidth - 16;
  var maxHeight = windowHeight - 16;
  if (maxWidth < SETTINGS_MIN_SIZE.width || maxHeight < SETTINGS_MIN_SIZE.height) { return null; }
  return {
    width: Math.round(Math.min(Math.max(saved.width, SETTINGS_MIN_SIZE.width), maxWidth)),
    height: Math.round(Math.min(Math.max(saved.height, SETTINGS_MIN_SIZE.height), maxHeight))
  };
}

/* Before opening: applies the last size the human left. */
function restoreSettingsSize() {
  var saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY_SETTINGS_SIZE) || "null"); } catch (error) { saved = null; }
  var size = validSettingsSize(saved, window.innerWidth, window.innerHeight);
  var dialog = $("dialog-settings");
  dialog.style.width = size ? size.width + "px" : "";
  dialog.style.height = size ? size.height + "px" : "";
}

/* While it is open, saves the size when the human changes it. */
function watchSettingsSize() {
  if (!window.ResizeObserver) { return; }
  var dialog = $("dialog-settings");
  new ResizeObserver(function () {
    if (!dialog.open || window.innerWidth < 700) { return; }
    var size = { width: dialog.offsetWidth, height: dialog.offsetHeight };
    try { localStorage.setItem(KEY_SETTINGS_SIZE, JSON.stringify(size)); } catch (error) { /* optional */ }
  }).observe(dialog);
}

/* Index of the tab that `key` leads to from `current` (circular with the
   arrows; Home and End to the ends); null if the key does not navigate. */
function nextSection(current, total, key) {
  if (key === "ArrowRight" || key === "ArrowDown") { return (current + 1) % total; }
  if (key === "ArrowLeft" || key === "ArrowUp") { return (current + total - 1) % total; }
  if (key === "Home") { return 0; }
  if (key === "End") { return total - 1; }
  return null;
}

/* Server field labels (params.field) of the loose fields: section and
   id of the control to focus. */
var FIELD_SECTIONS = {
  "days to archive": ["chats", "st-archive"],
  "days to delete archived chats": ["chats", "st-delete"],
  "global timeout": ["network", "st-timeout"],
  "sensitive terms": ["privacy", "st-terms"],
  "personal names": ["privacy", "st-user"]
};
var DEFAULT_MODEL_CODES = ["invalid_default_model", "default_model_not_configured"];
var PROVIDER_CODES = [
  "invalid_providers_list", "duplicate_provider_name", "models_required", "too_many_models",
  "invalid_model", "duplicate_model_id", "invalid_reasoning_display", "invalid_reasoning_effort",
  "invalid_provider_format", "invalid_provider_name", "invalid_provider_type",
  "anthropic_base_url_no_v1", "invalid_base_url", "base_url_requires_https"
];

/* Section and field of a server validation error ({code, params}). The
   field is the id of the control to focus; for providers it is null (the
   card is looked up). */
function sectionForError(error) {
  if (!error || !error.code) { return null; }
  var params = error.params || {};
  var field = typeof params.field === "string" ? params.field : "";
  if (FIELD_SECTIONS[field]) {
    return { section: FIELD_SECTIONS[field][0], field: FIELD_SECTIONS[field][1] };
  }
  if (DEFAULT_MODEL_CODES.indexOf(error.code) >= 0) {
    return { section: "network", field: "st-default" };
  }
  if (params.provider || /^provider /.test(field) || PROVIDER_CODES.indexOf(error.code) >= 0) {
    return { section: "providers", field: null };
  }
  return null;
}

function settingsTab(section) { return $("st-tab-" + section); }

function rememberedSection() {
  try {
    var saved = localStorage.getItem(KEY_SETTINGS_SECTION);
    if (SETTINGS_SECTIONS.indexOf(saved) >= 0) { return saved; }
  } catch (error) { /* no storage: the first one opens */ }
  return SETTINGS_SECTIONS[0];
}

function rememberSection(section) {
  try { localStorage.setItem(KEY_SETTINGS_SECTION, section); } catch (error) { /* optional */ }
}

/* Shows a section; `focus` moves the focus to its tab. */
function selectSection(section, focus) {
  SETTINGS_SECTIONS.forEach(function (name) {
    var active = name === section;
    var tab = settingsTab(name);
    tab.setAttribute("aria-selected", active ? "true" : "false");
    tab.tabIndex = active ? 0 : -1;
    var panel = $("st-panel-" + name);
    var wasHidden = panel.hidden;
    panel.hidden = !active;
    if (active && wasHidden) { animateSettingsPanel(panel); }
  });
  rememberSection(section);
  if (focus) { settingsTab(section).focus(); }
}

/* The animation lives in style.css under prefers-reduced-motion:
   no-preference; with reduced motion the class does nothing. */
function animateSettingsPanel(panel) {
  panel.classList.remove("st-enter");
  void panel.offsetWidth;
  panel.classList.add("st-enter");
}

function onTabKey(event) {
  var current = SETTINGS_SECTIONS.indexOf(event.currentTarget.id.slice("st-tab-".length));
  var target = nextSection(current, SETTINGS_SECTIONS.length, event.key);
  if (target === null) { return; }
  event.preventDefault();
  selectSection(SETTINGS_SECTIONS[target], true);
}

/* The arrows change axis with the width: vertical on the left,
   horizontal on top on narrow screens. */
function orientTabs() {
  var narrow = window.matchMedia && window.matchMedia("(max-width: 699px)").matches;
  $("st-tablist").setAttribute("aria-orientation", narrow ? "horizontal" : "vertical");
}

function initSettingsNav() {
  SETTINGS_SECTIONS.forEach(function (section) {
    var tab = settingsTab(section);
    tab.addEventListener("click", function () { selectSection(section, false); });
    tab.addEventListener("keydown", onTabKey);
  });
  if (window.matchMedia) {
    window.matchMedia("(max-width: 699px)").addEventListener("change", orientTabs);
  }
  orientTabs();
  watchSettingsSize();
}

/* Jumps to the section of an error that does not belong to a card (by
   the error code and params) and focuses its field. */
function showErrorInSection(error) {
  var target = sectionForError(error);
  if (!target) { return; }
  selectSection(target.section, false);
  var field = target.field ? $(target.field) : $("btn-st-add-provider");
  if (field) { field.focus(); }
}

/* ------------------------------------------------------------------ */
/* Closing with an unsaved card                                        */
/* ------------------------------------------------------------------ */

/* The open card with changes (model before provider), or null. */
function unsavedEditor() {
  if (modelEditor && modelEditor.dirty()) { return { ed: modelEditor, what: t("settings.discard.model") }; }
  if (providerEditor && providerEditor.dirty()) {
    return { ed: providerEditor, what: providerEditor.name ? t("settings.discard.provider") : t("settings.discard.newProvider") };
  }
  return null;
}

function hasSettingsChanges() { return unsavedEditor() !== null; }

/* Closes, or warns inside the dialog if there is an unsaved card. What
   was typed in the loose fields is autosaved before closing. */
function tryCloseSettings() {
  flushAutosave();
  var pending = unsavedEditor();
  if (pending) {
    $("st-discard-text").textContent = t("settings.discard.text", { what: pending.what });
    $("st-discard").hidden = false;
    $("btn-st-keep-editing").focus();
    return;
  }
  $("dialog-settings").close();
}

function keepEditingSettings() {
  $("st-discard").hidden = true;
  var pending = unsavedEditor();
  if (pending) { pending.ed.focus(); return; }
  var active = document.querySelector("#dialog-settings .st-tab[aria-selected='true']");
  if (active) { active.focus(); }
}

function discardSettings() {
  $("st-discard").hidden = true;
  $("dialog-settings").close();
  // When it opens again everything is painted from the server.
  providerEditor = null;
  modelEditor = null;
}

/* Esc: if the notice is open it closes it; if not, it tries to close. */
function onSettingsEscape(event) {
  if (event.key !== "Escape") { return; }
  event.preventDefault();
  if (!$("st-discard").hidden) { keepEditingSettings(); } else { tryCloseSettings(); }
}
