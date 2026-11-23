"""Reglas comunes a Android (etapa 11; ver 04_I_xml_android.md).

- recursos.py y mapa_recursos.py: tipos de recurso, alias
  res_<tipo>_<n> y su parte del mapa del chat.
- datos.py: listas de data/base/xml (atributos, valores tecnicos y
  palabras de estilos de biblioteca).
- codigo.py: lado del codigo (Kotlin): R.<tipo>.<nombre> y el contexto
  que comparten los plugins.
- acceso_vistas/: un plugin por forma de acceder a las vistas
  (View Binding, findViewById, ...).

Este __init__ no importa nada: mapping.py usa recursos.py sin cargar el
resto.
"""
