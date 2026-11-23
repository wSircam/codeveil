"use strict";

/* Markdown of the response (safe subset).

   parseMarkdown(text) is a pure function: it returns a tree of blocks
   (paragraphs, #/##/### headings, - and 1. lists) with inline elements
   (text, `code`, **bold**, *italic* and line breaks). Anything that is
   not recognized stays as plain text. renderMarkdown(tree) builds the
   nodes with createElement and textContent: HTML is never interpreted.
   Fenced blocks arrive already split (segments of response.py). */

var MD_HEADING = /^ {0,3}(#{1,3})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;
var MD_BULLET = /^( *)[-*+][ \t]+(.*)$/;
var MD_NUMBER = /^( *)(\d{1,9})[.)][ \t]+(.*)$/;

/* Block tree: [{t: "p", c}, {t: "h", level, c},
   {t: "ul", items: [c]}, {t: "ol", start, items: [c]}], where c is a
   list of inline elements. */
function parseMarkdown(text) {
  var lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  var blocks = [];
  var paragraph = null;
  var list = null;
  var item = null;

  function close() {
    if (paragraph) { blocks.push({ t: "p", c: parseInline(paragraph.join("\n")) }); }
    if (list) {
      list.items = list.items.map(function (itemLines) {
        return parseInline(itemLines.join("\n"));
      });
      blocks.push(list);
    }
    paragraph = null;
    list = null;
    item = null;
  }

  lines.forEach(function (line) {
    if (!line.trim()) { close(); return; }
    var heading = MD_HEADING.exec(line);
    var bullet = MD_BULLET.exec(line);
    var number = MD_NUMBER.exec(line);
    if (heading) {
      close();
      blocks.push({ t: "h", level: heading[1].length, c: parseInline(heading[2]) });
    } else if (bullet || number) {
      var type = bullet ? "ul" : "ol";
      if (paragraph || (list && list.t !== type)) { close(); }
      if (!list) {
        list = type === "ul" ? { t: "ul", items: [] } :
          { t: "ol", start: parseInt(number[2], 10), items: [] };
      }
      item = [bullet ? bullet[2] : number[3]];
      list.items.push(item);
    } else if (item && /^[ \t]/.test(line)) {
      item.push(line.trim());
    } else {
      if (list) { close(); }
      if (!paragraph) { paragraph = []; }
      paragraph.push(line);
    }
  });
  close();
  return blocks;
}

/* Inline elements: {t: "text", v}, {t: "code", v}, {t: "strong", c},
   {t: "em", c} and {t: "br"} (each line break of the text). */
function parseInline(text) {
  var output = [];
  String(text).split("\n").forEach(function (line, index) {
    if (index > 0) { output.push({ t: "br" }); }
    parseLine(line, output);
  });
  return output;
}

function parseLine(text, output) {
  var plain = "";
  var i = 0;
  function flush() {
    if (plain) { addText(output, plain); }
    plain = "";
  }
  while (i < text.length) {
    var mark = inlineMark(text, i);
    if (!mark) {
      plain += text[i];
      i += 1;
      continue;
    }
    flush();
    if (mark.t === "code") {
      output.push({ t: "code", v: mark.v });
    } else {
      var children = [];
      parseLine(mark.v, children);
      output.push({ t: mark.t, c: children });
    }
    i = mark.end;
  }
  flush();
}

function addText(output, text) {
  var last = output[output.length - 1];
  if (last && last.t === "text") { last.v += text; return; }
  output.push({ t: "text", v: text });
}

/* Mark that starts at i ({t, v, end}) or null if none starts there. */
function inlineMark(text, i) {
  if (text[i] === "`") {
    var length = 1;
    while (text[i + length] === "`") { length += 1; }
    var fence = text.substr(i, length);
    var closing = text.indexOf(fence, i + length);
    while (closing !== -1 && text[closing + length] === "`") {
      closing = text.indexOf(fence, closing + length + 1);
    }
    if (closing === -1 || closing === i + length) { return null; }
    var code = text.slice(i + length, closing);
    if (/^ .* $/.test(code)) { code = code.slice(1, -1); }
    return { t: "code", v: code, end: closing + length };
  }
  if (text.substr(i, 2) === "**") {
    var boldEnd = emphasisEnd(text, i + 2, "**");
    if (boldEnd !== -1) {
      return { t: "strong", v: text.slice(i + 2, boldEnd), end: boldEnd + 2 };
    }
    return null;
  }
  if (text[i] === "*") {
    var italicEnd = emphasisEnd(text, i + 1, "*");
    if (italicEnd !== -1) {
      return { t: "em", v: text.slice(i + 1, italicEnd), end: italicEnd + 1 };
    }
  }
  return null;
}

/* Position where an emphasis opened at `from` closes; -1 if it does not.
   The content cannot start or end with a space nor be empty; an italic
   does not close with a * that is part of **. */
function emphasisEnd(text, from, mark) {
  if (from >= text.length || /\s/.test(text[from])) { return -1; }
  var j = from + 1;
  while (j < text.length) {
    if (text[j] === "`") {
      var code = inlineMark(text, j);
      if (code) { j = code.end; continue; }
    }
    if (text.substr(j, mark.length) === mark && !/\s/.test(text[j - 1])) {
      if (mark === "**" || (text[j + 1] !== "*" && text[j - 1] !== "*")) { return j; }
    }
    j += mark === "*" && text.substr(j, 2) === "**" ? 2 : 1;
  }
  return -1;
}

/* ------------------------------------------------------------------ */
/* DOM nodes (page only)                                               */
/* ------------------------------------------------------------------ */

var MD_HEADING_TAG = { 1: "h3", 2: "h4", 3: "h5" };

/* Fragment with the nodes of the tree; all text goes through textContent. */
function renderMarkdown(tree) {
  var fragment = document.createDocumentFragment();
  tree.forEach(function (block) {
    var node;
    if (block.t === "h") {
      node = el(MD_HEADING_TAG[block.level] || "h5", null, "md-heading");
      appendInline(node, block.c);
    } else if (block.t === "ul" || block.t === "ol") {
      node = el(block.t, null, "md-list");
      if (block.t === "ol" && block.start !== 1) { node.start = block.start; }
      block.items.forEach(function (content) {
        var item = el("li");
        appendInline(item, content);
        node.appendChild(item);
      });
    } else {
      node = el("p", null, "md-paragraph");
      appendInline(node, block.c);
    }
    fragment.appendChild(node);
  });
  return fragment;
}

function appendInline(parent, elements) {
  elements.forEach(function (element) {
    if (element.t === "text") {
      parent.appendChild(document.createTextNode(element.v));
    } else if (element.t === "br") {
      parent.appendChild(document.createElement("br"));
    } else if (element.t === "code") {
      parent.appendChild(el("code", element.v, "md-code"));
    } else {
      var node = document.createElement(element.t === "strong" ? "strong" : "em");
      appendInline(node, element.c || []);
      parent.appendChild(node);
    }
  });
}
