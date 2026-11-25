"use strict";

/* Automatic title. After the first send of a new chat the server asks
   for the title in parallel; the page follows it with light polling
   (GET /api/chats/<id>/title) while title_auto is still true and shows
   it with a typewriter effect in the top bar, in the list item and in the
   chat context title of the side menu. With prefers-reduced-motion the
   change is direct. If it does not arrive (failure or polling runs out),
   the chat stays "New chat" without a notice. */

var TITLE_INTERVAL = 1500;
var TITLE_ATTEMPTS = 60;
var TYPING_STEP = 35;
var titlePolls = {};

/* False when the "Name new chats automatically" setting is off: the
   server then asks for no title, so there is nothing to wait for. */
function autoTitleOn() {
  return !state.config || state.config.auto_title !== false;
}

/* Follows the title of a chat (only once per chat at a time). */
function followTitle(id) {
  if (!id || titlePolls[id] || !autoTitleOn()) { return; }
  titlePolls[id] = true;
  var attempts = 0;
  var step = function () {
    attempts += 1;
    api("GET", "/api/chats/" + id + "/title").then(function (data) {
      if (data.title_auto && attempts < TITLE_ATTEMPTS) {
        setTimeout(step, TITLE_INTERVAL);
        return;
      }
      delete titlePolls[id];
      if (!data.title_auto) { showTitle(id, data.title || ""); }
    }).catch(function () { delete titlePolls[id]; });
  };
  setTimeout(step, TITLE_INTERVAL);
}

/* Applies the received title to the open chat, the list and the menu. */
function showTitle(id, title) {
  (state.chats || []).forEach(function (summary) {
    if (summary.id === id) { summary.title = title; summary.title_auto = false; }
  });
  var open = state.chat && state.chat.id === id;
  if (open) { state.chat.title = title; state.chat.title_auto = false; }
  if (!title) { return; }
  if (open) {
    typeTitle($("chat-title"), title);
    typeTitle($("context-title"), title);
  }
  var item = document.querySelector('.chat-item[data-id="' + id + '"]');
  if (!item) { return; }
  var more = item.querySelector(".more-button");
  if (more) { more.setAttribute("aria-label", t("menu.chatActionsFor", { name: title })); }
  var name = item.querySelector(".chat-title-text");
  if (name) { typeTitle(name, title); }
}

/* The title already arrived when the freshly created chat opens (the
   response took longer): it is premiered anyway, from "New chat", with
   the same effect. */
function premiereTitle(id, title) {
  if (!title || reducedMotion()) { return; }
  $("chat-title").textContent = t("chat.new");
  $("context-title").textContent = t("chat.new");
  var item = document.querySelector('.chat-item[data-id="' + id + '"] .chat-title-text');
  if (item) { item.textContent = t("chat.new"); }
  showTitle(id, title);
}

/* Typewriter effect: the text appears letter by letter. The screen
   reader gets the whole title at once (aria-label). */
function typeTitle(node, title) {
  if (node.textContent === title || node.dataset.typing === title) { return; }
  if (reducedMotion()) { node.textContent = title; return; }
  node.setAttribute("aria-label", title);
  node.classList.add("typing");
  node.dataset.typing = title;
  var length = 0;
  var advance = function () {
    if (node.dataset.typing !== title) { return; } // another title replaced it
    length += 1;
    node.textContent = title.slice(0, length);
    if (length < title.length) {
      setTimeout(advance, TYPING_STEP);
    } else {
      node.classList.remove("typing");
      node.removeAttribute("aria-label");
      delete node.dataset.typing;
    }
  };
  node.textContent = "";
  advance();
}

/* ------------------------------------------------------------------ */
/* Rename in place: click on the title of the top bar                  */
/* ------------------------------------------------------------------ */

/* Only a created, active chat: the draft is not on disk yet and an
   archived chat is read-only. */
function titleEditable(chat) {
  return !!chat && !chat.draft && !isArchived(chat);
}

/* The title is a button when it can be renamed; otherwise it stays as
   plain text (disabled, same look). */
function paintTitleButton(chat) {
  var button = $("btn-chat-title");
  var editable = titleEditable(chat);
  button.disabled = !editable;
  button.title = editable ? t("chat.renameTitle") : "";
}

var titleEdit = null; // {id, goal, title} while the field is open

function startTitleEdit() {
  var chat = state.chat;
  if (!titleEditable(chat) || titleEdit) { return; }
  titleEdit = { id: chat.id, goal: chat.goal || "", title: chat.title || "" };
  var input = $("chat-title-input");
  // The provisional "New chat" of a chat still waiting for its title starts empty.
  input.value = chat.title_auto && chat.title === "New chat" ? "" : (chat.title || "");
  $("btn-chat-title").hidden = true;
  input.hidden = false;
  input.focus();
  input.select();
}

/* save: Enter or leaving the field; Esc cancels. returnFocus: back on
   the title (keyboard), not when the click went somewhere else. An empty
   or unchanged title saves nothing. */
async function finishTitleEdit(save, returnFocus) {
  var edit = titleEdit;
  if (!edit) { return; }
  titleEdit = null;
  var input = $("chat-title-input");
  var title = input.value.trim();
  input.hidden = true;
  $("btn-chat-title").hidden = false;
  if (returnFocus) { $("btn-chat-title").focus(); }
  if (!save || !title || title === edit.title) { return; }
  $("chat-title").textContent = title;
  try {
    await api("POST", "/api/chats/" + edit.id + "/edit", { title: title, goal: edit.goal });
    if (state.chat && state.chat.id === edit.id) { await openChat(edit.id); }
    await refreshList();
  } catch (error) {
    if (state.chat && state.chat.id === edit.id) { $("chat-title").textContent = displayTitle(state.chat); }
    $("send-error").textContent = error.message;
  }
}

function initTitleEdit() {
  var input = $("chat-title-input");
  $("btn-chat-title").addEventListener("click", startTitleEdit);
  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      finishTitleEdit(true, true);
    } else if (event.key === "Escape") {
      // It does not reach the global Esc (floating columns).
      event.preventDefault();
      event.stopPropagation();
      finishTitleEdit(false, true);
    }
  });
  input.addEventListener("blur", function () { finishTitleEdit(true, false); });
}
