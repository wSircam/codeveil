"use strict";

/* Preview, send, conflicts and collect. */

function fragmentsPayload() {
  return state.fragments.map(function (frag) {
    return {
      filename: frag.filename,
      label: frag.label,
      code: frag.code,
      mode: frag.mode
    };
  });
}

/* Without a message or snippets there is nothing to review or send: a
   notice is shown instead of doing nothing (and before creating an empty
   chat). */
function hasSomethingToSend() {
  if (state.images.length) {
    $("send-error").textContent = imagesNotSentNotice();
    return false;
  }
  if ($("message").value.trim() || state.fragments.length) { return true; }
  $("send-error").textContent = t("send.nothing");
  $("message").focus();
  return false;
}

async function review() {
  $("send-error").textContent = "";
  if (!hasSomethingToSend() || !(await ensureChat())) { return; }
  var chosen = chosenModel();
  var body = {
    message: $("message").value,
    fragments: fragmentsPayload(),
    provider: chosen.provider,
    model: chosen.model
  };
  Object.assign(body, draftData(state.chat));
  var data;
  try {
    data = await api("POST", "/api/chats/" + state.chat.id + "/preview", body);
  } catch (error) {
    $("send-error").textContent = error.message;
    return;
  }
  state.preview = data;
  state.lastSend = { message: $("message").value, fragments: fragmentsPayload() };
  state.reviews[state.chat.id] = data.report;
  renderReview(chatReview(state.chat), "review");
  document.body.classList.remove("panel-hidden");
  $("preview-panel").hidden = false;
  // The preview is the first thing in the panel: scrolling it up is enough.
  $("right-panel").scrollTo({ top: 0 });
  $("preview-note").textContent = t("preview.note");
  state.previewText = data.markdown || "";
  renderPreviewSegments(data);
  renderReview(data.report, "preview-review");
  preloadTerms();
  searchTerms();
  var hasErrors = (data.report.errors || []).length > 0;
  $("risk-row").hidden = !hasErrors;
  $("risk-checkbox").checked = false;
  var sendButton = $("btn-send");
  sendButton.disabled = data.blocking || (hasErrors && !$("risk-checkbox").checked);
  $("risk-checkbox").onchange = function () {
    sendButton.disabled = data.blocking || (hasErrors && !$("risk-checkbox").checked);
  };
  if (data.blocking) {
    $("preview-error").textContent = t("preview.blocking", { error: errorMessage(data.error) });
  } else {
    $("preview-error").textContent = errorMessage(data.error);
  }
  if ((data.conflicts || []).length) {
    $("preview-error").textContent = t("preview.conflicts");
  }
}

/* Segments of the final text: header (system, always the same), previous
   messages and new message (the last one). Without a message list (folder
   mode) everything is the new message. Pure: [{key, title, text, open}]. */
function previewSegments(data) {
  var messages = data.messages || [];
  if (!messages.length) {
    return [{ key: "new", title: t("preview.segmentNew"), text: data.markdown || "", open: true }];
  }
  var previous = messages.slice(0, -1).map(function (m) {
    return "=== " + m.role + " ===\n" + m.content;
  }).join("\n\n");
  var last = messages[messages.length - 1];
  var segments = [{ key: "header", title: t("preview.segmentHeader"), text: data.system || "", open: false }];
  if (previous) {
    segments.push({ key: "previous", title: t("preview.segmentPrevious"), text: previous, open: false });
  }
  segments.push({ key: "new", title: t("preview.segmentNew"), text: last.content || "", open: true });
  return segments;
}

function renderPreviewSegments(data) {
  var container = $("preview-segments");
  container.textContent = "";
  previewSegments(data).forEach(function (seg) {
    var details = el("details", "", "preview-segment");
    details.open = seg.open;
    var summary = el("summary", "", "preview-summary");
    summary.appendChild(el("span", "<" + seg.title + ">", "mono"));
    summary.appendChild(el("span", t("preview.chars", { chars: formatThousands(seg.text.length) }), "note preview-count"));
    details.appendChild(summary);
    details.appendChild(el("pre", seg.text, "mono block-text"));
    container.appendChild(details);
  });
}

function preloadTerms() {
  var chat = state.chat;
  var terms = [];
  (chat.terms || [])
    .concat(state.config.terms_txt || [])
    .concat(state.config.user_txt || [])
    .forEach(function (term) {
      if (term && terms.indexOf(term) === -1) { terms.push(term); }
    });
  $("preview-terms").value = terms.join("\n");
}

function searchTerms() {
  var list = $("preview-matches");
  list.textContent = "";
  var text = state.previewText || "";
  if (!text) { return; }
  var lower = text.toLowerCase();
  $("preview-terms").value.split("\n").forEach(function (term) {
    term = term.trim();
    if (term.length < 3) { return; }
    var wanted = term.toLowerCase();
    var from = 0;
    var count = 0;
    while (count < 20) {
      var position = lower.indexOf(wanted, from);
      if (position < 0) { break; }
      count += 1;
      list.appendChild(el("li", t("preview.match", {
        term: term, context: matchContext(text, position, wanted.length)
      }), "match"));
      from = position + wanted.length;
    }
  });
  if (!list.childNodes.length) {
    list.appendChild(el("li", t("preview.noMatches"), "note"));
  }
}

function matchContext(text, position, length) {
  var start = Math.max(0, position - 20);
  var end = Math.min(text.length, position + length + 20);
  var piece = start > 0 ? "..." : "";
  piece += text.slice(start, position);
  piece += "[" + text.slice(position, position + length) + "]";
  piece += text.slice(position + length, end);
  if (end < text.length) { piece += "..."; }
  return piece;
}

async function sendDirect() {
  $("send-error").textContent = "";
  if (!hasSomethingToSend() || !(await ensureChat())) { return; }
  state.lastSend = {
    message: $("message").value,
    fragments: fragmentsPayload()
  };
  await send(false, null);
}

/* Buttons disabled while waiting ("sending..." goes in the provisional
   bubble of the message, timeline.js). */
function markSending(active) {
  state.sending = active;
  $("btn-send").disabled = active;
  if (active) {
    $("btn-review").disabled = true;
    $("btn-send-direct").disabled = true;
    $("btn-rebuild").disabled = true;
    syncSendMenu();
  } else {
    updateButtons();
  }
}

/* In an api chat without configured providers nothing can be sent. */
function missingModels() {
  if (state.chat && state.chat.mode === "api" && !hasModels()) {
    hidePreview();
    $("send-error").textContent = t("send.noModels");
    return true;
  }
  return false;
}

/* Sends (or rebuilds) with state.lastSend. The message appears in the
   timeline right away; if it fails, the bubble offers to retry. */
async function send(force, resolutions, action) {
  if (!state.lastSend || state.sending || missingModels()) { return; }
  action = action || "send";
  var sentChat = state.chat;
  var chatId = sentChat.id;
  var chosen = chosenModel();
  var body = {
    message: state.lastSend.message,
    fragments: state.lastSend.fragments,
    force: !!force,
    resolutions: resolutions || null,
    provider: chosen.provider,
    model: chosen.model
  };
  Object.assign(body, draftData(sentChat));
  if (action === "rebuild") { body.summary = !!state.lastSend.summary; }
  var data;
  // Model with live reasoning: streaming (live.js) when possible.
  var live = isLiveModel(chosen) && supportsLive();
  var path = "/api/chats/" + chatId + "/" + action;
  $("send-error").textContent = "";
  hidePreview();
  showPending(state.lastSend, action === "rebuild");
  if (live) { showLive(chosen.model); }
  clearComposeBox();
  markSending(true);
  try {
    data = live ? await apiLive(path, body, liveEvent) : await api("POST", path, body);
  } catch (error) {
    reportFailure(error.message, force, resolutions, action);
    return;
  } finally {
    markSending(false);
  }
  if (data.ok) {
    // Already sent: the server keeps the review in the turn.
    delete state.reviews[chatId];
    state.lastSend = null;
    $("conflicts-panel").hidden = true;
    renderFragments();
    await openAfterSend(sentChat, data);
    return;
  }
  state.reviews[chatId] = data.report;
  renderPanel();
  if ((data.conflicts || []).length) {
    removePending();
    restoreSend();
    showConflicts(data.conflicts);
  } else if (action === "rebuild" && (data.report.errors || []).length) {
    removePending();
    restoreSend();
    openRebuildDialog(data);
  } else if ((data.report.errors || []).length && !force) {
    // Retrying would give the same: only Edit is offered.
    var leaks = t("send.leaks", { error: errorMessage(data.error) || t("send.leaksDetected") });
    if (!failPending(leaks, null, restoreSend)) {
      restoreSend();
      $("send-error").textContent = leaks;
    }
  } else {
    reportFailure(errorMessage(data.error) || t("send.notSent"), force, resolutions, action);
  }
}

/* After a send that went out: reopens the chat (if it is still open)
   and, if it was the draft, opens the freshly created chat and follows
   its automatic title. */
async function openAfterSend(sentChat, data) {
  var id = sentChat.draft ? data.chat_id : sentChat.id;
  var open = state.chat === sentChat || (state.chat && state.chat.id === id);
  if (sentChat.draft && id) { followTitle(id); }
  if (open && id) {
    await refreshList();
    await openChat(id);
    // The freshly created draft now shows its context in the menu
    // (without moving the focus, which stays in the compose zone).
    if (sentChat.draft) { showMenuView("context"); }
    if (sentChat.draft && !state.chat.title_auto) { premiereTitle(id, state.chat.title); }
  } else {
    await refreshList();
  }
}

/* Send error in the bubble (or below if the bubble is gone). */
function reportFailure(message, force, resolutions, action) {
  var retry = function () { send(force, resolutions, action); };
  if (!failPending(message, retry, restoreSend)) {
    restoreSend();
    $("send-error").textContent = message;
  }
}

/* Text left in the box when a send that did not go out comes back: the
   sent one, and below what was written meanwhile (pure). */
function restoredText(current, sent) {
  if (!current || !current.trim()) { return sent || ""; }
  if (!sent || current === sent) { return current; }
  return sent + "\n\n" + current;
}

/* When sending, the message is already in the timeline: the box and the
   snippets are free. A copy is kept in lastSend to restore. */
function clearComposeBox() {
  var sent = state.lastSend;
  if (!sent) { return; }
  if (state.fragments.length) { sent.snippetsBackup = state.fragments; }
  if ($("message").value === sent.message) { $("message").value = ""; }
  state.fragments = [];
  renderFragments();
}

/* Returns the message and the snippets of a send that did not go out
   (error, leaks, conflicts) to the box: nothing is lost. */
function restoreSend() {
  var sent = state.lastSend;
  if (!sent) { return; }
  $("message").value = restoredText($("message").value, sent.message);
  if (sent.snippetsBackup && sent.snippetsBackup.length) {
    state.fragments = sent.snippetsBackup.concat(state.fragments);
    sent.snippetsBackup = null;
    renderFragments();
  }
}

function hidePreview() {
  $("preview-panel").hidden = true;
}

function showConflicts(conflicts) {
  var panel = $("conflicts-panel");
  panel.hidden = false;
  panel.textContent = "";
  panel.appendChild(el("h3", t("conflicts.title")));
  panel.appendChild(el("p", t("conflicts.intro")));
  var decisions = {};
  conflicts.forEach(function (conflict) {
    var row = el("div", "", "conflict-row");
    var name = conflict.filename_real + (conflict.label ? " [" + conflict.label + "]" : "");
    row.appendChild(el("p", name));
    var selector = document.createElement("select");
    var mine = document.createElement("option");
    mine.value = "human";
    mine.textContent = t("conflicts.mine");
    var ai = document.createElement("option");
    ai.value = "ai";
    ai.textContent = t("conflicts.ai");
    selector.appendChild(mine);
    selector.appendChild(ai);
    selector.value = "human";
    decisions[conflict.block_id] = selector;
    row.appendChild(selector);
    panel.appendChild(row);
  });
  var apply = el("button", t("conflicts.apply"));
  apply.type = "button";
  apply.className = "primary";
  apply.addEventListener("click", async function () {
    var resolutions = {};
    Object.keys(decisions).forEach(function (id) {
      resolutions[id] = decisions[id].value;
    });
    await send(false, resolutions);
  });
  panel.appendChild(apply);
}
