"""Restauracion incremental de una respuesta que llega en vivo.

El modelo escribe con alias (Cls1, fn2, STR_3...) y la pagina solo debe
ver nombres reales. Los pedazos del streaming pueden partir un alias en
cualquier punto ("Cl" + "s1"), asi que no se restaura pedazo por pedazo.

Decision (la simple y correcta): se acumula todo el texto ofuscado y, en
cada emision, se re-restaura el acumulado COMPLETO hasta el ultimo
limite de palabra seguro: se recorta la cola de caracteres de palabra
([A-Za-z0-9_], los mismos de WORD_RE en restore.py), que podria ser el
comienzo de un alias todavia incompleto. Asi ningun alias partido ni
ofuscado llega a la pagina, y el resultado coincide con el de restaurar
la respuesta entera (respuesta.restaurar para el texto, con sus bloques
de codigo; restore_prose para el razonamiento). Para no reenviar todo
cada vez, si lo nuevo empieza con lo ya enviado se manda solo la
diferencia ({"mas": ...}); si no (por ejemplo un bloque de codigo que
se cerro), se manda el texto completo ({"todo": ...}). Las emisiones se
espacian como minimo INTERVALO segundos para no re-restaurar en cada
pedazo; volcar() fuerza una emision y terminar(), al final del flujo,
restaura tambien la ultima palabra.
"""

from __future__ import annotations

import re
import time

from .respuesta import restaurar
from .restore import restore_prose

INTERVALO = 0.1
_COLA_PALABRA = re.compile(r"[A-Za-z0-9_]+\Z")
TIPOS = ("razonamiento", "texto")


def prefijo_seguro(texto: str) -> str:
    """El texto sin su ultima palabra si todavia puede seguir creciendo."""
    cola = _COLA_PALABRA.search(texto)
    return texto[:cola.start()] if cola else texto


def restaurar_parcial(tipo: str, ofuscado: str, mapping) -> str:
    """Texto real de un prefijo seguro de la respuesta o del razonamiento."""
    if tipo == "texto":
        return restaurar(ofuscado, mapping)["text"]
    return restore_prose(ofuscado, mapping).text


class LiveStream:
    """Recibe pedazos ofuscados (delta) y emite texto ya restaurado.

    emitir(tipo, datos): tipo "razonamiento" o "texto"; datos es
    {"mas": agregado} o {"todo": texto_completo}.
    """

    def __init__(self, mapping, emitir, reloj=time.monotonic, intervalo=INTERVALO):
        self.mapping = mapping
        self.emitir = emitir
        self.reloj = reloj
        self.intervalo = intervalo
        self.crudo = {tipo: "" for tipo in TIPOS}
        self.enviado = {tipo: "" for tipo in TIPOS}
        self.sucio = set()
        self.ultimo = None

    def delta(self, tipo: str, pedazo: str) -> None:
        if tipo not in TIPOS or not pedazo:
            return
        self.crudo[tipo] += pedazo
        self.sucio.add(tipo)
        if self.ultimo is None or self.reloj() - self.ultimo >= self.intervalo:
            self.volcar()

    def volcar(self) -> None:
        for tipo in TIPOS:
            if tipo in self.sucio:
                self._emitir(tipo)
        self.sucio.clear()
        self.ultimo = self.reloj()

    def terminar(self) -> None:
        """Fin del flujo: ya no hay alias a medias, se emite todo."""
        for tipo in TIPOS:
            self._emitir(tipo, completo=True)
        self.sucio.clear()

    def _emitir(self, tipo: str, completo: bool = False) -> None:
        crudo = self.crudo[tipo]
        real = restaurar_parcial(tipo, crudo if completo else prefijo_seguro(crudo),
                                 self.mapping)
        anterior = self.enviado[tipo]
        if real == anterior:
            return
        if real.startswith(anterior):
            self.emitir(tipo, {"mas": real[len(anterior):]})
        else:
            self.emitir(tipo, {"todo": real})
        self.enviado[tipo] = real
