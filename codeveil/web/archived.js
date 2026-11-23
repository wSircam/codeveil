"use strict";

/* Archived chats: collapsible "Archived (N)" section at the bottom of
   the side menu, read-only notice of the open chat and transitions when
   a chat moves between active and archived. An archived chat cannot be
   sent, reviewed or rebuilt until it is unarchived; its timeline looks
   normal. */

var KEY_ARCHIVED_OPEN = "codeveil.archived.open";
var LEAVE_DURATION = 160;

function isArchived(chat) {
  return !!chat && chat.status === "archived";
}

/* Section order: most recently archived first. */
function byRecentlyArchived(a, b) {
  var x = a.archived_at || "";
  var y = b.archived_at || "";
  return x < y ? 1 : (x > y ? -1 : 0);
}

function renderArchived(archived) {
  var list = $("archived-list");
  var section = $("archived-section");
  list.textContent = "";
  $("archived-summary").textContent = t("archived.summary", { count: archived.length });
  section.hidden = !archived.length;
  archived.forEach(function (summary) { list.appendChild(chatItem(summary)); });
  if (state.moved && !section.open &&
      archived.some(function (r) { return r.id === state.moved; })) {
    // The chat entered a closed section: a pulse on the counter.
    pulse($("archived-summary"));
  }
}

function pulse(node) {
  node.classList.remove("counter-change");
  void node.offsetWidth; // restarts the animation
  node.classList.add("counter-change");
}

/* Short exit of the item before moving it (no wait with reduced motion). */
function animateLeave(id) {
  var item = document.querySelector('.chat-item[data-id="' + id + '"]');
  if (!item || reducedMotion()) { return Promise.resolve(); }
  item.classList.add("item-leaving");
  return new Promise(function (done) { setTimeout(done, LEAVE_DURATION); });
}

/* After moving a chat the focus is not lost: it goes to its "..." in the
   new list or, if it ended up inside the closed section, to its title. */
function focusMoved(id) {
  if (document.activeElement && document.activeElement !== document.body) { return; }
  var item = document.querySelector('.chat-item[data-id="' + id + '"]');
  if (!item) { return; }
  var section = $("archived-section");
  if (section.contains(item) && !section.open) {
    $("archived-summary").focus();
  } else {
    item.querySelector(".more-button").focus();
  }
}

/* "Archived chat: read-only" notice and disabled compose zone. */
function showReadOnly(chat) {
  var archived = isArchived(chat);
  $("archived-notice").hidden = !archived;
  $("compose-zone").classList.toggle("read-only", archived);
  ["message", "btn-add-attachment"].forEach(function (id) {
    $(id).disabled = archived;
  });
  if (archived) { hidePreview(); }
}

function readArchivedOpen() {
  try {
    return window.localStorage.getItem(KEY_ARCHIVED_OPEN) === "1";
  } catch (e) {
    return false;
  }
}

function saveArchivedOpen(open) {
  try {
    window.localStorage.setItem(KEY_ARCHIVED_OPEN, open ? "1" : "0");
  } catch (e) {
    /* no storage: the section is closed again after reloading */
  }
}

function initArchived() {
  var section = $("archived-section");
  section.open = readArchivedOpen();
  section.addEventListener("toggle", function () {
    saveArchivedOpen(section.open);
  });
  $("btn-unarchive").addEventListener("click", function () {
    if (!state.chat) { return; }
    var id = state.chat.id;
    changeArchiveState(id, "unarchive").then(function () {
      $("message").focus();
    }).catch(function (error) { $("send-error").textContent = error.message; });
  });
}
