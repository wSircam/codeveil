"use strict";

/* Side menu: its two views (chat list or context of the open chat), the
   AI questions, pending NEW_ names and chat fragments, and the review of
   the last send in the right panel. */

/* ------------------------------------------------------------------ */
/* Side menu views: chat list or chat context                          */
/* ------------------------------------------------------------------ */

var KEY_COLLAPSED = "codeveil.context.collapsed";
var CONTEXT_SECTIONS = ["sec-questions", "sec-new", "sec-fragments"];

/* View that applies (pure): the context only exists for a created chat
   (not for the draft, which is not on disk yet); anything else is the
   list. */
function menuViewFor(chat, requested) {
  if (!chat || chat.draft) { return "list"; }
  return requested === "context" ? "context" : "list";
}

/* Shows one of the two views (never both). options.focus moves the focus
   to "<- Chats" (when entering) or to the chat item in the list (when
   going back), only if the view changes and the menu is visible. Without
   a view change it neither animates nor moves the focus. */
function showMenuView(requested, options) {
  var view = menuViewFor(state.chat, requested);
  var changed = state.menuView !== view;
  state.menuView = view;
  var context = view === "context";
  $("list-view").hidden = context;
  $("context-view").hidden = !context;
  if (context) { paintContext(state.chat); }
  if (changed) { animateView(context ? "context-view" : "list-view", context); }
  if (changed && options && options.focus && !document.body.classList.contains("menu-hidden")) {
    if (context) { $("btn-back-to-chats").focus(); } else { focusOpenItem(); }
  }
}

/* Smooth entry: the context comes from the right and the list from the
   left. With prefers-reduced-motion the class does not animate (style.css). */
function animateView(id, forward) {
  var node = $(id);
  if (!document.body.classList.contains("ready")) { return; }
  node.classList.remove("view-enter-forward", "view-enter-back");
  void node.offsetWidth; // restarts the animation
  node.classList.add(forward ? "view-enter-forward" : "view-enter-back");
}

/* Context header: title (without overwriting the typewriter of
   title.js), profile badge and the read-only mark. */
function paintContext(chat) {
  var title = $("context-title");
  if (!title.dataset.typing) { title.textContent = displayTitle(chat); }
  $("context-profile").textContent = profileName(chat.profile);
  $("context-archived").hidden = !isArchived(chat);
}

/* Going back to the list the focus goes to the open chat; if it is
   inside a collapsed "Archived", the section opens so it can be reached. */
function focusOpenItem() {
  var id = state.chat && state.chat.id;
  var item = id && document.querySelector('.chat-item[data-id="' + id + '"] .chat-button');
  if (!item) { $("btn-new-chat").focus(); return; }
  var section = $("archived-section");
  if (section.contains(item) && !section.open) {
    // Just opened, its content does not take focus yet (the collapsible
    // transition goes on): the focus goes to its title, one Tab away.
    section.open = true;
    $("archived-summary").focus();
    return;
  }
  item.focus();
}

/* Click on a chat of the list: it opens and the menu shows its context. */
async function enterChat(id) {
  await openChat(id);
  showMenuView("context", { focus: true });
}

/* Collapsed context sections (convenience): open by default. */
function readCollapsed() {
  try {
    var data = JSON.parse(window.localStorage.getItem(KEY_COLLAPSED) || "[]");
    return Array.isArray(data) ? data : [];
  } catch (e) {
    return [];
  }
}

function saveCollapsed() {
  var collapsed = CONTEXT_SECTIONS.filter(function (id) { return !$(id).open; });
  try {
    window.localStorage.setItem(KEY_COLLAPSED, JSON.stringify(collapsed));
  } catch (e) {
    /* no storage: they are open again after reloading */
  }
}

function initMenuViews() {
  var collapsed = readCollapsed();
  CONTEXT_SECTIONS.forEach(function (id) {
    $(id).open = collapsed.indexOf(id) < 0;
    $(id).addEventListener("toggle", saveCollapsed);
  });
  $("btn-back-to-chats").addEventListener("click", function () {
    showMenuView("list", { focus: true });
  });
  ["list-view", "context-view"].forEach(function (id) {
    $(id).addEventListener("animationend", function (event) {
      if (event.target === $(id)) { $(id).classList.remove("view-enter-forward", "view-enter-back"); }
    });
  });
  showMenuView("list");
}

/* ------------------------------------------------------------------ */
/* Context sections                                                    */
/* ------------------------------------------------------------------ */

/* Without an open chat the three sections say "(choose a chat)". */
function sectionsWithoutChat() {
  [["requests", "li"], ["new-pending", "p"], ["block-list", "li"]]
    .forEach(function (pair) {
      var section = $(pair[0]);
      section.textContent = "";
      section.appendChild(el(pair[1], t("context.chooseChat"), "note"));
    });
}

/* Review of the open chat: the one kept in memory (Review or a send
   that did not go out) wins over the saved one of the last send. */
function chatReview(chat) {
  if (!chat) { return null; }
  return state.reviews[chat.id] || chat.last_review || null;
}

function renderPanel() {
  var chat = state.chat;
  if (!chat) {
    sectionsWithoutChat();
    renderReview(null, "review");
    return;
  }
  renderQuestions(chat);
  renderNew(chat);
  renderChatBlocks(chat);
  renderReview(chatReview(chat), "review");
}

/* AI questions: in api chats, what the AI asked in its last response
   (questions and typical requests, views.py). The checkbox is only a
   visual mark and is not saved. Note: the variable is not called "api",
   which is the global function of core.js that calls the server. */
function renderQuestions(chat) {
  var requests = $("requests");
  requests.textContent = "";
  var isApi = chat.mode === "api";
  if (!chat.pending_requests.length) {
    requests.appendChild(el("li", isApi ? t("context.noQuestions") : t("common.none"), "note"));
  } else if (isApi) {
    requests.appendChild(el("li", t("context.questionsIntro"), "note"));
  }
  chat.pending_requests.forEach(function (request) {
    var item = document.createElement("li");
    var label = el("label", "", "checkbox request-checkbox");
    var box = document.createElement("input");
    box.type = "checkbox";
    label.appendChild(box);
    label.appendChild(document.createTextNode(request));
    item.appendChild(label);
    requests.appendChild(item);
  });
}

/* Pending NEW_ names: each new name of the AI with a field for its real
   name ("Save" names it in the chat map: from then on the responses show
   it with that name and your code with that name travels as the NEW_)
   and "Ignore" to remove it from the list without naming it. */
function renderNew(chat) {
  var container = $("new-pending");
  container.textContent = "";
  var names = Object.keys(chat.new_pending || {});
  if (!names.length) {
    container.appendChild(el("p", t("common.none"), "note"));
  } else {
    container.appendChild(el("p", t("context.newIntro"), "note"));
  }
  names.forEach(function (name, index) {
    container.appendChild(newRow(chat, name, index));
  });
  var named = chat.new_named || {};
  var keys = Object.keys(named);
  if (keys.length) {
    var list = el("ul", "", "list named-list");
    list.setAttribute("aria-label", t("context.namedLabel"));
    keys.forEach(function (newName) {
      list.appendChild(el("li", newName + " = " + named[newName], "note"));
    });
    container.appendChild(list);
  }
}

function newRow(chat, name, index) {
  var row = el("div", "", "new-row");
  var fieldId = "new-real-" + index;
  var errorId = "new-error-" + index;
  var label = el("label", name, "new-name");
  label.htmlFor = fieldId;
  row.appendChild(label);
  row.appendChild(el("span", chat.new_pending[name].map(serverText).join(", "), "note new-place"));
  var controls = el("div", "", "new-controls");
  var field = document.createElement("input");
  field.type = "text";
  field.id = fieldId;
  field.spellcheck = false;
  field.autocomplete = "off";
  field.placeholder = t("context.realNamePlaceholder");
  field.setAttribute("aria-describedby", errorId);
  var save = el("button", t("common.save"), "primary");
  save.type = "button";
  var ignore = el("button", t("context.ignore"), "icon-button");
  ignore.type = "button";
  ignore.title = t("context.ignoreTitle");
  var error = el("p", "", "error new-error");
  error.id = errorId;
  error.setAttribute("role", "alert");
  async function sendNew(body) {
    error.textContent = "";
    save.disabled = ignore.disabled = true;
    try {
      await api("POST", "/api/chats/" + chat.id + "/resolve-new", body);
      await openChat(chat.id);
    } catch (failure) {
      error.textContent = failure.message;
      save.disabled = ignore.disabled = false;
      if (body.real_name !== undefined) { field.focus(); }
    }
  }
  save.addEventListener("click", function () {
    var real = field.value.trim();
    if (!real) {
      error.textContent = t("context.realNameRequired");
      field.focus();
      return;
    }
    sendNew({ name: name, real_name: real });
  });
  field.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      save.click();
    }
  });
  ignore.addEventListener("click", function () { sendNew({ name: name }); });
  controls.appendChild(field);
  controls.appendChild(save);
  controls.appendChild(ignore);
  row.appendChild(controls);
  row.appendChild(error);
  return row;
}

/* Chat fragments: each one opens its versions (blocks.js). */
function renderChatBlocks(chat) {
  var blocks = $("block-list");
  blocks.textContent = "";
  chat.blocks.forEach(function (block) {
    if (block.deleted) { return; }
    var item = document.createElement("li");
    var button = el("button", "", "fragment-button");
    button.type = "button";
    button.setAttribute("aria-haspopup", "dialog");
    button.title = t("context.fragmentTitle");
    button.appendChild(el("span", block.filename_real +
      (block.label ? " [" + block.label + "]" : ""), "fragment-name"));
    button.appendChild(el("span", " v" + block.version, "note"));
    button.addEventListener("click", function () { openBlock(chat.id, block); });
    item.appendChild(button);
    blocks.appendChild(item);
  });
  if (!chat.blocks.length) {
    blocks.appendChild(el("li", t("common.none"), "note"));
  }
}

function renderReview(data, panelId) {
  var panel = $(panelId);
  panel.textContent = "";
  if (!data) {
    panel.appendChild(el("p", t("review.noSend"), "note"));
    return;
  }
  var errors = data.errors || [];
  if (errors.length) {
    var errorList = document.createElement("ul");
    errors.forEach(function (message) {
      var item = document.createElement("li");
      item.className = "error";
      item.textContent = serverText(message);
      errorList.appendChild(item);
    });
    panel.appendChild(errorList);
  }
  var counts = data.counts || {};
  var parts = [];
  Object.keys(counts).sort().forEach(function (type) {
    parts.push(counts[type] + " " + type);
  });
  if (parts.length) {
    panel.appendChild(el("p", t("review.aliases", { list: parts.join(", ") })));
  }
  panel.appendChild(el("p", t("review.strings", {
    total: data.strings_total, interpolated: data.strings_interpolated
  })));
  collapsibleList(panel, t("review.newInPrompt"), data.new_in_prompt);
  collapsibleList(panel, t("review.plainWords"), data.plain_words_matching);
  collapsibleList(panel, t("review.declaredKept"), data.declared_but_kept);
  collapsibleList(panel, t("review.warnings"), (data.warnings || []).map(serverText));
  var details = document.createElement("details");
  details.className = "file-details";
  details.appendChild(el("summary", t("review.kept")));
  var kept = data.kept || {};
  Object.keys(kept).sort().forEach(function (category) {
    var ul = document.createElement("ul");
    var texts = (kept[category] || []).join(", ");
    ul.appendChild(el("li", category + ": " + (texts || t("common.none"))));
    details.appendChild(ul);
  });
  panel.appendChild(details);
}

function collapsibleList(panel, title, items) {
  if (!items || !items.length) { return; }
  var details = document.createElement("details");
  details.className = "file-details";
  details.appendChild(el("summary", title + " (" + items.length + ")"));
  var ul = document.createElement("ul");
  items.forEach(function (item) {
    ul.appendChild(el("li", String(item)));
  });
  details.appendChild(ul);
  panel.appendChild(details);
}

/* ------------------------------------------------------------------ */
/* Right panel width: drag the edge, the width is remembered           */
/* ------------------------------------------------------------------ */

var PANEL_WIDTH_KEY = "codeveil.panel.width";
var PANEL_WIDTH_MIN = 300;

/* Valid width (pure): between the minimum and half the window. */
function clampPanelWidth(width, windowWidth) {
  var max = Math.max(PANEL_WIDTH_MIN, Math.floor(windowWidth / 2));
  return Math.min(max, Math.max(PANEL_WIDTH_MIN, Math.round(width)));
}

function initPanelWidth() {
  var handle = $("panel-handle");
  var layout = document.querySelector(".layout");
  var current = 0;
  var saved = 0;
  try { saved = Number(window.localStorage.getItem(PANEL_WIDTH_KEY)) || 0; } catch (error) { saved = 0; }
  var setWidth = function (width, persist) {
    current = clampPanelWidth(width, window.innerWidth);
    layout.style.setProperty("--panel-width-chosen", current + "px");
    if (persist) {
      try { window.localStorage.setItem(PANEL_WIDTH_KEY, String(current)); } catch (error) { /* optional */ }
    }
  };
  if (saved) { setWidth(saved, false); }
  var currentWidth = function () { return current || $("right-panel").getBoundingClientRect().width; };
  handle.addEventListener("pointerdown", function (event) {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing");
    var startX = event.clientX;
    var startWidth = currentWidth();
    var move = function (e) { setWidth(startWidth + (startX - e.clientX), false); };
    var release = function () {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", release);
      handle.removeEventListener("pointercancel", release);
      document.body.classList.remove("resizing");
      setWidth(current, true);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", release);
    handle.addEventListener("pointercancel", release);
  });
  handle.addEventListener("keydown", function (event) {
    var step = event.key === "ArrowLeft" ? 20 : event.key === "ArrowRight" ? -20 : 0;
    if (!step) { return; }
    event.preventDefault();
    setWidth(currentWidth() + step, true);
  });
  // Double click: back to the default width.
  handle.addEventListener("dblclick", function () {
    current = 0;
    layout.style.removeProperty("--panel-width-chosen");
    try { window.localStorage.removeItem(PANEL_WIDTH_KEY); } catch (error) { /* optional */ }
  });
}
