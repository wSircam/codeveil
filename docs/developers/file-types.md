# File types: languages and variants

codeveil has no chat profiles. A chat accepts every supported file type, and each block is handled
on its own:

- The **language** of a block always comes from the extension of its real file name
  (`languages.by_filename`). It is never guessed from the content. A name without an extension or
  with an unknown extension is rejected (`unsupported_extension`); there is no default language.
- The **variant** is an optional specialization of that language (for example XML / Android). It
  only changes which names are kept and which extra header lines are sent, never the lexer or the
  obfuscation rules. `""` is the generic variant. A fragment may send `"auto"`: the variant is then
  detected from the content with the variant's markers (exactly one matching variant wins; none or
  several give the generic variant). An unknown variant is rejected (`unsupported_variant`).
- A **unit** is the pair (language, variant); its key is `kotlin` or `xml/android`
  (`languages.unit_key`). Each block is obfuscated with the base lists of its own unit only, plus the
  language-independent lists (common, team, user, terms). The system instructions (header) describe
  only the units present in the chat.

Bundled languages: Kotlin (`.kt`, `.kts`), Java (`.java`), Groovy (`.gradle`, `.groovy`), Swift
(`.swift`) and XML (`.xml`, with the `android` variant). The registry, the file filter, the
Language/Variant selectors, the header, the leak scan and the error messages all read the
language modules, so shared code holds no language lists.

## Adding a language

No shared-code edit is needed: languages are discovered.

1. Add a package `codeveil/languages/<id>/` whose `__init__.py` exposes a module-level
   `LANGUAGE = Language(...)`. Put the language's helper modules (lexer, symbols, rules) in the
   same folder; they must not define `LANGUAGE`. Code shared by several languages stays at the
   top of `codeveil/languages/` (for example `clean_parse.py`). The
   `Language` declares: extensions (lowercase, with a dot; the first is the main one), fence tags
   (the first is the tag the AI is asked to use), `tokenize` and `scan_symbols`, `data_dir` and its
   `lists`, optional `package_prefixes`, path statements and import rules, comment syntax,
   interpolation pattern, optional hooks (`obfuscate_block`, `obfuscate_name`, `restore_block`,
   `leak_names`, `resources`, `parses_cleanly`), the header data (`prompt_new_example`,
   `prompt_file_example`, optional `prompt_extra_keys` and `prompt_extra_when`) and optional
   `variants`. `prompt_extra_when(mapping) -> bool` makes the language's extra lines conditional
   on the chat mapping (it receives `None` when there is none); without it they are sent whenever
   the language is in the chat. Variant extra lines are always sent when the variant is present.
2. Add its base lists under `codeveil/data/base/<data_dir>/` (one name per line), and the package
   prefixes file if the language uses one. `data/base/common.txt` applies to every language.
3. Add `language.<id>` (the display name) and every `prompt.extra.*` key the language declares to
   **every** file in `codeveil/i18n/`, with the same placeholders. `tests/repo_checks/test_i18n.py` checks it.
4. Add tests and fixtures: lexer round trip, allowlist lists (`check_allowlist`), header fill and
   `parses_cleanly`.

## Adding a variant

1. Add a `Variant(id=..., lists=..., package_prefixes=..., prompt_extra_keys=..., markers=...)` to
   the `variants` of the language in its module. The variant lists are added to the language lists
   (which form the generic variant). Paths are relative to the language's
   `data/base/<data_dir>/`.
2. Markers are regex sources searched in the first 256 KB of the text. They must be cheap and only
   match content that really belongs to the variant: a false positive keeps names in plain text that
   should have been aliased. A variant without markers is fine; it is then chosen only by hand.
3. Add its list files under the language's `data/base/<data_dir>/`.
4. Add `variant.<language>.<id>` (the display name) and any new `prompt.extra.*` keys to every file
   in `codeveil/i18n/`.
5. Add tests: detection (a full file, a partial snippet, content that must stay generic), the
   per-unit allowlist and the header line.

## Known exception

Android platform rules (`R.<type>.<name>`, view binding, resources) live in `codeveil/android/` and
are selected by `Language.android`; core modules import that package directly. Moving them behind
language or variant hooks is a planned follow-up.

The Android resources header line follows the same data: Kotlin and Java send it only when the chat
mapping holds resource aliases (`prompt_extra_when=codeveil.android.resources.in_mapping`), and the
XML `android` variant always sends it.
