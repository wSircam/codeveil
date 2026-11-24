"use strict";

/* Reusable popup menu (a button with a popup menu): the "..." of each
   chat of the list, the chat menu of the top bar, the attach "+" and the
   send options. Keyboard: Enter, Space or the arrows open it; the arrows,
   Home and End move through the enabled items; Esc closes it and returns
   the focus to the button; Tab or a click outside close it.

   Items: [{labelKey | text, handler | action, disabled, danger, hidden}].
   labelKey is translated with t() each time the menu opens. `items` can
   also be a function that returns that array: it is called on every open,
   so the menu always reflects the current state. */

var openMenu = null;

/* Builds a menu with its own trigger. `extra` (optional) customizes the
   trigger: {text, title, label, className, id}. */
function actionMenu(name, items, extra) {
  extra = extra || {};
  var wrapper = el("div", "", "action-menu" + (extra.className ? " " + extra.className : ""));
  var trigger = el("button", extra.text || "...", "icon-button more-button");
  trigger.type = "button";
  if (extra.id) { trigger.id = extra.id; }
  trigger.title = extra.title || t("menu.chatActions");
  trigger.setAttribute("aria-label", extra.label || t("menu.chatActionsFor", { name: name }));
  var list = el("div", "", "popup-menu");
  wrapper.appendChild(trigger);
  wrapper.appendChild(list);
  bindMenu(wrapper, trigger, list, items);
  return wrapper;
}

/* Wires a trigger and its list. Used by actionMenu and by menus written
   in index.html: with `items` null the static menuitems are kept (their
   own click listeners do the work). */
function bindMenu(wrapper, trigger, list, items) {
  var menu = { wrapper: wrapper, trigger: trigger, list: list, items: items || null };
  trigger.setAttribute("aria-haspopup", "menu");
  trigger.setAttribute("aria-expanded", "false");
  list.setAttribute("role", "menu");
  list.hidden = true;
  if (menu.items) { fillMenu(menu); }
  // Capture: the menu closes (focus back on the trigger) before the item runs.
  list.addEventListener("click", function (event) {
    var item = event.target.closest('[role="menuitem"]');
    if (item && !item.disabled && openMenu === menu) { closeActionMenu(true); }
  }, true);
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
  return menu;
}

/* (Re)builds the items of a menu with dynamic items. */
function fillMenu(menu) {
  var items = typeof menu.items === "function" ? menu.items() : menu.items;
  menu.list.textContent = "";
  (items || []).forEach(function (option) {
    if (option.hidden) { return; }
    var label = option.labelKey ? t(option.labelKey) : option.text;
    var item = el("button", label, option.danger ? "item-danger" : null);
    item.type = "button";
    item.tabIndex = -1;
    item.disabled = !!option.disabled;
    item.setAttribute("role", "menuitem");
    var handler = option.handler || option.action;
    item.addEventListener("click", function () { if (handler) { handler(); } });
    menu.list.appendChild(item);
  });
}

/* Enabled items, the only ones the keyboard visits. */
function menuItems(menu) {
  return Array.prototype.slice.call(menu.list.querySelectorAll('[role="menuitem"]'))
    .filter(function (item) { return !item.disabled; });
}

/* index: 0 the first one, -1 the last one. */
function openActionMenu(menu, index) {
  if (menu.trigger.disabled) { return; }
  closeActionMenu(false);
  if (menu.items) { fillMenu(menu); }
  openMenu = menu;
  menu.list.hidden = false;
  menu.trigger.setAttribute("aria-expanded", "true");
  var items = menuItems(menu);
  if (items.length) { items[index < 0 ? items.length - 1 : index].focus(); }
}

/* returnFocus: moves the focus to the trigger (Esc or after choosing). */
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
  if (items.length) {
    if (event.key === "ArrowDown") { target = (current + 1) % items.length; }
    if (event.key === "ArrowUp") { target = (current - 1 + items.length) % items.length; }
    if (event.key === "Home") { target = 0; }
    if (event.key === "End") { target = items.length - 1; }
  }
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
