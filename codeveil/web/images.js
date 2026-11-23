"use strict";

/* Images as attachments (Ctrl+V in the message box or anywhere on the page,
   or "Image..." in the + menu). They live only in browser memory
   (state.images) and show as chips with a thumbnail next to the snippets.
   NOTE: an image cannot be obfuscated, so for now it is NOT sent to the
   model: sending is blocked while there are images (see hasSomethingToSend). */

var IMAGE_LIMITS = { max: 10, maxBytes: 8 * 1024 * 1024 };

function imagesNotSentNotice() {
  return t("images.notSent");
}

function initImages() {
  $("att-input-images").addEventListener("change", function () {
    var files = Array.prototype.slice.call($("att-input-images").files);
    $("att-input-images").value = "";
    addImages(files);
  });
  document.addEventListener("paste", function (event) {
    var data = event.clipboardData;
    if (!data || $("btn-add-attachment").disabled) { return; }
    if (document.querySelector("dialog[open]")) { return; }
    var images = Array.prototype.slice.call(data.files || []).filter(isImage);
    if (!images.length) { return; }
    event.preventDefault(); // do not paste the file name as text
    addImages(images);
  });
}

function isImage(file) {
  return /^image\//.test(file.type || "");
}

function addImages(files) {
  $("send-error").textContent = "";
  var errors = [];
  files.filter(isImage).forEach(function (file) {
    if (state.images.length >= IMAGE_LIMITS.max) {
      errors.push(t("images.max", { max: IMAGE_LIMITS.max }));
    } else if (file.size > IMAGE_LIMITS.maxBytes) {
      errors.push(t("images.tooLarge", { size: formatSize(IMAGE_LIMITS.maxBytes) }));
    } else {
      var ext = (file.type.split("/")[1] || "png").replace(/[^a-z0-9]/gi, "");
      state.images.push({
        name: (file.name && file.name !== "image.png") ? file.name :
          "image-" + (state.images.length + 1) + "." + ext,
        bytes: file.size,
        url: URL.createObjectURL(file)
      });
    }
  });
  renderFragments();
  if (errors.length) { $("send-error").textContent = errors[0]; }
  else if (state.images.length) { $("send-error").textContent = imagesNotSentNotice(); }
}

function removeImage(image) {
  state.images = state.images.filter(function (other) { return other !== image; });
  URL.revokeObjectURL(image.url);
  if (!state.images.length && $("send-error").textContent === imagesNotSentNotice()) {
    $("send-error").textContent = "";
  }
  renderFragments();
  $("btn-add-attachment").focus();
}

/* Called from renderFragments (snippets.js). */
function renderImages(container) {
  state.images.forEach(function (image) {
    var chip = el("div", "", "chip-snippet chip-image");
    var thumbnail = document.createElement("img");
    thumbnail.src = image.url;
    thumbnail.alt = "";
    chip.appendChild(thumbnail);
    chip.appendChild(el("span", image.name, "chip-name"));
    chip.appendChild(el("span", formatSize(image.bytes), "chip-detail"));
    var remove = el("button", "X", "chip-remove");
    remove.type = "button";
    remove.setAttribute("aria-label", t("images.removeLabel", { name: image.name }));
    remove.addEventListener("click", function () { removeImage(image); });
    chip.appendChild(remove);
    container.appendChild(chip);
  });
}
