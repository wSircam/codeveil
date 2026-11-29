# Design: profiles and file types

## Current state

- `codeveil/languages/__init__.py`: registry of **languages** (Kotlin `.kt/.kts`, Swift, XML). The language is
  chosen **per block** by file extension; an unknown extension is rejected (code is never obfuscated blindly).
  Each language ships a lexer, a symbol classifier and base allowlist lists (`data/base/<language>/`).
- `codeveil/languages/profiles.py`: **profiles** (`android` = kotlin+xml, `ios` = swift). The profile is fixed when
  the chat is created (`Chat.profile`) and decides (a) which extensions a send accepts
  (`turns._validate_send`), (b) which base lists may be activated (`turns._build_allowlist`) and (c) the
  system message sent to the model.
- `codeveil/ui_logic/attachments.py`: reads the service configuration (`profiles`, `default_profile`);
  `profile_extensions()` / `supported_extensions()` feed the "Attach files" filter, the snippet dialog type
  selector and validation. The selector lists extensions in the
  profile's fixed order.
- Limitations: Gradle Groovy (`.gradle`) and Java (`.java`) did not exist as languages, so such files were
  rejected. Also the Gradle DSL (`plugins`, `dependencies`, `implementation`, `compileSdk`...) was in no
  allowlist, so in a `.kts` it was obfuscated and the AI could not understand the build.

## Proposal

1. **New languages** (no model change): `java` (`.java`, reusing Kotlin's lexer and symbols: comment, string and
   `R.id.x` syntax are compatible) and `groovy` (`.gradle`, `.groovy`; own lexer on top of Kotlin's that adds
   `'...'` and `'''...'''` strings, because with Kotlin's lexer their content would be tokenized and obfuscated).
   Both join the Android profile. A `gradle.txt` list with the Gradle DSL, active for Groovy and Kotlin.
2. **Detection**: by extension (already exists). By content only as a second stage and only for names without
   extension or ambiguous ones (e.g. a pasted snippet): a cheap heuristic. Never applied to files with a known
   extension.
3. **Several profiles in one chat**: today the profile is rigid per chat. Future option: an `auto`/free profile
   whose extension list is the union of all profiles and whose allowlist is built only from the languages of
   the blocks (already how it works). Risk: mixing Android and iOS rarely makes sense and changes the system
   message text, so it is out of this PR.
4. **Order by usage**: the UI counts, per chat, the extensions of the blocks (`chat.blocks`) and pending
   snippets, and sorts the type selector and the attach filter from most to least used (ties: profile order).
   No new backend data: computed in `profiles.js`.

## Risks

- Incomplete Groovy lexer (slashy strings `/.../`, dollar-slashy): `/` is ambiguous with division; unsupported
  and documented. A slashy string would be obfuscated as code (safe for round trip, but review privacy).
- Missing Java/Groovy keywords in the allowlist would be obfuscated (hurts the AI's understanding, not
  restoration). Mitigation: dedicated lists plus round-trip tests with fixtures.
- Gradle DSL words that are also common identifiers (`api`, `main`, `test`...) are kept only for Groovy
  (`gradle_common.txt`), so Kotlin behavior is unchanged; the distinctive DSL words are kept for Kotlin too.
- Existing chats: the `android` profile now accepts more extensions (none removed); no migration.

## Steps

1. Data lists (`java/keywords.txt`, `groovy/keywords.txt`, `gradle.txt`) and `check_allowlist`.
2. `java` language + fixture + round-trip test.
3. `groovy` language (lexer) + `build.gradle` fixture + test (single-quoted strings are not tokenized).
4. Android profile accepts `.java` and `.gradle`; update profile/config tests.
5. UI: order by usage in `profiles.js`.
6. Pending (TODO): content detection, `auto` profile, slashy strings, non-Gradle Groovy.
