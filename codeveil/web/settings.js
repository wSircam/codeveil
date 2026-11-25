"use strict";

/* Settings: dialog with sections (settings_nav.js). There is no global
   "Save": each change is saved at its moment. The provider and model
   cards have their own Save/Cancel (settings_providers.js) and the loose
   fields save themselves when they change. Every save goes through a
   queue (one at a time) and each one starts from the latest state
   confirmed by the server (confirmedSettings) plus a single change
   (applySettingsChange). */

var confirmedSettings = null;
var settingsQueue = Promise.resolve();
var SETTINGS_TEXT_DELAY = 800;

/* Loose fields with autosave: id of the control and key of the body. */
var LOOSE_FIELDS = [
  { id: "st-default", key: "default_model", kind: "default" },
  { id: "st-timeout", key: "timeout", kind: "number", min: 1, max: 3600, integer: false },
  { id: "st-archive", key: "chat_archive_after_days", kind: "number", min: 1, max: 3650, integer: true },
  { id: "st-delete", key: "chat_delete_after_archived_days", kind: "number", min: 1, max: 3650, integer: true },
  { id: "st-autotitle", key: "auto_title", kind: "boolean" },
  { id: "st-terms", key: "terms", kind: "lines" },
  { id: "st-user", key: "user", kind: "lines" }
];

/* ------------------------------------------------------------------ */
/* Pure functions (tested with node)                                   */
/* ------------------------------------------------------------------ */

function emptyIfNull(value) { return value === null || value === undefined ? "" : value; }

/* Model as it travels in POST /api/settings. */
function modelForBody(m) {
  return {
    id: m.id,
    name: m.name || m.id,
    reasoning_display: m.reasoning_display || "final",
    reasoning_effort: m.reasoning_effort || "default"
  };
}

/* Body of POST /api/settings from the confirmed state (what the server
   returned). It does not include keys. */
function bodyFromConfirmed(confirmed) {
  var c = confirmed || {};
  var fallback = c.default_model;
  return {
    providers: (c.providers || []).map(function (p) {
      return {
        name: p.name,
        type: p.type,
        baseURL: p.baseURL,
        models: (p.models || []).map(function (m) {
          return modelForBody(m);
        }),
        max_tokens: emptyIfNull(p.max_tokens),
        timeout: emptyIfNull(p.timeout)
      };
    }),
    default_model: fallback && fallback.provider ?
      { provider: fallback.provider, model: fallback.model || "" } : null,
    timeout: emptyIfNull(c.timeout),
    chat_archive_after_days: emptyIfNull(c.chat_archive_after_days),
    chat_delete_after_archived_days: emptyIfNull(c.chat_delete_after_archived_days),
    auto_title: c.auto_title !== false,
    terms: (c.terms || []).slice(),
    user: (c.user || []).slice()
  };
}

function providerIndex(body, name) {
  for (var i = 0; i < body.providers.length; i += 1) {
    if (body.providers[i].name === name) { return i; }
  }
  return -1;
}

function modelIndex(provider, id) {
  for (var i = 0; i < provider.models.length; i += 1) {
    if (provider.models[i].id === id) { return i; }
  }
  return -1;
}

/* Each change modifies the body and returns an error ("" if none). */
var APPLY_CHANGE = {
  provider: function (body, change) {
    var d = change.data;
    var data = { name: d.name, type: d.type, baseURL: d.baseURL,
      max_tokens: d.max_tokens, timeout: d.timeout };
    if (!change.original) {
      data.models = (d.models || []).slice();
      body.providers.push(data);
      return "";
    }
    var i = providerIndex(body, change.original);
    if (i < 0) { return t("settings.providerGone"); }
    data.models = body.providers[i].models;
    body.providers[i] = data;
    var fallback = body.default_model;
    if (fallback && fallback.provider === change.original) { fallback.provider = d.name; }
    return "";
  },
  "remove-provider": function (body, change) {
    var i = providerIndex(body, change.name);
    if (i < 0) { return t("settings.providerGone"); }
    body.providers.splice(i, 1);
    return "";
  },
  model: function (body, change) {
    var i = providerIndex(body, change.provider);
    if (i < 0) { return t("settings.providerGone"); }
    var models = body.providers[i].models;
    var m = change.model;
    var added = modelForBody(m);
    if (!change.original) { models.push(added); return ""; }
    var j = modelIndex(body.providers[i], change.original);
    if (j < 0) { return t("settings.modelGone"); }
    models[j] = added;
    var fallback = body.default_model;
    if (fallback && fallback.provider === change.provider && fallback.model === change.original) {
      fallback.model = m.id;
    }
    return "";
  },
  "remove-model": function (body, change) {
    var i = providerIndex(body, change.provider);
    if (i < 0) { return t("settings.providerGone"); }
    var p = body.providers[i];
    var j = modelIndex(p, change.id);
    if (j < 0) { return t("settings.modelGone"); }
    if (p.models.length <= 1) { return t("settings.onlyModel"); }
    p.models.splice(j, 1);
    return "";
  },
  field: function (body, change) {
    body[change.field] = change.value;
    return "";
  }
};

/* If the default model no longer exists in the body, it is set to null
   (the server would reject the save) and the notice to show is returned. */
function checkDefault(body) {
  var d = body.default_model;
  if (!d) { return ""; }
  var exists = body.providers.some(function (p) {
    return p.name === d.provider && p.models.some(function (m) { return m.id === d.model; });
  });
  if (exists) { return ""; }
  body.default_model = null;
  return t("settings.defaultGone", { provider: d.provider, model: d.model });
}

/* Confirmed state + one change -> {body, notice} or {error}. It does not
   modify `confirmed`. */
function applySettingsChange(confirmed, change) {
  var body = bodyFromConfirmed(confirmed);
  var apply = APPLY_CHANGE[change && change.type];
  if (!apply) { return { error: t("settings.unknownChange") }; }
  var error = apply(body, change);
  if (error) { return { error: error }; }
  return { body: body, notice: checkDefault(body) };
}

function textLines(text) {
  return String(text || "").split("\n")
    .map(function (line) { return line.trim(); }).filter(Boolean);
}

/* Value of a loose field from what was typed: {value} or {error}. */
function readFieldValue(def, text) {
  if (def.kind === "lines") { return { value: textLines(text) }; }
  if (def.kind === "default") {
    var cut = String(text).indexOf("\u0000");
    if (!text || cut < 0) { return { value: null }; }
    return { value: { provider: text.slice(0, cut), model: text.slice(cut + 1) } };
  }
  var clean = String(text || "").trim();
  var range = { min: def.min, max: def.max };
  if (!clean) { return { error: t("settings.numberRequired", range) }; }
  if (!/^\d+(\.\d+)?$/.test(clean)) { return { error: t("settings.numberInvalid", range) }; }
  var number = Number(clean);
  if (def.integer && Math.floor(number) !== number) {
    return { error: t("settings.integerRequired", range) };
  }
  if (number < def.min || number > def.max) { return { error: t("settings.outOfRange", range) }; }
  return { value: number };
}

/* Confirmed value of a loose field, comparable with readFieldValue. */
function confirmedFieldValue(confirmed, def) {
  var value = (confirmed || {})[def.key];
  if (def.kind === "lines") { return (value || []).slice(); }
  if (def.kind === "boolean") { return value !== false; }
  if (def.kind === "default") {
    return value && value.provider ? { provider: value.provider, model: value.model || "" } : null;
  }
  return value === null || value === undefined || value === "" ? null : Number(value);
}

/* ------------------------------------------------------------------ */
/* Dialog                                                              */
/* ------------------------------------------------------------------ */

function initSettings() {
  $("btn-settings").addEventListener("click", function () {
    openSettings().catch(function (error) {
      $("send-error").textContent = error.message;
    });
  });
  $("btn-st-close").addEventListener("click", tryCloseSettings);
  $("btn-st-close-foot").addEventListener("click", tryCloseSettings);
  $("btn-st-keep-editing").addEventListener("click", keepEditingSettings);
  $("btn-st-discard").addEventListener("click", discardSettings);
  $("dialog-settings").addEventListener("keydown", onSettingsEscape);
  // Fallback: an Esc that arrives as "cancel" with an unsaved card does not close.
  $("dialog-settings").addEventListener("cancel", function (event) {
    if (hasSettingsChanges()) { event.preventDefault(); tryCloseSettings(); }
  });
  initSettingsNav();
  $("btn-st-add-provider").addEventListener("click", addProvider);
  $("st-archive").addEventListener("input", paintDaysNote);
  $("st-delete").addEventListener("input", paintDaysNote);
  LOOSE_FIELDS.forEach(wireLooseField);
  initLanguageSelector();
  // On close (X, Esc or Close) no key is left typed in the page.
  $("dialog-settings").addEventListener("close", clearKeyFields);
}

/* Language selector (Settings > Appearance): applied live. */
function initLanguageSelector() {
  var selector = $("st-language");
  selector.textContent = "";
  availableLocales().forEach(function (locale) {
    var option = el("option", locale.name);
    option.value = locale.code;
    selector.appendChild(option);
  });
  selector.value = getLocale();
  selector.addEventListener("change", function () { setLocale(selector.value); });
}

async function openSettings(target) {
  var data = await api("GET", "/api/settings");
  confirmedSettings = data;
  paintSettings();
  $("st-status").textContent = "";
  $("st-error").textContent = "";
  $("st-discard").hidden = true;
  selectSection(target && target.section ? target.section : rememberedSection(), false);
  restoreSettingsSize();
  $("dialog-settings").showModal();
  goToSettingsTarget(target);
}

function clearKeyFields() {
  Array.prototype.forEach.call(
    document.querySelectorAll(".st-key-field"),
    function (field) { field.value = ""; }
  );
}

/* Paints the whole dialog with the confirmed state. */
function paintSettings() {
  var c = confirmedSettings;
  paintProviders();
  $("st-timeout").value = emptyIfNull(c.timeout);
  $("st-archive").value = emptyIfNull(c.chat_archive_after_days);
  $("st-delete").value = emptyIfNull(c.chat_delete_after_archived_days);
  paintDaysNote();
  $("st-terms").value = (c.terms || []).join("\n");
  $("st-user").value = (c.user || []).join("\n");
  $("st-autotitle").checked = c.auto_title !== false;
  fillSettingsDefault();
  paintOrphans(c.orphan_keys || []);
  LOOSE_FIELDS.forEach(function (def) { markField(def, "", ""); });
}

/* Repaints the texts of an open dialog after a language change. The
   provider cards are rebuilt only if none has unsaved changes. */
function relabelSettings() {
  $("st-language").value = getLocale();
  if (!$("dialog-settings").open || !confirmedSettings) { return; }
  paintDaysNote();
  fillSettingsDefault();
  paintOrphans(confirmedSettings.orphan_keys || []);
  if (!hasSettingsChanges()) { paintProviders(); }
}

/* "Inactive chats are archived after N days; archived ones are deleted
   after M days." with the typed values. */
function paintDaysNote() {
  $("st-days-note").textContent = t("settings.chats.daysNote", {
    archive: $("st-archive").value.trim() || "7",
    "delete": $("st-delete").value.trim() || "30"
  });
}

/* Default model selector with the saved providers. */
function fillSettingsDefault() {
  var selector = $("st-default");
  var d = confirmedSettings && confirmedSettings.default_model;
  var chosen = d && d.provider ? d.provider + "\u0000" + (d.model || "") : "";
  selector.textContent = "";
  var none = el("option", t("settings.network.firstInList"));
  none.value = "";
  selector.appendChild(none);
  ((confirmedSettings && confirmedSettings.providers) || []).forEach(function (p) {
    (p.models || []).forEach(function (m) {
      var option = el("option", p.name + " / " + (m.name || m.id));
      option.value = p.name + "\u0000" + m.id;
      selector.appendChild(option);
    });
  });
  selector.value = chosen;
  if (selector.value !== chosen) { selector.value = ""; }
}

function paintOrphans(names) {
  var list = $("st-orphan-list");
  list.textContent = "";
  $("st-orphans").hidden = !names.length;
  names.forEach(function (name) {
    var item = el("li", null, "st-orphan-row");
    item.appendChild(el("span", "api_key_" + name + ".txt", "mono"));
    var button = el("button", t("common.delete"), "st-orphan");
    button.type = "button";
    button.setAttribute("aria-label", t("settings.orphans.deleteLabel", { name: name }));
    var message = el("span", "", "note");
    message.setAttribute("role", "status");
    button.addEventListener("click", function () {
      deleteKey(name, button, message, function () {
        button.disabled = true;
        message.textContent = t("settings.key.deleted");
      });
    });
    item.appendChild(button);
    item.appendChild(message);
    list.appendChild(item);
  });
}

/* ------------------------------------------------------------------ */
/* Save queue                                                          */
/* ------------------------------------------------------------------ */

/* Queues a save. The change is applied over the confirmed state at the
   moment it is sent (not when it is queued), so two saves in a row do
   not overwrite each other. Resolves with {notice} or rejects with the
   error. */
function saveSettingsChange(change) {
  var task = settingsQueue.then(function () { return runSave(change); });
  settingsQueue = task.catch(function () { return null; });
  return task;
}

async function runSave(change) {
  var plan = applySettingsChange(confirmedSettings, change);
  if (plan.error) { throw new Error(plan.error); }
  var data = await api("POST", "/api/settings", plan.body);
  confirmedSettings = data.settings;
  fillSettingsDefault();
  paintOrphans(confirmedSettings.orphan_keys || []);
  var notice = plan.notice || "";
  var cleared = data.keys_cleared || [];
  if (cleared.length) {
    notice = (notice ? notice + " " : "") + t("settings.key.clearedOnChange", { names: cleared.join(", ") });
  }
  if (notice) { $("st-status").textContent = notice; }
  // Without restarting: the model selector of the compose zone is rebuilt
  // with the new providers, keeping the chosen model and the draft
  // profile (refreshStartup).
  try { await refreshStartup(); } catch (error) { $("st-error").textContent = error.message; }
  return { notice: notice };
}

/* ------------------------------------------------------------------ */
/* Autosave of loose fields                                            */
/* ------------------------------------------------------------------ */

function wireLooseField(def) {
  var field = $(def.id);
  if (def.kind === "lines") {
    field.addEventListener("input", function () {
      clearTimeout(def.timer);
      def.timer = setTimeout(function () { autosaveField(def); }, SETTINGS_TEXT_DELAY);
    });
    field.addEventListener("blur", function () { autosaveField(def); });
    return;
  }
  field.addEventListener("change", function () { autosaveField(def); });
  if (def.kind === "number") {
    field.addEventListener("input", function () {
      if (field.getAttribute("aria-invalid")) { markField(def, "", ""); }
    });
  }
}

/* Saves the field if it is valid and different from the confirmed one.
   If it is not valid it marks the error and does not save: what is saved
   is still the previous value. */
function autosaveField(def) {
  clearTimeout(def.timer);
  def.timer = null;
  var field = $(def.id);
  var read = def.kind === "boolean" ? { value: field.checked } : readFieldValue(def, field.value);
  if (read.error) { markField(def, "error", read.error); return; }
  var confirmed = confirmedFieldValue(confirmedSettings, def);
  if (JSON.stringify(read.value) === JSON.stringify(confirmed) && !def.sending) {
    if (field.getAttribute("aria-invalid")) { markField(def, "", ""); }
    return;
  }
  if (JSON.stringify(read.value) === def.lastSent) { return; }
  def.lastSent = JSON.stringify(read.value);
  def.sending = (def.sending || 0) + 1;
  markField(def, "saving", t("settings.saving"));
  saveSettingsChange({ type: "field", field: def.key, value: read.value }).then(function () {
    markField(def, "ok", t("settings.saved"));
    // The lists come back as the server left them (no repeats or
    // comments), but not while still typing.
    if (def.kind === "lines" && document.activeElement !== field) {
      field.value = (confirmedSettings[def.key] || []).join("\n");
    }
  }, function (error) {
    markField(def, "error", error.message);
    // An error that points to another field (rare: config edited by
    // hand) also shows in the footer and leads to its section.
    var target = sectionForError(error.error);
    if (target && target.field && target.field !== def.id) {
      $("st-error").textContent = error.message;
      showErrorInSection(error.error);
    }
  }).then(function () {
    def.sending -= 1;
    def.lastSent = null;
  });
}

/* Before closing: saves what was typed and not saved yet (a textarea
   waiting or a number without leaving the field). */
function flushAutosave() {
  LOOSE_FIELDS.forEach(function (def) {
    if (def.kind !== "default") { autosaveField(def); }
  });
}

/* Indicator next to the field: "saving", "ok" (fades out), "error" or
   "" (clean). The error also sets aria-invalid. */
function markField(def, kind, text) {
  var field = $(def.id);
  var indicator = $(def.id + "-status");
  clearTimeout(def.indicatorTimer);
  indicator.className = "st-indicator" + (kind ? " st-indicator-" + kind : "");
  indicator.textContent = text;
  if (kind === "error") { field.setAttribute("aria-invalid", "true"); }
  else { field.removeAttribute("aria-invalid"); }
  if (kind !== "ok") { return; }
  def.indicatorTimer = setTimeout(function () {
    indicator.classList.add("st-indicator-out");
    def.indicatorTimer = setTimeout(function () {
      indicator.className = "st-indicator";
      indicator.textContent = "";
    }, 400);
  }, 1600);
}
