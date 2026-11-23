"use strict";

/* Ajustes: tarjetas de proveedor y de modelo, API key (solo escritura)
   y "Probar conexion" (06, seccion 4). Cada tarjeta se ve colapsada con
   un resumen y los botones "Editar" y "Quitar". Editar o agregar la
   abre en linea con "Guardar" (guarda en el momento) y "Cancelar".
   Hay como mucho una tarjeta de proveedor abierta y, dentro de ella, una
   fila de modelo abierta: abrir otra con cambios pide guardar o cancelar
   la actual. El servidor nunca devuelve la key: solo su estado
   ("archivo", "entorno" o "sin_configurar"). */

var AYUDA_TIPO = {
  openai: "openai (o compatible): la baseURL termina en /v1 (ejemplo: api.openai.com/v1 con https)",
  anthropic: "anthropic: la baseURL es solo el host, sin /v1 (ejemplo: api.anthropic.com con https)"
};
var TEXTO_ESTADO_KEY = {
  archivo: "configurada (archivo en OFUSCADOR_HOME)",
  entorno: "configurada (variable de entorno)",
  sin_configurar: "sin configurar"
};
var NOMBRE_PROVEEDOR_RE = /^[A-Za-z0-9_-]{1,64}$/;

/* Texto de fondo del campo de la key segun su estado. Los asteriscos
   son fijos: indican que hay una key sin que la pagina la tenga (el
   servidor nunca la devuelve, ni su largo). Pura. */
function placeholderKey(estado) {
  if (estado === "archivo") { return "******** (guardada; pega otra para reemplazarla)"; }
  if (estado === "entorno") { return "******** (en variable de entorno)"; }
  return "";
}
var contadorAjustes = 0;
var editorProveedor = null;  // tarjeta de proveedor abierta
var editorModelo = null;     // fila de modelo abierta (dentro de editorProveedor)

/* ------------------------------------------------------------------ */
/* Funciones puras (probadas con node)                                 */
/* ------------------------------------------------------------------ */

/* Host de una baseURL (esquema, "://", host y lo demas -> el host en
   minusculas; sin esquema devuelve el texto tal cual). */
function hostDeUrl(url) {
  var texto = String(url || "").trim();
  var coincide = /^[a-z][a-z0-9+.-]*:\/\/(\[[^\]]*\]|[^\/?#:]+)/i.exec(texto);
  return coincide ? coincide[1].toLowerCase() : texto;
}

/* Partes del resumen de un proveedor: nombre, tipo, host, modelos y key. */
function resumenProveedor(p) {
  var n = (p.modelos || []).length;
  var estado = p.key && p.key.estado;
  var key = estado === "archivo" ? "key configurada" :
    estado === "entorno" ? "key en variable de entorno" : "sin key";
  return [p.nombre || "", p.tipo || "openai", hostDeUrl(p.baseURL),
    n + (n === 1 ? " modelo" : " modelos"), key];
}

/* Opciones de razonamiento por modelo: [valor de la pagina, texto]. El
   primer valor de cada lista es el por defecto. */
var RAZONAMIENTO_MOSTRAR = [
  ["final", "plegado al final"], ["vivo", "en vivo"], ["no", "no mostrar"]
];
var RAZONAMIENTO_PEDIR = [
  ["defecto", "defecto (no se pide)"], ["bajo", "bajo"], ["medio", "medio"], ["alto", "alto"]
];
var AVISO_PEDIR = "Pedir razonamiento cuesta tokens de salida; no todos los modelos " +
  "lo aceptan (si el proveedor lo rechaza, vuelve a defecto).";

/* Partes del resumen de un modelo: nombre visible (si difiere), id y el
   razonamiento cuando no es el por defecto. */
function resumenModelo(m) {
  var id = m.id || "";
  var partes = [];
  if (m.nombre && m.nombre !== id) { partes.push(m.nombre); }
  partes.push(id);
  if (m.razonamiento_mostrar === "vivo") { partes.push("razonamiento en vivo"); }
  if (m.razonamiento_mostrar === "no") { partes.push("razonamiento oculto"); }
  if (m.razonamiento_pedir && m.razonamiento_pedir !== "defecto") {
    partes.push("pide razonamiento " + m.razonamiento_pedir);
  }
  return partes;
}

/* Error local de una tarjeta de proveedor: {mensaje, campo} o null.
   `otros` son los nombres de los demas proveedores guardados. */
function validarProveedorLocal(datos, otros, nuevo) {
  if (!NOMBRE_PROVEEDOR_RE.test(datos.nombre || "")) {
    return { mensaje: "Nombre invalido: usa letras, digitos, - o _ (hasta 64).", campo: "aj-nombre" };
  }
  var repetido = (otros || []).some(function (n) {
    return String(n).toLowerCase() === datos.nombre.toLowerCase();
  });
  if (repetido) { return { mensaje: "Ya hay un proveedor con ese nombre.", campo: "aj-nombre" }; }
  if (!datos.baseURL) { return { mensaje: "Escribe la baseURL.", campo: "aj-url" }; }
  if (nuevo) {
    var modelo = (datos.modelos || [])[0] || {};
    if (!modelo.id) {
      return { mensaje: "Escribe el id del primer modelo: cada proveedor necesita al menos uno.",
        campo: "aj-modelo-id" };
    }
  }
  return null;
}

/* Error local de una fila de modelo: {mensaje, campo} o null. */
function validarModeloLocal(modelo, otrosIds) {
  if (!modelo.id) { return { mensaje: "Escribe el id del modelo.", campo: "aj-modelo-id" }; }
  if ((otrosIds || []).indexOf(modelo.id) >= 0) {
    return { mensaje: "Ese id ya esta en este proveedor.", campo: "aj-modelo-id" };
  }
  return null;
}

/* Clase del campo de la tarjeta al que apunta un error del servidor
   ("proveedor x, baseURL: ..."); null si no se reconoce. */
function campoDeErrorProveedor(mensaje) {
  // Sin el prefijo "proveedor <nombre>": el nombre puede contener "tipo".
  var texto = String(mensaje || "").toLowerCase().replace(/^proveedor(es)?[^,:]*/, "");
  var tabla = [
    ["id del modelo", "aj-modelo-id"], ["id de modelo", "aj-modelo-id"],
    ["al menos un modelo", "aj-modelo-id"], ["nombre visible", "aj-modelo-nombre"],
    ["max_tokens", "aj-max-tokens"], [", timeout", "aj-timeout-prov"],
    ["baseurl", "aj-url"], ["tipo", "aj-tipo"], ["nombre", "aj-nombre"]
  ];
  for (var i = 0; i < tabla.length; i += 1) {
    if (texto.indexOf(tabla[i][0]) >= 0) { return tabla[i][1]; }
  }
  return null;
}

/* ------------------------------------------------------------------ */
/* Piezas comunes                                                      */
/* ------------------------------------------------------------------ */

function idAjustes(prefijo) {
  contadorAjustes += 1;
  return "aj-" + prefijo + "-" + contadorAjustes;
}

/* Etiqueta y campo enlazados; devuelve el contenedor y el campo. */
function campoAjustes(texto, tag, tipo) {
  var caja = crear("div", null, "aj-campo");
  var campo = document.createElement(tag);
  campo.id = idAjustes("c");
  if (tipo) { campo.type = tipo; }
  var etiqueta = crear("label", texto);
  etiqueta.htmlFor = campo.id;
  caja.appendChild(etiqueta);
  caja.appendChild(campo);
  return { caja: caja, campo: campo };
}

function botonAjustes(texto, clase, etiqueta) {
  var boton = crear("button", texto, clase);
  boton.type = "button";
  if (etiqueta) { boton.setAttribute("aria-label", etiqueta); }
  return boton;
}

/* Resumen "a . b . c": cada parte en su span; el separador lo pone el CSS. */
function pintarResumen(partes) {
  var linea = crear("p", null, "aj-resumen");
  partes.forEach(function (parte, i) {
    linea.appendChild(crear("span", parte, i === 0 ? "aj-parte aj-parte-titulo" : "aj-parte"));
  });
  return linea;
}

/* La animacion vive en style.css bajo prefers-reduced-motion: no-preference. */
function animarEntradaAjustes(nodo) {
  nodo.classList.remove("aj-entra");
  void nodo.offsetWidth;
  nodo.classList.add("aj-entra");
}

function mensajeTarjeta() {
  var mensaje = crear("p", "", "aj-msg");
  mensaje.setAttribute("role", "status");
  return mensaje;
}

/* Muestra un mensaje en la tarjeta: tipo "error" (rojo) o "ok". */
function avisarTarjeta(mensaje, texto, tipo) {
  mensaje.textContent = texto;
  mensaje.className = "aj-msg" + (texto && tipo ? " aj-msg-" + tipo : "");
}

/* "Guardado." en la tarjeta, que se borra solo a los pocos segundos. */
function avisarGuardado(mensaje) {
  avisarTarjeta(mensaje, "Guardado.", "ok");
  setTimeout(function () {
    if (mensaje.textContent === "Guardado.") { avisarTarjeta(mensaje, "", ""); }
  }, 2500);
}

/* Fila "Guardar / Cancelar" de una tarjeta abierta. */
function botonesEdicion(etiqueta, alGuardar, alCancelar) {
  var fila = crear("div", null, "fila-botones aj-botones-edicion");
  var guardar = botonAjustes("Guardar", "principal aj-guardar", "Guardar " + etiqueta);
  var cancelar = botonAjustes("Cancelar", "aj-cancelar", "Cancelar " + etiqueta);
  guardar.addEventListener("click", alGuardar);
  cancelar.addEventListener("click", alCancelar);
  fila.appendChild(guardar);
  fila.appendChild(cancelar);
  return { nodo: fila, guardar: guardar, cancelar: cancelar };
}

/* Confirmacion en linea ("Quitar X? Si, quitar / No"), sin dialogos del
   navegador. Esc o "No" la cierran y devuelven el foco a `origen`. */
function pedirConfirmacion(lugar, texto, origen, alConfirmar) {
  var previa = lugar.querySelector(".aj-confirmar");
  if (previa) { previa.remove(); }
  var caja = crear("div", null, "aj-confirmar");
  caja.setAttribute("role", "group");
  caja.setAttribute("aria-label", texto);
  caja.appendChild(crear("span", texto));
  var si = botonAjustes("Si, quitar", "peligro");
  var no = botonAjustes("No");
  var cerrar = function () { caja.remove(); origen.focus(); };
  si.addEventListener("click", function () { caja.remove(); alConfirmar(); });
  no.addEventListener("click", cerrar);
  caja.addEventListener("keydown", function (evento) {
    if (evento.key !== "Escape") { return; }
    evento.preventDefault();
    evento.stopPropagation();
    cerrar();
  });
  caja.appendChild(si);
  caja.appendChild(no);
  lugar.appendChild(caja);
  animarEntradaAjustes(caja);
  si.focus();
}

function proveedorConfirmado(nombre) {
  var lista = (ajustesConfirmados && ajustesConfirmados.proveedores) || [];
  for (var i = 0; i < lista.length; i += 1) {
    if (lista[i].nombre === nombre) { return lista[i]; }
  }
  return null;
}

function tarjetaDe(nombre) {
  var tarjetas = $("aj-proveedores").querySelectorAll(".aj-proveedor");
  for (var i = 0; i < tarjetas.length; i += 1) {
    if (tarjetas[i].dataset.nombre === nombre) { return tarjetas[i]; }
  }
  return null;
}

/* ------------------------------------------------------------------ */
/* Lista de proveedores (colapsados)                                   */
/* ------------------------------------------------------------------ */

function pintarProveedores() {
  editorProveedor = null;
  editorModelo = null;
  var contenedor = $("aj-proveedores");
  contenedor.textContent = "";
  var lista = (ajustesConfirmados && ajustesConfirmados.proveedores) || [];
  lista.forEach(function (p) { contenedor.appendChild(tarjetaProveedor(p)); });
  if (!lista.length) {
    contenedor.appendChild(crear("p",
      "Todavia no hay proveedores: agrega uno para poder enviar.", "nota aj-sin-proveedores"));
  }
}

function tarjetaProveedor(p) {
  var tarjeta = crear("section", null, "aj-proveedor");
  tarjeta.dataset.nombre = p.nombre;
  tarjeta.setAttribute("aria-label", "Proveedor " + p.nombre);
  var cabeza = crear("div", null, "aj-cabeza");
  cabeza.appendChild(pintarResumen(resumenProveedor(p)));
  var acciones = crear("div", null, "aj-acciones");
  var editar = botonAjustes("Editar", "aj-editar", "Editar el proveedor " + p.nombre);
  var quitar = botonAjustes("Quitar", "aj-quitar", "Quitar el proveedor " + p.nombre);
  editar.addEventListener("click", function () { abrirTarjetaProveedor(tarjeta, p.nombre); });
  quitar.addEventListener("click", function () { confirmarQuitarProveedor(tarjeta, p.nombre, quitar); });
  acciones.appendChild(editar);
  acciones.appendChild(quitar);
  cabeza.appendChild(acciones);
  tarjeta.appendChild(cabeza);
  tarjeta.mensaje = mensajeTarjeta();
  tarjeta.appendChild(tarjeta.mensaje);
  return tarjeta;
}

/* Deja libre el lugar para abrir `destino`: cierra la tarjeta abierta si
   no tiene cambios; si los tiene, avisa en ella y devuelve false. */
function liberarEditorProveedor(destino) {
  var ed = editorProveedor;
  if (!ed || ed.tarjeta === destino) { return true; }
  if (ed.sucio()) {
    avisarTarjeta(ed.mensaje, "Guarda o cancela los cambios de este proveedor antes de seguir.", "error");
    ed.enfocar();
    return false;
  }
  ed.cerrar();
  return true;
}

function agregarProveedor() {
  if (!liberarEditorProveedor(null)) { return; }
  var vacio = $("aj-proveedores").querySelector(".aj-sin-proveedores");
  if (vacio) { vacio.remove(); }
  var lugar = crear("section", null, "aj-proveedor");
  $("aj-proveedores").appendChild(lugar);
  abrirTarjetaProveedor(lugar, null);
}

function confirmarQuitarProveedor(tarjeta, nombre, boton) {
  if (!liberarEditorProveedor(null)) { return; }
  pedirConfirmacion(tarjeta, "Quitar el proveedor " + nombre + "? Su key no se borra.", boton,
    async function () {
      avisarTarjeta(tarjeta.mensaje, "Quitando...", "");
      try {
        var r = await guardarCambioAjustes({ tipo: "quitar-proveedor", nombre: nombre });
        pintarProveedores();
        $("aj-estado").textContent = "Proveedor " + nombre + " quitado." + (r.aviso ? " " + r.aviso : "");
        $("btn-aj-agregar-prov").focus();
      } catch (error) {
        avisarTarjeta(tarjeta.mensaje, error.message, "error");
        boton.focus();
      }
    });
}

/* ------------------------------------------------------------------ */
/* Tarjeta de proveedor abierta                                        */
/* ------------------------------------------------------------------ */

/* Abre en linea la tarjeta `lugar` (nombre del proveedor guardado, o
   null para uno nuevo). */
function abrirTarjetaProveedor(lugar, nombre) {
  if (!liberarEditorProveedor(lugar)) { return; }
  var p = nombre ? proveedorConfirmado(nombre) : null;
  if (nombre && !p) { return; }
  var tarjeta = crear("section", null, "aj-proveedor aj-abierta");
  tarjeta.dataset.nombre = nombre || "";
  tarjeta.setAttribute("aria-label", nombre ? "Editar el proveedor " + nombre : "Proveedor nuevo");
  tarjeta.appendChild(crear("h4", nombre ? "Proveedor " + nombre : "Proveedor nuevo", "aj-titulo-tarjeta"));
  var ed = { tarjeta: tarjeta, nombre: nombre, campos: camposProveedor(p || { tipo: "openai" }, !!p) };
  tarjeta.appendChild(ed.campos.nodo);
  if (!p) {
    tarjeta.appendChild(crear("h4", "Primer modelo"));
    ed.primerModelo = camposModelo({});
    tarjeta.appendChild(ed.primerModelo.nodo);
  }
  ed.mensaje = mensajeTarjeta();
  tarjeta.appendChild(ed.mensaje);
  ed.botones = botonesEdicion(nombre ? "el proveedor " + nombre : "el proveedor nuevo",
    function () { guardarTarjetaProveedor(ed); }, function () { ed.cerrar(); });
  tarjeta.appendChild(ed.botones.nodo);
  completarEditorProveedor(ed, lugar, p);
  if (p) {
    tarjeta.appendChild(seccionModelos(ed));
    tarjeta.appendChild(seccionKey(p));
    ed.selectorProbar = tarjeta.querySelector(".aj-probar select");
  } else {
    tarjeta.appendChild(crear("p",
      "La API key y \"Probar conexion\" aparecen cuando el proveedor este guardado.", "nota"));
  }
  lugar.replaceWith(tarjeta);
  editorProveedor = ed;
  animarEntradaAjustes(tarjeta);
  ed.enfocar("aj-nombre");
}

/* Lectura, cambios, foco y cierre de una tarjeta de proveedor abierta. */
function completarEditorProveedor(ed, lugar, p) {
  ed.leer = function () {
    var datos = ed.campos.leer();
    if (ed.primerModelo) { datos.modelos = [ed.primerModelo.leer()]; }
    return datos;
  };
  var inicial = JSON.stringify(ed.leer());
  ed.sucio = function () {
    return JSON.stringify(ed.leer()) !== inicial || !!(editorModelo && editorModelo.sucio());
  };
  ed.enfocar = function (clase) {
    var campo = ed.tarjeta.querySelector("." + (clase || "aj-nombre")) ||
      ed.tarjeta.querySelector(".aj-nombre");
    if (campo) { campo.focus(); }
  };
  // Cancelar: un proveedor nuevo desaparece; uno guardado vuelve a su
  // resumen con lo confirmado.
  ed.cerrar = function () {
    if (editorProveedor === ed) { editorProveedor = null; editorModelo = null; }
    if (!ed.tarjeta.isConnected) { return; }
    if (!p) {
      ed.tarjeta.remove();
      if (!$("aj-proveedores").querySelector(".aj-proveedor")) { pintarProveedores(); }
      $("btn-aj-agregar-prov").focus();
      return;
    }
    var resumen = tarjetaProveedor(proveedorConfirmado(p.nombre) || p);
    ed.tarjeta.replaceWith(resumen);
    animarEntradaAjustes(resumen);
    resumen.querySelector(".aj-editar").focus();
  };
}

/* Nombre, tipo, baseURL (con ayuda segun el tipo), max_tokens y timeout. */
function camposProveedor(p, guardado) {
  var nodo = crear("div", null, "aj-campos-proveedor");
  var fila = crear("div", null, "aj-fila");
  var nombre = campoAjustes("Nombre (letras, digitos, - o _)", "input", "text");
  nombre.campo.className = "aj-nombre";
  nombre.campo.value = p.nombre || "";
  nombre.campo.spellcheck = false;
  var tipo = campoAjustes("Tipo", "select");
  tipo.campo.className = "aj-tipo";
  ["openai", "anthropic"].forEach(function (t) {
    var opcion = crear("option", t);
    opcion.value = t;
    tipo.campo.appendChild(opcion);
  });
  tipo.campo.value = p.tipo === "anthropic" ? "anthropic" : "openai";
  fila.appendChild(nombre.caja);
  fila.appendChild(tipo.caja);
  nodo.appendChild(fila);
  if (guardado) { nodo.appendChild(notaRenombrar(nombre.campo, p)); }
  var url = campoUrl(p, tipo.campo);
  nodo.appendChild(url.caja);
  nodo.appendChild(url.ayuda);
  var opcionales = filaOpcionales(p);
  nodo.appendChild(opcionales.nodo);
  return {
    nodo: nodo,
    leer: function () {
      return {
        nombre: nombre.campo.value.trim(),
        tipo: tipo.campo.value,
        baseURL: url.campo.value.trim(),
        max_tokens: opcionales.maximo.value.trim(),
        timeout: opcionales.espera.value.trim()
      };
    }
  };
}

/* Al renombrar un proveedor con key en archivo, la key queda con el
   nombre anterior: se avisa mientras el nombre difiere. */
function notaRenombrar(campo, p) {
  var nota = crear("p", "", "nota aj-nota-renombrar");
  nota.setAttribute("role", "status");
  campo.addEventListener("input", function () {
    var cambia = campo.value.trim() !== p.nombre && p.key && p.key.estado === "archivo";
    nota.textContent = cambia ? "Al renombrar, la key guardada queda con el nombre anterior " +
      "(aparecera en \"Keys guardadas de proveedores que ya no estan\"): pegala de nuevo." : "";
  });
  return nota;
}

function campoUrl(p, selectorTipo) {
  var url = campoAjustes("baseURL", "input", "url");
  url.campo.className = "aj-url";
  url.campo.value = p.baseURL || "";
  url.campo.spellcheck = false;
  var ayuda = crear("p", "", "nota");
  ayuda.id = idAjustes("ayuda");
  url.campo.setAttribute("aria-describedby", ayuda.id);
  var actualizarAyuda = function () {
    ayuda.textContent = AYUDA_TIPO[selectorTipo.value] +
      ". Usa https; http solo hacia 127.0.0.1 o localhost.";
  };
  selectorTipo.addEventListener("change", actualizarAyuda);
  actualizarAyuda();
  return { caja: url.caja, campo: url.campo, ayuda: ayuda };
}

function filaOpcionales(p) {
  var fila = crear("div", null, "aj-fila");
  var maximo = campoAjustes("max_tokens (opcional)", "input", "number");
  maximo.campo.className = "aj-max-tokens";
  maximo.campo.min = "1";
  maximo.campo.step = "1";
  maximo.campo.value = vacioSiNulo(p.max_tokens);
  var espera = campoAjustes("Timeout en segundos (opcional)", "input", "number");
  espera.campo.className = "aj-timeout-prov";
  espera.campo.min = "1";
  espera.campo.value = vacioSiNulo(p.timeout);
  fila.appendChild(maximo.caja);
  fila.appendChild(espera.caja);
  return { nodo: fila, maximo: maximo.campo, espera: espera.campo };
}

async function guardarTarjetaProveedor(ed) {
  if (editorModelo && editorModelo.sucio()) {
    avisarTarjeta(ed.mensaje, "Guarda o cancela el modelo abierto antes de guardar el proveedor.", "error");
    editorModelo.enfocar();
    return;
  }
  var datos = ed.leer();
  var otros = ajustesConfirmados.proveedores.map(function (q) { return q.nombre; })
    .filter(function (n) { return n !== ed.nombre; });
  var local = validarProveedorLocal(datos, otros, !ed.nombre);
  if (local) { avisarTarjeta(ed.mensaje, local.mensaje, "error"); ed.enfocar(local.campo); return; }
  ed.botones.guardar.disabled = true;
  ed.botones.cancelar.disabled = true;
  avisarTarjeta(ed.mensaje, "Guardando...", "");
  try {
    var r = await guardarCambioAjustes({ tipo: "proveedor", original: ed.nombre, datos: datos });
  } catch (error) {
    ed.botones.guardar.disabled = false;
    ed.botones.cancelar.disabled = false;
    avisarTarjeta(ed.mensaje, error.message, "error");
    ed.enfocar(campoDeErrorProveedor(error.message));
    return;
  }
  alGuardarProveedor(ed, datos.nombre, r.aviso);
}

/* Tras guardar: colapsa y muestra el resumen. Un proveedor nuevo queda
   abierto para pegar su key (antes no se podia). */
function alGuardarProveedor(ed, nombre, aviso) {
  pintarProveedores();
  var tarjeta = tarjetaDe(nombre);
  if (!tarjeta) { return; }
  if (!ed.nombre) {
    abrirTarjetaProveedor(tarjeta, nombre);
    avisarTarjeta(editorProveedor.mensaje,
      "Proveedor guardado. Ahora puedes pegar su API key y probar la conexion.", "ok");
    var key = editorProveedor.tarjeta.querySelector(".aj-key-campo");
    if (key) { key.focus(); }
  } else {
    avisarGuardado(tarjeta.mensaje);
    animarEntradaAjustes(tarjeta);
    tarjeta.querySelector(".aj-editar").focus();
  }
  if (aviso) { $("aj-estado").textContent = aviso; }
}

/* ------------------------------------------------------------------ */
/* Modelos dentro de la tarjeta abierta                                */
/* ------------------------------------------------------------------ */

function seccionModelos(ed) {
  var caja = crear("div", null, "aj-modelos-caja");
  caja.appendChild(crear("h4", "Modelos"));
  var lista = crear("ul", null, "aj-modelos");
  var agregar = botonAjustes("+ Agregar modelo", "aj-agregar-modelo");
  agregar.addEventListener("click", function () { abrirFilaModelo(ed, null, null); });
  ed.listaModelos = lista;
  ed.botonAgregarModelo = agregar;
  ed.repintarModelos = function () {
    editorModelo = null;
    lista.textContent = "";
    var p = proveedorConfirmado(ed.nombre);
    (p ? p.modelos : []).forEach(function (m) { lista.appendChild(filaModeloResumen(ed, m)); });
    if (ed.selectorProbar) { llenarSelectorProbar(ed.selectorProbar, p); }
  };
  ed.repintarModelos();
  caja.appendChild(lista);
  caja.appendChild(agregar);
  return caja;
}

function filaModeloResumen(ed, m) {
  var fila = crear("li", null, "aj-modelo");
  fila.dataset.id = m.id;
  var cabeza = crear("div", null, "aj-cabeza");
  cabeza.appendChild(pintarResumen(resumenModelo(m)));
  var acciones = crear("div", null, "aj-acciones");
  var editar = botonAjustes("Editar", "aj-editar", "Editar el modelo " + (m.nombre || m.id));
  var quitar = botonAjustes("Quitar", "aj-quitar", "Quitar el modelo " + (m.nombre || m.id));
  editar.addEventListener("click", function () { abrirFilaModelo(ed, fila, m); });
  quitar.addEventListener("click", function () { confirmarQuitarModelo(ed, fila, m, quitar); });
  acciones.appendChild(editar);
  acciones.appendChild(quitar);
  cabeza.appendChild(acciones);
  fila.appendChild(cabeza);
  fila.mensaje = mensajeTarjeta();
  fila.appendChild(fila.mensaje);
  return fila;
}

/* Como liberarEditorProveedor, para la fila de modelo abierta. */
function liberarEditorModelo(destino) {
  var em = editorModelo;
  if (!em || em.fila === destino) { return true; }
  if (em.sucio()) {
    avisarTarjeta(em.mensaje, "Guarda o cancela este modelo antes de seguir.", "error");
    em.enfocar();
    return false;
  }
  em.cerrar(false);
  return true;
}

/* Selector de un ajuste de razonamiento con sus opciones. */
function selectorRazonamiento(texto, clase, opciones, valor) {
  var c = campoAjustes(texto, "select");
  c.campo.className = clase;
  opciones.forEach(function (op) {
    var opcion = crear("option", op[1]);
    opcion.value = op[0];
    c.campo.appendChild(opcion);
  });
  c.campo.value = valor || opciones[0][0];
  if (c.campo.value !== (valor || opciones[0][0])) { c.campo.value = opciones[0][0]; }
  return c;
}

/* Id, nombre visible y razonamiento (mostrar y pedir) de un modelo. */
function camposModelo(modelo) {
  var nodo = crear("div", null, "aj-fila-modelo");
  var id = campoAjustes("Id del modelo", "input", "text");
  id.campo.value = modelo.id || "";
  id.campo.className = "aj-modelo-id";
  id.campo.spellcheck = false;
  var nombre = campoAjustes("Nombre visible (opcional)", "input", "text");
  nombre.campo.value = modelo.nombre && modelo.nombre !== modelo.id ? modelo.nombre : "";
  nombre.campo.className = "aj-modelo-nombre";
  var mostrar = selectorRazonamiento("Razonamiento: mostrar", "aj-modelo-mostrar",
    RAZONAMIENTO_MOSTRAR, modelo.razonamiento_mostrar);
  var pedir = selectorRazonamiento("Razonamiento: pedir", "aj-modelo-pedir",
    RAZONAMIENTO_PEDIR, modelo.razonamiento_pedir);
  var aviso = crear("p", AVISO_PEDIR, "nota aj-aviso-pedir");
  [id.caja, nombre.caja, mostrar.caja, pedir.caja, aviso].forEach(function (n) { nodo.appendChild(n); });
  return {
    nodo: nodo,
    leer: function () {
      return { id: id.campo.value.trim(), nombre: nombre.campo.value.trim(),
        razonamiento_mostrar: mostrar.campo.value, razonamiento_pedir: pedir.campo.value };
    }
  };
}

/* Abre una fila de modelo en linea: `m` guardado (resumen en `fila`) o
   uno nuevo (fila y m null). Solo "Guardar" y "Cancelar". */
function abrirFilaModelo(ed, fila, m) {
  if (!liberarEditorModelo(fila)) { return; }
  var abierta = crear("li", null, "aj-modelo aj-abierta");
  abierta.setAttribute("aria-label", m ? "Editar el modelo " + m.id : "Modelo nuevo");
  var campos = camposModelo(m || {});
  abierta.appendChild(campos.nodo);
  var em = { fila: abierta, original: m ? m.id : null, leer: campos.leer, mensaje: mensajeTarjeta() };
  abierta.appendChild(em.mensaje);
  em.botones = botonesEdicion(m ? "el modelo " + m.id : "el modelo nuevo",
    function () { guardarFilaModelo(ed, em); }, function () { em.cerrar(true); });
  abierta.appendChild(em.botones.nodo);
  var inicial = JSON.stringify(campos.leer());
  em.sucio = function () { return JSON.stringify(campos.leer()) !== inicial; };
  em.enfocar = function (clase) {
    var campo = abierta.querySelector("." + (clase || "aj-modelo-id")) || abierta.querySelector("input");
    campo.focus();
  };
  em.cerrar = function (enfocar) {
    if (editorModelo === em) { editorModelo = null; }
    var resumen = m ? filaModeloResumen(ed, m) : null;
    if (resumen) { abierta.replaceWith(resumen); } else { abierta.remove(); }
    if (!enfocar) { return; }
    (resumen ? resumen.querySelector(".aj-editar") : ed.botonAgregarModelo).focus();
  };
  if (fila) { fila.replaceWith(abierta); } else { ed.listaModelos.appendChild(abierta); }
  editorModelo = em;
  animarEntradaAjustes(abierta);
  em.enfocar();
}

async function guardarFilaModelo(ed, em) {
  var modelo = em.leer();
  var p = proveedorConfirmado(ed.nombre);
  var otros = (p ? p.modelos : []).map(function (x) { return x.id; })
    .filter(function (id) { return id !== em.original; });
  var local = validarModeloLocal(modelo, otros);
  if (local) { avisarTarjeta(em.mensaje, local.mensaje, "error"); em.enfocar(local.campo); return; }
  em.botones.guardar.disabled = true;
  em.botones.cancelar.disabled = true;
  avisarTarjeta(em.mensaje, "Guardando...", "");
  try {
    var r = await guardarCambioAjustes(
      { tipo: "modelo", proveedor: ed.nombre, original: em.original, modelo: modelo });
  } catch (error) {
    em.botones.guardar.disabled = false;
    em.botones.cancelar.disabled = false;
    avisarTarjeta(em.mensaje, error.message, "error");
    em.enfocar(campoDeErrorProveedor(error.message));
    return;
  }
  ed.repintarModelos();
  var fila = ed.listaModelos.querySelector("[data-id='" + CSS.escape(modelo.id) + "']");
  if (fila) {
    avisarGuardado(fila.mensaje);
    animarEntradaAjustes(fila);
    fila.querySelector(".aj-editar").focus();
  }
  if (r.aviso) { $("aj-estado").textContent = r.aviso; }
}

function confirmarQuitarModelo(ed, fila, m, boton) {
  if (!liberarEditorModelo(null)) { return; }
  var p = proveedorConfirmado(ed.nombre);
  if (p && p.modelos.length <= 1) {
    avisarTarjeta(fila.mensaje, TEXTO_UNICO_MODELO, "error");
    return;
  }
  pedirConfirmacion(fila, "Quitar el modelo " + (m.nombre || m.id) + "?", boton, async function () {
    avisarTarjeta(fila.mensaje, "Quitando...", "");
    try {
      var r = await guardarCambioAjustes({ tipo: "quitar-modelo", proveedor: ed.nombre, id: m.id });
    } catch (error) {
      avisarTarjeta(fila.mensaje, error.message, "error");
      boton.focus();
      return;
    }
    ed.repintarModelos();
    ed.botonAgregarModelo.focus();
    $("aj-estado").textContent = "Modelo " + m.id + " quitado." + (r.aviso ? " " + r.aviso : "");
  });
}

/* ------------------------------------------------------------------ */
/* API key y probar conexion                                           */
/* ------------------------------------------------------------------ */

/* Campo de la API key sin el gestor de contrasenas: un input "password"
   hace que el navegador ofrezca guardar o sugerir contrasenas (incluso
   con autocomplete de contrasena nueva, que pide sugerir una). Se usa
   type "text" enmascarado con CSS (-webkit-text-security, clase
   aj-key-campo); solo si el navegador no soporta esa propiedad se cae a
   "password" para que la key nunca quede a la vista. */
function tipoCampoKey() {
  var soporta = window.CSS && CSS.supports && CSS.supports("-webkit-text-security", "disc");
  return soporta ? "text" : "password";
}

function sinAutocompletarKey(campo) {
  campo.autocomplete = "off";
  campo.name = "ofuscador-clave-proveedor";
  campo.spellcheck = false;
  campo.setAttribute("autocapitalize", "off");
  campo.setAttribute("autocorrect", "off");
  // Gestores de contrasenas de terceros (1Password, LastPass, Bitwarden).
  campo.setAttribute("data-1p-ignore", "");
  campo.setAttribute("data-lpignore", "true");
  campo.setAttribute("data-bwignore", "");
  campo.setAttribute("data-form-type", "other");
}

/* API key: solo escritura. El campo se limpia despues de guardar y al
   cerrar el dialogo. */
function seccionKey(p) {
  var caja = crear("div", null, "aj-key");
  caja.appendChild(crear("h4", "API key"));
  var estadoKey = crear("p", "", "nota aj-key-estado");
  estadoKey.setAttribute("role", "status");
  caja.appendChild(estadoKey);
  var campo = campoAjustes("Pegar nueva API key", "input", tipoCampoKey());
  campo.campo.className = "aj-key-campo";
  sinAutocompletarKey(campo.campo);
  caja.appendChild(campo.caja);
  var botones = crear("div", null, "fila-botones");
  var guardar = botonAjustes("Guardar key");
  var borrar = botonAjustes("Borrar key", "aj-borrar-key");
  botones.appendChild(guardar);
  botones.appendChild(borrar);
  caja.appendChild(botones);
  var mensaje = crear("p", "", "nota");
  mensaje.setAttribute("role", "status");
  caja.appendChild(mensaje);

  var pintar = function (info) {
    var texto = "Estado: " + (TEXTO_ESTADO_KEY[info.estado] || "sin configurar");
    if (info.estado === "entorno") {
      texto += " (" + info.variable + "). Para quitarla, borra la variable del sistema.";
    } else if (info.estado === "sin_configurar" && info.variable) {
      texto += ". Tambien puedes usar la variable de entorno " + info.variable + ".";
    }
    estadoKey.textContent = texto;
    campo.campo.placeholder = placeholderKey(info.estado);
    borrar.disabled = info.estado !== "archivo";
    // El resumen de la tarjeta colapsada sigue al estado de la key.
    var guardado = proveedorConfirmado(p.nombre);
    if (guardado) { guardado.key = info; }
  };
  pintar(p.key || {});
  guardar.addEventListener("click", function () {
    guardarKey(p.nombre, campo.campo, mensaje, pintar);
  });
  borrar.addEventListener("click", function () {
    borrarKey(p.nombre, borrar, mensaje, pintar);
  });
  caja.appendChild(seccionProbar(p));
  return caja;
}

async function guardarKey(nombre, campo, mensaje, pintar) {
  var key = campo.value.trim();
  if (!key) { mensaje.textContent = "Pega la key antes de guardar."; return; }
  try {
    var datos = await api("POST", "/api/ajustes/key", { proveedor: nombre, key: key });
    campo.value = "";
    pintar(datos.key);
    mensaje.textContent = "Key guardada.";
    refrescarArranque().catch(function () { /* se reintenta al cerrar Ajustes */ });
  } catch (error) {
    mensaje.textContent = error.message;
  }
}

/* Borrar pide un segundo clic (sin dialogos del navegador). */
async function borrarKey(nombre, boton, mensaje, pintar) {
  if (!boton.dataset.confirmar) {
    boton.dataset.confirmar = "1";
    boton.textContent = "Confirmar borrado";
    boton.classList.add("peligro");
    mensaje.textContent = "Pulsa otra vez para borrar el archivo de la key. No se puede deshacer.";
    boton.temporizador = setTimeout(function () { restaurarBorrar(boton); }, 5000);
    return;
  }
  clearTimeout(boton.temporizador);
  restaurarBorrar(boton);
  try {
    var datos = await api("DELETE", "/api/ajustes/key/" + encodeURIComponent(nombre));
    pintar(datos.key);
    mensaje.textContent = "Key borrada.";
  } catch (error) {
    mensaje.textContent = error.message;
  }
}

function restaurarBorrar(boton) {
  delete boton.dataset.confirmar;
  boton.textContent = boton.classList.contains("aj-huerfana") ? "Borrar" : "Borrar key";
  boton.classList.remove("peligro");
}

function llenarSelectorProbar(selector, p) {
  var previo = selector.value;
  selector.textContent = "";
  ((p && p.modelos) || []).forEach(function (m) {
    var opcion = crear("option", m.nombre || m.id);
    opcion.value = m.id;
    selector.appendChild(opcion);
  });
  selector.value = previo;
  if (selector.value !== previo && selector.options.length) { selector.selectedIndex = 0; }
}

function seccionProbar(p) {
  var caja = crear("div", null, "aj-fila aj-probar");
  var modelo = campoAjustes("Modelo para probar", "select");
  llenarSelectorProbar(modelo.campo, p);

  var boton = botonAjustes("Probar conexion");
  var resultado = crear("p", "", "nota aj-resultado");
  resultado.setAttribute("role", "status");
  boton.addEventListener("click", async function () {
    boton.disabled = true;
    resultado.className = "nota aj-resultado";
    resultado.textContent = "Probando...";
    try {
      var datos = await api("POST", "/api/ajustes/probar",
        { proveedor: p.nombre, modelo: modelo.campo.value });
      resultado.textContent = datos.ok ? "OK: " + datos.mensaje : datos.error;
      resultado.classList.add(datos.ok ? "aj-ok" : "error");
    } catch (error) {
      resultado.textContent = error.message;
      resultado.classList.add("error");
    } finally {
      boton.disabled = false;
    }
  });
  caja.appendChild(modelo.caja);
  caja.appendChild(boton);
  caja.appendChild(resultado);
  return caja;
}
