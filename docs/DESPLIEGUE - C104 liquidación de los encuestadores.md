# Desplegar C104: liquidación de los encuestadores — INVOKE 2

Dec 29, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C104 liquidación de los encuestadores.md`. Los pasos se siguen en orden. Lo que trae:

- **R104.1. Configuración con vigencia.** La administración carga el valor del caso de cada estudio y si es calificado (tarjeta **Liquidación** en **Parámetros** del estudio), la condición de cada encuestador, fijo o variable, con sus sobreprecios por antigüedad y por idiomas (**Usuarios**, columna y botón **Liquidación**), y el jornal mínimo, el jornal mínimo calificado y las horas mínimas de lunes a viernes y de sábado y domingo (entrada nueva **Parámetros del sistema**). Cada cambio agrega una vigencia desde hoy o después y nunca pisa la anterior; cada pantalla muestra la vigente y el historial (desde, valor, quién). Un encuestador sin condición se liquida como variable, sin sobreprecios, y se marca «Sin condición cargada».
- **R104.2. El cálculo vive en la base.** Una completa es la vigente del caso, se acredita al encuestador del intento y cuenta el día de la entrevista en la zona del sistema (`INVOKE_TZ`), aunque después se corrija o se promueva. Por casos: completas × valor × (1 + % antigüedad + % idiomas). Complemento, solo para el fijo que llegó a las horas mínimas: hasta el jornal (el calificado si ese día tuvo horas en un estudio calificado). Redondeo al centavo por día. Las horas son las horas logueadas del informe de inactividad de C99.
- **R104.3. Pantalla en la sala.** En la consola de supervisión, sección nueva **Liquidación**: el mes (por defecto, el actual), la leyenda «Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo», el estado del mes, los avisos, una fila por encuestador y, al abrirla, el detalle día por día con sus ajustes. Un mes abierto se recalcula cada vez que se abre.
- **R104.4. Cierre y ajustes.** La administración cierra un mes terminado, en orden, con la confirmación del total y de los encuestadores. Lo que cambia después entra como ajuste en el primer mes abierto, con su motivo. La administración puede reabrir el último mes cerrado, con motivo; el cierre anterior queda en el historial.
- **R104.5. Descarga.** **Descargar Excel** (tres hojas: Resumen con la leyenda en A1, Detalle diario y Ajustes) y **Descargar CSV** (el detalle). El nombre dice el mes y el estado: `liquidacion_2026-12_abierta.xlsx`, `liquidacion_2026-11_cerrada.xlsx`. Cada descarga deja un hecho con quién, qué mes, qué estado y qué formato.
- **R104.6. Acceso.** Supervisión ve y descarga; administración además configura, cierra y reabre; investigación y encuestadores no ven nada. La base lo vuelve a mirar en cada función.
- **P1. Lo cobrado en la card.** En **Sala en vivo**, cada card dice «· cobrado en diciembre $1.200,00»: el total de su fila en la liquidación. «Copiar el valor del caso al duplicar un estudio» no aplica: INVOKE no duplica estudios (DI-255).

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión: en una base vacía la `0049` arma sola los dos índices. Lo que se hace aparte, una sola vez, son la parte F de esta guía (validar el CHECK de `invoke.evento`) y la parte G (la carga inicial de valores, condiciones y parámetros).

La guía supone aplicado C100 (`docs/DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md`), es decir, la base en la migración `0048` y su CHECK validado.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base, antes de migrar | Dos índices parciales nuevos sobre `invoke.evento`, armados con `CREATE INDEX CONCURRENTLY` en la parte B2, porque una migración corre en una transacción y ahí `CONCURRENTLY` no se puede (DI-233):<ul><li>`evento_sesion_fin_idx`: el fin de cada sesión, por encuestador y `sesion_id`;</li><li>`evento_sesion_ini_idx`: el inicio de cada sesión, por encuestador.</li></ul>Con ellos, las horas logueadas de un mes salen en milisegundos en lugar de más de un minuto (DI-246). Solo tienen los eventos de sesión: unos 40 B por evento de sesión, unos pocos MB. También aceleran el informe de inactividad de C99 |
| Base | Una migración, `0049_liquidacion_de_los_encuestadores.sql`:<ul><li>la **guarda** de los índices, como la de la `0047`: si alguno quedó inválido o con otra definición, o si falta y `invoke.evento` tiene más de un millón de filas, falla sin cambiar nada y manda a B2. Después, los dos índices con `IF NOT EXISTS`;</li><li>seis **tablas nuevas, vacías**, protegidas como `invoke.respuesta` (ni `UPDATE` ni `DELETE` ni `TRUNCATE`) y **sin ningún GRANT**: las vigencias (`liquidacion_valor_estudio`, `liquidacion_condicion`, `liquidacion_parametros`) y los cierres (`liquidacion_cierre`, `liquidacion_linea`, `liquidacion_completa`);</li><li>las funciones del acceso (`puede_ver_liquidacion`), de la configuración (`configurar_valor_estudio`, `configurar_condicion`, `configurar_parametros`, `liquidacion_historial`, `liquidacion_condiciones`), del cálculo (`logueado_por_dia`, `liquidacion_completas`, `liquidacion_calculo`, sin GRANT), de los ajustes, del cierre y la reapertura (`cerrar_liquidacion`, `reabrir_liquidacion`), de la pantalla (`liquidacion_mes`, `liquidacion_resumen`) y de la descarga (`registrar_liquidacion_descargada`);</li><li>el disparador `evento_validar_liquidacion`, que valida los cuatro hechos nuevos;</li><li>**once GRANT nuevos**, solo `EXECUTE` a `invoke_app`, ya en `db/accesos_esperados.txt`;</li><li>al final, el CHECK `evento_tipo_check` de `invoke.evento` con los tipos nuevos `liquidacion_configurada`, `liquidacion_cerrada`, `liquidacion_reabierta` y `liquidacion_descargada`. **Queda `NOT VALID`**: no recorre la tabla, y se valida en la parte F.</li></ul>No agrega columnas a ninguna tabla (el `pacer` lee `invoke.estudio` con `SELECT *`) ni reemplaza ninguna función: no cambia ningún caso, respuesta, cuota ni reporte |
| Functions | Trece rutas nuevas:<ul><li>solo administración: `GET` y `POST /api/estudios/{id}/liquidacion`, `GET` y `POST /api/usuarios/{uid}/liquidacion`, `GET /api/liquidacion/condiciones`, `GET` y `POST /api/liquidacion/parametros`, `POST /api/liquidacion/cerrar` y `POST /api/liquidacion/reabrir`;</li><li>supervisión y administración: `GET /api/liquidacion`, `GET /api/liquidacion/encuestadores/{participante}`, `GET /api/liquidacion/totales` y `POST /api/liquidacion/descargar` (el Excel o el CSV, directo, sin la cola).</li></ul>No cambia ninguna ruta existente |
| Cloud Run | Se construyen las cuatro imágenes y se despliega **solo el trabajo `descargas`**:<ul><li>`descargas`, **imagen nueva**: la auditoría de estudio por la cola traduce cada evento con `invoke/dominio/auditoria.py`, que suma los cuatro tipos nuevos y la categoría «Liquidación» (un trabajo viejo escribiría `liquidacion_configurada` en lugar de la frase). Y el informe de C101 por la cola arma su Excel con `invoke/servicios/tablero_excel.py`, que cambia: escribe la fila a mano y ya no se vuelve lento con muchas filas.</li><li>`sala` **no**: de lo que cambia solo carga `auditoria.py` para describir los `caso_recalculado` de la ficha del caso, y esa traducción no cambia. P1 va por REST, no por la foto del WebSocket.</li><li>`ari` y `pacer` **no**: no importan nada de lo que cambia.</li></ul>Ningún servicio se reinicia: **no se corta ninguna llamada** |
| Hosting | En la consola de supervisión (`supervision.js`, `liquidacion-reglas.js` y `comun.js`): la sección **Liquidación**, con **Descargar CSV**, **Descargar Excel**, el detalle por encuestador, **Cerrar el mes** y **Reabrir el mes** (solo administración) y el historial del mes; en **Sala en vivo**, «· cobrado en …» en cada card. En Administración (`admin.js`): la tarjeta **Liquidación** del estudio, la columna y el botón **Liquidación** de **Usuarios** y la entrada **Parámetros del sistema**. En `equipos.css`, sus estilos |

No cambia nada del PBX, de los Dockerfile, de `requirements.txt`, de las variables de Functions, de los secretos ni de `web/js/config.js`. El puesto del encuestador no cambia.

## Cuándo y cuánto tarda

**No corta llamadas. Hacé las partes B y F fuera de horario de campo**, o en la hora de menos movimiento. Hay tres razones:

- **La migración frena un instante los eventos.** Toma `invoke.evento` en modo exclusivo (por el CHECK y el disparador nuevos): mientras la tiene, los `INSERT` de eventos del puesto, `ari` y el `pacer` **esperan**; no fallan ni se pierden. Toma también `invoke.estudio`, `invoke.usuario` e `invoke.participante` sin esperar (las claves foráneas de las tablas nuevas): con la sala trabajando es más probable que tenga que reintentar.
- **Los índices de B2 no frenan la sala, pero leen `invoke.evento` entera** y esperan a que terminen las transacciones abiertas en ese momento.
- **El `VALIDATE CONSTRAINT` de la parte F** recorre la tabla entera, como en C90 a C99, C101, C102 y C103 y C100.

Las partes C, D y E pueden ir en horario: la consola vieja no llama a las rutas nuevas y las Functions nuevas no cambian nada de lo que usa el puesto. Igual conviene hacerlas enseguida de B, en orden. G y H se hacen con la consola nueva, en cualquier momento después de E.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la copia de la base | No | 10 minutos |
| B | VM `pbx`: la foto de antes, los dos índices y migrar a `0049` | No. Mientras se aplica la migración, los eventos esperan un instante | 15 minutos |
| C | El trabajo `descargas` | No | 15 minutos |
| D | Functions | No | 5 minutos |
| E | Hosting | No | 5 minutos |
| F | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| G | La carga inicial: valores de los estudios, condiciones de los encuestadores y parámetros del sistema | No | De 30 a 60 minutos, según cuántos estudios y encuestadores |
| H | Prueba de cada criterio en un estudio de prueba, **sin cerrar ningún mes real**, y la medición | Usa una llamada de prueba | 60 minutos |

**Cuánto tardan los índices.** En una base descartable con PostgreSQL 16 y 2.000.000 de eventos (250.000 inicios y 250.000 fines de sesión), el de los fines tardó 0,6 s (9,7 MB) y el de los inicios, 0,5 s (7,5 MB): los dos leen la tabla entera. En Cloud SQL la lectura es más lenta: contá unos segundos por millón de eventos, más lo que tarde en terminar la transacción más vieja abierta (B1 la muestra).

**Cuánto frena la migración.** Los candados son los de la `0048`. Arranca con `lock_timeout` de 5 s, toma `invoke.evento` esperándolo y después las otras tres sin esperar: si alguna está ocupada, suelta todo y reintenta cada 50 ms. Con los índices ya armados en B2 es corta:

- la guarda solo mira el catálogo, y los `CREATE INDEX IF NOT EXISTS` no hacen nada;
- el CHECK de `invoke.evento` entra `NOT VALID` y no recorre la tabla;
- lo demás son seis tablas vacías, funciones y un disparador.

En la base descartable de 2.000.000 de eventos, con los índices ya armados, la migración tardó 0,06 s. Si en 5 s no consigue los candados, **falla limpio** con `lock_not_available`, sin haber cambiado nada, y alcanza con repetir B3. **Sin B2, en una base de más de un millón de eventos, la `0049` no se aplica**: la guarda falla y lo dice. El `VALIDATE` de la parte F tardó 0,7 s con esos 2.000.000 de eventos y toma un candado que no frena las escrituras.

**El orden es obligatorio: C100 aplicado → copia → foto (B1) → índices (B2) → migración (B3) → trabajo `descargas` (C) → Functions (D) → Hosting (E) → `VALIDATE` (F) → carga inicial (G) → prueba (H).**

- **Los índices antes que la migración.** Armarlos dentro de la migración frenaría los eventos mientras dura. La guarda de la `0049` se asegura de que estén y de que sean los que espera.
- **La base antes que el código.** Las rutas nuevas usan lo que agrega la `0049`. Lo viejo anda con la base nueva: nadie escribe todavía los tipos nuevos.
- **El trabajo `descargas` antes que Functions.** Desde D, cada valor de un estudio que se carga deja un `liquidacion_configurada` con su estudio, que aparece en la auditoría de ese estudio. Bajada por la cola con el trabajo viejo, esa fila diría `liquidacion_configurada` en lugar de la frase. El trabajo nuevo arma también todo lo de antes.
- **Functions antes que Hosting.** La consola nueva llama a rutas que las Functions viejas no tienen (`404`).
- **El `VALIDATE` (F)**, fuera de horario y por `psql`, a mano y con el nombre de la restricción. **No uses un script genérico que valide todo lo que esté `NOT VALID`**: `telefono_discable` queda así **a propósito** (DI-44). Desde B3 hasta F, las líneas de C90 a C99, de C101, de C102 y C103, de C100 y de esta guía en el verificador dan ✘, porque miran el mismo `evento_tipo_check`, que la `0049` reemplaza. Es esperable.
- **La carga inicial (G) antes de mirar o cerrar un mes.** Sin valores, cada estudio con completas suma $0 y el mes no se puede cerrar; sin condiciones, todos se liquidan como variables.

**Lo que cambia para la sala apenas está desplegado:**

- Nada en el puesto ni en el discador.
- La supervisión y la administración ven la sección **Liquidación** y, en **Sala en vivo**, lo cobrado en cada card. Hasta la carga inicial (G), los números no sirven: todos los estudios suman $0 y todos los encuestadores salen «Sin condición cargada».
- La investigación no ve nada de la liquidación: ni la sección, ni la tarjeta del estudio, ni lo cobrado.
- Ningún mes queda cerrado: el primer cierre lo decide la administración cuando el mes coincide con la planilla (ver G4).

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` (define `PROYECTO`, `REGION` y `ZONA`) y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo** para B y F.
- Para la parte G, la planilla de la liquidación que hoy se hace a mano: el valor del caso de cada estudio en curso, la condición y los sobreprecios de cada encuestador y los jornales y horas mínimas, con el mes desde el que se quiere liquidar con INVOKE.
- Para la parte H:
  - un usuario **administrador** (abajo, Adm), un **supervisor** (abajo, Sup), una **investigadora** (abajo, Inés) y **una encuestadora de prueba** (abajo, Ana), cada uno en su navegador. Ana tiene que ser una usuaria de prueba, no una encuestadora real: H le carga una condición y le acredita una completa;
  - **un teléfono de gente del equipo** para la llamada de prueba (abajo, el teléfono A).
  - El estudio de prueba lo armás en H1.

**C100 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- La línea de `DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md` empieza con ✔ (con su «+ a mano» del `pacer`).
- La de `DESPLIEGUE - C104 liquidación de los encuestadores.md` empieza con ✘: es lo que falta.
- Si C100 tiene ✘, aplicá antes esa guía. Si lo único que le falta es `restricción evento_tipo_check de invoke.evento validada`, hacé primero su parte G, que tarda 5 minutos. Así la parte F de esta guía parte de un CHECK validado.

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
ls web/js/config.js db/migrations/0049_liquidacion_de_los_encuestadores.sql invoke/servicios/liquidacion.py web/js/liquidacion-reglas.js scripts/medir_liquidacion.py
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los cinco archivos sin error y el segundo dice `0049_liquidacion_de_los_encuestadores.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de tocarla, una copia a mano con nombre:

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C104"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C104` y su estado es `SUCCESSFUL`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0049_liquidacion_de_los_encuestadores.sql && echo "la versión trae C104"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c104.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C104`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, los Dockerfile de Cloud Run ni las dependencias.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

Ahora, la foto. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`. Las consultas dicen dónde está la base, cuántos eventos hay (la guarda mira esa cuenta), cuánto van a ocupar los índices, si ya existen y si hay transacciones viejas abiertas, que harían esperar a B2:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
gcloud sql instances describe invoke --format='value(settings.dataDiskSizeGb,settings.storageAutoResize)'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT reltuples::bigint FROM pg_class WHERE oid = 'invoke.evento'::regclass" -c \
  "SELECT count(*), count(*) FILTER (WHERE tipo IN ('sesion_iniciada', 'sesion_finalizada')), pg_size_pretty(count(*) FILTER (WHERE tipo IN ('sesion_iniciada', 'sesion_finalizada')) * 40) FROM invoke.evento" -c \
  "SELECT pg_size_pretty(pg_database_size(current_database()))" -c \
  "SELECT count(*) FROM pg_class c WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname LIKE 'evento_sesion_%'" -c \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT pid, application_name, now() - xact_start, state, left(query, 60) FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '5 minutes'"
```

**Comprobá**, línea por línea:

1. El tamaño del disco de Cloud SQL en GB y si crece solo, por ejemplo `100	True`. Anotalo: la medición de H8 usa unos 3 GB mientras dura.
2. `0048_recalculo_de_casos.sql`: la base está donde la deja C100.
3. La cuenta de eventos que mira la guarda, por ejemplo `4812033`. Si pasa de un millón, sin B2 la migración no se aplica.
4. Cuántos eventos hay, cuántos son de sesión y la estimación de los dos índices, por ejemplo `4812950|61204|2391 kB`. Son chicos: solo tienen los eventos de sesión. Anotá la primera cantidad: B2 y F tardan según ella.
5. Cuánto ocupa la base.
6. `0`: los índices todavía no existen. Si da `1` o `2`, alguien ya corrió B2: la comprobación de B2 dice si están bien.
7. Cuántos puestos están conectados. Con la sala vacía, `0`. Si no, no frena nada, pero la migración tiene más chances de tener que reintentar.
8. Ninguna línea: no hay transacciones abiertas hace más de 5 minutos. Si hay alguna, B2 la va a esperar. Si es de `invoke-*` (la aplicación), suele terminar sola en segundos. Si lleva mucho, averiguá qué es antes de seguir.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c104.commit)`.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes B, C, F, G y H y «Volver atrás» la vuelven a usar, y abajo se llama «la terminal de la VM». Las partes C, D y E van en otra terminal, en tu máquina.

Si la sesión se cortó, en tu máquina `source ~/invoke-despliegue.env` y `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap`, y ya en la VM:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(nombre) FROM invoke_meta.migracion"
```

**Comprobá:** `0048_recalculo_de_casos.sql` antes de B3, o `0049_liquidacion_de_los_encuestadores.sql` después. Si `gcloud` pide credenciales, `gcloud auth login --no-launch-browser`, como en B1.

### B2. Los dos índices, con CONCURRENTLY

**Dónde:** la terminal de la VM, **fuera de horario**. Hacelo siempre, aunque la base tenga menos de un millón de eventos: tarda poco y así la migración no arma nada con los eventos frenados.

Los dos `CREATE INDEX` van **exactamente así**: la guarda de la `0049` compara la definición que queda en la base con la que espera, y si no coincide no migra. Van en comandos separados (`-c`), porque `CONCURRENTLY` no puede ir en una transacción, y sin tiempo límite.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -c "SET statement_timeout = 0" -c "SET lock_timeout = 0" -c "\timing on" \
  -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS evento_sesion_fin_idx ON invoke.evento (participante_id, (datos ->> 'sesion_id'), id) WHERE tipo = 'sesion_finalizada'" \
  -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS evento_sesion_ini_idx ON invoke.evento (participante_id, id) WHERE tipo = 'sesion_iniciada'"
```

Mientras arma, la sala sigue escribiendo eventos. No cortes la sesión: si se corta a mitad, el índice queda inválido (ver «Si algo falla»).

**Comprobá:** dos veces `CREATE INDEX`, cada uno con su tiempo (unos segundos por millón de eventos de B1). Después, que los dos quedaron válidos y con la definición que espera la `0049`:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -qAt -c "SET search_path = pg_catalog" -c \
  "SELECT c.relname, i.indisvalid, pg_get_indexdef(i.indexrelid) = CASE c.relname WHEN 'evento_sesion_fin_idx' THEN 'CREATE INDEX evento_sesion_fin_idx ON invoke.evento USING btree (participante_id, ((datos ->> ''sesion_id''::text)), id) WHERE (tipo = ''sesion_finalizada''::text)' ELSE 'CREATE INDEX evento_sesion_ini_idx ON invoke.evento USING btree (participante_id, id) WHERE (tipo = ''sesion_iniciada''::text)' END, pg_size_pretty(pg_relation_size(i.indexrelid)) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname IN ('evento_sesion_fin_idx', 'evento_sesion_ini_idx') ORDER BY c.relname"
```

Dos líneas, las dos con `|t|t|`:

- `evento_sesion_fin_idx|t|t|…` y `evento_sesion_ini_idx|t|t|…`, con tamaños parecidos a la estimación de B1 (la mitad cada uno, más o menos).

El primer `t` es «válido» y el segundo, «la definición es la esperada».

**Si algo falla:**

- **Un índice con `|f|`** (inválido): el `CREATE INDEX` se cortó a mitad (la sesión se cayó, un error, un `Ctrl+C`). `IF NOT EXISTS` no lo arregla, porque el índice existe. Borralo sin frenar la sala y repetí B2:

  ```bash
  INDICE=evento_sesion_fin_idx     # o evento_sesion_ini_idx: el que dio |f|
  sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c "DROP INDEX CONCURRENTLY IF EXISTS invoke.$INDICE"
  ```

  **Comprobá:** `DROP INDEX`. Repetí B2 desde el principio.
- **Un índice con `|t|f|`** (otra definición): alguien creó un índice con ese nombre de otra forma. Lo mismo: borralo con el comando de arriba y repetí B2.
- **Una sola línea, o ninguna**: el `CREATE INDEX` que falta falló, y el error está arriba. Corregí y repetí B2: `IF NOT EXISTS` saltea el que ya quedó bien.
- **Tarda mucho más que la estimación sin decir nada**: está esperando una transacción vieja. En otra terminal de la VM, la consulta 8 de B1 dice cuál.

**Volver atrás:** si no vas a seguir con B3, los índices pueden quedar (no molestan: aceleran el informe de inactividad y suman muy poco a cada evento de sesión) o borrarse con el `DROP INDEX CONCURRENTLY` de arriba, uno por uno. Si los borrás, antes de migrar repetí B2.

### B3. Migración

**Dónde:** la terminal de la VM, en la misma sesión, enseguida de B2.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0049_liquidacion_de_los_encuestadores.sql` y termina con `accesos verificados`.

Y lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT convalidated, pg_get_constraintdef(oid) LIKE '%''liquidacion_configurada''%' AND pg_get_constraintdef(oid) LIKE '%''liquidacion_cerrada''%' AND pg_get_constraintdef(oid) LIKE '%''liquidacion_reabierta''%' AND pg_get_constraintdef(oid) LIKE '%''liquidacion_descargada''%' AND pg_get_constraintdef(oid) LIKE '%''recalculo_terminado''%' FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'" -c \
  "SELECT (SELECT count(*) FROM invoke.liquidacion_valor_estudio) + (SELECT count(*) FROM invoke.liquidacion_condicion) + (SELECT count(*) FROM invoke.liquidacion_parametros) + (SELECT count(*) FROM invoke.liquidacion_cierre) + (SELECT count(*) FROM invoke.liquidacion_linea) + (SELECT count(*) FROM invoke.liquidacion_completa), (SELECT count(*) FROM invoke.evento WHERE tipo LIKE 'liquidacion\_%')" -c \
  "SELECT count(*) FILTER (WHERE tgname LIKE '%\_inmutable'), count(*) FILTER (WHERE tgname LIKE '%\_inmutable\_truncate') FROM pg_trigger WHERE tgrelid::regclass::text IN ('invoke.liquidacion_valor_estudio', 'invoke.liquidacion_condicion', 'invoke.liquidacion_parametros', 'invoke.liquidacion_cierre', 'invoke.liquidacion_linea', 'invoke.liquidacion_completa')" -c \
  "SELECT string_agg(tgname, ' ') FROM pg_trigger WHERE tgrelid = 'invoke.evento'::regclass AND tgname = 'evento_validar_liquidacion'" -c \
  "SELECT count(*) FILTER (WHERE has_function_privilege('invoke_app', p.oid, 'EXECUTE') AND p.prosecdef), count(*) FILTER (WHERE has_function_privilege('invoke_lectura', p.oid, 'EXECUTE')), count(*) FILTER (WHERE 'jit=off' = ANY (p.proconfig)), count(*) FILTER (WHERE 'plan_cache_mode=force_custom_plan' = ANY (p.proconfig)) FROM pg_proc p WHERE p.pronamespace = 'invoke'::regnamespace AND p.proname IN ('puede_ver_liquidacion', 'configurar_valor_estudio', 'configurar_condicion', 'configurar_parametros', 'liquidacion_historial', 'liquidacion_condiciones', 'liquidacion_mes', 'liquidacion_resumen', 'cerrar_liquidacion', 'reabrir_liquidacion', 'registrar_liquidacion_descargada')" -c \
  "SELECT bool_or(has_table_privilege(r, t, 'SELECT') OR has_table_privilege(r, t, 'INSERT')) FROM unnest(ARRAY['invoke_app', 'invoke_lectura']) r, unnest(ARRAY['invoke.liquidacion_valor_estudio', 'invoke.liquidacion_condicion', 'invoke.liquidacion_parametros', 'invoke.liquidacion_cierre', 'invoke.liquidacion_linea', 'invoke.liquidacion_completa']) t" -c \
  "SELECT string_agg(c.relname || '=' || i.indisvalid::text, ' ' ORDER BY c.relname) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname LIKE 'evento\_sesion\_%'"
```

**Comprobá**, consulta por consulta:

1. `f|t`: el CHECK tiene los cuatro tipos nuevos, conserva el último de C100 y todavía no está validado. Se valida en la parte F.
2. `0|0`: las seis tablas nuevas están vacías y nadie escribió todavía un hecho de la liquidación.
3. `6|6`: cada una de las seis tablas tiene su disparador contra `UPDATE` y `DELETE` y el de `TRUNCATE`.
4. `evento_validar_liquidacion`.
5. `11|0|3|3`: las once funciones con GRANT son `SECURITY DEFINER` y las puede llamar `invoke_app`; `invoke_lectura`, ninguna. Tres (el resumen, el detalle y el cierre) apagan el JIT y piden un plan propio en cada llamada (DI-246).
6. `f`: ni `invoke_app` ni `invoke_lectura` pueden leer ni escribir las tablas nuevas. Solo las funciones, que miran el rol (R104.6).
7. `evento_sesion_fin_idx=true evento_sesion_ini_idx=true`: los índices de B2, intactos.

**Si algo falla:**

- **`lock_not_available`** («la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr»): alguien tenía tomada `invoke.evento`, `invoke.estudio`, `invoke.usuario` o `invoke.participante` más de 5 s. No cambió nada: repetí B3. Si falla tres veces seguidas, mirá quién la tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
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
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c104.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c104.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT revision, datos, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1"
```

Una línea con la revisión nueva, `"fase": "termino"`, `"resultado": "ok"` y `hace_s` de unos pocos minutos como mucho.

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`). Sin el trabajo nuevo **no sigas con D**.

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c104.txt)`. Antes, leé «Volver atrás», al final, punto 3.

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
for ruta in estudios/1/liquidacion usuarios/x/liquidacion liquidacion/condiciones liquidacion/parametros liquidacion liquidacion/encuestadores/1 liquidacion/totales; do
  curl -s -o /dev/null -w "GET $ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
for ruta in estudios/1/liquidacion usuarios/x/liquidacion liquidacion/parametros liquidacion/cerrar liquidacion/reabrir liquidacion/descargar; do
  curl -s -o /dev/null -X POST -w "POST $ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Trece líneas, de `GET estudios/1/liquidacion 401` a `POST liquidacion/descargar 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.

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
for js in supervision.js:pintarLiquidacion supervision.js:botonesCierre supervision.js:bajarLiquidacion supervision.js:p-cobrado admin.js:parametrosSistema admin.js:/liquidacion liquidacion-reglas.js:LEYENDA liquidacion-reglas.js:textoConfirmarCierre liquidacion-reglas.js:textoCobrado comun.js:apiArchivo; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:})"
done
echo "equipos.css $(curl -s https://$PROYECTO.web.app/css/equipos.css | grep -c 'p-cobrado')"
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Once líneas, todas con un número mayor que `0`: la sección **Liquidación** con el cierre y la descarga, lo cobrado en la card, la configuración de Administración, las reglas de la pantalla y la descarga con el nombre del servidor están publicados.
- La línea de `DESPLIEGUE - C104 liquidación de los encuestadores.md` empieza con ✘ y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada — sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario`. Las de C90 a C99, C101, C102 y C103 y C100 dicen lo mismo. Es la parte F. Si dice algo más, mirá qué: `imagen de descargas con 3063f89` es C2, una ruta es D y una marca de `web/js` es E.

**Que recarguen.** A supervisión y administración: que recarguen la consola y Administración (Ctrl+Shift+R, o Cmd+Shift+R en macOS). Los puestos no necesitan recargar: no cambió nada del puesto. Contales:

- En la barra lateral de la consola hay una sección nueva, **Liquidación**. Hasta que la administración cargue los valores (parte G), los montos no sirven: todo suma $0.
- La investigación no la ve.
- Ver «Liquidación» en el capítulo del supervisor de `docs/manual.md` y «Liquidación de los encuestadores» en el del administrador.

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
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo: en la base descartable, 0,7 s con 2.000.000 de eventos; en Cloud SQL, algo más (B1 dice cuántos eventos hay).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de C90 a C99, de C101, de C102 y C103, de C100 y de `DESPLIEGUE - C104 liquidación de los encuestadores.md` empiezan con ✔.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`, un `CREATE INDEX CONCURRENTLY` que sigue corriendo). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_0049_el_check_queda_not_valid_y_validarlo_pasa`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte G — La carga inicial

**Dónde:** el navegador de Adm, en **Administración**, y la terminal de la VM para las comprobaciones. No llama a nadie.

La administración carga, **con vigencia desde el primer día del mes que se quiere liquidar con INVOKE**, el valor del caso de los estudios, la condición de cada encuestador y los parámetros del sistema. Es lo que pide el pedido para después del despliegue, y la base lo permite porque es la primera vigencia de cada uno: una vigencia nueva empieza hoy o después, salvo **antes de la primera** de su estudio, encuestador o sistema (DI-248).

**Antes de cargar, tené en cuenta:**

- **Revisá cada valor antes de tocar Agregar.** Una vigencia no se borra ni se edita: es un hecho. Con el mismo «Rige desde» se corrige solo mientras esa fecha no pasó. Un error en la carga inicial (con fecha del día 1, ya pasada) se corrige **desde hoy** con otra vigencia; los días entre el 1 y ayer quedan con el valor equivocado hasta que se cierre el mes, y la diferencia se arregla a mano en la planilla de ese mes. Por eso, si dudás de un valor, cargalo desde hoy y no desde el día 1.
- **Nunca en un mes cerrado.** Hoy no hay ninguno: el primero lo cierra la administración en G4.
- **Una vez cargada una vigencia, ya no se puede cargar otra con fecha anterior a hoy y posterior a esa.** Elegí bien el mes antes de empezar: si la primera la cargás desde el 1 de diciembre, no vas a poder cargar después otra desde el 15 de diciembre si hoy ya es 29.

### G1. Qué hay que cargar

En la terminal de la VM. Cambiá el mes por el día 1 del mes que se va a liquidar con INVOKE. La zona es la del sistema: la de `INVOKE_TZ` en `functions/.env.invoke-equipos`, o `America/Montevideo` si no está:

```bash
TZ_SISTEMA=America/Montevideo     # INVOKE_TZ de Functions; si no está, esta
MES=2026-12-01                    # el día 1 del mes que se va a liquidar
ADM_UID=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT uid FROM invoke.usuario WHERE activo AND 'administrador' = ANY (roles) ORDER BY uid LIMIT 1")
echo "$ADM_UID"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT codigo, nombre, estado FROM invoke.estudio WHERE estado <> 'cerrado' ORDER BY codigo" -c \
  "SELECT x ->> 'codigo' AS estudio_con_completas_y_sin_valor, x ->> 'completas' AS completas FROM jsonb_array_elements(invoke.liquidacion_resumen('$ADM_UID', '$MES', '$TZ_SISTEMA') -> 'avisos' -> 'estudios_sin_valor') x" -c \
  "SELECT u.nombre, u.email, array_to_string(u.roles, ', ') AS roles FROM invoke.usuario u JOIN invoke.participante p ON p.usuario_uid = u.uid AND p.tipo <> 'agente_ia' WHERE u.activo ORDER BY u.nombre" \
  | tee ~/c104-carga-inicial.txt
```

**Comprobá:** imprime el uid de un administrador y tres listas, que quedan en `~/c104-carga-inicial.txt`, en la VM:

1. Los estudios que no están cerrados (borradores, activos y pausados). A todos les va el valor del caso.
2. Los estudios que ya tienen completas en ese mes y no tienen valor, con cuántas. Incluye estudios ya cerrados que trabajaron en el mes: también les va el valor, o el mes no se va a poder cerrar.
3. Quienes tienen puesto: los encuestadores, los supervisores y cualquier otro usuario que haya entrado alguna vez al puesto. A todos les va su condición; también a Ana, la de prueba (abajo).

### G2. Cargar

Adm, en **Administración**. En cada formulario, **Rige desde** viene con hoy: cambialo por el día 1 del mes de G1. Debajo dice «Es la primera: puede empezar antes de hoy, para cubrir el mes que se quiere liquidar, salvo un mes cerrado.». **Agregar vigencia** pide confirmación («Agregar vigencia») y **Agregar** guarda; sale «Vigencia agregada.».

1. **Parámetros del sistema** (barra lateral). **Jornal mínimo ($)**, **Jornal mínimo calificado ($)**, **Horas mínimas de lunes a viernes (h:mm)** y **Horas mínimas sábado y domingo (h:mm)**, por ejemplo `1200`, `1500`, `4:00` y `3:00`. Si el calificado es menor que el común, la confirmación avisa y deja guardar igual.
2. **Cada estudio de las listas 1 y 2**: **Estudios** → el estudio → **Parámetros**, tarjeta **Liquidación**. **Valor del caso completo ($)** y, si corresponde, **Estudio calificado**. Un estudio de prueba o interno que no se paga lleva `0`: «sin valor» es no tener ninguno, y bloquea el cierre.
3. **Cada persona de la lista 3**: **Usuarios** → en su fila, botón **Liquidación** → **Condición de liquidación**. **Condición** (`fijo` o `variable`), **Sobreprecio por antigüedad (%)** y **Sobreprecio por idiomas (%)**, de 0 a 100 con hasta dos decimales. A **Ana**, la de prueba: `variable`, `0` y `0`. Cerrá el modal: la columna **Liquidación** dice la condición, por ejemplo «fijo · 10 % antig. · 5 % idiomas».

Cada pantalla muestra arriba lo vigente y, a la derecha, el **Historial** (Desde, Valor, Estado, Quién, Cargado).

**Si algo falla:**

- «una vigencia nueva empieza hoy (DD/MM/AAAA) o después»: ese estudio, persona o el sistema ya tenía una vigencia con fecha igual o anterior. Mirá su historial: si ya está la del día 1 con el valor bien, no hace falta nada; si está mal, ver «Antes de cargar».
- «DD/MM/AAAA cae en un mes cerrado»: alguien cerró un mes. Mirá el historial del mes en la consola (**Liquidación**) y hablalo con la administración antes de seguir.
- «Los porcentajes van de 0 a 100, con hasta dos decimales.» o «… va en pesos, de 0 en adelante y con hasta dos decimales.»: el valor está mal escrito; la coma o el punto valen como separador decimal.
- Un usuario sin botón **Liquidación** en Usuarios no encuesta (no tiene puesto): no se liquida.

### G3. Comprobá

En la terminal de la VM, con las variables de G1:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT 'estudios', count(*), min(desde), max(desde) FROM invoke.liquidacion_valor_estudio UNION ALL SELECT 'condiciones', count(*), min(desde), max(desde) FROM invoke.liquidacion_condicion UNION ALL SELECT 'parametros', count(*), min(desde), max(desde) FROM invoke.liquidacion_parametros" -c \
  "SELECT e.codigo FROM invoke.estudio e WHERE e.estado <> 'cerrado' AND NOT EXISTS (SELECT 1 FROM invoke.liquidacion_valor_estudio v WHERE v.estudio_id = e.id) ORDER BY e.codigo" -c \
  "SELECT jsonb_array_length(r -> 'avisos' -> 'estudios_sin_valor'), jsonb_array_length(r -> 'avisos' -> 'sin_condicion'), jsonb_array_length(r -> 'avisos' -> 'fijos_sin_parametros'), r -> 'totales' ->> 'encuestadores', r -> 'totales' ->> 'completas', r -> 'totales' ->> 'total' FROM (SELECT invoke.liquidacion_resumen('$ADM_UID', '$MES', '$TZ_SISTEMA') AS r) x"
```

**Comprobá:**

1. Tres líneas, `estudios|N|…`, `condiciones|N|…` y `parametros|1|…`, con las cantidades que cargaste y `min(desde)` igual al día 1 de G1.
2. Ninguna línea: todos los estudios no cerrados tienen valor.
3. `0|0|0|ENCUESTADORES|COMPLETAS|TOTAL`: ningún estudio con completas y sin valor, nadie sin condición y ningún fijo sin parámetros; después, cuántos encuestadores tienen fila en el mes, sus completas y el total. Si alguno de los tres primeros no es `0`, falta cargar algo: la pantalla **Liquidación** de ese mes lo nombra en sus avisos.

### G4. El primer mes

Esto no es parte del despliegue, pero conviene saberlo ya. La métrica del pedido es que **el primer mes liquidado con C104 coincida con la liquidación hecha a mano**, encuestador por encuestador. Cuando termine el mes de G1:

1. Sup o Adm bajan el Excel del mes (**Liquidación** → el mes → **Descargar Excel**) y lo comparan con la planilla. Cada diferencia se explica por un error de la planilla o se corrige antes de cerrar (una clasificación mal puesta, un valor mal cargado desde hoy). La pregunta frecuente del manual («¿Por qué la liquidación no da lo mismo que la productividad o el tablero?») explica las diferencias esperables.
2. Recién entonces Adm toca **Cerrar el mes**. **El primer cierre fija el inicio de la liquidación**: ningún mes anterior se podrá cerrar después, y desde ahí se cierran en orden. No lo hagas para probar.

---

## Parte H — Prueba de cada criterio

**Dónde:** los navegadores de «Qué necesitás» y la terminal de la VM, con las variables de G1. H2 a H6 usan una llamada de prueba al teléfono A: hacela fuera de horario o con la sala sin llamadas reales. H8 mide y no llama a nadie.

**No se cierra ningún mes real.** Cerrar y reabrir se prueban hasta la confirmación y **Cancelar**: el primer cierre fija el inicio de la liquidación (G4), y lo cubren las pruebas automáticas con el ejemplo del pedido (`test_r104_4_ejemplo_noviembre_correccion_entra_como_ajuste_en_diciembre`, `test_r104_4_ejemplo_reabrir_noviembre_absorbe_el_ajuste`, `test_r104_4_no_se_reabre_si_el_siguiente_esta_cerrado`, `test_r104_4_ajustes_se_recalculan_abierto_y_quedan_fijos_al_cerrar`).

La completa de prueba de Ana cae en el mes en curso. Al final (H9) se corrige y Ana queda con $0,00: su fila sigue apareciendo en el mes, con las horas de la prueba, porque tuvo horas logueadas.

### H1. El estudio de prueba

1. En tu máquina, el cuestionario (una pantalla) y la guía, con un caso. Cambiá el número por el del teléfono A:

   ```bash
   TELEFONO_A=099123456     # el teléfono A, como lo escribirías
   cat > ~/c104-prueba.json <<'EOF'
   {"formato": 1, "id": "C104_PRUEBA", "nombre": "Prueba C104", "bloques": [{"id": "B", "pantallas": [
   {"id": "S_UNO", "preguntas": [{"id": "P_UNO", "tipo": "simple", "texto": "¿Usa el servicio?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}
   ]}]}
   EOF
   printf 'identificador;telefono\r\nC1;%s\r\n' "$TELEFONO_A" > ~/c104-guia.csv
   python3 -m json.tool ~/c104-prueba.json > /dev/null && echo "JSON bien formado"
   cat ~/c104-guia.csv
   ```

   **Comprobá:** imprime `JSON bien formado` y la guía: `C1` con el teléfono A.
2. Adm, en **Administración → Estudios → Nuevo estudio**: código `PRUEBA-C104`, nombre «Prueba C104» y **Modo de discado** `preview`. Después, en **Parámetros**, tarjeta **Encuestadores asignados**: tildá a Ana y **Guardar asignación**.
3. Inés, en el editor del cuestionario de «Prueba C104»: **Importar JSON** y elegí `~/c104-prueba.json`. **Guardar** y **Publicar**.
4. Adm, en **Muestra**, tarjeta **Cargar guía**: `~/c104-guia.csv`, con el nombre «Prueba C104». En el mapeo, `identificador` es el identificador y `telefono` es teléfono.
5. Adm: **Parámetros → Activar**.

### H2. R104.1: el valor del estudio, la condición de Ana y el historial

1. **El estudio.** Adm, en **Parámetros** de «Prueba C104», tarjeta **Liquidación**: dice «Sin valor cargado» y el historial, «Todavía no se cargó ninguna vigencia.».
   - **La carga inicial.** **Rige desde**: ayer. **Valor del caso completo ($)** `200`, tildá **Estudio calificado**, **Agregar vigencia** → **Agregar**. Arriba queda «$200,00 por caso · calificado desde el DD/MM/AAAA» (ayer) y en el historial una fila con **Estado** «vigente» y **Quién** Adm. Una fecha pasada vale porque es la primera de este estudio.
   - **Una fecha pasada, ya no.** Otra vez **Rige desde**: ayer. Debajo de la fecha ya avisa «Una vigencia nueva empieza hoy o después. Antes del DD/MM/AAAA (la primera) solo vale para cargar lo que nunca tuvo valor.». Valor `210`, **Agregar vigencia** → **Agregar**: debajo del formulario, en rojo, la base dice «una vigencia nueva empieza hoy (DD/MM/AAAA) o después». No se guardó nada.
   - **Una programada.** **Rige desde**: mañana, valor `250`. Debajo dice «Queda programada: rige desde el DD/MM/AAAA. Hasta entonces sigue la vigente.». **Agregar vigencia** → **Agregar**. Arriba sigue «$200,00 por caso · calificado»; el historial suma la de `$250,00` con **Estado** «programada».
   - **Corregir una programada.** **Rige desde**: mañana otra vez, valor `200`, tildado, **Agregar vigencia** → **Agregar**. En el historial, la de `$250,00` pasa a «corregida» y la nueva queda «programada»: con el mismo desde gana la última, y nada se borra.
2. **La condición de Ana.** Adm, en **Usuarios**: la columna **Liquidación** de Ana dice «variable» (de G2). Botón **Liquidación** → **Condición de liquidación**:
   - **Condición** `fijo`, **Sobreprecio por antigüedad (%)** `10,555` y **Sobreprecio por idiomas (%)** `5`, **Rige desde** hoy, **Agregar vigencia**: debajo del formulario dice «Los porcentajes van de 0 a 100, con hasta dos decimales.» y no pide confirmación.
   - **Sobreprecio por antigüedad (%)** `10`, **Agregar vigencia** → **Agregar**. Arriba: «fijo · 10 % antig. · 5 % idiomas desde el DD/MM/AAAA» (hoy). En el historial, la de G2 («variable», «anterior») y esta («vigente»).
   - Cerrá el modal: la columna dice «fijo · 10 % antig. · 5 % idiomas».
3. **Parámetros del sistema.** Adm: arriba, lo vigente de G2, «Jornal $… · calificado $… · mínimo 4 h de lunes a viernes y 3 h sábado y domingo» (con tus valores), y el historial con una fila. **Rige desde**: ayer, sin cambiar los valores, **Agregar vigencia** → **Agregar**: «una vigencia nueva empieza hoy (DD/MM/AAAA) o después», salvo que hoy sea el día 1 de G1 (entonces ayer es anterior a la primera, se aceptaría con los mismos valores y no cambia nada: salteá este paso).
4. **R104.6.** Inés abre **Administración**: en la barra lateral no están **Parámetros del sistema** ni **Usuarios**, y en los **Parámetros** de «Prueba C104» no está la tarjeta **Liquidación**. Sup no entra a **Administración**.
5. **El hecho, sin montos.** En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.tipo, u.nombre, e.datos ->> 'ambito', e.datos ->> 'desde', e.datos ? 'corrige', (SELECT string_agg(k, ',' ORDER BY k) FROM jsonb_object_keys(e.datos) k) FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo = 'liquidacion_configurada' ORDER BY e.id DESC LIMIT 4"
   ```

   **Comprobá:** cuatro líneas, de la más nueva a la más vieja: la condición de Ana (`liquidacion_configurada|Adm|encuestador|HOY|f|ambito,desde,uid,vigencia_id`), la corrección de la programada (`…|estudio|MAÑANA|t|ambito,corrige,desde,vigencia_id`), la programada y la carga inicial del estudio (`…|estudio|AYER|f|ambito,desde,vigencia_id`). Ninguna clave tiene un monto ni un porcentaje: están en las tablas de vigencias, que solo lee la administración (DI-249).

### H3. Una completa

1. Ana entra al puesto, elige «Prueba C104» y toca **Pedir caso**. Le llega `C1`.
2. Ana toca **Llamar** en el teléfono A. Quien tiene el teléfono A atiende.
3. Ana: **Calificar llamada → 4 Contesta**, **Calificar encuesta → Acepta**, en `P_UNO` **Sí** y **Terminar como Completa**.
4. Ana se queda logueada unos minutos más y toca **Salir**: sus horas del día son las de esta sesión.

### H4. R104.2 y R104.3: la pantalla de la sala

Sup, en la consola: **Liquidación**.

1. **Arriba.** El selector dice el mes en curso con «(actual)», y lista los últimos 24 meses. La leyenda, tal cual: «Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo». En **Estado del mes**: **Abierto** y «diciembre de 2026: abierto. Se recalcula cada vez que se abre: cifras al DD/MM/AA, HH:MM.» (con el mes en curso), y «Días en America/Montevideo.» (la zona del sistema). Avisos: ninguno, «Sin avisos: …», si G quedó completa. Sup no ve **Cerrar el mes**.
2. **La fila de Ana.** En **Encuestadores**: Ana, **Condición** `fijo` (o «fijo y variable»: fue variable desde el día 1 de G1 y es fija desde hoy; los días sin horas no tienen fila), **Completas** `1`, **Por casos** `$230,00` (200 × 1,15), **Complementos** `$0,00`, **Ajustes** `$0,00` y **Total** `$230,00`. Abajo, la fila **Total** del mes.
3. **El detalle.** Un clic en la fila de Ana (o Tab hasta ella y Enter): se abre el día de hoy, por ejemplo «mar 29/12», con **Completas por estudio** «1 en PRUEBA-C104», **Por casos** `$230,00`, **Horas** (las de su sesión de H3, por ejemplo «25 min»), **Mínimo de horas** («4 h» de lunes a viernes, «3 h» sábado y domingo, con tus valores), **Jornal** «calificado $…» (el estudio es calificado y tuvo horas en él), **Complemento** `$0,00` (no llegó al mínimo de horas) y **Total del día** `$230,00`. Abajo, **Ajustes**: «Sin ajustes en este mes.». **Actualizar** recalcula y la fila sigue abierta; otro clic la cierra.
4. **R104.2, las horas son las de C99.** Sup, en **Inactividad**: **Desde** y **Hasta** hoy, **Estudios** todos. La fila de Ana de hoy tiene en **Tiempo logueado** el mismo tiempo que **Horas** en el detalle de la liquidación (acá en h:mm:ss; en el detalle, redondeado al minuto). Lo cubre en detalle `test_r104_2_horas_iguales_al_informe_c99`.
5. **R104.6.** Inés entra a la consola de supervisión: en la barra lateral no está **Liquidación**. Un encuestador no entra a la consola.

### H5. P1, R104.5 y la auditoría

1. **P1, lo cobrado.** Sup, en **Sala en vivo** de «Prueba C104», con Ana conectada (que entre al puesto de nuevo y quede en pausa): su card dice «· cobrado en MES $230,00». Se actualiza al entrar a **Sala en vivo** y cada 5 minutos. Inés no ve la sala.
2. **R104.5, el Excel.** Sup, en **Liquidación**, **Descargar Excel**. Baja `liquidacion_AAAA-MM_abierta.xlsx` (el mes en curso). Abrilo:
   - tres hojas: **Resumen**, **Detalle diario** y **Ajustes**;
   - en **Resumen**, en A1 y en negrita, la leyenda; después **Mes**, **Estado** («Abierto: cifras al DD/MM/AAAA HH:MM») y **Zona**, y la tabla Encuestador | Condición | Completas | Por casos | Complementos | Ajustes | Total, con Ana en `230,00` y la fila **Total**;
   - en **Detalle diario**, la fila de Ana de hoy en PRUEBA-C104: **Completas** 1, **Valor del caso** 200,00, **Antigüedad %** 10,00, **Idiomas %** 5,00, **Por casos** 230,00, las horas, **Mínimo de horas**, **Jornal** «calificado» con su monto en **Jornal $**, **Complemento** 0,00 y **Total del día** 230,00;
   - **Ajustes**, vacía (solo el encabezado).
3. **El CSV.** **Descargar CSV**: baja `liquidacion_AAAA-MM_abierta.csv`, con las mismas filas del detalle (encabezados técnicos: `encuestador;dia;estudio;completas;…`), separadas por punto y coma y con coma decimal. En Excel, las tildes se ven bien.
4. **Cada descarga deja su hecho.** En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.tipo, u.nombre, e.datos ->> 'mes', e.datos ->> 'estado', e.datos ->> 'formato', e.datos ->> 'vigente', e.estudio_id IS NULL AND e.participante_id IS NULL FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo = 'liquidacion_descargada' ORDER BY e.id DESC LIMIT 2"
   ```

   **Comprobá:** `liquidacion_descargada|Sup|AAAA-MM-01|abierta|csv|true|t` y, abajo, la misma con `xlsx`: quién, qué mes, qué estado y qué formato, sin estudio ni encuestador y sin montos.
5. **La auditoría.** Adm, en **Auditoría → Auditoría de estudio** de «Prueba C104», con el grupo **Liquidación** marcado, **Ver**: «Liquidación: valor del caso, nueva vigencia desde el DD/MM/AAAA» por cada carga de H2 (la corrección, con «(corrige la cargada para ese día)»), con Adm como autor. La condición de un encuestador, los parámetros y las descargas no son de un estudio: no aparecen ahí, y la consulta de arriba y la de H2 los muestran.

### H6. R104.2: una completa corregida deja de contar

1. Sup, en **Corregir clasificaciones** de «Prueba C104»: buscá por el teléfono A. En la fila del intento de `C1` (dice «Completa»), **Corregir**, **Pasa a** «4 · Rechazada», motivo «prueba de C104», **Confirmar la corrección**.
2. Sup, en **Liquidación**, **Actualizar** (un mes abierto se recalcula cada vez que se abre): la fila de Ana dice **Completas** `0`, **Por casos** `$0,00` y **Total** `$0,00`. El detalle del día: **Completas por estudio** «—». Como el mes está abierto, no hay ajuste: la corrección se ve en su día. Si el mes estuviera cerrado, entraría como ajuste del mes siguiente, con su motivo («Corrección del caso N del DD/MM: completa → rechazada, −$230,00»).
3. La card de Ana en **Sala en vivo** dice «· cobrado en MES $0,00» la próxima vez que se pida (al volver a entrar a **Sala en vivo**).

### H7. R104.4 sin cerrar nada

Adm, en la consola, **Liquidación**.

1. **El mes en curso.** **Cerrar el mes** está deshabilitado y al lado dice, por ejemplo, «Diciembre de 2026 todavía no terminó: se puede cerrar desde el 01/01/2027». No hay **Reabrir el mes**: el mes no está cerrado.
2. **El mes anterior.** Elegilo en el selector.
   - Si G se cargó desde ese mes, **Cerrar el mes** puede estar habilitado. Tocalo: la confirmación dice «Vas a cerrar MES de AAAA con un total de $X para N encuestadores. Después no cambia: lo que se corrija entra como ajuste en el mes siguiente, con su motivo.». Compará el total y los encuestadores con la tabla. **Tocá Cancelar.** No toques **Cerrar el mes** del modal: cerraría el mes de verdad y fijaría el inicio de la liquidación (G4).
   - Si no, está deshabilitado y dice por qué, por ejemplo «Hay estudios con completas y sin valor del caso: …». Es lo que pide R104.4: el botón lo explica.
3. Sup, en el mismo mes: no ve **Cerrar el mes** ni **Reabrir el mes**. Si tocara la ruta, la base respondería «solo la administración cierra y reabre el mes» (lo cubre `test_r104_4_solo_administracion_cierra_y_reabre`).
4. Ningún mes quedó cerrado:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT count(*) FROM invoke.evento WHERE tipo IN ('liquidacion_cerrada', 'liquidacion_reabierta')" -c \
     "SELECT count(*) FROM invoke.liquidacion_cierre"
   ```

   **Comprobá:** `0` y `0`.

### H8. Medir: el mes en curso y 100 encuestadores con 30.000 completas en Cloud SQL

**Dónde:** la terminal de la VM, **fuera de horario**. No llama a nadie ni cambia nada de la base `invoke`.

1. **El mes en curso, en producción** (R104.3: menos de 5 s). Es lo que pide la pantalla al abrirse, dos veces:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "\timing on" -c \
     "SELECT jsonb_array_length(r -> 'filas') AS encuestadores, r -> 'totales' ->> 'completas' AS completas FROM (SELECT invoke.liquidacion_resumen('$ADM_UID', NULL, '$TZ_SISTEMA') AS r) x" -c \
     "SELECT jsonb_array_length(r -> 'filas') AS encuestadores, r -> 'totales' ->> 'completas' AS completas FROM (SELECT invoke.liquidacion_resumen('$ADM_UID', NULL, '$TZ_SISTEMA') AS r) x"
   ```

   **Comprobá:** dos veces los encuestadores y las completas del mes, cada una con un `Time:` por debajo de 5.000 ms. Anotalos.
2. **100 encuestadores y unas 30.000 completas en el servidor de Cloud SQL.** `scripts/medir_liquidacion.py` crea una base aparte, `tmp_c104_medir`, en el mismo servidor, le aplica las migraciones, carga unos 5,8 millones de eventos (100 encuestadores en 10 estudios, de lunes a sábado desde el día 1 de cuatro meses antes del mes pasado hasta ayer, con correcciones y promociones en el mes medido, que es el mes pasado: unas 30.000 completas), mide el resumen de ese mes siete veces y el detalle de un encuestador seis, en la misma conexión, y la borra al terminar, aunque algo falle. **Nunca toca la base `invoke`.** Carga el servidor unos minutos y ocupa unos 3 GB de disco mientras dura: si en B1 el disco no tenía ese lugar libre y crece solo (`True`), crecer es para siempre; en ese caso salteá este paso (lo cubre `test_r104_3_pantalla_en_menos_de_5_segundos`).

   ```bash
   sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
     -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
     sh -c 'pip install -q -r requirements.txt && python scripts/medir_liquidacion.py'
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT count(*) FROM pg_database WHERE datname = 'tmp_c104_medir'"
   ```

   **Comprobá:** imprime la carga («carga: … eventos, 100 encuestadores, …»), `mide como invoke_app` (o `mide como postgres`: con PostgreSQL 16, el `postgres` de Cloud SQL no es superusuario y no puede tomar el rol de la aplicación; las funciones son las mismas y el tiempo también), `resumen:` con siete tiempos, `detalle de un encuestador:` con seis, la referencia y al final `OK: la pantalla del mes en … s (< 5), 100 encuestadores y … completas, … eventos`. En una base descartable local tardó unos 5 minutos y medio (4 y medio de carga) y cada resumen, alrededor de 1 s; en Cloud SQL puede ser de 3 a 5 veces más, y sigue lejos del límite. Si los siete tiempos crecen del sexto en adelante, la función perdió su plan propio (DI-246): pasáselo a desarrollo. La última consulta da `0`: la base de la medición ya no está.

**Si algo falla:**

- Más de 5.000 ms en el paso 1, o `NO CUMPLE` en el 2: anotá los tiempos y pasáselos a desarrollo. No vuelvas nada atrás: la pantalla anda igual, solo tarda más que lo pedido.
- `permission denied to create database`: el usuario `postgres` de Cloud SQL puede crear bases; si no, revisá que `ADMIN_DSN` sea el de B1.
- Si se cortó a mitad y quedó la base, borrala con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "DROP DATABASE IF EXISTS tmp_c104_medir WITH (FORCE)"`.

### H9. Dejar todo como estaba

1. **Ana vuelve a variable desde hoy.** Adm, en **Usuarios**, **Liquidación** de Ana: **Condición** `variable`, `0` y `0`, **Rige desde** hoy, **Agregar vigencia** → **Agregar**. En el historial, la de «fijo» de hoy pasa a «corregida»: hoy Ana es variable y no cobra ningún jornal, ni hoy ni en las pruebas de guías futuras. Su fila del mes queda en $0,00.
2. **El estudio.** Adm: en «Prueba C104», **Parámetros → Cerrar** y confirmá con **Cerrar**. Sus vigencias quedan en el historial: son hechos.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. No sigas sin copia |
| B1: hay transacciones abiertas hace más de 5 minutos | B2 las va a esperar. Averiguá qué son antes de seguir |
| B2: un índice con `\|f\|` o `\|t\|f\|` | Se cortó a mitad, o tiene otra definición. `DROP INDEX CONCURRENTLY` y repetí B2 (ver B2, «Si algo falla») |
| B2: tarda mucho más que la estimación | Espera una transacción vieja: la consulta 8 de B1 dice cuál |
| B3: `lock_not_available` | Alguien tuvo `invoke.evento`, `invoke.estudio`, `invoke.usuario` o `invoke.participante` tomada más de 5 s. No cambió nada: repetí B3 |
| B3: «el índice invoke.… quedó inválido», «… no es el esperado» o «falta el índice invoke.…» | La guarda de la `0049`. No cambió nada: volvé a B2 (ver B3, «Si algo falla») |
| B3: la migración falla por otra cosa | El mensaje dice por qué. La migración se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| Desde B3: las líneas de C90 a C99, C101, C102 y C103, C100 y C104 del verificador dan ✘ con `evento_tipo_check` | Es esperable: la `0049` reemplazó ese CHECK `NOT VALID`. Se arregla en F |
| C2: la ejecución del trabajo falla | `gcloud run jobs executions list --job=descargas --region=$REGION` y el log de la última. Si no llega a la base, mirá que conserve la red y el secreto `DATABASE_URL`. Sin el trabajo nuevo **no sigas con D** |
| D2: alguna ruta da `404` | Functions quedó en la versión anterior: repetí D1 |
| E2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí E1 |
| E2: el verificador dice que falta la imagen de `descargas` | C2 no quedó: repetilo |
| La consola no muestra **Liquidación**, o Administración no muestra la tarjeta, la columna o **Parámetros del sistema** | El usuario no tiene el rol (la investigación no la ve, a propósito; la configuración es solo de la administración), o el navegador tiene la versión vieja: recargá forzando |
| «la liquidación la ven solo la supervisión y la administración» o «solo la administración configura la liquidación» | El usuario no tiene el rol o está desactivado. La base lo vuelve a mirar en cada consulta |
| G2: «una vigencia nueva empieza hoy (DD/MM/AAAA) o después» | Ya había una vigencia con esa fecha o anterior. Ver G2, «Si algo falla» |
| G3: los avisos no dan `0\|0\|0` | Falta cargar algo: la pantalla **Liquidación** del mes de G1 lo nombra en sus avisos |
| Un estudio o un encuestador con un valor mal cargado desde el día 1 | No se borra: se corrige desde hoy con otra vigencia (G, «Antes de cargar»). Antes de cerrar ese mes, la diferencia se ve en el detalle y se ajusta a mano |
| La card no dice «cobrado en …» | La consulta falló (no se muestra a medias) o el puesto es un agente IA (no se liquida). Se vuelve a pedir al entrar a **Sala en vivo** y cada 5 minutos |
| F: `lock timeout` o una fila que viola el CHECK | Ver F, «Si algo falla» |
| H8: más de 5 s o `NO CUMPLE` | Anotá los tiempos y pasáselos a desarrollo. No vuelvas nada atrás |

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

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/liquidacion` da `404`. Lo registrado mientras estuvo desplegado (las vigencias, sus hechos, las descargas y, si hubo, los cierres) queda: es inmutable y la versión anterior no lo lee.
3. **El trabajo `descargas`. No hace falta volverlo**: el nuevo arma también todo lo de antes. Si igual lo volvés, en tu máquina: `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c104.txt)`. Con el trabajo viejo, una auditoría de estudio por la cola que tenga una carga de valor escribe `liquidacion_configurada` en lugar de la frase.
4. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c104.commit)`.

**La migración no se deshace, y lo cargado tampoco.** Lo que deja puede quedar con la versión anterior:

- El CHECK de `invoke.evento` es un superconjunto del de antes. Validado o no, no molesta: la versión anterior no escribe los tipos nuevos.
- Las seis tablas y las funciones nuevas no las usa nadie, y el disparador solo mira los cuatro tipos nuevos.
- **Las vigencias cargadas en G, sus `liquidacion_configurada` y, si se llegó a cerrar un mes, sus cierres no se borran**: son hechos (regla 2), protegidos contra `UPDATE`, `DELETE` y `TRUNCATE`. Si después se vuelve a desplegar C104, siguen valiendo y no hay que repetir la carga inicial.
- **Los dos índices quedan.** Ocupan poco y aceleran el informe de inactividad de C99. Si se borran y después se vuelve a desplegar C104, las horas de la liquidación tardan más de un minuto: hay que repetir B2 antes de D.
