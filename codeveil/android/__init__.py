"""Rules shared by Android.

- resources.py and resource_map.py: resource types, res_<type>_<n>
  aliases and their part of the chat map.
- data.py: lists from data/base/xml (attributes, technical values and
  library style words).
- code.py: the code side (Kotlin): R.<type>.<name> and the context
  shared by the plugins.
- view_access/: one plugin per way of reaching the views (View Binding,
  findViewById, ...).

This __init__ imports nothing: mapping.py uses resources.py without
loading the rest.
"""
