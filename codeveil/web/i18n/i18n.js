"use strict";

/* UI translations (vanilla JS, no build step).

   Each language is a JSON file in codeveil/i18n/; the server generates one
   script (/static/i18n/locales.js) that calls
     registerLocale("<code>", { name: "<native name>", messages: { ... } });
   where `messages` is a flat JSON object of "namespace.key": "text".
   English ("en") is the reference dictionary and the fallback for any
   missing key.

   - t(key, params) returns the text with {name} placeholders filled in.
     With params.count, the plural form "<key>.<category>" is used
     (category from Intl.PluralRules: "one", "other", ...; "other" is the
     fallback).
   - Static HTML is translated with data-i18n (textContent),
     data-i18n-title, data-i18n-placeholder and data-i18n-aria-label.
   - Language order: saved preference -> browser language -> English.
     setLocale() applies a language live and fires "localechange" on
     document. */

var LOCALE_KEY = "codeveil.locale";
var DEFAULT_LOCALE = "en";
var I18N_ATTRIBUTES = [
  ["data-i18n-title", "title"],
  ["data-i18n-placeholder", "placeholder"],
  ["data-i18n-aria-label", "aria-label"]
];

var i18nState = { locales: {}, order: [], current: null };

function registerLocale(code, definition) {
  definition = definition || {};
  if (!i18nState.locales[code]) { i18nState.order.push(code); }
  i18nState.locales[code] = {
    code: code,
    name: definition.name || code,
    messages: definition.messages || {}
  };
}

/* [{code, name}] in registration order. */
function availableLocales() {
  return i18nState.order.map(function (code) {
    return { code: code, name: i18nState.locales[code].name };
  });
}

/* Registered code that matches a language tag ("es-MX" -> "es"), or null (pure). */
function matchLocale(tag, codes) {
  if (!tag) { return null; }
  var wanted = String(tag).toLowerCase();
  var exact = null;
  var base = null;
  codes.forEach(function (code) {
    var lower = code.toLowerCase();
    if (lower === wanted) { exact = code; }
    if (!base && lower === wanted.split("-")[0]) { base = code; }
  });
  return exact || base;
}

function savedLocale() {
  try { return window.localStorage.getItem(LOCALE_KEY); } catch (error) { return null; }
}

/* Saved preference, then the browser languages, then English. */
function detectLocale() {
  var codes = i18nState.order;
  var saved = matchLocale(savedLocale(), codes);
  if (saved) { return saved; }
  var tags = typeof navigator !== "undefined" ?
    (navigator.languages || [navigator.language]) : [];
  for (var i = 0; i < tags.length; i += 1) {
    var found = matchLocale(tags[i], codes);
    if (found) { return found; }
  }
  return i18nState.locales[DEFAULT_LOCALE] ? DEFAULT_LOCALE : (codes[0] || DEFAULT_LOCALE);
}

function getLocale() {
  if (!i18nState.current) { i18nState.current = detectLocale(); }
  return i18nState.current;
}

function localeMessages(code) {
  var locale = i18nState.locales[code];
  return locale ? locale.messages : {};
}

/* true if the ACTIVE dictionary has the key (no English fallback). */
function hasMessage(key) {
  return Object.prototype.hasOwnProperty.call(localeMessages(getLocale()), key);
}

function lookup(key) {
  var active = localeMessages(getLocale());
  if (Object.prototype.hasOwnProperty.call(active, key)) { return active[key]; }
  var english = localeMessages(DEFAULT_LOCALE);
  if (Object.prototype.hasOwnProperty.call(english, key)) { return english[key]; }
  return null;
}

function pluralCategory(count) {
  try {
    return new Intl.PluralRules(getLocale()).select(count);
  } catch (error) {
    return count === 1 ? "one" : "other";
  }
}

/* Fills {name} placeholders; unknown ones stay as they are (pure). */
function interpolate(text, params) {
  return String(text).replace(/\{([A-Za-z0-9_]+)\}/g, function (whole, name) {
    if (params && Object.prototype.hasOwnProperty.call(params, name) &&
        params[name] !== null && params[name] !== undefined) {
      return String(params[name]);
    }
    return whole;
  });
}

function t(key, params) {
  var text = null;
  if (params && typeof params.count === "number") {
    text = lookup(key + "." + pluralCategory(params.count));
    if (text === null) { text = lookup(key + ".other"); }
  }
  if (text === null) { text = lookup(key); }
  if (text === null) { return key; }
  return interpolate(text, params);
}

/* Translates the static texts under `root` (the whole document by default). */
function translatePage(root) {
  root = root || document;
  Array.prototype.forEach.call(root.querySelectorAll("[data-i18n]"), function (node) {
    node.textContent = t(node.getAttribute("data-i18n"));
  });
  I18N_ATTRIBUTES.forEach(function (pair) {
    Array.prototype.forEach.call(root.querySelectorAll("[" + pair[0] + "]"), function (node) {
      node.setAttribute(pair[1], t(node.getAttribute(pair[0])));
    });
  });
}

function applyLocale() {
  document.documentElement.lang = getLocale();
  translatePage(document);
}

/* Applies a language live, remembers it and fires "localechange". */
function setLocale(code) {
  if (!i18nState.locales[code]) { return; }
  i18nState.current = code;
  try { window.localStorage.setItem(LOCALE_KEY, code); } catch (error) { /* optional */ }
  applyLocale();
  document.dispatchEvent(new CustomEvent("localechange", { detail: { locale: code } }));
}

function initI18n() {
  i18nState.current = detectLocale();
  applyLocale();
}

/* ------------------------------------------------------------------ */
/* Error objects from the server: {code, message, params?}             */
/* ------------------------------------------------------------------ */

/* Slug of a server label for its dictionary key ("global timeout" ->
   "global_timeout"). */
function labelKey(text) {
  return String(text).toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
}

/* Translates a server field label such as "provider foo, max_tokens":
   each comma-separated part is looked up in labels.*; unknown parts stay. */
function localizeLabel(text) {
  return String(text).split(", ").map(function (part) {
    var provider = /^provider (.+)$/.exec(part);
    if (provider) { return t("labels.provider", { name: provider[1] }); }
    var key = "labels." + labelKey(part);
    return hasMessage(key) ? t(key) : part;
  }).join(", ");
}

var LABEL_PARAMS = ["field", "kind", "provider"];

function localizeParams(params) {
  var result = {};
  Object.keys(params || {}).forEach(function (name) {
    var value = params[name];
    result[name] = LABEL_PARAMS.indexOf(name) >= 0 && typeof value === "string" ?
      localizeLabel(value) : value;
  });
  if (result.reason_code) {
    var reasonKey = "errors." + result.reason_code;
    if (hasMessage(reasonKey)) { result.reason = t(reasonKey); }
  }
  return result;
}

/* Text to show for an error object. A provider error keeps its message
   VERBATIM after a translated label; any other code uses errors.<code>
   from the active dictionary, or the server's English message. */
function errorMessage(error) {
  if (!error) { return ""; }
  if (typeof error === "string") { return error; }
  if (error.code === "provider_error") {
    var label = error.status === null || error.status === undefined ?
      t("error.providerNoStatus") : t("error.provider", { status: error.status });
    return label + " " + (error.message || "");
  }
  var key = "errors." + error.code;
  if (error.code && hasMessage(key)) {
    var text = interpolate(localeMessages(getLocale())[key], localizeParams(error.params));
    // A placeholder without its param (optional params): server text instead.
    if (!/\{[A-Za-z0-9_]+\}/.test(text)) { return text; }
  }
  return error.message || t("error.unknown");
}

/* ------------------------------------------------------------------ */
/* Fixed English texts that the server puts in reports and views       */
/* ------------------------------------------------------------------ */

var SERVER_TEXTS = [
  [/^leak: original name in the output \(alias: (.+)\)$/, "server.leakNameAlias", ["alias"]],
  [/^leak: original name in the output$/, "server.leakName", []],
  [/^leak: sensitive term in the output$/, "server.leakTerm", []],
  [/^leak: URL in the output$/, "server.leakUrl", []],
  [/^leak: email in the output$/, "server.leakEmail", []],
  [/^leak: IP address in the output$/, "server.leakIp", []],
  [/^leak: host name in the output$/, "server.leakHost", []],
  [/^round-trip error: first differing token at position (\d+) \(type (.+)\)$/, "server.roundtrip", ["position", "type"]],
  [/^warning: sequence of 8 or more digits$/, "server.warnDigits", []],
  [/^warning: new names in the prompt \(new_in_prompt\)$/, "server.warnNewInPrompt", []],
  [/^warning: plain words that match identifiers \(plain_words_matching\)$/, "server.warnPlainWords", []],
  [/^warning: declared names kept by the allowlist \(declared_but_kept\)$/, "server.warnDeclaredKept", []],
  [/^warning: strings with interpolation replaced whole$/, "server.warnInterpolation", []],
  [/^(\d+) new, (\d+) updated, (\d+) unchanged$/, "server.sendSummary", ["new", "updated", "unchanged"]],
  [/^(\d+) unchanged lines$/, "server.unchangedLines", ["count"]],
  [/^mentioned in response (\d+)$/, "server.mentionedIn", ["number"]],
  [/^mentioned in responses (.+) and (\d+)$/, "server.mentionedInMany", ["list", "last"]]
];

/* Translates a known fixed server text; anything else is returned as is. */
function serverText(text) {
  var value = String(text === null || text === undefined ? "" : text);
  for (var i = 0; i < SERVER_TEXTS.length; i += 1) {
    var match = SERVER_TEXTS[i][0].exec(value);
    if (!match) { continue; }
    var params = {};
    SERVER_TEXTS[i][2].forEach(function (name, index) {
      var raw = match[index + 1];
      params[name] = /^\d+$/.test(raw) ? Number(raw) : raw;
    });
    return t(SERVER_TEXTS[i][1], params);
  }
  return value;
}
