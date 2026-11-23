"use strict";

/* Light / dark / auto theme. Loaded in <head> without defer so data-theme
   is set before first paint (no flash). "auto" = no attribute: style.css
   follows prefers-color-scheme by itself, so reacting to OS theme changes
   needs no JS. */
var THEME_KEY = "codeveil.theme";

function savedTheme() {
  try {
    var t = localStorage.getItem(THEME_KEY);
    return t === "light" || t === "dark" ? t : "auto";
  } catch (e) { return "auto"; }
}

function applyTheme(theme) {
  var root = document.documentElement;
  if (theme === "light" || theme === "dark") { root.setAttribute("data-theme", theme); }
  else { root.removeAttribute("data-theme"); }
}

function saveTheme(theme) {
  try {
    if (theme === "auto") { localStorage.removeItem(THEME_KEY); }
    else { localStorage.setItem(THEME_KEY, theme); }
  } catch (e) { /* no storage: applies to this session only */ }
  applyTheme(theme);
}

applyTheme(savedTheme());
