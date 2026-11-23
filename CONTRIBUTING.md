# CONTRIBUTING

## Proponer palabras para la allowlist (04, seccion B.2)

Todo nombre que entra a la allowlist deja de ofuscarse para cualquiera
que use la herramienta, asi que el proceso es estricto:

1. Abre un issue describiendo la palabra propuesta y por que es generica
   (no pertenece al dominio del cliente).
2. Agrega la palabra al archivo correspondiente de
   `ofuscador/data/base/<lenguaje>/` (listas base por lenguaje: `kotlin/`,
   `swift/`) o a `ofuscador/data/equipos/<equipo>.txt` (lista de equipo,
   comun a todos los lenguajes). Un archivo base nuevo solo se carga si se
   registra en el campo `listas` de `ofuscador/lenguajes/<lenguaje>.py`.
3. Crea un PR usando la plantilla de abajo. Otra persona del equipo
   revisa y aprueba.
4. Corre `python -m ofuscador check-allowlist` para validar el formato.

### Plantilla de PR (datos por cada nombre o grupo)

```
Palabra o palabras: <una o varias>
Lista destino: base (<lenguaje>/<archivo>) | equipo (<equipo>.txt)
Documentacion publica: <enlace a la doc del framework o libreria donde aparece>
Por que no revela nada del cliente: <razon>
```

### Criterio del revisor

Solo nombres de APIs publicas de frameworks y librerias, o de
convenciones neutras del equipo. Nunca nombres de clases, funciones,
servicios, productos o conceptos del cliente, aunque sean cortos o
genericos. En duda, no se agrega (se queda ofuscado).

## Formato de las listas (validado por check-allowlist)

- Solo ASCII, un identificador valido por linea (`^[A-Za-z_][A-Za-z0-9_]*$`).
- Sin duplicados dentro del mismo archivo (sin distinguir mayusculas: si
  hacen falta `Data` y `data`, van en archivos distintos; por eso Swift
  separa `apple_tipos.txt` de `apple_miembros.txt`).
- Sin lineas con espacios.
- Ordenado alfabeticamente sin distinguir mayusculas dentro de cada
  bloque (se permiten comentarios `#` y lineas vacias para separar
  secciones).

Las listas personales (`usuario.txt`, `terminos.txt`) viven fuera del
repo, en `OFUSCADOR_HOME`, y no se versionan.
