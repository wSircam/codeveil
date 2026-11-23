"use strict";

/* Chats archivados (06, seccion 4; 10, seccion 3): seccion plegable
   "Archivados (N)" al pie del menu lateral, aviso de solo lectura del
   chat abierto y transiciones al mover un chat entre activos y
   archivados. Un chat archivado no se puede enviar, revisar ni recrear
   hasta desarchivarlo; su linea de tiempo se ve normal. */

var CLAVE_ARCHIVADOS = "ofuscador.archivados.abierto";
var DURACION_SALIDA = 160;

function esArchivado(chat) {
  return !!chat && chat.status === "archivado";
}

/* Orden de la seccion: archivado mas reciente primero. */
function masRecienteArchivado(a, b) {
  var x = a.archived_at || "";
  var y = b.archived_at || "";
  return x < y ? 1 : (x > y ? -1 : 0);
}

function renderArchivados(archivados) {
  var lista = $("lista-archivados");
  var seccion = $("seccion-archivados");
  lista.textContent = "";
  $("resumen-archivados").textContent = "Archivados (" + archivados.length + ")";
  seccion.hidden = !archivados.length;
  archivados.forEach(function (resumen) { lista.appendChild(itemChat(resumen)); });
  if (estado.movido && !seccion.open &&
      archivados.some(function (r) { return r.id === estado.movido; })) {
    // El chat entro en una seccion cerrada: un pulso en el contador.
    pulsar($("resumen-archivados"));
  }
}

function pulsar(nodo) {
  nodo.classList.remove("contador-cambio");
  void nodo.offsetWidth; // reinicia la animacion
  nodo.classList.add("contador-cambio");
}

/* Salida corta del item antes de moverlo (sin espera con movimiento reducido). */
function animarSalida(id) {
  var item = document.querySelector('.item-chat[data-id="' + id + '"]');
  if (!item || movimientoReducido()) { return Promise.resolve(); }
  item.classList.add("item-saliendo");
  return new Promise(function (listo) { setTimeout(listo, DURACION_SALIDA); });
}

/* Tras mover un chat el foco no se pierde: va a su "..." en la nueva
   lista o, si quedo dentro de la seccion cerrada, a su titulo. */
function enfocarMovido(id) {
  if (document.activeElement && document.activeElement !== document.body) { return; }
  var item = document.querySelector('.item-chat[data-id="' + id + '"]');
  if (!item) { return; }
  var seccion = $("seccion-archivados");
  if (seccion.contains(item) && !seccion.open) {
    $("resumen-archivados").focus();
  } else {
    item.querySelector(".boton-mas").focus();
  }
}

/* Aviso "Chat archivado: solo lectura" y zona de escritura deshabilitada. */
function mostrarSoloLectura(chat) {
  var archivado = esArchivado(chat);
  $("aviso-archivado").hidden = !archivado;
  $("zona-escritura").classList.toggle("solo-lectura", archivado);
  ["mensaje", "btn-agregar", "btn-adj-archivos", "btn-adj-carpeta"].forEach(function (id) {
    $(id).disabled = archivado;
  });
  if (archivado) { ocultarPrevia(); }
}

function leerArchivadosAbierto() {
  try {
    return window.localStorage.getItem(CLAVE_ARCHIVADOS) === "1";
  } catch (e) {
    return false;
  }
}

function guardarArchivadosAbierto(abierto) {
  try {
    window.localStorage.setItem(CLAVE_ARCHIVADOS, abierto ? "1" : "0");
  } catch (e) {
    /* sin almacenamiento: la seccion vuelve cerrada al recargar */
  }
}

function iniciarArchivados() {
  var seccion = $("seccion-archivados");
  seccion.open = leerArchivadosAbierto();
  seccion.addEventListener("toggle", function () {
    guardarArchivadosAbierto(seccion.open);
  });
  $("btn-desarchivar").addEventListener("click", function () {
    if (!estado.chat) { return; }
    var id = estado.chat.id;
    cambiarEstado(id, "desarchivar").then(function () {
      $("mensaje").focus();
    }).catch(function (error) { $("error-envio").textContent = error.message; });
  });
}
