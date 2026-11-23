"use strict";

/* Fragmentos del chat (06, seccion 4): dialogo con las versiones de un
   fragmento que se mandaron. Cada version se ve con los nombres REALES
   (el servidor la restaura con el mapa del chat); "Como se envio" muestra
   el texto ofuscado que viajo y "Diferencias" el diff de lineas contra la
   version anterior guardada (lo arma el servidor con difflib). Los datos
   se piden al abrir: GET /api/chats/<id>/bloques/<block_id>. */

var visorBloque = { datos: null, indice: 0, vista: "codigo" };

/* "v2 - mensaje 3" (o solo "v2" si la version no tiene mensaje). */
function etiquetaVersion(version) {
  var texto = "v" + version.n;
  if (version.mensaje) { texto += " - mensaje " + version.mensaje; }
  return texto;
}

/* Lineas a mostrar en la vista elegida: [{clase, texto}]. En "cambios" el
   prefijo (+, -) acompana al color para no depender solo de el. */
function lineasVista(version, vista) {
  if (!version) { return []; }
  if (vista === "enviado") {
    return [{ clase: "", texto: version.enviado || "" }];
  }
  if (vista === "cambios" && version.cambios) {
    return version.cambios.map(function (cambio) {
      if (cambio.tipo === "mas") { return { clase: "diff-mas", texto: "+ " + cambio.text }; }
      if (cambio.tipo === "menos") { return { clase: "diff-menos", texto: "- " + cambio.text }; }
      if (cambio.tipo === "salto") { return { clase: "diff-salto", texto: "  ... " + cambio.text }; }
      return { clase: "", texto: "  " + cambio.text };
    });
  }
  return [{ clase: "", texto: version.code || "" }];
}

/* Texto de la vista actual (para "Copiar"). */
function textoVista(version, vista) {
  return lineasVista(version, vista).map(function (linea) { return linea.texto; }).join("\n");
}

async function abrirBloque(chatId, bloque) {
  var dialogo = $("dialog-bloque");
  $("bloque-titulo").textContent = bloque.filename_real +
    (bloque.label ? " [" + bloque.label + "]" : "");
  $("error-bloque").textContent = "";
  $("bloque-versiones").textContent = "";
  $("bloque-codigo").textContent = "Cargando...";
  visorBloque = { datos: null, indice: 0, vista: "codigo" };
  if (!dialogo.open) { dialogo.showModal(); }
  try {
    var datos = await api("GET", "/api/chats/" + chatId + "/bloques/" +
      encodeURIComponent(bloque.block_id));
    visorBloque.datos = datos;
    visorBloque.indice = Math.max(0, (datos.versiones || []).length - 1);
    renderBloque();
  } catch (error) {
    $("bloque-codigo").textContent = "";
    $("error-bloque").textContent = error.message;
  }
}

function renderBloque() {
  var versiones = (visorBloque.datos && visorBloque.datos.versiones) || [];
  var actual = versiones[visorBloque.indice] || null;
  var contenedor = $("bloque-versiones");
  contenedor.textContent = "";
  versiones.forEach(function (version, indice) {
    var boton = crear("button", etiquetaVersion(version), "boton-version");
    boton.type = "button";
    boton.setAttribute("aria-pressed", String(indice === visorBloque.indice));
    boton.addEventListener("click", function () {
      visorBloque.indice = indice;
      renderBloque();
    });
    contenedor.appendChild(boton);
  });
  // "Diferencias" solo si hay una version anterior guardada.
  var hayCambios = !!(actual && actual.cambios);
  var radioCambios = document.querySelector('input[name="bloque-vista"][value="cambios"]');
  radioCambios.disabled = !hayCambios;
  if (!hayCambios && visorBloque.vista === "cambios") { visorBloque.vista = "codigo"; }
  document.querySelectorAll('input[name="bloque-vista"]').forEach(function (radio) {
    radio.checked = radio.value === visorBloque.vista;
  });
  var nota = "";
  if (!actual) {
    nota = "(sin versiones guardadas)";
  } else if (visorBloque.vista === "enviado") {
    nota = "Texto ofuscado tal como viajo a la IA.";
  } else if (visorBloque.vista === "cambios") {
    nota = "Cambios contra la version anterior (+ agregada, - quitada).";
  } else if (!hayCambios && versiones.length > 1) {
    nota = "Primera version guardada (se conservan las ultimas 5).";
  }
  $("bloque-nota").textContent = nota;
  var pre = $("bloque-codigo");
  pre.textContent = "";
  lineasVista(actual, visorBloque.vista).forEach(function (linea, indice) {
    if (indice > 0) { pre.appendChild(document.createTextNode("\n")); }
    if (linea.clase) {
      pre.appendChild(crear("span", linea.texto, linea.clase));
    } else {
      pre.appendChild(document.createTextNode(linea.texto));
    }
  });
}

function cerrarBloque() {
  var dialogo = $("dialog-bloque");
  if (dialogo.open) { dialogo.close(); }
}

function iniciarBloques() {
  $("btn-bloque-cerrar").addEventListener("click", cerrarBloque);
  $("btn-bloque-cerrar-pie").addEventListener("click", cerrarBloque);
  $("btn-bloque-copiar").addEventListener("click", function () {
    var versiones = (visorBloque.datos && visorBloque.datos.versiones) || [];
    copiarConAviso($("btn-bloque-copiar"),
      textoVista(versiones[visorBloque.indice], visorBloque.vista));
  });
  document.querySelectorAll('input[name="bloque-vista"]').forEach(function (radio) {
    radio.addEventListener("change", function () {
      if (radio.checked) {
        visorBloque.vista = radio.value;
        renderBloque();
      }
    });
  });
}
