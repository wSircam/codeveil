"use strict";

/* Imagenes como adjunto (Ctrl+V en el cuadro de mensaje o en la pagina, o
   "Imagen..." del menu +). Viven solo en memoria del navegador (estado.imagenes)
   y se muestran como chips con miniatura junto a los snippets.
   OJO: una imagen no se puede ofuscar, asi que por ahora NO viaja al modelo:
   el envio se bloquea mientras haya imagenes (ver hayAlgoQueEnviar). */

var LIMITES_IMAGENES = { max: 10, maxBytes: 8 * 1024 * 1024 };
var AVISO_IMAGENES_SIN_ENVIO = "Las imagenes todavia no viajan al modelo " +
  "(no se pueden ofuscar): quita las imagenes para enviar.";

function iniciarImagenes() {
  $("adj-input-imagenes").addEventListener("change", function () {
    var archivos = Array.prototype.slice.call($("adj-input-imagenes").files);
    $("adj-input-imagenes").value = "";
    agregarImagenes(archivos);
  });
  document.addEventListener("paste", function (evento) {
    var datos = evento.clipboardData;
    if (!datos || $("btn-mas-adjuntar").disabled) { return; }
    if (document.querySelector("dialog[open]")) { return; }
    var imagenes = Array.prototype.slice.call(datos.files || []).filter(esImagen);
    if (!imagenes.length) { return; }
    evento.preventDefault(); // no pega el nombre del archivo como texto
    agregarImagenes(imagenes);
  });
}

function esImagen(archivo) {
  return /^image\//.test(archivo.type || "");
}

function agregarImagenes(archivos) {
  $("error-envio").textContent = "";
  var errores = [];
  archivos.filter(esImagen).forEach(function (archivo) {
    if (estado.imagenes.length >= LIMITES_IMAGENES.max) {
      errores.push("Maximo " + LIMITES_IMAGENES.max + " imagenes.");
    } else if (archivo.size > LIMITES_IMAGENES.maxBytes) {
      errores.push("La imagen supera " + formatearTamano(LIMITES_IMAGENES.maxBytes) + ".");
    } else {
      var ext = (archivo.type.split("/")[1] || "png").replace(/[^a-z0-9]/gi, "");
      estado.imagenes.push({
        nombre: (archivo.name && archivo.name !== "image.png") ? archivo.name :
          "imagen-" + (estado.imagenes.length + 1) + "." + ext,
        bytes: archivo.size,
        url: URL.createObjectURL(archivo)
      });
    }
  });
  renderFragmentos();
  if (errores.length) { $("error-envio").textContent = errores[0]; }
  else if (estado.imagenes.length) { $("error-envio").textContent = AVISO_IMAGENES_SIN_ENVIO; }
}

function quitarImagen(imagen) {
  estado.imagenes = estado.imagenes.filter(function (otra) { return otra !== imagen; });
  URL.revokeObjectURL(imagen.url);
  if (!estado.imagenes.length && $("error-envio").textContent === AVISO_IMAGENES_SIN_ENVIO) {
    $("error-envio").textContent = "";
  }
  renderFragmentos();
  $("btn-mas-adjuntar").focus();
}

/* Se llama desde renderFragmentos (snippets.js). */
function renderImagenes(contenedor) {
  estado.imagenes.forEach(function (imagen) {
    var chip = crear("div", "", "chip-snippet chip-imagen");
    var miniatura = document.createElement("img");
    miniatura.src = imagen.url;
    miniatura.alt = "";
    chip.appendChild(miniatura);
    chip.appendChild(crear("span", imagen.nombre, "chip-nombre"));
    chip.appendChild(crear("span", formatearTamano(imagen.bytes), "chip-detalle"));
    var quitar = crear("button", "X", "chip-quitar");
    quitar.type = "button";
    quitar.setAttribute("aria-label", "Quitar la imagen " + imagen.nombre);
    quitar.addEventListener("click", function () { quitarImagen(imagen); });
    chip.appendChild(quitar);
    contenedor.appendChild(chip);
  });
}
