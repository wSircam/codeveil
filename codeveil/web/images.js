"use strict";

/* Images as attachments (Ctrl+V in the message box or anywhere on the page,
   or "Imagen..." in the + menu). They live only in browser memory
   (estado.images) and show as chips with a thumbnail next to the snippets.
   NOTE: an image cannot be obfuscated, so for now it is NOT sent to the
   model: sending is blocked while there are images (see hayAlgoQueEnviar). */

var IMAGE_LIMITS = { max: 10, maxBytes: 8 * 1024 * 1024 };
var IMAGES_NOT_SENT_NOTICE = "Las imagenes todavia no viajan al modelo " +
  "(no se pueden ofuscar): quita las imagenes para enviar.";

function initImages() {
  $("adj-input-images").addEventListener("change", function () {
    var files = Array.prototype.slice.call($("adj-input-images").files);
    $("adj-input-images").value = "";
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
  $("error-envio").textContent = "";
  var errors = [];
  files.filter(isImage).forEach(function (file) {
    if (estado.images.length >= IMAGE_LIMITS.max) {
      errors.push("Maximo " + IMAGE_LIMITS.max + " imagenes.");
    } else if (file.size > IMAGE_LIMITS.maxBytes) {
      errors.push("La imagen supera " + formatearTamano(IMAGE_LIMITS.maxBytes) + ".");
    } else {
      var ext = (file.type.split("/")[1] || "png").replace(/[^a-z0-9]/gi, "");
      estado.images.push({
        name: (file.name && file.name !== "image.png") ? file.name :
          "imagen-" + (estado.images.length + 1) + "." + ext,
        bytes: file.size,
        url: URL.createObjectURL(file)
      });
    }
  });
  renderFragmentos();
  if (errors.length) { $("error-envio").textContent = errors[0]; }
  else if (estado.images.length) { $("error-envio").textContent = IMAGES_NOT_SENT_NOTICE; }
}

function removeImage(image) {
  estado.images = estado.images.filter(function (other) { return other !== image; });
  URL.revokeObjectURL(image.url);
  if (!estado.images.length && $("error-envio").textContent === IMAGES_NOT_SENT_NOTICE) {
    $("error-envio").textContent = "";
  }
  renderFragmentos();
  $("btn-add-attachment").focus();
}

/* Se llama desde renderFragmentos (snippets.js). */
function renderImages(contenedor) {
  estado.images.forEach(function (image) {
    var chip = crear("div", "", "chip-snippet chip-image");
    var thumbnail = document.createElement("img");
    thumbnail.src = image.url;
    thumbnail.alt = "";
    chip.appendChild(thumbnail);
    chip.appendChild(crear("span", image.name, "chip-nombre"));
    chip.appendChild(crear("span", formatearTamano(image.bytes), "chip-detalle"));
    var remove = crear("button", "X", "chip-quitar");
    remove.type = "button";
    remove.setAttribute("aria-label", "Quitar la imagen " + image.name);
    remove.addEventListener("click", function () { removeImage(image); });
    chip.appendChild(remove);
    contenedor.appendChild(chip);
  });
}
