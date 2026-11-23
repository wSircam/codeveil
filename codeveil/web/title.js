"use strict";

/* Automatic title. After the first send of a new chat the server asks
   for the title in parallel; the page follows it with light polling
   (GET /api/chats/<id>/title) while title_auto is still true and shows
   it with a typewriter effect in the header, in the list item and in the
   chat context title of the side menu. With prefers-reduced-motion the
   change is direct. If it does not arrive (failure or polling runs out),
   the chat stays "New chat" without a notice. */

var TITLE_INTERVAL = 1500;
var TITLE_ATTEMPTS = 60;
var TYPING_STEP = 35;
var titlePolls = {};

/* Follows the title of a chat (only once per chat at a time). */
function followTitle(id) {
  if (!id || titlePolls[id]) { return; }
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
