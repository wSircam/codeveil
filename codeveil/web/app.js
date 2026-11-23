"use strict";

/* Arranque: cableado de listeners de la interfaz (06, seccion 4).
   La logica vive en core.js, chats.js, snippets.js y preview.js. */

function iniciar() {
  /* "Nuevo chat": abre un chat en borrador listo para escribir (no se
     crea en disco hasta el primer envio; chats.js). */
  $("btn-nuevo-chat").addEventListener("click", function () {
    abrirBorrador();
    $("mensaje").focus();
  });
  $("borrador-perfil").addEventListener("change", cambiarPerfilBorrador);

  /* Encabezado del chat: copiar ruta y mensaje inicial. Renombrar y
     editar objetivo estan en el menu "..." de cada chat de la lista. */
  $("btn-copiar-ruta").addEventListener("click", function () {
    if (estado.chat) { copiarConAviso($("btn-copiar-ruta"), estado.chat.workspace_path || ""); }
  });
  $("btn-copiar-inicial").addEventListener("click", function () {
    if (estado.chat) { copiarConAviso($("btn-copiar-inicial"), estado.chat.starter_message || ""); }
  });
  $("btn-editar-guardar").addEventListener("click", guardarEdicionChat);
  $("btn-editar-cancelar").addEventListener("click", cerrarDialogoEditar);
  $("btn-editar-cerrar").addEventListener("click", cerrarDialogoEditar);
  $("btn-borrar-confirmar").addEventListener("click", confirmarBorrarChat);
  $("btn-borrar-cancelar").addEventListener("click", cerrarDialogoBorrar);
  $("btn-borrar-cerrar").addEventListener("click", cerrarDialogoBorrar);

  /* Snippets: dialogo flotante y chips. */
  $("btn-agregar").addEventListener("click", function () { abrirDialogoFragmento(null); });
  $("btn-frag-listo").addEventListener("click", guardarFragmento);
  $("btn-frag-quitar").addEventListener("click", function () {
    if (fragEditando) { quitarFragmento(fragEditando); }
  });
  $("btn-frag-cerrar").addEventListener("click", cerrarDialogoFragmento);
  $("dialog-fragmento").addEventListener("close", function () {
    fragEditando = null;
  });

  iniciarAdjuntos();
  iniciarArchivados();
  iniciarVistasMenu();

  /* Envio. */
  $("btn-revisar").addEventListener("click", function () {
    revisar().catch(function (error) { $("error-envio").textContent = error.message; });
  });
  $("btn-enviar-directo").addEventListener("click", function () {
    enviarDirecto().catch(function (error) { $("error-envio").textContent = error.message; });
  });
  $("btn-enviar").addEventListener("click", function () {
    enviar($("casilla-riesgo").checked, null);
  });
  $("btn-reconstruir").addEventListener("click", function () {
    reconstruir().catch(function (error) { $("error-envio").textContent = error.message; });
  });
  iniciarRecrear();
  iniciarBloques();
  iniciarAjustes();
  iniciarArranque();
  $("btn-volver-editar").addEventListener("click", ocultarPrevia);
  $("btn-copiar-texto").addEventListener("click", function () {
    copiarConAviso($("btn-copiar-texto"), estado.previaTexto || "");
  });
  $("previa-terminos").addEventListener("input", buscarTerminos);

  /* Ctrl+Enter (o Cmd+Enter) en el mensaje: Revisar, que muestra el texto
     ofuscado antes de enviar. */
  $("mensaje").addEventListener("keydown", function (evento) {
    if (evento.key === "Enter" && (evento.ctrlKey || evento.metaKey)) {
      evento.preventDefault();
      if (!$("btn-revisar").disabled) { $("btn-revisar").click(); }
    }
  });

  iniciarColumnas();

  renderLineaTiempo(); // estado vacio inicial hasta cargar la config
  renderPanel(); // secciones del menu: "(elige un chat)"
  // La pagina abre directamente un chat nuevo en borrador.
  cargarConfig().then(function () {
    abrirBorrador();
    return refrescarLista();
  }).catch(function (error) {
    $("error-envio").textContent = error.message;
  });
}

/* ------------------------------------------------------------------ */
/* Columnas colapsables                                                */
/* ------------------------------------------------------------------ */

var ANGOSTO_MENU = "(max-width: 1100px)";
var ANGOSTO_PANEL = "(max-width: 820px)";

function coincide(consulta) {
  return !!(window.matchMedia && window.matchMedia(consulta).matches);
}

/* Refleja las clases del body en aria-expanded e inert: una columna
   oculta no recibe foco ni la lee el lector de pantalla. */
function sincronizarColumnas() {
  var cuerpo = document.body.classList;
  var menuVisible = !cuerpo.contains("menu-oculto");
  var panelVisible = !cuerpo.contains("panel-oculto");
  $("btn-menu").setAttribute("aria-expanded", String(menuVisible));
  $("btn-panel").setAttribute("aria-expanded", String(panelVisible));
  $("menu-lateral").inert = !menuVisible;
  $("panel-derecho").inert = !panelVisible;
}

/* En pantallas angostas las columnas flotan: Esc o un clic fuera las
   cierra, y elegir un chat cierra el menu. */
function cerrarFlotantes(evento) {
  if (document.querySelector("dialog[open]")) { return; }
  var destino = evento && evento.target;
  var dentro = function (id) { return destino && $(id).contains(destino); };
  var cuerpo = document.body.classList;
  if (coincide(ANGOSTO_MENU) && !cuerpo.contains("menu-oculto") &&
      !dentro("menu-lateral") && !dentro("btn-menu")) {
    cuerpo.add("menu-oculto");
  }
  if (coincide(ANGOSTO_PANEL) && !cuerpo.contains("panel-oculto") &&
      !dentro("panel-derecho") && !dentro("btn-panel")) {
    cuerpo.add("panel-oculto");
  }
}

function iniciarColumnas() {
  var cuerpo = document.body.classList;
  $("btn-menu").setAttribute("aria-controls", "menu-lateral");
  $("btn-panel").setAttribute("aria-controls", "panel-derecho");
  $("btn-menu").addEventListener("click", function () { cuerpo.toggle("menu-oculto"); });
  $("btn-panel").addEventListener("click", function () { cuerpo.toggle("panel-oculto"); });
  cuerpo.add("panel-oculto");
  iniciarAnchoPanel();
  if (coincide(ANGOSTO_MENU)) { cuerpo.add("menu-oculto"); }
  sincronizarColumnas();
  // Cualquier cambio de clase (botones, revisar(), cerrarFlotantes) pasa por aca.
  new MutationObserver(sincronizarColumnas)
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });

  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape") { cerrarFlotantes(null); }
  });
  $("layout").addEventListener("click", cerrarFlotantes);
  ["lista-chats", "lista-archivados"].forEach(function (id) {
    $(id).addEventListener("click", function (evento) {
      if (coincide(ANGOSTO_MENU) && evento.target.closest(".boton-chat")) {
        cuerpo.add("menu-oculto");
      }
    });
  });

  // Las transiciones de columnas se activan despues del primer pintado,
  // para no animar el estado inicial.
  setTimeout(function () { cuerpo.add("listo"); }, 100);
}

iniciarTokens();
iniciar();
