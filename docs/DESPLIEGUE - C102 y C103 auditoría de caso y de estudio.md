# Desplegar C102 y C103: auditoría de caso y de estudio — INVOKE 2

Dec 28, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C102 y C103 auditoría de caso y de estudio.md`. Los pasos se siguen en orden. Lo que trae:

- **R102.1 y R102.2. Cada evento, en palabras.** Una sola traducción (`invoke/dominio/auditoria.py`) convierte cada evento del log en una fila con fecha, hora, caso, identificador, número, evento, descripción, encuestador, autor, llamada y detalle. Cada uno de los 62 tipos es operativo o técnico, y un test falla si un tipo nuevo no tiene traducción ni grupo.
- **R102.3. La auditoría queda registrada.** Dos hechos nuevos: `auditoria_consultada` (cada búsqueda de un caso) y `auditoria_descargada` (cada descarga, de caso o de estudio, directa o por la cola), con quién lo hizo. La base los valida.
- **R102.4. Acceso.** Supervisión y administración, a todos los estudios, también los cerrados. Investigación no. La base lo vuelve a mirar con `invoke.puede_auditar`.
- **C102 (R102.5 a R102.7). Auditoría de caso.** En la consola de supervisión, sección nueva **Auditoría**: se elige el estudio, se escribe un teléfono como sea y se ve la historia completa de cada caso que lo tiene, por la muestra o por las llamadas. Las llamadas al número buscado salen resaltadas, con las casillas **Incluir técnicos** y **Solo este número**. **Descargar** baja lo que se ve en CSV, y **Descargar todos**, todos los casos del número.
- **C103 (R103.1 y R103.2). Auditoría de estudio.** Todos los eventos de un estudio, filtrados por fechas, encuestador y tipo, con el total y las primeras 50 filas. Hasta 50.000 eventos el CSV se baja en el momento. Con más, se arma en el trabajo `descargas` y se baja desde **Mis descargas**.
- **P1. «Ver auditoría» desde la ficha del caso**: en **Corregir clasificaciones**, la ficha del caso abre su auditoría. Los filtros guardados con nombre (el otro P1) no entran en esta entrega (DI-230).

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión: en una base vacía la `0047` arma los dos índices sola. Lo único que se hace aparte, una sola vez, es la parte F de esta guía (validar el CHECK de `invoke.evento`).

La guía supone aplicado C101 (`docs/DESPLIEGUE - C101 respuestas fuera del recorrido.md`), es decir, la base en la migración `0046` y su CHECK validado.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base, antes de migrar | Dos índices nuevos sobre `invoke.evento`, armados con `CREATE INDEX CONCURRENTLY` en la parte B2, porque una migración corre en una transacción y ahí `CONCURRENTLY` no se puede (DI-233):<ul><li>`evento_auditoria_idx`: estudio, fecha e id, con tipo, participante y llamada adentro. Da el total y la vista previa de C103 sin leer la tabla.</li><li>`evento_auditoria_numero_idx`: el número de cada `llamada_originada` con caso. Es la búsqueda de C102 por un número que se llamó.</li></ul>Ocupan entre 90 y 140 B por evento: unos 140 MB por millón |
| Base | Una migración, `0047_auditoria_de_caso_y_de_estudio.sql`:<ul><li>una **guarda**: si alguno de los dos índices quedó inválido o con otra definición, o si falta y `invoke.evento` tiene más de un millón de filas, falla sin cambiar nada y manda a B2. Después, los dos índices con `IF NOT EXISTS`: en producción ya están, y en los tests y las bases nuevas se arman ahí;</li><li>suma el tipo `auditoria` (formato `csv`) a los CHECK `descarga_tipo_check` y `descarga_formato_check` de `invoke.descarga`, para la cola de C103;</li><li>agrega `invoke.puede_auditar` (el acceso), tres funciones de consulta (`auditoria_casos_por_numero`, `auditoria_eventos_caso` y `auditoria_estudio_eventos`), `invoke.pedir_auditoria` (el pedido a la cola) y el disparador `evento_validar_auditoria`, que valida los dos hechos nuevos;</li><li>reemplaza `invoke.enlace_descarga()`: la auditoría vuelve a mirar el rol de quien la pidió, y lo de antes queda igual;</li><li>**cinco GRANT nuevos** a `invoke_app`, ya en `db/accesos_esperados.txt`;</li><li>al final, el CHECK `evento_tipo_check` de `invoke.evento` con los tipos nuevos `auditoria_consultada` y `auditoria_descargada`. **Queda `NOT VALID`**: no recorre la tabla, y se valida en la parte F.</li></ul>La migración no cambia ningún caso, respuesta, cuota ni reporte |
| Functions | Rutas nuevas, solo supervisión y administración:<ul><li>C102: `POST /api/auditoria/estudios/{id}/caso` (la búsqueda), `POST /api/auditoria/casos/{id}` (un caso por su número, desde la ficha o desde C103) y `POST /api/auditoria/estudios/{id}/caso/descargar`. Son POST porque cada una deja un hecho.</li><li>C103: `GET /api/auditoria/estudios/{id}/eventos/opciones`, y `POST …/eventos/resumen`, `POST …/eventos/descargar` y `POST …/eventos/pedir`.</li></ul>Cambia una ruta: **Dejar** (dejar de escuchar) escribe `escucha_finalizada` con el estudio y la llamada, como ya tenía `escucha_iniciada`. Así entra en la auditoría de estudio (DI-232) |
| Cloud Run | Se construyen las cuatro imágenes y se despliega **solo el trabajo `descargas`**:<ul><li>`descargas`, **imagen nueva**: arma la auditoría de estudio que pasa de 50.000 eventos (`armar_auditoria`, que importa `invoke/servicios/auditoria.py` e `invoke/dominio/auditoria.py`). Un trabajo viejo no conoce el tipo nuevo: lo trataría como un pedido de grabaciones y lo dejaría en fallo.</li><li>`ari` y `pacer` **no**: de `invoke/` cargan `config`, `db`, `latidos`, `sesiones` y `dominio/telefonia` o `dominio/pacer`, que no cambian.</li><li>`sala` **no**: importa `supervision`, que cambia, pero solo usa `sala`, `indicadores_discador` y `reparto_del_dia`, además de `muestra.ficha_caso`, y nada de eso cambia. Lo que cambia en `supervision` (`dejar_de_escuchar`) lo sirve Functions.</li></ul>Ningún servicio se reinicia: **no se corta ninguna llamada** |
| Hosting | En la consola de supervisión:<ul><li>la sección **Auditoría**, con **Auditoría de caso** y **Auditoría de estudio** (`supervision.js` y `auditoria-reglas.js`);</li><li>**Ver auditoría** en la ficha del caso de **Corregir clasificaciones**;</li><li>la auditoría encolada en **Mis descargas**, con **Pedir de nuevo**.</li></ul>En `equipos.css`, el resaltado de la línea de tiempo y la barra lateral, que ahora se desplaza si no entra en la ventana: con la sección nueva, en una notebook no se llegaba a **Cerrar sesión** |

No cambia nada del PBX, de los Dockerfile, de `requirements.txt`, de las variables de Functions, de los secretos ni de `web/js/config.js`.

## Cuándo y cuánto tarda

**No corta llamadas. Hacé las partes B y F fuera de horario de campo**, o en la hora de menos movimiento. Hay tres razones:

- **Los índices de B2 no frenan la sala, pero cargan la base.** `CREATE INDEX CONCURRENTLY` deja escribir eventos mientras arma, pero lee `invoke.evento` dos veces y escribe unos 140 MB por millón de eventos. También espera a que terminen las transacciones abiertas en ese momento.
- **La migración frena un instante los eventos** (ver abajo).
- **El `VALIDATE CONSTRAINT` de la parte F** recorre la tabla entera, como en C90 a C99 y en C101.

Las partes C, D y E pueden ir en horario: la consola vieja no llama a las rutas nuevas, y las Functions nuevas no cambian nada de lo que usa el puesto. Igual conviene hacerlas enseguida de B, en orden.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la copia de la base | No | 10 minutos |
| B | VM `pbx`: la foto de antes, los dos índices y migrar a `0047` | No. Mientras se aplica la migración, los eventos esperan un instante | 20 minutos |
| C | El trabajo `descargas` | No | 15 minutos |
| D | Functions | No | 5 minutos |
| E | Hosting | No | 5 minutos |
| F | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| G | Prueba de cada criterio en un estudio de prueba y en el estudio más grande | Usa llamadas de prueba | 60 minutos |

**Cuánto tardan los índices.** En una base descartable con PostgreSQL 16 y 1.800.000 eventos, el grande tardó 1,6 s (137 MB) y el de las llamadas, 1,5 s (5,6 MB): los dos leen la tabla entera. Con eventos reales, que casi siempre traen llamada, el grande pesa más: unos 140 B por evento (DI-230). En Cloud SQL la lectura es más lenta: contá unos segundos por millón de eventos, más lo que tarde en terminar la transacción más vieja abierta (B1 la muestra).

**Cuánto frena la migración.** Los candados son los de la `0046`. Arranca con `lock_timeout` de 5 s, toma `invoke.evento` esperándolo y después `invoke.descarga` sin esperar: si `invoke.descarga` está ocupada, suelta todo y reintenta cada 50 ms. Mientras la tiene, los `INSERT` en `invoke.evento` **esperan**: no fallan ni se pierden. Con los índices ya armados en B2 es corta:

- la guarda solo mira el catálogo, y los `CREATE INDEX IF NOT EXISTS` no hacen nada;
- el CHECK de `invoke.evento` entra `NOT VALID` y no recorre la tabla;
- los dos CHECK de `invoke.descarga` sí la recorren, pero tiene unas pocas filas por día;
- lo demás son funciones y un disparador.

En la base descartable de 1.800.000 eventos, con los índices ya armados, migrar y verificar los accesos tardó 0,2 s. Si en 5 s no consigue los candados, **falla limpio** con `lock_not_available`, sin haber cambiado nada, y alcanza con repetir B3. **Sin B2, en una base de más de un millón de eventos, la `0047` no se aplica**: la guarda falla y lo dice. El `VALIDATE` de la parte F tardó 0,2 s con esos 1.800.000 eventos y toma un candado que no frena las escrituras.

**El orden es obligatorio: C101 aplicado → copia → foto (B1) → índices (B2) → migración (B3) → trabajo `descargas` (C) → Functions (D) → Hosting (E) → `VALIDATE` (F).**

- **Los índices antes que la migración.** Armarlos dentro de la migración frenaría los eventos mientras dura (unos 0,6 s por millón). La guarda de la `0047` se asegura de que estén y de que sean los que espera.
- **La base antes que el código.** Las rutas nuevas y el trabajo nuevo usan lo que agrega la `0047`. Lo viejo anda con la base nueva: nadie escribe todavía los tipos nuevos, y `enlace_descarga` hace lo mismo que antes con lo que ya existía.
- **El trabajo `descargas` antes que Functions.** Las Functions nuevas pueden encolar una auditoría de estudio (tipo `auditoria`) y lanzar el trabajo. Un trabajo viejo la tomaría como un pedido de grabaciones y la dejaría en fallo. El trabajo nuevo arma también todo lo de antes.
- **Functions antes que Hosting.** La consola nueva llama a rutas que las Functions viejas no tienen (`404`).
- **El `VALIDATE` al final (F)**, fuera de horario y por `psql`, a mano y con el nombre de la restricción. **No uses un script genérico que valide todo lo que esté `NOT VALID`**: `telefono_discable` queda así **a propósito** (DI-44). Desde B3 hasta F, las líneas de C90 a C99, de C101 y de esta guía en el verificador dan ✘, porque miran el mismo `evento_tipo_check`, que la `0047` reemplaza. Es esperable.

**Lo que cambia para la sala apenas está desplegado:**

- Nada en el puesto ni en el discador.
- En la consola de supervisión y administración aparece la sección **Auditoría**. Cada búsqueda y cada descarga quedan registradas con el nombre de quien la hizo, y la administración las ve en la propia auditoría de estudio.
- La investigación no ve la sección: sigue entrando a la consola solo para **Detalle de llamadas**.
- Las escuchas que terminen desde ahora quedan con su estudio. Las anteriores no aparecen en la auditoría de estudio: el log no se cambia (ADR-002).

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` (define `PROYECTO`, `REGION` y `ZONA`) y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo** para B y F.
- Para la parte G:
  - un usuario **administrador** (abajo, Adm), un **supervisor** (abajo, Sup), una **investigadora** (abajo, Inés) y **una encuestadora de prueba** (abajo, Ana), cada uno en su navegador;
  - **dos teléfonos de gente del equipo** para las llamadas de prueba (abajo, el teléfono A y el teléfono B).
  - El estudio de prueba lo armás en G1.

**C101 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- La línea de `DESPLIEGUE - C101 respuestas fuera del recorrido.md` empieza con ✔.
- La de `DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md` empieza con ✘: es lo que falta.
- Si C101 tiene ✘, aplicá antes esa guía. Si lo único que le falta es `restricción evento_tipo_check de invoke.evento validada`, hacé primero su parte F, que tarda 5 minutos. Así esta parte F parte de un CHECK validado.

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
ls web/js/config.js db/migrations/0047_auditoria_de_caso_y_de_estudio.sql invoke/dominio/auditoria.py invoke/servicios/auditoria.py web/js/auditoria-reglas.js
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los cinco archivos sin error y el segundo dice `0047_auditoria_de_caso_y_de_estudio.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de tocarla, una copia a mano con nombre:

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C102 y C103"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C102 y C103` y su estado es `SUCCESSFUL`.

**Si algo falla:** si el estado queda en `RUNNING`, esperá un minuto y repetí el `list`. Si dice `FAILED`, no sigas: el mensaje de la consola de Cloud SQL (Backups) dice por qué.

---

## Parte B — Base (VM `pbx`)

### B1. Entrar, pasar el repositorio a la versión nueva y la foto de antes

**Dónde:** tu máquina, para entrar; después, la VM.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0047_auditoria_de_caso_y_de_estudio.sql && echo "la versión trae C102 y C103"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c102.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C102 y C103`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, los Dockerfile de Cloud Run ni las dependencias.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

Ahora, la foto. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`. Las consultas dicen cuántos eventos hay, cuánto van a ocupar los índices, cuánto disco hay y si hay transacciones viejas abiertas, que harían esperar a B2:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
gcloud sql instances describe invoke --format='value(settings.dataDiskSizeGb,settings.storageAutoResize)'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT count(*), pg_size_pretty(pg_total_relation_size('invoke.evento')), pg_size_pretty(count(*) * 160) FROM invoke.evento" -c \
  "SELECT pg_size_pretty(pg_database_size(current_database()))" -c \
  "SELECT count(*) FROM pg_class c WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname LIKE 'evento_auditoria%'" -c \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT pid, application_name, now() - xact_start, state, left(query, 60) FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '5 minutes'"
```

**Comprobá**, línea por línea:

1. El tamaño del disco de Cloud SQL en GB y si crece solo, por ejemplo `100	True`.
2. `0046_limpieza_fuera_de_recorrido.sql`: la base está donde la deja C101.
3. Cuántos eventos hay, cuánto ocupa hoy `invoke.evento` y la estimación de los índices nuevos, por ejemplo `4812033|1902 MB|734 MB`. Anotá la cantidad: B2 y F tardan según ella.
4. Cuánto ocupa la base. Entre el disco de la línea 1 y esto tiene que sobrar **al menos el doble** de la estimación de la línea 3: el índice se arma ordenando en disco. Si no sobra y el disco no crece solo (`False`), agrandalo antes en la consola de Cloud SQL (Editar → Almacenamiento). Agrandar no corta nada.
5. `0`: los índices todavía no existen. Si da `1` o `2`, alguien ya corrió B2: la comprobación de B2 dice si están bien.
6. Cuántos puestos están conectados. Con la sala vacía, `0`. Si no, no frena nada, pero B2 carga la base mientras trabajan.
7. Ninguna línea: no hay transacciones abiertas hace más de 5 minutos. Si hay alguna, B2 la va a esperar. Si es de `invoke-*` (la aplicación), suele terminar sola en segundos. Si lleva mucho, averiguá qué es antes de seguir.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c102.commit)`.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes B, C, F y G y «Volver atrás» la vuelven a usar, y abajo se llama «la terminal de la VM». Las partes C, D y E van en otra terminal, en tu máquina.

Si la sesión se cortó, en tu máquina `source ~/invoke-despliegue.env` y `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap`, y ya en la VM:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(nombre) FROM invoke_meta.migracion"
```

**Comprobá:** `0046_limpieza_fuera_de_recorrido.sql` antes de B3, o `0047_auditoria_de_caso_y_de_estudio.sql` después. Si `gcloud` pide credenciales, `gcloud auth login --no-launch-browser`, como en B1.

### B2. Los dos índices, con CONCURRENTLY

**Dónde:** la terminal de la VM, **fuera de horario**.

Los dos `CREATE INDEX` van **exactamente así**: la guarda de la `0047` compara la definición que queda en la base con la que espera, y si no coincide no migra. Van en comandos separados (`-c`), porque `CONCURRENTLY` no puede ir en una transacción, y sin tiempo límite.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -c "SET statement_timeout = 0" -c "SET lock_timeout = 0" -c "\timing on" \
  -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS evento_auditoria_idx ON invoke.evento (estudio_id, ocurrido_en, id) INCLUDE (tipo, participante_id, llamada_id)" \
  -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS evento_auditoria_numero_idx ON invoke.evento (estudio_id, (COALESCE(datos ->> 'numero_normalizado', invoke.normalizar_telefono(datos ->> 'numero')))) WHERE tipo = 'llamada_originada' AND caso_id IS NOT NULL"
```

Mientras arma, la sala sigue escribiendo eventos. No cortes la sesión: si se corta a mitad, el índice queda inválido (ver «Si algo falla»).

**Comprobá:** dos veces `CREATE INDEX`, cada uno con su tiempo (unos segundos por millón de eventos de B1). Después, que los dos quedaron válidos y con la definición que espera la `0047`:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -qAt -c "SET search_path = pg_catalog" -c \
  "SELECT c.relname, i.indisvalid, pg_get_indexdef(i.indexrelid) = CASE c.relname WHEN 'evento_auditoria_idx' THEN 'CREATE INDEX evento_auditoria_idx ON invoke.evento USING btree (estudio_id, ocurrido_en, id) INCLUDE (tipo, participante_id, llamada_id)' ELSE 'CREATE INDEX evento_auditoria_numero_idx ON invoke.evento USING btree (estudio_id, COALESCE((datos ->> ''numero_normalizado''::text), invoke.normalizar_telefono((datos ->> ''numero''::text)))) WHERE ((tipo = ''llamada_originada''::text) AND (caso_id IS NOT NULL))' END, pg_size_pretty(pg_relation_size(i.indexrelid)) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname IN ('evento_auditoria_idx', 'evento_auditoria_numero_idx') ORDER BY c.relname"
```

Dos líneas, las dos con `|t|t|`:

- `evento_auditoria_idx|t|t|…`, con un tamaño parecido a la estimación de B1;
- `evento_auditoria_numero_idx|t|t|…`, mucho más chico: solo tiene las llamadas.

El primer `t` es «válido» y el segundo, «la definición es la esperada».

**Si algo falla:**

- **Un índice con `|f|`** (inválido): el `CREATE INDEX` se cortó a mitad (la sesión se cayó, un error, un `Ctrl+C`). `IF NOT EXISTS` no lo arregla, porque el índice existe. Borralo sin frenar la sala y repetí B2:

  ```bash
  INDICE=evento_auditoria_idx     # o evento_auditoria_numero_idx: el que dio |f|
  sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c "DROP INDEX CONCURRENTLY IF EXISTS invoke.$INDICE"
  ```

  **Comprobá:** `DROP INDEX`. Repetí B2 desde el principio.
- **Un índice con `|t|f|`** (otra definición): alguien creó un índice con ese nombre de otra forma. Lo mismo: borralo con el comando de arriba y repetí B2.
- **Una sola línea, o ninguna**: el `CREATE INDEX` que falta falló, y el error está arriba. Por ejemplo, `could not extend file` es que no hay disco (B1, línea 4). Corregí y repetí B2: `IF NOT EXISTS` saltea el que ya quedó bien.
- **Tarda mucho más que la estimación sin decir nada**: está esperando una transacción vieja. En otra terminal de la VM, la consulta 7 de B1 dice cuál.

**Volver atrás:** si no vas a seguir con B3, los índices pueden quedar (no molestan; solo ocupan lugar y suman un poco a cada evento que se escribe) o borrarse con el `DROP INDEX CONCURRENTLY` de arriba, uno por uno. Si los borrás, antes de migrar repetí B2.

### B3. Migración

**Dónde:** la terminal de la VM, en la misma sesión, enseguida de B2.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0047_auditoria_de_caso_y_de_estudio.sql` y termina con `accesos verificados`.

Y lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT convalidated, pg_get_constraintdef(oid) LIKE '%''auditoria_consultada''%' AND pg_get_constraintdef(oid) LIKE '%''auditoria_descargada''%' AND pg_get_constraintdef(oid) LIKE '%''limpieza_fuera_de_recorrido''%' FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'" -c \
  "SELECT string_agg(conname || '=' || (pg_get_constraintdef(oid) LIKE '%auditoria%')::text, ' ' ORDER BY conname) FROM pg_constraint WHERE conrelid = 'invoke.descarga'::regclass AND conname IN ('descarga_tipo_check', 'descarga_formato_check')" -c \
  "SELECT string_agg(p.proname || ':' || p.prosecdef::text, ' ' ORDER BY p.proname) FROM pg_proc p WHERE p.pronamespace = 'invoke'::regnamespace AND p.proname IN ('puede_auditar', 'pedir_auditoria', 'tg_evento_auditoria', 'enlace_descarga', 'auditoria_casos_por_numero', 'auditoria_eventos_caso', 'auditoria_estudio_eventos')" -c \
  "SELECT string_agg(tgname, ' ') FROM pg_trigger WHERE tgrelid = 'invoke.evento'::regclass AND tgname = 'evento_validar_auditoria'" -c \
  "SELECT string_agg(c.relname || '=' || i.indisvalid::text, ' ' ORDER BY c.relname) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname LIKE 'evento_auditoria%'" -c \
  "SELECT has_function_privilege('invoke_app', 'invoke.puede_auditar(text, bigint)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.auditoria_casos_por_numero(bigint, text)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.auditoria_eventos_caso(bigint)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.auditoria_estudio_eventos(bigint, jsonb)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.pedir_auditoria(bigint, text, jsonb, bigint)', 'EXECUTE')" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo IN ('auditoria_consultada', 'auditoria_descargada')" -c \
  "SELECT count(*) FROM invoke.descarga WHERE tipo = 'auditoria'"
```

**Comprobá**, consulta por consulta:

1. `f|t`: el CHECK tiene los dos tipos nuevos, conserva el de C101 y todavía no está validado. Se valida en la parte F.
2. `descarga_formato_check=true descarga_tipo_check=true`: la cola de descargas acepta la auditoría.
3. `auditoria_casos_por_numero:false auditoria_estudio_eventos:false auditoria_eventos_caso:false enlace_descarga:true pedir_auditoria:true puede_auditar:true tg_evento_auditoria:true`. Las tres de consulta van **sin** `SECURITY DEFINER` a propósito: así la base las mete adentro de la consulta y usa los índices (DI-233). `enlace_descarga` lo conserva aunque se reemplazó.
4. `evento_validar_auditoria`.
5. `evento_auditoria_idx=true evento_auditoria_numero_idx=true`: los índices de B2, intactos.
6. `t|t|t|t|t`: los cinco GRANT nuevos.
7. `0`: nadie consultó todavía una auditoría.
8. `0`: nadie pidió todavía una auditoría por la cola.

**Si algo falla:**

- **`lock_not_available`** («la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr»): alguien tenía tomada `invoke.evento` o `invoke.descarga` más de 5 s. No cambió nada: repetí B3. Si falla tres veces seguidas, mirá quién la tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
- **La guarda** (`ObjectNotInPrerequisiteState`). No cambió nada. El mensaje dice cuál de los dos índices y qué pasa:
  - «el índice invoke.… quedó inválido: DROP INDEX CONCURRENTLY invoke.… y repetí el paso B2 de la guía»: borralo con el comando de «Si algo falla» de B2 y repetí B2 y B3.
  - «el índice invoke.… no es el esperado: …»: tiene otra definición, que el mensaje muestra. Igual: borralo y repetí B2 y B3.
  - «falta el índice invoke.…: con más de un millón de eventos se arma antes con CREATE INDEX CONCURRENTLY (paso B2 de la guía)»: B2 no se hizo, o se hizo en otra base. Hacé B2 y repetí B3.
- Si falla por otra cosa, el mensaje dice por qué. La migración corre en una transacción: se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.

**Volver atrás:** la migración no se deshace. Lo que agrega no rompe la versión que sigue corriendo: ver «Volver atrás», al final.

---

## Parte C — El trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usa una sola: `descargas`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/descargas --include-tags --format='value(tags)' | grep -c $ETIQUETA
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS` y el último comando da `1`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1.

### C2. Cambiar la imagen del trabajo

`gcloud run jobs update` cambia la imagen y conserva la cuenta, la red, los secretos y las variables. La imagen actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c102.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c102.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT revision, datos, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1"
```

Una línea con `"fase": "termino"`, `"resultado": "ok"` y `hace_s` de unos pocos minutos como mucho.

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`). Sin el trabajo nuevo **no sigas con D**.

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c102.txt)`. Antes, leé «Volver atrás», al final, punto 3.

---

## Parte D — Functions

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh functions
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### D2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
curl -s -o /dev/null -w "opciones %{http_code}\n" https://$PROYECTO.web.app/api/auditoria/estudios/1/eventos/opciones
for ruta in estudios/1/caso casos/1 estudios/1/caso/descargar estudios/1/eventos/resumen estudios/1/eventos/descargar estudios/1/eventos/pedir; do
  curl -s -o /dev/null -X POST -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/auditoria/$ruta
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Siete líneas, de `opciones 401` a `estudios/1/eventos/pedir 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.

**Si algo falla:** si alguna ruta da `404`, repetí D1. No sigas con E hasta que dé `401`.

---

## Parte E — Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1, enseguida de D.

### E1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
```

Contestá `s` solo si dice `Desplegando a: invoke-equipos`.

### E2. Comprobá

```bash
source ~/invoke-despliegue.env
for js in supervision.js:pintarAuditoriaCaso supervision.js:pintarAuditoriaEstudio supervision.js:data-auditoria auditoria-reglas.js:filasVisibles auditoria-reglas.js:textoFiltroAuditoria auditoria-reglas.js:formularioDePedido; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:})"
done
echo "equipos.css $(curl -s https://$PROYECTO.web.app/css/equipos.css | grep -c 'tr.resaltada')"
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Siete líneas, todas con un número mayor que `0`: la consola con las dos pantallas, el botón **Ver auditoría**, las reglas de la auditoría (con «Pedir de nuevo») y el estilo del resaltado están publicados.
- La línea de `DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md` empieza con ✘ y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada — sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario`. Las de `DESPLIEGUE - C90 a C99 …` y `DESPLIEGUE - C101 …` dicen lo mismo. Es la parte F. Si dice algo más, mirá qué: `imagen de descargas con 94c502f` es C2, una ruta es D y una marca de `web/js` es E.

**Que recarguen.** A supervisión y administración: que recarguen la consola (Ctrl+Shift+R, o Cmd+Shift+R en macOS). Los puestos no necesitan recargar: no cambió nada del puesto. Contales:

- En la barra lateral de la consola hay una sección nueva, **Auditoría**, con **Auditoría de caso** y **Auditoría de estudio**. Ver esas dos secciones en el capítulo del supervisor de `docs/manual.md`.
- Cada búsqueda y cada descarga queda registrada con su nombre: los archivos tienen teléfonos y notas, que son datos personales.

**Si algo falla:** si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o repetí E1.

---

## Parte F — Validar el CHECK de `invoke.evento`

**Dónde:** la terminal de la VM, **fuera de horario**. Va a mano, por `psql` y con el nombre de la restricción. No lo hagas con un script que valide todo lo que esté `NOT VALID`: `telefono_discable` queda así a propósito (DI-44).

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT convalidated FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -c "SET lock_timeout = '5s'" -c "SET statement_timeout = 0" -c "\timing on" \
  -c "ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT conname, convalidated FROM pg_constraint WHERE connamespace = 'invoke'::regnamespace AND conname IN ('evento_tipo_check', 'telefono_discable') ORDER BY conname"
```

**Comprobá:**

- La primera consulta da `f`.
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo: en la base descartable, 0,2 s con 1.800.000 eventos; en Cloud SQL, algo más (B1 dice cuántos eventos hay).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de `DESPLIEGUE - C90 a C99 …`, de `DESPLIEGUE - C101 …` y de `DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md` empiezan con ✔.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`, un `CREATE INDEX CONCURRENTLY` que sigue corriendo). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_0047_el_check_queda_not_valid_y_validarlo_pasa`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte G — Prueba de cada criterio

**Dónde:** los navegadores de «Qué necesitás» y la terminal de la VM. G1 a G7 usan llamadas de prueba a los teléfonos A y B: hacelas fuera de horario o con la sala sin llamadas reales. G8 mide sobre el estudio más grande y no llama a nadie.

Cada búsqueda y cada descarga de esta parte deja su registro con el nombre de quien la hizo: es lo que pide R102.3, y G7 lo comprueba.

### G1. El estudio de prueba

1. En tu máquina, el cuestionario (una pantalla: alcanza para activar el estudio) y las dos guías. Cambiá los dos números por los de los teléfonos A y B:

   ```bash
   TELEFONO_A=099123456     # el teléfono A, como lo escribirías
   TELEFONO_B=098765432     # el teléfono B
   cat > ~/c102-prueba.json <<'EOF'
   {"formato": 1, "id": "C102_PRUEBA", "nombre": "Prueba C102", "bloques": [{"id": "B", "pantallas": [
   {"id": "S_UNO", "preguntas": [{"id": "P_UNO", "tipo": "simple", "texto": "¿Usa el servicio?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}
   ]}]}
   EOF
   printf 'identificador;telefono;telefono2\r\nC1;%s;%s\r\n' "$TELEFONO_A" "$TELEFONO_B" > ~/c102-guia-1.csv
   printf 'identificador;telefono\r\nC2;%s\r\n' "$TELEFONO_A" > ~/c102-guia-2.csv
   python3 -m json.tool ~/c102-prueba.json > /dev/null && echo "JSON bien formado"
   cat ~/c102-guia-1.csv ~/c102-guia-2.csv
   ```

   **Comprobá:** imprime `JSON bien formado` y las dos guías: `C1` con los teléfonos A y B, y `C2` con el teléfono A.
2. Adm, en **Administración → Estudios → Nuevo estudio**: código `PRUEBA-C102`, nombre «Prueba C102» y **Modo de discado** `preview`. Después, en **Parámetros**, tarjeta **Encuestadores asignados**: tildá a Ana y **Guardar asignación**. Dejá sin marcar **Impedir teléfonos repetidos en este estudio**: G4 carga el teléfono A en otro caso.
3. Inés, en el editor del cuestionario de «Prueba C102»: **Importar JSON** y elegí `~/c102-prueba.json`. **Guardar** y **Publicar**.
4. Adm, en **Muestra**, tarjeta **Cargar guía**: `~/c102-guia-1.csv`, con el nombre «Prueba C102 1». En el mapeo, `identificador` es el identificador y `telefono` y `telefono2` son teléfonos.
5. Adm: **Parámetros → Activar**.

### G2. El primer intento: no contesta

1. Ana entra al puesto, elige «Prueba C102» y toca **Pedir caso**. Le llega `C1`.
2. Ana toca **Llamar** en el teléfono A. Quien tiene el teléfono A **no atiende**: lo deja sonar hasta que la llamada se corta sola.
3. La clasifica el sistema: **6 No contesta** (la llamada no conectó). Si Ana toca **Pedir caso**, no le llega nada: `C1` espera su reintento.

### G3. El segundo intento: asignado por la supervisión, con escucha

1. Sup, en **Agendas y asignación** de «Prueba C102»: buscá el teléfono A, tocá **Asignar…** en `C1`, elegí a Ana, escribí la nota «prueba C102» y **Asignar**. Sale «Asignado a Ana…: es lo próximo que le llega.». Una asignación de la supervisión no espera el reintento: Ana toca **Pedir caso** y le llega `C1`.
2. Ana toca **Llamar** en el teléfono **B**. Quien tiene el teléfono B atiende.
3. Mientras hablan, Sup en **Sala en vivo**: **Escuchar** en la card de Ana. Unos segundos después, **Dejar**.
4. Ana: **Calificar llamada → 4 Contesta** y **Calificar encuesta → Rechazada**. El caso se cierra.

### G4. La segunda guía: el mismo número en otro caso

Adm, en **Muestra → Cargar guía**: `~/c102-guia-2.csv`, con el nombre «Prueba C102 2» y el mismo mapeo. Es un caso, `C2`, con el teléfono A. Entra porque **Impedir teléfonos repetidos en este estudio** quedó sin marcar en G1.

### G5. R102.4 a R102.7: auditoría de caso

Sup, en la consola: **Auditoría → Auditoría de caso**. Arriba, el estudio «Prueba C102».

1. **R102.5, los tres formatos.** Escribí el teléfono A de tres formas, una por vez, y tocá **Buscar**. Si es el 099 123 456: con 0 y espacios (`099 123 456`), sin espacios (`099123456`) y con `+598` (`+598 99 123 456`). Las tres veces sale lo mismo:
   - arriba, «2 casos con ese número» y **Descargar todos**;
   - una fila por caso: **Identificador** (`C1` y `C2`), **Muestra** («Prueba C102 1» y «Prueba C102 2»), **Estado**, **Última disposición** (en `C1`, «4 Contesta · 4 Rechazada») y **Por qué aparece**: «en la muestra y llamado» para `C1` y «en la muestra» para `C2`.
2. **R102.6, la línea de tiempo.** **Ver** en `C1`. Las columnas son Fecha, Hora, Caso, Identificador, Número, Evento, Descripción, Encuestador, Autor, Llamada y Detalle, con la hora en segundos. En orden, entre otras filas:
   1. «Muestra «Prueba C102 1» cargada: 1 caso, 2 teléfonos», con Adm como autor;
   2. «Seleccionado del estudio y asignado a Ana…» (el nombre de Ana como lo muestra el puesto), sin autor;
   3. «Llamada al …» con el teléfono A, **resaltada**;
   4. «Llamada finalizada (causa …)», que deja la central al cortar;
   5. «Disposición de teléfono: 6 No contesta», con autor `sistema` y Ana como encuestadora;
   6. «Reservado por el supervisor Sup para Ana… hasta AAAA-MM-DD HH:MM — nota: prueba C102» (el cierre del día de operación) y «Asignado por el supervisor Sup», los dos con Sup como autor;
   7. «Llamada al …» con el teléfono B, **sin resaltar**;
   8. «El supervisor Sup empezó a escuchar» y «El supervisor Sup dejó de escuchar»;
   9. «Disposición de teléfono: 4 Contesta» y «Disposición de encuesta: 4 Rechazada».

   Entre medio aparecen otras filas de la central, como «Atendida», y el cierre del caso. **Detalle** → **ver** muestra los datos crudos del evento. Clasificar no deja una fila «Liberado»: la clasificación suelta el caso sin un evento propio (DI-229). Esta prueba no pasa por pantallas del cuestionario: una entrevista sale como «Encuesta iniciada» y una fila «Pantalla S_UNO, 42 s» por pantalla, nunca con lo que se contestó (`test_r102_6_pantallas_con_tiempo_y_sin_respuestas`).
3. **Las casillas, sin volver a buscar.**
   - **Solo este número**: quedan solo las filas de la llamada al teléfono A (la llamada, su final y su disposición). La cuenta de la derecha dice «N de M eventos».
   - Desmarcala y marcá **Incluir técnicos**: aparecen filas técnicas más tenues, como «Timbrando» o «Grabación subida».
4. **R102.7, la descarga.** Con **Solo este número** marcada, **Descargar**. Baja `PRUEBA-C102_auditoria_caso_DIGITOS.csv`, con los dígitos de la última búsqueda tal como los escribiste: `59899123456` si fue con `+598`, `099123456` si fue con 0. Sale «Descarga lista: quedó registrada con tu nombre.». Abrilo en Excel: las tildes se ven bien, cada dato en su columna (punto y coma), con las 11 columnas y **las mismas filas que la pantalla**.
5. **Varios casos en un archivo.** **Descargar todos**: un solo CSV con las filas de `C1` y de `C2`, una historia detrás de la otra. La columna `caso` dice de cuál es cada fila. La historia de `C2` es corta: la carga de «Prueba C102 2».
6. **El otro teléfono del caso.** Buscá el teléfono B: abre `C1` directo, sin listado, porque es el único caso con ese número. Ahora la llamada resaltada es la del teléfono B. Un número que no está en ninguna muestra pero se llamó desde un caso (uno que agregó el encuestador) también encuentra el caso: lo cubren `test_r102_5_numero_llamado_fuera_de_muestra_encuentra_el_caso` y `test_r102_5_numero_agregado_por_el_encuestador_encuentra_el_caso`.
7. **Sin casos.** Buscá un número que no está en el estudio, por ejemplo `2900 0000`: dice «Ese número no tiene casos ni llamadas en este estudio».
8. **R102.4, el acceso.** Inés entra a la consola de supervisión: en la barra lateral está solo **Detalle de llamadas**, sin la sección **Auditoría**. Las rutas le responden `403` (lo cubre `test_r102_4_investigador_no_accede_a_la_auditoria_de_caso`).
9. **La barra lateral.** Sup achica la ventana del navegador a la altura de una notebook: la barra lateral se desplaza y **Cerrar sesión** se alcanza.

### G6. P1: «Ver auditoría» desde la ficha del caso

Sup, en **Corregir clasificaciones** de «Prueba C102»: buscá por el teléfono A. En la fila del intento de `C1`, tocá el identificador `C1`: se abre la ficha del caso. Abajo, **Ver auditoría** abre **Auditoría de caso** con `C1`, sin escribir nada. Como no hay un número buscado, no aparece la casilla **Solo este número** y no hay filas resaltadas.

### G7. R103.1, R103.2 y R102.3: auditoría de estudio

Sup, en **Auditoría → Auditoría de estudio**, con «Prueba C102» arriba.

1. **Lo que trae por defecto.** **Desde** y **Hasta** vienen con los últimos 7 días, con la zona del estudio abajo («Los dos días incluidos, en la hora del estudio (America/Montevideo).»). **Encuestador** dice «todos». Ningún grupo marcado, **Incluir técnicos** apagada. Tocá **Ver**: arriba, «N eventos», el peso aproximado y el nombre del archivo, `PRUEBA-C102_auditoria_estudio_DESDE_a_HASTA.csv`. Abajo, las primeras filas (hasta 50) en orden de fecha y hora, con las mismas columnas que la auditoría de caso. Empiezan por las que no tienen caso: «Estudio creado» y los cambios de configuración de G1, la carga «Muestra «Prueba C102 1» cargada: 1 caso, 2 teléfonos» y «Sesión iniciada» de Ana. Si son más de 50, abajo dice «Las primeras 50 de N eventos».
2. **Lo que hizo la supervisión.** Marcá solo los grupos **Supervisión** y **Descargas y auditorías** y tocá **Ver**:
   - «El supervisor Sup empezó a escuchar» y «El supervisor Sup dejó de escuchar», con Ana como encuestadora;
   - las búsquedas de G5, «Auditoría de caso consultada: NUMERO, 2 casos» (y `1` o `0` casos), y las aperturas sin número de G6, «Auditoría de caso consultada: 1 caso»;
   - las descargas de G5, «Auditoría de caso descargada: N filas».

   Desmarcá los dos grupos.
3. **El ejemplo del pedido.** **Encuestador**: solo Ana. Marcá los grupos **Asignaciones** y **Disposiciones**. El resultado viejo se borra («Cambió el filtro: tocá «Ver» para contar de nuevo.»). **Ver**: quedan «Seleccionado del estudio y asignado a Ana…», «Disposición de teléfono: 6 No contesta» (autor `sistema`), la reserva, «Asignado por el supervisor Sup», «Disposición de teléfono: 4 Contesta» y «Disposición de encuesta: 4 Rechazada». Ana está en la columna Encuestador de todas.
4. **Abrir un caso.** Un clic en una fila de `C1` abre su **Auditoría de caso** (esa apertura también queda registrada). Volvé con **Auditoría de estudio**: el resultado sigue ahí.
5. **R103.2, la descarga directa.** **Descargar**: baja el CSV y sale «Bajaste N eventos: quedó registrado con tu nombre.». Tiene una fila por evento del total, más el encabezado, en el mismo orden que la vista previa.
6. **R102.3, el registro.** En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.tipo, u.nombre, e.datos ->> 'origen', e.datos ->> 'telefono', e.datos ->> 'casos', e.datos ->> 'alcance', e.datos ->> 'via', e.datos ->> 'filas' FROM invoke.evento e JOIN invoke.estudio s ON s.id = e.estudio_id LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE s.codigo = 'PRUEBA-C102' AND e.tipo IN ('auditoria_consultada', 'auditoria_descargada') ORDER BY e.id" -c \
     "SELECT e.tipo, e.llamada_id IS NOT NULL FROM invoke.evento e JOIN invoke.estudio s ON s.id = e.estudio_id WHERE s.codigo = 'PRUEBA-C102' AND e.tipo IN ('escucha_iniciada', 'escucha_finalizada') ORDER BY e.id"
   ```

   **Comprobá:**

   - Una línea `auditoria_consultada|Sup|busqueda|NUMERO|CASOS|||` por cada búsqueda de G5, con el número normalizado y los casos que encontró (`2`, `1` o `0`). Las aperturas desde la ficha (G6) y desde la fila (paso 4) dan `auditoria_consultada|Sup|caso||1|||`.
   - Una línea `auditoria_descargada|Sup||||caso|directa|N` por cada descarga de G5, y una `auditoria_descargada|Sup||||estudio|directa|N` por la del paso 5. El `N` es el de filas que bajaste.
   - La vista previa (**Ver**) no deja nada: no es una consulta de un número ni una descarga (DI-230).
   - La segunda consulta da `escucha_iniciada|t` y `escucha_finalizada|t`: desde esta versión, el fin de la escucha queda con su estudio y su llamada.

### G8. El estudio más grande: R102.5 y R103.1 medidos, y la cola

**Dónde:** la terminal de la VM, y el navegador de Sup. No llama a nadie. Las consultas por `psql` no dejan registro; lo que hace Sup en la pantalla, sí.

1. **El estudio, un número y el filtro de todo el período.** El filtro es el de la pantalla por defecto (solo operativos), desde el primer evento del estudio hasta hoy:

   ```bash
   ESTUDIO=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT estudio_id FROM invoke.evento WHERE estudio_id IS NOT NULL GROUP BY estudio_id ORDER BY count(*) DESC LIMIT 1")
   NUMERO=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT datos ->> 'numero' FROM invoke.evento WHERE estudio_id = $ESTUDIO AND tipo = 'llamada_originada' AND caso_id IS NOT NULL ORDER BY id DESC LIMIT 1")
   TIPOS=$(sudo docker run --rm -v /opt/invoke:/app:ro -w /app -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
     python -c "import json; from invoke.dominio import auditoria as a; print(json.dumps(sorted(a.OPERATIVOS)))")
   FILTRO=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT jsonb_build_object('desde', (min(ev.ocurrido_en) AT TIME ZONE e.zona_horaria)::date, 'hasta', (now() AT TIME ZONE e.zona_horaria)::date, 'corte', max(ev.id), 'tipos', '$TIPOS'::jsonb) FROM invoke.evento ev JOIN invoke.estudio e ON e.id = ev.estudio_id WHERE ev.estudio_id = $ESTUDIO GROUP BY e.zona_horaria")
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT id, codigo, nombre FROM invoke.estudio WHERE id = $ESTUDIO"
   echo "$NUMERO"
   echo "$FILTRO" | cut -c1-80
   ```

   **Comprobá:** el código y el nombre del estudio con más eventos, un número de teléfono y el comienzo del filtro, `{"corte": …, "desde": "…", "hasta": "…", "tipos": [`.
2. **R102.5: la búsqueda, en menos de 3 s.**

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
     "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM invoke.auditoria_casos_por_numero($ESTUDIO, '$NUMERO')"
   ```

   **Comprobá:** en el plan está `evento_auditoria_numero_idx` (las llamadas, como `Index Scan` o `Bitmap Index Scan`) y un índice de `telefono` (la muestra: `telefono_estudio_numero_idx` o `telefono_numero_idx`), **ningún** `Seq Scan on evento`, y un `Execution Time` de milisegundos, muy por debajo de 3000 ms.
3. **R103.1: el total y la vista previa, en menos de 5 s.**

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
     "EXPLAIN (ANALYZE, BUFFERS) SELECT count(*) FROM invoke.auditoria_estudio_eventos($ESTUDIO, '$FILTRO')" -c \
     "EXPLAIN (ANALYZE, BUFFERS) SELECT ev.* FROM invoke.evento ev JOIN (SELECT s.id, s.ocurrido_en FROM invoke.auditoria_estudio_eventos($ESTUDIO, '$FILTRO') s ORDER BY s.ocurrido_en, s.id LIMIT 50) q ON q.id = ev.id"
   ```

   **Comprobá:**

   - Los dos planes leen `Index Only Scan using evento_auditoria_idx`. En el segundo, ese `Index Only Scan` está justo debajo del `Limit`, **sin un `Sort`** en el medio: la vista previa sale ordenada del índice. Arriba, un `Index Scan using evento_pkey` trae la fila entera solo de esas 50 (`loops=50` como mucho).
   - La suma de los dos `Execution Time` queda **por debajo de 5000 ms**. Anotala.
   - `Heap Fetches` puede no ser `0` en los eventos de las últimas horas, hasta que pase el autovacuum. Es normal.
4. **Lo mismo en la pantalla.** Sup, en **Auditoría de estudio**, elige ese estudio, pone en **Desde** el día de `"desde"` del filtro y deja lo demás como viene. **Ver**: el total y las primeras 50 filas aparecen en menos de 5 s. El total es el `rows=` del `Index Only Scan` del primer plan de arriba (el `EXPLAIN` no imprime el `count`), más los eventos que llegaron en el medio si el estudio está en campo.
5. **R103.2, por la cola**, si ese total pasa de 50.000. El botón dice **Pedir la descarga** y arriba dice «Son más de 50.000 eventos: se arma aparte, sin frenar la sala, y lo bajás desde «Mis descargas», acá abajo.». Tocalo:
   - sale «Pedido en cola: N eventos. Te avisa en «Mis descargas» cuando esté listo.»;
   - en **Mis descargas**, en la misma pantalla, aparece el pedido: «Auditoría de estudio · del … al … · todos los encuestadores · solo operativos», «N eventos», «CSV · … MB» y el estado «en cola», después «armando · N %» y al final «lista». Contá un minuto o dos de arranque del trabajo más unos segundos por cada 100.000 eventos (medido en una base descartable: 486.654 eventos, 61 MB, en 9,1 s);
   - **Descargar** baja el CSV. Tiene N filas más el encabezado, aunque el estudio siga en campo: el archivo trae exactamente lo que se contó;
   - el pedido es solo de Sup: en la consola de Adm, **Mis descargas** no lo muestra;
   - el pedido dejó su registro al pedirse: en la auditoría de estudio de ese estudio, con el grupo **Descargas y auditorías**, está «Auditoría de estudio descargada: N filas (por la cola)» con Sup como autor.

   Si el estudio más grande no pasa de 50.000 eventos en total, la cola no se puede probar con datos reales: la cubren `test_r103_2_mas_del_umbral_va_a_la_cola`, `test_r103_2_el_trabajo_arma_el_mismo_csv_que_la_directa` y `test_r103_2_solo_quien_pidio_usa_el_enlace`.

   El archivo tiene teléfonos y notas de personas reales: borralo de tu máquina cuando termines de mirarlo.

**Si algo falla:**

- Un `Seq Scan on evento` o una vista previa con `Sort`: los índices no están o están inválidos. Repetí la comprobación de B2. Si están bien, corré `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "ANALYZE invoke.evento"` y repetí el paso.
- Más de 5000 ms con el plan bueno: anotá el tiempo y los `Buffers` (`read=` es lo que vino del disco) y repetilo. La segunda vez ya está en la memoria de Cloud SQL. Pasale los dos planes a desarrollo.
- El pedido queda en «falló» con «No se pudo armar el archivo…»: el trabajo `descargas` es el viejo. Repetí C2 y tocá **Reintentar**.

### G9. Dejar todo como estaba

Adm: en «Prueba C102», **Parámetros → Cerrar** y confirmá con **Cerrar**. El estudio queda cerrado y su auditoría se sigue pudiendo consultar: R102.4 incluye los estudios cerrados.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. No sigas sin copia |
| B1: no sobra el doble de la estimación en el disco | Agrandá el disco en la consola de Cloud SQL antes de B2. No corta nada |
| B1: hay transacciones abiertas hace más de 5 minutos | B2 las va a esperar. Averiguá qué son antes de seguir |
| B2: un índice con `\|f\|` o `\|t\|f\|` | Se cortó a mitad, o tiene otra definición. `DROP INDEX CONCURRENTLY` y repetí B2 (ver B2, «Si algo falla») |
| B2: tarda mucho más que la estimación | Espera una transacción vieja: la consulta 7 de B1 dice cuál |
| B3: `lock_not_available` | Alguien tuvo `invoke.evento` o `invoke.descarga` tomada más de 5 s. No cambió nada: repetí B3 |
| B3: «el índice invoke.… quedó inválido», «… no es el esperado» o «falta el índice invoke.…» | La guarda de la `0047`. No cambió nada: volvé a B2 (ver B3, «Si algo falla») |
| B3: la migración falla por otra cosa | El mensaje dice por qué. La migración se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| Desde B3: las líneas de C90 a C99, C101 y C102 y C103 del verificador dan ✘ con `evento_tipo_check` | Es esperable: la `0047` reemplazó ese CHECK `NOT VALID`. Se arregla en F |
| C2: la ejecución del trabajo falla | `gcloud run jobs executions list --job=descargas --region=$REGION` y el log de la última. Si no llega a la base, mirá que conserve la red y el secreto `DATABASE_URL`. Sin el trabajo nuevo **no sigas con D** |
| D2: alguna ruta da `404` | Functions quedó en la versión anterior: repetí D1 |
| E2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí E1 |
| E2: el verificador dice que falta la imagen de `descargas` | C2 no quedó: repetilo |
| La consola no muestra la sección **Auditoría** | El usuario no es supervisor ni administrador (la investigación no la ve, a propósito), o el navegador tiene la consola vieja: recargá forzando |
| Una búsqueda dice «solo la supervisión y la administración ven la auditoría» | El usuario no tiene el rol o está desactivado. La base lo vuelve a mirar en cada consulta |
| F: `lock timeout` o una fila que viola el CHECK | Ver F, «Si algo falla» |
| G8: `Seq Scan`, `Sort` o más de 5 s | Ver G8, «Si algo falla» |
| Un pedido de auditoría queda en «falló» con «No se pudo armar el archivo…» | Lo tomó un trabajo viejo, como si fuera de grabaciones: repetí C2 y tocá **Reintentar** en **Mis descargas** |

## Volver atrás

En orden inverso al despliegue. Ninguno corta llamadas.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Que supervisión y administración recarguen la consola.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/auditoria/estudios/1/eventos/opciones` da `404`. Lo registrado mientras estuvo desplegado (las consultas, las descargas y las escuchas con su estudio) queda en el log: es inmutable y no molesta a la versión anterior.
3. **El trabajo `descargas`. No hace falta volverlo**: el nuevo arma también los pedidos de antes. Si igual lo volvés, que no quede ninguna auditoría en cola: un trabajo viejo la dejaría en fallo. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT count(*) FROM invoke.descarga WHERE tipo = 'auditoria' AND estado IN ('en_cola', 'armando')"
   ```

   **Comprobá:** `0`. Después, en tu máquina: `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c102.txt)`.
4. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c102.commit)`.

**La migración no se deshace.** Lo que deja puede quedar con la versión anterior:

- Los CHECK de `invoke.descarga` y de `invoke.evento` son superconjuntos de los de antes. Validado o no, el de `invoke.evento` no molesta: la versión anterior no escribe los tipos nuevos.
- `enlace_descarga` hace lo mismo que antes con las grabaciones, el detalle de llamadas y el informe de C101.
- Las funciones nuevas no las usa nadie, y el disparador solo mira los dos tipos nuevos.
- **Los dos índices no se borran.** Ocupan lugar y suman un poco a cada evento que se escribe, pero la `0047` ya está aplicada y su guarda no vuelve a correr: si se borran y después se vuelve a desplegar C102 y C103, la búsqueda y la vista previa recorren la tabla entera. Solo si se abandona el pedido para siempre se pueden borrar, uno por uno, con el `DROP INDEX CONCURRENTLY` de B2. Si después se lo quiere desplegar de nuevo, hay que repetir B2 antes de D.
