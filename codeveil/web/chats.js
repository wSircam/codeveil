"use strict";

/* Chats: config, side list, archive, delete and edit, and opening a
   chat. The "Archived" section and the read-only notice live in
   archived.js. The timeline lives in timeline.js and the menu sections
   in panel.js. */

async function loadConfig() {
  state.config = await api("GET", "/api/config");
  fillModelSelector();
  fillProfileSelector();
}

function fillModelSelector() {
  var selector = $("model-selector");
  selector.textContent = "";
  var providers = (state.config.providers || []);
  if (!providers.length) {
    var empty = el("option", t("model.none"));
    empty.value = "";
    empty.disabled = true;
    selector.appendChild(empty);
    selector.disabled = true;
    return;
  }
  selector.disabled = false;
  var fallback = state.config.default_model || {};
  providers.forEach(function (provider) {
    (provider.models || []).forEach(function (model) {
      var id = modelId(model);
      var name = model.name || id;
      var option = el("option", provider.name + " / " + name);
      option.value = provider.name + "\u0000" + id;
      selector.appendChild(option);
    });
  });
  if (fallback && fallback.provider) {
    var value = fallback.provider + "\u0000" + (fallback.model || "");
    var options = Array.prototype.slice.call(selector.options);
    options.forEach(function (option) {
      if (option.value === value) { selector.value = value; }
    });
  }
}

function modelId(model) {
  if (typeof model === "string") { return model; }
  return (model && model.id) ? String(model.id) : "";
}

function hasModels() {
  return !!(state.config && (state.config.providers || []).length);
}

function chosenModel() {
  var value = $("model-selector").value;
  if (!value) { return { provider: null, model: null }; }
  var cut = value.indexOf("\u0000");
  return { provider: value.slice(0, cut), model: value.slice(cut + 1) };
}

/* ------------------------------------------------------------------ */
/* Reasoning level of the chat: compact picker next to the model       */
/* ------------------------------------------------------------------ */

/* Values of the picker; "default" means no override (the level set for
   the model in Settings). The others are stored on the chat. */
var REASONING_LEVELS = ["default", "low", "medium", "high"];

/* Level set in Settings for the chosen model ("default": none requested). */
function modelDefaultLevel() {
  var model = hasModels() ? modelData(chosenModel()) : null;
  var level = model && model.reasoning_effort;
  return REASONING_LEVELS.indexOf(level) > 0 ? level : "default";
}

/* Text of an option (pure apart from t): "Default" names the model's
   level when the model asks for one, e.g. "Default (high)". */
function reasoningOptionText(level, modelLevel) {
  if (level !== "default") { return t("reasoning." + level); }
  if (modelLevel && modelLevel !== "default") {
    return t("reasoning.defaultWith", { level: t("reasoning." + modelLevel) });
  }
  return t("reasoning.default");
}

/* Picker value for a chat (pure): its override, or "default". */
function chatReasoningValue(chat) {
  var level = chat && chat.reasoning_effort;
  return REASONING_LEVELS.indexOf(level) > 0 ? level : "default";
}

/* Repaints the picker for state.chat and the chosen model. Disabled
   without models and in an archived (read-only) chat. The options are
   rebuilt only when their texts change (language or model default), so
   a repaint does not close a list the user has open. */
function paintReasoning() {
  var selector = $("reasoning-selector");
  if (!selector) { return; }
  var modelLevel = modelDefaultLevel();
  var texts = REASONING_LEVELS.map(function (level) { return reasoningOptionText(level, modelLevel); });
  var current = Array.prototype.map.call(selector.options, function (o) { return o.textContent; });
  if (current.join("\u0000") !== texts.join("\u0000")) {
    selector.textContent = "";
    REASONING_LEVELS.forEach(function (level, i) {
      var option = el("option", texts[i]);
      option.value = level;
      selector.appendChild(option);
    });
  }
  selector.value = chatReasoningValue(state.chat);
  selector.disabled = !hasModels() || !state.chat || isArchived(state.chat);
}

/* A change is kept on the chat: the draft keeps it in memory and sends
   it with its first message (draftData); a created chat saves it right
   away. If saving fails, the previous level comes back. */
async function changeReasoning() {
  var chat = state.chat;
  if (!chat || isArchived(chat)) { return; }
  var value = $("reasoning-selector").value;
  var level = value === "default" ? null : value;
  var previous = chat.reasoning_effort || null;
  chat.reasoning_effort = level;
  if (chat.draft) { return; }
  try {
    var data = await api("POST", "/api/chats/" + chat.id + "/reasoning", { reasoning_effort: level });
    chat.reasoning_effort = data.reasoning_effort || null;
  } catch (error) {
    chat.reasoning_effort = previous;
    $("send-error").textContent = error.message;
  }
  // The same chat may have been reloaded meanwhile (after a send): it
  // takes the saved level too.
  if (state.chat && state.chat !== chat && state.chat.id === chat.id) {
    state.chat.reasoning_effort = chat.reasoning_effort;
  }
  if (state.chat && state.chat.id === chat.id) { paintReasoning(); }
}

/* ------------------------------------------------------------------ */
/* Chat list                                                           */
/* ------------------------------------------------------------------ */

async function refreshList() {
  state.chats = await api("GET", "/api/chats");
  renderList();
}

/* Order of the active ones: latest activity (`updated`) first; on the
   same date, the newest id first. */
function byRecentActivity(a, b) {
  var x = a.updated || "";
  var y = b.updated || "";
  if (x !== y) { return x < y ? 1 : -1; }
  var i = a.id || "";
  var j = b.id || "";
  return i < j ? 1 : (i > j ? -1 : 0);
}

/* Active chats on top (most recent first); the archived ones go in the
   collapsible section at the bottom, most recently archived first
   (archived.js). */
function renderList() {
  var list = $("chat-list");
  closeActionMenu(false);
  list.textContent = "";
  var active = state.chats.filter(function (r) { return !isArchived(r); })
    .sort(byRecentActivity);
  var archived = state.chats.filter(isArchived).sort(byRecentlyArchived);
  if (!active.length) {
    list.appendChild(el("p", archived.length ? t("chatList.noActive") : t("chatList.empty"), "note"));
  }
  active.forEach(function (summary) { list.appendChild(chatItem(summary)); });
  renderArchived(archived);
  state.moved = null;
}

function chatItem(summary) {
  var item = el("div", "", "chat-item");
  item.setAttribute("role", "listitem");
  item.dataset.id = summary.id;
  if (state.chat && state.chat.id === summary.id) {
    item.classList.add("selected");
  }
  if (state.moved === summary.id) { item.classList.add("item-moved"); }
  var button = el("button", "", "chat-button");
  button.type = "button";
  button.appendChild(el("span", displayTitle(summary), "chat-title-text"));
  var sub = el("span", "", "chat-sub");
  sub.appendChild(profileBadge(summary.profile, true));
  sub.appendChild(document.createTextNode(" " + statusText(summary)));
  button.appendChild(sub);
  button.addEventListener("click", function () {
    enterChat(summary.id).catch(function (error) { $("send-error").textContent = error.message; });
  });
  item.appendChild(button);
  item.appendChild(actionMenu(displayTitle(summary), chatOptions(summary)));
  return item;
}

/* Title to show: the draft and a chat still waiting for its automatic
   title (the server's provisional "New chat") show the translated text. */
function displayTitle(chat) {
  if (chat.draft || (chat.title_auto && chat.title === "New chat")) { return t("chat.new"); }
  return chat.title || chat.id;
}

/* Actions of the "..." menu of a chat: edit (name and goal), archive or
   unarchive depending on its status, and delete. */
function chatOptions(summary) {
  var archived = isArchived(summary);
  return [
    { text: t("chatList.edit"), action: withErrorNotice(function () { return openEditDialog(summary.id); }) },
    {
      text: archived ? t("chat.unarchive") : t("chatList.archive"),
      action: withErrorNotice(function () { return changeArchiveState(summary.id, archived ? "unarchive" : "archive"); })
    },
    { text: t("chatList.delete"), danger: true, action: function () { askDeleteChat(summary); } }
  ];
}

/* action: "archive" or "unarchive". The chat leaves its list with a
   short transition and enters the other one (archived.js). */
async function changeArchiveState(id, action) {
  await animateLeave(id);
  await simpleAction(id, action);
  state.moved = id;
  if (state.chat && state.chat.id === id) {
    await openChat(id);
  }
  await refreshList();
  focusMoved(id);
}

function withErrorNotice(action) {
  return function () {
    action().catch(function (error) { $("send-error").textContent = error.message; });
  };
}

function statusText(summary) {
  if (isArchived(summary)) {
    return t("chatList.archivedLine", { date: summary.archived_at || "" });
  }
  return t("chat.status." + summary.status) + " - " + summary.updated;
}

async function simpleAction(id, action) {
  await api("POST", "/api/chats/" + id + "/" + action, {});
}

/* ------------------------------------------------------------------ */
/* Delete and edit a chat                                              */
/* ------------------------------------------------------------------ */

var chatToDelete = null;

function askDeleteChat(summary) {
  chatToDelete = summary.id;
  var name = summary.title || t("chat.untitled");
  $("delete-text").textContent = t("deleteDialog.text", { name: name });
  $("dialog-delete").showModal();
}

async function confirmDeleteChat() {
  var id = chatToDelete;
  closeDeleteDialog();
  if (!id) { return; }
  await api("DELETE", "/api/chats/" + id);
  if (state.chat && state.chat.id === id) {
    // The open chat was deleted: a new draft chat takes its place.
    openDraft();
  }
  await refreshList();
}

function closeDeleteDialog() {
  var dialog = $("dialog-delete");
  if (dialog.open) { dialog.close(); }
  chatToDelete = null;
}

var chatToEdit = null;

/* Edit (list "..." menu): one dialog with name and goal together; it
   loads the chat (viewing a chat does not count as activity) and focuses
   the name. Esc closes it (native dialog). */
async function openEditDialog(id) {
  var chat = await api("GET", "/api/chats/" + id);
  chatToEdit = id;
  $("error-edit").textContent = "";
  $("edit-title").value = chat.title || "";
  $("edit-goal").value = chat.goal || "";
  $("dialog-edit").showModal();
  $("edit-title").focus();
}

function closeEditDialog() {
  var dialog = $("dialog-edit");
  if (dialog.open) { dialog.close(); }
  chatToEdit = null;
}

async function saveChatEdit() {
  var id = chatToEdit;
  if (!id) { return; }
  try {
    await api("POST", "/api/chats/" + id + "/edit", {
      title: $("edit-title").value,
      goal: $("edit-goal").value
    });
    closeEditDialog();
    if (state.chat && state.chat.id === id) { await openChat(id); }
    await refreshList();
  } catch (error) {
    $("error-edit").textContent = error.message;
  }
}


/* ------------------------------------------------------------------ */
/* Open chat                                                           */
/* ------------------------------------------------------------------ */

async function openChat(id) {
  state.chat = await api("GET", "/api/chats/" + id);
  paintChat();
  if (state.chat.title_auto) { followTitle(state.chat.id); }
}

/* Top bar: title (a click edits it in place, title.js), fixed profile badge in a
   created chat and the chat menu. Details card under the bar: profile
   selector only in the draft (it becomes fixed on the first send) and
   the goal; without either of them the card is hidden. */
function paintHeader(chat) {
  var draft = !!chat.draft;
  $("chat-header").hidden = !(draft || chat.goal);
  $("chat-title").textContent = displayTitle(chat);
  paintTitleButton(chat);
  $("btn-chat-menu").disabled = draft;
  $("chat-profile").hidden = draft;
  $("draft-profile-box").hidden = !draft;
  $("draft-profile-note").hidden = !draft;
  if (draft) {
    $("draft-profile").value = chat.profile;
  } else {
    $("chat-profile").textContent = profileName(chat.profile);
    $("chat-profile").title = t("profile.fixedTitle", { name: profileName(chat.profile) });
  }
  $("chat-goal").textContent = chat.goal || "";
}

/* Paints the chat of state.chat (created or draft). */
function paintChat() {
  var chat = state.chat;
  paintHeader(chat);
  updateTokens();
  showReadOnly(chat);
  updateButtons();
  renderTimeline();
  renderPanel();
  fitFragmentsToProfile();
  renderFragments();
  renderList();
  // The draft goes back to the list; a created chat keeps the view.
  showMenuView(state.menuView);
}

/* ------------------------------------------------------------------ */
/* Token usage: icon next to the model selector and its popover        */
/* ------------------------------------------------------------------ */

/* Icon + compact "input / output" figure. Without a chat or data it is
   dimmed and disabled. Called when a chat opens (after each send openChat
   reloads it) and when it closes. */
function updateTokens() {
  var chat = state.chat;
  var total = chat ? chat.tokens : null;
  var button = $("btn-tokens");
  button.disabled = !total;
  $("tokens-summary").textContent = tokensSummary(total);
  button.title = total ?
    t("tokens.chatTitle", { tokens: tokensText(total) }) + (total.partial ? t("tokens.partialSuffix") : "") :
    t("tokens.noData");
  if (!total) { closeTokens(false); } else if (!$("tokens-popover").hidden) { renderTokens(); }
}

function tokensRow(label, value) {
  var row = el("p", "", "tokens-line");
  row.appendChild(el("span", label));
  row.appendChild(el("strong", value));
  return row;
}

function renderTokens() {
  var chat = state.chat;
  var total = chat && chat.tokens;
  var body = $("tokens-popover");
  body.textContent = "";
  if (!total) { return; }
  var head = el("div", "", "tokens-head");
  head.appendChild(el("h3", t("tokens.title")));
  var close = el("button", t("common.close"), "tokens-close");
  close.type = "button";
  close.addEventListener("click", function () { closeTokens(true); });
  head.appendChild(close);
  body.appendChild(head);

  body.appendChild(el("h4", t("tokens.conversationTotal")));
  body.appendChild(tokensRow(t("tokens.input"), formatThousands(total.input)));
  body.appendChild(tokensRow(t("tokens.output"), formatThousands(total.output)));
  body.appendChild(tokensRow(t("tokens.total"), formatThousands(total.input + total.output)));
  var rows = tokensBreakdown(chat);
  var missing = rows.filter(function (row) { return !row.tokens; }).length;
  if (total.partial) {
    body.appendChild(el("p", t("tokens.partialNote", { count: missing }), "note"));
  }
}

/* Anchored above the button (position: fixed) so that no scrolling
   column clips it, and kept inside the window. */
function placeTokens() {
  var body = $("tokens-popover");
  var box = $("btn-tokens").getBoundingClientRect();
  var width = Math.min(360, window.innerWidth - 24);
  body.style.width = width + "px";
  body.style.left = Math.max(12, Math.min(box.right - width, window.innerWidth - width - 12)) + "px";
  body.style.bottom = (window.innerHeight - box.top + 6) + "px";
  body.style.maxHeight = Math.max(160, box.top - 18) + "px";
}

function openTokens() {
  if ($("btn-tokens").disabled) { return; }
  renderTokens();
  $("tokens-popover").hidden = false;
  $("btn-tokens").setAttribute("aria-expanded", "true");
  placeTokens();
  $("tokens-popover").focus();
}

function closeTokens(returnFocus) {
  if ($("tokens-popover").hidden) { return; }
  $("tokens-popover").hidden = true;
  $("btn-tokens").setAttribute("aria-expanded", "false");
  if (returnFocus) { $("btn-tokens").focus(); }
}

function initTokens() {
  $("btn-tokens").addEventListener("click", function () {
    if ($("tokens-popover").hidden) { openTokens(); } else { closeTokens(true); }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !$("tokens-popover").hidden) {
      event.stopPropagation();
      closeTokens(true);
    }
  }, true);
  document.addEventListener("click", function (event) {
    var body = $("tokens-popover");
    if (body.hidden || body.contains(event.target) || $("btn-tokens").contains(event.target)) { return; }
    closeTokens(false);
  });
  window.addEventListener("resize", function () {
    if (!$("tokens-popover").hidden) { placeTokens(); }
  });
}

function renderChat() { openChat(state.chat.id); }

/* ------------------------------------------------------------------ */
/* New draft chat                                                      */
/* ------------------------------------------------------------------ */

/* Draft chat (pure): shaped like a chat view, id "new" (the routes
   /api/chats/new/preview and /send), provisional title, default profile
   and personal terms preloaded. It does not exist on disk: the server
   creates it on the first send that goes well. */
function draftChat(config) {
  config = config || {};
  return {
    id: "new",
    draft: true,
    title: "New chat",
    title_auto: true,
    goal: "",
    profile: config.default_profile || "android",
    status: "active",
    reasoning_effort: null,
    terms: (config.terms_txt || []).slice(),
    blocks: [],
    turns: [],
    tokens: null,
    last_review: null,
    new_pending: {},
    new_named: {}
  };
}

/* Opens a new draft chat (on page load, with "New chat" or after
   deleting the open chat). It does not call the server. */
function openDraft() {
  state.chat = draftChat(state.config);
  delete state.reviews["new"];
  paintChat();
}

function changeDraftProfile() {
  if (!state.chat || !state.chat.draft) { return; }
  state.chat.profile = $("draft-profile").value;
  fitFragmentsToProfile();
  renderFragments();
}

/* What the server needs to build the draft (pure): profile, terms and
   the reasoning level chosen in the composer (null: the model's default).
   Empty in an already created chat. */
function draftData(chat) {
  if (!chat || !chat.draft) { return {}; }
  return { profile: chat.profile, terms: (chat.terms || []).slice(),
    reasoning_effort: chat.reasoning_effort || null };
}

/* Before Review or Send: there is always a chat (created or draft); an
   archived one does not accept writing. Returns false with the reason in
   #send-error. */
async function ensureChat() {
  if (!state.chat) { openDraft(); }
  if (isArchived(state.chat)) {
    $("send-error").textContent = t("chat.archivedUnarchiveFirst");
    return false;
  }
  return true;
}

/* Enables the send buttons depending on the chat and whether a send is
   in progress. An archived chat is read-only. The draft also accepts
   Review and Send (the first send creates it). The reasoning picker
   follows the chat and the chosen model. */
function updateButtons() {
  paintReasoning();
  var chat = state.chat;
  var active = (!chat || !isArchived(chat)) && !state.sending;
  $("btn-review").disabled = !active;
  $("btn-send-direct").disabled = !active;
  if (startupBlocked()) {
    $("btn-review").disabled = true;
    $("btn-send-direct").disabled = true;
  }
  applyStartupBox();
}

/* ------------------------------------------------------------------ */
/* Chat menu of the top bar: options of the open chat only             */
/* ------------------------------------------------------------------ */

/* Same actions as the "..." of the list (edit, archive or unarchive,
   delete). The draft has none (the trigger is disabled). */
function chatMenuItems() {
  var chat = state.chat;
  if (!chat || chat.draft) { return []; }
  return chatOptions(chat);
}

/* Built once and again when the language changes (its labels are set
   when it is created). */
function buildChatMenu() {
  var holder = $("chat-menu");
  var previous = $("btn-chat-menu");
  var disabled = previous ? previous.disabled : true;
  holder.textContent = "";
  holder.appendChild(actionMenu("", chatMenuItems, {
    id: "btn-chat-menu", title: t("menu.chatActions"), label: t("menu.chatActions")
  }));
  $("btn-chat-menu").disabled = disabled;
}
