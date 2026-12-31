# Desplegar C105 a C107: teléfonos principal y secundarios, un cuestionario en varios estudios y tipos de pausa — INVOKE 2

Dec 31, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md`. Son tres pedidos en una sola entrega, con tres migraciones que se aplican juntas. Los pasos se siguen en orden. Lo que trae:

**C105, teléfonos principal y secundarios**

- **R105.1. Principal y secundarios.** Cada teléfono de un caso es principal o secundario, con exactamente un principal por caso. Al cargar una guía, en el mapeo, la columna **Principal** elige cuál columna de teléfono es la principal (por defecto, la primera). Los casos ya cargados quedan con el de orden 1. La ficha del puesto y la de la sala rotulan «Principal» y «Secundario» (y «Secundario · agregado por Ana» si no vino en la guía).
- **R105.2. El parámetro del estudio.** «Llamar automáticamente a los teléfonos secundarios», en **Parámetros → Discado**, apagado por defecto. Rige en preview con disparo automático, power y predictivo. Si el principal no se puede discar (lista negra, número prohibido, tipo no habilitado), lo reemplaza el primer secundario discable, con el parámetro prendido o apagado.
- **R105.3. La cadena.** Con el parámetro prendido, si el principal da 3 Ocupado, 6 No contesta, 7 Fuera de servicio, 8 Desconectado, 9 Contestador verificado o 31 Contestador detectado, se llama enseguida al secundario siguiente, en la misma asignación. Cada llamada cuenta para el tope por caso. Si la cadena termina sin éxito, el caso se reprograma con la regla de la disposición del principal.
- **R105.4. «Llamar a otro número».** Cuando una llamada termina y el caso sigue en pantalla, en los cuatro modos. Si la llamada estaba en entrevista, la nueva la retoma donde quedó.
- **R105.5. «Agregar teléfono».** Con un caso asignado, el encuestador agrega un número sin discarlo. Queda secundario, con su nombre.
- **P1.** La auditoría de caso dice si cada llamada fue al principal o a un secundario. El detalle de llamadas (C32) y el indicador del tablero **no entran** (DI-264).

**C106, un cuestionario en varios estudios**

- **R106.1.** El cuestionario tiene nombre propio y sus versiones. Cada estudio apunta al que usa. La migración pasa cada cuestionario de hoy a uno propio, usado solo por su estudio, y compara antes y después: si algo cambia, no se aplica.
- **R106.2.** Desde el editor se agregan o se quitan estudios, y desde **Parámetros** del estudio se elige el cuestionario de una lista con buscador. Se puede cambiar en cualquier momento: lo empezado sigue con su cuestionario y las entrevistas nuevas usan el nuevo. Antes de confirmar, un aviso dice cuántas entrevistas quedan con el anterior y qué cuotas de entrevista quedan sin su variable.
- **R106.3.** Publicar rige en todos los estudios que lo usan a la vez, con un aviso que los nombra.
- **R106.4.** La exportación suma la columna `cuestionario`, y `version_cuestionario` pasa a ser la del caso. Con dos cuestionarios, trae las variables de los dos.

**C107, tipos de pausa**

- **R107.1.** **Administración → Tipos de pausa**: Almuerzo (no cuenta como horas trabajadas) y Capacitación (cuenta) de arranque, y los del sistema, Inactividad y No atendió, que se ven y no se editan.
- **R107.2.** **Pausa** y **Pausa al terminar** piden el tipo. Sin tipo no se pausa.
- **R107.3.** La card de la sala dice «Almuerzo · 18 min» y marca «Almuerzo · 42 min de 30».
- **R107.4.** Horas trabajadas = horas logueadas menos las pausas de tipos que no cuentan. Las suma el informe de inactividad y las usa la liquidación de C104 para el mínimo de horas del jornal. Un mes cerrado no cambia.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión: en una base vacía la `0052` arma sola su índice. Lo que se hace aparte, una sola vez, es la parte G de esta guía (validar el CHECK de `invoke.evento`).

La guía supone aplicado C104 (`docs/DESPLIEGUE - C104 liquidación de los encuestadores.md`), es decir, la base en la migración `0049` y su CHECK validado. C107 exige C104: cambia la función de cálculo de la liquidación.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base, antes de migrar | Un índice parcial nuevo sobre `invoke.evento`, `evento_pausa_idx`, armado con `CREATE INDEX CONCURRENTLY` en la parte B2: las horas trabajadas buscan solo las pausas con tipo (DI-273). Empieza vacío, porque ninguna pausa de antes tiene tipo, pero `CONCURRENTLY` lee la tabla entera una vez |
| Base | Tres migraciones, que se aplican juntas en B3:<ul><li>**`0050_telefonos_principal_y_secundarios.sql`** (C105). La columna `invoke.telefono.principal` con su relleno (el de orden 1 de cada caso; a igualdad de orden, el de menor id), el índice único `telefono_un_principal` y el disparador `telefono_principal`. Para rellenar saca `telefono_discable` y lo repone `NOT VALID`, con el texto de siempre: **queda `NOT VALID` a propósito** (DI-44). La columna `invoke.estudio.llamar_secundarios` (apagada). La selección del teléfono (`telefono_a_discar`, `telefonos_discables`), la cadena (`siguiente_eslabon`, `eslabon_abierto`, el disparador `evento_validar_telefono_eslabon`), la reprogramación con la regla del principal, «Llamar a otro número» (`otros_telefonos`, `entrevista_abierta`) y «Agregar teléfono» (`agregar_telefono_del_puesto`)</li><li>**`0051_un_cuestionario_en_varios_estudios.sql`** (C106). Las tablas `cuestionario_base` (el cuestionario, con nombre) y `estudio_cuestionario` (qué cuestionario usa cada estudio, solo se agrega), la vista `estudio_cuestionario_vigente`, la presencia por cuestionario, el disparador `evento_cuestionario` (cada entrevista anota su versión) y las funciones de los avisos y de publicar. Cada estudio con versiones pasa a un cuestionario con el mismo id y su código como nombre. **Al final compara**, estudio por estudio, la versión vigente, las versiones, las respuestas, las entrevistas y las completas con una foto tomada al empezar: si algo difiere, aborta y no cambia nada</li><li>**`0052_tipos_de_pausa.sql`** (C107). La guarda de `evento_pausa_idx` (como la de la `0049`). Las tablas `tipo_pausa` y `tipo_pausa_version`, protegidas contra `UPDATE`, `DELETE` y `TRUNCATE`, con los cuatro tipos de arranque. El disparador `evento_validar_pausa`: **desde acá, una pausa pedida por el encuestador sin tipo se rechaza**. Las horas trabajadas (`pausas_por_dia`, `trabajado_por_dia`, `informe_trabajado`, `informe_pausas`) y la liquidación con horas trabajadas. Al final, el CHECK `evento_tipo_check` con el tipo nuevo `tipo_pausa_configurado`: **queda `NOT VALID`** y se valida en la parte G</li></ul>Los GRANT nuevos (EXECUTE de las funciones nuevas a `invoke_app`; SELECT de las tablas nuevas a `invoke_app` e `invoke_lectura`; INSERT y UPDATE de `cuestionario_base`, y lectura y escritura de la presencia en el editor, a `invoke_app`) ya están en `db/accesos_esperados.txt`. Ninguno a PUBLIC, y la aplicación no puede escribir `estudio_cuestionario` ni los tipos de pausa: solo las funciones |
| Cloud Run | Se construyen las cuatro imágenes y se despliegan dos servicios y un trabajo:<ul><li>**`sala`, imagen nueva**: la ficha de la sala rotula Principal y Secundario y la card dice el tipo de la pausa (`invoke/servicios/muestra.py` y `supervision.py`). Además, la `0050` suma una columna a `invoke.estudio`, y la sala tiene un `SELECT *` preparado sobre esa tabla que falla con «cached plan must not change result type» hasta que arranca de nuevo (DI-264).</li><li>**`pacer`, la misma imagen, una revisión nueva**: su código no cambia (`invoke/dominio/pacer`, `latidos`, `sesiones`); la cadena del discado vive en la base, en `reservar_casos_pacer`, que la `0050` reemplaza con la misma firma. Pero tiene el mismo `SELECT *` (`services/pacer/main.py`). Una variable nueva le hace una revisión nueva, que arranca con conexiones nuevas, como en C100.</li><li>**El trabajo `descargas`, imagen nueva**: la auditoría por la cola traduce los hechos nuevos (`invoke/dominio/auditoria.py`: «(principal)», «(secundario)», el cambio de cuestionario, los tipos de pausa) y el informe de respuestas fuera del recorrido lee la versión de cada caso (`invoke/servicios/fuera_de_recorrido.py`).</li><li>**`ari` no**: no usa nada de lo que cambia y es lo único que corta llamadas al reiniciarse.</li></ul>**No se corta ninguna llamada**: reiniciar la `sala` o el `pacer` no corta llamadas (viven en Asterisk y las maneja `ari`). Igual, todo se hace con la sala vacía (ver «Cuándo») |
| Functions | Rutas nuevas:<ul><li>tipos de pausa, solo administración: `GET` y `POST /api/tipos-pausa`, `PUT /api/tipos-pausa/{id}`;</li><li>cuestionarios, administración e investigación: `GET` y `POST /api/cuestionarios-base`, `GET` y `PATCH /api/cuestionarios-base/{id}`, `PUT /api/cuestionarios-base/{id}/borrador`, `GET /api/cuestionarios-base/{id}/cuotas/variables`, `GET /api/cuestionarios/{id}/aviso-publicar`, `POST` y `DELETE /api/editor/cuestionarios-base/{id}/presencia`;</li><li>el estudio: `GET /api/estudios/{id}/cuestionario-base` (también supervisión), `GET /api/estudios/{id}/aviso-cuestionario` y `POST /api/estudios/{id}/usar-cuestionario` (solo administración);</li><li>el puesto: `GET /api/estacion/tipos-pausa`, `GET /api/estacion/cuestionarios/{id}` y `POST /api/estacion/casos/{id}/telefonos`.</li></ul>Cambian: `POST /api/estacion/llamar` (suma `otro_numero`), las rutas de pausa del puesto (exigen `tipo_pausa_id`), `POST /api/cuestionarios/{id}/publicar` (exige la huella del aviso), la carga de guía (la columna principal), los parámetros del estudio (`llamar_secundarios`), la exportación y el informe de inactividad |
| Hosting | El puesto (`estacion.js`, `acciones.js`, `estacion-reglas.js`, `telefonos-reglas.js`): los rótulos, **Agregar teléfono**, **Llamar a otro número** y el tipo de pausa. La consola de supervisión (`supervision.js`, `inactividad-reglas.js`): la ficha del caso con los rótulos, el tipo y la duración de la pausa en la card y las columnas por tipo y **Horas trabajadas** en **Inactividad**. Administración (`admin.js`, `escalera.js`, `guia-mapeo.js`, `elegir-cuestionario.js`, `tipos-pausa-reglas.js`): el parámetro, la columna **Principal** del mapeo, el cuestionario del estudio con **Cambiar…** y **Tipos de pausa**. El editor (`editor.js`, `editor_herramientas.js`, `cuestionarios-reglas.js`): por cuestionario, con «Usado en» y el aviso de publicar. En `equipos.css`, sus estilos |

No cambia nada del PBX, de `ari`, de los Dockerfile, de `requirements.txt`, de las variables de Functions, de los secretos ni de `web/js/config.js`.

**Cambia el comportamiento en todos los estudios, no solo en los que prendan la cadena.** Contáselo a la coordinación antes de desplegar:

- **El discador ya no rota entre los números de un caso.** Hasta hoy, en preview con disparo, power y predictivo, cada intento iba al número menos llamado del caso. Desde C105 va siempre al principal (o, si no se puede discar, al primer secundario discable). Con la cadena apagada, los secundarios se llaman solo a mano. B1 lista los estudios en campo con casos de más de un teléfono.
- **La cadena gasta intentos más rápido.** Un caso con tres números puede usar tres intentos en una asignación. Antes de prenderla en un estudio, revisá su **Tope de intentos por caso**.
- **Sin tipo no se pausa.** El puesto pide el tipo al tocar **Pausa** o **Pausa al terminar**.
- **La liquidación de C104 usa las horas trabajadas** para el mínimo del jornal: desde el despliegue, un Almuerzo se resta. Las pausas de antes no tienen tipo y no restan nada; los meses cerrados no cambian.
- **La exportación:** `version_cuestionario` dice la versión de cada caso, no la vigente. En un estudio con casos tomados con una versión anterior, esa columna cambia. La parte F3 lo compara.

## Cuándo y cuánto tarda

**No corta llamadas, pero va fuera de horario de campo y con la sala vacía, de la parte B a la F.** Nadie entra al puesto ni al editor desde B3 hasta que termina F. Hay cuatro razones:

- **La `0052` rechaza las pausas sin tipo.** Mientras el puesto y Functions sean los viejos, un encuestador que toca **Pausa** recibe un error. Por eso la migración se aplica **con cero sesiones abiertas** (B3 lo comprueba) y el puesto nuevo tiene que estar publicado antes de que entre alguien.
- **La `0051` frena los eventos mientras compara.** Toma `invoke.evento` en un modo que deja leer pero no escribir: mientras recorre las respuestas y las completas de cada estudio, los `INSERT` de eventos esperan. No fallan ni se pierden, pero esperan.
- **La `0050` toma `invoke.estudio` e `invoke.telefono` en modo exclusivo** mientras rellena la columna nueva: la sala, el pacer y Functions esperan para leer un estudio, y los `INSERT` de eventos esperan, como en la `0051`. La `0052` toma `invoke.evento` entera, pero por una fracción de segundo.
- **La `sala` y el `pacer` viejos fallan con la `0050`** («cached plan must not change result type») hasta que arrancan de nuevo, en la parte C, enseguida de B.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva, la copia de la base y la exportación de antes | No | 15 minutos |
| B | VM `pbx`: la foto de antes, el índice, migrar a `0052` con la sala vacía y comparar | No. Con la sala vacía | 20 minutos, más lo que tarde la `0051` |
| C | Cloud Run: la `sala` nueva y el `pacer` con conexiones nuevas | No | 15 minutos |
| D | El trabajo `descargas` | No | 10 minutos |
| E | Functions | No | 5 minutos |
| F | Hosting y la exportación de después | No | 15 minutos |
| G | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| H | Prueba de cada criterio en dos estudios de prueba | Usa llamadas de prueba a tres teléfonos del equipo | De 2 a 3 horas |

**Cuánto tarda cada migración.** Medido en una base descartable con PostgreSQL 16: 400.000 casos con 800.000 teléfonos, 2.666.660 respuestas y 2.400.000 eventos, repartidos en 10 estudios con tres versiones de cuestionario cada uno.

- **El índice de B2**: 0,3 s. Lee la tabla entera y queda vacío.
- **La `0050`**: 6,7 s. Es el relleno del principal: un `UPDATE` por caso con teléfonos, con `invoke.telefono` e `invoke.estudio` tomadas.
- **La `0051`**: 25 s con 10 estudios y 64 s con los mismos datos en 60 estudios. La foto y la comparación cuentan las respuestas y las completas de cada estudio: el tiempo crece con la cantidad de estudios y de respuestas, y B1 dice cuántos hay.
- **La `0052`**: 0,01 s, con el índice ya armado.
- **El `VALIDATE` de la parte G**: 0,45 s.

En Cloud SQL contá de 3 a 5 veces más, como en las guías anteriores. Las tres arrancan con `lock_timeout` de 5 s: si en 5 s no consiguen sus candados, **fallan limpio**, sin haber cambiado nada, y alcanza con repetir B3. Cada migración va en su propia transacción: si falla la `0051`, la `0050` ya quedó aplicada, y repetir B3 sigue desde la `0051`. **Sin B2, en una base de más de un millón de eventos, la `0052` no se aplica**: la guarda falla y lo dice.

**El orden es obligatorio: C104 aplicado → copia y exportación de antes (A) → foto (B1) → índice (B2) → sala vacía y migración (B3) → comparación (B4) → `sala` y `pacer` (C) → trabajo `descargas` (D) → Functions (E) → Hosting y exportación de después (F) → `VALIDATE` (G) → prueba (H).**

- **La foto y la exportación antes que la migración.** Son contra lo que se compara en B4 y en F3.
- **La base antes que el código.** La `sala` nueva lee la columna `principal`, Functions lee las tablas nuevas y el puesto nuevo manda el tipo de la pausa.
- **La `sala` y el `pacer` enseguida de la base.** Hasta que arrancan de nuevo, sus consultas sobre `invoke.estudio` fallan.
- **El trabajo `descargas` antes que Functions.** Desde E, cambiar el cuestionario de un estudio o prender la cadena deja hechos que la auditoría de estudio por la cola traduce con el trabajo nuevo.
- **Functions antes que Hosting.** El puesto nuevo y la administración nueva llaman a rutas que las Functions viejas no tienen (`404`).
- **El `VALIDATE` (G)**, fuera de horario y por `psql`, a mano y con el nombre de la restricción. **No uses un script genérico que valide todo lo que esté `NOT VALID`**: `telefono_discable` queda así **a propósito** (DI-44). Desde B3 hasta G, las líneas de C90 a C99, C101, C102 y C103, C100, C104 y esta guía en el verificador dan ✘, porque miran el mismo `evento_tipo_check`, que la `0052` reemplaza. Es esperable.

**Lo que cambia para la sala apenas está desplegado:**

- **Encuestadores.** Al entrar tienen que recargar el puesto (F lo explica). La ficha rotula los teléfonos; hay **Agregar teléfono** y, después de un corte, **Llamar a otro número**; **Pausa** y **Pausa al terminar** piden el tipo.
- **Discador.** En todos los estudios llama al principal (ver arriba). La cadena queda apagada en todos los estudios hasta que la administración la prenda.
- **Supervisión.** La card dice el tipo y los minutos de la pausa. **Inactividad** suma una columna por tipo y **Horas trabajadas**. La liquidación del mes abierto resta los Almuerzos desde el despliegue.
- **Administración.** **Tipos de pausa** en la barra lateral; el parámetro de la cadena en **Parámetros → Discado**; la columna **Principal** al cargar una guía; el cuestionario del estudio, con **Cambiar…**, en **Parámetros → Estudio y muestra**.
- **Investigación.** El editor se abre por cuestionario, con «Usado en» arriba. Cada cuestionario se llama como el código de su estudio: se puede renombrar con **✎ Renombrar**. Publicar muestra en qué estudios rige.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` (define `PROYECTO`, `REGION` y `ZONA`) y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo**, con la supervisión avisada de que **nadie entra al puesto ni al editor** desde B3 hasta el final de F.
- Para la parte H:
  - un usuario **administrador** (abajo, Adm), un **supervisor** (abajo, Sup), una **investigadora** (abajo, Inés) y **una encuestadora de prueba** (abajo, Ana, la misma de la prueba de C104), cada uno en su navegador. Ana tiene que ser una usuaria de prueba, no una encuestadora real: H le registra pausas y entrevistas;
  - **tres teléfonos de gente del equipo** (abajo, los teléfonos A, B y C), con quien los atienda durante la prueba.
  - Los estudios de prueba los armás en H1 y H10.

**C104 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- La línea de `DESPLIEGUE - C104 liquidación de los encuestadores.md` empieza con ✔.
- La de `DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md` empieza con ✘: es lo que falta.
- Si C104 tiene ✘, aplicá antes esa guía. Si lo único que le falta es `restricción evento_tipo_check de invoke.evento validada`, hacé primero su parte F, que tarda 5 minutos. Así la parte G de esta guía parte de un CHECK validado.

**Shell.** Si tu terminal es zsh (macOS), corré esto primero en cada terminal nueva, para que los comentarios `#` de los bloques no den error:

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
ls web/js/config.js db/migrations/0050_telefonos_principal_y_secundarios.sql db/migrations/0051_un_cuestionario_en_varios_estudios.sql db/migrations/0052_tipos_de_pausa.sql web/js/telefonos-reglas.js web/js/elegir-cuestionario.js web/js/tipos-pausa-reglas.js
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los siete archivos sin error y el segundo dice `0052_tipos_de_pausa.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de tocarla, una copia a mano con nombre. **Esta copia importa más que en otras guías**: la `0051` y la `0052` no tienen vuelta atrás sin ella (ver «Volver atrás»).

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C105 a C107"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C105 a C107` y su estado es `SUCCESSFUL`.

**Si algo falla:** si el estado queda en `RUNNING`, esperá un minuto y repetí el `list`. Si dice `FAILED`, no sigas: el mensaje de la consola de Cloud SQL (Backups) dice por qué.

### A3. La exportación de antes (C106)

R106.1 pide que las exportaciones no cambien. En F3 se baja otra vez la misma exportación y se compara con esta.

1. Elegí un estudio real con completas, preferentemente uno que haya publicado más de una versión del cuestionario: es donde se ve el cambio de `version_cuestionario`. Abajo se llama `CODIGO`.
2. En tu navegador, como administración o investigación: **Administración → Estudios →** `CODIGO` **→ Exportar**. Marcá **Incluir casos no completos**, dejá las otras dos casillas sin marcar y tocá **CSV**.
3. Guardá el archivo como `~/c105-antes.csv`:

```bash
ls -l ~/c105-antes.csv
head -c 300 ~/c105-antes.csv
```

**Comprobá:** el archivo existe, y la primera línea es el encabezado, con `version_cuestionario` y sin `cuestionario`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0052_tipos_de_pausa.sql && echo "la versión trae C105 a C107"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c105.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt services/ari
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C105 a C107`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, `ari`, los Dockerfile de Cloud Run ni las dependencias.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

Ahora, el estado de la base. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`:

```bash
gcloud auth login --no-launch-browser
TZ_SISTEMA=America/Montevideo     # INVOKE_TZ de functions/.env.invoke-equipos; si no está, esta
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
ADM_UID=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT uid FROM invoke.usuario WHERE activo AND 'administrador' = ANY (roles) ORDER BY uid LIMIT 1")
echo "$ADM_UID"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT reltuples::bigint FROM pg_class WHERE oid = 'invoke.evento'::regclass" -c \
  "SELECT (SELECT count(*) FROM invoke.estudio), (SELECT count(DISTINCT estudio_id) FROM invoke.cuestionario), (SELECT count(*) FROM invoke.respuesta), (SELECT count(*) FROM invoke.telefono)" -c \
  "SELECT count(*) FROM pg_class WHERE relnamespace = 'invoke'::regnamespace AND relname = 'evento_pausa_idx'" -c \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT pid, application_name, now() - xact_start, state, left(query, 60) FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '5 minutes'"
```

**Comprobá:** imprime el uid de un administrador y, línea por línea:

1. `0049_liquidacion_de_los_encuestadores.sql`: la base está donde la deja C104.
2. La cuenta de eventos que mira la guarda de la `0052`, por ejemplo `4812033`. Si pasa de un millón, sin B2 la migración no se aplica.
3. Cuántos estudios hay, cuántos tienen cuestionario, cuántas respuestas y cuántos teléfonos, por ejemplo `48|41|2210344|612004`. Con esto estimás lo que tarda la `0051` (ver «Cuánto tarda cada migración»): por ejemplo, unos 40 estudios con dos millones de respuestas, alrededor de un minuto en la base descartable y de 3 a 5 en Cloud SQL.
4. `0`: el índice todavía no existe. Si da `1`, alguien ya corrió B2: la comprobación de B2 dice si está bien.
5. Cuántos puestos están conectados. Para B3 tiene que ser `0`; ahora es solo para saber.
6. Ninguna línea: no hay transacciones abiertas hace más de 5 minutos. Si hay alguna, B2 la va a esperar. Si es de `invoke-*` (la aplicación), suele terminar sola en segundos. Si lleva mucho, averiguá qué es antes de seguir.

Los estudios en campo a los que les cambia el discado (deja de rotar entre sus números, ver «Qué cambia»), para contárselo a la coordinación:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, e.modo_discado, e.disparo_automatico, e.tope_intentos_caso, count(*) AS casos_con_mas_de_un_telefono FROM invoke.estudio e JOIN (SELECT caso_id, min(estudio_id) AS estudio_id FROM invoke.telefono GROUP BY caso_id HAVING count(*) > 1) t ON t.estudio_id = e.id WHERE e.estado IN ('activo', 'pausado') AND (e.modo_discado IN ('power', 'predictivo') OR (e.modo_discado = 'preview' AND e.disparo_automatico)) GROUP BY e.codigo, e.modo_discado, e.disparo_automatico, e.tope_intentos_caso ORDER BY e.codigo"
```

**Comprobá:** una tabla, quizás vacía. Cada fila es un estudio en campo, en un modo automático, con casos de más de un teléfono: desde C105 esos casos se llaman siempre al principal, salvo que la coordinación prenda la cadena (y revise el tope por caso, que la tabla muestra).

Ahora, **la foto**: un archivo con las consultas y su resultado, para compararlo en B4. Por estudio, la versión vigente del cuestionario (id y número), cuántas versiones tiene, cuántas respuestas, cuántas entrevistas, cuántas completas y cuántos teléfonos; el total de teléfonos y de casos con teléfono; los meses cerrados de la liquidación; y los totales del mes en curso. Las mismas consultas valen antes y después de migrar:

```bash
cat > ~/c105-foto.sql <<'EOF'
\pset footer off
SELECT 'estudio', e.codigo, e.estado, v.id, v.version,
       (SELECT count(*) FROM invoke.cuestionario q WHERE q.estudio_id = e.id),
       (SELECT count(*) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id WHERE c.estudio_id = e.id),
       (SELECT count(DISTINCT r.caso_id) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id WHERE c.estudio_id = e.id),
       (SELECT count(*) FROM invoke.clasificar_casos(e.id, 'parcial', clock_timestamp()) k WHERE k.simbolo = 'C'),
       (SELECT count(*) FROM invoke.telefono t WHERE t.estudio_id = e.id)
FROM invoke.estudio e LEFT JOIN invoke.cuestionario_vigente v ON v.estudio_id = e.id
ORDER BY e.codigo;
SELECT 'telefonos', count(*), count(DISTINCT caso_id) FROM invoke.telefono;
SELECT 'cierre', mes, total, encuestadores FROM invoke.liquidacion_cierre ORDER BY id;
SELECT 'mes en curso', invoke.liquidacion_resumen(:'adm', NULL, :'tz') -> 'totales';
EOF
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 \
  -v adm="$ADM_UID" -v tz="$TZ_SISTEMA" -f /h/c105-foto.sql > ~/c105-foto-antes.txt
wc -l ~/c105-foto-antes.txt
grep -c '^estudio|' ~/c105-foto-antes.txt
grep '^telefonos|' ~/c105-foto-antes.txt
```

**Comprobá:** termina sin error; el `wc` da una línea por estudio, más una de teléfonos, una por mes cerrado y la del mes en curso; el primer `grep` da la cantidad de estudios de la línea 3 de arriba; y el segundo, por ejemplo `telefonos|612004|402118`: los teléfonos y los casos con teléfono. Anotá la segunda cifra: B4 espera un principal por cada uno. Si tarda más de unos segundos, es por las completas de los estudios grandes: esperá.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c105.commit)`.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`, `ADM_UID` y `TZ_SISTEMA`: las partes B, C, D, G y H y «Volver atrás» la vuelven a usar, y abajo se llama «la terminal de la VM». Las partes C, D, E y F van en otra terminal, en tu máquina.

Si la sesión se cortó, en tu máquina `source ~/invoke-despliegue.env` y `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap`, y ya en la VM:

```bash
TZ_SISTEMA=America/Montevideo     # el mismo de B1
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
ADM_UID=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT uid FROM invoke.usuario WHERE activo AND 'administrador' = ANY (roles) ORDER BY uid LIMIT 1")
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(nombre) FROM invoke_meta.migracion"
```

**Comprobá:** `0049_liquidacion_de_los_encuestadores.sql` antes de B3, o `0052_tipos_de_pausa.sql` después. Si `gcloud` pide credenciales, `gcloud auth login --no-launch-browser`, como en B1. Los archivos `~/c105-foto.sql` y `~/c105-foto-antes.txt` siguen en la VM.

### B2. El índice, con CONCURRENTLY

**Dónde:** la terminal de la VM, **fuera de horario**. Hacelo siempre, aunque la base tenga menos de un millón de eventos: tarda poco y así la migración no lee la tabla entera con los eventos frenados.

El `CREATE INDEX` va **exactamente así**: la guarda de la `0052` compara la definición que queda en la base con la que espera, y si no coincide no migra. Va solo en su comando (`-c`), porque `CONCURRENTLY` no puede ir en una transacción, y sin tiempo límite.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -c "SET statement_timeout = 0" -c "SET lock_timeout = 0" -c "\timing on" \
  -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS evento_pausa_idx ON invoke.evento (ocurrido_en) WHERE tipo = 'estado_participante' AND datos ? 'tipo_pausa_version'"
```

Mientras arma, la sala sigue escribiendo eventos. No cortes la sesión: si se corta a mitad, el índice queda inválido (ver «Si algo falla»).

**Comprobá:** `CREATE INDEX` con su tiempo (menos de un segundo por cada dos millones de eventos de B1, más lo que tarde la transacción más vieja). Después, que quedó válido y con la definición que espera la `0052`:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -qAt -c "SET search_path = pg_catalog" -c \
  "SELECT c.relname, i.indisvalid, pg_get_indexdef(i.indexrelid) = 'CREATE INDEX evento_pausa_idx ON invoke.evento USING btree (ocurrido_en) WHERE ((tipo = ''estado_participante''::text) AND (datos ? ''tipo_pausa_version''::text))', pg_size_pretty(pg_relation_size(i.indexrelid)) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname = 'evento_pausa_idx'"
```

Una línea: `evento_pausa_idx|t|t|8192 bytes`. El primer `t` es «válido» y el segundo, «la definición es la esperada». Ocupa una página: está vacío hasta que alguien pause con tipo.

**Si algo falla:**

- **`|f|`** (inválido): el `CREATE INDEX` se cortó a mitad (la sesión se cayó, un error, un `Ctrl+C`). `IF NOT EXISTS` no lo arregla, porque el índice existe. Borralo sin frenar la sala y repetí B2:

  ```bash
  sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c "DROP INDEX CONCURRENTLY IF EXISTS invoke.evento_pausa_idx"
  ```

  **Comprobá:** `DROP INDEX`. Repetí B2 desde el principio.
- **`|t|f|`** (otra definición): alguien creó un índice con ese nombre de otra forma. Lo mismo: borralo con el comando de arriba y repetí B2.
- **Ninguna línea**: el `CREATE INDEX` falló, y el error está arriba. Corregí y repetí B2.
- **Tarda mucho sin decir nada**: está esperando una transacción vieja. En otra terminal de la VM, la consulta 6 de B1 dice cuál.

**Volver atrás:** si no vas a seguir con B3, el índice puede quedar (está vacío y no molesta) o borrarse con el `DROP INDEX CONCURRENTLY` de arriba.

### B3. La sala vacía y la migración

**Dónde:** la terminal de la VM, en la misma sesión, enseguida de B2.

Primero, que no haya nadie en el puesto. Con la supervisión: que los encuestadores toquen **Salir**, o cerrales la sesión desde la consola (**Sala en vivo**, el puesto, **Cerrar sesión**).

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT count(*) FROM invoke.llamada WHERE finalizada_en IS NULL AND NOT descartada AND originada_en > now() - interval '2 hours'"
```

**Comprobá:** `0` y `0`: ningún puesto conectado y ninguna llamada en curso. Si la primera no da `0`, no sigas: alguien sigue en el puesto, y con la `0052` aplicada y el puesto viejo no podría pausar. Una sesión abandonada se cierra sola a los 90 segundos sin latido.

Ahora, la migración. Aplica la `0050`, la `0051` y la `0052`, cada una en su transacción:

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye, en orden, `aplicada 0050_telefonos_principal_y_secundarios.sql`, `aplicada 0051_un_cuestionario_en_varios_estudios.sql` y `aplicada 0052_tipos_de_pausa.sql`, y termina con `accesos verificados`. La `0051` es la que tarda (ver «Cuánto tarda cada migración»).

Y lo que dejó cada una:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT conname, convalidated FROM pg_constraint WHERE connamespace = 'invoke'::regnamespace AND conname IN ('evento_tipo_check', 'telefono_discable') ORDER BY conname" -c \
  "SELECT pg_get_constraintdef(oid) LIKE '%''tipo_pausa_configurado''%' AND pg_get_constraintdef(oid) LIKE '%''liquidacion_descargada''%' FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'" -c \
  "SELECT count(DISTINCT t.caso_id), count(*) FILTER (WHERE t.principal), count(*) FILTER (WHERE t.principal AND EXISTS (SELECT 1 FROM invoke.telefono o WHERE o.caso_id = t.caso_id AND (o.orden, o.id) < (t.orden, t.id))) FROM invoke.telefono t" -c \
  "SELECT count(*) FILTER (WHERE llamar_secundarios) FROM invoke.estudio" -c \
  "SELECT (SELECT count(*) FROM invoke.cuestionario_base), (SELECT count(DISTINCT estudio_id) FROM invoke.cuestionario), (SELECT count(*) FROM invoke.estudio_cuestionario), (SELECT count(*) FROM invoke.cuestionario WHERE base_id IS DISTINCT FROM estudio_id), (SELECT count(*) FROM invoke.estudio_cuestionario_vigente WHERE base_id IS DISTINCT FROM estudio_id)" -c \
  "SELECT string_agg(nombre || '|' || cuenta_trabajadas || '|' || orden || '|' || COALESCE(codigo_sistema, '-'), ' ' ORDER BY orden) FROM invoke.tipos_pausa_vigentes()" -c \
  "SELECT string_agg(tgname, ' ' ORDER BY tgname) FROM pg_trigger WHERE tgname IN ('evento_validar_telefono_eslabon', 'evento_cuestionario', 'evento_validar_pausa', 'telefono_principal')" -c \
  "SELECT string_agg(c.relname || '=' || i.indisvalid::text, ' ' ORDER BY c.relname) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relnamespace = 'invoke'::regnamespace AND c.relname IN ('evento_pausa_idx', 'telefono_un_principal')" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.telefono', 'UPDATE'), has_table_privilege('invoke_app', 'invoke.estudio_cuestionario', 'INSERT'), has_table_privilege('invoke_app', 'invoke.tipo_pausa_version', 'INSERT'), has_table_privilege('invoke_lectura', 'invoke.tipo_pausa', 'SELECT')" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo = 'tipo_pausa_configurado'"
```

**Comprobá**, consulta por consulta:

1. `0052_tipos_de_pausa.sql`.
2. `evento_tipo_check|f` y `telefono_discable|f`: el CHECK nuevo todavía no está validado (se valida en G) y el de DI-44 sigue `NOT VALID`, como antes.
3. `t`: el CHECK tiene el tipo nuevo y conserva el último de C104.
4. Tres números, `N|N|0`, con `N` la segunda cifra de la línea `telefonos|` de la foto de B1: cada caso con teléfonos tiene exactamente un principal, y ninguno tiene un teléfono de menor orden que su principal (R105.1).
5. `0`: la cadena quedó apagada en todos los estudios (R105.2).
6. Cinco números, `M|M|M|0|0`: un cuestionario por cada estudio que tenía versiones, una fila de «qué cuestionario usa» por cada uno, y cada versión y cada estudio apuntan al cuestionario con el id de su estudio (R106.1).
7. `Almuerzo|false|10|- Capacitación|true|20|- Inactividad|true|900|inactividad No atendió|true|910|no_atendio`: los cuatro tipos de arranque (R107.1).
8. `evento_cuestionario evento_validar_pausa evento_validar_telefono_eslabon telefono_principal`.
9. `evento_pausa_idx=true telefono_un_principal=true`.
10. `f|f|f|t`: la aplicación no puede cambiar un teléfono, ni escribir qué cuestionario usa un estudio o un tipo de pausa sin pasar por las funciones; la lectura ve los tipos.
11. `0`: nadie configuró todavía un tipo de pausa.

**Si algo falla:**

- **`lock_not_available`** («la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr»): alguien tenía tomada `invoke.evento`, `invoke.telefono`, `invoke.estudio`, `invoke.usuario` o una tabla del cuestionario más de 5 s. La migración que falló no cambió nada; las anteriores quedaron. Repetí B3: sigue desde la que falló. Si falla tres veces seguidas, mirá quién las tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
- **«C106: estos estudios cambiaron de cuestionario o de conteos al migrar: …»** (la comparación de la `0051`). La `0051` se deshizo entera y la `0050` quedó. El mensaje dice qué estudio y qué cambió («123 (vigente 456 v3 → 789 v4)»). No pasa con los datos de la aplicación (`test_r106_1_la_comparacion_aborta_la_migracion_si_algo_difiere` lo fuerza a propósito). No repitas: pasáselo a desarrollo con el mensaje.
- **La guarda de la `0052`** (`ObjectNotInPrerequisiteState`). No cambió nada de la `0052`; la `0050` y la `0051` quedaron:
  - «el índice invoke.evento_pausa_idx quedó inválido: …» o «… no es el esperado: …»: borralo con el comando de «Si algo falla» de B2, repetí B2 y B3.
  - «falta el índice invoke.evento_pausa_idx: con más de un millón de eventos se arma antes con CREATE INDEX CONCURRENTLY (paso B2 de la guía)»: B2 no se hizo, o se hizo en otra base. Hacé B2 y repetí B3.
- Si falla por otra cosa, el mensaje dice por qué y la migración que falló se deshizo entera. No sigas: pasáselo a desarrollo. Ver «Si algo falla», al final, por lo que significa quedar a mitad (por ejemplo, en la `0050`).
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.

**Volver atrás:** las migraciones no se deshacen. Ver «Volver atrás», al final.

### B4. Comparar con la foto

**Dónde:** la terminal de la VM, enseguida de B3.

```bash
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 \
  -v adm="$ADM_UID" -v tz="$TZ_SISTEMA" -f /h/c105-foto.sql > ~/c105-foto-despues.txt
diff ~/c105-foto-antes.txt ~/c105-foto-despues.txt && echo "la foto es la misma"
```

**Comprobá:** imprime `la foto es la misma`. Es lo que pide R106.1 («cada estudio sigue con el mismo cuestionario y la misma versión vigente, y sus entrevistas no cambian»), con la misma cuenta de teléfonos (R105.1), los meses cerrados intactos y el mes en curso igual (R107.4: aplicar C107 no cambia nada, porque ninguna pausa de antes tiene tipo).

**Si algo falla:** si `diff` muestra diferencias, no sigas y pasáselas a desarrollo. La comparación de la `0051` ya miró lo mismo dentro de la migración: una diferencia acá es de otra cosa (por ejemplo, alguien que entró al puesto entre B1 y B3, o un estudio grande cuyas completas cambiaron porque venció una agenda). Mirá qué línea es: si es la del mes en curso o las completas de un solo estudio y alguien trabajó en el medio, es esperable.

---

## Parte C — Cloud Run: `sala` y `pacer`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1, **enseguida de B**.

### C1. Las imágenes

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usan dos: `sala` acá y `descargas` en la parte D.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
for s in sala descargas; do
  gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/$s --include-tags --format='value(tags)' | grep -c $ETIQUETA
done
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y el `for` da dos veces `1`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1. Mientras tanto, la `sala` y el `pacer` viejos siguen fallando con la base nueva: con la sala vacía no afecta a nadie.

### C2. La `sala` nueva y el `pacer` con conexiones nuevas

`gcloud run services update` conserva cuenta, red, secretos y variables. La `sala` cambia de imagen. El `pacer` **conserva la suya**: una variable nueva le hace una revisión nueva, que arranca con conexiones nuevas. La revisión actual de cada uno queda anotada para «Volver atrás». `ari` no se toca: **no se corta ninguna llamada**.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
for s in sala pacer; do
  gcloud run services describe $s --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/$s-antes-c105.txt
done
gcloud run services describe pacer --region=$REGION --format='value(spec.template.spec.containers[0].image)' | tee ~/pacer-imagen-c105.txt
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
gcloud run services update pacer --region=$REGION --update-env-vars=INVOKE_RENOVADO=c105
gcloud run services describe pacer --region=$REGION --format='value(spec.template.spec.containers[0].image)' | diff ~/pacer-imagen-c105.txt - && echo "el pacer conserva su imagen"
```

**Comprobá:**

- El `for` muestra dos revisiones, una por servicio: son las de «Volver atrás».
- Los dos `update` terminan sirviendo el 100 % del tráfico.
- La última línea dice `el pacer conserva su imagen`.

Dos minutos después, los logs:

```bash
source ~/invoke-despliegue.env
for s in pacer sala; do
  echo "$s: $(gcloud run services logs read $s --region=$REGION --limit=200 | grep -c 'cached plan must not change result type')"
done
gcloud run services logs read pacer --region=$REGION --limit=30
gcloud run services logs read sala --region=$REGION --limit=30
```

**Comprobá:**

- `pacer: N` y `sala: N` con números que **no crecen** si repetís el `for` a los cinco minutos: los que aparezcan son de las revisiones viejas, entre B3 y C2. Si crecen, ver «Si algo falla».
- Los logs de `pacer` y `sala` más recientes no muestran errores.

Y en la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT servicio, revision, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio IN ('pacer', 'sala') ORDER BY servicio, visto_en DESC" -c \
  "SELECT invoke.salud_sistema()"
```

**Comprobá:** al menos una línea de cada servicio con su revisión nueva y `hace_s` menor que 60. La salud da `t`.

**Si algo falla:** ver «Si algo falla». Para volver a la revisión anterior de un servicio, «Volver atrás», punto 5.

---

## Parte D — El trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. La imagen es la de C1.

`gcloud run jobs update` cambia la imagen y conserva la cuenta, la red, los secretos y las variables. La imagen actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c105.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c105.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT revision, datos, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1"
```

Una línea con la revisión nueva, `"fase": "termino"`, `"resultado": "ok"` y `hace_s` de unos pocos minutos como mucho.

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`). Sin el trabajo nuevo **no sigas con E**.

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c105.txt)`. Antes, leé «Volver atrás», al final, punto 4.

---

## Parte E — Functions

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### E1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh functions
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### E2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in tipos-pausa cuestionarios-base cuestionarios-base/1 cuestionarios-base/1/cuotas/variables cuestionarios/1/aviso-publicar estudios/1/cuestionario-base estudios/1/aviso-cuestionario estacion/tipos-pausa estacion/cuestionarios/1; do
  curl -s -o /dev/null -w "GET $ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
for par in POST:tipos-pausa PUT:tipos-pausa/1 POST:cuestionarios-base PATCH:cuestionarios-base/1 PUT:cuestionarios-base/1/borrador POST:estudios/1/usar-cuestionario POST:editor/cuestionarios-base/1/presencia DELETE:editor/cuestionarios-base/1/presencia POST:estacion/casos/1/telefonos; do
  curl -s -o /dev/null -X ${par%%:*} -w "${par%%:*} ${par#*:} %{http_code}\n" https://$PROYECTO.web.app/api/${par#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Dieciocho líneas, de `GET tipos-pausa 401` a `POST estacion/casos/1/telefonos 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.

**Si algo falla:** si alguna ruta da `404`, repetí E1. No sigas con F hasta que dé `401`.

---

## Parte F — Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1, enseguida de E.

### F1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
```

Contestá `s` solo si dice `Desplegando a: invoke-equipos`.

### F2. Comprobá

```bash
source ~/invoke-despliegue.env
for js in telefonos-reglas.js:rotuloTelefono telefonos-reglas.js:puedeLlamarOtro telefonos-reglas.js:textoSigueCadena estacion.js:agregar-telefono estacion.js:llamar-otro estacion.js:tipo_pausa_id estacion.js:/api/estacion/cuestionarios/ acciones.js:estadoAlSoltarse estacion-reglas.js:SIN_TIPO_DE_PAUSA admin.js:p-llamar_secundarios admin.js:cambiar-cuestionario admin.js:tiposPausa escalera.js:ayudaSecundarios guia-mapeo.js:elegirPrincipal elegir-cuestionario.js:cambiarCuestionario tipos-pausa-reglas.js:cuerpoTipo supervision.js:caso-telefonos supervision.js:pausaDePuesto inactividad-reglas.js:textoPausa editor.js:usado-en cuestionarios-reglas.js:textoAvisoPublicar; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c -- ${js#*:})"
done
echo "equipos.css $(curl -s https://$PROYECTO.web.app/css/equipos.css | grep -c 'pausa-excedida')"
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Veintidós líneas, todas con un número mayor que `0`: el puesto (rótulos, **Agregar teléfono**, **Llamar a otro número**, el tipo de pausa), la administración (el parámetro, el cuestionario del estudio, **Tipos de pausa**, la columna **Principal**), la consola (la ficha, la card, **Inactividad**) y el editor (`Usado en`, el aviso de publicar) están publicados.
- La línea de `DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md` empieza con ✘, con `(+ a mano: la revisión nueva del pacer con INVOKE_RENOVADO=c105 (parte C2 de la guía))` al lado (el verificador no distingue esa revisión, y ya la hiciste en C2), y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada — sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario`. Es la parte G. Las de C90 a C99, C101, C102 y C103, C100 y C104 dicen lo mismo. Si dice algo más, mirá qué: `imagen de sala con 788d3e9` o `imagen de descargas con 788d3e9` es C2 o D, una ruta es E y una marca de `web/js` es F.

**Que recarguen.** A todos: que recarguen el puesto, la consola, Administración y el editor (Ctrl+Shift+R, o Cmd+Shift+R en macOS). **En el puesto es obligatorio**: un puesto con la versión vieja guardada en el navegador no manda el tipo de la pausa, y la base la rechaza («elegí el tipo de pausa: sin tipo no se pausa»). Contales:

- A los encuestadores: «Pausa» pide el tipo; la ficha dice cuál es el teléfono principal; hay **Agregar teléfono** y, después de un corte, **Llamar a otro número**. Ver «Pausas», «Los teléfonos del caso» y «Llamar a otro número» en el capítulo del encuestador de `docs/manual.md`.
- A la supervisión: la card con el tipo de pausa e **Inactividad** con **Horas trabajadas**.
- A la coordinación y la administración: el discador ya no rota entre los números de un caso; la cadena se prende por estudio y gasta intentos más rápido; los tipos de pausa están en **Administración → Tipos de pausa**.
- A la investigación: el editor se abre por cuestionario y publicar rige en todos los estudios que lo usan.

**Si algo falla:** si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o repetí F1.

### F3. La exportación de después (C106)

**Dónde:** tu navegador y tu máquina.

1. Bajá la misma exportación de A3, con las mismas opciones (**Incluir casos no completos**, las otras dos sin marcar, **CSV**), y guardala como `~/c105-despues.csv`.
2. Comparala:

```bash
python3 - ~/c105-antes.csv ~/c105-despues.csv <<'EOF'
import csv, sys
def leer(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)
ca, a = leer(sys.argv[1])
cd, d = leer(sys.argv[2])
print("columna cuestionario antes de version_cuestionario:", cd.index("cuestionario") + 1 == cd.index("version_cuestionario"))
print("las demás columnas, iguales:", ca == [c for c in cd if c != "cuestionario"])
print("filas antes y después:", len(a), len(d))
print("filas con otra version_cuestionario:", sum(1 for x, y in zip(a, d) if x["version_cuestionario"] != y["version_cuestionario"]))
print("filas con otra diferencia:", sum(1 for x, y in zip(a, d) if any(x[c] != y[c] for c in ca if c != "version_cuestionario")))
print("nombres en la columna cuestionario:", sorted({y["cuestionario"] for y in d}))
EOF
```

**Comprobá:**

- `columna cuestionario antes de version_cuestionario: True` y `las demás columnas, iguales: True`: la exportación es la de siempre más la columna `cuestionario` (R106.4).
- Las dos cantidades de filas son iguales y `filas con otra diferencia: 0`.
- `filas con otra version_cuestionario:` da `0` si todo el estudio se tomó con la versión vigente. Si da más, son los casos tomados con una versión anterior: antes decían la vigente y ahora dicen la suya (DI-268). Es el cambio pedido, no un error.
- Los nombres de la columna `cuestionario`: uno solo, el código del estudio (el nombre que le puso la migración).

**Si algo falla:** si alguna línea no da lo esperado, no vuelvas nada atrás: guardá los dos archivos y pasáselos a desarrollo. Una diferencia en `duracion_neta_s`, `notas` o la disposición de un caso suele ser alguien que trabajó en el estudio entre A3 y F3.

---

## Parte G — Validar el CHECK de `invoke.evento`

**Dónde:** la terminal de la VM, **fuera de horario**. Va a mano, por `psql` y con el nombre de la restricción. No lo hagas con un script que valide todo lo que esté `NOT VALID`: `telefono_discable` queda así a propósito (DI-44), y la `0050` lo repuso así.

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
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo: en la base descartable, 0,45 s con 2.400.000 eventos; en Cloud SQL, algo más (B1 dice cuántos eventos hay).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de C90 a C99, de C101, de C102 y C103, de C100 y de C104 empiezan con ✔, y la de `DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md` también, con su `+ a mano` del `pacer`.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`, un `CREATE INDEX CONCURRENTLY` que sigue corriendo). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_0052_el_check_queda_not_valid_y_validarlo_pasa`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte H — Prueba de cada criterio

**Dónde:** los navegadores de «Qué necesitás» y la terminal de la VM. Las llamadas van a los teléfonos A, B y C: hacelas fuera de horario o con la sala sin llamadas reales. Los dos estudios de prueba se marcan como «prueba o capacitación», así no aparecen en los reportes de campo. El tiempo de Ana sí entra en **Inactividad** y en su liquidación (H9 lo mira); por eso Ana es una usuaria de prueba. **No se cierra ningún mes de la liquidación.**

Los ejemplos son los del pedido. Los que piden muchos casos o días («50 entrevistas», «Ana logueada 5 h») los cubren las pruebas automáticas que se nombran en cada paso; acá se prueba la misma regla en chico.

### H1. El estudio de prueba de C105

1. En tu máquina, el cuestionario (seis pantallas, para llegar a la pantalla 5; la pregunta `P_APP` la usa H10) y cuatro guías de un caso cada una. Cambiá los tres números por los de los teléfonos A, B y C:

   ```bash
   TELEFONO_A=099123401     # el teléfono A, como lo escribirías
   TELEFONO_B=098765402     # el teléfono B
   TELEFONO_C=097111403     # el teléfono C
   cat > ~/c105-prueba.json <<'EOF'
   {"formato": 1, "id": "C105_PRUEBA", "nombre": "Prueba C105", "bloques": [{"id": "B", "pantallas": [
   {"id": "S1", "preguntas": [{"id": "P_SEXO", "tipo": "simple", "texto": "Pantalla 1. Sexo", "opciones": [{"codigo": "1", "texto": "Mujer"}, {"codigo": "2", "texto": "Hombre"}]}]},
   {"id": "S2", "preguntas": [{"id": "P_APP", "tipo": "simple", "texto": "Pantalla 2. ¿Usa la app?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
   {"id": "S3", "preguntas": [{"id": "P3", "tipo": "simple", "texto": "Pantalla 3", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
   {"id": "S4", "preguntas": [{"id": "P4", "tipo": "simple", "texto": "Pantalla 4", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
   {"id": "S5", "preguntas": [{"id": "P5", "tipo": "simple", "texto": "Pantalla 5", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
   {"id": "S6", "preguntas": [{"id": "P6", "tipo": "simple", "texto": "Pantalla 6", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}
   ]}]}
   EOF
   python3 -m json.tool ~/c105-prueba.json > /dev/null && echo "JSON bien formado"
   printf 'identificador;telefono;telefono2;telefono3\r\nC1;%s;%s;%s\r\n' "$TELEFONO_B" "$TELEFONO_A" "$TELEFONO_C" > ~/c105-guia-1.csv
   printf 'identificador;telefono;telefono2;telefono3\r\nC2;%s;%s;%s\r\n' "$TELEFONO_B" "$TELEFONO_A" "$TELEFONO_C" > ~/c105-guia-2.csv
   printf 'identificador;telefono;telefono2\r\nC3;%s;%s\r\n' "$TELEFONO_B" "$TELEFONO_A" > ~/c105-guia-3.csv
   cat ~/c105-guia-1.csv ~/c105-guia-3.csv
   ```

   **Comprobá:** imprime `JSON bien formado` y las guías: en `telefono2`, la columna que va a ser principal, está siempre el teléfono A. La cuarta guía la arma H6.
2. Adm, en **Administración → Estudios → Nuevo estudio**: código `PRUEBA-C105`, nombre «Prueba C105», marcado «prueba o capacitación», **Modo de discado** `Power`.
3. Adm, en **Parámetros**:
   - **Tope de intentos por caso** `5`, **Tope por franja** vacío.
   - En **Reintentos por disposición**: **6 No contesta** con **Espera (min)** `2` y **Tope** vacío; **3 Ocupado** igual. Así el discador vuelve a llamar a los dos minutos, sin esperar horas, y ningún tope por disposición corta antes que el del caso.
   - En **Franjas horarias**, desmarcá **Control de franjas** (C100): el próximo intento es la hora de la disposición más la espera, caiga donde caiga.
   - En **Discado**, la casilla **Llamar automáticamente a los teléfonos secundarios** está **sin marcar**, con la ayuda «Si el principal da ocupado, no contesta, fuera de servicio, desconectado o contestador, el discador sigue con los secundarios en la misma asignación. Cada llamada cuenta como intento: revisá el tope por caso.». Elegí un momento `Preview` en la escalera: la ayuda pasa a «En este modo no aplica: el encuestador elige a qué número llamar. El valor se guarda igual.». Volvé a `Power`.
   - **Impedir teléfonos repetidos en este estudio** sin marcar: las guías repiten los teléfonos.
   - En **Encuestadores asignados**, tildá a Ana y **Guardar asignación**. **Guardar**.
4. Inés, en el editor: arriba, en el buscador, elegí «PRUEBA-C105». **Importar JSON** con `~/c105-prueba.json`, **Guardar** y **Publicar**. Arriba dice «Cuestionario «PRUEBA-C105»» y «Usado en: PRUEBA-C105»: el primer guardado le creó un cuestionario con el código del estudio. Tocá **✎ Renombrar**, escribí «Prueba C105 A» y confirmá: arriba dice «Cuestionario «Prueba C105 A»» (R106.1: el cuestionario tiene nombre propio).
5. Adm: **Parámetros → Activar**.

### H2. R105.1: la guía elige el principal

1. Adm, en **Muestra**, tarjeta **Cargar guía**: `~/c105-guia-1.csv`, con el nombre «Prueba C105 1». **Siguiente: mapear columnas**. Las tres columnas de teléfono van a **Teléfono**, y la columna **Principal** tiene marcada la primera, `telefono` (R105.1: «por defecto viene marcada la primera»). Marcá `telefono2`: queda una sola marcada.
2. **Siguiente: revisar**: dice «Teléfono principal: «telefono2»; las demás columnas de teléfono son secundarias.». Confirmá la carga.
3. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT c.identificador, t.orden, t.principal, t.numero FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.telefono t ON t.caso_id = c.id WHERE s.codigo = 'PRUEBA-C105' ORDER BY c.identificador, t.principal DESC, t.orden"
   ```

   **Comprobá:** tres líneas de `C1`: primero el teléfono A con `t` (principal) y después B y C con `f`, en ese orden. Es el criterio del pedido: «eligiendo `telefono2` como principal, carga casos con `telefono2` principal y `telefono` secundario».
4. Sup, en la consola, abrí la ficha de `C1` (desde **Auditoría → Auditoría de caso**, buscando `C1` en «Prueba C105», o desde **Agendas y asignación**): los teléfonos dicen «Principal» el A, arriba, y «Secundario» el B y el C.

### H3. R105.3 con el parámetro apagado, y el tope de 5 con 4 intentos

El pedido: «con el parámetro apagado, un caso con secundarios hace una sola llamada al principal por asignación» y «tope por caso 5, el caso lleva 4 intentos y tiene principal y dos secundarios. El principal no contesta: el caso llega a 5 y se cierra por tope sin llamar a los secundarios».

1. Ana entra al puesto, elige «Prueba C105» y queda **Disponible**. El discador llama al teléfono A. **Quien tiene el teléfono A no atiende**: la deja sonar hasta que se corta sola (unos 25 segundos). El sistema la clasifica **6 No contesta** y el caso vuelve a los dos minutos. Ana no ve nada: en power, una llamada que no se atiende no llega al puesto.
2. Esperá a que el teléfono A haya sonado **cuatro veces**, a los dos minutos una de otra. **B y C no suenan nunca.** Enseguida después del cuarto, antes de que pasen dos minutos:
   - Ana toca **Pausa**: el puesto pide el tipo («Tipo de pausa», con un botón por tipo: Almuerzo y Capacitación). Elegí **Capacitación**. Arriba dice «Estás en pausa · Capacitación». Sin elegir no pasa nada: «Elegí el tipo de pausa: sin tipo no se pausa.» (R107.2).
   - Adm, en **Parámetros → Discado**, marcá **Llamar automáticamente a los teléfonos secundarios** y **Guardar**.
3. Ana toca **Quedar disponible**. El discador llama al A por quinta vez; **no atiende**. B y C no suenan.
4. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ce.intentos, ce.estado, ce.motivo_cierre FROM invoke.caso_estado ce JOIN invoke.caso c ON c.id = ce.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C1'" -c \
     "SELECT e.datos ->> 'numero_normalizado', e.datos ->> 'rol_telefono', count(*) FROM invoke.evento e JOIN invoke.caso c ON c.id = e.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C1' AND e.tipo = 'llamada_originada' GROUP BY 1, 2" -c \
     "SELECT e.autor, e.datos -> 'cambios' -> 'llamar_secundarios' FROM invoke.evento e JOIN invoke.estudio s ON s.id = e.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND e.tipo = 'estudio_modificado' AND e.datos -> 'cambios' ? 'llamar_secundarios'"
   ```

   **Comprobá:**

   - `5|cerrado|tope_intentos`: el caso llegó a 5 y se cerró por tope.
   - Una sola línea: el número del teléfono A, `principal`, `5`. Ninguna llamada a B ni a C: con el parámetro apagado, una llamada al principal por asignación; prendido, el tope cortó la cadena antes del primer secundario.
   - Una línea, el uid de Adm y `true` (el valor nuevo): prender el parámetro queda en `estudio_modificado`, con quién (R105.2).

Lo mismo, con los números exactos del pedido, lo prueba `test_r105_3_tope_5_con_4_intentos_cierra_por_tope_sin_secundarios`, en power y en preview con disparo.

### H4. R105.3: la cadena, «6 No contesta», «3 Ocupado» y el segundo contesta

El pedido: «principal 6 No contesta, secundario 1 3 Ocupado, secundario 2 contesta. Hay tres llamadas, el caso suma tres intentos y la entrevista sigue en la tercera».

1. Ana, en el puesto, toca **Pausa** y elige **Almuerzo** (así el discador no llama mientras cargás la guía).
2. Adm, en **Muestra**: cargá `~/c105-guia-2.csv`, «Prueba C105 2», con `telefono2` como **Principal**, igual que en H2.
3. Ana toca **Quedar disponible**. El discador llama al A: **no atiende**. Enseguida, sin soltar el caso, llama al B: **quien tiene el teléfono B la rechaza** con el botón de cortar, sin atender. Según la compañía queda **3 Ocupado**, **6 No contesta** o, si salta el buzón, **31 Contestador detectado**: las tres siguen la cadena. Enseguida llama al C: **quien tiene el C atiende y dice «Hola»**. La llamada le llega a Ana ya conectada, con la ficha de `C2`.
4. Ana: **Calificar encuesta → Acepta**, contesta las seis pantallas y **Terminar como… → Completa**. (En power, el detector de contestador deja la línea como Contesta cuando oye a una persona; si no estuvo seguro, **Calificar encuesta** dice «Primero calificá la llamada»: **Calificar llamada → 4 Contesta** y seguí. Vale igual en H5, H6 y H8.)
5. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT o.datos ->> 'rol_telefono', o.datos ->> 'numero_normalizado', o.datos -> 'eslabon' ->> 'n', d.datos ->> 'codigo', d.datos -> 'eslabon' ->> 'sigue' FROM invoke.evento o JOIN invoke.caso c ON c.id = o.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id LEFT JOIN invoke.evento d ON d.llamada_id = o.llamada_id AND d.tipo = 'disposicion_telefono' WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C2' AND o.tipo = 'llamada_originada' ORDER BY o.id" -c \
     "SELECT ce.intentos, ce.estado FROM invoke.caso_estado ce JOIN invoke.caso c ON c.id = ce.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C2'"
   ```

   **Comprobá:**

   - Tres líneas, en orden: `principal|NUMERO_A|1|6|true`, `secundario|NUMERO_B|2|3|true` (o `6` o `31` en lugar del `3`) y `secundario|NUMERO_C|3|4|false`. Cada eslabón es una llamada propia con su disposición; los dos primeros dicen que la cadena sigue.
   - `3|cerrado`: tres intentos y el caso cerrado como completa, con la entrevista en la tercera llamada.
6. **P1, la auditoría de caso.** Sup, en **Auditoría → Auditoría de caso**, `C2` de «Prueba C105», **Ver**: «Seleccionado del estudio por el discador power (principal)» en la primera llamada y «… (secundario)» en las otras dos.

«Principal 3 Ocupado, único secundario 6 No contesta: dos intentos y se reprograma con la regla de Ocupado» necesita que el principal dé ocupado a pedido: lo cubre `test_r105_3_ocupado_y_no_contesta_reprograma_con_la_regla_de_ocupado`.

### H5. R105.4 en la pantalla 5, y R105.5 «Agregar teléfono»

El pedido: «en power, la llamada al principal se corta en la pantalla 5. El encuestador toca «Llamar a otro número», elige el secundario, la persona atiende y la entrevista sigue en la pantalla 5» y «agregar «099 123 456» a un caso lo muestra en la ficha como secundario, con el nombre del encuestador».

1. Ana: **Pausa** con **Almuerzo**. Adm: cargá `~/c105-guia-3.csv`, «Prueba C105 3», con `telefono2` como **Principal**.
2. Un número de la lista negra, para el paso 6. En la terminal de la VM:

   ```bash
   NEGRA=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT numero_normalizado FROM invoke.lista_negra ORDER BY desde DESC LIMIT 1")
   echo "$NEGRA"
   ```

   **Comprobá:** un número, que no se va a discar. Anotalo: lo usan este paso y H6. Si no imprime nada, la lista negra está vacía: salteá el paso 6 de acá y la parte de H6 que lo usa (los cubren `test_r105_5_numero_en_lista_negra_no_se_agrega_y_dice_por_que` y `test_r105_2_principal_no_discable_lo_reemplaza_el_primer_secundario`).
3. Ana: **Quedar disponible**. El discador llama al A; **quien tiene el A atiende y dice «Hola»**. Ana: **Calificar encuesta → Acepta** y avanza hasta la **Pantalla 5**. Ahí, **quien tiene el A corta**.
4. En el puesto de Ana, la fila de acciones muestra **Llamar a otro número**. Tocalo: el diálogo «Llamar a otro número» dice «Los otros teléfonos del caso que se pueden discar. La llamada nueva cuenta como intento.» y lista el teléfono B, «Secundario». Elegilo: **quien tiene el B atiende**. El puesto dice «La entrevista sigue donde quedó.» y la entrevista **sigue en la Pantalla 5**, con las respuestas de antes.
5. **R105.5.** Con la llamada en curso, Ana toca **Agregar teléfono**, debajo de los teléfonos de la ficha. El diálogo «Agregar teléfono» dice «Se agrega al caso como secundario, sin llamarlo. Queda para «Llamar» y para los intentos siguientes.». En **Número**, `099 123 456`, **Agregar**: sale «099 123 456 quedó agregado como secundario.» y la ficha lo muestra al final, «Secundario · agregado por Ana». No suena nada.
6. Otra vez **Agregar teléfono**, ahora con el número de la lista negra del paso 2: no se agrega y el diálogo dice «Ese número pidió no ser llamado nunca más: no se agrega.».
7. Ana termina la entrevista: **Terminar como… → Completa**. El puesto queda sin caso: **no hay botón Agregar teléfono** (R105.5: «sin caso asignado, el botón no aparece»).
8. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT o.datos ->> 'rol_telefono', o.datos ->> 'numero_normalizado', o.datos ? 'retoma', o.participante_id IS NOT NULL FROM invoke.evento o JOIN invoke.caso c ON c.id = o.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C3' AND o.tipo = 'llamada_originada' ORDER BY o.id" -c \
     "SELECT count(*), count(DISTINCT cuestionario_id) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C3'" -c \
     "SELECT t.principal, t.orden, t.numero, u.nombre FROM invoke.telefono t JOIN invoke.caso c ON c.id = t.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id LEFT JOIN invoke.usuario u ON u.uid = t.agregado_por WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C3' ORDER BY t.principal DESC, t.orden" -c \
     "SELECT ce.intentos, ce.estado FROM invoke.caso_estado ce JOIN invoke.caso c ON c.id = ce.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C3'"
   ```

   **Comprobá:**

   - Dos llamadas: `principal|NUMERO_A|f|f` (la del discador) y `secundario|NUMERO_B|t|t` (la de Ana, que retoma la entrevista).
   - `6|1`: las seis respuestas (más, si Ana corrigió alguna), todas de la misma versión: una sola entrevista en dos llamadas.
   - Tres teléfonos: el A principal, el B y, al final, `099 123 456` con el nombre de Ana. El de la lista negra no está.
   - `2|cerrado`: las dos llamadas contaron para el tope (R105.4).
9. Sup, en la auditoría de caso de `C3`: «Llamada al NUMERO_B (secundario, retoma la entrevista)» y «Entrevista retomada en otra llamada».

### H6. R105.2: el principal que no se puede discar, y R105.1 en preview

Solo si H5 encontró un número en la lista negra. El pedido: «si el principal no se puede discar (lista negra…), el primer secundario discable hace de principal para ese caso».

1. Adm, en **Parámetros → Discado**, elegí `Preview` en la escalera y **Guardar**. En tu máquina, en la misma terminal de H1 (con `TELEFONO_A`), la cuarta guía: el principal es el número de la lista negra de H5 y el secundario, el A:

   ```bash
   NEGRA=NUMERO_DE_LA_LISTA_NEGRA     # el que imprimió H5, paso 2
   printf 'identificador;telefono;telefono2\r\nC4;%s;%s\r\n' "$TELEFONO_A" "$NEGRA" > ~/c105-guia-4.csv
   cat ~/c105-guia-4.csv
   ```

   **Comprobá:** `C4;` con el teléfono A en `telefono` y el número de la lista negra en `telefono2`, la columna que va a ser principal.
2. Adm: cargá `~/c105-guia-4.csv`, «Prueba C105 4», con `telefono2` como **Principal**, y **Confirmar carga**. El resultado de la carga avisa que un caso tiene un número en la lista de no llamar: es el que se busca.
3. **R105.1 en preview.** El puesto toma el modo del estudio al entrar: Ana toca **Salir** y vuelve a entrar al puesto de «Prueba C105», que ahora dice `preview`. **Quedar disponible** y **Pedir caso**: le llega `C4`. La ficha muestra primero el número de la lista negra, «Principal», marcado **No llamar** y sin **Llamar**, y después el A, «Secundario», con su botón **Llamar**: en manual y en preview el encuestador sigue eligiendo a qué número llamar, con un **Llamar** por número, rotulados. Ana **no llama**: **Devolver a la cola**, con cualquier motivo menos el del teléfono.
4. Adm, en **Parámetros → Discado**, `Power` y **Guardar**. Ana: **Salir**, vuelve a entrar (el puesto dice `power`) y **Quedar disponible**. El discador llama **al A**, el secundario: **quien tiene el A atiende**. Ana: **Calificar encuesta → Rechazada**.
5. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT o.datos ->> 'rol_telefono', o.datos ->> 'numero_normalizado' FROM invoke.evento o JOIN invoke.caso c ON c.id = o.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C105' AND c.identificador = 'C4' AND o.tipo = 'llamada_originada' ORDER BY o.id"
   ```

   **Comprobá:** una sola línea, `secundario|NUMERO_A`: el discador llamó al secundario porque el principal no se puede discar, y el número de la lista negra no se llamó nunca.

### H7. R107.1: tipos de pausa en Administración

1. Adm, en **Administración → ☕ Tipos de pausa**. La tabla (Nombre, Cuenta, Máximo, Orden, Estado, Último cambio):
   - **Almuerzo**: No, —, 10, «se ofrece», «de arranque»; con **Editar**, **Desactivar** e **Historial**.
   - **Capacitación**: Sí, —, 20, «se ofrece».
   - **Inactividad** y **No atendió**: Sí, —, — (sin orden), «del sistema», **solo con Historial**: no se editan.

   Abajo: «Los tipos del sistema son las pausas automáticas: Inactividad (C99) y No atendió (el discador). Se ven acá pero no se editan ni se ofrecen al encuestador. …».
2. **Nuevo tipo**: «Nuevo tipo de pausa». **Nombre** `Prueba C107`, **Cuenta como horas trabajadas** sin marcar, **Minutos máximos** `1`, **Orden** `30`, **Activo (se ofrece en el puesto)** marcado. **Crear**: «Tipo de pausa creado.».
3. **Nuevo tipo** con **Nombre** `Inactividad` y **Crear**: no se crea, y sale ««Inactividad» es un nombre reservado de las pausas automáticas». Con **Nombre** `almuerzo`: «ya hay un tipo de pausa «almuerzo»».
4. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.datos ->> 'accion', e.datos ->> 'nombre', u.nombre FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo = 'tipo_pausa_configurado' ORDER BY e.id"
   ```

   **Comprobá:** `creado|Prueba C107|NOMBRE_DE_ADM`: cada cambio queda como hecho, con quién. Que lo crea solo la administración lo cubre `test_r107_1_solo_administracion_crea_edita_y_desactiva` (la base lo vuelve a mirar en cada cambio).

### H8. R107.2 y R107.3: la pausa con tipo, la card y el máximo

1. Ana, en el puesto de «Prueba C105», **Disponible** y sin caso, toca **Pausa**: los botones son **Almuerzo**, **Capacitación** y **Prueba C107** («hasta 1 min»), en ese orden. **No están Inactividad ni No atendió** (R107.1). Elegí **Prueba C107**.
2. Sup, en **Sala en vivo**: la card de Ana dice «Prueba C107 · 0 min». A los dos minutos, «Prueba C107 · 2 min de 1», marcada con el color de aviso. **La pausa no se corta**: Ana sigue en pausa (R107.3).
3. **Para cambiar de tipo**, Ana vuelve a disponible y pausa de nuevo: **Quedar disponible** y **Pausa → Almuerzo**. La card dice «Almuerzo · 0 min», sin marca (Almuerzo no tiene máximo).
4. **«Pausa al terminar».** Ana: **Quedar disponible**. Adm: cargá otra vez `~/c105-guia-3.csv`, con el nombre «Prueba C105 5» y `telefono2` como **Principal** (un caso nuevo, `C3` de nuevo). El discador llama al A: **quien tiene el A atiende**. Con la llamada en curso, Ana toca **Pausa al terminar**: pide el tipo; elegí **Capacitación**. El botón dice «Pausa al terminar ✓ · Capacitación» y sale «Quedás en pausa (Capacitación) al cerrar este caso.». Ana: **Calificar encuesta → Rechazada**. El puesto queda «Estás en pausa · Capacitación» (R107.2: «la pausa empieza con ese tipo al terminar el caso»).
5. **Desactivar.** Adm, en **Tipos de pausa**, **Desactivar** en «Prueba C107»: «Deja de ofrecerse en el puesto. Las pausas ya hechas con este tipo lo siguen mostrando y siguen contando como antes.» → **Desactivar**: «Tipo de pausa desactivado.», con el estado «desactivado». Ana: **Quedar disponible** y **Pausa**: ya no está **Prueba C107**. Elegí **Almuerzo**.
6. En la terminal de la VM, con el correo de Ana:

   ```bash
   ANA_EMAIL=CORREO_DE_ANA
   ANA_PID=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT p.id FROM invoke.participante p JOIN invoke.usuario u ON u.uid = p.usuario_uid WHERE u.email = '$ANA_EMAIL'")
   echo "$ANA_PID"
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.datos ->> 'motivo', e.datos ? 'tipo_pausa_version', e.autor IS NULL FROM invoke.evento e WHERE e.participante_id = $ANA_PID AND e.tipo = 'estado_participante' AND e.datos ->> 'estado' = 'pausa' AND e.ocurrido_en > now() - interval '6 hours' ORDER BY e.id"
   ```

   **Comprobá:** el id de Ana y sus pausas de H3 a H8, en orden, cada una con su tipo en el motivo, su versión y sin autor (las pidió ella): `Capacitación|t|t`, `Almuerzo|t|t`, … `Prueba C107|t|t`, …, `Capacitación|t|t` (la de **Pausa al terminar**) y `Almuerzo|t|t`.

La sesión de Ana en pausa con tipo no se cierra por inactividad a los 20 minutos (DI-272): lo cubre `test_r107_3_sesion_en_pausa_con_tipo_no_vence_por_inactividad`.

### H9. R107.4: horas trabajadas, iguales en el informe y en la liquidación

1. Ana: **Quedar disponible** y **Salir**.
2. Sup, en la consola, **Inactividad**, con el día de hoy: la fila de Ana tiene una columna por tipo (**Almuerzo**, **Capacitación**, **Prueba C107**, aunque esté desactivado) con sus minutos y la columna **Horas trabajadas**: las horas logueadas menos **Almuerzo** y **Prueba C107**, que no cuentan. Capacitación no se resta.
3. Sup, en **Liquidación**, mes en curso, el detalle de Ana: la línea de hoy dice **Horas trabajadas** con lo mismo.
4. En la terminal de la VM, con `ANA_PID` de H8:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT logueado_s, trabajado_s FROM invoke.informe_trabajado(current_date, current_date, '$TZ_SISTEMA') WHERE participante_id = $ANA_PID" -c \
     "SELECT tipo, cuenta, pausa_s FROM invoke.informe_pausas(current_date, current_date, '$TZ_SISTEMA') WHERE participante_id = $ANA_PID ORDER BY orden" -c \
     "SELECT logueado_s FROM invoke.liquidacion_mes('$ADM_UID', date_trunc('month', current_date)::date, '$TZ_SISTEMA', $ANA_PID) WHERE clase = 'dia' AND dia = current_date"
   ```

   **Comprobá:**

   - `LOGUEADO|TRABAJADO`: lo trabajado es lo logueado menos los segundos de los tipos con `f` de la consulta siguiente.
   - Una línea por tipo de pausa que usó hoy: `Almuerzo|f|…`, `Capacitación|t|…`, `Prueba C107|f|…`.
   - Lo trabajado otra vez: la línea de hoy de la liquidación es la misma cifra que el informe (la columna se llama `logueado_s` por compatibilidad; DI-274).

   Si la base no está en `America/Montevideo` y la VM corre en UTC, cerca de la medianoche `current_date` puede ser otro día: repetí con la fecha de hoy escrita, `'2026-12-31'`.

El ejemplo del pedido (5 h logueada con 45 min de Almuerzo y 30 de Capacitación: 4 h 15 trabajadas y cobra el complemento; con 1 h 30 de Almuerzo, 3 h 30 y no cobra) lo prueban `test_r107_4_ana_trabajo_4h15_y_cobra_el_complemento` y `test_r107_4_con_1h30_de_almuerzo_no_cobra_complemento`. «Un mes ya cerrado no cambia; si se reabre, se recalcula» lo prueba `test_r107_4_mes_cerrado_no_cambia_y_reabierto_recalcula`, y B4 mostró que los cierres no cambiaron.

### H10. C106: un cuestionario en dos estudios

1. **El segundo estudio.** Adm, en **Nuevo estudio**: `PRUEBA-C106`, «Prueba C106», «prueba o capacitación», `Preview`. En **Parámetros**: Ana en **Encuestadores asignados**; en la tarjeta **Estudio y muestra**, el campo **Cuestionario** dice «Sin cuestionario»; **Cambiar…** abre «El cuestionario de PRUEBA-C106», con el buscador «Buscar por nombre del cuestionario o por estudio». Escribí `C105`, elegí «Prueba C105 A»: el aviso dice «PRUEBA-C106 pasa de sin cuestionario a «Prueba C105 A» v1.» y «Las entrevistas nuevas usan el cuestionario nuevo desde que confirmes.». **Confirmar el cambio**. El campo dice «Prueba C105 A» v1 «· lo usan 2 estudios».
2. **R106.1, «Usado en».** Inés, en el editor de «Prueba C105 A» (en el buscador, `Prueba C105 A`, bajo **Cuestionarios**): arriba dice «Usado en: PRUEBA-C105, PRUEBA-C106».
3. **La cuota.** Adm, en **Cuotas** de «Prueba C106»: una cuota «Usa la app», objetivo `10`, condición «P_APP es Sí». Se controla durante la entrevista. **Guardar**.
4. **La guía.** En tu máquina:

   ```bash
   printf 'identificador;telefono\r\nD1;%s\r\nD2;%s\r\n' "$TELEFONO_A" "$TELEFONO_B" > ~/c106-guia.csv
   cat ~/c106-guia.csv
   ```

   **Comprobá:** `D1` con el teléfono A y `D2` con el B. Adm la carga en **Muestra** de «Prueba C106» y toca **Parámetros → Activar**.
5. **R106.3, publicar en los dos.** Inés, en el editor de «Prueba C105 A»: cambiá el texto de la Pantalla 6 por «Pantalla 6 (v2)», **Guardar** y **Publicar**. El modal dice «Publicar la versión 2 de «Prueba C105 A» rige desde ya en los 2 estudios que lo usan», con «PRUEBA-C105 · Prueba C105 (en campo)» y «PRUEBA-C106 · Prueba C106 (en campo)», y «Las entrevistas nuevas usan la versión nueva; las empezadas siguen con la suya.». **Publicar**.
6. **R106.3, el aviso de la cuota.** Inés: cambiá el código de `P_APP` por `P_APP2` y **Guardar**. **Publicar**: el modal dice, además, «PRUEBA-C106: cuotas de entrevista sin su variable: «Usa la app» (P_APP no existe en el cuestionario).». **No publiques**: cerrá el modal, volvé a poner `P_APP` y **Guardar**.
7. **Una parcial con «Prueba C105 A» v2.** Ana entra al puesto de «Prueba C106», **Pedir caso**, **Llamar** en el teléfono del caso; quien lo tiene atiende. **Calificar llamada → 4 Contesta**, **Calificar encuesta → Acepta**, contestá la Pantalla 1 y **Interrumpir → Cortó**. Anotá cuál fue (`D1` o `D2`): es la parcial.
8. **El segundo cuestionario.** Inés, en el buscador del editor, escribí `Prueba C106 B` y tocá «＋ Nuevo cuestionario «Prueba C106 B»». Importá `~/c105-prueba.json`, borrá la Pantalla 2 entera, con su pregunta `P_APP`, **Guardar** y **Publicar**: «Publicar la versión 1 de «Prueba C106 B»: no lo usa ningún estudio todavía».
9. **R106.2, el cambio con el estudio en campo.** Adm, en **Parámetros** de «Prueba C106», **Cambiar…**, elegí «Prueba C106 B». El modal «Cambiar el cuestionario de PRUEBA-C106» dice:
   - «PRUEBA-C106 pasa de «Prueba C105 A» v2 a «Prueba C106 B» v1.»;
   - «Tiene 1 entrevista con el cuestionario anterior: conservan sus respuestas y su versión, y las parciales se retoman con el anterior.»;
   - «La base del estudio va a mezclar dos estructuras: la exportación trae las variables de los dos cuestionarios.»;
   - «Cuotas de entrevista que quedan sin su variable: «Usa la app» (P_APP no existe en el cuestionario). No se bloquea: revisalas.».

   **Confirmar el cambio**.
10. **La entrevista nueva.** Ana: **Pedir caso**; le llega el otro caso. **Llamar**, quien lo tiene atiende, **4 Contesta**, **Acepta**: el cuestionario no tiene la pregunta de la app. **Terminar como… → Completa** al final.
11. En la terminal de la VM:

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT c.identificador, b.nombre, q.version, invoke.cuestionario_de_entrevista(c.id) = q.id FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.evento e ON e.caso_id = c.id AND e.tipo = 'encuesta_iniciada' JOIN invoke.cuestionario q ON q.id = (e.datos ->> 'cuestionario_id')::bigint JOIN invoke.cuestionario_base b ON b.id = q.base_id WHERE s.codigo = 'PRUEBA-C106' ORDER BY e.id" -c \
      "SELECT e.autor, e.datos ->> 'accion', e.datos -> 'despues' ->> 'nombre', e.datos ->> 'entrevistas_con_anterior' FROM invoke.evento e JOIN invoke.estudio s ON s.id = e.estudio_id WHERE s.codigo = 'PRUEBA-C106' AND e.tipo = 'estudio_modificado' AND e.datos ->> 'accion' = 'cuestionario' ORDER BY e.id"
    ```

    **Comprobá:**

    - Dos líneas: la parcial, `D…|Prueba C105 A|2|t` (si se retomara, sigue con «Prueba C105 A» v2), y la nueva, `D…|Prueba C106 B|1|t` (R106.2: lo empezado sigue con su cuestionario y las entrevistas nuevas usan el nuevo).
    - Dos cambios con el uid de Adm: a «Prueba C105 A» y a «Prueba C106 B», el segundo con `1` entrevista con el anterior. El cambio queda en `estudio_modificado`.
12. **R106.4, la exportación.** Adm, en **Exportar** de «Prueba C106», **Incluir casos no completos**, **CSV**: dos filas, cada una con su `cuestionario` y su `version_cuestionario` («Prueba C105 A» 2 y «Prueba C106 B» 1); `P_APP` llena (o vacía) solo en la de «Prueba C105 A». En **Exportar** de «Prueba C105», la columna `cuestionario` dice «Prueba C105 A» en todas.

«Un estudio con 50 entrevistas cambia de cuestionario: las 50 conservan sus respuestas y su versión; la 51 usa el nuevo» lo prueba `test_r106_2_cincuenta_entrevistas_y_la_51_usa_el_nuevo`, y la parcial retomada, `test_r106_2_parcial_se_retoma_con_el_anterior`.

### H11. Dejar todo como estaba

1. **Los estudios.** Adm: en «Prueba C105» y en «Prueba C106», **Parámetros → Cerrar** y confirmá con **Cerrar**. Sus casos, llamadas y cambios quedan en el historial: son hechos.
2. **El tipo de pausa.** «Prueba C107» queda **desactivado**: un tipo usado no se borra (R107.1). No se ofrece en el puesto ni molesta.
3. **Los cuestionarios.** «Prueba C105 A» y «Prueba C106 B» quedan, sin estudios abiertos. No se borran: tienen entrevistas.
4. **Ana.** Sigue variable desde C104: sus pausas de hoy cambian sus horas trabajadas, pero no cobra jornal. Que salga del puesto con **Salir** si no lo hizo.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. **No sigas sin copia**: es lo único que vuelve atrás la `0051` y la `0052` |
| B1: hay transacciones abiertas hace más de 5 minutos | B2 las va a esperar. Averiguá qué son antes de seguir |
| B2: el índice con `\|f\|` o `\|t\|f\|` | Se cortó a mitad, o tiene otra definición. `DROP INDEX CONCURRENTLY` y repetí B2 (ver B2, «Si algo falla») |
| B3: la primera consulta no da `0` | Alguien sigue en el puesto. No migres: con la `0052` aplicada y el puesto viejo, no podría pausar |
| B3: `lock_not_available` | Alguien tuvo una tabla tomada más de 5 s. La migración que falló no cambió nada: repetí B3, que sigue desde esa |
| B3: «C106: estos estudios cambiaron de cuestionario o de conteos al migrar: …» | La comparación de la `0051`. Se deshizo entera; la `0050` quedó. No repitas: pasáselo a desarrollo. Mientras tanto, la base queda en la `0050`: seguí con la parte C (la `sala` y el `pacer` la necesitan) y **no sigas con D, E ni F** hasta resolverlo |
| B3: la guarda de la `0052` («quedó inválido», «no es el esperado», «falta el índice») | No cambió nada de la `0052`. Volvé a B2 y repetí B3 |
| B3: quedó aplicada solo la `0050`, o la `0050` y la `0051`, y no se puede seguir | La base a mitad anda con el código viejo (ver «Volver atrás»), salvo la `sala` y el `pacer`, que necesitan C2 por la columna nueva de `estudio`. Hacé C, dejá D, E y F para cuando se resuelva y avisá a desarrollo |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B4: `diff` muestra diferencias | Ver B4, «Si algo falla». La `0051` ya comparó lo mismo dentro de la migración |
| Desde B3: las líneas de C90 a C99, C101, C102 y C103, C100, C104 y C105 a C107 del verificador dan ✘ con `evento_tipo_check` | Es esperable: la `0052` reemplazó ese CHECK `NOT VALID`. Se arregla en G |
| C2: «cached plan must not change result type» sigue creciendo después del reinicio | Una instancia vieja sigue viva. `gcloud run services describe sala --region=$REGION` (y `pacer`) tiene que mostrar la revisión nueva con el 100 % del tráfico. Si la muestra, repetí el `update` de ese servicio con `--update-env-vars=INVOKE_RENOVADO=c105b` |
| C2: la salud da `f` o falta un latido | El log del servicio dice por qué. Sin la `sala` nueva, la consola no muestra la sala en vivo; sin el `pacer`, el discador no llama |
| D: la ejecución del trabajo falla | `gcloud run jobs executions list --job=descargas --region=$REGION` y el log de la última. Si no llega a la base, mirá que conserve la red y el secreto `DATABASE_URL`. Sin el trabajo nuevo **no sigas con E** |
| E2: alguna ruta da `404` | Functions quedó en la versión anterior: repetí E1 |
| F2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí F1 |
| F2: el verificador dice que falta la imagen de `sala` o de `descargas` | C2 o D no quedaron: repetilos |
| F3: la comparación no da lo esperado | Ver F3, «Si algo falla». Guardá los dos archivos |
| Un encuestador toca **Pausa** y sale «elegí el tipo de pausa: sin tipo no se pausa» sin la lista de tipos | Su navegador tiene el puesto viejo: que recargue forzando (Ctrl+Shift+R) |
| El puesto dice «No hay tipos de pausa activos: avisale a la coordinación.» | Alguien desactivó todos los tipos. La administración reactiva uno en **Tipos de pausa** |
| Un estudio en power gasta los intentos de golpe | Tiene la cadena prendida y casos con varios números: cada llamada cuenta como intento. Revisá el **Tope de intentos por caso**, o apagá la cadena (rige desde la próxima asignación) |
| La coordinación pregunta por qué un caso ya no se llama a su segundo número | Desde C105 el discador llama al principal y no rota (ver «Qué cambia»). Para llamar a los secundarios en la misma asignación, prender la cadena; a mano, **Llamar a otro número** o el **Llamar** de la ficha |
| **Cambiar…** del cuestionario dice «un estudio activo no puede quedar sin cuestionario: …» o «el cuestionario «…» no tiene ninguna versión publicada: …» | Lo exige la base: un estudio en campo usa un cuestionario publicado. Publicá una versión antes de elegirlo |
| Publicar o **Confirmar el cambio** dicen «el aviso cambió desde que lo viste: volvé a mirarlo antes de confirmar» | Alguien cambió el borrador, las cuotas o los estudios mientras tanto. El modal se vuelve a abrir con el aviso nuevo: leelo y confirmá |
| G: `lock timeout` o una fila que viola el CHECK | Ver G, «Si algo falla» |

## Volver atrás

**Las migraciones no se deshacen, y con la `0052` el código viejo no puede pausar.** La `0052` rechaza toda pausa pedida por el encuestador sin tipo, y el puesto y las Functions anteriores la mandan sin tipo: si volvés Hosting y Functions, los encuestadores no pueden ponerse en pausa (sí trabajar, pedir casos y salir). Volver atrás de verdad exige una de dos cosas, y las dos son de desarrollo:

- **Restaurar la copia de A2.** Pierde todo lo registrado después (llamadas, entrevistas, agendas, pausas): solo si se vuelve enseguida del despliegue, antes de que la sala trabaje.
- **Una migración nueva que saque el disparador `evento_validar_pausa`.** Las tablas y los tipos pueden quedar.

Por eso, ante un problema, **conviene arreglar hacia adelante** y volver solo la pieza que falla. Lo que hace el código viejo sobre el esquema nuevo:

- **C105.** La versión anterior carga la guía con el de orden 1 primero, que queda principal; el discado sigue sin rotar (lo decide la base). Las marcas de la cadena y de la llamada no molestan. `telefono_discable` quedó `NOT VALID`, como antes.
- **C106.** La versión anterior guarda y publica por estudio: un disparador de compatibilidad lo lleva al cuestionario del estudio. Si un cuestionario ya lo usan dos estudios, publicar desde uno publica en los dos sin aviso. La exportación anterior vuelve a poner la versión vigente en `version_cuestionario` y no tiene la columna `cuestionario`.
- **C107.** Pausar falla (ver arriba). El informe de inactividad anterior no muestra los tipos; la liquidación sigue usando las horas trabajadas (vive en la base).

En orden inverso al despliegue. Ninguno corta llamadas.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Que todos recarguen. Los encuestadores no pueden pausar (ver arriba).
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/tipos-pausa` da `404`. Lo registrado mientras estuvo desplegado (las pausas con tipo, los teléfonos agregados, los cambios de cuestionario y de tipos) queda: es inmutable.
3. **El `VALIDATE`.** No hace falta volverlo: el CHECK es un superconjunto del de antes.
4. **El trabajo `descargas`. No hace falta volverlo**: el nuevo arma también todo lo de antes. Si igual lo volvés, en tu máquina: `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c105.txt)`. Con el trabajo viejo, la auditoría por la cola muestra los hechos nuevos con su nombre técnico.
5. **Cloud Run.** En tu máquina, con las revisiones de C2:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(cat ~/sala-antes-c105.txt)=100
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-c105.txt)=100
   ```

   **Comprobá:** cada uno termina con la revisión anterior sirviendo el 100 % del tráfico. **Ojo:** esas revisiones arrancan con conexiones nuevas, así que no fallan por planes cacheados, pero la `sala` anterior no muestra los rótulos ni el tipo de la pausa. Si alguna instancia de esas revisiones quedó viva desde antes de B3, falla con «cached plan must not change result type»: en ese caso, `gcloud run services update sala --region=$REGION --update-env-vars=INVOKE_RENOVADO=atras` (y lo mismo con `pacer`) le hace una revisión nueva con la misma imagen.
6. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c105.commit)`.

**Lo que deja la base, con cualquier versión:**

- **Los teléfonos con su principal.** Si después se vuelve a desplegar C105, siguen valiendo.
- **Los cuestionarios con nombre y el historial de qué usa cada estudio.** Son hechos (`estudio_cuestionario` no se modifica ni se borra).
- **Los tipos de pausa y sus versiones, y las pausas con tipo.** Son hechos, protegidos contra `UPDATE`, `DELETE` y `TRUNCATE`.
- **El índice `evento_pausa_idx`.** Chico: solo tiene las pausas con tipo.
- **El CHECK de `invoke.evento`**, superconjunto del de antes: validado o no, no molesta.
