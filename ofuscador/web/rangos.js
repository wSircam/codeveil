"use strict";

/* Rangos de lineas y utilidades de archivos adjuntos (etapa 10).
   Un snippet adjuntado desde un archivo conserva su texto completo solo
   en memoria del navegador (frag.completo); lo que viaja al servidor es
   frag.code, que es el segmento elegido (frag.desde / frag.hasta,
   contados desde 1 e inclusivos). Las funciones puras no tocan el DOM. */

var LIMITES_ADJUNTOS = {
  maxArchivos: 30,             // tope de snippets en el envio
  maxBytesTotal: 1024 * 1024,  // tope de texto total en el envio
  avisoLineas: 2000,           // mas lineas: se desmarca por defecto
  avisoBytes: 200 * 1024,      // mas bytes: se desmarca por defecto
  maxCandidatos: 300           // archivos soportados que se leen de una vez
};

// Nombres de carpeta que se ignoran (en minusculas).
var CARPETAS_IGNORADAS = [
  "build", ".git", ".gradle", ".idea", "node_modules", "pods", "deriveddata"
];

function normalizarSaltos(texto) {
  return texto.replace(/\r\n?/g, "\n");
}

function contarLineas(texto) {
  if (!texto) { return 0; }
  var n = texto.split("\n").length;
  return texto.charAt(texto.length - 1) === "\n" ? n - 1 : n;
}

function formatearTamano(bytes) {
  if (bytes < 1024) { return bytes + " B"; }
  if (bytes < 1024 * 1024) { return (bytes / 1024).toFixed(1) + " KB"; }
  return (bytes / (1024 * 1024)).toFixed(2) + " MB";
}

// Nombre base: sin carpetas (los nombres de carpeta tambien pueden ser
// sensibles y nunca se envian).
function nombreBase(ruta) {
  var partes = String(ruta).split(/[\\\/]/);
  return partes[partes.length - 1];
}

function extensionDe(nombre) {
  var i = String(nombre).lastIndexOf(".");
  return i > 0 ? nombre.slice(i).toLowerCase() : "";
}

function esExtensionSoportada(nombre) {
  return extensionesSoportadas().indexOf(extensionDe(nombre)) !== -1;
}

// ruta relativa tipo "carpeta/sub/Archivo.kt" (webkitRelativePath). La
// carpeta raiz elegida por el humano no se ignora aunque se llame "build".
function enCarpetaIgnorada(rutaRelativa) {
  var partes = String(rutaRelativa || "").split("/");
  partes.pop();
  partes.shift();
  return partes.some(function (parte) {
    return CARPETAS_IGNORADAS.indexOf(parte.toLowerCase()) !== -1;
  });
}

function segmentoDeLineas(completo, desde, hasta) {
  if (desde === null || desde === undefined) { return completo; }
  var lineas = completo.split("\n");
  if (completo.charAt(completo.length - 1) === "\n") { lineas.pop(); }
  return lineas.slice(desde - 1, hasta).join("\n");
}

/* Lee "desde" y "hasta" (textos). Vacio = sin limite por ese lado.
   Devuelve {desde, hasta, error}; desde y hasta son null si el rango
   cubre el archivo entero. */
function parsearRango(textoDesde, textoHasta, total) {
  var d = String(textoDesde).trim();
  var h = String(textoHasta).trim();
  if ((d && !/^\d+$/.test(d)) || (h && !/^\d+$/.test(h))) {
    return { error: "Las lineas deben ser numeros enteros desde 1." };
  }
  var desde = d ? parseInt(d, 10) : 1;
  var hasta = h ? parseInt(h, 10) : total;
  if (desde < 1 || hasta > total || desde > hasta) {
    return { error: "El rango debe estar entre 1 y " + total +
      ", con desde menor o igual a hasta." };
  }
  if (desde === 1 && hasta === total) { return { desde: null, hasta: null }; }
  return { desde: desde, hasta: hasta };
}

function esAdjunto(frag) {
  return typeof frag.completo === "string";
}

// Texto del rango para el chip, por ejemplo "120-160" (o "" si es completo).
function rangoTexto(frag) {
  if (!esAdjunto(frag) || frag.desde === null || frag.desde === undefined) {
    return "";
  }
  return frag.desde + "-" + frag.hasta;
}

function detalleChip(frag) {
  var lineas = contarLineas(frag.code || "");
  var rango = rangoTexto(frag);
  return rango ? rango + " (" + lineas + " lineas)" : lineas + " lineas";
}

/* ---- Campos de rango del dialogo de snippet ---- */

// Se llama al abrir el dialogo: muestra el rango solo para adjuntos.
function prepararRangoDialogo(frag) {
  var adjunto = !!frag && esAdjunto(frag);
  $("frag-rango").hidden = !adjunto;
  $("frag-codigo").readOnly = adjunto;
  if (!adjunto) { return; }
  var total = contarLineas(frag.completo);
  $("frag-desde").value = frag.desde === null ? "" : String(frag.desde);
  $("frag-hasta").value = frag.hasta === null ? "" : String(frag.hasta);
  $("frag-desde").max = String(total);
  $("frag-hasta").max = String(total);
  $("frag-rango-nota").textContent = "El archivo tiene " + total +
    " lineas. Deja vacio para enviarlo completo; solo viaja el rango elegido. " +
    "El codigo de abajo es el segmento que se enviara (solo lectura).";
}

// Valida los campos de rango del dialogo; devuelve {desde, hasta, error}.
function leerRangoDialogo(frag) {
  return parsearRango($("frag-desde").value, $("frag-hasta").value,
    contarLineas(frag.completo));
}

// Refresca el segmento mostrado cuando cambian "desde" u "hasta".
function actualizarSegmentoDialogo() {
  if (!fragEditando || !esAdjunto(fragEditando)) { return; }
  var rango = leerRangoDialogo(fragEditando);
  $("error-frag").textContent = rango.error || "";
  if (!rango.error) {
    $("frag-codigo").value =
      segmentoDeLineas(fragEditando.completo, rango.desde, rango.hasta);
  }
}

function aplicarRango(frag, rango) {
  frag.desde = rango.desde;
  frag.hasta = rango.hasta;
  frag.code = segmentoDeLineas(frag.completo, rango.desde, rango.hasta);
}
