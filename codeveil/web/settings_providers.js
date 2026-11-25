"use strict";

/* Settings: provider and model cards, API key (write only) and "Test
   connection". Each card is shown collapsed with a summary and the
   "Edit" and "Remove" buttons. Editing or adding opens it inline with
   "Save" (saves at that moment) and "Cancel". There is at most one open
   provider card and, inside it, one open model row: opening another one
   with changes asks to save or cancel the current one. The server never
   returns the key: only its status ("file", "env" or "not_configured"). */

var PROVIDER_NAME_RE = /^[A-Za-z0-9_-]{1,64}$/;

/* Placeholder of the key field depending on its status. The asterisks
   are fixed: they show there is a key without the page having it (the
   server never returns it, nor its length). Pure. */
function keyPlaceholder(status) {
  if (status === "file") { return t("settings.key.placeholderFile"); }
  if (status === "env") { return t("settings.key.placeholderEnv"); }
  return "";
}
var settingsCounter = 0;
var providerEditor = null;  // open provider card
var modelEditor = null;     // open model row (inside providerEditor)

/* ------------------------------------------------------------------ */
/* Pure functions (tested with node)                                   */
/* ------------------------------------------------------------------ */

/* Host of a baseURL (scheme, "://", host and the rest -> the lowercase
   host; without a scheme it returns the text as is). */
function urlHost(url) {
  var text = String(url || "").trim();
  var match = /^[a-z][a-z0-9+.-]*:\/\/(\[[^\]]*\]|[^\/?#:]+)/i.exec(text);
  return match ? match[1].toLowerCase() : text;
}

/* Rows of a provider summary: [{id, label, values, status}]. `values`
   are the text lines of the row (one per model for the models row);
   `status` ("file", "env" or "not_configured") is only set on the key
   row, which is painted as a badge. Pure. */
function providerRows(p) {
  var status = p.key && p.key.status;
  status = status === "file" || status === "env" ? status : "not_configured";
  var keyText = status === "file" ? t("settings.provider.keyConfigured") :
    status === "env" ? t("settings.provider.keyEnv") : t("settings.provider.noKey");
  var models = (p.models || []).map(function (m) { return m.name || m.id || ""; });
  return [
    { id: "type", label: t("settings.provider.type"), values: [p.type || "openai"] },
    { id: "url", label: t("settings.provider.rowUrl"), values: [p.baseURL || ""] },
    { id: "models", label: t("settings.model.title"), values: models },
    { id: "key", label: t("settings.key.title"), values: [keyText], status: status }
  ];
}

/* Reasoning options per model: [value, dictionary key]. The first value
   of each list is the default one. */
var REASONING_DISPLAY = [
  ["final", "settings.model.displayFinal"], ["live", "settings.model.displayLive"],
  ["hidden", "settings.model.displayHidden"]
];
var REASONING_EFFORT = [
  ["default", "settings.model.effortDefault"], ["low", "settings.model.effortLow"],
  ["medium", "settings.model.effortMedium"], ["high", "settings.model.effortHigh"]
];

/* Parts of a model summary: visible name (if it differs), id and the
   reasoning when it is not the default. */
function modelSummary(m) {
  var id = m.id || "";
  var parts = [];
  if (m.name && m.name !== id) { parts.push(m.name); }
  parts.push(id);
  if (m.reasoning_display === "live") { parts.push(t("settings.model.summaryLive")); }
  if (m.reasoning_display === "hidden") { parts.push(t("settings.model.summaryHidden")); }
  if (m.reasoning_effort && m.reasoning_effort !== "default") {
    parts.push(t("settings.model.summaryEffort", { effort: t("settings.model.effort." + m.reasoning_effort) }));
  }
  return parts;
}

/* Local error of a provider card: {message, field} or null. `others`
   are the names of the other saved providers. */
function validateProviderLocal(data, others, isNew) {
  if (!PROVIDER_NAME_RE.test(data.name || "")) {
    return { message: t("settings.provider.invalidName"), field: "st-name" };
  }
  var repeated = (others || []).some(function (n) {
    return String(n).toLowerCase() === data.name.toLowerCase();
  });
  if (repeated) { return { message: t("settings.provider.duplicateName"), field: "st-name" }; }
  if (!data.baseURL) { return { message: t("settings.provider.urlRequired"), field: "st-url" }; }
  if (isNew) {
    var model = (data.models || [])[0] || {};
    if (!model.id) {
      return { message: t("settings.provider.firstModelRequired"), field: "st-model-id" };
    }
  }
  return null;
}

/* Local error of a model row: {message, field} or null. */
function validateModelLocal(model, otherIds) {
  if (!model.id) { return { message: t("settings.model.idRequired"), field: "st-model-id" }; }
  if ((otherIds || []).indexOf(model.id) >= 0) {
    return { message: t("settings.model.duplicateId"), field: "st-model-id" };
  }
  return null;
}

/* Last part of a server field label ("provider x, baseURL" -> field
   class of the card). */
var FIELD_PART_CLASSES = {
  "model id": "st-model-id", "display name": "st-model-name", "max_tokens": "st-max-tokens",
  "timeout": "st-provider-timeout", "baseURL": "st-url"
};
var CODE_FIELD_CLASSES = {
  models_required: "st-model-id", duplicate_model_id: "st-model-id",
  invalid_reasoning_display: "st-model-display", invalid_reasoning_effort: "st-model-effort",
  anthropic_base_url_no_v1: "st-url", invalid_base_url: "st-url", base_url_requires_https: "st-url",
  invalid_provider_type: "st-type", invalid_provider_name: "st-name", duplicate_provider_name: "st-name"
};

/* Class of the card field that a server error ({code, params}) points
   to; null if it is not recognized. */
function providerErrorField(error) {
  if (!error || !error.code) { return null; }
  var field = (error.params && error.params.field) || "";
  var parts = String(field).split(", ");
  var last = parts.length > 1 ? parts[parts.length - 1] : "";
  if (FIELD_PART_CLASSES[last]) { return FIELD_PART_CLASSES[last]; }
  return CODE_FIELD_CLASSES[error.code] || null;
}

/* ------------------------------------------------------------------ */
/* Common pieces                                                       */
/* ------------------------------------------------------------------ */

function settingsId(prefix) {
  settingsCounter += 1;
  return "st-" + prefix + "-" + settingsCounter;
}

/* Linked label and field; returns the container and the field. */
function settingsField(text, tag, type) {
  var box = el("div", null, "st-field");
  var field = document.createElement(tag);
  field.id = settingsId("f");
  if (type) { field.type = type; }
  var label = el("label", text);
  label.htmlFor = field.id;
  box.appendChild(label);
  box.appendChild(field);
  return { box: box, field: field };
}

function settingsButton(text, className, label) {
  var button = el("button", text, className);
  button.type = "button";
  if (label) { button.setAttribute("aria-label", label); }
  return button;
}

/* Summary "a . b . c": each part in its span; the separator comes from CSS. */
function paintSummary(parts) {
  var line = el("p", null, "st-summary");
  parts.forEach(function (part, i) {
    line.appendChild(el("span", part, i === 0 ? "st-part st-part-title" : "st-part"));
  });
  return line;
}

/* Summary of a saved provider: its name and a label/value list (type,
   base URL, models, key status). The key status is a badge. */
function providerDetails(p) {
  var box = el("div", null, "st-summary st-provider-summary");
  box.appendChild(el("p", p.name || "", "st-provider-name"));
  var list = el("dl", null, "st-details");
  providerRows(p).forEach(function (row) {
    list.appendChild(el("dt", row.label));
    var value = el("dd", null, "st-detail st-detail-" + row.id);
    row.values.forEach(function (text) {
      value.appendChild(el("span", text, row.status ? "st-badge st-badge-" + row.status : "st-detail-line"));
    });
    list.appendChild(value);
  });
  box.appendChild(list);
  return box;
}

/* The animation lives in style.css under prefers-reduced-motion: no-preference. */
function animateSettingsEnter(node) {
  node.classList.remove("st-enter");
  void node.offsetWidth;
  node.classList.add("st-enter");
}

function cardMessage() {
  var message = el("p", "", "st-msg");
  message.setAttribute("role", "status");
  return message;
}

/* Shows a message in the card: kind "error" (red) or "ok". */
function notifyCard(message, text, kind) {
  message.textContent = text;
  message.className = "st-msg" + (text && kind ? " st-msg-" + kind : "");
}

/* "Saved." in the card, which clears itself after a few seconds. */
function notifySaved(message) {
  var text = t("settings.savedCard");
  notifyCard(message, text, "ok");
  setTimeout(function () {
    if (message.textContent === text) { notifyCard(message, "", ""); }
  }, 2500);
}

/* "Save / Cancel" row of an open card. */
function editButtons(label, onSave, onCancel) {
  var row = el("div", null, "button-row st-edit-buttons");
  var save = settingsButton(t("common.save"), "primary st-save", t("settings.saveLabel", { what: label }));
  var cancel = settingsButton(t("common.cancel"), "st-cancel", t("settings.cancelLabel", { what: label }));
  save.addEventListener("click", onSave);
  cancel.addEventListener("click", onCancel);
  row.appendChild(save);
  row.appendChild(cancel);
  return { node: row, save: save, cancel: cancel };
}

/* Inline confirmation ("Remove X? Yes, remove / No"), without browser
   dialogs. Esc or "No" close it and return the focus to `origin`. */
function askConfirmation(place, text, origin, onConfirm) {
  var previous = place.querySelector(".st-confirm");
  if (previous) { previous.remove(); }
  var box = el("div", null, "st-confirm");
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", text);
  box.appendChild(el("span", text));
  var yes = settingsButton(t("settings.confirmRemove"), "danger");
  var no = settingsButton(t("common.no"));
  var close = function () { box.remove(); origin.focus(); };
  yes.addEventListener("click", function () { box.remove(); onConfirm(); });
  no.addEventListener("click", close);
  box.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") { return; }
    event.preventDefault();
    event.stopPropagation();
    close();
  });
  box.appendChild(yes);
  box.appendChild(no);
  place.appendChild(box);
  animateSettingsEnter(box);
  yes.focus();
}

function confirmedProvider(name) {
  var list = (confirmedSettings && confirmedSettings.providers) || [];
  for (var i = 0; i < list.length; i += 1) {
    if (list[i].name === name) { return list[i]; }
  }
  return null;
}

function cardOf(name) {
  var cards = $("st-providers").querySelectorAll(".st-provider");
  for (var i = 0; i < cards.length; i += 1) {
    if (cards[i].dataset.name === name) { return cards[i]; }
  }
  return null;
}

/* ------------------------------------------------------------------ */
/* Provider list (collapsed)                                           */
/* ------------------------------------------------------------------ */

function paintProviders() {
  providerEditor = null;
  modelEditor = null;
  var container = $("st-providers");
  container.textContent = "";
  var list = (confirmedSettings && confirmedSettings.providers) || [];
  list.forEach(function (p) { container.appendChild(providerCard(p)); });
  if (!list.length) {
    container.appendChild(el("p", t("settings.provider.none"), "note st-no-providers"));
  }
}

function providerCard(p) {
  var card = el("section", null, "st-provider");
  card.dataset.name = p.name;
  card.setAttribute("aria-label", t("settings.provider.cardLabel", { name: p.name }));
  var head = el("div", null, "st-head st-provider-head");
  head.appendChild(providerDetails(p));
  var actions = el("div", null, "st-actions");
  var edit = settingsButton(t("common.edit"), "st-edit", t("settings.provider.editLabel", { name: p.name }));
  var remove = settingsButton(t("common.remove"), "st-remove", t("settings.provider.removeLabel", { name: p.name }));
  edit.addEventListener("click", function () { openProviderCard(card, p.name); });
  remove.addEventListener("click", function () { confirmRemoveProvider(card, p.name, remove); });
  actions.appendChild(edit);
  actions.appendChild(remove);
  head.appendChild(actions);
  card.appendChild(head);
  card.message = cardMessage();
  card.appendChild(card.message);
  return card;
}

/* Frees the place to open `target`: closes the open card if it has no
   changes; if it has them, warns in it and returns false. */
function releaseProviderEditor(target) {
  var ed = providerEditor;
  if (!ed || ed.card === target) { return true; }
  if (ed.dirty()) {
    notifyCard(ed.message, t("settings.provider.saveFirst"), "error");
    ed.focus();
    return false;
  }
  ed.close();
  return true;
}

function addProvider() {
  if (!releaseProviderEditor(null)) { return; }
  var empty = $("st-providers").querySelector(".st-no-providers");
  if (empty) { empty.remove(); }
  var place = el("section", null, "st-provider");
  $("st-providers").appendChild(place);
  openProviderCard(place, null);
}

function confirmRemoveProvider(card, name, button) {
  if (!releaseProviderEditor(null)) { return; }
  askConfirmation(card, t("settings.provider.removeConfirm", { name: name }), button,
    async function () {
      notifyCard(card.message, t("settings.removing"), "");
      try {
        var r = await saveSettingsChange({ type: "remove-provider", name: name });
        paintProviders();
        $("st-status").textContent = t("settings.provider.removed", { name: name }) + (r.notice ? " " + r.notice : "");
        $("btn-st-add-provider").focus();
      } catch (error) {
        notifyCard(card.message, error.message, "error");
        button.focus();
      }
    });
}

/* ------------------------------------------------------------------ */
/* Open provider card                                                  */
/* ------------------------------------------------------------------ */

/* Opens the card `place` inline (name of the saved provider, or null
   for a new one). With `collapsed` (saved provider only) the fields
   stay folded into the summary and only the models and the API key
   sections are open; "Edit" in that summary unfolds the fields. */
function openProviderCard(place, name, collapsed) {
  if (!releaseProviderEditor(place)) { return; }
  var p = name ? confirmedProvider(name) : null;
  if (name && !p) { return; }
  collapsed = !!(collapsed && p);
  var card = el("section", null, "st-provider st-open");
  card.dataset.name = name || "";
  card.setAttribute("aria-label", name ? t("settings.provider.editLabel", { name: name }) : t("settings.provider.new"));
  var form = el("div", null, "st-provider-form");
  form.appendChild(el("h4", name ? t("settings.provider.cardLabel", { name: name }) : t("settings.provider.new"), "st-card-title"));
  var ed = { card: card, name: name, fields: providerFields(p || { type: "openai" }, !!p) };
  form.appendChild(ed.fields.node);
  if (!p) {
    form.appendChild(el("h4", t("settings.provider.firstModel")));
    ed.firstModel = modelFields({});
    form.appendChild(ed.firstModel.node);
  }
  ed.message = cardMessage();
  form.appendChild(ed.message);
  // Cancel of a card that was folded goes back to the folded state.
  ed.buttons = editButtons(name ? t("settings.provider.what", { name: name }) : t("settings.provider.whatNew"),
    function () { saveProviderCard(ed); },
    function () { if (collapsed) { openProviderCard(card, name, true); } else { ed.close(); } });
  form.appendChild(ed.buttons.node);
  completeProviderEditor(ed, place, p);
  if (collapsed) {
    ed.summary = foldedProviderHead(ed, p, form);
    card.appendChild(ed.summary.node);
    form.hidden = true;
  }
  card.appendChild(form);
  if (p) {
    card.appendChild(modelsSection(ed));
    card.appendChild(keySection(p));
    ed.testSelector = card.querySelector(".st-test select");
  } else {
    card.appendChild(el("p", t("settings.provider.keyLater"), "note"));
  }
  place.replaceWith(card);
  providerEditor = ed;
  animateSettingsEnter(card);
  if (!collapsed) { ed.focus("st-name"); }
}

/* Folded head of an open card: the summary with "Edit" (unfolds the
   fields in `form`) and "Close" (back to the plain collapsed card). */
function foldedProviderHead(ed, p, form) {
  var node = el("div", null, "st-head st-provider-head");
  node.appendChild(providerDetails(p));
  var actions = el("div", null, "st-actions");
  var edit = settingsButton(t("common.edit"), "st-edit", t("settings.provider.editLabel", { name: p.name }));
  var close = settingsButton(t("common.close"), "st-close", t("settings.provider.closeLabel", { name: p.name }));
  edit.addEventListener("click", function () {
    node.hidden = true;
    form.hidden = false;
    animateSettingsEnter(form);
    ed.focus("st-name");
  });
  close.addEventListener("click", function () { ed.close(); });
  actions.appendChild(edit);
  actions.appendChild(close);
  node.appendChild(actions);
  var message = cardMessage();
  var box = el("div");
  box.appendChild(node);
  box.appendChild(message);
  return { node: box, edit: edit, message: message };
}

/* Reading, changes, focus and closing of an open provider card. */
function completeProviderEditor(ed, place, p) {
  ed.read = function () {
    var data = ed.fields.read();
    if (ed.firstModel) { data.models = [ed.firstModel.read()]; }
    return data;
  };
  var initial = JSON.stringify(ed.read());
  ed.dirty = function () {
    return JSON.stringify(ed.read()) !== initial || !!(modelEditor && modelEditor.dirty());
  };
  ed.focus = function (className) {
    var field = ed.card.querySelector("." + (className || "st-name")) ||
      ed.card.querySelector(".st-name");
    if (field) { field.focus(); }
  };
  // Cancel: a new provider disappears; a saved one goes back to its
  // summary with the confirmed data.
  ed.close = function () {
    if (providerEditor === ed) { providerEditor = null; modelEditor = null; }
    if (!ed.card.isConnected) { return; }
    if (!p) {
      ed.card.remove();
      if (!$("st-providers").querySelector(".st-provider")) { paintProviders(); }
      $("btn-st-add-provider").focus();
      return;
    }
    var summary = providerCard(confirmedProvider(p.name) || p);
    ed.card.replaceWith(summary);
    animateSettingsEnter(summary);
    summary.querySelector(".st-edit").focus();
  };
}

/* Name, type, baseURL (with help depending on the type), max_tokens and timeout. */
function providerFields(p, saved) {
  var node = el("div", null, "st-provider-fields");
  var row = el("div", null, "st-row");
  var name = settingsField(t("settings.provider.name"), "input", "text");
  name.field.className = "st-name";
  name.field.value = p.name || "";
  name.field.spellcheck = false;
  var type = settingsField(t("settings.provider.type"), "select");
  type.field.className = "st-type";
  ["openai", "anthropic"].forEach(function (value) {
    var option = el("option", value);
    option.value = value;
    type.field.appendChild(option);
  });
  type.field.value = p.type === "anthropic" ? "anthropic" : "openai";
  row.appendChild(name.box);
  row.appendChild(type.box);
  node.appendChild(row);
  if (saved) { node.appendChild(renameNote(name.field, p)); }
  var url = urlField(p, type.field);
  node.appendChild(url.box);
  node.appendChild(url.help);
  var optional = optionalRow(p);
  node.appendChild(optional.node);
  return {
    node: node,
    read: function () {
      return {
        name: name.field.value.trim(),
        type: type.field.value,
        baseURL: url.field.value.trim(),
        max_tokens: optional.maxTokens.value.trim(),
        timeout: optional.timeout.value.trim()
      };
    }
  };
}

/* When renaming a provider with a key in a file, the key stays with the
   previous name: a notice is shown while the name differs. */
function renameNote(field, p) {
  var note = el("p", "", "note st-rename-note");
  note.setAttribute("role", "status");
  field.addEventListener("input", function () {
    var changes = field.value.trim() !== p.name && p.key && p.key.status === "file";
    note.textContent = changes ? t("settings.provider.renameNote") : "";
  });
  return note;
}

function urlField(p, typeSelector) {
  var url = settingsField("baseURL", "input", "url");
  url.field.className = "st-url";
  url.field.value = p.baseURL || "";
  url.field.spellcheck = false;
  var help = el("p", "", "note");
  help.id = settingsId("help");
  url.field.setAttribute("aria-describedby", help.id);
  var updateHelp = function () {
    help.textContent = t("settings.provider.help." + typeSelector.value) +
      t("settings.provider.httpsHelp");
  };
  typeSelector.addEventListener("change", updateHelp);
  updateHelp();
  return { box: url.box, field: url.field, help: help };
}

function optionalRow(p) {
  var row = el("div", null, "st-row");
  var maxTokens = settingsField(t("settings.provider.maxTokens"), "input", "number");
  maxTokens.field.className = "st-max-tokens";
  maxTokens.field.min = "1";
  maxTokens.field.step = "1";
  maxTokens.field.value = emptyIfNull(p.max_tokens);
  var timeout = settingsField(t("settings.provider.timeout"), "input", "number");
  timeout.field.className = "st-provider-timeout";
  timeout.field.min = "1";
  timeout.field.value = emptyIfNull(p.timeout);
  row.appendChild(maxTokens.box);
  row.appendChild(timeout.box);
  return { node: row, maxTokens: maxTokens.field, timeout: timeout.field };
}

async function saveProviderCard(ed) {
  if (modelEditor && modelEditor.dirty()) {
    notifyCard(ed.message, t("settings.provider.saveModelFirst"), "error");
    modelEditor.focus();
    return;
  }
  var data = ed.read();
  var others = confirmedSettings.providers.map(function (q) { return q.name; })
    .filter(function (n) { return n !== ed.name; });
  var local = validateProviderLocal(data, others, !ed.name);
  if (local) { notifyCard(ed.message, local.message, "error"); ed.focus(local.field); return; }
  ed.buttons.save.disabled = true;
  ed.buttons.cancel.disabled = true;
  notifyCard(ed.message, t("settings.saving"), "");
  try {
    var r = await saveSettingsChange({ type: "provider", original: ed.name, data: data });
  } catch (error) {
    ed.buttons.save.disabled = false;
    ed.buttons.cancel.disabled = false;
    notifyCard(ed.message, error.message, "error");
    ed.focus(providerErrorField(error.error));
    return;
  }
  onProviderSaved(ed, data.name, r.notice);
}

/* After saving (a new provider or an edit): the fields fold into the
   summary and only the models and API key sections stay open (a new
   provider can only get its key now). Failed saves never get here. */
function onProviderSaved(ed, name, notice) {
  paintProviders();
  var card = cardOf(name);
  if (!card) { return; }
  openProviderCard(card, name, true);
  if (providerEditor && providerEditor.summary) {
    if (ed.name) {
      notifySaved(providerEditor.summary.message);
    } else {
      notifyCard(providerEditor.summary.message, t("settings.provider.savedNew"), "ok");
    }
    var key = providerEditor.card.querySelector(".st-key-field");
    if (!ed.name && key) { key.focus(); } else { providerEditor.summary.edit.focus(); }
  }
  if (notice) { $("st-status").textContent = notice; }
}

/* ------------------------------------------------------------------ */
/* Models inside the open card                                         */
/* ------------------------------------------------------------------ */

function modelsSection(ed) {
  var box = el("div", null, "st-models-box");
  box.appendChild(el("h4", t("settings.model.title")));
  var list = el("ul", null, "st-models");
  var add = settingsButton(t("settings.model.add"), "st-add-model");
  add.addEventListener("click", function () { openModelRow(ed, null, null); });
  ed.modelList = list;
  ed.addModelButton = add;
  ed.repaintModels = function () {
    modelEditor = null;
    list.textContent = "";
    var p = confirmedProvider(ed.name);
    (p ? p.models : []).forEach(function (m) { list.appendChild(modelSummaryRow(ed, m)); });
    if (ed.testSelector) { fillTestSelector(ed.testSelector, p); }
  };
  ed.repaintModels();
  box.appendChild(list);
  box.appendChild(add);
  return box;
}

function modelSummaryRow(ed, m) {
  var row = el("li", null, "st-model");
  row.dataset.id = m.id;
  var head = el("div", null, "st-head");
  head.appendChild(paintSummary(modelSummary(m)));
  var actions = el("div", null, "st-actions");
  var edit = settingsButton(t("common.edit"), "st-edit", t("settings.model.editLabel", { name: m.name || m.id }));
  var remove = settingsButton(t("common.remove"), "st-remove", t("settings.model.removeLabel", { name: m.name || m.id }));
  edit.addEventListener("click", function () { openModelRow(ed, row, m); });
  remove.addEventListener("click", function () { confirmRemoveModel(ed, row, m, remove); });
  actions.appendChild(edit);
  actions.appendChild(remove);
  head.appendChild(actions);
  row.appendChild(head);
  row.message = cardMessage();
  row.appendChild(row.message);
  return row;
}

/* Like releaseProviderEditor, for the open model row. */
function releaseModelEditor(target) {
  var em = modelEditor;
  if (!em || em.row === target) { return true; }
  if (em.dirty()) {
    notifyCard(em.message, t("settings.model.saveFirst"), "error");
    em.focus();
    return false;
  }
  em.close(false);
  return true;
}

/* Selector of a reasoning setting with its options. */
function reasoningSelector(text, className, options, value) {
  var c = settingsField(text, "select");
  c.field.className = className;
  options.forEach(function (op) {
    var option = el("option", t(op[1]));
    option.value = op[0];
    c.field.appendChild(option);
  });
  c.field.value = value || options[0][0];
  if (c.field.value !== (value || options[0][0])) { c.field.value = options[0][0]; }
  return c;
}

/* Id, visible name and reasoning (display and effort) of a model. */
function modelFields(model) {
  var node = el("div", null, "st-model-fields");
  var id = settingsField(t("settings.model.id"), "input", "text");
  id.field.value = model.id || "";
  id.field.className = "st-model-id";
  id.field.spellcheck = false;
  var name = settingsField(t("settings.model.name"), "input", "text");
  name.field.value = model.name && model.name !== model.id ? model.name : "";
  name.field.className = "st-model-name";
  var display = reasoningSelector(t("settings.model.display"), "st-model-display",
    REASONING_DISPLAY, model.reasoning_display);
  var effort = reasoningSelector(t("settings.model.effort"), "st-model-effort",
    REASONING_EFFORT, model.reasoning_effort);
  var notice = el("p", t("settings.model.effortNote"), "note st-effort-note");
  [id.box, name.box, display.box, effort.box, notice].forEach(function (n) { node.appendChild(n); });
  return {
    node: node,
    read: function () {
      return { id: id.field.value.trim(), name: name.field.value.trim(),
        reasoning_display: display.field.value, reasoning_effort: effort.field.value };
    }
  };
}

/* Opens a model row inline: a saved `m` (summary in `row`) or a new one
   (row and m null). Only "Save" and "Cancel". */
function openModelRow(ed, row, m) {
  if (!releaseModelEditor(row)) { return; }
  var open = el("li", null, "st-model st-open");
  open.setAttribute("aria-label", m ? t("settings.model.editLabel", { name: m.id }) : t("settings.model.new"));
  var fields = modelFields(m || {});
  open.appendChild(fields.node);
  var em = { row: open, original: m ? m.id : null, read: fields.read, message: cardMessage() };
  open.appendChild(em.message);
  em.buttons = editButtons(m ? t("settings.model.what", { name: m.id }) : t("settings.model.whatNew"),
    function () { saveModelRow(ed, em); }, function () { em.close(true); });
  open.appendChild(em.buttons.node);
  var initial = JSON.stringify(fields.read());
  em.dirty = function () { return JSON.stringify(fields.read()) !== initial; };
  em.focus = function (className) {
    var field = open.querySelector("." + (className || "st-model-id")) || open.querySelector("input");
    field.focus();
  };
  em.close = function (focus) {
    if (modelEditor === em) { modelEditor = null; }
    var summary = m ? modelSummaryRow(ed, m) : null;
    if (summary) { open.replaceWith(summary); } else { open.remove(); }
    if (!focus) { return; }
    (summary ? summary.querySelector(".st-edit") : ed.addModelButton).focus();
  };
  if (row) { row.replaceWith(open); } else { ed.modelList.appendChild(open); }
  modelEditor = em;
  animateSettingsEnter(open);
  em.focus();
}

async function saveModelRow(ed, em) {
  var model = em.read();
  var p = confirmedProvider(ed.name);
  var others = (p ? p.models : []).map(function (x) { return x.id; })
    .filter(function (id) { return id !== em.original; });
  var local = validateModelLocal(model, others);
  if (local) { notifyCard(em.message, local.message, "error"); em.focus(local.field); return; }
  em.buttons.save.disabled = true;
  em.buttons.cancel.disabled = true;
  notifyCard(em.message, t("settings.saving"), "");
  try {
    var r = await saveSettingsChange(
      { type: "model", provider: ed.name, original: em.original, model: model });
  } catch (error) {
    em.buttons.save.disabled = false;
    em.buttons.cancel.disabled = false;
    notifyCard(em.message, error.message, "error");
    em.focus(providerErrorField(error.error));
    return;
  }
  ed.repaintModels();
  var row = ed.modelList.querySelector("[data-id='" + CSS.escape(model.id) + "']");
  if (row) {
    notifySaved(row.message);
    animateSettingsEnter(row);
    row.querySelector(".st-edit").focus();
  }
  if (r.notice) { $("st-status").textContent = r.notice; }
}

function confirmRemoveModel(ed, row, m, button) {
  if (!releaseModelEditor(null)) { return; }
  var p = confirmedProvider(ed.name);
  if (p && p.models.length <= 1) {
    notifyCard(row.message, t("settings.onlyModel"), "error");
    return;
  }
  askConfirmation(row, t("settings.model.removeConfirm", { name: m.name || m.id }), button, async function () {
    notifyCard(row.message, t("settings.removing"), "");
    try {
      var r = await saveSettingsChange({ type: "remove-model", provider: ed.name, id: m.id });
    } catch (error) {
      notifyCard(row.message, error.message, "error");
      button.focus();
      return;
    }
    ed.repaintModels();
    ed.addModelButton.focus();
    $("st-status").textContent = t("settings.model.removed", { name: m.id }) + (r.notice ? " " + r.notice : "");
  });
}

/* ------------------------------------------------------------------ */
/* API key and test connection                                         */
/* ------------------------------------------------------------------ */

/* API key field without the password manager: a "password" input makes
   the browser offer to save or suggest passwords (even with new-password
   autocomplete, which asks to suggest one). A "text" type masked with CSS
   (-webkit-text-security, class st-key-field) is used; only if the
   browser does not support that property it falls back to "password" so
   the key is never visible. */
function keyFieldType() {
  var supports = window.CSS && CSS.supports && CSS.supports("-webkit-text-security", "disc");
  return supports ? "text" : "password";
}

function noKeyAutocomplete(field) {
  field.autocomplete = "off";
  field.name = "codeveil-provider-key";
  field.spellcheck = false;
  field.setAttribute("autocapitalize", "off");
  field.setAttribute("autocorrect", "off");
  // Third-party password managers (1Password, LastPass, Bitwarden).
  field.setAttribute("data-1p-ignore", "");
  field.setAttribute("data-lpignore", "true");
  field.setAttribute("data-bwignore", "");
  field.setAttribute("data-form-type", "other");
}

/* API key: write only. The field is cleared after saving and when the
   dialog closes. */
function keySection(p) {
  var box = el("div", null, "st-key");
  box.appendChild(el("h4", t("settings.key.title")));
  var keyStatus = el("p", "", "note st-key-status");
  keyStatus.setAttribute("role", "status");
  box.appendChild(keyStatus);
  var field = settingsField(t("settings.key.paste"), "input", keyFieldType());
  field.field.className = "st-key-field";
  noKeyAutocomplete(field.field);
  box.appendChild(field.box);
  var buttons = el("div", null, "button-row");
  var save = settingsButton(t("settings.key.save"));
  var remove = settingsButton(t("settings.key.delete"), "st-delete-key");
  buttons.appendChild(save);
  buttons.appendChild(remove);
  box.appendChild(buttons);
  var message = el("p", "", "note");
  message.setAttribute("role", "status");
  box.appendChild(message);

  var paint = function (info) {
    var status = info.status === "file" || info.status === "env" ? info.status : "not_configured";
    var text = t("settings.key.status", { status: t("settings.key.status." + status) });
    if (status === "env") {
      text += t("settings.key.envSuffix", { variable: info.variable });
    } else if (status === "not_configured" && info.variable) {
      text += t("settings.key.envHint", { variable: info.variable });
    }
    keyStatus.textContent = text;
    field.field.placeholder = keyPlaceholder(status);
    remove.disabled = status !== "file";
    // The summary of the collapsed card follows the key status.
    var saved = confirmedProvider(p.name);
    if (saved) { saved.key = info; }
  };
  paint(p.key || {});
  save.addEventListener("click", function () {
    saveKey(p.name, field.field, message, paint);
  });
  remove.addEventListener("click", function () {
    deleteKey(p.name, remove, message, paint);
  });
  box.appendChild(testSection(p));
  return box;
}

async function saveKey(name, field, message, paint) {
  var key = field.value.trim();
  if (!key) { message.textContent = t("settings.key.pasteFirst"); return; }
  try {
    var data = await api("POST", "/api/settings/key", { provider: name, key: key });
    field.value = "";
    paint(data.key);
    message.textContent = t("settings.key.saved");
    refreshStartup().catch(function () { /* retried when Settings closes */ });
  } catch (error) {
    message.textContent = error.message;
  }
}

/* Deleting asks for a second click (without browser dialogs). */
async function deleteKey(name, button, message, paint) {
  if (!button.dataset.confirm) {
    button.dataset.confirm = "1";
    button.textContent = t("settings.key.confirmDelete");
    button.classList.add("danger");
    message.textContent = t("settings.key.confirmDeleteNote");
    button.timer = setTimeout(function () { resetDelete(button); }, 5000);
    return;
  }
  clearTimeout(button.timer);
  resetDelete(button);
  try {
    var data = await api("DELETE", "/api/settings/key/" + encodeURIComponent(name));
    paint(data.key);
    message.textContent = t("settings.key.deleted");
  } catch (error) {
    message.textContent = error.message;
  }
}

function resetDelete(button) {
  delete button.dataset.confirm;
  button.textContent = button.classList.contains("st-orphan") ? t("common.delete") : t("settings.key.delete");
  button.classList.remove("danger");
}

function fillTestSelector(selector, p) {
  var previous = selector.value;
  selector.textContent = "";
  ((p && p.models) || []).forEach(function (m) {
    var option = el("option", m.name || m.id);
    option.value = m.id;
    selector.appendChild(option);
  });
  selector.value = previous;
  if (selector.value !== previous && selector.options.length) { selector.selectedIndex = 0; }
}

function testSection(p) {
  var box = el("div", null, "st-row st-test");
  var model = settingsField(t("settings.test.model"), "select");
  fillTestSelector(model.field, p);

  var button = settingsButton(t("settings.test.button"));
  var result = el("p", "", "note st-result");
  result.setAttribute("role", "status");
  button.addEventListener("click", async function () {
    button.disabled = true;
    result.className = "note st-result";
    result.textContent = t("settings.test.testing");
    try {
      var data = await api("POST", "/api/settings/test",
        { provider: p.name, model: model.field.value });
      result.textContent = data.ok ?
        t("settings.test.ok", { provider: p.name, model: model.field.value }) :
        errorMessage(data.error);
      result.classList.add(data.ok ? "st-ok" : "error");
    } catch (error) {
      result.textContent = error.message;
      result.classList.add("error");
    } finally {
      button.disabled = false;
    }
  });
  box.appendChild(model.box);
  box.appendChild(button);
  box.appendChild(result);
  return box;
}
