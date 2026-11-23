"use strict";

/* Adjuntar archivos o una carpeta del proyecto (etapa 10).
   La lectura es 100% en el navegador (File.text()): el servidor no recibe
   rutas ni lee el disco. Se listan los archivos soportados en un dialogo
   con casillas; cada archivo elegido queda como snippet (chip) cuyo nombre
   es el nombre base (sin carpetas) y que conserva el texto completo en
   memoria para poder elegir despues un rango de lineas (rangos.js). */

var adjFilas = []; // una por archivo listado en el dialogo de seleccion

function iniciarAdjuntos() {
  /* Un solo "+" con el menu de adjuntar (menu.js). */
  var menu = menuAcciones("adjuntar", [
    { texto: "Carpeta...", accion: function () { $("adj-input-carpeta").click(); } },
    { texto: "Archivos...", accion: function () {
      $("adj-input-archivos").accept = extensionesSoportadas().join(",");
      $("adj-input-archivos").click();
    } },
    { texto: "Snippet (pegar codigo)", accion: function () { abrirDialogoFragmento(null); } },
    { texto: "Imagen...", accion: function () { $("adj-input-imagenes").click(); } }
  ], { texto: "+", titulo: "Adjuntar carpeta, archivos, snippet o imagen",
       etiqueta: "Adjuntar", clase: "menu-adjuntar" });
  menu.querySelector(".boton-mas").id = "btn-mas-adjuntar";
  $("menu-adjuntar").appendChild(menu);
  iniciarImagenes();
  ["adj-input-archivos", "adj-input-carpeta"].forEach(function (id) {
    $(id).addEventListener("change", function () {
      var archivos = Array.prototype.slice.call($(id).files);
      $(id).value = ""; // permite volver a elegir lo mismo
      procesarArchivos(archivos).catch(function (error) {
        $("error-envio").textContent = error.message;
      });
    });
  });
  $("btn-adj-todos").addEventListener("click", function () { marcarTodos(true); });
  $("btn-adj-ninguno").addEventListener("click", function () { marcarTodos(false); });
  $("btn-adj-cancelar").addEventListener("click", cerrarDialogoAdjuntos);
  $("btn-adj-cerrar").addEventListener("click", cerrarDialogoAdjuntos);
  $("btn-adj-agregar").addEventListener("click", agregarSeleccionados);
  $("frag-desde").addEventListener("input", actualizarSegmentoDialogo);
  $("frag-hasta").addEventListener("input", actualizarSegmentoDialogo);
}

function cerrarDialogoAdjuntos() {
  var dialogo = $("dialog-adjuntos");
  if (dialogo.open) { dialogo.close(); }
}

/* ---- Clasificar y leer ---- */

function clasificarArchivos(archivos) {
  var res = { candidatos: [], ignorados: 0, noSoportados: 0 };
  archivos.forEach(function (archivo) {
    if (enCarpetaIgnorada(archivo.webkitRelativePath)) {
      res.ignorados += 1;
    } else if (!esExtensionSoportada(archivo.name)) {
      res.noSoportados += 1;
    } else {
      res.candidatos.push(archivo);
    }
  });
  return res;
}

async function leerArchivo(archivo) {
  var rel = archivo.webkitRelativePath || "";
  var partes = rel.split("/");
  partes.pop();
  var fila = {
    nombre: nombreBase(archivo.name),
    ubicacion: partes.join("/"), // solo se muestra en esta pagina
    texto: "", lineas: null, bytes: archivo.size,
    marcado: false, bloqueo: "", aviso: "", nodos: null
  };
  if (archivo.size > LIMITES_ADJUNTOS.maxBytesTotal) {
    fila.bloqueo = "Supera el tope total de " +
      formatearTamano(LIMITES_ADJUNTOS.maxBytesTotal) + ".";
    return fila;
  }
  try {
    fila.texto = normalizarSaltos(await archivo.text());
  } catch (error) {
    fila.bloqueo = "No se pudo leer el archivo.";
    return fila;
  }
  if (fila.texto.indexOf("\u0000") !== -1) {
    fila.bloqueo = "No parece un archivo de texto.";
    fila.texto = "";
    return fila;
  }
  fila.lineas = contarLineas(fila.texto);
  return fila;
}

function calcularAvisos(filas) {
  var conteo = {};
  filas.forEach(function (fila) {
    var clave = fila.nombre.toLowerCase();
    conteo[clave] = (conteo[clave] || 0) + 1;
  });
  filas.forEach(function (fila) {
    var avisos = [];
    var grande = fila.lineas > LIMITES_ADJUNTOS.avisoLineas ||
      fila.bytes > LIMITES_ADJUNTOS.avisoBytes;
    if (grande && !fila.bloqueo) {
      avisos.push("Archivo grande (mas de " + LIMITES_ADJUNTOS.avisoLineas +
        " lineas o " + formatearTamano(LIMITES_ADJUNTOS.avisoBytes) +
        "): desmarcado. Si lo marcas, luego puedes elegir un rango de lineas.");
    }
    if (conteo[fila.nombre.toLowerCase()] > 1) {
      avisos.push("Hay otro archivo con este nombre en otra carpeta: " +
        "marca solo uno o renombralos.");
    }
    fila.aviso = fila.bloqueo ? fila.bloqueo : avisos.join(" ");
    fila.marcado = !grande && !fila.bloqueo;
  });
}

async function procesarArchivos(archivos) {
  $("error-envio").textContent = "";
  if (!archivos.length) { return; }
  var res = clasificarArchivos(archivos);
  var exts = extensionesSoportadas().join(", ");
  if (!res.candidatos.length) {
    $("error-envio").textContent = "No hay archivos soportados (" + exts +
      ") entre los " + archivos.length + " elegidos.";
    return;
  }
  if (res.candidatos.length > LIMITES_ADJUNTOS.maxCandidatos) {
    $("error-envio").textContent = "Hay " + res.candidatos.length +
      " archivos soportados: demasiados para listar (maximo " +
      LIMITES_ADJUNTOS.maxCandidatos + "). Elige una subcarpeta.";
    return;
  }
  var filas = await Promise.all(res.candidatos.map(leerArchivo));
  filas.sort(function (a, b) {
    return a.nombre.toLowerCase().localeCompare(b.nombre.toLowerCase()) ||
      a.ubicacion.localeCompare(b.ubicacion);
  });
  calcularAvisos(filas);
  abrirDialogoAdjuntos(filas, res, archivos.length, exts);
}

/* ---- Dialogo de seleccion ---- */

function abrirDialogoAdjuntos(filas, res, total, exts) {
  adjFilas = filas;
  $("adj-resumen").textContent = "Elegidos: " + total + ". Soportados (" +
    exts + "): " + filas.length + ". Otras extensiones: " + res.noSoportados +
    ". Ignorados por carpeta (" + CARPETAS_IGNORADAS.join("/, ") + "/): " +
    res.ignorados + ".";
  var conUbicacion = filas.some(function (fila) { return fila.ubicacion; });
  $("adj-col-ubicacion").hidden = !conUbicacion;
  var cuerpo = $("adj-cuerpo");
  cuerpo.textContent = "";
  filas.forEach(function (fila, i) {
    cuerpo.appendChild(crearFila(fila, i, conUbicacion));
  });
  $("error-adj").textContent = "";
  evaluarSeleccion();
  $("dialog-adjuntos").showModal();
  filas[0].nodos.check.focus();
}

function crearFila(fila, i, conUbicacion) {
  var tr = document.createElement("tr");
  var celda = function () { var td = document.createElement("td"); tr.appendChild(td); return td; };
  var check = document.createElement("input");
  check.type = "checkbox";
  check.checked = fila.marcado;
  check.disabled = !!fila.bloqueo;
  check.setAttribute("aria-label", "Incluir el archivo " + (i + 1) + ": " + fila.nombre);
  check.addEventListener("change", function () {
    fila.marcado = check.checked;
    evaluarSeleccion();
  });
  celda().appendChild(check);
  var entrada = document.createElement("input");
  entrada.type = "text";
  entrada.value = fila.nombre;
  entrada.spellcheck = false;
  entrada.disabled = !!fila.bloqueo;
  entrada.setAttribute("aria-label", "Nombre en el envio del archivo " + (i + 1));
  entrada.addEventListener("input", function () {
    fila.nombre = entrada.value;
    evaluarSeleccion();
  });
  celda().appendChild(entrada);
  celda().textContent = fila.lineas === null ? "-" : String(fila.lineas);
  celda().textContent = formatearTamano(fila.bytes);
  if (conUbicacion) { celda().textContent = fila.ubicacion || "-"; }
  var avisos = celda();
  var aviso = crear("span", fila.aviso, "aviso");
  var error = crear("span", "", "error");
  avisos.appendChild(aviso);
  avisos.appendChild(document.createTextNode(" "));
  avisos.appendChild(error);
  fila.nodos = { check: check, entrada: entrada, error: error };
  return tr;
}

function marcarTodos(valor) {
  adjFilas.forEach(function (fila) {
    if (fila.bloqueo) { return; }
    fila.marcado = valor;
    fila.nodos.check.checked = valor;
  });
  evaluarSeleccion();
}

/* Error de nombre de una fila marcada, o "". `usados` cuenta los nombres
   de las filas marcadas. */
function errorDeNombre(fila, usados) {
  var nombre = fila.nombre.trim();
  if (!nombre) { return "Escribe un nombre."; }
  if (/[\\\/]/.test(nombre)) { return "El nombre no puede incluir carpetas."; }
  if (!esExtensionSoportada(nombre)) {
    return "Extension no soportada (" + extensionesSoportadas().join(", ") + ").";
  }
  if (usados[nombre.toLowerCase()] > 1) {
    return "Nombre repetido entre los archivos marcados: renombra o desmarca uno.";
  }
  if (fragmentoConNombre(nombre, null)) {
    return "Ya hay un snippet con este nombre en el envio: renombra o desmarca.";
  }
  return "";
}

/* Revisa nombres y topes, pinta los errores y habilita "Agregar". */
function evaluarSeleccion() {
  var marcadas = adjFilas.filter(function (fila) { return fila.marcado; });
  var usados = {};
  marcadas.forEach(function (fila) {
    var clave = fila.nombre.trim().toLowerCase();
    usados[clave] = (usados[clave] || 0) + 1;
  });
  var hayError = false;
  adjFilas.forEach(function (fila) {
    var texto = fila.marcado ? errorDeNombre(fila, usados) : "";
    fila.nodos.error.textContent = texto;
    hayError = hayError || !!texto;
  });
  var bytes = marcadas.reduce(function (suma, fila) { return suma + fila.bytes; }, 0);
  estado.fragmentos.forEach(function (frag) { bytes += (frag.code || "").length; });
  var cantidad = marcadas.length + estado.fragmentos.length;
  var mensaje = "Marcados: " + marcadas.length + ". En el envio quedarian " +
    cantidad + " de " + LIMITES_ADJUNTOS.maxArchivos + " snippets y " +
    formatearTamano(bytes) + " de " + formatearTamano(LIMITES_ADJUNTOS.maxBytesTotal) + ".";
  var bloqueo = "";
  if (!marcadas.length) { bloqueo = "Marca al menos un archivo."; }
  else if (cantidad > LIMITES_ADJUNTOS.maxArchivos) {
    bloqueo = "Demasiados snippets: el maximo es " + LIMITES_ADJUNTOS.maxArchivos +
      ". Desmarca archivos.";
  } else if (bytes > LIMITES_ADJUNTOS.maxBytesTotal) {
    bloqueo = "Demasiado texto: el maximo es " +
      formatearTamano(LIMITES_ADJUNTOS.maxBytesTotal) + ". Desmarca archivos.";
  } else if (hayError) { bloqueo = "Corrige los nombres marcados en rojo."; }
  $("adj-estado").textContent = mensaje + (bloqueo ? " " + bloqueo : "");
  $("btn-adj-agregar").disabled = !!bloqueo;
  return !bloqueo;
}

function agregarSeleccionados() {
  if (!evaluarSeleccion()) { return; }
  adjFilas.filter(function (fila) { return fila.marcado; }).forEach(function (fila) {
    estado.fragmentos.push({
      filename: fila.nombre.trim(),
      label: "",
      code: fila.texto,
      mode: "auto",
      completo: fila.texto, // solo en memoria; al servidor viaja code
      desde: null,
      hasta: null
    });
  });
  adjFilas = [];
  cerrarDialogoAdjuntos();
  renderFragmentos();
}
