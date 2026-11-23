"use strict";

/* Menu de acciones "..." (boton con menu emergente) para cada chat de la
   lista (06, seccion 4). Teclado: Enter, Espacio o flechas lo abren;
   flechas, Inicio y Fin recorren; Esc lo cierra y devuelve el foco al
   boton; Tab o un clic fuera lo cierran. */

var menuAbierto = null;

/* opciones: [{texto, accion, peligro}]. `extra` (optional) customizes the
   trigger button: {text, title, label, className} (e.g. the attach "+"). */
function menuAcciones(nombre, opciones, extra) {
  extra = extra || {};
  var envoltura = crear("div", "", "menu-acciones" + (extra.className ? " " + extra.className : ""));
  var disparador = crear("button", extra.text || "...", "boton-icono boton-mas");
  disparador.type = "button";
  disparador.title = extra.title || "Acciones del chat";
  disparador.setAttribute("aria-label", extra.label || "Acciones del chat " + nombre);
  disparador.setAttribute("aria-haspopup", "menu");
  disparador.setAttribute("aria-expanded", "false");
  var lista = crear("div", "", "menu-emergente");
  lista.setAttribute("role", "menu");
  lista.hidden = true;
  var menu = { envoltura: envoltura, disparador: disparador, lista: lista };
  opciones.forEach(function (opcion) {
    var item = crear("button", opcion.texto, opcion.peligro ? "item-peligro" : null);
    item.type = "button";
    item.tabIndex = -1;
    item.setAttribute("role", "menuitem");
    item.addEventListener("click", function () {
      cerrarMenuAcciones(true);
      opcion.accion();
    });
    lista.appendChild(item);
  });
  disparador.addEventListener("click", function () {
    if (menuAbierto === menu) { cerrarMenuAcciones(false); } else { abrirMenuAcciones(menu, 0); }
  });
  disparador.addEventListener("keydown", function (evento) {
    if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
      evento.preventDefault();
      abrirMenuAcciones(menu, evento.key === "ArrowUp" ? -1 : 0);
    }
  });
  lista.addEventListener("keydown", function (evento) { teclaMenu(menu, evento); });
  envoltura.addEventListener("focusout", function (evento) {
    if (menuAbierto === menu && !envoltura.contains(evento.relatedTarget)) {
      cerrarMenuAcciones(false);
    }
  });
  envoltura.appendChild(disparador);
  envoltura.appendChild(lista);
  return envoltura;
}

function itemsMenu(menu) {
  return Array.prototype.slice.call(menu.lista.querySelectorAll('[role="menuitem"]'));
}

/* indice: 0 el primero, -1 el ultimo. */
function abrirMenuAcciones(menu, indice) {
  cerrarMenuAcciones(false);
  menuAbierto = menu;
  menu.lista.hidden = false;
  menu.disparador.setAttribute("aria-expanded", "true");
  var items = itemsMenu(menu);
  if (items.length) { items[indice < 0 ? items.length - 1 : indice].focus(); }
}

/* devolverFoco: lleva el foco al boton "..." (Esc o despues de elegir). */
function cerrarMenuAcciones(devolverFoco) {
  var menu = menuAbierto;
  if (!menu) { return; }
  menuAbierto = null;
  menu.lista.hidden = true;
  menu.disparador.setAttribute("aria-expanded", "false");
  if (devolverFoco && document.body.contains(menu.disparador)) { menu.disparador.focus(); }
}

function teclaMenu(menu, evento) {
  var items = itemsMenu(menu);
  var actual = items.indexOf(document.activeElement);
  var destino = null;
  if (evento.key === "ArrowDown") { destino = (actual + 1) % items.length; }
  if (evento.key === "ArrowUp") { destino = (actual - 1 + items.length) % items.length; }
  if (evento.key === "Home") { destino = 0; }
  if (evento.key === "End") { destino = items.length - 1; }
  if (destino !== null) {
    evento.preventDefault();
    items[destino].focus();
  } else if (evento.key === "Escape") {
    // No llega al Esc global, que cerraria el menu lateral flotante.
    evento.preventDefault();
    evento.stopPropagation();
    cerrarMenuAcciones(true);
  }
}

document.addEventListener("click", function (evento) {
  if (menuAbierto && !menuAbierto.envoltura.contains(evento.target)) {
    cerrarMenuAcciones(false);
  }
});
