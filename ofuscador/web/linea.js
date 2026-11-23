"use strict";

/* Linea de tiempo del chat abierto: mensajes del humano y respuestas
   restauradas, con sus bloques de codigo y avisos (06, seccion 4). */

/* Turnos ya mostrados del chat abierto: solo los nuevos se animan. */
var turnosMostrados = { chat: null, cantidad: 0 };

/* Texto del chat sin turnos; un archivado no admite escribir. */
function textoSinMensajes(chat) {
  if (chat && chat.status === "archivado") { return "Chat archivado sin mensajes."; }
  if (chat && chat.borrador) {
    return "Chat nuevo. Escribe abajo: Revisar muestra el texto ofuscado " +
      "y el chat se crea al enviar el primer mensaje.";
  }
  return "Todavia no hay mensajes. Escribe abajo y " +
    "pulsa Revisar para ver el texto ofuscado antes de enviarlo.";
}

function renderLineaTiempo() {
  var contenedor = $("linea-tiempo");
  burbujaPendiente = null;
  quitarEnVivo();
  contenedor.textContent = "";
  var chat = estado.chat;
  if (!chat) {
    turnosMostrados = { chat: null, cantidad: 0 };
    contenedor.appendChild(crear("p",
      "Cargando...", "nota vacio"));
    return;
  }
  var mismoChat = turnosMostrados.chat === chat.id;
  var desde = mismoChat ? turnosMostrados.cantidad : chat.turns.length;
  turnosMostrados = { chat: chat.id, cantidad: chat.turns.length };
  if (!chat.turns.length) {
    if (chat.borrador) { contenedor.appendChild(nodoArranque()); }
    else { contenedor.appendChild(crear("p", textoSinMensajes(chat), "nota vacio")); }
  }
  var ultimoNuevo = null;
  var respuestas = 0;
  chat.turns.forEach(function (turno, indice) {
    if (turno.role === "respuesta") { respuestas += 1; }
    var articulo = renderTurno(turno, respuestas);
    if (indice >= desde) {
      articulo.classList.add("turno-nuevo");
      ultimoNuevo = articulo;
    }
    contenedor.appendChild(articulo);
  });
  desplazarLineaTiempo(mismoChat ? ultimoNuevo : null, !mismoChat);
}

/* numero: orden de la respuesta en el chat (lo usa "mencionado en la
   respuesta N" de los NEW_ pendientes). */
function renderTurno(turno, numero) {
  var articulo = crear("article", "", "turno turno-" + turno.role);
  if (turno.role === "mensaje") {
    // Estilo chat: burbuja a la derecha, sin rotulo; el resumen del envio
    // queda como nota pequena debajo.
    if (turno.rebuild) { articulo.appendChild(crear("p", "contexto recreado", "marca-turno")); }
    var burbuja = crear("div", "", "burbuja");
    burbuja.appendChild(crear("p", turno.text || "", "texto-turno"));
    articulo.appendChild(burbuja);
    if (turno.resumen) {
      articulo.appendChild(crear("p", turno.resumen, "nota nota-burbuja"));
    }
    if (turno.resumen_contexto) { articulo.appendChild(detallesResumen(turno)); }
    renderAvisos(articulo, turno.avisos);
    return articulo;
  }
  // Respuesta de la IA: sin caja; solo una marca discreta con su numero
  // (los NEW_ pendientes dicen "mencionado en la respuesta N") y el modelo.
  articulo.appendChild(crear("p", "Respuesta " + numero +
    (turno.modelo ? " - " + turno.modelo : ""), "marca-turno"));
  if (turno.razonamiento) {
    var det = crear("details", "", "razonamiento");
    det.appendChild(crear("summary", "Razonamiento del modelo"));
    det.appendChild(crear("pre", turno.razonamiento, "razonamiento-texto"));
    articulo.appendChild(det);
  }
  if (turno.segmentos) {
    renderSegmentos(articulo, turno.segmentos);
  } else {
    articulo.appendChild(crear("p", turno.text || "", "texto-turno"));
  }
  renderAvisos(articulo, turno.avisos);
  return articulo;
}

/* Lleva la vista al turno nuevo (suave, se ve el inicio de la respuesta)
   o, al abrir otro chat, al final de la conversacion sin animar. */
function desplazarLineaTiempo(turno, alFinal) {
  var zona = document.querySelector(".zona-centro");
  if (!zona) { return; }
  // Se desplaza solo la columna central (scrollIntoView podria mover
  // tambien el contenedor del layout, que recorta las columnas).
  if (turno) {
    var arriba = zona.scrollTop + turno.getBoundingClientRect().top -
      zona.getBoundingClientRect().top - 12;
    zona.scrollTo({ top: arriba, behavior: movimientoReducido() ? "instant" : "smooth" });
  } else if (alFinal) {
    zona.scrollTo({ top: zona.scrollHeight, behavior: "instant" });
  }
}

/* Respuesta restaurada: texto en markdown (markdown.js, sin HTML) y
   bloques de codigo con boton copiar. */
function renderSegmentos(articulo, segmentos) {
  segmentos.forEach(function (segmento) {
    if (segmento.tipo !== "codigo") {
      var texto = crear("div", null, "texto-md");
      texto.appendChild(renderMarkdown(parsearMarkdown(segmento.text || "")));
      articulo.appendChild(texto);
      return;
    }
    var caja = crear("div", "", "bloque-codigo");
    var cabecera = crear("div", "", "bloque-cabecera");
    cabecera.appendChild(crear("span", segmento.nombre || segmento.lang || "codigo"));
    var copiar = crear("button", "Copiar");
    copiar.type = "button";
    copiar.setAttribute("aria-label", "Copiar " + (segmento.nombre || "codigo"));
    copiar.addEventListener("click", function () {
      copiarConAviso(copiar, segmento.code || "");
    });
    cabecera.appendChild(copiar);
    caja.appendChild(cabecera);
    caja.appendChild(crear("pre", segmento.code || "", "mono"));
    articulo.appendChild(caja);
  });
}

/* ------------------------------------------------------------------ */
/* Burbuja provisional del mensaje mientras se envia                   */
/* ------------------------------------------------------------------ */

var burbujaPendiente = null;

/* Muestra el mensaje en la linea de tiempo apenas se pulsa Enviar, con
   "enviando..."; al terminar bien, abrirChat la reemplaza por el turno real. */
function mostrarPendiente(envio, rebuild) {
  quitarPendiente();
  var contenedor = $("linea-tiempo");
  Array.prototype.forEach.call(contenedor.querySelectorAll(".vacio"), function (nodo) {
    nodo.remove();
  });
  var articulo = crear("article", "", "turno turno-mensaje turno-pendiente turno-nuevo");
  articulo.setAttribute("aria-busy", "true");
  if (rebuild) { articulo.appendChild(crear("p", "contexto recreado", "marca-turno")); }
  var burbuja = crear("div", "", "burbuja");
  burbuja.appendChild(crear("p", envio.message || (rebuild ? "(sin mensaje nuevo)" : ""), "texto-turno"));
  articulo.appendChild(burbuja);
  var snippets = (envio.fragments || []).length;
  if (snippets) {
    articulo.appendChild(crear("p", snippets + (snippets === 1 ? " snippet" : " snippets"), "nota nota-burbuja"));
  }
  var estadoNodo = crear("p", "enviando...", "estado-envio");
  estadoNodo.setAttribute("role", "status");
  articulo.appendChild(estadoNodo);
  contenedor.appendChild(articulo);
  burbujaPendiente = { articulo: articulo, estado: estadoNodo };
  desplazarLineaTiempo(articulo, false);
}

/* Marca la burbuja con el error y ofrece reintentar (si reintentar no es
   null) o volver a editar (alEditar devuelve el mensaje y los snippets al cuadro).
   Devuelve false si ya no hay burbuja (por ejemplo, se cambio de chat). */
function fallarPendiente(mensaje, reintentar, alEditar) {
  if (!burbujaPendiente) { return false; }
  // Lo que llego en vivo se descarta: el chat no cambio.
  quitarEnVivo();
  var burbuja = burbujaPendiente;
  burbuja.articulo.classList.add("turno-fallido");
  burbuja.articulo.setAttribute("aria-busy", "false");
  burbuja.estado.className = "error";
  burbuja.estado.setAttribute("role", "alert");
  burbuja.estado.textContent = "No se envio: " + mensaje;
  var fila = crear("div", "", "fila-botones");
  if (reintentar) {
    var otraVez = crear("button", "Reintentar");
    otraVez.type = "button";
    otraVez.addEventListener("click", function () { quitarPendiente(); reintentar(); });
    fila.appendChild(otraVez);
  }
  var editar = crear("button", "Editar");
  editar.type = "button";
  editar.title = "Quita esta burbuja y devuelve el mensaje y los snippets al cuadro";
  editar.addEventListener("click", function () {
    quitarPendiente();
    if (alEditar) { alEditar(); }
    $("mensaje").focus();
  });
  fila.appendChild(editar);
  burbuja.articulo.appendChild(fila);
  fila.firstChild.focus();
  return true;
}

function quitarPendiente() {
  quitarEnVivo();
  if (burbujaPendiente && burbujaPendiente.articulo.parentNode) {
    burbujaPendiente.articulo.remove();
  }
  burbujaPendiente = null;
}

/* Avisos de restauracion de una respuesta, plegados y discretos. */
function renderAvisos(articulo, avisos) {
  if (!avisos || !avisos.length) { return; }
  var detalles = crear("details", "", "avisos-restauracion");
  detalles.appendChild(crear("summary", avisos.length +
    (avisos.length === 1 ? " aviso de restauracion" : " avisos de restauracion")));
  var lista = crear("ul", "", "lista");
  avisos.forEach(function (aviso) { lista.appendChild(crear("li", aviso)); });
  detalles.appendChild(lista);
  articulo.appendChild(detalles);
}
