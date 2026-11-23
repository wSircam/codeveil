"use strict";

/* Vista previa, envio, conflictos y recogida (06, secciones 4 y 6). */

function fragmentosPayload() {
  return estado.fragmentos.map(function (frag) {
    return {
      filename: frag.filename,
      label: frag.label,
      code: frag.code,
      mode: frag.mode
    };
  });
}

/* Sin mensaje ni snippets no hay nada que revisar ni enviar: se avisa en
   vez de no hacer nada (y antes de crear un chat vacio). */
function hayAlgoQueEnviar() {
  if (estado.images.length) {
    $("error-envio").textContent = IMAGES_NOT_SENT_NOTICE;
    return false;
  }
  if ($("mensaje").value.trim() || estado.fragmentos.length) { return true; }
  $("error-envio").textContent = "Escribe un mensaje o agrega un snippet.";
  $("mensaje").focus();
  return false;
}

async function revisar() {
  $("error-envio").textContent = "";
  if (!hayAlgoQueEnviar() || !(await asegurarChat())) { return; }
  var elegido = modeloElegido();
  var cuerpo = {
    message: $("mensaje").value,
    fragments: fragmentosPayload(),
    proveedor: elegido.proveedor,
    modelo: elegido.modelo
  };
  Object.assign(cuerpo, datosBorrador(estado.chat));
  var datos;
  try {
    datos = await api("POST", "/api/chats/" + estado.chat.id + "/previsualizar", cuerpo);
  } catch (error) {
    $("error-envio").textContent = error.message;
    return;
  }
  estado.previa = datos;
  estado.ultimoEnvio = { message: $("mensaje").value, fragments: fragmentosPayload() };
  estado.revisiones[estado.chat.id] = datos.report;
  renderRevision(revisionDelChat(estado.chat), "revision");
  document.body.classList.remove("panel-oculto");
  $("panel-previa").hidden = false;
  // La vista previa es lo primero del panel: basta subir su scroll.
  $("panel-derecho").scrollTo({ top: 0 });
  $("previa-nota").textContent =
    "Texto final que se le mandara a la IA, ya ofuscado. Revisalo antes de enviar.";
  estado.previewText = datos.markdown || "";
  renderSegments(datos);
  renderRevision(datos.report, "previa-revision");
  precargarTerminos();
  buscarTerminos();
  var hayErrores = (datos.report.errors || []).length > 0;
  $("fila-riesgo").hidden = !hayErrores;
  $("casilla-riesgo").checked = false;
  var botonEnviar = $("btn-enviar");
  botonEnviar.disabled = datos.bloquea || (hayErrores && !$("casilla-riesgo").checked);
  $("casilla-riesgo").onchange = function () {
    botonEnviar.disabled = datos.bloquea || (hayErrores && !$("casilla-riesgo").checked);
  };
  if (datos.bloquea) {
    $("previa-error").textContent =
      (datos.error || "") + ": el chequeo de ida y vuelta fallo; el envio no se puede forzar.";
  } else {
    $("previa-error").textContent = datos.error || "";
  }
  if ((datos.conflicts || []).length) {
    $("previa-error").textContent =
      "hay conflictos de edicion: al enviar se pedira elegir por bloque.";
  }
}

/* Segments of the final text: header (system, always the same), previous
   messages and new message (the last one). Without a message list (folder
   mode) everything is the new message. Pure: [{key, title, text, open}]. */
function previewSegments(data) {
  var messages = data.mensajes || [];
  if (!messages.length) {
    return [{ key: "new", title: "mensaje nuevo", text: data.markdown || "", open: true }];
  }
  var previous = messages.slice(0, -1).map(function (m) {
    return "=== " + m.role + " ===\n" + m.content;
  }).join("\n\n");
  var last = messages[messages.length - 1];
  var segments = [{ key: "header", title: "header", text: data.sistema || "", open: false }];
  if (previous) {
    segments.push({ key: "previous", title: "mensajes previos", text: previous, open: false });
  }
  segments.push({ key: "new", title: "mensaje nuevo", text: last.content || "", open: true });
  return segments;
}

function renderSegments(data) {
  var container = $("preview-segments");
  container.textContent = "";
  previewSegments(data).forEach(function (seg) {
    var details = crear("details", "", "preview-segment");
    details.open = seg.open;
    var summary = crear("summary", "", "preview-summary");
    summary.appendChild(crear("span", "<" + seg.title + ">", "mono"));
    summary.appendChild(crear("span", formatearMiles(seg.text.length) + " car.", "nota preview-count"));
    details.appendChild(summary);
    details.appendChild(crear("pre", seg.text, "mono bloque-texto"));
    container.appendChild(details);
  });
}

function precargarTerminos() {
  var chat = estado.chat;
  var terminos = [];
  (chat.terms || [])
    .concat(estado.config.terminos_txt || [])
    .concat(estado.config.usuario_txt || [])
    .forEach(function (termino) {
      if (termino && terminos.indexOf(termino) === -1) { terminos.push(termino); }
    });
  $("previa-terminos").value = terminos.join("\n");
}

function buscarTerminos() {
  var lista = $("previa-coincidencias");
  lista.textContent = "";
  var texto = estado.previewText || "";
  if (!texto) { return; }
  var minusculas = texto.toLowerCase();
  var total = 0;
  $("previa-terminos").value.split("\n").forEach(function (termino) {
    termino = termino.trim();
    if (termino.length < 3) { return; }
    var buscado = termino.toLowerCase();
    var desde = 0;
    var conteo = 0;
    while (conteo < 20) {
      var posicion = minusculas.indexOf(buscado, desde);
      if (posicion < 0) { break; }
      conteo += 1;
      lista.appendChild(crear("li", termino + " en: " + contexto(texto, posicion, buscado.length), "coincidencia"));
      desde = posicion + buscado.length;
    }
  });
  if (!lista.childNodes.length) {
    lista.appendChild(crear("li", "sin coincidencias", "nota"));
  }
}

function contexto(texto, posicion, largo) {
  var margen = 20;
  var ini = Math.max(0, posicion - 20);
  var fin = Math.min(texto.length, posicion + largo + 20);
  var pedazo = ini > 0 ? "..." : "";
  pedazo += texto.slice(ini, posicion);
  pedazo += "[" + texto.slice(posicion, posicion + largo) + "]";
  pedazo += texto.slice(posicion + largo, fin);
  if (fin < texto.length) { pedazo += "..."; }
  return pedazo;
}

async function enviarDirecto() {
  $("error-envio").textContent = "";
  if (!hayAlgoQueEnviar() || !(await asegurarChat())) { return; }
  estado.ultimoEnvio = {
    message: $("mensaje").value,
    fragments: fragmentosPayload()
  };
  await enviar(false, null);
}

var SIN_MODELOS = "No hay modelos configurados: agrega un proveedor en la lista " +
  "proveedores de config.json (CODEVEIL_HOME) y su API key en " +
  "api_key_<proveedor>.txt. Despues reinicia la herramienta.";

/* Botones deshabilitados mientras se espera ("enviando..." va en la
   burbuja provisional del mensaje, linea.js). */
function marcarEnviando(activo) {
  estado.enviando = activo;
  $("btn-enviar").disabled = activo;
  if (activo) {
    $("btn-revisar").disabled = true;
    $("btn-enviar-directo").disabled = true;
    $("btn-reconstruir").disabled = true;
  } else {
    actualizarBotones();
  }
}

/* En un chat api sin proveedores configurados no se puede enviar. */
function faltanModelos() {
  if (estado.chat && estado.chat.mode === "api" && !hayModelos()) {
    ocultarPrevia();
    $("error-envio").textContent = SIN_MODELOS;
    return true;
  }
  return false;
}

/* Envia (o reconstruye) con estado.ultimoEnvio. El mensaje aparece de
   inmediato en la linea de tiempo; si falla, la burbuja ofrece reintentar. */
async function enviar(force, resoluciones, accion) {
  if (!estado.ultimoEnvio || estado.enviando || faltanModelos()) { return; }
  accion = accion || "enviar";
  var chatEnvio = estado.chat;
  var chatId = chatEnvio.id;
  var elegido = modeloElegido();
  var cuerpo = {
    message: estado.ultimoEnvio.message,
    fragments: estado.ultimoEnvio.fragments,
    force: !!force,
    resolutions: resoluciones || null,
    proveedor: elegido.proveedor,
    modelo: elegido.modelo
  };
  Object.assign(cuerpo, datosBorrador(chatEnvio));
  if (accion === "reconstruir") { cuerpo.resumen = !!estado.ultimoEnvio.resumen; }
  var datos;
  // Modelo con razonamiento en vivo: streaming (envivo.js) si se puede.
  var enVivo = modeloEnVivo(elegido) && soportaEnVivo();
  var ruta = "/api/chats/" + chatId + "/" + accion;
  $("error-envio").textContent = "";
  ocultarPrevia();
  mostrarPendiente(estado.ultimoEnvio, accion === "reconstruir");
  if (enVivo) { mostrarEnVivo(elegido.modelo); }
  vaciarCuadroDeEnvio();
  marcarEnviando(true);
  try {
    datos = enVivo ? await apiEnVivo(ruta, cuerpo, eventoEnVivo) : await api("POST", ruta, cuerpo);
  } catch (error) {
    avisarFallo(error.message, force, resoluciones, accion);
    return;
  } finally {
    marcarEnviando(false);
  }
  if (datos.ok) {
    // Ya enviado: la revision la guarda el servidor en el turno.
    delete estado.revisiones[chatId];
    estado.ultimoEnvio = null;
    $("panel-conflictos").hidden = true;
    renderFragmentos();
    await abrirTrasEnvio(chatEnvio, datos);
    return;
  }
  estado.revisiones[chatId] = datos.report;
  renderPanel();
  if ((datos.conflicts || []).length) {
    quitarPendiente();
    restaurarEnvio();
    mostrarConflictos(datos.conflicts);
  } else if (accion === "reconstruir" && (datos.report.errors || []).length) {
    quitarPendiente();
    restaurarEnvio();
    abrirDialogoRecrear(datos);
  } else if ((datos.report.errors || []).length && !force) {
    // Reintentar daria lo mismo: solo se ofrece Editar.
    var fugas = (datos.error || "fugas detectadas") +
      ". Pulsa Revisar para ver el reporte y decidir si enviar igual.";
    if (!fallarPendiente(fugas, null, restaurarEnvio)) {
      restaurarEnvio();
      $("error-envio").textContent = fugas;
    }
  } else {
    avisarFallo(datos.error || "no se envio", force, resoluciones, accion);
  }
}

/* Tras un envio que salio: reabre el chat (si sigue abierto) y, si era
   el borrador, abre el chat recien creado y sigue su titulo automatico. */
async function abrirTrasEnvio(chatEnvio, datos) {
  var id = chatEnvio.borrador ? datos.chat_id : chatEnvio.id;
  var abierto = estado.chat === chatEnvio || (estado.chat && estado.chat.id === id);
  if (chatEnvio.borrador && id) { seguirTitulo(id); }
  if (abierto && id) {
    await refrescarLista();
    await abrirChat(id);
    // El borrador recien creado pasa a mostrar su contexto en el menu
    // (sin mover el foco, que sigue en la zona de escritura).
    if (chatEnvio.borrador) { mostrarVistaMenu("contexto"); }
    if (chatEnvio.borrador && !estado.chat.title_auto) { estrenarTitulo(id, estado.chat.title); }
  } else {
    await refrescarLista();
  }
}

/* Error del envio en la burbuja (o abajo si la burbuja ya no esta). */
function avisarFallo(mensaje, force, resoluciones, accion) {
  var reintentar = function () { enviar(force, resoluciones, accion); };
  if (!fallarPendiente(mensaje, reintentar, restaurarEnvio)) {
    restaurarEnvio();
    $("error-envio").textContent = mensaje;
  }
}

/* Texto que queda en el cuadro al devolver un envio que no salio: el
   enviado, y debajo lo que se haya escrito mientras tanto (pura). */
function textoRestaurado(actual, enviado) {
  if (!actual || !actual.trim()) { return enviado || ""; }
  if (!enviado || actual === enviado) { return actual; }
  return enviado + "\n\n" + actual;
}

/* Al enviar, el mensaje ya esta en la linea de tiempo: el cuadro y los
   snippets quedan libres. Se guarda copia en ultimoEnvio para restaurar. */
function vaciarCuadroDeEnvio() {
  var envio = estado.ultimoEnvio;
  if (!envio) { return; }
  if (estado.fragmentos.length) { envio.respaldoSnippets = estado.fragmentos; }
  if ($("mensaje").value === envio.message) { $("mensaje").value = ""; }
  estado.fragmentos = [];
  renderFragmentos();
}

/* Devuelve al cuadro el mensaje y los snippets de un envio que no salio
   (error, fugas, conflictos): no se pierde nada. */
function restaurarEnvio() {
  var envio = estado.ultimoEnvio;
  if (!envio) { return; }
  $("mensaje").value = textoRestaurado($("mensaje").value, envio.message);
  if (envio.respaldoSnippets && envio.respaldoSnippets.length) {
    estado.fragmentos = envio.respaldoSnippets.concat(estado.fragmentos);
    envio.respaldoSnippets = null;
    renderFragmentos();
  }
}

function ocultarPrevia() {
  $("panel-previa").hidden = true;
}

function mostrarConflictos(conflictos) {
  var panel = $("panel-conflictos");
  panel.hidden = false;
  panel.textContent = "";
  panel.appendChild(crear("h3", "Conflictos de edicion"));
  panel.appendChild(crear("p", "El archivo actual difiere de tu ultima version. Elige por bloque."));
  var decisiones = {};
  conflictos.forEach(function (conflicto) {
    var fila = crear("div", "", "fila-conflicto");
    var nombre = conflicto.filename_real + (conflicto.label ? " [" + conflicto.label + "]" : "");
    fila.appendChild(crear("p", nombre));
    var selector = document.createElement("select");
    var mi = document.createElement("option");
    mi.value = "humano";
    mi.textContent = "usar mi version";
    var ia = document.createElement("option");
    ia.value = "ia";
    ia.textContent = "conservar la de la IA";
    selector.appendChild(mi);
    selector.appendChild(ia);
    selector.value = "humano";
    decisiones[conflicto.block_id] = selector;
    fila.appendChild(selector);
    panel.appendChild(fila);
  });
  var aplicar = crear("button", "Aplicar");
  aplicar.type = "button";
  aplicar.className = "principal";
  aplicar.addEventListener("click", async function () {
    var resoluciones = {};
    Object.keys(decisiones).forEach(function (id) {
      resoluciones[id] = decisiones[id].value;
    });
    await enviar(false, resoluciones);
  });
  panel.appendChild(aplicar);
}
