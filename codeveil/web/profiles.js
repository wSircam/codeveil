"use strict";

/* Chat profiles (Android: Kotlin + XML; iOS: Swift). The profile is
   chosen in the draft chat (header selector), becomes fixed when the
   chat is created on the first send and never changes. It decides which
   extensions the snippet dialog, the "Attach files/folder" filter and the
   snippet validation accept: those of the open chat profile or, with no
   open chat, those of the default profile. The data comes from
   /api/config (profiles, default_profile). */

function configProfiles() {
  return (state.config && state.config.profiles) || [];
}

function profileById(id) {
  var found = null;
  configProfiles().forEach(function (profile) {
    if (profile.id === id) { found = profile; }
  });
  return found;
}

/* Profile of the open chat, or the default one without an open chat. */
function activeProfile() {
  var fallback = state.config && state.config.default_profile;
  var id = (state.chat && state.chat.profile) || fallback;
  return profileById(id) || profileById(fallback) || configProfiles()[0] || null;
}

/* How many times each extension is used in the open chat: non-deleted
   blocks and pending snippets. With no open chat, only pending ones. */
function usageByExtension() {
  var usage = {};
  function count(name) {
    var ext = extensionOf(name);
    if (ext) { usage[ext] = (usage[ext] || 0) + 1; }
  }
  ((state.chat && state.chat.blocks) || []).forEach(function (block) {
    if (!block.deleted) { count(block.filename_real); }
  });
  (state.fragments || []).forEach(function (frag) { count(frag.filename); });
  return usage;
}

/* Sorts extensions from most to least used; ties keep the profile order
   (stable sort). Does not modify the given list. */
function sortByUsage(extensions, usage) {
  var indexed = extensions.map(function (ext, i) { return { ext: ext, i: i }; });
  indexed.sort(function (a, b) {
    return ((usage[b.ext] || 0) - (usage[a.ext] || 0)) || (a.i - b.i);
  });
  return indexed.map(function (x) { return x.ext; });
}

/* Extensions accepted by the active profile (with dot, lowercase), most
   used in the chat first. */
function supportedExtensions() {
  var profile = activeProfile();
  var list = profile ? (profile.extensions || []).slice() : [];
  if (!list.length) { list = [".kt", ".kts"]; }
  return sortByUsage(list, usageByExtension());
}

/* Visible profile name and a short version for the chat list. */
function profileName(id) {
  var profile = profileById(id);
  return profile ? profile.name : (id || "");
}

function profileShortName(id) {
  var name = profileName(id);
  var cut = name.indexOf(" (");
  return cut > 0 ? name.slice(0, cut) : name;
}

/* Discreet profile badge (chat list and header). */
function profileBadge(id, short) {
  var badge = el("span", short ? profileShortName(id) : profileName(id), "badge");
  badge.title = t("profile.badgeTitle", { name: profileName(id) });
  return badge;
}

/* Options of the draft chat profile selector (header). */
function fillProfileSelector() {
  var selector = $("draft-profile");
  selector.textContent = "";
  configProfiles().forEach(function (profile) {
    var option = el("option", profile.name);
    option.value = profile.id;
    selector.appendChild(option);
  });
  var fallback = state.config && state.config.default_profile;
  if (fallback && profileById(fallback)) { selector.value = fallback; }
}

/* When a chat opens: the pending snippets its profile does not accept
   are removed from the compose zone, with a notice (they cannot be sent). */
function fitFragmentsToProfile() {
  var allowed = supportedExtensions();
  var removed = [];
  state.fragments = state.fragments.filter(function (frag) {
    var ok = allowed.indexOf(extensionOf(frag.filename)) >= 0;
    if (!ok) { removed.push(frag.filename); }
    return ok;
  });
  $("profile-notice").textContent = removed.length ?
    t("profile.snippetsRemoved", {
      profile: profileName(state.chat && state.chat.profile),
      names: removed.join(", ")
    }) : "";
}
