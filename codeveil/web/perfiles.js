"use strict";

/* Perfiles de chat (Android: Kotlin + XML; iOS: Swift). El perfil se elige
   en el chat en borrador (selector del encabezado), queda fijo al crearse
   el chat en el primer envio y no cambia. Decide que extensiones aceptan el dialogo
   de snippets, el filtro de "Adjuntar archivos/carpeta" y la validacion al
   guardar un snippet: las del perfil del chat abierto o, sin chat abierto,
   las del perfil por defecto. Los datos salen de /api/config (perfiles,
   perfil_por_defecto). */

function perfilesConfig() {
  return (estado.config && estado.config.perfiles) || [];
}

function perfilPorId(id) {
  var hallado = null;
  perfilesConfig().forEach(function (perfil) {
    if (perfil.id === id) { hallado = perfil; }
  });
  return hallado;
}

/* Perfil del chat abierto, o el por defecto si no hay chat abierto. */
function perfilActivo() {
  var defecto = estado.config && estado.config.perfil_por_defecto;
  var id = (estado.chat && estado.chat.perfil) || defecto;
  return perfilPorId(id) || perfilPorId(defecto) || perfilesConfig()[0] || null;
}

/* Cuantas veces se usa cada extension en el chat abierto: bloques no
   borrados y snippets pendientes. Sin chat abierto, solo los pendientes. */
function usoPorExtension() {
  var uso = {};
  function contar(nombre) {
    var ext = extensionDe(nombre);
    if (ext) { uso[ext] = (uso[ext] || 0) + 1; }
  }
  ((estado.chat && estado.chat.blocks) || []).forEach(function (bloque) {
    if (!bloque.deleted) { contar(bloque.filename_real); }
  });
  (estado.fragmentos || []).forEach(function (frag) { contar(frag.filename); });
  return uso;
}

/* Ordena extensiones de mayor a menor uso; el empate conserva el orden
   del perfil (sort estable). No modifica la lista recibida. */
function ordenarPorUso(extensiones, uso) {
  var indexadas = extensiones.map(function (ext, i) { return { ext: ext, i: i }; });
  indexadas.sort(function (a, b) {
    return ((uso[b.ext] || 0) - (uso[a.ext] || 0)) || (a.i - b.i);
  });
  return indexadas.map(function (x) { return x.ext; });
}

/* Extensiones que admite el perfil activo (con punto, en minusculas),
   las mas usadas en el chat primero. */
function extensionesSoportadas() {
  var perfil = perfilActivo();
  var lista = perfil ? (perfil.extensiones || []).slice() : [];
  if (!lista.length) { lista = [".kt", ".kts"]; }
  return ordenarPorUso(lista, usoPorExtension());
}

/* Nombre visible del perfil y una version corta para la lista de chats. */
function nombrePerfil(id) {
  var perfil = perfilPorId(id);
  return perfil ? perfil.nombre : (id || "");
}

function nombreCortoPerfil(id) {
  var nombre = nombrePerfil(id);
  var corte = nombre.indexOf(" (");
  return corte > 0 ? nombre.slice(0, corte) : nombre;
}

/* Insignia discreta con el perfil (lista de chats y encabezado). */
function insigniaPerfil(id, corta) {
  var insignia = crear("span", corta ? nombreCortoPerfil(id) : nombrePerfil(id), "insignia");
  insignia.title = "Perfil: " + nombrePerfil(id);
  return insignia;
}

/* Opciones del selector de perfil del chat en borrador (encabezado). */
function llenarSelectorPerfil() {
  var selector = $("borrador-perfil");
  selector.textContent = "";
  perfilesConfig().forEach(function (perfil) {
    var opcion = crear("option", perfil.nombre);
    opcion.value = perfil.id;
    selector.appendChild(opcion);
  });
  var defecto = estado.config && estado.config.perfil_por_defecto;
  if (defecto && perfilPorId(defecto)) { selector.value = defecto; }
}

/* Al abrir un chat: los snippets pendientes que su perfil no admite se
   quitan de la zona de escritura y se avisa cuales (no se pueden enviar). */
function ajustarFragmentosAlPerfil() {
  var permitidas = extensionesSoportadas();
  var quitados = [];
  estado.fragmentos = estado.fragmentos.filter(function (frag) {
    var ok = permitidas.indexOf(extensionDe(frag.filename)) >= 0;
    if (!ok) { quitados.push(frag.filename); }
    return ok;
  });
  $("aviso-perfil").textContent = quitados.length ?
    "Este chat es " + nombrePerfil(estado.chat && estado.chat.perfil) +
    ": se quitaron los snippets " + quitados.join(", ") + "." : "";
}
