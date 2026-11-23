"use strict";

/* Ajustes: secciones navegables (pestanas ARIA) y aviso de cambios sin
   guardar (06, seccion 4). Las funciones puras (siguienteSeccion y
   seccionDeError) no tocan el DOM. No hay "Guardar" global: el aviso al
   cerrar solo aparece si hay una tarjeta de proveedor o de modelo
   abierta con cambios (ajustes_prov.js). */

var SECCIONES_AJUSTES = ["proveedores", "red", "chats", "appearance", "privacidad"];
var CLAVE_SECCION_AJUSTES = "codeveil.ajustes.seccion";
var CLAVE_TAMANO_AJUSTES = "codeveil.ajustes.tamano";
var TAMANO_MIN_AJUSTES = { ancho: 520, alto: 420 };

/* Tamano guardado ajustado a la ventana actual, o null si no sirve
   (pura: no toca el DOM). */
function tamanoAjustesValido(guardado, anchoVentana, altoVentana) {
  if (!guardado || typeof guardado.ancho !== "number" || typeof guardado.alto !== "number") {
    return null;
  }
  var maxAncho = anchoVentana - 16;
  var maxAlto = altoVentana - 16;
  if (maxAncho < TAMANO_MIN_AJUSTES.ancho || maxAlto < TAMANO_MIN_AJUSTES.alto) { return null; }
  return {
    ancho: Math.round(Math.min(Math.max(guardado.ancho, TAMANO_MIN_AJUSTES.ancho), maxAncho)),
    alto: Math.round(Math.min(Math.max(guardado.alto, TAMANO_MIN_AJUSTES.alto), maxAlto))
  };
}

/* Antes de abrir: aplica el ultimo tamano que el humano dejo. */
function restaurarTamanoAjustes() {
  var guardado = null;
  try { guardado = JSON.parse(localStorage.getItem(CLAVE_TAMANO_AJUSTES) || "null"); } catch (error) { guardado = null; }
  var tamano = tamanoAjustesValido(guardado, window.innerWidth, window.innerHeight);
  var dialogo = $("dialog-ajustes");
  dialogo.style.width = tamano ? tamano.ancho + "px" : "";
  dialogo.style.height = tamano ? tamano.alto + "px" : "";
}

/* Mientras esta abierto, guarda el tamano cuando el humano lo cambia. */
function vigilarTamanoAjustes() {
  if (!window.ResizeObserver) { return; }
  var dialogo = $("dialog-ajustes");
  new ResizeObserver(function () {
    if (!dialogo.open || window.innerWidth < 700) { return; }
    var tamano = { ancho: dialogo.offsetWidth, alto: dialogo.offsetHeight };
    try { localStorage.setItem(CLAVE_TAMANO_AJUSTES, JSON.stringify(tamano)); } catch (error) { /* opcional */ }
  }).observe(dialogo);
}

/* Indice de la pestana a la que lleva `tecla` desde `actual` (circular
   con flechas; Home y End a los extremos); null si la tecla no navega. */
function siguienteSeccion(actual, total, tecla) {
  if (tecla === "ArrowRight" || tecla === "ArrowDown") { return (actual + 1) % total; }
  if (tecla === "ArrowLeft" || tecla === "ArrowUp") { return (actual + total - 1) % total; }
  if (tecla === "Home") { return 0; }
  if (tecla === "End") { return total - 1; }
  return null;
}

/* Seccion y campo que corresponden a un mensaje de validacion del
   servidor ("dias para archivar: fuera de rango..."). El campo es el
   id del control a enfocar; para proveedores es null (se busca la
   tarjeta). */
function seccionDeError(mensaje) {
  var texto = String(mensaje || "").toLowerCase();
  var tabla = [
    ["dias para archivar", "chats", "aj-archivar"],
    ["dias para borrar", "chats", "aj-borrar"],
    ["timeout global", "red", "aj-timeout"],
    ["modelo por defecto", "red", "aj-defecto"],
    ["el modelo por defecto", "red", "aj-defecto"],
    ["terminos sensibles", "privacidad", "aj-terminos"],
    ["nombres personales", "privacidad", "aj-usuario"],
    ["proveedor", "proveedores", null]
  ];
  for (var i = 0; i < tabla.length; i += 1) {
    if (texto.indexOf(tabla[i][0]) === 0) {
      return { seccion: tabla[i][1], campo: tabla[i][2] };
    }
  }
  return null;
}

function pestanaAjustes(seccion) { return $("aj-tab-" + seccion); }

function seccionRecordada() {
  try {
    var guardada = localStorage.getItem(CLAVE_SECCION_AJUSTES);
    if (SECCIONES_AJUSTES.indexOf(guardada) >= 0) { return guardada; }
  } catch (error) { /* sin almacenamiento: se abre la primera */ }
  return SECCIONES_AJUSTES[0];
}

function recordarSeccion(seccion) {
  try { localStorage.setItem(CLAVE_SECCION_AJUSTES, seccion); } catch (error) { /* opcional */ }
}

/* Muestra una seccion; `enfocar` mueve el foco a su pestana. */
function seleccionarSeccion(seccion, enfocar) {
  SECCIONES_AJUSTES.forEach(function (nombre) {
    var activa = nombre === seccion;
    var pestana = pestanaAjustes(nombre);
    pestana.setAttribute("aria-selected", activa ? "true" : "false");
    pestana.tabIndex = activa ? 0 : -1;
    var panel = $("aj-panel-" + nombre);
    var estabaOculto = panel.hidden;
    panel.hidden = !activa;
    if (activa && estabaOculto) { animarPanelAjustes(panel); }
  });
  recordarSeccion(seccion);
  if (enfocar) { pestanaAjustes(seccion).focus(); }
}

/* La animacion vive en style.css bajo prefers-reduced-motion:
   no-preference; con reduced motion la clase no hace nada. */
function animarPanelAjustes(panel) {
  panel.classList.remove("aj-entra");
  void panel.offsetWidth;
  panel.classList.add("aj-entra");
}

function alPulsarPestana(evento) {
  var actual = SECCIONES_AJUSTES.indexOf(evento.currentTarget.id.slice("aj-tab-".length));
  var destino = siguienteSeccion(actual, SECCIONES_AJUSTES.length, evento.key);
  if (destino === null) { return; }
  evento.preventDefault();
  seleccionarSeccion(SECCIONES_AJUSTES[destino], true);
}

/* Las flechas cambian de eje segun el ancho: vertical a la izquierda,
   horizontal arriba en pantallas angostas. */
function orientarPestanas() {
  var angosto = window.matchMedia && window.matchMedia("(max-width: 699px)").matches;
  $("aj-tabs-lista").setAttribute("aria-orientation", angosto ? "horizontal" : "vertical");
}

function iniciarNavAjustes() {
  SECCIONES_AJUSTES.forEach(function (seccion) {
    var pestana = pestanaAjustes(seccion);
    pestana.addEventListener("click", function () { seleccionarSeccion(seccion, false); });
    pestana.addEventListener("keydown", alPulsarPestana);
  });
  if (window.matchMedia) {
    window.matchMedia("(max-width: 699px)").addEventListener("change", orientarPestanas);
  }
  orientarPestanas();
  vigilarTamanoAjustes();
}

/* Salta a la seccion de un error que no pertenece a una tarjeta (por
   el prefijo del mensaje del servidor) y enfoca su campo. */
function mostrarErrorEnSeccion(mensaje) {
  var destino = seccionDeError(mensaje);
  if (!destino) { return; }
  seleccionarSeccion(destino.seccion, false);
  var campo = destino.campo ? $(destino.campo) : $("btn-aj-agregar-prov");
  if (campo) { campo.focus(); }
}

/* ------------------------------------------------------------------ */
/* Cerrar con una tarjeta sin guardar                                  */
/* ------------------------------------------------------------------ */

/* La tarjeta abierta con cambios (modelo antes que proveedor), o null. */
function editorSinGuardar() {
  if (editorModelo && editorModelo.sucio()) { return { ed: editorModelo, que: "un modelo" }; }
  if (editorProveedor && editorProveedor.sucio()) {
    return { ed: editorProveedor, que: editorProveedor.nombre ? "un proveedor" : "un proveedor nuevo" };
  }
  return null;
}

function hayCambiosAjustes() { return editorSinGuardar() !== null; }

/* Cierra, o avisa dentro del dialogo si hay una tarjeta sin guardar. Lo
   escrito en los campos sueltos se autoguarda antes de cerrar. */
function intentarCerrarAjustes() {
  vaciarAutoguardado();
  var pendiente = editorSinGuardar();
  if (pendiente) {
    $("aj-descartar-texto").textContent = "Tienes " + pendiente.que + " sin guardar.";
    $("aj-descartar").hidden = false;
    $("btn-aj-seguir").focus();
    return;
  }
  $("dialog-ajustes").close();
}

function seguirEditandoAjustes() {
  $("aj-descartar").hidden = true;
  var pendiente = editorSinGuardar();
  if (pendiente) { pendiente.ed.enfocar(); return; }
  var activa = document.querySelector("#dialog-ajustes .aj-tab[aria-selected='true']");
  if (activa) { activa.focus(); }
}

function descartarAjustes() {
  $("aj-descartar").hidden = true;
  $("dialog-ajustes").close();
  // Al volver a abrir se pinta todo desde el servidor.
  editorProveedor = null;
  editorModelo = null;
}

/* Esc: si el aviso esta abierto lo cierra; si no, intenta cerrar. */
function alPulsarEscAjustes(evento) {
  if (evento.key !== "Escape") { return; }
  evento.preventDefault();
  if (!$("aj-descartar").hidden) { seguirEditandoAjustes(); } else { intentarCerrarAjustes(); }
}