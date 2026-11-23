"use strict";

/* Chats: config, lista lateral, archivar, borrar y editar, y apertura
   del chat (06, secciones 2 y 4). La seccion "Archivados" y el aviso de
   solo lectura viven en archivados.js. La linea de tiempo vive en linea.js y las
   secciones del menu en panel.js. */

async function cargarConfig() {
  estado.config = await api("GET", "/api/config");
  $("barra-carpeta").textContent =
    "carpeta de trabajo: " + (estado.config.workspace_root || "");
  llenarSelectorModelo();
  llenarSelectorPerfil();
}

function llenarSelectorModelo() {
  var selector = $("selector-modelo");
  selector.textContent = "";
  var proveedores = (estado.config.proveedores || []);
  if (!proveedores.length) {
    var vacio = crear("option", "(sin modelos configurados)");
    vacio.value = "";
    vacio.disabled = true;
    selector.appendChild(vacio);
    selector.disabled = true;
    return;
  }
  selector.disabled = false;
  var defecto = estado.config.modelo_por_defecto || {};
  proveedores.forEach(function (proveedor) {
    (proveedor.modelos || []).forEach(function (modelo) {
      var idModelo = modeloId(modelo);
      var nombre = modelo.nombre || idModelo;
      var opcion = crear("option", proveedor.nombre + " / " + nombre);
      opcion.value = proveedor.nombre + "\u0000" + idModelo;
      selector.appendChild(opcion);
    });
  });
  if (defecto && defecto.proveedor) {
    var valor = defecto.proveedor + "\u0000" + (defecto.modelo || "");
    var opciones = Array.prototype.slice.call(selector.options);
    opciones.forEach(function (opcion) {
      if (opcion.value === valor) { selector.value = valor; }
    });
  }
}

function modeloId(modelo) {
  if (typeof modelo === "string") { return modelo; }
  return (modelo && modelo.id) ? String(modelo.id) : "";
}

function hayModelos() {
  return !!(estado.config && (estado.config.proveedores || []).length);
}

function modeloElegido() {
  var valor = $("selector-modelo").value;
  if (!valor) { return { proveedor: null, modelo: null }; }
  var corte = valor.indexOf("\u0000");
  return { proveedor: valor.slice(0, corte), modelo: valor.slice(corte + 1) };
}

/* ------------------------------------------------------------------ */
/* Lista de chats                                                      */
/* ------------------------------------------------------------------ */

async function refrescarLista() {
  estado.chats = await api("GET", "/api/chats");
  renderLista();
}

/* Orden de los activos: ultima actividad (`updated`) primero; a igual
   fecha, el id mas nuevo primero. */
function masRecienteActividad(a, b) {
  var x = a.updated || "";
  var y = b.updated || "";
  if (x !== y) { return x < y ? 1 : -1; }
  var i = a.id || "";
  var j = b.id || "";
  return i < j ? 1 : (i > j ? -1 : 0);
}

/* Activos arriba (mas reciente primero); los archivados van en la seccion
   plegable del pie, los archivados mas recientes primero (archivados.js). */
function renderLista() {
  var lista = $("lista-chats");
  cerrarMenuAcciones(false);
  lista.textContent = "";
  var activos = estado.chats.filter(function (r) { return !esArchivado(r); })
    .sort(masRecienteActividad);
  var archivados = estado.chats.filter(esArchivado).sort(masRecienteArchivado);
  if (!activos.length) {
    lista.appendChild(crear("p", archivados.length ? "(sin chats activos)" : "(sin chats)", "nota"));
  }
  activos.forEach(function (resumen) { lista.appendChild(itemChat(resumen)); });
  renderArchivados(archivados);
  estado.movido = null;
}

function itemChat(resumen) {
  var item = crear("div", "", "item-chat");
  item.setAttribute("role", "listitem");
  item.dataset.id = resumen.id;
  if (estado.chat && estado.chat.id === resumen.id) {
    item.classList.add("sel");
  }
  if (estado.movido === resumen.id) { item.classList.add("item-movido"); }
  var boton = crear("button", "", "boton-chat");
  boton.type = "button";
  boton.appendChild(crear("span", resumen.title || resumen.id, "titulo-chat"));
  var sub = crear("span", "", "sub-chat");
  sub.appendChild(insigniaPerfil(resumen.perfil, true));
  sub.appendChild(document.createTextNode(" " + modoTexto(resumen)));
  boton.appendChild(sub);
  boton.addEventListener("click", function () {
    entrarAChat(resumen.id).catch(function (error) { $("error-envio").textContent = error.message; });
  });
  item.appendChild(boton);
  item.appendChild(menuAcciones(resumen.title || resumen.id, opcionesChat(resumen)));
  return item;
}

/* Acciones del menu "..." de un chat: editar (nombre y objetivo),
   archivar o desarchivar segun su estado, y borrar. */
function opcionesChat(resumen) {
  var archivado = esArchivado(resumen);
  return [
    { texto: "Editar", accion: conAviso(function () { return abrirDialogoEditar(resumen.id); }) },
    {
      texto: archivado ? "Desarchivar" : "Archivar",
      accion: conAviso(function () { return cambiarEstado(resumen.id, archivado ? "desarchivar" : "archivar"); })
    },
    { texto: "Borrar", peligro: true, accion: function () { pedirBorrarChat(resumen); } }
  ];
}

/* accion: "archivar" o "desarchivar". El chat sale de su lista con una
   transicion corta y entra en la otra (archivados.js). */
async function cambiarEstado(id, accion) {
  await animarSalida(id);
  await accionSimple(id, accion);
  estado.movido = id;
  if (estado.chat && estado.chat.id === id) {
    await abrirChat(id);
  }
  await refrescarLista();
  enfocarMovido(id);
}

function conAviso(accion) {
  return function () {
    accion().catch(function (error) { $("error-envio").textContent = error.message; });
  };
}

function modoTexto(resumen) {
  if (esArchivado(resumen)) {
    return resumen.mode + " - archivado " + (resumen.archived_at || "");
  }
  return resumen.mode + " - " + resumen.status + " - " + resumen.updated;
}

async function accionSimple(id, accion) {
  await api("POST", "/api/chats/" + id + "/" + accion, {});
}

/* ------------------------------------------------------------------ */
/* Borrar y editar chat                                                */
/* ------------------------------------------------------------------ */

var chatPorBorrar = null;

function pedirBorrarChat(resumen) {
  chatPorBorrar = resumen.id;
  var nombre = resumen.title || "(sin titulo)";
  $("borrar-texto").textContent =
    "Se borrara el chat " + nombre +
    (resumen.mode === "carpeta" ? " y su carpeta de trabajo. " : ". ") +
    "Esta accion no se puede deshacer.";
  $("dialog-borrar").showModal();
}

async function confirmarBorrarChat() {
  var id = chatPorBorrar;
  cerrarDialogoBorrar();
  if (!id) { return; }
  await api("DELETE", "/api/chats/" + id);
  if (estado.chat && estado.chat.id === id) {
    // Se borro el chat abierto: queda un chat nuevo en borrador.
    abrirBorrador();
  }
  await refrescarLista();
}

function cerrarDialogoBorrar() {
  var dialogo = $("dialog-borrar");
  if (dialogo.open) { dialogo.close(); }
  chatPorBorrar = null;
}

var chatPorEditar = null;

/* Editar (menu "..." de la lista): un dialogo con nombre y objetivo a la
   vez; carga el chat (ver un chat no cuenta como actividad) y enfoca el
   nombre. Esc lo cierra (dialog nativo). */
async function abrirDialogoEditar(id) {
  var chat = await api("GET", "/api/chats/" + id);
  chatPorEditar = id;
  $("error-editar").textContent = "";
  $("editar-titulo").value = chat.title || "";
  $("editar-objetivo").value = chat.goal || "";
  $("dialog-editar").showModal();
  $("editar-titulo").focus();
}

function cerrarDialogoEditar() {
  var dialogo = $("dialog-editar");
  if (dialogo.open) { dialogo.close(); }
  chatPorEditar = null;
}

async function guardarEdicionChat() {
  var id = chatPorEditar;
  if (!id) { return; }
  try {
    await api("POST", "/api/chats/" + id + "/editar", {
      title: $("editar-titulo").value,
      goal: $("editar-objetivo").value
    });
    cerrarDialogoEditar();
    if (estado.chat && estado.chat.id === id) { await abrirChat(id); }
    await refrescarLista();
  } catch (error) {
    $("error-editar").textContent = error.message;
  }
}


/* ------------------------------------------------------------------ */
/* Chat abierto                                                        */
/* ------------------------------------------------------------------ */

async function abrirChat(id) {
  estado.chat = await api("GET", "/api/chats/" + id);
  pintarChat();
  if (estado.chat.title_auto) { seguirTitulo(estado.chat.id); }
}

/* Encabezado: insignia fija del perfil en un chat creado; selector de
   perfil solo en el borrador (se fija al primer envio). */
function pintarEncabezado(chat) {
  var borrador = !!chat.borrador;
  $("encabezado").hidden = false;
  $("chat-titulo").textContent = chat.title || chat.id;
  $("chat-perfil").hidden = borrador;
  $("caja-borrador-perfil").hidden = !borrador;
  $("nota-borrador-perfil").hidden = !borrador;
  if (borrador) {
    $("borrador-perfil").value = chat.perfil;
  } else {
    $("chat-perfil").textContent = nombrePerfil(chat.perfil);
    $("chat-perfil").title = "Perfil fijo del chat: " + nombrePerfil(chat.perfil);
  }
  $("chat-objetivo").textContent = chat.goal || "";
}

/* Pinta el chat de estado.chat (creado o borrador). */
function pintarChat() {
  var chat = estado.chat;
  pintarEncabezado(chat);
  actualizarTokens();
  mostrarSoloLectura(chat);
  // Ruta y mensaje inicial solo existen en los chats viejos de modo carpeta.
  var carpeta = chat.mode === "carpeta";
  $("chat-carpeta").hidden = !carpeta;
  $("chat-inicial-texto").hidden = !carpeta;
  $("btn-copiar-inicial").hidden = !carpeta;
  $("chat-ruta").textContent = chat.workspace_path || "";
  $("chat-inicial-texto").textContent = chat.starter_message || "";
  actualizarBotones();
  renderLineaTiempo();
  renderPanel();
  ajustarFragmentosAlPerfil();
  renderFragmentos();
  renderLista();
  // El borrador vuelve a la lista; un chat creado conserva la vista.
  mostrarVistaMenu(estado.vistaMenu);
}

/* ------------------------------------------------------------------ */
/* Consumo de tokens: icono junto al selector de modelo y su popover   */
/* ------------------------------------------------------------------ */

/* Icono + cifra compacta "entrada / salida". Sin chat o sin dato queda
   atenuado y deshabilitado. Se llama al abrir un chat (tras cada envio
   abrirChat lo recarga) y al cerrarlo. */
function actualizarTokens() {
  var chat = estado.chat;
  var total = chat ? chat.tokens : null;
  var boton = $("btn-tokens");
  boton.disabled = !total;
  $("tokens-resumen").textContent = resumenTokens(total);
  boton.title = total ?
    "Tokens del chat: " + textoTokens(total) + (total.parcial ? " (parcial)" : "") :
    "Sin datos de tokens todavia";
  if (!total) { cerrarTokens(false); } else if (!$("popover-tokens").hidden) { renderTokens(); }
}

function filaTokensTexto(rotulo, valor) {
  var fila = crear("p", "", "tokens-linea");
  fila.appendChild(crear("span", rotulo));
  fila.appendChild(crear("strong", valor));
  return fila;
}

function renderTokens() {
  var chat = estado.chat;
  var total = chat && chat.tokens;
  var cuerpo = $("popover-tokens");
  cuerpo.textContent = "";
  if (!total) { return; }
  var cabecera = crear("div", "", "tokens-cabecera");
  cabecera.appendChild(crear("h3", "Consumo de tokens"));
  var cerrar = crear("button", "Cerrar", "tokens-cerrar");
  cerrar.type = "button";
  cerrar.addEventListener("click", function () { cerrarTokens(true); });
  cabecera.appendChild(cerrar);
  cuerpo.appendChild(cabecera);

  cuerpo.appendChild(crear("h4", "Total de la conversacion"));
  cuerpo.appendChild(filaTokensTexto("Entrada", formatearMiles(total.entrada)));
  cuerpo.appendChild(filaTokensTexto("Salida", formatearMiles(total.salida)));
  cuerpo.appendChild(filaTokensTexto("Total", formatearMiles(total.entrada + total.salida)));
  var filas = desgloseTokens(chat);
  var sinDato = filas.filter(function (fila) { return !fila.tokens; }).length;
  if (total.parcial) {
    cuerpo.appendChild(crear("p", "(parcial: " + sinDato +
      (sinDato === 1 ? " respuesta sin dato)" : " respuestas sin dato)"), "nota"));
  }
}

/* Se ancla sobre el boton (position: fixed) para que ninguna columna con
   scroll lo recorte, y se mantiene dentro de la ventana. */
function ubicarTokens() {
  var cuerpo = $("popover-tokens");
  var caja = $("btn-tokens").getBoundingClientRect();
  var ancho = Math.min(360, window.innerWidth - 24);
  cuerpo.style.width = ancho + "px";
  cuerpo.style.left = Math.max(12, Math.min(caja.right - ancho, window.innerWidth - ancho - 12)) + "px";
  cuerpo.style.bottom = (window.innerHeight - caja.top + 6) + "px";
  cuerpo.style.maxHeight = Math.max(160, caja.top - 18) + "px";
}

function abrirTokens() {
  if ($("btn-tokens").disabled) { return; }
  renderTokens();
  $("popover-tokens").hidden = false;
  $("btn-tokens").setAttribute("aria-expanded", "true");
  ubicarTokens();
  $("popover-tokens").focus();
}

function cerrarTokens(devolverFoco) {
  if ($("popover-tokens").hidden) { return; }
  $("popover-tokens").hidden = true;
  $("btn-tokens").setAttribute("aria-expanded", "false");
  if (devolverFoco) { $("btn-tokens").focus(); }
}

function iniciarTokens() {
  $("btn-tokens").addEventListener("click", function () {
    if ($("popover-tokens").hidden) { abrirTokens(); } else { cerrarTokens(true); }
  });
  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && !$("popover-tokens").hidden) {
      evento.stopPropagation();
      cerrarTokens(true);
    }
  }, true);
  document.addEventListener("click", function (evento) {
    var cuerpo = $("popover-tokens");
    if (cuerpo.hidden || cuerpo.contains(evento.target) || $("btn-tokens").contains(evento.target)) { return; }
    cerrarTokens(false);
  });
  window.addEventListener("resize", function () {
    if (!$("popover-tokens").hidden) { ubicarTokens(); }
  });
}

function renderChat() { abrirChat(estado.chat.id); }

/* ------------------------------------------------------------------ */
/* Chat nuevo en borrador                                              */
/* ------------------------------------------------------------------ */

/* Chat en borrador (pura): con la forma de la vista de un chat, id
   "nuevo" (las rutas /api/chats/nuevo/previsualizar y /enviar), titulo
   provisional, perfil por defecto y terminos personales precargados. No
   existe en disco: el servidor lo crea en el primer envio que sale bien. */
function chatBorrador(config) {
  config = config || {};
  return {
    id: "nuevo",
    borrador: true,
    title: "Nuevo chat",
    title_auto: true,
    goal: "",
    mode: "api",
    perfil: config.perfil_por_defecto || "android",
    status: "activo",
    terms: (config.terminos_txt || []).slice(),
    blocks: [],
    turns: [],
    tokens: null,
    ultima_revision: null,
    pending_requests: [],
    new_pending: [],
    new_named: {}
  };
}

/* Abre un chat nuevo en borrador (al cargar la pagina, con "Nuevo chat"
   o al borrar el chat abierto). No llama al servidor. */
function abrirBorrador() {
  estado.chat = chatBorrador(estado.config);
  delete estado.revisiones.nuevo;
  pintarChat();
}

function cambiarPerfilBorrador() {
  if (!estado.chat || !estado.chat.borrador) { return; }
  estado.chat.perfil = $("borrador-perfil").value;
  ajustarFragmentosAlPerfil();
  renderFragmentos();
}

/* Lo que el servidor necesita para armar el borrador (pura): perfil y
   terminos. Vacio en un chat ya creado. */
function datosBorrador(chat) {
  if (!chat || !chat.borrador) { return {}; }
  return { perfil: chat.perfil, terms: (chat.terms || []).slice() };
}

/* Antes de Revisar o Enviar: siempre hay un chat (creado o borrador);
   uno archivado no admite escribir. Devuelve false con el motivo en
   #error-envio. */
async function asegurarChat() {
  if (!estado.chat) { abrirBorrador(); }
  if (esArchivado(estado.chat)) {
    $("error-envio").textContent = "Chat archivado: desarchivalo para continuar.";
    return false;
  }
  return true;
}

/* Habilita los botones de envio segun el chat y si hay un envio en
   curso. Un chat archivado es solo lectura. El borrador tambien admite
   Revisar y Enviar (el primer envio lo crea). */
function actualizarBotones() {
  var chat = estado.chat;
  var activo = (!chat || !esArchivado(chat)) && !estado.enviando;
  $("btn-revisar").disabled = !activo;
  $("btn-enviar-directo").disabled = !activo;
  $("btn-reconstruir").disabled = !(activo && chat && chat.mode === "api" && chat.turns.length > 0);
  if (bloqueoArranque()) {
    $("btn-revisar").disabled = true;
    $("btn-enviar-directo").disabled = true;
  }
  aplicarCuadroArranque();
}
