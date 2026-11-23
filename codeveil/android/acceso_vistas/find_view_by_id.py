"""Plugin findViewById (etapa 11, 04_I).

findViewById<TextView>(R.id.tv_nombre), findViewById(R.id.x),
view.findViewById(...), itemView.findViewById(...) y requireViewById
se apoyan por completo en la regla comun de R.<tipo>.<nombre>
(android/codigo.py): R.id.tv_nombre -> R.id.res_id_3, igual que el XML.
El tipo generico (TextView, o una vista propia) sigue la regla general.

Lo unico que agrega el plugin es dejar sin ofuscar los nombres del
framework de esta forma de acceso, que no estan en la allowlist base.
"""

from __future__ import annotations

from . import AccesoVistas


class FindViewById(AccesoVistas):
    nombre = "find_view_by_id"
    nombres_framework = frozenset((
        "findViewById", "itemView", "requireViewById",
    ))


PLUGIN = FindViewById()
