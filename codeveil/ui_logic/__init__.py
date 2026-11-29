"""Pure UI decision logic shared by any front end (no Qt, no DOM).

These modules hold the rules that used to live only in the former JavaScript UI:
startup diagnosis, attachment handling, token formatting, settings save
rules and side-menu view rules. They never return translated text: user
facing strings are returned as `Msg` (dictionary key + params) and the UI
layer translates them.
"""
