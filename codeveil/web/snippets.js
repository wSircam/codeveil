"use strict";

/* Snippets: chips de fragmentos y dialogo flotante de edicion.
   Cada chip es un adjunto; al pulsarlo se reabre el dialogo con su
   contenido. El dialogo sirve tanto para crear como para editar.
   Un snippet cuyo nombre de archivo ya esta en el envio se fusiona
   con el existente: un solo bloque por archivo. Los snippets adjuntados
   desde archivos (rangos.js, adjuntos.js) ademas guardan el texto completo
   en frag.completo y un rango de lineas (frag.desde / frag.hasta). */

var fragEditando = null; // referencia al fragmento en edicion, o null si es nuevo

/* extensionesSoportadas() vive en perfiles.js: las del perfil del chat. */

function extensionDe(nombre) {
  var punto = (nombre || "").lastIndexOf(".");
  return punto > 0 ? nombre.slice(punto).toLowerCase() : "";
}

function llenarSelectorTipo(nombre) {
  var selector = $("frag-tipo");
  var extensiones = extensionesSoportadas();
  selector.textContent = "";
  extensiones.forEach(function (ext) {
    var opcion = crear("option", ext);
    opcion.value = ext;
    selector.appendChild(opcion);
  });
  var actual = extensionDe(nombre);
  selector.value = extensiones.indexOf(actual) >= 0 ? actual : extensiones[0];
}

function abrirDialogoFragmento(frag) {
  fragEditando = frag || null;
  llenarSelectorTipo(frag ? frag.filename : "");
  $("error-frag").textContent = "";
  if (frag) {
    $("dialogo-titulo").textContent = "Editar snippet";
    $("btn-frag-listo").textContent = "Guardar";
    $("btn-frag-quitar").hidden = false;
    $("frag-nombre").value = frag.filename || "";
    $("frag-codigo").value = frag.code || "";
  } else {
    $("dialogo-titulo").textContent = "Nuevo snippet";
    $("btn-frag-listo").textContent = "Agregar snippet";
    $("btn-frag-quitar").hidden = true;
    $("frag-nombre").value = "";
    $("frag-codigo").value = "";
  }
  prepararRangoDialogo(frag);
  $("dialog-fragmento").showModal();
  $("frag-nombre").focus();
}

function cerrarDialogoFragmento() {
  var dialogo = $("dialog-fragmento");
  if (dialogo.open) { dialogo.close(); }
  fragEditando = null;
}

function guardarFragmento() {
  var nombre = $("frag-nombre").value.trim();
  var codigo = $("frag-codigo").value;
  if (!nombre) {
    $("error-frag").textContent = "Escribe el nombre del archivo.";
    $("frag-nombre").focus();
    return;
  }
  var nombreFinal = nombre.indexOf(".") > 0 ?
    nombre : nombre + $("frag-tipo").value;
  // Solo las extensiones del perfil del chat: otra no se puede enviar.
  if (extensionesSoportadas().indexOf(extensionDe(nombreFinal)) < 0) {
    $("error-frag").textContent =
      "Solo se admiten archivos " + extensionesSoportadas().join(", ") + ".";
    $("frag-nombre").focus();
    return;
  }
  var rango = null;
  if (fragEditando && esAdjunto(fragEditando)) {
    rango = leerRangoDialogo(fragEditando);
    if (rango.error) {
      $("error-frag").textContent = rango.error;
      return;
    }
  }
  if (fragEditando) {
    if (fragmentoConNombre(nombreFinal, fragEditando)) {
      $("error-frag").textContent =
        "Ya hay otro snippet con ese nombre: usa otro nombre o quita uno.";
      $("frag-nombre").focus();
      return;
    }
    fragEditando.filename = nombreFinal;
    if (rango) { aplicarRango(fragEditando, rango); } else { fragEditando.code = codigo; }
  } else {
    var existente = fragmentoConNombre(nombreFinal, null);
    if (existente) {
      // Mismo archivo: se anexa al contenido existente en un solo bloque.
      existente.code = existente.code ?
        existente.code + "\n\n" + codigo : codigo;
      // Pasa a ser texto fijo: ya no tiene sentido un rango sobre el original.
      delete existente.completo;
      delete existente.desde;
      delete existente.hasta;
    } else {
      estado.fragmentos.push({
        filename: nombreFinal,
        label: "",
        code: codigo,
        mode: "auto"
      });
    }
  }
  cerrarDialogoFragmento();
  renderFragmentos();
}

// Fragmento del envio con ese nombre de archivo (sin distinguir mayusculas).
function fragmentoConNombre(nombre, excepto) {
  var hallado = null;
  estado.fragmentos.forEach(function (frag) {
    if (frag !== excepto &&
        frag.filename.toLowerCase() === nombre.toLowerCase()) {
      hallado = frag;
    }
  });
  return hallado;
}

/* Chips en pantalla por fragmento: solo los nuevos se animan al entrar y
   el que se quita se anima al salir antes de redibujar. */
var chipsPorFragmento = new Map();

function quitarFragmento(frag) {
  var indice = estado.fragmentos.indexOf(frag);
  var teniaFoco = document.activeElement &&
    $("contenedor-fragmentos").contains(document.activeElement);
  estado.fragmentos = estado.fragmentos.filter(function (otro) { return otro !== frag; });
  cerrarDialogoFragmento();
  var chip = chipsPorFragmento.get(frag);
  var terminar = function () {
    renderFragmentos();
    if (teniaFoco) { enfocarChipCercano(indice); }
  };
  if (!chip || !chip.isConnected || movimientoReducido()) { terminar(); return; }
  chip.classList.add("chip-saliendo");
  var hecho = false;
  var una = function () { if (!hecho) { hecho = true; terminar(); } };
  chip.addEventListener("animationend", una);
  setTimeout(una, 250); // por si la animacion no corre
}

/* Tras quitar con el boton X, el foco pasa al chip vecino o a Anadir. */
function enfocarChipCercano(indice) {
  var botones = $("contenedor-fragmentos").querySelectorAll(".chip-abrir");
  if (botones.length) {
    botones[Math.min(indice, botones.length - 1)].focus();
  } else {
    $("btn-mas-adjuntar").focus();
  }
}

function renderFragmentos() {
  var contenedor = $("contenedor-fragmentos");
  contenedor.textContent = "";
  var previos = chipsPorFragmento;
  chipsPorFragmento = new Map();
  estado.fragmentos.forEach(function (frag) {
    var chip = crear("div", "", "chip-snippet");
    if (!previos.has(frag)) { chip.classList.add("chip-nuevo"); }
    chipsPorFragmento.set(frag, chip);
    var abrir = crear("button", "", "chip-abrir");
    abrir.type = "button";
    abrir.appendChild(crear("span", frag.filename || "", "chip-nombre"));
    abrir.appendChild(crear("span", detalleChip(frag), "chip-detalle"));
    abrir.addEventListener("click", function () { abrirDialogoFragmento(frag); });
    chip.appendChild(abrir);
    var quitar = crear("button", "X", "chip-quitar");
    quitar.type = "button";
    quitar.setAttribute("aria-label",
      "Quitar el snippet " + (frag.filename || ""));
    quitar.addEventListener("click", function () { quitarFragmento(frag); });
    chip.appendChild(quitar);
    contenedor.appendChild(chip);
  });
  renderImagenes(contenedor);
  if (!estado.fragmentos.length && !estado.imagenes.length) {
    contenedor.appendChild(crear("p",
      "Sin adjuntos: usa el boton + (carpeta, archivo, snippet o imagen) o pega una imagen con Ctrl+V.", "nota"));
  }
}
