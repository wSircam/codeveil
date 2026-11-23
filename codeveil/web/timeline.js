"use strict";

/* Timeline of the open chat: the human messages and the restored
   responses, with their code blocks and warnings. */

/* Turns already shown of the open chat: only the new ones are animated. */
var shownTurns = { chat: null, count: 0 };

/* Text of a chat without turns; an archived one does not accept writing. */
function emptyTimelineText(chat) {
  if (chat && chat.status === "archived") { return t("timeline.archivedEmpty"); }
  if (chat && chat.draft) { return t("timeline.draftEmpty"); }
  return t("timeline.empty");
}

function renderTimeline() {
  var container = $("timeline");
  pendingBubble = null;
  removeLive();
  container.textContent = "";
  var chat = state.chat;
  if (!chat) {
    shownTurns = { chat: null, count: 0 };
    container.appendChild(el("p", t("common.loading"), "note empty"));
    return;
  }
  var sameChat = shownTurns.chat === chat.id;
  var from = sameChat ? shownTurns.count : chat.turns.length;
  shownTurns = { chat: chat.id, count: chat.turns.length };
  if (!chat.turns.length) {
    if (chat.draft) { container.appendChild(startupNode()); }
    else { container.appendChild(el("p", emptyTimelineText(chat), "note empty")); }
  }
  var lastNew = null;
  var responses = 0;
  chat.turns.forEach(function (turn, index) {
    if (turn.role === "response") { responses += 1; }
    var article = renderTurn(turn, responses);
    if (index >= from) {
      article.classList.add("turn-new");
      lastNew = article;
    }
    container.appendChild(article);
  });
  scrollTimeline(sameChat ? lastNew : null, !sameChat);
}

/* number: order of the response in the chat (used by "mentioned in
   response N" of the pending NEW_ names). */
function renderTurn(turn, number) {
  var article = el("article", "", "turn turn-" + turn.role);
  if (turn.role === "message") {
    // Chat style: bubble on the right, no label; the send summary stays
    // as a small note below.
    if (turn.rebuild) { article.appendChild(el("p", t("timeline.contextRebuilt"), "turn-mark")); }
    var bubble = el("div", "", "bubble");
    bubble.appendChild(el("p", turn.text || "", "turn-text"));
    article.appendChild(bubble);
    if (turn.summary) {
      article.appendChild(el("p", serverText(turn.summary), "note bubble-note"));
    }
    if (turn.context_summary) { article.appendChild(summaryDetails(turn)); }
    renderWarnings(article, turn.warnings);
    return article;
  }
  // AI response: no box; only a discreet mark with its number (the
  // pending NEW_ names say "mentioned in response N") and the model.
  article.appendChild(el("p", t("timeline.response", { number: number }) +
    (turn.model ? " - " + turn.model : ""), "turn-mark"));
  if (turn.reasoning) {
    var details = el("details", "", "reasoning");
    details.appendChild(el("summary", t("timeline.reasoning")));
    details.appendChild(el("pre", turn.reasoning, "reasoning-text"));
    article.appendChild(details);
  }
  if (turn.segments) {
    renderResponseSegments(article, turn.segments);
  } else {
    article.appendChild(el("p", turn.text || "", "turn-text"));
  }
  renderWarnings(article, turn.warnings);
  return article;
}

/* Brings the view to the new turn (smooth, the start of the response is
   visible) or, when another chat opens, to the end of the conversation
   without animation. */
function scrollTimeline(turn, toEnd) {
  var zone = document.querySelector(".zone-center");
  if (!zone) { return; }
  // Only the center column scrolls (scrollIntoView could also move the
  // layout container, which clips the columns).
  if (turn) {
    var top = zone.scrollTop + turn.getBoundingClientRect().top -
      zone.getBoundingClientRect().top - 12;
    zone.scrollTo({ top: top, behavior: reducedMotion() ? "instant" : "smooth" });
  } else if (toEnd) {
    zone.scrollTo({ top: zone.scrollHeight, behavior: "instant" });
  }
}

/* Restored response: markdown text (markdown.js, no HTML) and code
   blocks with a copy button. */
function renderResponseSegments(article, segments) {
  segments.forEach(function (segment) {
    if (segment.type !== "code") {
      var text = el("div", null, "md-text");
      text.appendChild(renderMarkdown(parseMarkdown(segment.text || "")));
      article.appendChild(text);
      return;
    }
    var box = el("div", "", "code-block");
    var head = el("div", "", "code-block-head");
    head.appendChild(el("span", segment.name || segment.lang || t("timeline.code")));
    var copy = el("button", t("common.copy"));
    copy.type = "button";
    copy.setAttribute("aria-label", t("timeline.copyLabel", { name: segment.name || t("timeline.code") }));
    copy.addEventListener("click", function () {
      copyWithNotice(copy, segment.code || "");
    });
    head.appendChild(copy);
    box.appendChild(head);
    box.appendChild(el("pre", segment.code || "", "mono"));
    article.appendChild(box);
  });
}

/* ------------------------------------------------------------------ */
/* Provisional bubble of the message while it is being sent           */
/* ------------------------------------------------------------------ */

var pendingBubble = null;

/* Shows the message in the timeline as soon as Send is pressed, with
   "sending..."; when it goes well, openChat replaces it with the real turn. */
function showPending(sent, rebuild) {
  removePending();
  var container = $("timeline");
  Array.prototype.forEach.call(container.querySelectorAll(".empty"), function (node) {
    node.remove();
  });
  var article = el("article", "", "turn turn-message turn-pending turn-new");
  article.setAttribute("aria-busy", "true");
  if (rebuild) { article.appendChild(el("p", t("timeline.contextRebuilt"), "turn-mark")); }
  var bubble = el("div", "", "bubble");
  bubble.appendChild(el("p", sent.message || (rebuild ? t("timeline.noNewMessage") : ""), "turn-text"));
  article.appendChild(bubble);
  var snippets = (sent.fragments || []).length;
  if (snippets) {
    article.appendChild(el("p", t("timeline.snippets", { count: snippets }), "note bubble-note"));
  }
  var statusNode = el("p", t("timeline.sending"), "send-status");
  statusNode.setAttribute("role", "status");
  article.appendChild(statusNode);
  container.appendChild(article);
  pendingBubble = { article: article, status: statusNode };
  scrollTimeline(article, false);
}

/* Marks the bubble with the error and offers to retry (if retry is not
   null) or to edit again (onEdit returns the message and the snippets to
   the box). Returns false if there is no bubble any more (for example,
   the chat changed). */
function failPending(message, retry, onEdit) {
  if (!pendingBubble) { return false; }
  // What arrived live is discarded: the chat did not change.
  removeLive();
  var bubble = pendingBubble;
  bubble.article.classList.add("turn-failed");
  bubble.article.setAttribute("aria-busy", "false");
  bubble.status.className = "error";
  bubble.status.setAttribute("role", "alert");
  bubble.status.textContent = t("timeline.notSent", { reason: message });
  var row = el("div", "", "button-row");
  if (retry) {
    var again = el("button", t("timeline.retry"));
    again.type = "button";
    again.addEventListener("click", function () { removePending(); retry(); });
    row.appendChild(again);
  }
  var edit = el("button", t("timeline.edit"));
  edit.type = "button";
  edit.title = t("timeline.editTitle");
  edit.addEventListener("click", function () {
    removePending();
    if (onEdit) { onEdit(); }
    $("message").focus();
  });
  row.appendChild(edit);
  bubble.article.appendChild(row);
  row.firstChild.focus();
  return true;
}

function removePending() {
  removeLive();
  if (pendingBubble && pendingBubble.article.parentNode) {
    pendingBubble.article.remove();
  }
  pendingBubble = null;
}

/* Restoration warnings of a response, collapsed and discreet. */
function renderWarnings(article, warnings) {
  if (!warnings || !warnings.length) { return; }
  var details = el("details", "", "restore-warnings");
  details.appendChild(el("summary", t("timeline.restoreWarnings", { count: warnings.length })));
  var list = el("ul", "", "list");
  warnings.forEach(function (warning) { list.appendChild(el("li", serverText(warning))); });
  details.appendChild(list);
  article.appendChild(details);
}
