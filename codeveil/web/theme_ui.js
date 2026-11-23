"use strict";

/* Theme selector in Settings > Appearance (see theme.js). */
document.addEventListener("DOMContentLoaded", function () {
  var field = document.getElementById("aj-theme");
  if (!field) { return; }
  field.value = savedTheme();
  field.addEventListener("change", function () { saveTheme(field.value); });
});
