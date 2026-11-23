"use strict";

/* Core: global state and shared helpers. */

var state = {
  config: null,
  chats: [],
  chat: null,
  // Side menu view: "list" (chats) or "context" (of the open chat).
  menuView: "list",
  fragments: [],
  images: [], // pasted or attached; memory only (see images.js)
  lastSend: null,
  // Unsaved review per chat id (Review or a failed send); the saved one
  // of the last send arrives in chat.last_review.
  reviews: {}
};

function $(id) { return document.getElementById(id); }

function el(tag, text, className) {
  var node = document.createElement(tag);
  if (text !== undefined && text !== null) { node.textContent = text; }
  if (className) { node.className = className; }
  return node;
}

/* Tokens for display: dot as the thousands separator ("12.480"); it
   does not depend on the browser language. */
function formatThousands(n) {
  return String(Math.max(0, Math.floor(Number(n) || 0))).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

/* "input 12.480 \u00b7 output 1.203" or "" without data. */
function tokensText(tokens) {
  if (!tokens) { return ""; }
  return t("tokens.inline", {
    input: formatThousands(tokens.input),
    output: formatThousands(tokens.output)
  });
}

/* Compact figure for the icon: 950, 5.4k, 40k, 1.2M. */
function compactTokens(n) {
  n = Math.max(0, Math.floor(Number(n) || 0));
  if (n < 1000) { return String(n); }
  if (n < 1000000) {
    var thousands = n < 10000 ? Math.round(n / 100) / 10 : Math.round(n / 1000);
    return thousands >= 1000 ? "1M" : thousands + "k";
  }
  return (Math.round(n / 100000) / 10) + "M";
}

/* Icon text: compact "input / output", or "" without data. */
function tokensSummary(total) {
  if (!total) { return ""; }
  return compactTokens(total.input) + " / " + compactTokens(total.output);
}

/* Breakdown rows: one per chat response, numbered as in the timeline;
   `tokens` is null if that response did not report usage. */
function tokensBreakdown(chat) {
  var rows = [];
  ((chat && chat.turns) || []).forEach(function (turn) {
    if (turn.role !== "response") { return; }
    rows.push({ number: rows.length + 1, tokens: turn.tokens || null });
  });
  return rows;
}

function token() {
  var meta = document.querySelector('meta[name="token"]');
  return meta ? meta.content : "";
}

/* Error with the translated text of a server error object; the object
   stays in `error.error`. */
function requestError(payload, status) {
  var error = new Error(payload ? errorMessage(payload) : t("error.http", { status: status }));
  error.error = payload || null;
  error.status = status;
  return error;
}

async function api(method, path, body) {
  var options = { method: method, headers: { "X-Token": token() } };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  var response = await fetch(path, options);
  var text = await response.text();
  var data = {};
  if (text) { try { data = JSON.parse(text); } catch (e) { data = {}; } }
  if (!response.ok) {
    throw requestError(data.error, response.status);
  }
  return data;
}

/* Returns true if the text reached the clipboard. */
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (e) {
    var area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
    document.body.removeChild(area);
    return ok;
  }
}

/* Copies and confirms it on the button itself ("Copied" for a moment). */
async function copyWithNotice(button, text) {
  var ok = await copyText(text);
  if (!button.copyTimer) { button.dataset.originalText = button.textContent; }
  clearTimeout(button.copyTimer);
  button.textContent = ok ? t("common.copied") : t("common.copyFailed");
  button.classList.toggle("copied", ok);
  button.copyTimer = setTimeout(function () {
    button.copyTimer = null;
    var key = button.getAttribute("data-i18n");
    button.textContent = key ? t(key) : button.dataset.originalText;
    button.classList.remove("copied");
  }, 1500);
}

/* true if the system asks for reduced motion (no animations). */
function reducedMotion() {
  return !window.matchMedia ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
