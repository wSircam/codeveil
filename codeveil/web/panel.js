"use strict";

/* Menu lateral: sus dos vistas (lista de chats o contexto del chat
   abierto), preguntas de la IA, NEW_ pendientes y fragmentos del chat, y
   la revision del ultimo envio en el panel derecho (06, seccion 4). */

/* ------------------------------------------------------------------ */
/* Vistas del menu lateral: lista de chats o contexto del chat         */
/* ------------------------------------------------------------------ */

var CLAVE_PLEGADAS = "codeveil.contexto.plegadas";
var SECCIONES_CONTEXTO = ["sec-preguntas", "sec-nuevos", "sec-fragmentos"];

/* Vista que corresponde (pura): el contexto solo existe para un chat
   creado (no para el borrador, que aun no esta en disco); cualquier otra
   cosa es la lista. */
function vistaMenuPara(chat, pedida) {
  if (!chat || chat.borrador) { return "lista"; }
  return pedida === "contexto" ? "contexto" : "lista";
}

/* Muestra una de las dos vistas (nunca las dos). opciones.foco mueve el
   foco a "<- Chats" (al entrar) o al item del chat en la lista (al
   volver), solo si la vista cambia y el menu esta visible. Sin cambio de
   vista no anima ni mueve el foco. */
function mostrarVistaMenu(pedida, opciones) {
  var vista = vistaMenuPara(estado.chat, pedida);
  var cambio = estado.vistaMenu !== vista;
  estado.vistaMenu = vista;
  var contexto = vista === "contexto";
  $("vista-lista").hidden = contexto;
  $("vista-contexto").hidden = !contexto;
  if (contexto) { pintarContexto(estado.chat); }
  if (cambio) { animarVista(contexto ? "vista-contexto" : "vista-lista", contexto); }
  if (cambio && opciones && opciones.foco && !document.body.classList.contains("menu-oculto")) {
    if (contexto) { $("btn-volver-chats").focus(); } else { enfocarItemAbierto(); }
  }
}

/* Entrada suave: el contexto llega desde la derecha y la lista desde la
   izquierda. Con prefers-reduced-motion la clase no anima (style.css). */
function animarVista(id, adelante) {
  var nodo = $(id);
  if (!document.body.classList.contains("listo")) { return; }
  nodo.classList.remove("vista-entra-adelante", "vista-entra-atras");
  void nodo.offsetWidth; // reinicia la animacion
  nodo.classList.add(adelante ? "vista-entra-adelante" : "vista-entra-atras");
}

/* Cabecera del contexto: titulo (sin pisar la maquina de escribir de
   titulo.js), insignia de perfil y la marca de solo lectura. */
function pintarContexto(chat) {
  var titulo = $("contexto-titulo");
  if (!titulo.dataset.escribiendo) { titulo.textContent = chat.title || chat.id; }
  $("contexto-perfil").textContent = nombrePerfil(chat.perfil);
  $("contexto-archivado").hidden = !esArchivado(chat);
}

/* Al volver a la lista el foco va al chat abierto; si esta dentro de
   "Archivados" plegado, la seccion se abre para poder llegar a el. */
function enfocarItemAbierto() {
  var id = estado.chat && estado.chat.id;
  var item = id && document.querySelector('.item-chat[data-id="' + id + '"] .boton-chat');
  if (!item) { $("btn-nuevo-chat").focus(); return; }
  var seccion = $("seccion-archivados");
  if (seccion.contains(item) && !seccion.open) {
    // Recien abierta, su contenido aun no admite foco (sigue la transicion
    // del plegable): el foco va a su titulo, a un Tab del chat.
    seccion.open = true;
    $("resumen-archivados").focus();
    return;
  }
  item.focus();
}

/* Clic en un chat de la lista: lo abre y el menu pasa a su contexto. */
async function entrarAChat(id) {
  await abrirChat(id);
  mostrarVistaMenu("contexto", { foco: true });
}

/* Secciones plegadas del contexto (comodidad): abiertas por defecto. */
function leerPlegadas() {
  try {
    var datos = JSON.parse(window.localStorage.getItem(CLAVE_PLEGADAS) || "[]");
    return Array.isArray(datos) ? datos : [];
  } catch (e) {
    return [];
  }
}

function guardarPlegadas() {
  var plegadas = SECCIONES_CONTEXTO.filter(function (id) { return !$(id).open; });
  try {
    window.localStorage.setItem(CLAVE_PLEGADAS, JSON.stringify(plegadas));
  } catch (e) {
    /* sin almacenamiento: vuelven abiertas al recargar */
  }
}

function iniciarVistasMenu() {
  var plegadas = leerPlegadas();
  SECCIONES_CONTEXTO.forEach(function (id) {
    $(id).open = plegadas.indexOf(id) < 0;
    $(id).addEventListener("toggle", guardarPlegadas);
  });
  $("btn-volver-chats").addEventListener("click", function () {
    mostrarVistaMenu("lista", { foco: true });
  });
  ["vista-lista", "vista-contexto"].forEach(function (id) {
    $(id).addEventListener("animationend", function (evento) {
      if (evento.target === $(id)) { $(id).classList.remove("vista-entra-adelante", "vista-entra-atras"); }
    });
  });
  mostrarVistaMenu("lista");
}

/* ------------------------------------------------------------------ */
/* Secciones del contexto                                              */
/* ------------------------------------------------------------------ */

/* Sin chat abierto las tres secciones dicen "(elige un chat)". */
function seccionesSinChat() {
  [["pedidos", "li"], ["new-pendientes", "p"], ["lista-bloques", "li"]]
    .forEach(function (par) {
      var seccion = $(par[0]);
      seccion.textContent = "";
      seccion.appendChild(crear(par[1], "(elige un chat)", "nota"));
    });
}

/* Revision del chat abierto: la que quedo en memoria (Revisar o envio
   que no salio) gana sobre la guardada del ultimo envio. */
function revisionDelChat(chat) {
  if (!chat) { return null; }
  return estado.revisiones[chat.id] || chat.ultima_revision || null;
}

function renderPanel() {
  var chat = estado.chat;
  if (!chat) {
    seccionesSinChat();
    renderRevision(null, "revision");
    return;
  }
  renderPreguntas(chat);
  renderNuevos(chat);
  renderBloquesChat(chat);
  renderRevision(revisionDelChat(chat), "revision");
}

/* Preguntas de la IA: en chats api, lo que la IA pidio en su ultima
   respuesta (preguntas y pedidos tipicos, views.py). La casilla es solo
   una marca visual y no se guarda. Ojo: la variable no se llama "api",
   que es la funcion global de core.js para llamar al servidor. */
function renderPreguntas(chat) {
  var pedidos = $("pedidos");
  pedidos.textContent = "";
  var esApi = chat.mode === "api";
  if (!chat.pending_requests.length) {
    pedidos.appendChild(crear("li", esApi ? "(sin preguntas)" : "(ninguno)", "nota"));
  } else if (esApi) {
    pedidos.appendChild(crear("li", "Lo que la IA te pidio en su ultima respuesta:", "nota"));
  }
  chat.pending_requests.forEach(function (pedido) {
    var item = document.createElement("li");
    var etiqueta = crear("label", "", "casilla casilla-pedido");
    var casilla = document.createElement("input");
    casilla.type = "checkbox";
    etiqueta.appendChild(casilla);
    etiqueta.appendChild(document.createTextNode(pedido));
    item.appendChild(etiqueta);
    pedidos.appendChild(item);
  });
}

/* NEW_ pendientes: cada nombre nuevo de la IA con un campo para su nombre
   real ("Guardar" lo bautiza en el mapa del chat: desde ahi las respuestas
   lo muestran con ese nombre y tu codigo con ese nombre viaja como el
   NEW_) y "Ignorar" para sacarlo de la lista sin bautizarlo. */
function renderNuevos(chat) {
  var contenedor = $("new-pendientes");
  contenedor.textContent = "";
  var nombres = Object.keys(chat.new_pending || {});
  if (!nombres.length) {
    contenedor.appendChild(crear("p", "(ninguno)", "nota"));
  } else {
    contenedor.appendChild(crear("p", "Escribe el nombre real que usaras en tu proyecto.", "nota"));
  }
  nombres.forEach(function (nombre, indice) {
    contenedor.appendChild(filaNuevo(chat, nombre, indice));
  });
  var bautizados = chat.new_named || {};
  var claves = Object.keys(bautizados);
  if (claves.length) {
    var lista = crear("ul", "", "lista lista-bautizados");
    lista.setAttribute("aria-label", "NEW_ con nombre real");
    claves.forEach(function (nuevo) {
      lista.appendChild(crear("li", nuevo + " = " + bautizados[nuevo], "nota"));
    });
    contenedor.appendChild(lista);
  }
}

function filaNuevo(chat, nombre, indice) {
  var fila = crear("div", "", "fila-new");
  var idCampo = "new-real-" + indice;
  var idError = "new-error-" + indice;
  var rotulo = crear("label", nombre, "new-nombre");
  rotulo.htmlFor = idCampo;
  fila.appendChild(rotulo);
  fila.appendChild(crear("span", chat.new_pending[nombre].join(", "), "nota new-lugar"));
  var controles = crear("div", "", "new-controles");
  var campo = document.createElement("input");
  campo.type = "text";
  campo.id = idCampo;
  campo.spellcheck = false;
  campo.autocomplete = "off";
  campo.placeholder = "nombre real";
  campo.setAttribute("aria-describedby", idError);
  var guardar = crear("button", "Guardar", "principal");
  guardar.type = "button";
  var ignorar = crear("button", "Ignorar", "boton-icono");
  ignorar.type = "button";
  ignorar.title = "Quitarlo de la lista sin darle nombre real";
  var error = crear("p", "", "error new-error");
  error.id = idError;
  error.setAttribute("role", "alert");
  async function enviarNuevo(cuerpo) {
    error.textContent = "";
    guardar.disabled = ignorar.disabled = true;
    try {
      await api("POST", "/api/chats/" + chat.id + "/nuevo-resuelto", cuerpo);
      await abrirChat(chat.id);
    } catch (fallo) {
      error.textContent = fallo.message;
      guardar.disabled = ignorar.disabled = false;
      if (cuerpo.real_name !== undefined) { campo.focus(); }
    }
  }
  guardar.addEventListener("click", function () {
    var real = campo.value.trim();
    if (!real) {
      error.textContent = "escribe el nombre real";
      campo.focus();
      return;
    }
    enviarNuevo({ name: nombre, real_name: real });
  });
  campo.addEventListener("keydown", function (evento) {
    if (evento.key === "Enter") {
      evento.preventDefault();
      guardar.click();
    }
  });
  ignorar.addEventListener("click", function () { enviarNuevo({ name: nombre }); });
  controles.appendChild(campo);
  controles.appendChild(guardar);
  controles.appendChild(ignorar);
  fila.appendChild(controles);
  fila.appendChild(error);
  return fila;
}

/* Fragmentos del chat: cada uno abre sus versiones (bloques.js). */
function renderBloquesChat(chat) {
  var bloques = $("lista-bloques");
  bloques.textContent = "";
  chat.blocks.forEach(function (bloque) {
    if (bloque.deleted) { return; }
    var item = document.createElement("li");
    var boton = crear("button", "", "boton-fragmento");
    boton.type = "button";
    boton.setAttribute("aria-haspopup", "dialog");
    boton.title = "Ver lo que se mando de este fragmento";
    boton.appendChild(crear("span", bloque.filename_real +
      (bloque.label ? " [" + bloque.label + "]" : ""), "fragmento-nombre"));
    boton.appendChild(crear("span", " v" + bloque.version, "nota"));
    boton.addEventListener("click", function () { abrirBloque(chat.id, bloque); });
    item.appendChild(boton);
    bloques.appendChild(item);
  });
  if (!chat.blocks.length) {
    bloques.appendChild(crear("li", "(ninguno)", "nota"));
  }
}

function renderRevision(datos, idPanel) {
  var panel = $(idPanel);
  panel.textContent = "";
  if (!datos) {
    panel.appendChild(crear("p", "(sin envio todavia)", "nota"));
    return;
  }
  var errores = datos.errors || [];
  if (errores.length) {
    var ulErrores = document.createElement("ul");
    errores.forEach(function (mensaje) {
      var item = document.createElement("li");
      item.className = "error";
      item.textContent = mensaje;
      ulErrores.appendChild(item);
    });
    panel.appendChild(ulErrores);
  }
  var counts = datos.counts || {};
  var partes = [];
  Object.keys(counts).sort().forEach(function (tipo) {
    partes.push(counts[tipo] + " " + tipo);
  });
  if (partes.length) {
    panel.appendChild(crear("p", "Alias creados: " + partes.join(", ")));
  }
  panel.appendChild(crear("p", "Strings reemplazados: " + datos.strings_total +
    " (" + datos.strings_interpolated + " con interpolacion)"));
  listaPlegable(panel, "Nombres nuevos en el prompt", datos.new_in_prompt);
  listaPlegable(panel, "Palabras simples con alias", datos.plain_words_matching);
  listaPlegable(panel, "Declarados y conservados", datos.declared_but_kept);
  listaPlegable(panel, "Advertencias", datos.warnings);
  var detalles = document.createElement("details");
  detalles.className = "detalle-archivos";
  detalles.appendChild(crear("summary", "Nombres dejados sin ofuscar"));
  var kept = datos.kept || {};
  Object.keys(kept).sort().forEach(function (categoria) {
    var ul = document.createElement("ul");
    var textos = (kept[categoria] || []).join(", ");
    ul.appendChild(crear("li", categoria + ": " + (textos || "(ninguno)")));
    detalles.appendChild(ul);
  });
  panel.appendChild(detalles);
}

function listaPlegable(panel, titulo, items) {
  if (!items || !items.length) { return; }
  var detalles = document.createElement("details");
  detalles.className = "detalle-archivos";
  detalles.appendChild(crear("summary", titulo + " (" + items.length + ")"));
  var ul = document.createElement("ul");
  items.forEach(function (item) {
    ul.appendChild(crear("li", String(item)));
  });
  detalles.appendChild(ul);
  panel.appendChild(detalles);
}

/* ------------------------------------------------------------------ */
/* Right panel width: drag the edge, the width is remembered           */
/* ------------------------------------------------------------------ */

var PANEL_WIDTH_KEY = "codeveil.panel.width";
var PANEL_WIDTH_MIN = 300;

/* Valid width (pure): between the minimum and half the window. */
function clampPanelWidth(width, windowWidth) {
  var max = Math.max(PANEL_WIDTH_MIN, Math.floor(windowWidth / 2));
  return Math.min(max, Math.max(PANEL_WIDTH_MIN, Math.round(width)));
}

function initPanelWidth() {
  var handle = $("panel-handle");
  var layout = document.querySelector(".layout");
  var current = 0;
  var saved = 0;
  try { saved = Number(window.localStorage.getItem(PANEL_WIDTH_KEY)) || 0; } catch (error) { saved = 0; }
  var setWidth = function (width, persist) {
    current = clampPanelWidth(width, window.innerWidth);
    layout.style.setProperty("--panel-width-chosen", current + "px");
    if (persist) {
      try { window.localStorage.setItem(PANEL_WIDTH_KEY, String(current)); } catch (error) { /* optional */ }
    }
  };
  if (saved) { setWidth(saved, false); }
  var currentWidth = function () { return current || $("panel-derecho").getBoundingClientRect().width; };
  handle.addEventListener("pointerdown", function (event) {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing");
    var startX = event.clientX;
    var startWidth = currentWidth();
    var move = function (e) { setWidth(startWidth + (startX - e.clientX), false); };
    var release = function () {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", release);
      handle.removeEventListener("pointercancel", release);
      document.body.classList.remove("resizing");
      setWidth(current, true);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", release);
    handle.addEventListener("pointercancel", release);
  });
  handle.addEventListener("keydown", function (event) {
    var step = event.key === "ArrowLeft" ? 20 : event.key === "ArrowRight" ? -20 : 0;
    if (!step) { return; }
    event.preventDefault();
    setWidth(currentWidth() + step, true);
  });
  // Double click: back to the default width.
  handle.addEventListener("dblclick", function () {
    current = 0;
    layout.style.removeProperty("--panel-width-chosen");
    try { window.localStorage.removeItem(PANEL_WIDTH_KEY); } catch (error) { /* optional */ }
  });
}
