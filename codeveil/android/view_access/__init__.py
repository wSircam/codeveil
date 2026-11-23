"""Android view access plugins.

Every way of reaching a view from code (View Binding, findViewById, ...)
lives in its own module of this folder. The core knows none of them: it
only calls the ViewAccess methods of the active plugins. What is common
to Android (R.<type>.<name> and the XML resources) is NOT a plugin: it
lives in android/code.py and languages/xml*.

Registry: every module of this folder that exposes `PLUGIN` (an instance
of ViewAccess) is discovered automatically, in alphabetical order of the
module name. All of them are active by default; the optional
`view_access` key of config.json (a list of names) limits the active
ones. An unknown name is ignored.

How to add a plugin (HYPOTHETICAL example, not implemented:
data_binding.py):

    1. Create view_access/data_binding.py with
           class DataBinding(ViewAccess):
               name = "data_binding"
       and override only what is needed, for example
       obfuscate_xml_value for the "@{vm.name}" expressions of the
       layouts, obfuscate_ident if it adds forms in Kotlin, and
       restore_aliases / prose_alias / is_alias / is_new for its forms
       derived from a resource alias or from a NEW_ name.
    2. At the end of the module: PLUGIN = DataBinding()
    3. Nothing else: neither the core nor this list is touched; the
       plugin is active by default and can be turned off in config.json.
"""

from __future__ import annotations

import importlib
import os
import pkgutil


class ViewAccess:
    """Plugin interface. Every method has a neutral value."""

    # Plugin name (the one in config.json "view_access").
    name = ""
    # Framework names left unobfuscated if the plugin is active and the
    # submission carries Kotlin or XML (for example findViewById).
    framework_names = frozenset()

    def obfuscate_ident(self, tokens, index, ctx):
        """Kotlin: obfuscated text for the IDENT tokens[index], or None if
        the plugin does not recognize it (then the general rule applies)."""
        return None

    def obfuscate_xml_value(self, attribute, body, ctx):
        """XML: obfuscated value (without quotes) of an attribute, or None."""
        return None

    def restore_aliases(self, mapping) -> dict:
        """Derived forms alias -> original to restore code."""
        return {}

    def prose_alias(self, mapping, word):
        """Alias of a derived form written in the prompt, or None."""
        return None

    def is_alias(self, name) -> bool:
        """True if name has the shape of an alias derived by the plugin
        (to warn about unknown aliases when restoring)."""
        return False

    def is_new(self, name) -> bool:
        """True if name is the derived form of a NEW_ name from the AI
        (NEWTvNotice of NEW_tv_notice): never obfuscated and counted in
        new_names when restoring."""
        return False


_REGISTRY = []
_CONFIG = {"key": None, "value": None}


def registered() -> list:
    """All plugins in the folder, in module name order."""
    if not _REGISTRY:
        folder = os.path.dirname(os.path.abspath(__file__))
        for info in sorted(pkgutil.iter_modules([folder]), key=lambda m: m.name):
            module = importlib.import_module("%s.%s" % (__name__, info.name))
            plugin = getattr(module, "PLUGIN", None)
            if isinstance(plugin, ViewAccess):
                _REGISTRY.append(plugin)
    return list(_REGISTRY)


def _configured_names():
    """`view_access` list from config.json (None: all; the old key
    `acceso_vistas` is also accepted, via config.load_config). Re-read
    only if the file changes."""
    from ...config import default_home, load_config

    path = default_home() / "config.json"
    try:
        key = (str(path), os.stat(path).st_mtime_ns)
    except OSError:
        key = (str(path), None)
    if _CONFIG["key"] != key:
        _CONFIG["key"] = key
        _CONFIG["value"] = load_config(default_home()).get("view_access")
    return _CONFIG["value"]


def active(names=None) -> list:
    """Active plugins: those in `names` or those in config.json (all if
    the key is missing or not a list)."""
    if names is None:
        names = _configured_names()
    everything = registered()
    if not isinstance(names, (list, tuple)):
        return everything
    wanted = set(str(name) for name in names)
    return [plugin for plugin in everything if plugin.name in wanted]


def framework_names() -> frozenset:
    """Union of the framework names of the active plugins."""
    names = set()
    for plugin in active():
        names.update(plugin.framework_names)
    return frozenset(names)


def restore_aliases(mapping) -> dict:
    """Derived forms of all active plugins (alias -> original)."""
    table = {}
    for plugin in active():
        for alias, original in plugin.restore_aliases(mapping).items():
            table.setdefault(alias, original)
    return table


def prose_alias(mapping, word):
    """Alias of a derived form in the prompt, or None."""
    for plugin in active():
        alias = plugin.prose_alias(mapping, word)
        if alias is not None:
            return alias
    return None


def form(name):
    """"new" if some active plugin recognizes it as a form of a NEW_,
    "alias" if as an alias form, or None."""
    plugins = active()
    if any(plugin.is_new(name) for plugin in plugins):
        return "new"
    if any(plugin.is_alias(name) for plugin in plugins):
        return "alias"
    return None
