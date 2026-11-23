"use strict";

/* "Rebuild context" (api chats): its own dialog explaining what is sent
   again; if the server answers with leaks, the dialog opens again with
   the list and the "I understand the risk" checkbox to force it. A
   round-trip failure can never be forced (the server answers 400 and
   the error stays in the bubble). */

async function rebuild() {
  $("send-error").textContent = "";
  if (!state.chat || state.chat.mode !== "api" || missingModels()) { return; }
  openRebuildDialog(null);
}

/* data: /rebuild answer with leaks, or null for the first time. */
function openRebuildDialog(data) {
  var errors = (data && data.report && data.report.errors) || [];
  var list = $("rebuild-errors");
  list.textContent = "";
  errors.forEach(function (message) { list.appendChild(el("li", serverText(message), "error")); });
  $("rebuild-leaks").hidden = !errors.length;
  // "Include a summary": checked when opening; when reopening for leaks
  // it keeps what was chosen.
  if (!data) { $("rebuild-summary-check").checked = true; }
  var box = $("rebuild-risk");
  var confirm = $("btn-rebuild-confirm");
  box.checked = false;
  confirm.disabled = errors.length > 0;
  confirm.textContent = errors.length ? t("rebuild.anyway") : t("rebuild.confirm");
  box.onchange = function () { confirm.disabled = !box.checked; };
  $("dialog-rebuild").showModal();
  (errors.length ? box : $("btn-rebuild-cancel")).focus();
}

function closeRebuildDialog() {
  var dialog = $("dialog-rebuild");
  if (dialog.open) { dialog.close(); }
}

async function confirmRebuild() {
  var force = !$("rebuild-leaks").hidden && $("rebuild-risk").checked;
  var summary = $("rebuild-summary-check").checked;
  closeRebuildDialog();
  state.lastSend = {
    message: $("message").value, fragments: fragmentsPayload(), summary: summary
  };
  // send() paints the bubble before its first await: its status is adjusted.
  var sending = send(force, null, "rebuild");
  if (summary && pendingBubble) {
    pendingBubble.status.textContent = t("rebuild.summarizing");
  }
  await sending;
}

/* Summary used in a "Rebuild context" with a summary (timeline):
   collapsed, restored (real names) and with the safe markdown of the
   responses (renderResponseSegments, markdown.js). null if the turn has none. */
function summaryDetails(turn) {
  if (!turn.context_summary) { return null; }
  var details = el("details", "", "context-summary");
  var tokens = turn.tokens_summary;
  details.appendChild(el("summary", tokens ?
    t("rebuild.summaryUsedTokens", { tokens: tokensText(tokens) }) : t("rebuild.summaryUsed")));
  var body = el("div", "", "context-summary-body");
  renderResponseSegments(body, turn.context_summary_segments ||
    [{ type: "text", text: turn.context_summary }]);
  details.appendChild(body);
  return details;
}

function initRebuild() {
  $("btn-rebuild-confirm").addEventListener("click", function () {
    confirmRebuild().catch(function (error) { $("send-error").textContent = error.message; });
  });
  $("btn-rebuild-cancel").addEventListener("click", closeRebuildDialog);
  $("btn-rebuild-close").addEventListener("click", closeRebuildDialog);
}
