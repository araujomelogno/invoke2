# Desplegar C81 a C89: lo que quedó pendiente del editor y el simulador — INVOKE 2

Dec 23, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md`. Los pasos se siguen en orden. El pedido trae nueve cambios y un cierre:

- **C81. Plantilla institucional del documento.** El Word y el PDF del cuestionario salen con el logo de Equipos, la tipografía, el color de los títulos y el pie «Equipos Consultores». Se cambian en **Administración → Plantilla del documento**, sin desplegar. Sin plantilla, el documento sale como hoy.
- **C82. Anexo de cambios.** **Con cambios…**, junto a **Documento Word** y **Descargar PDF**, baja el documento con un anexo al final: lo mismo que muestra **Comparar con…** entre la versión que se elige y la guardada. En la API es `desde=<versión>`.
- **C83. Duración estimada y avisos de fatiga** en el informe de **Simular**: mediana y percentil 90, con las palabras por minuto y los segundos por respuesta ajustables sin volver a simular, y la duración real de las completas al lado, si las hay.
- **C84. Rotar.** Bloques, pantallas, opciones y filas se pueden **Aleatorizar** (al azar por caso, como hoy) o **Rotar** (los órdenes se reparten en forma cíclica entre los casos). La exportación trae una columna `_ORDEN_…` con el orden en que se mostró cada elemento aleatorizado.
- **C85. Si se corrigió una precarga.** La exportación suma `P.corregida` al lado de cada pregunta precargada: 1 se corrigió, 0 se vio y se dejó, 2 no se vio.
- **C86. Total por columna en una tabla.** Una columna numérica puede llevar **Tienen que sumar**; el puesto muestra el total parcial y no deja seguir hasta que dé.
- **C87. El ZIP de grabaciones se prueba contra un emulador de Cloud Storage.** Es una prueba de la batería: **no despliega nada**.
- **C88. El cuadro de la simulación se guarda con el borrador**, con **Guardar**: vuelve otro día y en otra computadora.
- **C89. Comentar desde el link de prueba.** Quien prueba el cuestionario por el link comenta una pregunta, y el comentario aparece en el editor con el nombre del link como autor y la revisión del borrador que se comentó.
- **Transferir.** Equipos descartó la transferencia de llamada. El puesto ya no acepta el comando `transferir`, que antes se encolaba para que `ari` lo rechazara.

Los diez van en una sola versión y en esta guía. Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión y la parte E de esta guía (el logo) se hace una vez al terminar.

La guía supone aplicado C70 a C80 (`docs/DESPLIEGUE - C70 a C80 editor de cuestionarios, lista negra y diccionario.md`), es decir, la base en la migración `0037`, y con él C64 a C69.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Cuatro migraciones:<ul><li>`0038` (C81): la tabla de solo agregar `invoke.plantilla_documento` (logo en `bytea`, tipografía, color y pie, con sus CHECK) y la vista `invoke.plantilla_documento_vigente`. **Arranca vacía**: sin plantilla, el documento sale como hoy. La aplicación puede leer y agregar filas, no cambiarlas ni borrarlas: son cuatro líneas nuevas en `db/accesos_esperados.txt`.</li><li>`0039` (C88): la columna `invoke.cuestionario.cuadro_guia` (NULL o un objeto de hasta 256 KB, CHECK `cuestionario_cuadro_guia_forma`). No toca ninguna definición.</li><li>`0040` (C89): dos columnas en `invoke.comentario_cuestionario`, `link_prueba_id` y `revision`, el CHECK `comentario_link_completo`, el índice `comentario_cuestionario_link_idx` y el disparador `comentario_cuestionario_controlar`, que pone autor, revisión y tope de los comentarios del link y no deja editar el texto de un comentario (sí resolverlo). Los comentarios de antes quedan con revisión vacía.</li><li>`0041` (C84): el disparador `evento_rotacion`, que escribe el ordinal de rotación del caso en el `encuesta_iniciada` (0, 1, 2… por estudio), y el índice parcial `evento_rotacion_idx` sobre `invoke.evento`. **Ese índice se arma sin `CONCURRENTLY`**: mientras se arma, la base no acepta eventos (ver «Cuándo y cuánto tarda»).</li></ul>No hay `0042`: lo de transferir se resolvió sin tocar la base. Ninguna migración cambia un caso, una respuesta, una cuota ni un reporte |
| Functions | Rutas nuevas:<ul><li>C81: `GET /api/plantilla-documento` (investigación y administración), `PUT` y `DELETE /api/plantilla-documento` (administración).</li><li>C83: `GET /api/cuestionarios/{id}/duracion-real`.</li><li>C89: `POST /api/prueba/comentar`, **pública** como las demás del link de prueba: el token va en el cuerpo.</li></ul>Rutas que cambian: el documento (`desde`, y la plantilla), el guardado del cuestionario (acepta `{definicion, cuadro_guia}`), la exportación real y simulada (C84 y C85), el intento del puesto (devuelve `rotacion`), el link de prueba, y `POST /api/estacion/llamada/transferir`, que ahora responde 400 «comando inválido». El motor del servidor sigue a C84 y C86 |
| Cloud Run | **Ninguna imagen.** Las cuatro (`ari`, `pacer`, `sala` y `descargas`) copian `invoke/`, `schemas/`, `requirements.txt` y su `services/…`. `services/`, `infra/cloudrun/` y `requirements.txt` no cambian; `invoke/` y `schemas/` sí. De lo que cambia, `ari`, `pacer` y `descargas` no cargan nada. `sala` carga módulos que cambian (`cuestionario.py`, que lee `schemas/cuestionario.schema.json` al cargarse, y `muestra.py`), pero sus rutas (la ficha del caso, el latido y la foto de la sala) no ejecutan nada de lo que cambió: el motor corre en Functions y en el navegador. Por eso **no se corta ninguna llamada** |
| Hosting | En administración, **Plantilla del documento**. En el editor, **Con cambios…**, el desplegable de orden (**Como está escrito / Aleatorizar / Rotar**) y **Rotar bloques entre sí (C84)**, **Tienen que sumar** en una columna numérica, la duración y los avisos de fatiga en **Simular**, el cuadro guardado con **Empezar de cero** y **Borrar el cuadro guardado**, y la revisión de cada comentario. En el puesto, el link de prueba y la vista previa, el total por columna y el motor con **Rotar**. En el link de prueba, **Comentar una pregunta** |

No cambia nada del PBX, de las variables de Functions ni de `web/js/config.js`. C87 solo suma `gcp-storage-emulator` a `requirements-dev.txt`, que ninguna imagen instala.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: la foto de antes y migrar a `0041` | No. Mientras se arma el índice de la `0041`, la base no acepta eventos y los puestos esperan (ver abajo) | 15 minutos |
| C | Functions | No | 5 minutos |
| D | Hosting, y que la sala recargue | No | 10 minutos |
| E | Una sola vez: la plantilla de Equipos | No | 5 minutos |
| F | Prueba de C81 a C89 | No | 50 minutos |

**El índice de la `0041`.** `CREATE INDEX evento_rotacion_idx` va sin `CONCURRENTLY` (una migración corre en una transacción, y `CONCURRENTLY` no puede). Mientras se arma, los `INSERT` en `invoke.evento` **esperan**: no fallan ni se pierden, se escriben cuando termina. Para un puesto es una pausa; el audio no pasa por la base, así que ninguna llamada se corta. Se midió en una base descartable con PostgreSQL 16, 4 CPU y 1.000.000 de eventos (223 MB, 566 MB con índices):

| Caso | Tiempo |
| --- | --- |
| Caché caliente (tres corridas) | 70 ms |
| Caché del sistema vaciada | 192 ms |
| Sin trabajadores paralelos | 123 ms |
| Con 100.000 eventos ya con ordinal (entran al índice) | 123 ms |
| La `0041` entera por `scripts/migrar.py`, con la caché vaciada | 0,27 s |

Crece más o menos en proporción al tamaño de `invoke.evento`: unos **0,2 s por millón de eventos** en el peor caso medido, 1 a 2 s para 10 millones. El índice arranca casi vacío (8 KB), porque los eventos de antes no tienen ordinal. B2 dice cuántos eventos hay:

- **Hasta 20 millones** (unos 4 s en el peor caso): **se puede hacer en horario de sala.** Los puestos esperan esos segundos, como en cualquier migración anterior.
- **Más de 20 millones**: hacé la parte B **fuera de horario**, con la sala vacía.

Las otras tres migraciones son instantáneas: agregan una tabla vacía y columnas sin valor por defecto en tablas chicas.

**El orden es obligatorio: Base (B) → Functions (C) → Hosting (D), en la misma ventana.**

- **Base antes que Functions.** Las Functions nuevas leen la plantilla (`0038`) y la revisión de los comentarios (`0040`). Las Functions viejas, en cambio, andan con la base nueva: el disparador de la `0040` completa la revisión de lo que insertan y el de la `0041` agrega una clave a `datos` que no leen.
- **Functions antes que Hosting (C88).** El editor nuevo manda el cuadro de la simulación en el mismo guardado, como `{definicion, cuadro_guia}`. Las Functions viejas lo leerían como si fuera la definición, el esquema la rechazaría y **no se podría guardar ningún borrador**. Al revés anda: las Functions nuevas aceptan también el cuerpo de siempre.
- **Functions y Hosting juntos (C84 y C86).** El motor del navegador y el del servidor tienen que armar el mismo orden y validar lo mismo: si no, el servidor rechaza completas válidas. Por eso D va enseguida de C, y la sala recarga el puesto en D.

**Rotar espera a C69 y a que recargue la sala.** C84 vuelve a usar la palabra «rotar» que C69 sacó del editor, con otro significado. Antes de publicar un cuestionario con **Rotar**:

1. C64 a C69 tiene que estar aplicado (lo comprueba «Antes de empezar»).
2. Todos los puestos tienen que haber recargado después de D. Un puesto con el `motor.js` anterior baraja lo que dice «Rotar» e ignora **Rotar bloques entre sí**: arma otro orden que el servidor, y el servidor rechaza la entrevista al terminarla.

Lo mismo vale para **Tienen que sumar** en una columna de tabla: un puesto sin recargar no controla el total, y el servidor rechaza la entrevista al terminarla. Hasta que la sala recargó, que investigación no publique cuestionarios que usen cualquiera de las dos cosas. Ninguno de los cuestionarios de hoy las usa: B3 lo comprueba.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte E, un usuario **administrador** y el archivo `infra/plantilla/logo-equipos.png` del repositorio (el logo que entregó Equipos, PNG de 450 × 149 píxeles con fondo transparente).
- Para la parte F:
  - un usuario **administrador**, una **investigadora** (abajo, Inés) y **un encuestador de prueba** (abajo, Ana), cada uno en su navegador;
  - un **estudio de prueba** activo (abajo, «Prueba A») con casos pendientes, Ana asignada y un cuestionario publicado, que tenga al menos una pregunta con **Precargar**. Inés va a trabajar sobre su borrador: si ya tiene uno con cambios de alguien, usá otro estudio de prueba.

**C64 a C69 y C70 a C80 aplicados.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de `DESPLIEGUE - C64 a C69 …` y `DESPLIEGUE - C70 a C80 …` empiezan con ✔. La de `DESPLIEGUE - C81 a C89 …` empieza con ✘: es lo que falta. Si C64 a C69 o C70 a C80 tienen ✘, aplicá antes esas guías.

**Shell.** Si tu terminal es zsh (macOS), corré esto primero en cada terminal nueva:

```bash
setopt interactivecomments
```

---

## Parte A — Tu máquina

### A1. Traer la versión nueva

**Dónde:** tu máquina, en la raíz del repositorio.

```bash
git fetch
git checkout VERSION
git status --short
ls web/js/config.js db/migrations/0038_plantilla_del_documento.sql db/migrations/0039_cuadro_de_la_simulacion.sql db/migrations/0040_comentar_desde_el_link.sql db/migrations/0041_rotacion.sql web/js/plantilla-documento.js web/js/duracion-simulada.js infra/plantilla/logo-equipos.png
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los ocho archivos sin error y el segundo dice `0041_rotacion.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

---

## Parte B — Base (VM `pbx`)

Avisale a investigación que **no guarde en el editor** durante la parte B (unos minutos): B3 compara los cuestionarios antes y después de migrar.

### B1. Entrar y pasar el repositorio a la versión nueva

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0041_rotacion.sql && echo "la versión trae C81 a C89"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c81.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun services requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C81 a C89`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, las imágenes de Cloud Run, el código de los servicios ni sus dependencias. Es la razón por la que esta guía no reconstruye ninguna imagen.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c81.commit)`.

### B2. La foto de antes

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

La `0041` agrega un disparador en `invoke.evento`, la `0039` una columna en `invoke.cuestionario` y la `0040` un disparador en `invoke.comentario_cuestionario`. Ninguna tiene que cambiar nada de lo que hay, así que antes de migrar se anotan, a un instante fijo (`CORTE`), los conteos de todos los estudios, los cuestionarios y los comentarios. La última consulta dice cuántos eventos hay, para decidir si el índice de la `0041` se arma en horario de sala.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()")
echo "$CORTE" | tee ~/corte-c81.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$CORTE') FROM invoke.estudio ORDER BY id" > ~/conteos-antes-c81.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, estudio_id, version, revision, md5(definicion::text) FROM invoke.cuestionario ORDER BY id" > ~/cuestionarios-antes-c81.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, cuestionario_id, elemento, autor, md5(texto) FROM invoke.comentario_cuestionario ORDER BY id" > ~/comentarios-antes-c81.txt
wc -l ~/conteos-antes-c81.txt ~/cuestionarios-antes-c81.txt ~/comentarios-antes-c81.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*), pg_size_pretty(pg_total_relation_size('invoke.evento')) FROM invoke.evento"
```

**Comprobá:**

- El `echo` muestra una fecha y hora, y `wc -l` cuenta una línea por estudio, una por versión de cuestionario y una por comentario.
- La última línea dice cuántos eventos hay y cuánto ocupan, por ejemplo `1834201|412 MB`. **Hasta 20.000.000**, seguí ahora. **Más**, pará acá y volvé a empezar B2 fuera de horario («Cuándo y cuánto tarda»).

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0038_plantilla_del_documento.sql`, `aplicada 0039_cuadro_de_la_simulacion.sql`, `aplicada 0040_comentar_desde_el_link.sql` y `aplicada 0041_rotacion.sql`, y termina con `accesos verificados`.

Ahora, la comparación con la foto de B2:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$(cat ~/corte-c81.txt)') FROM invoke.estudio ORDER BY id" | diff ~/conteos-antes-c81.txt - && echo "los conteos no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, estudio_id, version, revision, md5(definicion::text) FROM invoke.cuestionario ORDER BY id" | diff ~/cuestionarios-antes-c81.txt - && echo "los cuestionarios no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, cuestionario_id, elemento, autor, md5(texto) FROM invoke.comentario_cuestionario ORDER BY id" | diff ~/comentarios-antes-c81.txt - && echo "los comentarios no cambiaron"
```

Y lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.plantilla_documento" -c \
  "SELECT string_agg(conname, ' ' ORDER BY conname) FROM pg_constraint WHERE conname IN ('plantilla_documento_logo_completo', 'plantilla_documento_logo_firma', 'cuestionario_cuadro_guia_forma', 'comentario_link_completo')" -c \
  "SELECT string_agg(tgname, ' ' ORDER BY tgname) FROM pg_trigger WHERE tgname IN ('evento_rotacion', 'comentario_cuestionario_controlar') AND NOT tgisinternal" -c \
  "SELECT string_agg(indexname, ' ' ORDER BY indexname) FROM pg_indexes WHERE schemaname = 'invoke' AND indexname IN ('evento_rotacion_idx', 'comentario_cuestionario_link_idx')"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FILTER (WHERE revision IS NULL AND link_prueba_id IS NULL), count(*) FROM invoke.comentario_cuestionario" -c \
  "SELECT count(*) FILTER (WHERE cuadro_guia IS NOT NULL) FROM invoke.cuestionario" -c \
  "SELECT count(*) FROM invoke.cuestionario WHERE jsonb_path_exists(definicion, '\$.bloques[*].pantallas[*].preguntas[*].columnas[*].total') OR definicion::text LIKE '%\"rotar%'" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.plantilla_documento', 'INSERT'), has_table_privilege('invoke_app', 'invoke.plantilla_documento', 'UPDATE'), has_table_privilege('invoke_app', 'invoke.plantilla_documento_vigente', 'SELECT')"
```

**Comprobá**, consulta por consulta:

1. `los conteos no cambiaron`, sin ninguna línea de `diff` antes: los disparadores nuevos no movieron ningún número.
2. `los cuestionarios no cambiaron`: la `0039` no tocó ninguna definición ni revisión.
3. `los comentarios no cambiaron`.
4. `0`: la plantilla arranca vacía, así que el documento sigue saliendo como antes hasta la parte E.
5. `comentario_link_completo cuestionario_cuadro_guia_forma plantilla_documento_logo_completo plantilla_documento_logo_firma`.
6. `comentario_cuestionario_controlar evento_rotacion`.
7. `comentario_cuestionario_link_idx evento_rotacion_idx`.
8. Dos números iguales: todos los comentarios de antes son internos y quedan sin revisión (no hay cómo saberla).
9. `0`: ningún cuestionario tiene todavía un cuadro guardado.
10. `0`: ningún cuestionario usa **Rotar** ni un total por columna (el esquema anterior no los admitía).
11. `t|f|t`: la aplicación agrega filas a la plantilla y lee la vigente, pero no cambia una fila guardada.

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Cada migración se aplica en una transacción: la que falló se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el 1, el 2 o el 3 muestran diferencias, **no sigas**: guardá la salida del `diff` y pasásela a desarrollo. No despliegues C ni D. (Si alguien guardó en el editor durante la parte B, el 2 muestra esa versión con otra revisión: es eso y no la migración.)

**Volver atrás:** las migraciones no se deshacen. Lo que agregan no cambia nada para la versión que sigue corriendo: ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN` y `CORTE`: las partes E y F la vuelven a usar. Las partes C y D van en otra terminal, en tu máquina, **enseguida**.

---

## Parte C — Functions

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh functions
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### C2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in plantilla-documento cuestionarios/1/duracion-real; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -X POST -H 'Content-Type: application/json' -d '{"token": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}' https://$PROYECTO.web.app/api/prueba/comentar
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `plantilla-documento 401` y `cuestionarios/1/duracion-real 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. `{"error": "El link no es válido.", "detalle": {"motivo": "invalido"}}`: la ruta pública de C89 existe y valida el token como las demás del link. Las Functions viejas responden `{"error": "no encontrado"}`.

**Si algo falla:** si alguna ruta da `404` o el tercero dice `no encontrado`, repetí C1. No sigas con D hasta que dé: el editor nuevo con las Functions viejas no puede guardar.

---

## Parte D — Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
```

Contestá `s` solo si dice `Desplegando a: invoke-equipos`.

### D2. Comprobá

```bash
source ~/invoke-despliegue.env
for js in plantilla-documento.js:TIPOGRAFIAS editor_herramientas.js:documentoConCambios duracion-simulada.js:PALABRAS_POR_MINUTO preguntas.js:conTotales guia-simulada.js:cuadroDesdeGuardado prueba-reglas.js:preguntasComentables; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
curl -s https://$PROYECTO.web.app/js/motor.js | grep -c "export function rotar"
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Siete números mayores que `0`: administración, el editor, el puesto, el link de prueba y el motor están publicados.
- La línea de `DESPLIEGUE - C81 a C89 …` empieza con ✔ y dice `(+ a mano: …)`: la plantilla se carga en la parte E.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a administración e investigación que recarguen sus pantallas. **A investigación, además:**

- El orden de bloques, pantallas, opciones y filas ahora es un desplegable: **Como está escrito**, **Aleatorizar** o **Rotar** (ver «Editor de cuestionario» en `docs/manual.md`).
- **No publiquen un cuestionario con Rotar ni con un total por columna hasta que la sala confirme que recargó** («Cuándo y cuánto tarda»).

**Si algo falla:** si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o repetí D1.

---

## Parte E — Una sola vez: la plantilla de Equipos

**Dónde:** el navegador del administrador, en la computadora donde está el repositorio (para elegir el logo), y la terminal de la VM.

1. **Administración → Plantilla del documento** (en la sección Casa). Arriba dice «Todavía no se cargó una plantilla: los documentos salen con el formato de siempre, sin logo.»
2. En **Logo**, elegí el archivo `infra/plantilla/logo-equipos.png` del repositorio. Debajo dice `logo-equipos.png (nuevo, se guarda con Guardar)` y la **Vista previa** lo muestra.
3. **Tipografía**: Montserrat. **Color de los títulos**: el naranja que viene (#E96436). **Pie de página**: `Equipos Consultores`, sin nada más.
4. **Guardar**. Aparece «Plantilla guardada: se aplica a la próxima exportación.» y arriba «Vigente desde … · …. Se aplica a la próxima exportación de cualquier cuestionario; no hace falta desplegar.». **Logo** dice `PNG, 450 × 149 px`.

En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT activa, logo_tipo, logo_ancho_px, logo_alto_px, octet_length(logo), tipografia, color, pie FROM invoke.plantilla_documento_vigente"
```

**Comprobá:** `t|image/png|450|149|31162|Montserrat|#E96436|Equipos Consultores`.

**Si algo falla:** si al elegir el archivo aparece un aviso, no es el PNG del repositorio (la pantalla acepta PNG o JPEG de hasta 1 MB). Si **Guardar** responde un error, el mensaje dice qué no sirve; nada se guardó.

**Volver atrás:** **Quitar la plantilla**, en la misma pantalla. No hace falta desplegar: el próximo documento sale con el formato de antes. El logo y el pie quedan guardados, y **Guardar** los vuelve a aplicar.

---

## Parte F — Prueba

**Dónde:** el navegador, con los usuarios de «Antes de empezar», y la terminal de la VM para las consultas. Inés trabaja en el borrador de Prueba A.

### C81. El documento con la plantilla

1. Inés abre el **Editor** y Prueba A. **Descargar PDF**: arriba de la portada está el logo, los títulos van en naranja y en Montserrat, y cada página dice al pie «Equipos Consultores». Si lo abierto es un borrador, debajo del pie dice en rojo «BORRADOR — no es la versión que se aplica» (R81.1).
2. **Documento Word**: el mismo logo, los títulos naranjas y el mismo pie. Si la computadora no tiene Montserrat, Word la reemplaza: es esperable.
3. El administrador cambia el **Pie de página** a `Equipos Consultores - prueba` y **Guardar**. Inés vuelve a tocar **Descargar PDF**: el pie nuevo ya está, sin desplegar nada (R81.2). El administrador lo vuelve a `Equipos Consultores` y **Guardar**.
4. Inés, en **Administración → Plantilla del documento**, ve lo mismo sin poder cambiarlo: «Solo administración cambia la plantilla.»

### C82. Con cambios…

5. Inés cambia el texto de una pregunta y toca **Con cambios…**. Pregunta «El documento sale de la versión guardada. ¿Guardás el borrador ahora?»: **Aceptar**. El diálogo **Documento con cambios…** lista las otras versiones del estudio; elegí la publicada y **Descargar PDF**.
6. Al final, en página nueva: «Anexo · Cambios desde la versión N», «De vN a vM: 1 diferencia.» (o las que haya) y el cambio de texto, con el antes y el después. **Comparar con…** la misma versión muestra lo mismo (R82.2). El **Documento Word** de siempre (el botón de la barra) sale sin anexo (R82.1).

### C83. Duración estimada y avisos de fatiga

7. **Simular** con 500 entrevistas. El informe tiene **Duración estimada**: una tabla con **Todos** y **Completas (fin 3)**, con mediana y percentil 90 en minutos:segundos (R83.1). Si Prueba A tiene completas de la versión publicada, hay una columna **Real (vN, K completas)**; si no, una línea gris dice por qué (R83.5).
8. Cambiá **Palabras por minuto** de 150 a 130: las cifras suben enseguida, y el número de entrevistas y la semilla de arriba no cambian, porque no volvió a simular (R83.3). Volvelo a 150.
9. **Avisos de fatiga** lista las grillas de más de 10 filas, las rachas de más de 3 preguntas abiertas seguidas y los recorridos de más de 20 minutos, cada uno con dónde está; si no hay, lo dice (R83.4).

### C88. El cuadro se guarda con el borrador

10. Si el cuestionario usa propiedades de guía, el diálogo de **Simular** tiene **Guía simulada** y una línea que dice dónde está el cuadro. Cambiá alguna cantidad, **Simular**: la línea dice «El cuadro cambió: se guarda con Guardar.» y el editor marca «Cambios sin guardar». Cerrá el diálogo y **Guardar**.
11. Inés cierra el navegador, o abre otro (o una ventana privada), y vuelve a Prueba A. **Simular**: el cuadro es el que dejó, con la misma N, y la línea dice «Cuadro guardado con el borrador.» (R88.1).
12. **Borrar el cuadro guardado** y **Guardar**: al volver a abrir **Simular** el cuadro es el inicial, como antes de C88 (R88.2).

Si el cuestionario de Prueba A no usa ninguna propiedad de guía, el diálogo no tiene cuadro: saltá del 10 al 13.

### C84, C85 y C86. Rotar, la precarga corregida y el total por columna

13. Inés elige una pregunta simple con cuatro opciones o más. En **Orden de las opciones: Aleatorizar opciones o Rotar** elige **Rotar**: la estructura la marca con 🔄 (🔀 es Aleatorizar). En el cuestionario, debajo de **Aleatorizar bloques entre sí (C42)**, está **Rotar bloques entre sí (C84)**.
14. **Simular** con 100 entrevistas y, abajo, **Excel**. En la hoja de datos, al final, la columna `_ORDEN_OPCIONES_` de esa pregunta trae los códigos en el orden mostrado, separados por coma: cada opción movible aparece primera el mismo número de veces (25 cada una con cuatro), y las fijas siempre en su lugar (R84.1, R84.4). Al lado de la pregunta precargada está `P.corregida` (con el nombre de esa pregunta), y la hoja del diccionario trae «0 No corregida», «1 Corregida» y «2 No se vio» (C85; en la simulación sale casi siempre 1, porque el simulador no precarga).
15. Inés agrega una pregunta de tipo **tabla** con una columna numérica y, en esa columna, **Tienen que sumar** 100: la lista de columnas dice «· suman 100». En la vista previa carga filas que suman 90: debajo de la columna, en la fila **Total**, dice «90 de 100», y **Siguiente** no deja seguir: «Columna «…»: La suma tiene que dar 100 (da 90)». Con 100, avanza (R86.1 a R86.4).
16. **No guardes** los cambios de 13 y 15: **↶ Deshacer** hasta volver al borrador del paso 12. Mientras la sala no haya recargado, ese borrador no se publica.

### C84 en el puesto. El ordinal de rotación

17. Ana, en Prueba A, con un caso en mano: **4 Contesta** y **Acepta**. El cuestionario se abre como siempre. Clasificá como corresponda (puede ser **Interrumpida**).
18. En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estudio_id, caso_id, datos ->> 'rotacion' FROM invoke.evento WHERE tipo = 'encuesta_iniciada' AND ocurrido_en > '$(cat ~/corte-c81.txt)' ORDER BY id DESC LIMIT 5" -c \
  "SELECT count(*) FROM invoke.comando_telefonia WHERE tipo = 'transferir' AND creado_en > '$(cat ~/corte-c81.txt)'"
```

**Comprobá:** cada `encuesta_iniciada` desde la migración trae un número en la tercera columna (`0` para la primera entrevista del estudio desde la `0041`, `1` la siguiente…): lo puso la base (R84.3). La segunda consulta da `0`: el puesto no encoló ningún `transferir`.

### C89. Comentar desde el link de prueba

19. Inés: **Links de prueba → Generar otro link**, **📋 Copiar el link** y abrilo en otra ventana. Empezá una entrevista. Debajo de los botones está **Comentar una pregunta** (o «Comentar la pregunta P…», si la pantalla tiene una sola): elegí la pregunta, escribí «prueba de despliegue» y **Enviar comentario** (R89.1).
20. En el editor, **Comentarios** (y el 💬 de esa pregunta en la estructura): el comentario está, con el nombre del link como autor y «vN rev. M» (R89.2, R89.3).
21. Inés cambia algo y **Guardar**: el comentario del link se ve con borde punteado y «sobre una revisión anterior» (R89.4). Lo marca con **Resolver**.
22. Inés revoca el link en **Links de prueba**. En la ventana del link, volver a comentar da el mismo aviso que abrir el link: la página pasa a «No se puede abrir» y «Este link fue revocado: ya no abre.» (R89.5).
23. Descartá los cambios del paso 21 si no los querés: **↶ Deshacer** y **Guardar**.

### C87 y transferir

24. **C87** no tiene nada que probar en el entorno: es una prueba de la batería (`tests/test_c87_zip_gcs.py`), que corre en CI sin credenciales de GCP. Su comprobación es que CI pasó en el PR. **Transferir** se comprobó en el paso 18; el puesto nunca tuvo el botón.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: más de 20 millones de eventos | No es una falla: hacé la parte B fuera de horario, con la sala vacía. El índice tarda unos 0,2 s por millón de eventos |
| B3: la migración falla | El mensaje dice por qué. La migración que falló se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: tarda y los puestos se quedan esperando | Es el índice de la `0041`: los eventos esperan y se escriben cuando termina. No interrumpas la migración: si se corta, se deshace entera y hay que repetirla |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: alguno de los tres `diff` muestra diferencias | Un disparador o la columna nueva cambió algo que no debía. No despliegues C ni D; pasale el `diff` a desarrollo. Si es una sola versión de cuestionario con otra revisión, alguien guardó en el editor durante la parte B |
| Entre B y C: el editor da un error con `cached plan must not change result type` | Una instancia de las Functions viejas tenía preparada una consulta a `invoke.cuestionario` o a `invoke.comentario_cuestionario`, que ganaron columnas. Se cura con C1: seguí con C |
| C2: alguna ruta da `404`, o comentar dice `no encontrado` | Functions no se desplegó: repetí C1 |
| D o F: «cuestionario inválido» al **Guardar** en el editor | El editor nuevo está hablando con Functions viejas (D antes que C). Repetí C1 y volvé a guardar; nada se perdió, los cambios siguen en el navegador |
| D2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí D1 |
| E: «Guardar» responde un error | El mensaje dice qué no sirve (tipo o tamaño del logo, pie de más de una línea o con caracteres raros). Nada se guardó |
| E: la pantalla «Plantilla del documento» no aparece | Hosting viejo: recargá forzando. Si aparece y da error al abrir, Functions es la vieja: repetí C1 |
| F1: el PDF sale sin logo | La plantilla no quedó vigente: mirá la consulta de E. Si dice `f` en la primera columna, alguien tocó **Quitar la plantilla**: **Guardar** la vuelve a aplicar |
| F5: **Con cambios…** dice que no hay otra versión | El estudio tiene una sola versión: publicá o guardá otra antes |
| F6: el anexo no aparece | Functions vieja, que ignora `desde`: repetí C1 |
| F7: no aparece la columna **Real** | Es lo esperado sin completas de la versión publicada: la línea gris dice por qué. Si no hay ni línea, la ruta `duracion-real` falló: mirá C2 |
| F10: «La simulación corrió, pero este cuadro no se guarda con el borrador: …» | El cuadro pasa un tope del servidor (propiedades, filas o tamaño) y el aviso dice cuál. Queda el cuadro guardado antes, y el cuestionario se guarda igual |
| Un encuestador: «la entrevista no está completa» en un cuestionario con **Rotar** o con un total por columna | Ese puesto tiene el `motor.js` anterior: que recargue forzando y retome. Para evitarlo, no se publican esos cuestionarios hasta que la sala recargó |
| F19: no aparece **Comentar una pregunta** | La pantalla no tiene preguntas que se vean (solo texto), o Hosting viejo en esa ventana: recargá forzando |
| F19: «El link ya llegó a su tope de comentarios.» | Cada link admite 20 comentarios por cada entrevista de su tope. Generá otro link |
| F19: «esa pregunta no está en la pantalla» o «la entrevista ya terminó: empezá otra» | La página quedó desfasada (la entrevista avanzó o terminó en otra ventana). Recargala y volvé a comentar, o empezá otra entrevista |
| F18: la tercera columna está vacía | La `0041` no se aplicó: mirá B3 |

## Volver atrás

Primero el Hosting y después las Functions: al revés que la ida, para que el editor nuevo nunca hable con Functions viejas (C88). Las imágenes de Cloud Run y el PBX no cambiaron: no hay nada que volver.

**Antes de volver, mirá si algún cuestionario ya usa lo nuevo.** En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT q.id, e.codigo, q.version, q.publicado_en IS NOT NULL FROM invoke.cuestionario q JOIN invoke.estudio e ON e.id = q.estudio_id WHERE jsonb_path_exists(q.definicion, '\$.bloques[*].pantallas[*].preguntas[*].columnas[*].total') OR q.definicion::text LIKE '%\"rotar%' ORDER BY q.id"
```

Si lista alguno, hablalo con investigación antes de volver: la versión anterior no deja guardar un borrador con **Rotar** ni con un total por columna (su esquema no los admite), trata **Rotar** como **Aleatorizar** e ignora **Rotar bloques entre sí**, y no controla el total de la columna. Lo más simple es cambiar esos cuestionarios a **Aleatorizar** y sacar el total antes de volver.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Avisale a la sala que recargue el puesto.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/plantilla-documento` da `404`.
3. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c81.commit)`.

**Las migraciones no se deshacen y pueden quedar.** Lo que agregan no cambia nada para la versión anterior:

- La `0038` agrega una tabla y una vista que la versión anterior no lee. El documento vuelve a salir sin plantilla, aunque la plantilla siga cargada.
- La `0039` agrega una columna sin valor por defecto que la versión anterior no pide (la vista `cuestionario_vigente`, que lee el puesto, no la tiene). Los cuadros guardados quedan ahí y vuelven si se despliega de nuevo esta versión.
- La `0040` agrega dos columnas que admiten vacío y un disparador. Las Functions anteriores insertan comentarios sin esas columnas y el disparador completa la revisión; resolver un comentario sigue andando. Lo único que el disparador impide es editar el texto de un comentario, que ninguna versión hace. Los comentarios que llegaron por un link se ven como cualquier otro, con el nombre del link como autor.
- La `0041` agrega un disparador que suma `rotacion` a los `datos` del `encuesta_iniciada`, una clave que la versión anterior no lee, y un índice parcial. Los hechos con ordinal quedan, como cualquier hecho (ADR-002).

Si alguna vez hiciera falta sacar una, se hace con una migración **nueva** (por ejemplo, `DROP TRIGGER evento_rotacion ON invoke.evento`), nunca editando la aplicada (regla 4).

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: la plantilla solo se agrega, un comentario del link lleva el nombre del link y la revisión de su foto, un link vencido o revocado no comenta, y cada caso conserva su ordinal de rotación.
