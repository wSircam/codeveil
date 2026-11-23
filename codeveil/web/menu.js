"use strict";

/* "..." action menu (a button with a popup menu) for each chat of the
   list. Keyboard: Enter, Space or the arrows open it; the arrows, Home
   and End move through it; Esc closes it and returns the focus to the
   button; Tab or a click outside close it. */

var openMenu = null;

/* options: [{text, action, danger}]. `extra` (optional) customizes the
   trigger button: {text, title, label, className} (e.g. the attach "+"). */
function actionMenu(name, options, extra) {
  extra = extra || {};
  var wrapper = el("div", "", "action-menu" + (extra.className ? " " + extra.className : ""));
  var trigger = el("button", extra.text || "...", "icon-button more-button");
  trigger.type = "button";
  trigger.title = extra.title || t("menu.chatActions");
  trigger.setAttribute("aria-label", extra.label || t("menu.chatActionsFor", { name: name }));
  trigger.setAttribute("aria-haspopup", "menu");
  trigger.setAttribute("aria-expanded", "false");
  var list = el("div", "", "popup-menu");
  list.setAttribute("role", "menu");
  list.hidden = true;
  var menu = { wrapper: wrapper, trigger: trigger, list: list };
  options.forEach(function (option) {
    var item = el("button", option.text, option.danger ? "item-danger" : null);
    item.type = "button";
    item.tabIndex = -1;
    item.setAttribute("role", "menuitem");
    item.addEventListener("click", function () {
      closeActionMenu(true);
      option.action();
    });
    list.appendChild(item);
  });
  trigger.addEventListener("click", function () {
    if (openMenu === menu) { closeActionMenu(false); } else { openActionMenu(menu, 0); }
  });
  trigger.addEventListener("keydown", function (event) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      openActionMenu(menu, event.key === "ArrowUp" ? -1 : 0);
    }
  });
  list.addEventListener("keydown", function (event) { menuKey(menu, event); });
  wrapper.addEventListener("focusout", function (event) {
    if (openMenu === menu && !wrapper.contains(event.relatedTarget)) {
      closeActionMenu(false);
    }
  });
  wrapper.appendChild(trigger);
  wrapper.appendChild(list);
  return wrapper;
}

function menuItems(menu) {
  return Array.prototype.slice.call(menu.list.querySelectorAll('[role="menuitem"]'));
}

/* index: 0 the first one, -1 the last one. */
function openActionMenu(menu, index) {
  closeActionMenu(false);
  openMenu = menu;
  menu.list.hidden = false;
  menu.trigger.setAttribute("aria-expanded", "true");
  var items = menuItems(menu);
  if (items.length) { items[index < 0 ? items.length - 1 : index].focus(); }
}

/* returnFocus: moves the focus to the "..." button (Esc or after choosing). */
function closeActionMenu(returnFocus) {
  var menu = openMenu;
  if (!menu) { return; }
  openMenu = null;
  menu.list.hidden = true;
  menu.trigger.setAttribute("aria-expanded", "false");
  if (returnFocus && document.body.contains(menu.trigger)) { menu.trigger.focus(); }
}

function menuKey(menu, event) {
  var items = menuItems(menu);
  var current = items.indexOf(document.activeElement);
  var target = null;
  if (event.key === "ArrowDown") { target = (current + 1) % items.length; }
  if (event.key === "ArrowUp") { target = (current - 1 + items.length) % items.length; }
  if (event.key === "Home") { target = 0; }
  if (event.key === "End") { target = items.length - 1; }
  if (target !== null) {
    event.preventDefault();
    items[target].focus();
  } else if (event.key === "Escape") {
    // It does not reach the global Esc, which would close the floating side menu.
    event.preventDefault();
    event.stopPropagation();
    closeActionMenu(true);
  }
}

document.addEventListener("click", function (event) {
  if (openMenu && !openMenu.wrapper.contains(event.target)) {
    closeActionMenu(false);
  }
});
