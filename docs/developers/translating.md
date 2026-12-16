# Translating the UI

The UI ships in English (default) and Spanish. It picks the language saved in
**Settings > Appearance**, then the system language, then English.

Each language is one JSON file in `codeveil/i18n/`, shared by every front end:

```json
{
  "name": "Francais",
  "messages": {
    "chat.new": "Nouveau chat",
    "timeline.snippets.one": "{count} snippet",
    "timeline.snippets.other": "{count} snippets"
  }
}
```

To add a language:

1. Copy `codeveil/i18n/en.json` to `codeveil/i18n/<code>.json`.
2. Change the `name` and translate every value. Keep the keys and the `{name}` placeholders as they
   are; plural forms use the `.one` / `.other` suffixes.
3. The file must be ASCII: write other characters as `\uXXXX` escapes.

The app picks the new file up by itself: no other file needs to change.

`python -m pytest tests/repo_checks/test_i18n.py` checks that every dictionary has the same keys and
placeholders as English and a message for every error code (`errors.<code>`, see
`codeveil/errors.py`). Errors from the AI provider are always shown verbatim after a translated
label.
