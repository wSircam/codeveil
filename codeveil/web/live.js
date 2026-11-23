"use strict";

/* Live response for models with "Reasoning: display" set to live. The
   server answers NDJSON (one JSON line per event): "reasoning" and
   "text" already restored ({append} adds, {full} replaces) and at the
   end "done" with the same result as /send, or "error". While it
   arrives a provisional response is painted under the sent message
   (plain text); at the end, openChat replaces it with the real turn
   (markdown and code). Without streaming support in the browser or the
   server the normal send is used. */

/* Data of the chosen model ({provider, model}; with no choice, the
   default one) in the page config, or null. */
function modelData(chosen) {
  var config = state.config || {};
  var wanted = chosen && chosen.provider ? chosen : (config.default_model || {});
  var provider = (config.providers || []).filter(function (p) {
    return p.name === wanted.provider;
  })[0];
  if (!provider) { return null; }
  return (provider.models || []).filter(function (m) { return m.id === wanted.model; })[0] || null;
}

function isLiveModel(chosen) {
  var model = modelData(chosen);
  return !!model && model.reasoning_display === "live";
}

/* fetch with a body readable in parts (ReadableStream) and TextDecoder. */
function supportsLive() {
  return typeof window.ReadableStream === "function" &&
    typeof window.TextDecoder === "function" &&
    typeof window.Response === "function" && "body" in window.Response.prototype;
}

/* Complete lines of an NDJSON buffer and what is left (pure). */
function splitLines(buffer) {
  var parts = buffer.split("\n");
  var rest = parts.pop();
  return { lines: parts.filter(function (l) { return l.trim(); }), rest: rest };
}

/* Accumulated text after an {append} or {full} event (pure). */
function applyEvent(current, event) {
  if (typeof event.full === "string") { return event.full; }
  return current + (typeof event.append === "string" ? event.append : "");
}

/* Live POST: calls onEvent for each reasoning/text event and returns the
   result of the "done" event. If the server answers plain JSON (for
   example an error before starting), it is handled like api(). */
async function apiLive(path, body, onEvent) {
  var response = await fetch(path + "?stream=1", {
    method: "POST",
    headers: { "X-Token": token(), "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });
  var type = response.headers.get("Content-Type") || "";
  if (type.indexOf("application/x-ndjson") < 0 || !response.body) {
    var text = await response.text();
    var data = {};
    if (text) { try { data = JSON.parse(text); } catch (e) { data = {}; } }
    if (!response.ok) { throw requestError(data.error, response.status); }
    return data;
  }
  return readEvents(response.body.getReader(), onEvent);
}

async function readEvents(reader, onEvent) {
  var decoder = new TextDecoder();
  var rest = "";
  var done = null;
  var handle = function (line) {
    var event;
    try { event = JSON.parse(line); } catch (e) { return; }
    if (event.event === "done") { done = event.result || {}; }
    else if (event.event === "error") { throw requestError(event.error, 200); }
    else { onEvent(event); }
  };
  for (;;) {
    var step = await reader.read();
    if (step.done) { break; }
    var parts = splitLines(rest + decoder.decode(step.value, { stream: true }));
    rest = parts.rest;
    parts.lines.forEach(handle);
  }
  rest += decoder.decode();
  if (rest.trim()) { handle(rest); }
  if (!done) { throw new Error(t("live.cut")); }
  return done;
}

/* ------------------------------------------------------------------ */
/* Provisional response in the timeline                                */
/* ------------------------------------------------------------------ */

var liveResponse = null;

function showLive(model) {
  removeLive();
  var article = el("article", "", "turn turn-response turn-live");
  article.setAttribute("aria-busy", "true");
  article.appendChild(el("p", t("live.inProgress") + (model ? " - " + model : ""), "turn-mark"));
  var collapsible = el("details", "", "reasoning reasoning-live");
  collapsible.open = true;
  collapsible.hidden = true;
  var summary = el("summary", t("live.reasoning"));
  var pre = el("pre", "", "reasoning-text");
  collapsible.appendChild(summary);
  collapsible.appendChild(pre);
  var text = el("div", "", "turn-text live-text");
  article.appendChild(collapsible);
  article.appendChild(text);
  $("timeline").appendChild(article);
  var r = { article: article, collapsible: collapsible, summary: summary, pre: pre, text: text,
    reasoning: "", body: "", touched: false };
  // If the user opens or closes the reasoning, their choice is kept
  // (the summary click also arrives with Enter or Space).
  summary.addEventListener("click", function () { r.touched = true; });
  liveResponse = r;
}

/* true if the node is (almost) at the end of its scroll: only then the
   arriving text is followed; if the user scrolled up, it is not moved. */
function nearEnd(node) {
  return !!node && node.scrollHeight - node.scrollTop - node.clientHeight < 48;
}

function liveEvent(event) {
  var r = liveResponse;
  if (!r) { return; }
  var zone = document.querySelector(".zone-center");
  var follow = nearEnd(zone);
  if (pendingBubble) { pendingBubble.status.textContent = t("live.answering"); }
  if (event.event === "reasoning") {
    var followPre = nearEnd(r.pre);
    r.reasoning = applyEvent(r.reasoning, event);
    r.pre.textContent = r.reasoning;
    r.collapsible.hidden = !r.reasoning;
    if (followPre) { r.pre.scrollTop = r.pre.scrollHeight; }
  } else if (event.event === "text") {
    r.body = applyEvent(r.body, event);
    r.text.textContent = r.body;
    if (r.body && !r.reasoningDone) {
      r.reasoningDone = true;
      r.summary.textContent = t("timeline.reasoning");
      if (!r.touched) { r.collapsible.open = false; }
    }
  }
  if (follow) { zone.scrollTop = zone.scrollHeight; }
}

function removeLive() {
  if (liveResponse && liveResponse.article.parentNode) {
    liveResponse.article.remove();
  }
  liveResponse = null;
}
