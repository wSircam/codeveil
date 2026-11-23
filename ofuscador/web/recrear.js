"use strict";

/* "Recrear contexto" (chats api, 06 seccion 4 y 10 seccion 7): dialogo
   propio que explica que se reenvia; si el servidor responde con fugas,
   el dialogo vuelve a abrirse con la lista y la casilla "Entiendo el
   riesgo" para forzar. Una falla de ida y vuelta nunca se puede forzar
   (el servidor responde 400 y el error queda en la burbuja). */

async function reconstruir() {
  $("error-envio").textContent = "";
  if (!estado.chat || estado.chat.mode !== "api" || faltanModelos()) { return; }
  abrirDialogoRecrear(null);
}

/* datos: respuesta de /reconstruir con fugas, o null para la primera vez. */
function abrirDialogoRecrear(datos) {
  var errores = (datos && datos.report && datos.report.errors) || [];
  var lista = $("recrear-errores");
  lista.textContent = "";
  errores.forEach(function (mensaje) { lista.appendChild(crear("li", mensaje, "error")); });
  $("recrear-fugas").hidden = !errores.length;
  // "Incluir un resumen": marcada al abrir; al reabrir por fugas queda
  // lo que se eligio.
  if (!datos) { $("recrear-resumen").checked = true; }
  var casilla = $("recrear-riesgo");
  var confirmar = $("btn-recrear-confirmar");
  casilla.checked = false;
  confirmar.disabled = errores.length > 0;
  confirmar.textContent = errores.length ? "Recrear igual" : "Recrear contexto";
  casilla.onchange = function () { confirmar.disabled = !casilla.checked; };
  $("dialog-recrear").showModal();
  (errores.length ? casilla : $("btn-recrear-cancelar")).focus();
}

function cerrarDialogoRecrear() {
  var dialogo = $("dialog-recrear");
  if (dialogo.open) { dialogo.close(); }
}

async function confirmarRecrear() {
  var forzar = !$("recrear-fugas").hidden && $("recrear-riesgo").checked;
  var resumen = $("recrear-resumen").checked;
  cerrarDialogoRecrear();
  estado.ultimoEnvio = {
    message: $("mensaje").value, fragments: fragmentosPayload(), resumen: resumen
  };
  // enviar() pinta la burbuja antes de su primer await: se ajusta su estado.
  var envio = enviar(forzar, null, "reconstruir");
  if (resumen && burbujaPendiente) {
    burbujaPendiente.estado.textContent = "resumiendo la conversacion y enviando...";
  }
  await envio;
}

/* Resumen usado en un "Recrear contexto" con resumen (linea de tiempo):
   plegado, restaurado (nombres reales) y con el markdown seguro de las
   respuestas (renderSegmentos, markdown.js). null si el turno no tiene. */
function detallesResumen(turno) {
  if (!turno.resumen_contexto) { return null; }
  var det = crear("details", "", "resumen-contexto");
  var tokens = turno.tokens_resumen;
  det.appendChild(crear("summary", "Resumen usado" +
    (tokens ? " (tokens: " + textoTokens(tokens) + ")" : "")));
  var cuerpo = crear("div", "", "resumen-contexto-cuerpo");
  renderSegmentos(cuerpo, turno.resumen_segmentos ||
    [{ tipo: "texto", text: turno.resumen_contexto }]);
  det.appendChild(cuerpo);
  return det;
}

function iniciarRecrear() {
  $("btn-recrear-confirmar").addEventListener("click", function () {
    confirmarRecrear().catch(function (error) { $("error-envio").textContent = error.message; });
  });
  $("btn-recrear-cancelar").addEventListener("click", cerrarDialogoRecrear);
  $("btn-recrear-cerrar").addEventListener("click", cerrarDialogoRecrear);
}
