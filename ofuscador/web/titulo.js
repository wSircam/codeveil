"use strict";

/* Titulo automatico (06, seccion 4; 10, seccion 2). Tras el primer envio
   de un chat nuevo el servidor pide el titulo en paralelo; la pagina lo
   sigue con un sondeo ligero (GET /api/chats/<id>/titulo) mientras
   title_auto siga en true y lo muestra con un efecto de maquina de
   escribir en el encabezado, en el item de la lista y en el titulo
   del contexto del chat en el menu lateral. Con
   prefers-reduced-motion el cambio es directo. Si no llega (falla o se
   agota el sondeo), el chat se queda "Nuevo chat" sin aviso. */

var INTERVALO_TITULO = 1500;
var INTENTOS_TITULO = 60;
var PASO_ESCRITURA = 35;
var sondeosTitulo = {};

/* Sigue el titulo de un chat (una sola vez por chat a la vez). */
function seguirTitulo(id) {
  if (!id || sondeosTitulo[id]) { return; }
  sondeosTitulo[id] = true;
  var intentos = 0;
  var paso = function () {
    intentos += 1;
    api("GET", "/api/chats/" + id + "/titulo").then(function (datos) {
      if (datos.title_auto && intentos < INTENTOS_TITULO) {
        setTimeout(paso, INTERVALO_TITULO);
        return;
      }
      delete sondeosTitulo[id];
      if (!datos.title_auto) { mostrarTitulo(id, datos.title || ""); }
    }).catch(function () { delete sondeosTitulo[id]; });
  };
  setTimeout(paso, INTERVALO_TITULO);
}

/* Aplica el titulo recibido al chat abierto, a la lista y al menu. */
function mostrarTitulo(id, titulo) {
  (estado.chats || []).forEach(function (resumen) {
    if (resumen.id === id) { resumen.title = titulo; resumen.title_auto = false; }
  });
  var abierto = estado.chat && estado.chat.id === id;
  if (abierto) { estado.chat.title = titulo; estado.chat.title_auto = false; }
  if (!titulo) { return; }
  if (abierto) {
    escribirTitulo($("chat-titulo"), titulo);
    escribirTitulo($("contexto-titulo"), titulo);
  }
  var item = document.querySelector('.item-chat[data-id="' + id + '"]');
  if (!item) { return; }
  var mas = item.querySelector(".boton-mas");
  if (mas) { mas.setAttribute("aria-label", "Acciones del chat " + titulo); }
  var nombre = item.querySelector(".titulo-chat");
  if (nombre) { escribirTitulo(nombre, titulo); }
}

/* El titulo ya llego cuando se abre el chat recien creado (la respuesta
   tardo mas): se estrena igual, desde "Nuevo chat", con el mismo efecto. */
function estrenarTitulo(id, titulo) {
  if (!titulo || movimientoReducido()) { return; }
  $("chat-titulo").textContent = "Nuevo chat";
  $("contexto-titulo").textContent = "Nuevo chat";
  var item = document.querySelector('.item-chat[data-id="' + id + '"] .titulo-chat');
  if (item) { item.textContent = "Nuevo chat"; }
  mostrarTitulo(id, titulo);
}

function movimientoReducido() {
  return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

/* Efecto de maquina de escribir: el texto aparece letra a letra. El
   lector de pantalla recibe el titulo completo de una vez (aria-label). */
function escribirTitulo(nodo, titulo) {
  if (nodo.textContent === titulo || nodo.dataset.escribiendo === titulo) { return; }
  if (movimientoReducido()) { nodo.textContent = titulo; return; }
  nodo.setAttribute("aria-label", titulo);
  nodo.classList.add("escribiendo");
  nodo.dataset.escribiendo = titulo;
  var largo = 0;
  var avanzar = function () {
    if (nodo.dataset.escribiendo !== titulo) { return; } // otro titulo lo reemplazo
    largo += 1;
    nodo.textContent = titulo.slice(0, largo);
    if (largo < titulo.length) {
      setTimeout(avanzar, PASO_ESCRITURA);
    } else {
      nodo.classList.remove("escribiendo");
      nodo.removeAttribute("aria-label");
      delete nodo.dataset.escribiendo;
    }
  };
  nodo.textContent = "";
  avanzar();
}
