"use strict";

/* Ajustes (06, seccion 4): dialogo con secciones (ajustes_nav.js). No
   hay un "Guardar" global: cada cambio se guarda en su momento. Las
   tarjetas de proveedor y de modelo tienen su propio Guardar/Cancelar
   (ajustes_prov.js) y los campos sueltos se autoguardan al cambiar.
   Todos los guardados pasan por una cola (uno a la vez) y cada uno
   parte del ultimo estado confirmado por el servidor
   (ajustesConfirmados) mas un solo cambio (aplicarCambioAjustes). */

var ajustesConfirmados = null;
var colaAjustes = Promise.resolve();
var ESPERA_TEXTO_AJUSTES = 800;

/* Campos sueltos con autoguardado: id del control y clave del cuerpo. */
var CAMPOS_SUELTOS = [
  { id: "aj-defecto", clave: "modelo_por_defecto", tipo: "defecto" },
  { id: "aj-timeout", clave: "api_timeout", tipo: "numero", min: 1, max: 3600, entero: false },
  { id: "aj-archivar", clave: "archivar_dias", tipo: "numero", min: 1, max: 3650, entero: true },
  { id: "aj-borrar", clave: "borrar_archivados_dias", tipo: "numero", min: 1, max: 3650, entero: true },
  { id: "aj-terminos", clave: "terminos", tipo: "lineas" },
  { id: "aj-usuario", clave: "usuario", tipo: "lineas" }
];

/* ------------------------------------------------------------------ */
/* Funciones puras (probadas con node)                                 */
/* ------------------------------------------------------------------ */

function vacioSiNulo(valor) { return valor === null || valor === undefined ? "" : valor; }

/* Modelo tal como viaja en POST /api/ajustes (nombres de la pagina). */
function modeloParaCuerpo(m) {
  return {
    id: m.id,
    nombre: m.nombre || m.id,
    razonamiento_mostrar: m.razonamiento_mostrar || "final",
    razonamiento_pedir: m.razonamiento_pedir || "defecto"
  };
}

/* Cuerpo de POST /api/ajustes con el estado confirmado (lo que devolvio
   el servidor, nombres de la pagina). No incluye keys. */
function cuerpoDesdeConfirmado(confirmado) {
  var c = confirmado || {};
  var defecto = c.modelo_por_defecto;
  return {
    proveedores: (c.proveedores || []).map(function (p) {
      return {
        nombre: p.nombre,
        tipo: p.tipo,
        baseURL: p.baseURL,
        modelos: (p.modelos || []).map(function (m) {
          return modeloParaCuerpo(m);
        }),
        max_tokens: vacioSiNulo(p.max_tokens),
        timeout: vacioSiNulo(p.timeout)
      };
    }),
    modelo_por_defecto: defecto && defecto.proveedor ?
      { proveedor: defecto.proveedor, modelo: defecto.modelo || "" } : null,
    api_timeout: vacioSiNulo(c.api_timeout),
    archivar_dias: vacioSiNulo(c.archivar_dias),
    borrar_archivados_dias: vacioSiNulo(c.borrar_archivados_dias),
    terminos: (c.terminos || []).slice(),
    usuario: (c.usuario || []).slice()
  };
}

function indiceProveedor(cuerpo, nombre) {
  for (var i = 0; i < cuerpo.proveedores.length; i += 1) {
    if (cuerpo.proveedores[i].nombre === nombre) { return i; }
  }
  return -1;
}

function indiceModelo(proveedor, id) {
  for (var i = 0; i < proveedor.modelos.length; i += 1) {
    if (proveedor.modelos[i].id === id) { return i; }
  }
  return -1;
}

/* Cada cambio modifica el cuerpo y devuelve un error ("" si no hay). */
var APLICAR_CAMBIO = {
  proveedor: function (cuerpo, cambio) {
    var d = cambio.datos;
    var datos = { nombre: d.nombre, tipo: d.tipo, baseURL: d.baseURL,
      max_tokens: d.max_tokens, timeout: d.timeout };
    if (!cambio.original) {
      datos.modelos = (d.modelos || []).slice();
      cuerpo.proveedores.push(datos);
      return "";
    }
    var i = indiceProveedor(cuerpo, cambio.original);
    if (i < 0) { return "Ese proveedor ya no esta guardado."; }
    datos.modelos = cuerpo.proveedores[i].modelos;
    cuerpo.proveedores[i] = datos;
    var defecto = cuerpo.modelo_por_defecto;
    if (defecto && defecto.proveedor === cambio.original) { defecto.proveedor = d.nombre; }
    return "";
  },
  "quitar-proveedor": function (cuerpo, cambio) {
    var i = indiceProveedor(cuerpo, cambio.nombre);
    if (i < 0) { return "Ese proveedor ya no esta guardado."; }
    cuerpo.proveedores.splice(i, 1);
    return "";
  },
  modelo: function (cuerpo, cambio) {
    var i = indiceProveedor(cuerpo, cambio.proveedor);
    if (i < 0) { return "Ese proveedor ya no esta guardado."; }
    var modelos = cuerpo.proveedores[i].modelos;
    var m = cambio.modelo;
    var nuevo = modeloParaCuerpo(m);
    if (!cambio.original) { modelos.push(nuevo); return ""; }
    var j = indiceModelo(cuerpo.proveedores[i], cambio.original);
    if (j < 0) { return "Ese modelo ya no esta guardado."; }
    modelos[j] = nuevo;
    var defecto = cuerpo.modelo_por_defecto;
    if (defecto && defecto.proveedor === cambio.proveedor && defecto.modelo === cambio.original) {
      defecto.modelo = m.id;
    }
    return "";
  },
  "quitar-modelo": function (cuerpo, cambio) {
    var i = indiceProveedor(cuerpo, cambio.proveedor);
    if (i < 0) { return "Ese proveedor ya no esta guardado."; }
    var p = cuerpo.proveedores[i];
    var j = indiceModelo(p, cambio.id);
    if (j < 0) { return "Ese modelo ya no esta guardado."; }
    if (p.modelos.length <= 1) { return TEXTO_UNICO_MODELO; }
    p.modelos.splice(j, 1);
    return "";
  },
  campo: function (cuerpo, cambio) {
    cuerpo[cambio.campo] = cambio.valor;
    return "";
  }
};

var TEXTO_UNICO_MODELO = "Es el unico modelo de este proveedor y cada proveedor necesita " +
  "al menos uno: agrega otro antes de quitarlo, o quita el proveedor.";

/* Si el modelo por defecto ya no existe en el cuerpo, lo deja en null
   (el servidor rechazaria el guardado) y devuelve el aviso a mostrar. */
function revisarDefecto(cuerpo) {
  var d = cuerpo.modelo_por_defecto;
  if (!d) { return ""; }
  var existe = cuerpo.proveedores.some(function (p) {
    return p.nombre === d.proveedor && p.modelos.some(function (m) { return m.id === d.modelo; });
  });
  if (existe) { return ""; }
  cuerpo.modelo_por_defecto = null;
  return "El modelo por defecto (" + d.proveedor + " / " + d.modelo + ") ya no esta " +
    "configurado: ahora se usa el primero de la lista.";
}

/* Estado confirmado + un cambio -> {cuerpo, aviso} o {error}. No
   modifica `confirmado`. */
function aplicarCambioAjustes(confirmado, cambio) {
  var cuerpo = cuerpoDesdeConfirmado(confirmado);
  var aplicar = APLICAR_CAMBIO[cambio && cambio.tipo];
  if (!aplicar) { return { error: "Cambio desconocido." }; }
  var error = aplicar(cuerpo, cambio);
  if (error) { return { error: error }; }
  return { cuerpo: cuerpo, aviso: revisarDefecto(cuerpo) };
}

function lineasDeTexto(texto) {
  return String(texto || "").split("\n")
    .map(function (t) { return t.trim(); }).filter(Boolean);
}

/* Valor de un campo suelto a partir de lo escrito: {valor} o {error}. */
function leerValorCampo(def, texto) {
  if (def.tipo === "lineas") { return { valor: lineasDeTexto(texto) }; }
  if (def.tipo === "defecto") {
    var corte = String(texto).indexOf("\u0000");
    if (!texto || corte < 0) { return { valor: null }; }
    return { valor: { proveedor: texto.slice(0, corte), modelo: texto.slice(corte + 1) } };
  }
  var limpio = String(texto || "").trim();
  var rango = "de " + def.min + " a " + def.max;
  if (!limpio) { return { error: "Escribe un numero " + rango + "." }; }
  if (!/^\d+(\.\d+)?$/.test(limpio)) { return { error: "Debe ser un numero " + rango + "." }; }
  var numero = Number(limpio);
  if (def.entero && Math.floor(numero) !== numero) {
    return { error: "Debe ser un numero entero " + rango + "." };
  }
  if (numero < def.min || numero > def.max) { return { error: "Fuera de rango (" + rango + ")." }; }
  return { valor: numero };
}

/* Valor confirmado de un campo suelto, comparable con leerValorCampo. */
function valorConfirmadoCampo(confirmado, def) {
  var valor = (confirmado || {})[def.clave];
  if (def.tipo === "lineas") { return (valor || []).slice(); }
  if (def.tipo === "defecto") {
    return valor && valor.proveedor ? { proveedor: valor.proveedor, modelo: valor.modelo || "" } : null;
  }
  return valor === null || valor === undefined || valor === "" ? null : Number(valor);
}

/* ------------------------------------------------------------------ */
/* Dialogo                                                             */
/* ------------------------------------------------------------------ */

function iniciarAjustes() {
  $("btn-ajustes").addEventListener("click", function () {
    abrirAjustes().catch(function (error) {
      $("error-envio").textContent = error.message;
    });
  });
  $("btn-aj-cerrar").addEventListener("click", intentarCerrarAjustes);
  $("btn-aj-cerrar-pie").addEventListener("click", intentarCerrarAjustes);
  $("btn-aj-seguir").addEventListener("click", seguirEditandoAjustes);
  $("btn-aj-descartar").addEventListener("click", descartarAjustes);
  $("dialog-ajustes").addEventListener("keydown", alPulsarEscAjustes);
  // Respaldo: un Esc que llegue como "cancel" con una tarjeta sin guardar no cierra.
  $("dialog-ajustes").addEventListener("cancel", function (evento) {
    if (hayCambiosAjustes()) { evento.preventDefault(); intentarCerrarAjustes(); }
  });
  iniciarNavAjustes();
  $("btn-aj-agregar-prov").addEventListener("click", agregarProveedor);
  $("aj-archivar").addEventListener("input", pintarNotaDias);
  $("aj-borrar").addEventListener("input", pintarNotaDias);
  CAMPOS_SUELTOS.forEach(cablearCampoSuelto);
  // Al cerrar (X, Esc o Cerrar) no queda ninguna key escrita en la pagina.
  $("dialog-ajustes").addEventListener("close", limpiarCamposKey);
}

async function abrirAjustes(destino) {
  var datos = await api("GET", "/api/ajustes");
  ajustesConfirmados = datos;
  pintarAjustes();
  $("aj-estado").textContent = "";
  $("aj-error").textContent = "";
  $("aj-descartar").hidden = true;
  seleccionarSeccion(destino && destino.seccion ? destino.seccion : seccionRecordada(), false);
  restaurarTamanoAjustes();
  $("dialog-ajustes").showModal();
  irADestinoAjustes(destino);
}

function limpiarCamposKey() {
  Array.prototype.forEach.call(
    document.querySelectorAll(".aj-key-campo"),
    function (campo) { campo.value = ""; }
  );
}

/* Pinta todo el dialogo con el estado confirmado. */
function pintarAjustes() {
  var c = ajustesConfirmados;
  pintarProveedores();
  $("aj-timeout").value = vacioSiNulo(c.api_timeout);
  $("aj-archivar").value = vacioSiNulo(c.archivar_dias);
  $("aj-borrar").value = vacioSiNulo(c.borrar_archivados_dias);
  pintarNotaDias();
  $("aj-terminos").value = (c.terminos || []).join("\n");
  $("aj-usuario").value = (c.usuario || []).join("\n");
  llenarDefectoAjustes();
  pintarHuerfanas(c.keys_huerfanas || []);
  CAMPOS_SUELTOS.forEach(function (def) { marcarCampo(def, "", ""); });
}

/* "Los chats sin actividad se archivan tras N dias; los archivados se
   borran tras M dias." con los valores escritos. */
function pintarNotaDias() {
  $("aj-n-archivar").textContent = $("aj-archivar").value.trim() || "7";
  $("aj-n-borrar").textContent = $("aj-borrar").value.trim() || "30";
}

/* Selector de modelo por defecto con los proveedores guardados. */
function llenarDefectoAjustes() {
  var selector = $("aj-defecto");
  var d = ajustesConfirmados && ajustesConfirmados.modelo_por_defecto;
  var elegido = d && d.proveedor ? d.proveedor + "\u0000" + (d.modelo || "") : "";
  selector.textContent = "";
  var ninguno = crear("option", "(el primero de la lista)");
  ninguno.value = "";
  selector.appendChild(ninguno);
  ((ajustesConfirmados && ajustesConfirmados.proveedores) || []).forEach(function (p) {
    (p.modelos || []).forEach(function (m) {
      var opcion = crear("option", p.nombre + " / " + (m.nombre || m.id));
      opcion.value = p.nombre + "\u0000" + m.id;
      selector.appendChild(opcion);
    });
  });
  selector.value = elegido;
  if (selector.value !== elegido) { selector.value = ""; }
}

function pintarHuerfanas(nombres) {
  var lista = $("aj-lista-huerfanas");
  lista.textContent = "";
  $("aj-huerfanas").hidden = !nombres.length;
  nombres.forEach(function (nombre) {
    var item = crear("li", null, "aj-fila-huerfana");
    item.appendChild(crear("span", "api_key_" + nombre + ".txt", "mono"));
    var boton = crear("button", "Borrar", "aj-huerfana");
    boton.type = "button";
    boton.setAttribute("aria-label", "Borrar la key guardada de " + nombre);
    var mensaje = crear("span", "", "nota");
    mensaje.setAttribute("role", "status");
    boton.addEventListener("click", function () {
      borrarKey(nombre, boton, mensaje, function () {
        boton.disabled = true;
        mensaje.textContent = "Key borrada.";
      });
    });
    item.appendChild(boton);
    item.appendChild(mensaje);
    lista.appendChild(item);
  });
}

/* ------------------------------------------------------------------ */
/* Cola de guardado                                                    */
/* ------------------------------------------------------------------ */

/* Encola un guardado. El cambio se aplica sobre el estado confirmado al
   momento de enviarse (no al encolarse), asi dos guardados seguidos no
   se pisan. Resuelve con {aviso} o rechaza con el error. */
function guardarCambioAjustes(cambio) {
  var tarea = colaAjustes.then(function () { return ejecutarGuardado(cambio); });
  colaAjustes = tarea.catch(function () { return null; });
  return tarea;
}

async function ejecutarGuardado(cambio) {
  var plan = aplicarCambioAjustes(ajustesConfirmados, cambio);
  if (plan.error) { throw new Error(plan.error); }
  var datos = await api("POST", "/api/ajustes", plan.cuerpo);
  ajustesConfirmados = datos.ajustes;
  llenarDefectoAjustes();
  pintarHuerfanas(ajustesConfirmados.keys_huerfanas || []);
  if (plan.aviso) { $("aj-estado").textContent = plan.aviso; }
  // Sin reiniciar: el selector de modelo de la zona de escritura se
  // rehace con los proveedores nuevos, conservando el modelo elegido y
  // el perfil del borrador (refrescarArranque).
  try { await refrescarArranque(); } catch (error) { $("aj-error").textContent = error.message; }
  return { aviso: plan.aviso };
}

/* ------------------------------------------------------------------ */
/* Autoguardado de campos sueltos                                      */
/* ------------------------------------------------------------------ */

function cablearCampoSuelto(def) {
  var campo = $(def.id);
  if (def.tipo === "lineas") {
    campo.addEventListener("input", function () {
      clearTimeout(def.temporizador);
      def.temporizador = setTimeout(function () { autoguardarCampo(def); }, ESPERA_TEXTO_AJUSTES);
    });
    campo.addEventListener("blur", function () { autoguardarCampo(def); });
    return;
  }
  campo.addEventListener("change", function () { autoguardarCampo(def); });
  if (def.tipo === "numero") {
    campo.addEventListener("input", function () {
      if (campo.getAttribute("aria-invalid")) { marcarCampo(def, "", ""); }
    });
  }
}

/* Guarda el campo si es valido y distinto de lo confirmado. Si no es
   valido marca el error y no guarda: lo guardado sigue siendo lo previo. */
function autoguardarCampo(def) {
  clearTimeout(def.temporizador);
  def.temporizador = null;
  var campo = $(def.id);
  var leido = leerValorCampo(def, campo.value);
  if (leido.error) { marcarCampo(def, "error", leido.error); return; }
  var confirmado = valorConfirmadoCampo(ajustesConfirmados, def);
  if (JSON.stringify(leido.valor) === JSON.stringify(confirmado) && !def.enviando) {
    if (campo.getAttribute("aria-invalid")) { marcarCampo(def, "", ""); }
    return;
  }
  if (JSON.stringify(leido.valor) === def.ultimoEnviado) { return; }
  def.ultimoEnviado = JSON.stringify(leido.valor);
  def.enviando = (def.enviando || 0) + 1;
  marcarCampo(def, "guardando", "Guardando...");
  guardarCambioAjustes({ tipo: "campo", campo: def.clave, valor: leido.valor }).then(function () {
    marcarCampo(def, "ok", "Guardado");
    // Las listas vuelven como las dejo el servidor (sin repetidos ni
    // comentarios), pero no mientras se sigue escribiendo.
    if (def.tipo === "lineas" && document.activeElement !== campo) {
      campo.value = (ajustesConfirmados[def.clave] || []).join("\n");
    }
  }, function (error) {
    marcarCampo(def, "error", error.message);
    // Un error que apunta a otro campo (raro: config editada a mano)
    // tambien sale en el pie y lleva a su seccion.
    var destino = seccionDeError(error.message);
    if (destino && destino.campo && destino.campo !== def.id) {
      $("aj-error").textContent = error.message;
      mostrarErrorEnSeccion(error.message);
    }
  }).then(function () {
    def.enviando -= 1;
    def.ultimoEnviado = null;
  });
}

/* Antes de cerrar: guarda lo escrito que aun no se guardo (textarea en
   espera o un numero sin salir del campo). */
function vaciarAutoguardado() {
  CAMPOS_SUELTOS.forEach(function (def) {
    if (def.tipo !== "defecto") { autoguardarCampo(def); }
  });
}

/* Indicador junto al campo: "guardando", "ok" (se desvanece), "error" o
   "" (limpio). El error tambien marca aria-invalid. */
function marcarCampo(def, tipo, texto) {
  var campo = $(def.id);
  var indicador = $(def.id + "-estado");
  clearTimeout(def.temporizadorIndicador);
  indicador.className = "aj-indicador" + (tipo ? " aj-indicador-" + tipo : "");
  indicador.textContent = texto;
  if (tipo === "error") { campo.setAttribute("aria-invalid", "true"); }
  else { campo.removeAttribute("aria-invalid"); }
  if (tipo !== "ok") { return; }
  def.temporizadorIndicador = setTimeout(function () {
    indicador.classList.add("aj-indicador-fuera");
    def.temporizadorIndicador = setTimeout(function () {
      indicador.className = "aj-indicador";
      indicador.textContent = "";
    }, 400);
  }, 1600);
}
