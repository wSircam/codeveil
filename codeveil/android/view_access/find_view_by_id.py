"""findViewById plugin.

findViewById<TextView>(R.id.tv_name), findViewById(R.id.x),
view.findViewById(...), itemView.findViewById(...) and requireViewById
rely entirely on the shared R.<type>.<name> rule (android/code.py):
R.id.tv_name -> R.id.res_id_3, the same as the XML. The generic type
(TextView, or a custom view) follows the general rule.

The only thing the plugin adds is leaving unobfuscated the framework
names of this way of access, which are not in the base allowlist.
"""

from __future__ import annotations

from . import ViewAccess


class FindViewById(ViewAccess):
    name = "find_view_by_id"
    framework_names = frozenset((
        "findViewById", "itemView", "requireViewById",
    ))


PLUGIN = FindViewById()
