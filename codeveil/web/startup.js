"use strict";

/* Guided startup: if a provider, model or API key is missing, the draft
   chat shows an empty state with a button that opens Settings in the
   right place and the compose box stays disabled; with everything ready,
   a short guide. When Settings closes or a key is saved, the config is
   queried again without reloading. */

var lastStartupNotice = "";

function providerNamed(config, name) {
  var list = (config && config.providers) || [];
  for (var i = 0; i < list.length; i += 1) {
    if (list[i].name === name) { return list[i]; }
  }
  return null;
}

/* Provider that would be used when sending (pure): the one of the model
   chosen in the selector; if none, the one of the default model; if it
   does not exist, the first one with models. */
function providerInUse(config, chosen) {
  var list = (config && config.providers) || [];
  var name = (chosen && chosen.provider) ||
    ((config && config.default_model) || {}).provider;
  var p = providerNamed(config, name);
  if (p && (p.models || []).length) { return p; }
  for (var i = 0; i < list.length; i += 1) {
    if ((list[i].models || []).length) { return list[i]; }
  }
  return null;
}

/* What is missing to be able to write (pure). Returns {ready, kind,
   title, detail, button, provider}. Without config yet it does not
   block. A missing key_configured (old server) is taken as fine. */
function startupDiagnosis(config, chosen) {
  var ready = { ready: true, kind: "ready", provider: "" };
  if (!config) { return ready; }
  var list = config.providers || [];
  if (!list.length) {
    return { ready: false, kind: "no_providers", provider: "",
      title: t("startup.noProvidersTitle"),
      detail: t("startup.noProvidersDetail"),
      button: t("startup.noProvidersButton") };
  }
  var p = providerInUse(config, chosen);
  if (!p) {
    return { ready: false, kind: "no_models", provider: list[0].name,
      title: t("startup.noModelsTitle"),
      detail: t("startup.noModelsDetail", { provider: list[0].name }),
      button: t("startup.noModelsButton") };
  }
  if (p.key_configured === false) {
    return { ready: false, kind: "no_key", provider: p.name,
      title: t("startup.noKeyTitle", { provider: p.name }),
      detail: t("startup.noKeyDetail"),
      button: t("startup.noKeyButton") };
  }
  return { ready: true, kind: "ready", provider: p.name };
}

/* Where Settings opens for each missing piece (pure). */
function startupSettingsTarget(diagnosis) {
  if (diagnosis.kind === "no_providers") { return { section: "providers", isNew: true }; }
  return { section: "providers", provider: diagnosis.provider, key: diagnosis.kind === "no_key" };
}

function currentChoice() {
  var selector = $("model-selector");
  return selector && selector.value ? chosenModel() : null;
}

function currentDiagnosis() {
  return startupDiagnosis(state.config, currentChoice());
}

/* The draft is the only thing that gets blocked: a created chat keeps
   its messages and the server says what is missing when sending. */
function startupBlocked() {
  var chat = state.chat;
  return !!(chat && chat.draft && !currentDiagnosis().ready);
}

/* ------------------------------------------------------------------ */
/* Empty zone of the draft                                             */
/* ------------------------------------------------------------------ */

function missingNode(diagnosis) {
  var box = el("div", null, "startup startup-missing");
  box.appendChild(el("h3", diagnosis.title, "startup-title"));
  box.appendChild(el("p", diagnosis.detail, "note"));
  var button = el("button", diagnosis.button, "primary");
  button.type = "button";
  button.id = "btn-startup";
  button.addEventListener("click", function () {
    openSettings(startupSettingsTarget(diagnosis)).catch(function (error) {
      $("send-error").textContent = error.message;
    });
  });
  box.appendChild(button);
  return box;
}

var GUIDE_STEPS = ["startup.step1", "startup.step2", "startup.step3"];

function guideNode() {
  var box = el("div", null, "startup startup-guide");
  box.appendChild(el("p", t("startup.guideTitle"), "startup-guide-title"));
  var list = el("ol", null, "startup-steps");
  GUIDE_STEPS.forEach(function (key) { list.appendChild(el("li", t(key))); });
  box.appendChild(list);
  return box;
}

/* Content of the empty zone of the new chat (used by timeline.js). */
function startupNode() {
  var diagnosis = currentDiagnosis();
  return diagnosis.ready ? guideNode() : missingNode(diagnosis);
}

/* ------------------------------------------------------------------ */
/* Compose box and screen reader notice                                */
/* ------------------------------------------------------------------ */

/* Disables or enables the box according to the diagnosis (draft only). */
function applyStartupBox() {
  var area = $("message");
  var blocked = startupBlocked();
  var chat = state.chat;
  area.disabled = blocked;
  if (blocked) { area.placeholder = t("compose.placeholderBlocked"); }
  else if (chat && chat.draft) { area.placeholder = t("compose.placeholderDraft"); }
  else { area.placeholder = t("compose.placeholderChat"); }
  announceStartup(blocked ? currentDiagnosis().title : "");
}

/* Announces only the changes: what is missing, and "ready" once solved. */
function announceStartup(text) {
  var notice = $("startup-announce");
  if (!notice || text === lastStartupNotice) { return; }
  notice.textContent = text || t("startup.ready");
  lastStartupNotice = text;
}

/* ------------------------------------------------------------------ */
/* Query the status again                                              */
/* ------------------------------------------------------------------ */

/* Reloads the config keeping the model and the profile of the draft; if
   the status changed, repaints the empty zone and enables the box. */
async function refreshStartup() {
  var previous = $("model-selector").value;
  var before = currentDiagnosis().kind;
  await loadConfig();
  var selector = $("model-selector");
  if (previous && Array.prototype.some.call(selector.options, function (o) { return o.value === previous; })) {
    selector.value = previous;
  }
  if (state.chat && state.chat.draft) { $("draft-profile").value = state.chat.profile; }
  updateButtons();
  if (currentDiagnosis().kind !== before) { renderTimeline(); }
  var active = document.activeElement;
  var noFocus = !active || active === document.body ||
    (!$("dialog-settings").open && $("dialog-settings").contains(active));
  if (!noFocus) { return; }
  var target = $("message").disabled ? $("btn-startup") : $("message");
  if (target) { target.focus(); }
}

function initStartup() {
  $("dialog-settings").addEventListener("close", function () {
    refreshStartup().catch(function (error) {
      $("send-error").textContent = error.message;
    });
  });
  $("model-selector").addEventListener("change", function () {
    updateButtons();
    renderTimeline();
  });
}

/* Opens the card given by the target (after showing Settings): a new
   provider, or the existing one with the key field focused. */
function goToSettingsTarget(target) {
  if (!target) { return; }
  if (target.isNew) { addProvider(); return; }
  var card = target.provider ? cardOf(target.provider) : null;
  if (!card) { return; }
  openProviderCard(card, target.provider, true);
  var field = target.key ? $("st-providers").querySelector(".st-key-field") : null;
  if (field) {
    field.scrollIntoView({ block: "center" });
    field.focus();
  }
}
