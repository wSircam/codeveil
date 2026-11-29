"""Pure UI decision logic shared by any front end (no Qt, no DOM).

These modules port the rules that used to live only in the web JavaScript:
startup diagnosis, attachment handling, token formatting, settings save
rules and side-menu view rules. They never return translated text: user
facing strings are returned as `Msg` (dictionary key + params) and the UI
layer translates them.
"""
