"use strict";

/* Respuesta en vivo para modelos con "Razonamiento: mostrar" en vivo
   (06, seccion 4). El servidor responde NDJSON (una linea JSON por
   evento): "razonamiento" y "texto" ya restaurados ({mas} agrega, {todo}
   reemplaza) y al final "fin" con el mismo resultado que /enviar, o
   "error". Mientras llega se pinta una respuesta provisional bajo el
   mensaje enviado (texto plano); al terminar, abrirChat la reemplaza por
   el turno real (markdown y codigo). Sin soporte de streaming en el
   navegador o en el servidor se usa el envio normal. */

var CORTE_EN_VIVO = "se corto la conexion antes de terminar; abre el chat de nuevo " +
  "para ver si la respuesta se guardo antes de reintentar";

/* Datos del modelo elegido ({proveedor, modelo}; sin eleccion, el por
   defecto) en la config de la pagina, o null. */
function datosModelo(elegido) {
  var config = estado.config || {};
  var buscado = elegido && elegido.proveedor ? elegido : (config.modelo_por_defecto || {});
  var proveedor = (config.proveedores || []).filter(function (p) {
    return p.nombre === buscado.proveedor;
  })[0];
  if (!proveedor) { return null; }
  return (proveedor.modelos || []).filter(function (m) { return m.id === buscado.modelo; })[0] || null;
}

function modeloEnVivo(elegido) {
  var modelo = datosModelo(elegido);
  return !!modelo && modelo.razonamiento_mostrar === "vivo";
}

/* fetch con cuerpo legible por partes (ReadableStream) y TextDecoder. */
function soportaEnVivo() {
  return typeof window.ReadableStream === "function" &&
    typeof window.TextDecoder === "function" &&
    typeof window.Response === "function" && "body" in window.Response.prototype;
}

/* Lineas completas de un buffer NDJSON y lo que sobra (pura). */
function partirLineas(buffer) {
  var partes = buffer.split("\n");
  var resto = partes.pop();
  return { lineas: partes.filter(function (l) { return l.trim(); }), resto: resto };
}

/* Texto acumulado tras un evento {mas} o {todo} (pura). */
function aplicarEvento(actual, evento) {
  if (typeof evento.todo === "string") { return evento.todo; }
  return actual + (typeof evento.mas === "string" ? evento.mas : "");
}

/* POST en vivo: llama alEvento por cada razonamiento/texto y devuelve el
   resultado del evento "fin". Si el servidor contesta JSON comun (por
   ejemplo un error antes de empezar), se trata como api(). */
async function apiEnVivo(ruta, cuerpo, alEvento) {
  var respuesta = await fetch(ruta + "?stream=1", {
    method: "POST",
    headers: { "X-Token": token(), "Content-Type": "application/json" },
    body: JSON.stringify(cuerpo)
  });
  var tipo = respuesta.headers.get("Content-Type") || "";
  if (tipo.indexOf("application/x-ndjson") < 0 || !respuesta.body) {
    var texto = await respuesta.text();
    var datos = {};
    if (texto) { try { datos = JSON.parse(texto); } catch (e) { datos = {}; } }
    if (!respuesta.ok) { throw new Error(datos.error || "error " + respuesta.status); }
    return datos;
  }
  return leerEventos(respuesta.body.getReader(), alEvento);
}

async function leerEventos(lector, alEvento) {
  var decodificador = new TextDecoder();
  var resto = "";
  var fin = null;
  var procesar = function (linea) {
    var evento;
    try { evento = JSON.parse(linea); } catch (e) { return; }
    if (evento.evento === "fin") { fin = evento.resultado || {}; }
    else if (evento.evento === "error") { throw new Error(evento.error || "error interno"); }
    else { alEvento(evento); }
  };
  for (;;) {
    var paso = await lector.read();
    if (paso.done) { break; }
    var partes = partirLineas(resto + decodificador.decode(paso.value, { stream: true }));
    resto = partes.resto;
    partes.lineas.forEach(procesar);
  }
  resto += decodificador.decode();
  if (resto.trim()) { procesar(resto); }
  if (!fin) { throw new Error(CORTE_EN_VIVO); }
  return fin;
}

/* ------------------------------------------------------------------ */
/* Respuesta provisional en la linea de tiempo                          */
/* ------------------------------------------------------------------ */

var respuestaEnVivo = null;

function mostrarEnVivo(modelo) {
  quitarEnVivo();
  var articulo = crear("article", "", "turno turno-respuesta turno-envivo");
  articulo.setAttribute("aria-busy", "true");
  articulo.appendChild(crear("p", "Respuesta en curso" + (modelo ? " - " + modelo : ""), "marca-turno"));
  var plegable = crear("details", "", "razonamiento razonamiento-envivo");
  plegable.open = true;
  plegable.hidden = true;
  var resumen = crear("summary", "Razonando...");
  var pre = crear("pre", "", "razonamiento-texto");
  plegable.appendChild(resumen);
  plegable.appendChild(pre);
  var texto = crear("div", "", "texto-turno texto-envivo");
  articulo.appendChild(plegable);
  articulo.appendChild(texto);
  $("linea-tiempo").appendChild(articulo);
  var r = { articulo: articulo, plegable: plegable, resumen: resumen, pre: pre, texto: texto,
    razon: "", cuerpo: "", tocado: false };
  // Si el usuario abre o cierra el razonamiento, se respeta su eleccion
  // (el click del summary tambien llega con Enter o Espacio).
  resumen.addEventListener("click", function () { r.tocado = true; });
  respuestaEnVivo = r;
}

/* true si el nodo esta (casi) al final de su scroll: solo entonces se
   sigue el texto que llega; si el usuario subio, no se lo mueve. */
function cercaDelFinal(nodo) {
  return !!nodo && nodo.scrollHeight - nodo.scrollTop - nodo.clientHeight < 48;
}

function eventoEnVivo(evento) {
  var r = respuestaEnVivo;
  if (!r) { return; }
  var zona = document.querySelector(".zona-centro");
  var seguir = cercaDelFinal(zona);
  if (burbujaPendiente) { burbujaPendiente.estado.textContent = "respondiendo..."; }
  if (evento.evento === "razonamiento") {
    var seguirPre = cercaDelFinal(r.pre);
    r.razon = aplicarEvento(r.razon, evento);
    r.pre.textContent = r.razon;
    r.plegable.hidden = !r.razon;
    if (seguirPre) { r.pre.scrollTop = r.pre.scrollHeight; }
  } else if (evento.evento === "texto") {
    r.cuerpo = aplicarEvento(r.cuerpo, evento);
    r.texto.textContent = r.cuerpo;
    if (r.cuerpo && r.resumen.textContent !== "Razonamiento del modelo") {
      r.resumen.textContent = "Razonamiento del modelo";
      if (!r.tocado) { r.plegable.open = false; }
    }
  }
  if (seguir) { zona.scrollTop = zona.scrollHeight; }
}

function quitarEnVivo() {
  if (respuestaEnVivo && respuestaEnVivo.articulo.parentNode) {
    respuestaEnVivo.articulo.remove();
  }
  respuestaEnVivo = null;
}
