"use strict";

/* Markdown de la respuesta (subconjunto seguro, 06 seccion 4).

   parsearMarkdown(texto) es una funcion pura: devuelve un arbol de
   bloques (parrafos, titulos #/##/###, listas - y 1.) con elementos en
   linea (texto, `codigo`, **negrita**, *cursiva* y saltos). Lo que no
   se reconoce queda como texto plano. renderMarkdown(arbol) construye
   los nodos con createElement y textContent: nunca se interpreta HTML.
   Los bloques cercados ya llegan separados (segmentos de respuesta.py). */

var MD_TITULO = /^ {0,3}(#{1,3})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;
var MD_VINETA = /^( *)[-*+][ \t]+(.*)$/;
var MD_NUMERO = /^( *)(\d{1,9})[.)][ \t]+(.*)$/;

/* Arbol de bloques: [{t: "p", c}, {t: "h", nivel, c},
   {t: "ul", items: [c]}, {t: "ol", inicio, items: [c]}], donde c es una
   lista de elementos en linea. */
function parsearMarkdown(texto) {
  var lineas = String(texto || "").replace(/\r\n?/g, "\n").split("\n");
  var bloques = [];
  var parrafo = null;
  var lista = null;
  var item = null;

  function cerrar() {
    if (parrafo) { bloques.push({ t: "p", c: parsearLinea(parrafo.join("\n")) }); }
    if (lista) {
      lista.items = lista.items.map(function (lineasItem) {
        return parsearLinea(lineasItem.join("\n"));
      });
      bloques.push(lista);
    }
    parrafo = null;
    lista = null;
    item = null;
  }

  lineas.forEach(function (linea) {
    if (!linea.trim()) { cerrar(); return; }
    var titulo = MD_TITULO.exec(linea);
    var vineta = MD_VINETA.exec(linea);
    var numero = MD_NUMERO.exec(linea);
    if (titulo) {
      cerrar();
      bloques.push({ t: "h", nivel: titulo[1].length, c: parsearLinea(titulo[2]) });
    } else if (vineta || numero) {
      var tipo = vineta ? "ul" : "ol";
      if (parrafo || (lista && lista.t !== tipo)) { cerrar(); }
      if (!lista) {
        lista = tipo === "ul" ? { t: "ul", items: [] } :
          { t: "ol", inicio: parseInt(numero[2], 10), items: [] };
      }
      item = [vineta ? vineta[2] : numero[3]];
      lista.items.push(item);
    } else if (item && /^[ \t]/.test(linea)) {
      item.push(linea.trim());
    } else {
      if (lista) { cerrar(); }
      if (!parrafo) { parrafo = []; }
      parrafo.push(linea);
    }
  });
  cerrar();
  return bloques;
}

/* Elementos en linea: {t: "texto", v}, {t: "code", v}, {t: "strong", c},
   {t: "em", c} y {t: "br"} (cada salto de linea del texto). */
function parsearLinea(texto) {
  var salida = [];
  String(texto).split("\n").forEach(function (linea, indice) {
    if (indice > 0) { salida.push({ t: "br" }); }
    parsearEnLinea(linea, salida);
  });
  return salida;
}

function parsearEnLinea(texto, salida) {
  var plano = "";
  var i = 0;
  function soltar() {
    if (plano) { agregarTexto(salida, plano); }
    plano = "";
  }
  while (i < texto.length) {
    var marca = marcaEnLinea(texto, i);
    if (!marca) {
      plano += texto[i];
      i += 1;
      continue;
    }
    soltar();
    if (marca.t === "code") {
      salida.push({ t: "code", v: marca.v });
    } else {
      var hijos = [];
      parsearEnLinea(marca.v, hijos);
      salida.push({ t: marca.t, c: hijos });
    }
    i = marca.fin;
  }
  soltar();
}

function agregarTexto(salida, texto) {
  var ultimo = salida[salida.length - 1];
  if (ultimo && ultimo.t === "texto") { ultimo.v += texto; return; }
  salida.push({ t: "texto", v: texto });
}

/* Marca que empieza en i ({t, v, fin}) o null si ahi no empieza ninguna. */
function marcaEnLinea(texto, i) {
  if (texto[i] === "`") {
    var largo = 1;
    while (texto[i + largo] === "`") { largo += 1; }
    var cerco = texto.substr(i, largo);
    var cierre = texto.indexOf(cerco, i + largo);
    while (cierre !== -1 && texto[cierre + largo] === "`") {
      cierre = texto.indexOf(cerco, cierre + largo + 1);
    }
    if (cierre === -1 || cierre === i + largo) { return null; }
    var codigo = texto.slice(i + largo, cierre);
    if (/^ .* $/.test(codigo)) { codigo = codigo.slice(1, -1); }
    return { t: "code", v: codigo, fin: cierre + largo };
  }
  if (texto.substr(i, 2) === "**") {
    var finNegrita = cierreEnfasis(texto, i + 2, "**");
    if (finNegrita !== -1) {
      return { t: "strong", v: texto.slice(i + 2, finNegrita), fin: finNegrita + 2 };
    }
    return null;
  }
  if (texto[i] === "*") {
    var finCursiva = cierreEnfasis(texto, i + 1, "*");
    if (finCursiva !== -1) {
      return { t: "em", v: texto.slice(i + 1, finCursiva), fin: finCursiva + 1 };
    }
  }
  return null;
}

/* Posicion del cierre de un enfasis que abre en desde; -1 si no hay.
   El contenido no puede empezar ni terminar con espacio ni estar vacio;
   una cursiva no cierra con un * que sea parte de **. */
function cierreEnfasis(texto, desde, marca) {
  if (desde >= texto.length || /\s/.test(texto[desde])) { return -1; }
  var j = desde + 1;
  while (j < texto.length) {
    if (texto[j] === "`") {
      var codigo = marcaEnLinea(texto, j);
      if (codigo) { j = codigo.fin; continue; }
    }
    if (texto.substr(j, marca.length) === marca && !/\s/.test(texto[j - 1])) {
      if (marca === "**" || (texto[j + 1] !== "*" && texto[j - 1] !== "*")) { return j; }
    }
    j += marca === "*" && texto.substr(j, 2) === "**" ? 2 : 1;
  }
  return -1;
}

/* ------------------------------------------------------------------ */
/* Nodos DOM (solo en la pagina)                                       */
/* ------------------------------------------------------------------ */

var MD_ETIQUETA_TITULO = { 1: "h3", 2: "h4", 3: "h5" };

/* Fragmento con los nodos del arbol; todo el texto va con textContent. */
function renderMarkdown(arbol) {
  var fragmento = document.createDocumentFragment();
  arbol.forEach(function (bloque) {
    var nodo;
    if (bloque.t === "h") {
      nodo = crear(MD_ETIQUETA_TITULO[bloque.nivel] || "h5", null, "md-titulo");
      agregarEnLinea(nodo, bloque.c);
    } else if (bloque.t === "ul" || bloque.t === "ol") {
      nodo = crear(bloque.t, null, "md-lista");
      if (bloque.t === "ol" && bloque.inicio !== 1) { nodo.start = bloque.inicio; }
      bloque.items.forEach(function (contenido) {
        var item = crear("li");
        agregarEnLinea(item, contenido);
        nodo.appendChild(item);
      });
    } else {
      nodo = crear("p", null, "md-parrafo");
      agregarEnLinea(nodo, bloque.c);
    }
    fragmento.appendChild(nodo);
  });
  return fragmento;
}

function agregarEnLinea(padre, elementos) {
  elementos.forEach(function (elemento) {
    if (elemento.t === "texto") {
      padre.appendChild(document.createTextNode(elemento.v));
    } else if (elemento.t === "br") {
      padre.appendChild(document.createElement("br"));
    } else if (elemento.t === "code") {
      padre.appendChild(crear("code", elemento.v, "md-codigo"));
    } else {
      var nodo = document.createElement(elemento.t === "strong" ? "strong" : "em");
      agregarEnLinea(nodo, elemento.c || []);
      padre.appendChild(nodo);
    }
  });
}
