"use strict";

/* Nucleo: estado global y utilidades compartidas (06, seccion 3). */

var estado = {
  config: null,
  chats: [],
  chat: null,
  // Vista del menu lateral: "lista" (chats) o "contexto" (del chat abierto).
  vistaMenu: "lista",
  fragmentos: [],
  imagenes: [], // pegadas o adjuntadas; solo en memoria (ver imagenes.js)
  ultimoEnvio: null,
  // Revision sin guardar por id de chat (Revisar o envio fallido); la
  // guardada del ultimo envio llega en chat.ultima_revision.
  revisiones: {}
};

function $(id) { return document.getElementById(id); }

function crear(tag, texto, clase) {
  var nodo = document.createElement(tag);
  if (texto !== undefined && texto !== null) { nodo.textContent = texto; }
  if (clase) { nodo.className = clase; }
  return nodo;
}

/* Tokens para mostrar: separador de miles con punto ("12.480"); no depende
   del idioma del navegador. */
function formatearMiles(n) {
  return String(Math.max(0, Math.floor(Number(n) || 0))).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

/* "entrada 12.480 \u00b7 salida 1.203" o "" si no hay dato. */
function textoTokens(tokens) {
  if (!tokens) { return ""; }
  return "entrada " + formatearMiles(tokens.entrada) + " \u00b7 salida " + formatearMiles(tokens.salida);
}

/* Cifra compacta para el icono: 950, 5.4k, 40k, 1.2M. */
function compactarTokens(n) {
  n = Math.max(0, Math.floor(Number(n) || 0));
  if (n < 1000) { return String(n); }
  if (n < 1000000) {
    var miles = n < 10000 ? Math.round(n / 100) / 10 : Math.round(n / 1000);
    return miles >= 1000 ? "1M" : miles + "k";
  }
  return (Math.round(n / 100000) / 10) + "M";
}

/* Texto del icono de tokens: "entrada / salida" compactas, o "" sin dato. */
function resumenTokens(total) {
  if (!total) { return ""; }
  return compactarTokens(total.entrada) + " / " + compactarTokens(total.salida);
}

/* Filas del desglose: una por respuesta del chat, numeradas como en la
   linea de tiempo; `tokens` es null si esa respuesta no informo el uso. */
function desgloseTokens(chat) {
  var filas = [];
  ((chat && chat.turns) || []).forEach(function (turno) {
    if (turno.role !== "respuesta") { return; }
    filas.push({ numero: filas.length + 1, tokens: turno.tokens || null });
  });
  return filas;
}

function token() {
  var meta = document.querySelector('meta[name="token"]');
  return meta ? meta.content : "";
}

async function api(metodo, ruta, cuerpo) {
  var opciones = { method: metodo, headers: { "X-Token": token() } };
  if (cuerpo !== undefined) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(cuerpo);
  }
  var respuesta = await fetch(ruta, opciones);
  var texto = await respuesta.text();
  var datos = {};
  if (texto) { try { datos = JSON.parse(texto); } catch (e) { datos = {}; } }
  if (!respuesta.ok) {
    throw new Error(datos.error || "error " + respuesta.status);
  }
  return datos;
}

/* Devuelve true si el texto llego al portapapeles. */
async function copiarTexto(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    return true;
  } catch (e) {
    var area = document.createElement("textarea");
    area.value = texto;
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
    document.body.removeChild(area);
    return ok;
  }
}

/* Copia y lo confirma en el propio boton ("Copiado" por un momento). */
async function copiarConAviso(boton, texto) {
  var ok = await copiarTexto(texto);
  if (!boton.dataset.textoOriginal) { boton.dataset.textoOriginal = boton.textContent; }
  clearTimeout(boton.temporizadorCopia);
  boton.textContent = ok ? "Copiado" : "No se pudo copiar";
  boton.classList.toggle("copiado", ok);
  boton.temporizadorCopia = setTimeout(function () {
    boton.textContent = boton.dataset.textoOriginal;
    boton.classList.remove("copiado");
  }, 1500);
}

/* true si el sistema pide reducir el movimiento (sin animaciones). */
function movimientoReducido() {
  return !window.matchMedia ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
