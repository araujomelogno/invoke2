# Desplegar C90 a C99: tope de llamadas, editor, exportación, suplentes e inactividad — INVOKE 2

Dec 24, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión de dos pedidos: `specs/INVOKE 2 — C90 tope global de llamadas simultáneas.md` y `specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md`. Cada pedido nombraba su propia guía, pero Equipos pidió **una sola**: van en la misma versión, comparten la base y el reinicio de los servicios, y desplegarlos por separado obligaría a reiniciar dos veces. Los pasos se siguen en orden. Lo que trae:

- **C90. Tope global de llamadas simultáneas.** Ninguna llamada nueva sale, ni del discador ni a mano, mientras haya en curso tantas como el tope (Antel da 30 canales). Lo hace cumplir la base, para todos los estudios juntos. Se cambia en **Administración → Telefonía → Llamadas simultáneas**, sin desplegar. Al encuestador rechazado le queda el caso y el aviso «No hay canales libres en este momento…». **Observabilidad** muestra en curso contra el tope, las llamadas ignoradas por antigüedad y los rechazos de la última hora.
- **C91. Enunciados.** **+ Enunciado** en el editor: un texto que se lee y no pregunta nada, no ocupa variable y puede tener condición.
- **C92. Abiertas en mayúscula.** En **Exportar**, una casilla saca las respuestas abiertas en mayúscula y sin tildes (la Ñ se conserva). El dato guardado no cambia.
- **C93. Suplentes.** Los suplentes se cargan en una guía aparte, marcada como reserva, y entran **uno a uno** (la ranura del titular), **por cuota** o **libre**. Cada estudio decide qué disposiciones levantan suplente, y el tablero cuenta los reemplazos cubiertos y no cubiertos.
- **C94. Duración neta del caso.** La exportación suma `duracion_neta_s`: el tiempo que los encuestadores tuvieron el caso, menos su inactividad. El tablero muestra la media.
- **C95. Avance automático.** Una pantalla de una sola pregunta simple puede pasar sola a la siguiente al responder.
- **C96. Intervenciones.** La exportación puede traer un archivo adicional con una fila por caso y encuestador: cuántas preguntas respondió y la duración neta de sus tramos.
- **C97. Guardar, solo con cambios.** En el editor, **Guardar** se apaga cuando no hay nada distinto de lo guardado.
- **C98. Pregunta oculta.** Una pregunta se puede ocultar sin borrarla: no se muestra y lo ya respondido queda. No se puede ocultar una pregunta que algo usa.
- **C99. Inactividad.** Con un caso abierto y sin llamada, pasada la tolerancia del estudio (5 minutos por omisión) sin tocar nada, el puesto avisa y queda en pausa sin perder el caso. La supervisión lo ve en la sala, en los tableros y en el informe **Inactividad**.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión: las partes F (bajar el tope a 30) y G (validar el CHECK) de esta guía se hacen una vez al terminar.

La guía supone aplicado C81 a C89 (`docs/DESPLIEGUE - C81 a C89 lo que quedó pendiente del editor y el simulador.md`), es decir, la base en la migración `0041`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Cuatro migraciones:<ul><li>`0042` (C90): las tablas `invoke.parametro_global`, con `max_llamadas_simultaneas` **sembrado en 200** (no en 30, ver «Cuándo y cuánto tarda») y `umbral_huerfanas_min` en 120, y su historial `invoke.parametro_global_cambio`; la tabla `invoke.rechazo_por_tope`, que cuenta los rechazos sin ser un hecho de ningún caso; las funciones `invoke.llamadas_en_curso()`, `invoke.uso_del_tronco()`, `invoke.valor_parametro()`, `invoke.fijar_parametro_global()` e `invoke.registrar_rechazo_por_tope()`; y el reemplazo de `invoke.tg_evento_validar_discado()`, que conserva las reglas de C64 y suma el tope, y de `invoke.reservar_casos_pacer()`. Ningún índice nuevo sobre `invoke.evento`: el conteo usa los que ya existen (solo las dos tablas nuevas de historial y rechazos traen el suyo).</li><li>`0043` (C91 a C99): las columnas `estudio.modo_suplentes` (`uno_a_uno`), `estudio.tolerancia_inactividad_min` (5), `guia.de_suplentes` (falso) y `participante_estado.inactivo_desde` / `inactivo_caso` (vacías); el control de las cuotas (`cuota_tipos_permitidos`), y tres tipos de evento nuevos en el CHECK `evento_tipo_check` de `invoke.evento`: `inactividad_iniciada`, `inactividad_terminada` y `suplente_activado`. **El CHECK queda `NOT VALID`**: no recorre la tabla; se valida en la parte G.</li><li>`0044` (C93): la tabla `invoke.estudio_condicion_suplente` (qué disposiciones levantan suplente en cada estudio), los índices `caso_ranura_idx` y `caso_identificador_idx` sobre `invoke.caso`, las funciones `invoke.elegir_suplente()` y `invoke.condiciones_suplente()`, el reemplazo de `invoke.tg_caso_nace()` y `invoke.reconstruir_caso_estado()`, y siete disparadores que hacen el relevo y lo validan. **El relevo nuevo rige desde que se aplica**, aunque el resto siga en la versión anterior: ver «Lo que cambia apenas se migra».</li><li>`0045` (C94 y C99): el reloj compartido (`invoke.reloj_tramos()`, `invoke.reloj_caso()`), la detección de inactividad con el latido (`invoke.registrar_latido()`), el informe (`invoke.inactividad_por_dia()`, `invoke.informe_inactividad()`, `invoke.inactividad_del_dia()`), dos disparadores en `invoke.evento`, el reemplazo de `invoke.tg_evento_aplicar()` e `invoke.aplicar_evento_participante()` (el tramo abierto y la pausa automática en la proyección) y el de `invoke.sesiones_vencidas()` (opción B de DI-218: una sesión que vence con un tramo inactivo abierto se cierra a la hora del último latido).</li></ul>Ninguna migración cambia un caso, una respuesta, una cuota ni un reporte. Los GRANT nuevos están en `db/accesos_esperados.txt` y los comprueba `scripts/migrar.py --verificar` |
| Functions | Rutas nuevas:<ul><li>C90: `GET /api/parametros-globales` y `PUT /api/parametros-globales/{clave}` (administración).</li><li>C98: `GET /api/estudios/{id}/cuotas/variables` (administración e investigación).</li><li>C99: `GET /api/supervision/inactividad` (supervisión y administración; JSON, Excel o CSV, hasta 92 días).</li></ul>Rutas que cambian: los discados del puesto responden 409 `SIN_CANALES` cuando el tope rechaza; la exportación lee `mayusculas=1` (C92) e `intervenciones=1` (C96, baja un `.zip`) y suma `duracion_neta_s` (C94); el guardado y la publicación del cuestionario validan `enunciado`, `oculta` y `avance_automatico`; la carga de guía acepta `de_suplentes`; los parámetros del estudio, el modo de suplentes, sus condiciones y la tolerancia; Observabilidad, la sala y los tableros suman el tope, la inactividad y los suplentes. El motor del servidor sigue a C91 y C98 |
| Cloud Run | Se construyen las cuatro imágenes y se despliegan **tres**:<ul><li>`pacer`, **imagen nueva**: descuenta de su objetivo las llamadas en curso de todo el sistema (R90.7), y cierra las sesiones vencidas con el código nuevo de `invoke/servicios/sesiones.py`.</li><li>`sala`, **imagen nueva**: el latido llama a `invoke.registrar_latido()` (C99) y la foto de la supervisión trae la inactividad.</li><li>`ari`, **misma lógica, revisión nueva**: no cambia su código (nunca inserta `llamada_originada`), pero la especificación de C90 pide reiniciarlo después de la migración, porque la `0042` reemplaza funciones que pueden estar en sus planes cacheados. **Reiniciar `ari` corta las llamadas en curso.**</li><li>`descargas` **no**: de `invoke/` carga `config`, `db`, `latidos`, `descargas` y `detalle_llamadas`, que no cambian, y el enrutador, que solo suma el texto del aviso de canales y que `descargas` no usa. Abre conexiones nuevas en cada ejecución.</li></ul> |
| Hosting | Administración (el tope en **Telefonía**, la tolerancia y los suplentes en **Parámetros**, la guía de suplentes en **Muestra**, las casillas de **Exportar**), Observabilidad, el puesto (sin canales, avance automático, aviso de inactividad, enunciados y ocultas), el editor (**+ Enunciado**, **Oculta**, **Avance automático**, **Guardar**), la consola de supervisión (la card de la sala y la vista **Inactividad**) y los tableros |

No cambia nada del PBX, de las variables de Functions ni de `web/js/config.js`.

## Cuándo y cuánto tarda

**Hacé todo fuera de horario de campo, con la sala vacía.** Hay dos razones: reiniciar `ari` (parte D) corta las llamadas en curso, y el `VALIDATE CONSTRAINT` de la parte G va fuera de horario por pedido de la especificación.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la copia de la base | No | 10 minutos |
| B | VM `pbx`: la foto de antes y migrar a `0045` | No. Mientras se aplica la `0044`, la base no acepta eventos y los puestos esperan (ver abajo) | 15 minutos |
| C | Functions | No | 5 minutos |
| D | Cloud Run: `pacer`, `ari` y `sala` | **Sí**: `ari` se reinicia y se cortan las llamadas en curso | 20 minutos |
| E | Hosting, y que recarguen todos | No | 10 minutos |
| F | Bajar el tope de 200 a 30 | No | 5 minutos |
| G | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| H | Prueba de C90 a C99 | Usa llamadas de prueba | 90 minutos |

**Cuánto frenan las migraciones.** Se midió en una base descartable con PostgreSQL 16, 4 CPU, 2.000.000 de eventos (588 MB) y 500.000 casos, aplicando cada migración en su transacción como `scripts/migrar.py`:

| Migración | Tiempo | Qué espera mientras tanto |
| --- | --- | --- |
| `0042` | 13 ms | Nada: tablas nuevas y reemplazo de funciones |
| `0043` | 4 ms | Toma `invoke.evento` y las tablas que cambia (`estudio`, `guia`, `cuota`, `participante_estado`) y libera enseguida: agrega columnas con valor por defecto constante y el CHECK `NOT VALID`, que no recorren nada |
| `0044` | 0,40 s | Arma dos índices sobre `invoke.caso`: unos 0,4 s por cada 500.000 casos. Mientras tanto los `INSERT` en `invoke.evento` y en `invoke.caso` **esperan**: no fallan ni se pierden |
| `0045` | 6 ms | Agrega dos disparadores en `invoke.evento`: mientras tanto los `INSERT` en `invoke.evento` esperan esos milisegundos |
| Las cuatro | 0,43 s | |

La `0043` y la `0044` arrancan con `lock_timeout` de 5 s y piden sus candados de una vez, `invoke.evento` primero y el resto sin esperar: si alguna tabla está ocupada sueltan todo y reintentan cada 50 ms. Si en 5 s no consiguen todo, **fallan limpio** con `lock_not_available`, sin haber cambiado nada, y alcanza con repetir B3. Nunca le abortan una escritura a la sala (`test_base_las_migraciones_no_le_abortan_una_escritura_a_la_sala`). La `0045` también arranca con `lock_timeout` de 5 s, pero espera su candado sobre `invoke.evento` sin reintentos: si en 5 s no lo consigue, falla limpio igual y se repite B3.

El `VALIDATE CONSTRAINT` de la parte G tardó 0,33 s con esos 2.000.000 de eventos y crece con la tabla, unos 0,2 s por millón. Toma un candado que **no frena las escrituras**, así que la sala seguiría andando; igual va fuera de horario.

**Los planes cacheados.** La `0043` agrega columnas a `invoke.estudio` y a `invoke.participante_estado`, que el `pacer`, la `sala` y Functions leen con `SELECT *`. Entre B3 y el reinicio de cada uno, su log puede mostrar `cached plan must not change result type`: **es esperable** y lo cura el reinicio. C reemplaza las instancias de Functions y D reinicia `pacer`, `ari` y `sala`; por eso C y D van **enseguida** de B, en la misma ventana. `descargas` no lo sufre: abre conexiones nuevas en cada ejecución.

**El orden es obligatorio: copia → Base (B) → Functions (C) → Cloud Run (D) → Hosting (E) → Observabilidad en 200 → tope en 30 (F) → `VALIDATE` (G).**

- **La base primero.** Todo lo nuevo lee lo que agregan las migraciones. Lo viejo anda con la base nueva: el tope en 200 no frena nada, el `pacer` viejo sigue con `invoke.reservar_casos_pacer()` (que ante un rechazo corta la ráfaga sin tirar error) y nadie escribe todavía los tipos de evento nuevos.
- **Functions antes que Hosting.** El editor nuevo guarda `enunciado`, `oculta` y `avance_automatico`, que las Functions viejas rechazan, y la administración nueva llama a rutas que las Functions viejas no tienen (`404`). Al revés anda: las Functions nuevas sirven también a las pantallas de antes.
- **Cloud Run después de la base y antes de bajar el tope.** El `pacer` nuevo descuenta las llamadas de todo el sistema antes de pedir. Con el viejo y el tope en 30, el discador chocaría contra el tope en cada ráfaga.
- **El tope se baja al final (F).** La migración lo siembra en 200 para que ningún servicio viejo reciba un rechazo que no sabe manejar (así lo pide la especificación de C90). Se baja a 30 recién cuando están Functions (que traduce el rechazo al aviso de canales), el `pacer` y el Hosting nuevos, y Observabilidad muestra «en curso / 200».
- **El `VALIDATE` al final (G)**, fuera de horario y por `psql`, a mano: no con un script genérico que valide todo lo que esté `NOT VALID`, porque `telefono_discable` queda `NOT VALID` **a propósito** (DI-44).

**Ningún cuestionario con enunciados, ocultas ni avance automático hasta que recarguen todos.** Un puesto con el `motor.js` anterior no conoce `enunciado` ni `oculta`: muestra la pregunta oculta, arma otro recorrido que el servidor y el servidor rechaza la entrevista al terminarla. Antes de publicar un cuestionario que use **+ Enunciado**, **Oculta** o **Avance automático**:

1. Functions (C) y Hosting (E) tienen que estar desplegados.
2. **Todos** los puestos, las consolas de supervisión y los editores tienen que haber recargado después de E.

Hasta entonces, que investigación no publique cuestionarios que usen cualquiera de las tres cosas. Ninguno de los de hoy las usa: B3 lo comprueba.

**Lo que cambia apenas se migra.** La lógica del relevo de suplentes vive en la base y rige desde B3, con cualquier versión del resto:

- En los estudios con **Usa grupos de sustitutos**, el relevo se evalúa **cuando el caso queda cerrado**. Hasta ahora, un «8 Desconectado» (que es reintentable) levantaba al suplente con el titular todavía en juego; desde B3 lo levanta solo si con él se agotan los intentos y el caso se cierra.
- Cada relevo queda como un hecho `suplente_activado`, también el que no se pudo cubrir.
- Los suplentes de la misma guía siguen emparejándose por guía y ranura, como antes.

B2 lista los estudios en campo que usan sustitutos, para avisarle a investigación.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo**, con la sala vacía, y el aviso a investigación de que **no guarde en el editor** durante la parte B.
- Para la parte H:
  - un usuario **administrador**, un **supervisor**, una **investigadora** (abajo, Inés) y **dos encuestadores de prueba** (abajo, Ana y Beto), cada uno en su navegador;
  - un **estudio de prueba** activo (abajo, «Prueba A») en preview, con Ana y Beto asignados, un cuestionario publicado con al menos una pregunta de **texto**, algunas completas, y casos pendientes cuyos teléfonos sean de alguien del equipo;
  - para C93, un estudio de prueba nuevo (abajo, «Prueba S») sin llamadas, con Ana asignada y un cuestionario publicado. Lo armás en H.

**C81 a C89 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** la línea de `DESPLIEGUE - C81 a C89 …` empieza con ✔ (o con · si solo le falta lo de a mano). La de `DESPLIEGUE - C90 a C99 …` empieza con ✘: es lo que falta. Si C81 a C89 tiene ✘, aplicá antes esa guía.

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
ls web/js/config.js db/migrations/0042_tope_global_de_llamadas.sql db/migrations/0043_columnas_y_tipos_de_evento.sql db/migrations/0044_suplentes.sql db/migrations/0045_reloj_e_inactividad.sql web/js/avance.js web/js/guardar.js web/js/suplentes.js web/js/inactividad-reglas.js web/js/exportar-reglas.js
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los diez archivos sin error y el segundo dice `0045_reloj_e_inactividad.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de migrar, una copia a mano con nombre:

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C90 a C99"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C90 a C99` y su estado es `SUCCESSFUL`.

**Si algo falla:** si el estado queda en `RUNNING`, esperá un minuto y repetí el `list`. Si dice `FAILED`, no sigas: el mensaje de la consola de Cloud SQL (Backups) dice por qué.

---

## Parte B — Base (VM `pbx`)

### B1. Entrar y pasar el repositorio a la versión nueva

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0045_reloj_e_inactividad.sql && echo "la versión trae C90 a C99"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c90.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C90 a C99`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, los Dockerfile de Cloud Run ni las dependencias. Las imágenes cambian por el código de `services/` e `invoke/` (parte D).
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c90.commit)`.

### B2. La foto de antes

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

Las migraciones agregan disparadores en `invoke.evento` y en `invoke.caso` y columnas en tablas que leen los reportes. Ninguna tiene que cambiar lo que hay, así que antes de migrar se anotan, a un instante fijo (`CORTE`), los conteos de todos los estudios y los cuestionarios. Las últimas consultas dicen quién está conectado, qué estudios en campo usan sustitutos y si hay sesiones viejas sin cerrar.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()")
echo "$CORTE" | tee ~/corte-c90.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$CORTE') FROM invoke.estudio ORDER BY id" > ~/conteos-antes-c90.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, estudio_id, version, revision, md5(definicion::text) FROM invoke.cuestionario ORDER BY id" > ~/cuestionarios-antes-c90.txt
wc -l ~/conteos-antes-c90.txt ~/cuestionarios-antes-c90.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT id, codigo, estado FROM invoke.estudio WHERE sustitutos_habilitados AND estado IN ('activo', 'pausado') ORDER BY id" -c \
  "SELECT count(*) FROM invoke.sesion WHERE sin_cierre AND inicio < now() - interval '1 day'" -c \
  "SELECT count(*), pg_size_pretty(pg_total_relation_size('invoke.evento')) FROM invoke.evento" -c \
  "SELECT count(*) FROM invoke.caso"
```

**Comprobá**, consulta por consulta:

1. El `echo` muestra una fecha y hora, y `wc -l` cuenta una línea por estudio y una por versión de cuestionario.
2. `0`: no hay nadie conectado. Si da más, la sala no está vacía: esperá o avisá antes de seguir (la parte D corta llamadas).
3. Los estudios en campo con sustitutos, uno por línea (o ninguna línea). Pasale la lista a investigación: en esos estudios el relevo pasa a evaluarse al cerrarse el caso apenas migres («Lo que cambia apenas se migra»).
4. `0`: no hay sesiones de más de un día sin cerrar. Si da más, no frena el despliegue: el reloj de C94 cuenta esas sesiones como «logueado» hasta la sesión siguiente del encuestador, así que el tablero de esos días puede mostrar de más. Anotá el número y pasáselo a desarrollo.
5. Cuántos eventos hay y cuánto ocupan, por ejemplo `1834201|412 MB`, y cuántos casos. Con la medición de «Cuándo y cuánto tarda», la `0044` tarda unos 0,4 s por cada 500.000 casos.

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0042_tope_global_de_llamadas.sql`, `aplicada 0043_columnas_y_tipos_de_evento.sql`, `aplicada 0044_suplentes.sql` y `aplicada 0045_reloj_e_inactividad.sql`, y termina con `accesos verificados`.

Ahora, la comparación con la foto de B2:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$(cat ~/corte-c90.txt)') FROM invoke.estudio ORDER BY id" | diff ~/conteos-antes-c90.txt - && echo "los conteos no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, estudio_id, version, revision, md5(definicion::text) FROM invoke.cuestionario ORDER BY id" | diff ~/cuestionarios-antes-c90.txt - && echo "los cuestionarios no cambiaron"
```

Y lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT string_agg(clave || '=' || valor, ' ' ORDER BY clave) FROM invoke.parametro_global" -c \
  "SELECT * FROM invoke.uso_del_tronco()" -c \
  "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'invoke' AND (table_name, column_name) IN (('estudio', 'modo_suplentes'), ('estudio', 'tolerancia_inactividad_min'), ('guia', 'de_suplentes'), ('participante_estado', 'inactivo_desde'), ('participante_estado', 'inactivo_caso'))" -c \
  "SELECT count(*) FILTER (WHERE modo_suplentes = 'uno_a_uno' AND tolerancia_inactividad_min = 5), count(*) FROM invoke.estudio" -c \
  "SELECT count(*) FILTER (WHERE de_suplentes), count(*) FROM invoke.guia" -c \
  "SELECT convalidated FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT string_agg(tgname, ' ' ORDER BY tgname) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('parametro_global_historial', 'cuota_tipos_permitidos', 'condicion_suplente_valida', 'caso_suplente_valido', 'guia_suplentes_fija', 'estudio_modo_suplentes_fijo', 'evento_suplente', 'evento_validar_suplente', 'evento_aplicar_suplente', 'evento_validar_inactividad', 'evento_inactividad_cierre')" -c \
  "SELECT string_agg(indexname, ' ' ORDER BY indexname) FROM pg_indexes WHERE schemaname = 'invoke' AND indexname IN ('caso_ranura_idx', 'caso_identificador_idx', 'caso_sustituto_idx')" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.parametro_global', 'SELECT'), has_table_privilege('invoke_app', 'invoke.parametro_global', 'UPDATE'), has_table_privilege('invoke_app', 'invoke.estudio_condicion_suplente', 'INSERT'), has_function_privilege('invoke_app', 'invoke.registrar_latido(bigint, double precision)', 'EXECUTE'), has_function_privilege('invoke_lectura', 'invoke.informe_inactividad(date, date, text, bigint[])', 'EXECUTE')" -c \
  "SELECT count(*) FROM invoke.cuestionario WHERE definicion::text ~ '\"(enunciado|oculta|avance_automatico)\"'" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo IN ('inactividad_iniciada', 'inactividad_terminada', 'suplente_activado')"
```

**Comprobá**, consulta por consulta:

1. `los conteos no cambiaron`, sin ninguna línea de `diff` antes: los disparadores nuevos no movieron ningún número.
2. `los cuestionarios no cambiaron`.
3. `max_llamadas_simultaneas=200 umbral_huerfanas_min=120`: el tope sembrado alto, que no frena nada.
4. `0|200|120|0|0|0`: en curso, tope, umbral, ignoradas por antigüedad y rechazos de la última hora del discador y manuales. El primero es `0` con la sala vacía; el cuarto puede no ser `0` si hay llamadas viejas que nunca terminaron (Observabilidad las va a mostrar en amarillo: es lo que C90 quiere que se vea).
5. `5`: las cinco columnas nuevas.
6. Dos números iguales: todos los estudios quedan en **Uno a uno** y con tolerancia de 5 minutos.
7. `0|` y la cantidad de guías: todas las guías de antes son titulares.
8. `f`: el CHECK todavía no está validado. Se valida en la parte G.
9. `caso_suplente_valido condicion_suplente_valida cuota_tipos_permitidos estudio_modo_suplentes_fijo evento_aplicar_suplente evento_inactividad_cierre evento_suplente evento_validar_inactividad evento_validar_suplente guia_suplentes_fija parametro_global_historial`.
10. `caso_identificador_idx caso_ranura_idx caso_sustituto_idx`: los dos nuevos y el de antes, que sigue.
11. `t|f|t|t|t`: la aplicación lee el tope pero no lo cambia (lo cambia `invoke.fijar_parametro_global`), escribe las condiciones de suplente y registra el latido; la lectura ve el informe.
12. `0`: ningún cuestionario usa todavía enunciados, ocultas ni avance automático (el esquema anterior no los admitía).
13. `0`: nadie escribió todavía los tipos de evento nuevos.

**Si algo falla:**

- Si la migración falla con `lock_not_available` («la migración no consiguió sus candados en 5 s», en la `0043` o la `0044`; «canceling statement due to lock timeout», en la `0045`), alguien tenía tomada una tabla más de 5 s. No cambió nada: repetí B3. Si falla tres veces seguidas, mirá quién la tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
- Si falla por otra cosa, el mensaje dice por qué. Cada migración se aplica en una transacción: la que falló se deshizo entera, las anteriores quedan y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el 1 o el 2 muestran diferencias, **no sigas**: guardá la salida del `diff` y pasásela a desarrollo. No despliegues C, D ni E. (Si alguien guardó en el editor durante la parte B, el 2 muestra esa versión con otra revisión: es eso y no la migración.)

**Volver atrás:** las migraciones no se deshacen. Lo que agregan no rompe la versión que sigue corriendo: ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes D, F, G y H la vuelven a usar. Las partes C, D y E van en otra terminal, en tu máquina, **enseguida**.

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
for ruta in parametros-globales estudios/1/cuotas/variables supervision/inactividad; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `parametros-globales 401`, `estudios/1/cuotas/variables 401` y `supervision/inactividad 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.

**Si algo falla:** si alguna ruta da `404`, repetí C1. No sigas con E hasta que dé: el editor y la administración nuevos con las Functions viejas no pueden guardar.

---

## Parte D — Cloud Run: `pacer`, `ari` y `sala`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Las imágenes

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usan tres: `pacer`, `ari` y `sala`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
for s in pacer ari sala; do
  gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/$s --include-tags --format='value(tags)' | grep -c $ETIQUETA
done
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y el `for` da tres veces `1`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí D1.

### D2. Cambiar las imágenes

`gcloud run services update` cambia la imagen y conserva cuenta, red, secretos y variables. La revisión actual de cada servicio queda anotada para «Volver atrás». **Este paso corta las llamadas en curso**, al reiniciar `ari`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
for s in pacer ari sala; do
  gcloud run services describe $s --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/$s-antes-c90.txt
done
gcloud run services update pacer --region=$REGION --image=$IMG/pacer:$ETIQUETA
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
```

**Comprobá:**

- El `for` muestra tres revisiones, una por servicio: son las de «Volver atrás».
- Los tres `update` terminan sirviendo el 100 % del tráfico.

Dos minutos después, los logs:

```bash
source ~/invoke-despliegue.env
gcloud run services logs read ari --region=$REGION --limit=30 | grep -c "conectado a ARI"
for s in pacer ari sala; do
  echo "$s: $(gcloud run services logs read $s --region=$REGION --limit=200 | grep -c 'cached plan must not change result type')"
done
gcloud run services logs read pacer --region=$REGION --limit=30
gcloud run services logs read sala --region=$REGION --limit=30
```

**Comprobá:**

- El primer número es mayor que `0`: `ari` volvió a conectarse a Asterisk.
- `pacer: 0`, `ari: 0` y `sala: 0`, o números que no crecen si repetís el `for` a los cinco minutos: los que aparezcan son de las instancias viejas, de antes del reinicio.
- Los logs de `pacer` y `sala` no muestran errores. Los puestos y la consola reconectan solos.

Y en la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT servicio, revision, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio IN ('pacer', 'ari', 'sala') ORDER BY servicio" -c \
  "SELECT invoke.salud_sistema()"
```

**Comprobá:** al menos una línea de cada servicio con su revisión nueva y `hace_s` menor que 60. La salud da `t`.

**Si algo falla:** ver «Si algo falla». Para volver a la revisión anterior de un servicio, «Volver atrás», punto 3.

---

## Parte E — Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### E1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
```

Contestá `s` solo si dice `Desplegando a: invoke-equipos`.

### E2. Comprobá

```bash
source ~/invoke-despliegue.env
for js in admin.js:tope-llamadas admin.js:x-mayusculas admin.js:x-intervenciones admin.js:g-de-suplentes admin.js:p-tolerancia_inactividad_min observabilidad.js:obs-tope estacion-reglas.js:esSinCanales estacion-reglas.js:textoInactividad acciones.js:sin_canales estacion.js:aviso-inactividad guardar.js:PRIMER_BORRADOR motor.js:ENUNCIADO editor.js:mas-enunciado editor_modelo.js:ocultasReferenciadas avance.js:debeAvanzar exportar-reglas.js:rutaExportar suplentes.js:cuentasTablero tablero.js:duracion_neta_media_s inactividad-reglas.js:inactividadDePuesto supervision.js:pintarInactividad; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:})"
done
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Veinte líneas, todas con un número mayor que `0`: administración, Observabilidad, el puesto, el editor, el motor, la consola de supervisión y los tableros están publicados.
- La línea de `DESPLIEGUE - C90 a C99 …` empieza con ✘ y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada`. Es la parte G. Si dice algo más, mirá qué: una imagen o una marca que falta es una parte que no quedó.

**Que recarguen todos.** Fuera de horario, los puestos están cerrados y abren con la versión nueva. Igual:

- **A supervisión:** que recargue la consola y los tableros (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y que al empezar el turno la sala recargue cada puesto que haya quedado abierto. Hasta que todos recargaron, ningún cuestionario con enunciados, ocultas ni avance automático («Cuándo y cuánto tarda»).
- **A administración e investigación:** que recarguen sus pantallas y el editor. **A investigación, además:**
  - Hay **+ Enunciado**, **Oculta** y **Avance automático** (ver «Editor de cuestionario» en `docs/manual.md`), y **Guardar** se apaga cuando no hay cambios.
  - **No publiquen un cuestionario que use cualquiera de las tres cosas hasta que la sala confirme que recargó.**
  - En los estudios con sustitutos, el relevo se evalúa ahora al cerrarse el caso.

**Si algo falla:** si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o repetí E1.

---

## Parte F — Bajar el tope de 200 a 30

**Dónde:** el navegador del administrador.

1. **Administración → Observabilidad**. En el bloque de telefonía, **Llamadas en curso / tope** dice `0 / 200` (o las que haya en curso, sobre 200). **Ignoradas por antigüedad (más de 120 min)** y **Rechazadas por el tope (última hora)** dicen cuántas hay; los rechazos, `0 · 0`.
2. **Administración → Telefonía**. Arriba está la tarjeta **Llamadas simultáneas**: **Tope** dice `200` y al lado «En curso ahora: 0 / 200».
3. Escribí `30` en **Tope** y tocá **Guardar**. Sale «Guardado. Rige desde la próxima llamada, sin reiniciar nada.», la tarjeta dice «En curso ahora: 0 / 30 · último cambio: …» con tu nombre, y en **Historial** aparece la línea «Llamadas simultáneas: 200 → 30».
4. Volvé a **Observabilidad**: **Llamadas en curso / tope** dice `0 / 30`.

**Comprobá**, en la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT valor, modificado_por FROM invoke.parametro_global WHERE clave = 'max_llamadas_simultaneas'" -c \
  "SELECT antes, despues, autor FROM invoke.parametro_global_cambio WHERE clave = 'max_llamadas_simultaneas' ORDER BY id DESC LIMIT 1"
```

Las dos líneas dicen `30` con el uid del administrador, y la segunda `200|30|` con el mismo uid.

**Si algo falla:** si **Telefonía** no muestra la tarjeta o al guardar sale «no encontrado», es Functions viejo: repetí C1. Si no hay forma de entrar a la administración, se puede hacer desde la VM, con el uid del administrador (Firebase → Authentication) en lugar de `UID_DEL_ADMINISTRADOR`:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c "BEGIN" -c "SELECT set_config('invoke.autor', 'UID_DEL_ADMINISTRADOR', true)" -c "SELECT clave, valor FROM invoke.fijar_parametro_global('max_llamadas_simultaneas', 30)" -c "COMMIT"
```

**De paso, el N del piloto.** La especificación de C90 recomienda, aunque no es código, bajar el **N máximo** a 2,0 en los estudios del piloto (**Parámetros** de cada estudio): el tope evita que se sature el tronco y un N bien puesto evita que el discador choque contra él en cada ráfaga. Decidilo con investigación.

**Volver atrás:** el mismo campo, con `200`. Rige desde la próxima llamada.

---

## Parte G — Validar el CHECK de `invoke.evento`

**Dónde:** la terminal de la VM, **fuera de horario**. Va a mano, por `psql` y con el nombre de la restricción: no lo hagas con un script que valide todo lo que esté `NOT VALID`, porque `telefono_discable` queda así a propósito (DI-44).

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
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo (unos 0,2 s por millón de eventos, B2).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** la línea de `DESPLIEGUE - C90 a C99 …` empieza con ✔ y dice `(+ a mano: el tope bajado de 200 a 30 …)`: es la parte F, que ya hiciste.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_base_validar_el_check_no_encuentra_nada_viejo`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte H — Prueba

**Dónde:** los navegadores de la parte «Qué necesitás» y la terminal de la VM. Usa llamadas de prueba: hacela fuera de horario o con la sala sin llamadas reales. Cada pedido dice qué cambiás y cómo dejarlo como estaba.

### C90. El tope

Con el tope en 1 se prueba el rechazo sin necesitar 30 llamadas. **Mientras dure, ninguna otra llamada puede salir**: hacelo con la sala vacía y volvé a 30 al terminar.

1. **Administración → Telefonía → Llamadas simultáneas**: **Tope** `1`, **Guardar**.
2. Ana, en «Prueba A»: **Pedir caso** y **Llamar**. Que atienda alguien del equipo y no corte.
3. Beto: **Pedir caso** y **Llamar**. El puesto dice «No hay canales libres en este momento: todas las líneas están ocupadas. Volvé a intentar en unos segundos.» y el caso **sigue en su pantalla**, sin intento ni disposición.
4. **Observabilidad**: **Llamadas en curso / tope** `1 / 1` y **Rechazadas por el tope (última hora)** `0 · 1` (automático · manual).
5. Ana corta y clasifica. Beto toca **Llamar** otra vez, sin recargar: sale. Que corte y clasifique.
6. **Tope** `30`, **Guardar**. El **Historial** muestra los tres cambios.

**Comprobá**, en la VM: el rechazo quedó contado, pero no como hecho del caso.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT origen, camino, en_curso, tope FROM invoke.rechazo_por_tope ORDER BY en DESC LIMIT 1" -c \
  "SELECT valor FROM invoke.parametro_global WHERE clave = 'max_llamadas_simultaneas'"
```

La primera línea dice `manual|llamar|1|1` y la segunda `30`.

### C91. Enunciados

1. Inés, en el editor del cuestionario de «Prueba A»: en una pantalla, **+ Enunciado**. Aparece el panel **Enunciado E1**; escribí un texto («Ahora le voy a leer unas frases»). La vista previa lo muestra sin número ni lugar para responder.
2. En otra pantalla, armá **Mostrar solo si** en una pregunta: E1 **no aparece** entre las preguntas que se pueden elegir.
3. **Simular**: la duración estimada sube con las palabras del enunciado.

No guardes todavía: C97 y C98 siguen con este borrador.

### C97. Guardar, solo con cambios

1. Con los cambios de C91, **Guardar** está prendido. Tocalo: pasa a «Guardando…» y se apaga. Al pasar el mouse dice «No hay cambios para guardar».
2. Cambiá una palabra del enunciado: **Guardar** se prende. Deshacé con **↶ Deshacer** (o Ctrl+Z fuera del campo): se apaga otra vez.

### C98. Pregunta oculta

1. Elegí una pregunta que alguna condición use y marcá **Oculta: no se le muestra al encuestador (C98)**. Al pie del formulario dice «Todavía no entra al borrador: … está oculta y la usan: …», con quién la usa: el cambio no entra al borrador. Desmarcala.
2. Elegí una pregunta que nada use y marcala **Oculta**. En la estructura queda atenuada con la marca **oculta**, y la vista previa no la muestra.
3. **Guardar**. Con eso, el borrador tiene un enunciado y una oculta: **no lo publiques hasta que la sala haya recargado** («Cuándo y cuánto tarda»). Si ya recargó, publicalo: lo usan C94 y C96.

### C95. Avance automático

1. En una pantalla con una sola pregunta **simple**, marcá **Avance automático: responder pasa a la siguiente (C95)**.
2. En la vista previa, elegí una opción: pasa sola a la siguiente pantalla.
3. Agregale a esa pantalla otra pregunta: la casilla se apaga y avisa «Pantalla …: se apagó el avance automático: tiene que tener una sola pregunta (los enunciados no cuentan)». Deshacé.

### C92, C94 y C96. La exportación

1. **Administración → Exportar**, con «Prueba A» elegido. Marcá **Respuestas abiertas en mayúscula, sin tildes (la Ñ se conserva)** y bajá **CSV**.
2. En el archivo, las respuestas de la pregunta de texto están en mayúscula y sin tildes («José» sale «JOSE», «Muñoz» sale «MUÑOZ»). Los nombres de las variables y las etiquetas no cambiaron, y la columna `duracion_neta_s` trae los segundos que los encuestadores tuvieron cada caso (vacío, no cero, en un caso que nadie trabajó: se ve marcando **Incluir casos no completos**). Para los casos de antes de hoy no hay inactividad registrada: su neta es todo el tiempo asignado.
3. Desmarcá mayúsculas, marcá **Agregar el archivo de intervenciones…** y bajá **Excel**: baja un `.zip` con el archivo de siempre y `…_intervenciones.xlsx`, con una fila por caso y encuestador (`caso_id`, `identificador`, `participante_id`, `encuestador`, `preguntas_respondidas`, `primera_respuesta`, `ultima_respuesta`, `duracion_neta_s`). Un encuestador que no respondió ninguna pregunta del caso no tiene fila.

### C99. Inactividad

1. **Administración → Parámetros** de «Prueba A», tarjeta **Estudio y muestra**: **Tolerancia de inactividad (min)** `1`. Guardá.
2. Ana: **Pedir caso** y no toques nada, sin llamar. Entre uno y dos minutos después aparece el aviso «Pasaron 1 minuto sin actividad con el caso abierto y el puesto quedó en pausa. El caso sigue siendo tuyo: tocá cualquier cosa (mouse o teclado) para seguir.», y arriba **En pausa por inactividad**. El caso sigue en su pantalla.
3. El supervisor, en la consola de supervisión, **Sala**: la card de Ana dice «Inactivo hace mm:ss (desde hh:mm)» y la cabecera «1 inactivo ahora». El filtro **Inactividad → inactivo ahora** la deja sola.
4. Ana mueve el mouse: el aviso se va y vuelve a como estaba. La card pasa a «inactivo hoy mm:ss · 1 tramo».
5. Supervisión → **Inactividad**: **Desde** y **Hasta** hoy, **Estudios** «Prueba A». La vista previa trae la fila de Ana con su tiempo inactivo y 1 tramo. **Descargar Excel** baja el mismo informe.
6. Tablero → **Sala**: la tarjeta **Tiempo asignado e inactividad** muestra a Ana, y arriba «Duración neta media por caso del estudio: …».
7. Volvé la tolerancia a `5`.

**Comprobá**, en la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, count(*) FROM invoke.evento WHERE tipo IN ('inactividad_iniciada', 'inactividad_terminada') AND ocurrido_en > now() - interval '1 hour' GROUP BY tipo ORDER BY tipo" -c \
  "SELECT count(*) FROM invoke.participante_estado WHERE inactivo_desde IS NOT NULL"
```

Una línea `inactividad_iniciada|1` y otra `inactividad_terminada|1` (dos hechos por tramo, no uno por latido; si en la última hora otro puesto también quedó quieto con un caso, los dos números son mayores, pero iguales), y `0`: no queda ningún tramo abierto.

### C93. Suplentes

1. **Administración → Estudios → Nuevo estudio**: «Prueba S». En **Parámetros**, tarjeta **Estudio y muestra**, prendé **Usa grupos de sustitutos**; **Modo de suplentes**: **Uno a uno (la ranura del titular)**. Aparece la tarjeta **Cuándo se pasa a suplente**: en **4 Rechazada** dice «Según el diccionario (sí)». Asigná a Ana, cargá el cuestionario de prueba y guardá.
2. **Muestra → Cargar guía**: una guía titular con un caso, identificador `T1` y el teléfono de alguien del equipo.
3. Otra guía, ahora con **Es una guía de suplentes (reserva)** marcada, con dos filas, cada una con el teléfono de otra persona del equipo (no el de `T1`: un teléfono repetido en el estudio se rechaza): identificador `S1`, `sustituto` = `T1`, `grupo_sustituto` = `1`; e identificador `S2`, `sustituto` = `NO-EXISTE`, `grupo_sustituto` = `1`. La carga es fila por fila: entra `S1` y el resumen dice «1 línea rechazada», con «línea 3: la ranura «NO-EXISTE» no corresponde a ningún titular del estudio». No la cargues de nuevo: `S1` ya quedó. En la lista de guías, la reserva lleva «suplentes · 1 sin usar».
4. Activá el estudio. Ana pide caso: recibe `T1`, **nunca** `S1`. Llamá, calificá **4 Contesta** y después **Rechazada**.
5. **Parámetros**: **Modo de suplentes** está apagado y dice «Quedó fijo con la primera llamada (…): el modo no se cambia con el estudio empezado.»
6. Tablero → **Muestra y cuotas**, «Prueba S»: el bloque **Suplentes** dice **Reemplazos pedidos** 1, **Cubiertos** 1, **No cubiertos** 0 y **Suplentes sin usar** 0. Ana pide caso: recibe `S1`.
7. Cerrá «Prueba S» (**Parámetros → Cerrar**).

**Comprobá**, en la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT e.datos->>'modo', c.identificador, s.identificador FROM invoke.evento e JOIN invoke.caso c ON c.id = e.caso_id LEFT JOIN invoke.caso s ON s.id = (e.datos->>'entrante')::bigint WHERE e.tipo = 'suplente_activado' ORDER BY e.id DESC LIMIT 1"
```

Una línea `uno_a_uno|T1|S1`: el relevo quedó como hecho, con el caso que cayó, el que entró y el modo.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. No sigas sin copia |
| B2: hay gente conectada | La sala no está vacía: la parte D corta llamadas. Esperá o avisá |
| B3: `lock_not_available` | Alguien tuvo una tabla tomada más de 5 s. No cambió nada: repetí B3 (ver B3, «Si algo falla») |
| B3: la migración falla por otra cosa | El mensaje dice por qué. La migración que falló se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: «los conteos no cambiaron» o «los cuestionarios no cambiaron» no aparece | Un disparador nuevo movió algo. No despliegues C, D ni E; pasale el `diff` a desarrollo |
| Entre B y D: `cached plan must not change result type` en `pacer`, `sala` o Functions | **Es esperable** hasta que cada uno se reinicia (C y D). **No vuelvas atrás**: seguí con C y D |
| D2: el error de planes cacheados sigue creciendo cinco minutos después del `update` | Forzá conexiones nuevas con una revisión de la misma imagen: `gcloud run services update SERVICIO --region=$REGION --update-env-vars=INVOKE_RENOVADO=c90`, con `pacer`, `ari` o `sala` en lugar de `SERVICIO` |
| D2: `ari` no dice `conectado a ARI` | Mirá su log entero: `gcloud run services logs read ari --region=$REGION --limit=100`. Si no se conecta, volvé a su revisión anterior («Volver atrás», punto 3) y avisá: sin `ari` no sale ninguna llamada |
| D2: algún servicio no late | Mirá su log. Volvé a su revisión anterior («Volver atrás», punto 3) |
| E2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí E1 |
| E2: la línea de C90 a C99 dice que falta una imagen | Ese `update` de D2 no quedó: repetilo |
| F: **Telefonía** no muestra **Llamadas simultáneas**, o al guardar dice «no encontrado» | Functions viejo: repetí C1 |
| F: «Poné un número entero, 1 o más.» | El tope es un entero positivo: la base no acepta 0 ni negativos |
| Después de F, el discador casi no saca llamadas y **Ignoradas por antigüedad** no es 0 | Llamadas que nunca terminaron (por ejemplo, porque `ari` se cayó en medio) cuentan para el tope durante 120 minutos. Bajá un rato **Avanzado: llamadas huérfanas → Minutos** (mínimo 10), o subí el tope, y avisale a desarrollo |
| Después de F, los encuestadores ven seguido «No hay canales libres…» | Mirá **Rechazadas por el tope (última hora)**: si el manual crece, el discador se está comiendo los canales. Bajá el **N máximo** de los estudios en predictivo (parte F) |
| H, C90: el puesto dice otro error en lugar de «No hay canales libres…» | Hosting viejo en ese puesto: recargá forzando |
| H, C91 o C98: la vista previa o un puesto muestra la pregunta oculta, o pide respuesta en el enunciado | Hosting viejo en ese navegador: recargá forzando. Hasta que recarguen todos, no publiques con enunciados u ocultas |
| H, C98: no deja ocultar una pregunta | Es lo pedido: alguien la usa. El aviso dice quién; sacá esa referencia primero |
| H, C99: el aviso no aparece | Mirá que el caso esté abierto y sin llamada, y que pasó la tolerancia más un latido (30 s). Si no aparece nunca, `sala` sigue en la imagen anterior: repetí D2 |
| H, C93: «una guía con casos no cambia de titular a suplentes ni al revés» | La marca de reserva va al cargar la guía, no después. Cargala de nuevo, marcada |
| H, C93: el relevo no entra al rechazar | Mirá **Cuándo se pasa a suplente**: si **4 Rechazada** dice «No, en este estudio», no levanta suplente. Y el modo: en **Uno a uno**, la columna `sustituto` del suplente tiene que traer el identificador del titular |
| G: `lock timeout` o una fila que viola el CHECK | Ver G, «Si algo falla» |

## Volver atrás

En orden inverso al despliegue. Los pasos 1 y 2 alcanzan para casi todo, no cortan nada y tardan segundos.

1. **El tope, a 200.** **Administración → Telefonía → Llamadas simultáneas**: **Tope** `200`, **Guardar** (o el comando de la parte F, con `200`). Rige desde la próxima llamada. Con 200 el tope no frena nada.
2. **La inactividad, apagada.** En **Parámetros** de cada estudio, **Tolerancia de inactividad (min)** `60`: el máximo. Un puesto quieto con un caso tarda una hora en recibir el aviso, y antes lo cierra C16 a los 20 minutos. Se puede hacer estudio por estudio y rige para los tramos que empiezan después.
3. **Cloud Run.** En tu máquina, con las revisiones de D2. **Volver `ari` corta las llamadas en curso**: si no hace falta, no lo vuelvas (su código no cambió).

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(cat ~/sala-antes-c90.txt)=100
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-c90.txt)=100
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(cat ~/ari-antes-c90.txt)=100
   ```

   **Comprobá:** cada uno termina con la revisión anterior sirviendo el 100 % del tráfico. Las revisiones anteriores arrancan con conexiones nuevas: no tienen planes cacheados de antes de la migración. Con la `sala` anterior, la base deja de detectar inactividad (nadie llama a `invoke.registrar_latido()`); un puesto que haya quedado en pausa automática sale como de cualquier pausa. Con el `pacer` anterior, el discador no descuenta el tope: dejalo en 200 (punto 1).
4. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Que recarguen todos: un puesto con el `motor.js` nuevo y Functions viejo, no; al revés, sí.
5. **Functions.** **Antes**, mirá que ningún cuestionario ni link de prueba use lo nuevo: el esquema anterior rechaza esas definiciones, y no se podrían guardar, publicar ni terminar sus entrevistas. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT c.estudio_id, c.version, c.publicado_en IS NOT NULL FROM invoke.cuestionario c WHERE c.definicion::text ~ '\"(enunciado|oculta|avance_automatico)\"' ORDER BY 1, 2" -c \
     "SELECT count(*) FROM invoke.link_prueba WHERE definicion::text ~ '\"(enunciado|oculta|avance_automatico)\"'"
   ```

   **Comprobá:** ninguna línea en la primera consulta y `0` en la segunda. Si hay alguna, **no vuelvas Functions atrás** sin hablar con investigación: un cuestionario publicado con esos campos se reemplaza publicando una versión sin ellos. Después, en tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/parametros-globales` da `404`.
6. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c90.commit)`.

**Las migraciones no se deshacen.** Lo que dejan puede quedar con la versión anterior:

- **`0042`.** El tope sigue en la base y lo hace cumplir el disparador de discado, que conserva las reglas de C64. En 200 no frena nada, así que ninguna versión anterior ve un rechazo. Las tablas de parámetros y de rechazos quedan y no las lee nadie.
- **`0043`.** Columnas con valor por defecto que la versión anterior no lee, y un CHECK con tres tipos más que la versión anterior no escribe. Validado o no, no molesta.
- **`0044`.** **El relevo nuevo sigue rigiendo**: vive en la base. En los estudios con sustitutos, el relevo se evalúa al cerrarse el caso y queda como `suplente_activado`; los suplentes de la misma guía siguen por guía y ranura, como antes. Las Functions anteriores no mandan `de_suplentes`, así que toda guía que carguen es titular y la validación de la reserva no se aplica.
- **`0045`.** Sin la `sala` nueva nadie abre tramos de inactividad, y el reloj de la duración neta queda sin uso. `invoke.sesiones_vencidas()` sigue con la opción B: una sesión que vence con un tramo abierto se cierra a la hora del último latido; sin tramos abiertos, cierra igual que antes.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: el tope (con el valor que tenga), el relevo de suplentes al cerrarse el caso, y que los eventos de antes no cambian.
