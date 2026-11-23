"use strict";

/* Arranque guiado (06, seccion 4): si falta proveedor, modelo o API key,
   el chat en borrador muestra un estado vacio con un boton que abre
   Ajustes en el lugar justo y el cuadro de escritura queda deshabilitado;
   con todo listo, una guia breve. Al cerrar Ajustes o guardar una key se
   vuelve a consultar la config sin recargar. */

var TEXTO_CUADRO = "Escribe tu pregunta o adjunta archivos... (Ctrl+Enter: Revisar)";
var TEXTO_CUADRO_BLOQUEADO = "Configura un proveedor en Ajustes para escribir";
var TEXTO_CUADRO_CHAT = "Escribe lo que le diras a la IA (Ctrl+Enter: Revisar)";
var ultimoAvisoArranque = "";

function proveedorDe(config, nombre) {
  var lista = (config && config.proveedores) || [];
  for (var i = 0; i < lista.length; i += 1) {
    if (lista[i].nombre === nombre) { return lista[i]; }
  }
  return null;
}

/* Proveedor que se usaria al enviar (pura): el del modelo elegido en el
   selector; si no hay, el del modelo por defecto; si no existe, el
   primero con modelos. */
function proveedorEnUso(config, elegido) {
  var lista = (config && config.proveedores) || [];
  var nombre = (elegido && elegido.proveedor) ||
    ((config && config.modelo_por_defecto) || {}).proveedor;
  var p = proveedorDe(config, nombre);
  if (p && (p.modelos || []).length) { return p; }
  for (var i = 0; i < lista.length; i += 1) {
    if ((lista[i].modelos || []).length) { return lista[i]; }
  }
  return null;
}

/* Que falta para poder escribir (pura). Devuelve {listo, tipo, titulo,
   detalle, boton, proveedor}. Sin config todavia no bloquea. Una
   key_configurada ausente (servidor viejo) se da por buena. */
function diagnosticoArranque(config, elegido) {
  var listo = { listo: true, tipo: "listo", proveedor: "" };
  if (!config) { return listo; }
  var lista = config.proveedores || [];
  if (!lista.length) {
    return { listo: false, tipo: "sin_proveedores", proveedor: "",
      titulo: "Configura un proveedor para empezar",
      detalle: "Agrega un proveedor, un modelo y su API key en Ajustes.",
      boton: "Configurar proveedor" };
  }
  var p = proveedorEnUso(config, elegido);
  if (!p) {
    return { listo: false, tipo: "sin_modelos", proveedor: lista[0].nombre,
      titulo: "Agrega un modelo para empezar",
      detalle: "Ningun proveedor tiene modelos: agrega uno a " + lista[0].nombre + ".",
      boton: "Agregar modelo" };
  }
  if (p.key_configurada === false) {
    return { listo: false, tipo: "sin_key", proveedor: p.nombre,
      titulo: "Falta la API key de " + p.nombre,
      detalle: "Pegala en Ajustes; se guarda en un archivo local y nunca se muestra.",
      boton: "Agregar API key" };
  }
  return { listo: true, tipo: "listo", proveedor: p.nombre };
}

/* Donde abre Ajustes cada falta (pura). */
function destinoAjustesArranque(diag) {
  if (diag.tipo === "sin_proveedores") { return { seccion: "proveedores", nuevo: true }; }
  return { seccion: "proveedores", proveedor: diag.proveedor, key: diag.tipo === "sin_key" };
}

function elegidoActual() {
  var selector = $("selector-modelo");
  return selector && selector.value ? modeloElegido() : null;
}

function diagnosticoActual() {
  return diagnosticoArranque(estado.config, elegidoActual());
}

/* El borrador es lo unico que se bloquea: un chat creado conserva sus
   mensajes y el servidor avisa si falta algo al enviar. */
function bloqueoArranque() {
  var chat = estado.chat;
  return !!(chat && chat.borrador && !diagnosticoActual().listo);
}

/* ------------------------------------------------------------------ */
/* Zona vacia del borrador                                             */
/* ------------------------------------------------------------------ */

function nodoFalta(diag) {
  var caja = crear("div", null, "arranque arranque-falta");
  caja.appendChild(crear("h3", diag.titulo, "arranque-titulo"));
  caja.appendChild(crear("p", diag.detalle, "nota"));
  var boton = crear("button", diag.boton, "principal");
  boton.type = "button";
  boton.id = "btn-arranque";
  boton.addEventListener("click", function () {
    abrirAjustes(destinoAjustesArranque(diag)).catch(function (error) {
      $("error-envio").textContent = error.message;
    });
  });
  caja.appendChild(boton);
  return caja;
}

var PASOS_GUIA = [
  "Pega o adjunta codigo: Anadir snippet, Adjuntar archivos o Adjuntar carpeta.",
  "Revisar muestra el texto ya ofuscado antes de que salga de tu equipo.",
  "Enviar manda el mensaje; el chat se crea en ese momento."
];

function nodoGuia() {
  var caja = crear("div", null, "arranque arranque-guia");
  caja.appendChild(crear("p", "Como empezar", "arranque-titulo-guia"));
  var lista = crear("ol", null, "arranque-pasos");
  PASOS_GUIA.forEach(function (paso) { lista.appendChild(crear("li", paso)); });
  caja.appendChild(lista);
  return caja;
}

/* Contenido de la zona vacia del chat nuevo (lo usa linea.js). */
function nodoArranque() {
  var diag = diagnosticoActual();
  return diag.listo ? nodoGuia() : nodoFalta(diag);
}

/* ------------------------------------------------------------------ */
/* Cuadro de escritura y aviso para lectores de pantalla               */
/* ------------------------------------------------------------------ */

/* Deshabilita o habilita el cuadro segun el diagnostico (solo borrador). */
function aplicarCuadroArranque() {
  var area = $("mensaje");
  var bloqueado = bloqueoArranque();
  var chat = estado.chat;
  area.disabled = bloqueado;
  if (bloqueado) { area.placeholder = TEXTO_CUADRO_BLOQUEADO; }
  else if (chat && chat.borrador) { area.placeholder = TEXTO_CUADRO; }
  else { area.placeholder = TEXTO_CUADRO_CHAT; }
  anunciarArranque(bloqueado ? diagnosticoActual().titulo : "");
}

/* Anuncia solo los cambios: la falta, y "listo" al resolverse. */
function anunciarArranque(texto) {
  var aviso = $("arranque-aviso");
  if (!aviso || texto === ultimoAvisoArranque) { return; }
  aviso.textContent = texto || "Listo: ya puedes escribir.";
  ultimoAvisoArranque = texto;
}

/* ------------------------------------------------------------------ */
/* Volver a consultar el estado                                        */
/* ------------------------------------------------------------------ */

/* Recarga la config conservando el modelo y el perfil del borrador; si
   el estado cambio, repinta la zona vacia y habilita el cuadro. */
async function refrescarArranque() {
  var previo = $("selector-modelo").value;
  var antes = diagnosticoActual().tipo;
  await cargarConfig();
  var selector = $("selector-modelo");
  if (previo && Array.prototype.some.call(selector.options, function (o) { return o.value === previo; })) {
    selector.value = previo;
  }
  if (estado.chat && estado.chat.borrador) { $("borrador-perfil").value = estado.chat.perfil; }
  actualizarBotones();
  if (diagnosticoActual().tipo !== antes) { renderLineaTiempo(); }
  var activo = document.activeElement;
  var sinFoco = !activo || activo === document.body ||
    (!$("dialog-ajustes").open && $("dialog-ajustes").contains(activo));
  if (!sinFoco) { return; }
  var destino = $("mensaje").disabled ? $("btn-arranque") : $("mensaje");
  if (destino) { destino.focus(); }
}

function iniciarArranque() {
  $("dialog-ajustes").addEventListener("close", function () {
    refrescarArranque().catch(function (error) {
      $("error-envio").textContent = error.message;
    });
  });
  $("selector-modelo").addEventListener("change", function () {
    actualizarBotones();
    renderLineaTiempo();
  });
}

/* Abre la tarjeta indicada por el destino (despues de mostrar Ajustes):
   proveedor nuevo, o el existente con el campo de key enfocado. */
function irADestinoAjustes(destino) {
  if (!destino) { return; }
  if (destino.nuevo) { agregarProveedor(); return; }
  var tarjeta = destino.proveedor ? tarjetaDe(destino.proveedor) : null;
  if (!tarjeta) { return; }
  abrirTarjetaProveedor(tarjeta, destino.proveedor);
  var campo = destino.key ? $("aj-proveedores").querySelector(".aj-key-campo") : null;
  if (campo) {
    campo.scrollIntoView({ block: "center" });
    campo.focus();
  }
}
