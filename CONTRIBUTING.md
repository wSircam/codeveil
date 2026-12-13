# CONTRIBUTING

## No private data in tests, fixtures or docs

codeveil exists to keep code private, so the repository itself must hold none. Tests, fixtures,
docs, screenshots and commit messages use fictional data only (`com.acme`, `api.acme.example`,
`example.com`). Never include names, hosts, URLs, package names or code from your employer, your
clients or a real provider account, even when a real case found the bug: rewrite the reproduction
with made-up names. Reviewers reject a PR that does.

Maintainers can keep a private list of terms outside the repository and run
`python tools/check_private_terms.py` before committing (see the script's docstring).

## Proposing words for the allowlist

Every name added to the allowlist stops being obfuscated for everyone who
uses the tool, so the process is strict:

1. Open an issue describing the proposed word and why it is generic
   (it does not belong to the client's domain).
2. Add the word to the matching file under
   `codeveil/data/base/<language>/` (per-language base lists: `kotlin/`,
   `swift/`) or to `codeveil/data/teams/<team>.txt` (team list, shared by
   all languages). A new base file is only loaded if it is registered in the
   `lists` field of `codeveil/languages/<language>.py`.
3. Open a PR using the template below. Another team member reviews and
   approves it.
4. Run `python -m codeveil check-allowlist` to validate the format.

### PR template (data for each name or group)

```
Word or words: <one or several>
Target list: base (<language>/<file>) | team (<team>.txt)
Public documentation: <link to the docs of the framework or library where it appears>
Why it reveals nothing about the client: <reason>
```

### Reviewer criteria

Only names from the public APIs of frameworks and libraries, or neutral team
conventions. Never names of the client's classes, functions, services,
products or concepts, even if they are short or generic. When in doubt, do
not add it (it stays obfuscated).

## List format (validated by check-allowlist)

- ASCII only, one valid identifier per line (`^[A-Za-z_][A-Za-z0-9_]*$`).
- No duplicates within the same file (case-insensitive: if both `Data` and
  `data` are needed, they go in separate files; this is why Swift keeps
  `apple_types.txt` apart from `apple_members.txt`).
- No lines containing spaces.
- Sorted alphabetically, case-insensitive, within each block (`#` comments
  and blank lines are allowed to separate sections).

Personal lists (`user.txt`, `terms.txt`) live outside the repo, in
`CODEVEIL_HOME`, and are not versioned.

## Library packs

Names of third-party libraries (Retrofit, Room, RxJava...) go in a library
pack, one file per library: `codeveil/data/libs/<id>.txt`. Do not make one file
per library version: a single file covers every version.

```
# Retrofit: HTTP client.
@name Retrofit
@ecosystem jvm
@packages retrofit2.

Body
Call

# Members
awaitResponse @since 2.6
body
```

- `@name` (required): the display name.
- `@ecosystem` (required): the languages that can use the library (`jvm` covers
  Kotlin, Java, Groovy and Android XML).
- `@packages`: the library's package prefixes, ending in a dot,
  space-separated. A chat turns a pack on only when one of its sends imports
  something under these prefixes, and keeps it on for the rest of the chat. A
  pack without `@packages` is never turned on.
- One public name per line: types first, then a `# Members` block with the
  most used methods and properties (`baseUrl`, `toJson`, `enqueue`). Each
  block is sorted case-insensitively. Names are case-sensitive, so a type and
  a member that differ only in case (`Body` and `body`) can both be listed.
  Keep members to the library's common API: while a pack is on, a project
  function with the same name also stays unaliased. A name that only exists
  in some versions may carry `@since <version>` and/or `@until <version>`.
- The id is the file name: lowercase letters, digits and dashes. A major
  version that moves to another package is a separate library (`rxjava2`,
  `rxjava3`).

The same review rules apply: only public API names, and `check-allowlist`
validates the packs too.
