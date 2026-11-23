# Diseno: perfiles y tipos de archivo

## Estado actual

- `codeveil/lenguajes/__init__.py`: registro de **lenguajes** (Kotlin `.kt/.kts`, Swift, XML). El lenguaje se
  elige **por bloque** segun la extension; una extension desconocida se rechaza (nunca se ofusca a ciegas).
  Cada lenguaje trae lexer, clasificador de simbolos y listas base de la allowlist (`data/base/<datos>/`).
- `codeveil/lenguajes/perfiles.py`: **perfiles** (`android` = kotlin+xml, `ios` = swift). El perfil se fija al
  crear el chat (`Chat.perfil`) y decide (a) que extensiones acepta un envio (`carpeta._validate_envio`),
  (b) que listas base pueden activarse (`carpeta._build_allowlist`) y (c) el mensaje de sistema del modo API.
- `web/perfiles.js`: lee `/api/config` (`perfiles`, `perfil_por_defecto`); `extensionesSoportadas()` alimenta el
  filtro de "Adjuntar archivos", el selector de tipo del dialogo de snippets y la validacion. El selector lista
  las extensiones en el orden fijo del perfil.
- Limitaciones: Gradle Groovy (`.gradle`) y Java (`.java`) no existen como lenguaje; un `.gradle` o `.java`
  se rechaza. Ademas el DSL de Gradle (`plugins`, `dependencies`, `implementation`, `compileSdk`...) no esta
  en ninguna allowlist, asi que en un `.kts` se ofusca y la IA no entiende el build.

## Propuesta

1. **Nuevos lenguajes** (sin cambiar el modelo): `java` (`.java`, lexer/simbolos de Kotlin: sintaxis de
   comentarios, strings y `R.id.x` compatibles) y `groovy` (`.gradle`, `.groovy`; lexer propio sobre el de Kotlin
   que anade strings `'...'` y `'''...'''`, porque con el lexer de Kotlin su contenido se tokenizaria y se
   ofuscaria). Ambos entran al perfil Android. Lista `gradle.txt` con el DSL de Gradle, activa para Groovy y Kotlin.
2. **Deteccion**: por extension (ya existe). Por contenido solo como segunda etapa y solo para nombres sin
   extension o ambiguos (p. ej. un snippet pegado): heuristica barata (`fun `/`val ` -> kotlin; `public class`/
   `;` -> java; `dependencies {` con `'...'` -> groovy). No se aplica a archivos con extension conocida.
3. **Varios perfiles en un chat**: hoy el perfil es rigido por chat. Opcion futura: perfil `auto`/`libre` cuya
   lista de extensiones es la union de todos los perfiles y cuya allowlist se arma solo con los lenguajes de
   los bloques (ya funciona asi). Riesgo: mezclar Android e iOS en un chat rara vez tiene sentido y cambia el
   texto del mensaje de sistema; por eso queda fuera de este PR.
4. **Orden por uso**: la UI cuenta, por chat, las extensiones de los bloques (`chat.blocks`) y de los snippets
   pendientes, y ordena el selector de tipo y el filtro de adjuntos de mayor a menor uso (empate: orden del
   perfil). Sin datos del backend nuevos: se calcula en `perfiles.js`.

## Riesgos

- Lexer Groovy incompleto (slashy strings `/.../`, dollar-slashy): el `/` es ambiguo con la division; se deja
  sin soporte y se documenta. Un slashy string se ofuscaria como codigo (falla segura para la ida y vuelta,
  pero podria exponer menos privacidad de la esperada: revisar).
- Keywords de Java/Groovy que falten en la allowlist se ofuscarian (rompe el sentido para la IA, no la
  restauracion). Mitigacion: listas dedicadas + tests de ida y vuelta con fixtures.
- El DSL de Gradle en la allowlist de Kotlin deja sin ofuscar palabras como `plugins` o `dependencies` en
  cualquier codigo Kotlin: bajo valor de privacidad, aceptable.
- Chats existentes: el perfil `android` ahora acepta mas extensiones (no quita ninguna); sin migracion.

## Plan por pasos

1. Listas de datos (`java/keywords.txt`, `groovy/keywords.txt`, `gradle.txt`) y chequeo (`check_allowlist`).
2. Lenguaje `java` + fixture + test de ida y vuelta.
3. Lenguaje `groovy` (lexer) + fixture `build.gradle` + test (strings con comillas simples no se tokenizan).
4. Perfil Android admite `.java` y `.gradle`; actualizar tests de perfiles/config.
5. UI: orden por uso en `perfiles.js` (selector de tipo y filtro de adjuntos).
6. Pendiente (TODO): deteccion por contenido, perfil `auto`, slashy strings, Groovy no-Gradle.
