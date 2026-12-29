# Desplegar C100: recálculo de casos al cambiar reintentos, franjas, topes y cuota — INVOKE 2

Dec 28, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md`. Los pasos se siguen en orden. Lo que trae:

- **R100.1. Qué dispara un recálculo.** Guardar un cambio en la espera, la ventana o el tope de una disposición, en el tope por caso o por franja, en las franjas (alta, baja, horario o nombre), en el **Control de franjas**, en la zona horaria o en una cuota de entrevista (objetivo, porcentaje, condición, activa, alta o baja) recalcula todos los casos del estudio. También el objetivo de completas, si hay cuotas de entrevista por porcentaje, y una corrección que baja las logradas de una cuota de entrevista. Cada recálculo deja `recalculo_iniciado` con quién lo pidió y qué cambió. Una cuota de pool no recalcula. Un estudio pausado recalcula; uno cerrado, no. Si llega otro cambio mientras corre, gana el último.
- **R100.2. Aviso antes de guardar.** Si algún caso cambia, la pantalla muestra «Este cambio recalcula los casos del estudio», con cuántos se reprograman, se cierran (por cada tope), se reabren (por tope y por Fuera de Cuota), salen de la pantalla de un encuestador y no se reabren porque ya activaron un suplente. **Volver** no guarda nada; **Guardar y recalcular** guarda. Lo calcula la base con la misma función que el recálculo, sin escribir nada.
- **R100.3 y R100.4. El recálculo.** Corre en segundo plano en el trabajo `descargas`, en tandas de 500 casos por transacción, mientras el pool y el discador siguen entregando. Por cada caso que cambia deja un `caso_recalculado` con la acción y los valores, y al final un `recalculo_terminado` con los totales y la duración. La ficha del caso muestra «Recalculado por cambio de configuración de …».
- **R100.5. Las franjas se cambian con el estudio en campo.** Cada llamada guarda la franja en que se hizo: el tablero, el CDR y la tasa de contacto del discador no se mueven. Para el tope por franja, los intentos se vuelven a contar por la hora de cada llamada con las franjas nuevas.
- **R100.6. El puesto.** Si un recálculo deja cerrado, o con su próximo intento más tarde, el caso que un encuestador tiene en pantalla sin llamar, el puesto avisa «Este caso ya no corresponde llamarlo: …» y pide el siguiente. La base rechaza discar un caso que ya no corresponde, aunque el puesto lo siga mostrando.
- **R100.7. Los Fuera de Cuota vuelven.** Cuando una cuota de entrevista deja de estar llena, los casos cerrados como **Fuera de Cuota** por esa cuota vuelven al pool, y la entrevista empieza de cero.
- **R100.8. Control de franjas.** Una casilla por estudio, prendida en todos. Apagada, el reintento solo respeta la espera.
- **P1.** Junto a **Guardar**, «Recalculando: N de M casos» y «Recalculado el … por …: X reprogramados, Y cerrados, Z reabiertos». En **Observabilidad**, el bloque **Recálculos de casos**, con **Reintentar** en el que falló.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión. Lo único que se hace aparte, una sola vez, es la parte G de esta guía (validar el CHECK de `invoke.evento`).

La guía supone aplicado C102 y C103 (`docs/DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md`), es decir, la base en la migración `0047` y su CHECK validado.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base, antes de migrar | La tabla `invoke.evento_franja_previa`, armada y llenada en la parte B2 por tandas, sin frenar la sala. Guarda la franja de cada evento anterior a C100 de los cuatro tipos que el tablero ubica en una franja (`llamada_originada`, `llamada_descartada`, `caso_asignado` y `disposicion_encuesta`). El log no se reescribe (ADR-002): la franja de lo anterior va aparte, calculada con las franjas de hoy, que son las de siempre porque hasta C100 no se podían cambiar (DI-239) |
| Base | Una migración, `0048_recalculo_de_casos.sql`:<ul><li>**Franjas** (R100.5 y R100.8): se va el disparador `franja_congelada`; la columna `estudio.control_franjas`, prendida en todos los estudios; el disparador `evento_franja`, que guarda `datos.franja` en cada evento nuevo de esos cuatro tipos; completa `evento_franja_previa` con lo que falte (**con más de un millón de eventos falla si B2 no se hizo**). La vista `llamada` suma la columna `franja`, y `cdr_compat`, `tasa_contacto_observada` y el tablero leen la franja guardada. `calcular_proximo_intento` mira el control de franjas y recuenta los intentos por franja en cada disposición de teléfono.</li><li>**El recálculo** (R100.1 a R100.4): la cola `invoke.recalculo`, la tabla `invoke.evento_resultado` (lo que dejó cada disposición, para reconstruir sin depender de la configuración de hoy), el núcleo `recalculo_objetivos`, el aviso (`aviso_recalculo`), las tandas (`recalcular_tanda`) y los disparadores que anotan cada cambio de configuración en `regla_reintento`, `franja`, `cuota` y `estudio`.</li><li>**El puesto** (R100.6): el disparador `evento_validar_caso_elegible` sobre `llamada_originada` y la tabla `invoke.discado_rechazado`.</li><li>**Cuotas** (R100.7): la 6 Fuera de Cuota guarda las cuotas que la sacaron; el disparador `evento_logradas_recalculo`.</li><li>**24 GRANT nuevos** (22 a `invoke_app` y 2 a `invoke_lectura`), ya en `db/accesos_esperados.txt`.</li><li>Al final, el CHECK `evento_tipo_check` de `invoke.evento` con los tres tipos nuevos (`recalculo_iniciado`, `caso_recalculado` y `recalculo_terminado`). **Queda `NOT VALID`**: no recorre la tabla, y se valida en la parte G.</li></ul>La migración **no recalcula ni cambia ningún caso**, respuesta, cuota ni reporte: el primer recálculo de cada estudio llega con su primer cambio de configuración |
| Cloud Run | Se construyen las cuatro imágenes y se despliegan dos, más una revisión:<ul><li>`sala`, **imagen nueva**: empuja al puesto el `caso_liberado` del recálculo (`services/sala/main.py`) y la ficha del caso trae sus recálculos. Además lee `invoke.estudio` con `SELECT *`: su revisión nueva abre conexiones nuevas, sin planes de antes de la columna nueva.</li><li>`pacer`, **revisión nueva de la misma imagen** (`--update-env-vars=INVOKE_RENOVADO=c100`): su código no cambia (`invoke/dominio/pacer`, `latidos`, `sesiones`), pero lee `invoke.estudio` con `SELECT *` y llama a `tasa_contacto_observada` y a `reservar_casos_pacer`, que la `0048` reemplaza. Sin reiniciarlo, sus conexiones abiertas tiran `cached plan must not change result type`.</li><li>`descargas` (el trabajo), **imagen nueva**: vacía la cola de recálculos antes y después de las descargas, una tanda por transacción. Ya no exige `DESCARGAS_BUCKET` para arrancar (lo lee recién en la primera descarga), y su latido suma `recalculos`.</li><li>`ari`, **no**: de `invoke/` carga `db`, `config`, `latidos` y `dominio/telefonia`, que no cambian, y lee `invoke.llamada` y `invoke.estudio` nombrando las columnas, así que la columna nueva no le cambia el resultado.</li></ul>`ari` no se reinicia: **no se corta ninguna llamada**. Reiniciar `sala` y `pacer` no corta llamadas: los puestos y la consola reconectan solos |
| Functions | Rutas nuevas:<ul><li>`POST /api/estudios/{id}/recalculo/consecuencias` (administración): el aviso, con el mismo cuerpo que el guardado de Parámetros. No escribe.</li><li>`GET /api/estudios/{id}/recalculo` (gestión): el último recálculo, para la línea de estado. Si está trabado, relanza el trabajo.</li><li>`POST /api/estudios/{id}/cuotas/consecuencias` (administración): el aviso de una cuota (crear, editar o borrar).</li><li>`POST /api/recalculos/{id}/reintentar` (administración): **Reintentar**, solo un recálculo fallido vigente.</li></ul>Cambian: guardar Parámetros y crear, editar o borrar una cuota lanzan el trabajo `descargas` después de guardar, si hay un recálculo; las cuotas dejan `estudio_modificado` con quién y qué (DI-244), y borrar una que no existe da `404`. Las correcciones de la supervisión (C60, estado extendido, cierre de un no discable) lanzan el trabajo si bajaron las logradas. **Llamar** y el disparo automático responden `409` «Este caso ya no corresponde llamarlo: …» si la base rechaza el caso, y `GET /api/estacion/caso` dice por qué se fue el caso de la pantalla. Observabilidad trae el bloque de recálculos |
| Hosting | En Administración:<ul><li>**Parámetros**: las franjas se editan siempre, con el aviso de que se cambian en campo; la casilla **Control de franjas** con su leyenda; el aviso del recálculo antes de guardar; la línea de estado junto a **Guardar** (`admin.js`, `franjas.js` y `recalculo-reglas.js`).</li><li>**Cuotas**: el mismo aviso al crear, editar y borrar.</li><li>**Observabilidad**: el bloque **Recálculos de casos** con **Reintentar** (`observabilidad.js`).</li></ul>En el puesto, el aviso «Este caso ya no corresponde llamarlo: …» y el pedido del siguiente (`estacion.js` y `estacion-reglas.js`). En la consola, la línea del recálculo en la ficha del caso (`supervision.js`) |

No cambia nada del PBX, de los Dockerfile, de `requirements.txt`, de las variables de Functions, de los secretos ni de `web/js/config.js`. El trabajo `descargas` conserva sus variables: `DESCARGAS_BUCKET` sigue haciendo falta para las descargas.

## Cuándo y cuánto tarda

**No corta llamadas. Hacé las partes B a F, y la G, fuera de horario de campo.** Hay tres razones:

- **La migración frena la sala mientras dura.** Toma `invoke.evento` en modo exclusivo (los `INSERT` de eventos del puesto, `ari` y el `pacer` **esperan**: no fallan ni se pierden) y también `invoke.estudio` y `invoke.franja`, que lee casi todo. Con B2 hecha, dura poco (ver abajo).
- **Entre la migración y los reinicios, lo viejo puede fallar.** La `0048` agrega una columna a `invoke.estudio` y reemplaza funciones y vistas que la sala, el `pacer` y Functions tienen preparadas: hasta que se reinician (partes C y E), sus logs pueden mostrar `cached plan must not change result type` y alguna pantalla puede dar error. **Es esperable** y lo cura el reinicio. Por eso C, D, E y F van **enseguida** de B, en la misma ventana. `descargas` no lo sufre: abre conexiones nuevas en cada ejecución.
- **El `VALIDATE CONSTRAINT` de la parte G** recorre la tabla entera, como en C90 a C99, C101 y C102 y C103.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la copia de la base | No | 10 minutos |
| B | VM `pbx`: la foto de antes, la franja de lo anterior y migrar a `0048` | No. Mientras se aplica la migración, los eventos esperan | 20 minutos |
| C | Cloud Run: `sala` (imagen nueva) y `pacer` (revisión nueva) | No. Los puestos reconectan solos | 15 minutos |
| D | El trabajo `descargas` | No | 5 minutos |
| E | Functions | No | 5 minutos |
| F | Hosting | No. Los puestos tienen que recargar | 5 minutos |
| G | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| H | Prueba de cada criterio en un estudio de prueba y la medición de 20.000 casos | Usa llamadas de prueba | 90 minutos |

**Cuánto tarda B2.** B2 llena `evento_franja_previa` por tandas de 200.000 eventos, cada una en su transacción: no frena a nadie. En una base descartable con PostgreSQL 16, 1.070.000 eventos de los cuatro tipos tardaron 7,9 s y la tabla quedó en 60 MB. En Cloud SQL contá algo más.

**Cuánto frena la migración.** Los candados son los de la `0046` y la `0047`. Arranca con `lock_timeout` de 5 s, toma `invoke.evento` esperándolo y después `invoke.estudio`, `invoke.franja`, `invoke.regla_reintento` e `invoke.cuota` sin esperar: si alguna está ocupada, suelta todo y reintenta cada 50 ms. Con B2 hecha, lo que tarda con los candados tomados es:

- completar `evento_franja_previa` con los eventos que llegaron entre B2 y B3 (fuera de horario, casi ninguno);
- agregar la columna `control_franjas`, que con un valor por defecto constante no reescribe la tabla;
- el CHECK de `invoke.evento`, que entra `NOT VALID` y no la recorre;
- lo demás: funciones, disparadores y tres tablas vacías.

En la misma base descartable, con B2 hecha y 1.000 eventos llegados después, migrar y verificar los accesos tardó 1,1 s. Si en 5 s no consigue los candados, **falla limpio** con `lock_not_available`, sin haber cambiado nada, y alcanza con repetir B3. **Sin B2, en una base de más de un millón de eventos, la `0048` no se aplica**: falla con «falta invoke.evento_franja_previa…» sin cambiar nada. Con menos, la llena ella misma con los candados tomados, unos 5 s por millón de eventos de los cuatro tipos: B2 conviene igual.

**Cuánto tarda un recálculo.** Medido con `scripts/medir_recalculo.py` en una base descartable con PostgreSQL 16: un estudio de 20.000 casos a mitad de campo (unas 64.000 disposiciones), con el tope por caso de 8 a 5 y la espera de «6 No contesta» de 120 a 240. El aviso tardó 4,0 s (el pedido pide menos de 10 s) y la corrida completa 9,7 s, en 35 tandas confirmadas una por una (el pedido pide menos de 5 minutos). A eso se suma el arranque del trabajo `descargas`, de 10 a 60 s. La parte H lo mide en Cloud SQL.

**El orden es obligatorio: C102 y C103 aplicado → copia → foto (B1) → franja de lo anterior (B2) → migración (B3) → `sala` y `pacer` (C) → trabajo `descargas` (D) → Functions (E) → Hosting (F) → `VALIDATE` (G).**

- **B2 antes que la migración.** Llenar la tabla adentro de la migración frenaría los eventos mientras dura. Y tiene que ser **antes**: hasta B3 las franjas siguen congeladas, así que la franja de hoy es la de cada llamada.
- **La base antes que el código.** Todo lo nuevo usa lo que agrega la `0048`. Lo viejo anda con la base nueva: la base hace cumplir sola el disparo, la elegibilidad y la franja guardada.
- **`sala` y `pacer` enseguida de la migración**, por los planes cacheados.
- **El trabajo `descargas` antes que Functions.** Las Functions nuevas lanzan el trabajo después de cada guardado que deja un recálculo. Un trabajo viejo no los toma: quedarían pendientes. El trabajo nuevo arma también todas las descargas de antes.
- **Functions antes que Hosting.** La pantalla nueva llama a rutas que las Functions viejas no tienen (`404`).
- **Hosting enseguida de Functions.** Con Functions nuevo y la pantalla vieja, guardar Parámetros recalcula **sin mostrar el aviso** (lo hace cumplir la base). Hasta que recarguen, que la administración no cambie configuración.
- **El `VALIDATE` al final (G)**, fuera de horario y por `psql`, a mano y con el nombre de la restricción. **No uses un script genérico que valide todo lo que esté `NOT VALID`**: `telefono_discable` queda así **a propósito** (DI-44). Desde B3 hasta G, las líneas de C90 a C99, de C101, de C102 y C103 y de esta guía en el verificador dan ✘, porque miran el mismo `evento_tipo_check`, que la `0048` reemplaza. Es esperable.

**Lo que cambia para la sala apenas está desplegado:**

- En **Parámetros**, las franjas se pueden editar aunque el estudio ya llamó, y aparece **Control de franjas**, prendido. Nada cambia hasta que alguien guarda un cambio.
- **El primer cambio de configuración de cada estudio recalcula todos sus casos con la configuración de ese momento.** Además de lo que cambió, puede reabrir casos que hoy quedaron cerrados de más: cerrados por un tope que después se subió, o Fuera de Cuota de una cuota que ya no está llena. El aviso lo muestra antes de guardar, y B4 dice cuántos hay hoy en cada estudio.
- Un encuestador con un caso en pantalla puede recibir «Este caso ya no corresponde llamarlo: …» después de un cambio de configuración.
- Lo hecho hasta ahora no cambia: los reportes de las llamadas pasadas dan lo mismo (B3 lo comprueba).

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` (define `PROYECTO`, `REGION` y `ZONA`) y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo** para B a G.
- Para la parte H:
  - un usuario **administrador** (abajo, Adm), un **supervisor** (abajo, Sup), una **investigadora** (abajo, Inés) y **una encuestadora de prueba** (abajo, Ana), cada uno en su navegador;
  - **dos teléfonos de gente del equipo** para las llamadas de prueba (abajo, el teléfono A y el teléfono B).
  - El estudio de prueba lo armás en H1.

**C102 y C103 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- La línea de `DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md` empieza con ✔.
- La de `DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md` empieza con ✘: es lo que falta.
- Si C102 y C103 tiene ✘, aplicá antes esa guía. Si lo único que le falta es `restricción evento_tipo_check de invoke.evento validada`, hacé primero su parte F, que tarda 5 minutos. Así la parte G de esta guía parte de un CHECK validado.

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
ls web/js/config.js db/migrations/0048_recalculo_de_casos.sql invoke/servicios/recalculo.py web/js/recalculo-reglas.js scripts/medir_recalculo.py
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los cinco archivos sin error y el segundo dice `0048_recalculo_de_casos.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de tocarla, una copia a mano con nombre:

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C100"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C100` y su estado es `SUCCESSFUL`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0048_recalculo_de_casos.sql && echo "la versión trae C100"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c100.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C100`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, los Dockerfile de Cloud Run ni las dependencias.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

Ahora, la foto. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`. Las consultas dicen dónde está la base, cuántos eventos hay (B2 y la migración tardan según eso), cómo están los casos de los estudios no cerrados y si hay transacciones viejas abiertas:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT reltuples::bigint FROM pg_class WHERE oid = 'invoke.evento'::regclass" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta')" -c \
  "SELECT to_regclass('invoke.evento_franja_previa') IS NULL" -c \
  "SELECT string_agg(estado || '=' || n, ' ' ORDER BY estado) FROM (SELECT estado, count(*) AS n FROM invoke.estudio GROUP BY estado) x" -c \
  "SELECT ce.estado, COALESCE(ce.motivo_cierre, '-'), count(*) FROM invoke.caso_estado ce JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE e.estado <> 'cerrado' GROUP BY 1, 2 ORDER BY 1, 2" -c \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT pid, application_name, now() - xact_start, state, left(query, 60) FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '5 minutes'"
```

**Comprobá**, consulta por consulta:

1. `0047_auditoria_de_caso_y_de_estudio.sql`: la base está donde la deja C102 y C103.
2. Cuántos eventos estima la base, por ejemplo `4812033`. **Si pasa de 1.000.000, B2 es obligatoria**: sin ella la `0048` no se aplica. Si da `-1`, la tabla nunca se analizó y la estimación no sirve: guiate por la consulta 3 y hacé B2 igual.
3. Cuántos eventos de los cuatro tipos hay, por ejemplo `1350211`. Anotalo: B2 tarda unos 8 s por millón, y su comprobación lo compara.
4. `t`: la tabla de B2 todavía no existe. Si da `f`, alguien ya corrió B2: hacela igual, completa lo que falte.
5. Los estudios por estado, por ejemplo `activo=3 cerrado=12 pausado=1`.
6. Los casos de los estudios no cerrados por estado y motivo de cierre (`-` es sin cierre). Anotalo: la migración no tiene que mover ninguno (B3 lo compara).
7. Cuántos puestos están conectados. Con la sala vacía, `0`. Si no, la migración los frena un momento y la parte C los hace reconectar: esperá o avisá.
8. Ninguna línea: no hay transacciones abiertas hace más de 5 minutos. Si hay alguna, la migración la va a esperar y puede fallar por los candados. Si es de `invoke-*` (la aplicación), suele terminar sola en segundos. Si lleva mucho, averiguá qué es antes de seguir.

Y la foto de las franjas: la del estudio con más llamadas, contada con las franjas de hoy. B3 la repite con la franja guardada y tiene que dar igual. `CORTE` es el último evento de ahora: lo que llegue después no entra en la comparación.

```bash
ESTUDIO=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT estudio_id FROM invoke.evento WHERE tipo = 'llamada_originada' AND estudio_id IS NOT NULL GROUP BY estudio_id ORDER BY count(*) DESC LIMIT 1")
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(id) FROM invoke.evento")
echo "estudio $ESTUDIO, corte $CORTE"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT COALESCE(invoke.franja_de(estudio_id, ocurrido_en), '(fuera de franja)'), count(*) FROM invoke.evento WHERE estudio_id = $ESTUDIO AND tipo = 'llamada_originada' AND id <= $CORTE GROUP BY 1 ORDER BY 1" \
  | tee ~/franjas-antes-c100.txt
```

**Comprobá:** imprime el estudio y el corte, y una línea por franja con sus llamadas, por ejemplo `manana|8512`, `tarde|6044` y `(fuera de franja)|37`. Quedó en `~/franjas-antes-c100.txt`, en la VM.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c100.commit)`.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`, `ESTUDIO` y `CORTE`: las partes B, C, D, G y H y «Volver atrás» la vuelven a usar, y abajo se llama «la terminal de la VM». Las partes C, D, E y F van en otra terminal, en tu máquina.

Si la sesión se cortó, en tu máquina `source ~/invoke-despliegue.env` y `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap`, y ya en la VM:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(nombre) FROM invoke_meta.migracion"
ESTUDIO=ESTUDIO_DE_B1     # el número que imprimió B1
CORTE=CORTE_DE_B1         # el número que imprimió B1
```

**Comprobá:** `0047_auditoria_de_caso_y_de_estudio.sql` antes de B3, o `0048_recalculo_de_casos.sql` después. Si `gcloud` pide credenciales, `gcloud auth login --no-launch-browser`, como en B1.

### B2. La franja de lo anterior, por tandas

**Dónde:** la terminal de la VM, **fuera de horario**, enseguida de B1.

Arma `invoke.evento_franja_previa` **exactamente con esta forma** (la `0048` la completa con `CREATE TABLE IF NOT EXISTS`) y la llena con la misma consulta que la migración, de a 200.000 eventos por transacción. Cada `-c` va por separado: el bloque `DO` confirma cada tanda con `COMMIT`, y eso solo se puede si va solo.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -c "SET statement_timeout = 0" -c "\timing on" \
  -c "CREATE TABLE IF NOT EXISTS invoke.evento_franja_previa (evento_id bigint PRIMARY KEY, franja text)" \
  -c "DO \$\$
DECLARE
  v_desde bigint := 0;
  v_hasta bigint := (SELECT COALESCE(max(id), 0) FROM invoke.evento);
  v_filas bigint;
BEGIN
  WHILE v_desde < v_hasta LOOP
    INSERT INTO invoke.evento_franja_previa (evento_id, franja)
    SELECT ev.id,
           (SELECT f.nombre FROM invoke.franja f
             WHERE f.estudio_id = ev.estudio_id AND f.tipo_dia = invoke.tipo_dia(x.l::date)
               AND x.l::time >= f.desde AND x.l::time < f.hasta ORDER BY f.desde LIMIT 1)
    FROM invoke.evento ev
    JOIN invoke.estudio e ON e.id = ev.estudio_id
    CROSS JOIN LATERAL (SELECT ev.ocurrido_en AT TIME ZONE e.zona_horaria AS l) x
    WHERE ev.id > v_desde AND ev.id <= v_desde + 200000
      AND ev.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta')
      AND NOT (ev.datos ? 'franja')
    ON CONFLICT (evento_id) DO NOTHING;
    GET DIAGNOSTICS v_filas = ROW_COUNT;
    v_desde := v_desde + 200000;
    RAISE NOTICE 'hasta el evento %: % filas', LEAST(v_desde, v_hasta), v_filas;
    COMMIT;
  END LOOP;
END \$\$"
```

Mientras corre, la sala sigue escribiendo eventos. Si se corta a mitad, no pasa nada: lo ya escrito queda, y repetir el comando completa lo que falta (`ON CONFLICT DO NOTHING`). Entre B2 y B3 no cambies franjas: hasta la `0048`, la franja de hoy es la de cada evento.

**Comprobá:** `CREATE TABLE`, una línea `NOTICE: hasta el evento …: … filas` por tanda, `DO` y su tiempo (en una base descartable, 7,9 s con 1.070.000 eventos de los cuatro tipos: compará con la consulta 3 de B1). Después, que no falta ninguno:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.evento_franja_previa" -c \
  "SELECT count(*) FROM invoke.evento ev WHERE ev.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta') AND ev.estudio_id IS NOT NULL AND NOT (ev.datos ? 'franja') AND NOT EXISTS (SELECT 1 FROM invoke.evento_franja_previa p WHERE p.evento_id = ev.id)"
```

1. Las filas de la tabla: lo mismo que la consulta 3 de B1, o un poco menos (los eventos sin estudio no tienen franja).
2. `0`, o unos pocos: los eventos que llegaron mientras corría B2. Los completa la migración.

**Si algo falla:**

- **`relation "invoke.evento_franja_previa" already exists` con otra forma**, o el `INSERT` se queja de una columna: alguien la creó distinta. Si la `0048` todavía no se aplicó, borrala con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "DROP TABLE invoke.evento_franja_previa"` y repetí B2.
- **`could not extend file`**: no hay disco. La tabla ocupa unos 60 MB por millón de eventos de los cuatro tipos. Agrandá el disco en la consola de Cloud SQL (Editar → Almacenamiento; no corta nada) y repetí B2.

**Volver atrás:** si no vas a seguir con B3, la tabla puede quedar (no la lee nadie) o borrarse con el `DROP TABLE` de arriba. **Solo antes de B3**: después es parte de la `0048` y es inmutable.

### B3. Migración

**Dónde:** la terminal de la VM, en la misma sesión, enseguida de B2.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0048_recalculo_de_casos.sql` y termina con `accesos verificados`.

Y lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT convalidated, pg_get_constraintdef(oid) LIKE '%''recalculo_iniciado''%' AND pg_get_constraintdef(oid) LIKE '%''caso_recalculado''%' AND pg_get_constraintdef(oid) LIKE '%''recalculo_terminado''%' AND pg_get_constraintdef(oid) LIKE '%''auditoria_descargada''%' FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'" -c \
  "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'invoke.franja'::regclass AND tgname = 'franja_congelada'" -c \
  "SELECT bool_and(control_franjas), count(*) FROM invoke.estudio" -c \
  "SELECT string_agg(c::text, ' ' ORDER BY c::text) FROM unnest(ARRAY[to_regclass('invoke.evento_franja_previa'), to_regclass('invoke.evento_resultado'), to_regclass('invoke.recalculo'), to_regclass('invoke.discado_rechazado')]) c" -c \
  "SELECT string_agg(tgname, ' ' ORDER BY tgname) FROM pg_trigger WHERE tgrelid = 'invoke.evento'::regclass AND tgname IN ('evento_franja', 'evento_validar_recalculo', 'evento_aplicar_recalculo', 'evento_validar_caso_elegible', 'evento_validar_fuera_de_cuota', 'evento_logradas_recalculo')" -c \
  "SELECT string_agg(tgname, ' ' ORDER BY tgname) FROM pg_trigger WHERE tgname IN ('regla_reintento_anotar_recalculo', 'franja_anotar_recalculo', 'cuota_anotar_recalculo', 'estudio_anotar_recalculo', 'estudio_reabierto_recalculo', 'estudio_cerrado_recalculo', 'recalculo_confirmar')" -c \
  "SELECT count(*) FROM invoke.evento ev WHERE ev.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta') AND ev.estudio_id IS NOT NULL AND NOT (ev.datos ? 'franja') AND NOT EXISTS (SELECT 1 FROM invoke.evento_franja_previa p WHERE p.evento_id = ev.id)" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.recalculo', 'SELECT'), has_table_privilege('invoke_app', 'invoke.recalculo', 'INSERT'), has_table_privilege('invoke_app', 'invoke.evento_franja_previa', 'INSERT'), has_function_privilege('invoke_app', 'invoke.recalcular_tanda(bigint, integer)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.aviso_recalculo(bigint, jsonb)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.caso_no_discable(bigint, bigint)', 'EXECUTE')" -c \
  "SELECT count(*) FROM invoke.recalculo" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo IN ('recalculo_iniciado', 'caso_recalculado', 'recalculo_terminado')" -c \
  "SELECT ce.estado, COALESCE(ce.motivo_cierre, '-'), count(*) FROM invoke.caso_estado ce JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE e.estado <> 'cerrado' GROUP BY 1, 2 ORDER BY 1, 2"
```

**Comprobá**, consulta por consulta:

1. `f|t`: el CHECK tiene los tres tipos nuevos, conserva los de C102 y C103 y todavía no está validado. Se valida en la parte G.
2. `0`: las franjas ya no quedan congeladas.
3. `t|N`, con N la cantidad de estudios: el control de franjas quedó prendido en todos.
4. `invoke.discado_rechazado invoke.evento_franja_previa invoke.evento_resultado invoke.recalculo`: las cuatro tablas.
5. `evento_aplicar_recalculo evento_franja evento_logradas_recalculo evento_validar_caso_elegible evento_validar_fuera_de_cuota evento_validar_recalculo`.
6. `cuota_anotar_recalculo estudio_anotar_recalculo estudio_cerrado_recalculo estudio_reabierto_recalculo franja_anotar_recalculo recalculo_confirmar regla_reintento_anotar_recalculo`: el disparo.
7. `0`: ningún evento de los cuatro tipos quedó sin franja.
8. `t|f|f|t|t|t`: la aplicación lee la cola pero no la escribe, no escribe la franja de lo anterior y tiene las funciones del recálculo y del puesto.
9. `0` y 10. `0`: la migración no pidió ningún recálculo ni dejó ningún hecho del recálculo.
11. **Lo mismo que la consulta 6 de B1**, línea por línea: la migración no movió ningún caso. Si la sala estaba quieta y algo cambió, no sigas con C: pasale las dos salidas a desarrollo.

Y las franjas del estudio de B1, ahora con la franja guardada:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT COALESCE(invoke.franja_del_evento(id, datos), '(fuera de franja)'), count(*) FROM invoke.evento WHERE estudio_id = $ESTUDIO AND tipo = 'llamada_originada' AND id <= $CORTE GROUP BY 1 ORDER BY 1" \
  | diff ~/franjas-antes-c100.txt - && echo "las franjas no cambiaron"
```

**Comprobá:** imprime `las franjas no cambiaron`. Cada llamada conservó su franja: el tablero, el CDR y la tasa de contacto del discador leen esa.

**Si algo falla:**

- **`lock_not_available`** («la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr»): alguien tenía tomada `invoke.evento`, `invoke.estudio`, `invoke.franja`, `invoke.regla_reintento` o `invoke.cuota` más de 5 s. No cambió nada: repetí B3. Si falla tres veces seguidas, mirá quién la tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
- **«falta invoke.evento_franja_previa: con más de un millón de eventos se crea y se prellena antes, por tandas (paso B2 de la guía)»** (`ObjectNotInPrerequisiteState`): B2 no se hizo, o se hizo en otra base. No cambió nada: hacé B2 y repetí B3.
- Si falla por otra cosa, el mensaje dice por qué. La migración corre en una transacción: se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- **`diff` muestra diferencias** en las franjas: no sigas. Pasale la salida a desarrollo. Las llamadas no cambiaron (el log es inmutable): lo que difiere es la franja que se les atribuye.

**Volver atrás:** la migración no se deshace. Lo que agrega no rompe la versión que sigue corriendo: ver «Volver atrás», al final.

### B4. Lo que haría el primer recálculo de cada estudio

**Dónde:** la terminal de la VM. Solo lee: no escribe ni toma candados del estudio.

El primer cambio de configuración de un estudio recalcula todos sus casos. Además de lo que cambie, puede reabrir casos cerrados de más: por un tope que después se subió o como Fuera de Cuota de una cuota que ya no está llena. Esta consulta da, para cada estudio no cerrado, lo que haría un recálculo con la configuración de hoy:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SET statement_timeout = 0" -c \
  "SELECT e.codigo, a.c -> 'casos', a.c -> 'reprogramado', a.c -> 'cerrado', a.c -> 'reabierto', a.c -> 'sacado_de_pantalla', a.c -> 'no_reabre_suplente' FROM invoke.estudio e CROSS JOIN LATERAL (SELECT invoke.consecuencias_recalculo(e.id, invoke.config_recalculo(e.id)) AS c) a WHERE e.estado <> 'cerrado' ORDER BY e.codigo"
```

**Comprobá:** `SET` y después una línea por estudio no cerrado, con su código, sus casos y los totales. Con la configuración de hoy casi todo da `0`. Si un estudio tiene reabiertos (`{"tope": 5, "fuera_de_cuota": 2}`), contáselo a su administración: su primer guardado de Parámetros o de cuotas los va a reabrir, y el aviso lo va a mostrar. Los «reprogramados» de un estudio así son casos cuyo intento ya programado cambiaría con el recuento por franja.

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

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1.

### C2. La `sala` nueva y el `pacer` con conexiones nuevas

`gcloud run services update` conserva cuenta, red, secretos y variables. La `sala` cambia de imagen. El `pacer` **conserva la suya**: una variable nueva le hace una revisión nueva, que arranca con conexiones nuevas. La revisión actual de cada uno queda anotada para «Volver atrás». `ari` no se toca: **no se corta ninguna llamada**.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
for s in sala pacer; do
  gcloud run services describe $s --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/$s-antes-c100.txt
done
gcloud run services describe pacer --region=$REGION --format='value(spec.template.spec.containers[0].image)' | tee ~/pacer-imagen-c100.txt
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
gcloud run services update pacer --region=$REGION --update-env-vars=INVOKE_RENOVADO=c100
gcloud run services describe pacer --region=$REGION --format='value(spec.template.spec.containers[0].image)' | diff ~/pacer-imagen-c100.txt - && echo "el pacer conserva su imagen"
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

- `pacer: 0` y `sala: 0`, o números que no crecen si repetís el `for` a los cinco minutos: los que aparezcan son de las instancias viejas, de antes del reinicio.
- Los logs de `pacer` y `sala` no muestran errores. Los puestos y la consola reconectan solos.

Y en la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT servicio, revision, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio IN ('pacer', 'sala') ORDER BY servicio, visto_en DESC" -c \
  "SELECT invoke.salud_sistema()"
```

**Comprobá:** al menos una línea de cada servicio con su revisión nueva y `hace_s` menor que 60. La salud da `t`.

**Si algo falla:** ver «Si algo falla». Para volver a la revisión anterior de un servicio, «Volver atrás», punto 4.

---

## Parte D — El trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

`gcloud run jobs update` cambia la imagen y conserva la cuenta, la red, los secretos y las variables. La imagen actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c100.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c100.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT revision, datos ->> 'resultado', datos ->> 'recalculos', round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1"
```

Una línea con `ok`, `0` (no había recálculos) y `hace_s` de unos pocos minutos como mucho. Si en lugar de `0` dice nada (`ok||…`), la ejecución fue de la imagen vieja: repetí D.

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`). Sin el trabajo nuevo **no sigas con E**.

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c100.txt)`. Antes, leé «Volver atrás», al final, punto 3.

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
curl -s -o /dev/null -w "recalculo %{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/recalculo
for ruta in estudios/1/recalculo/consecuencias estudios/1/cuotas/consecuencias recalculos/1/reintentar; do
  curl -s -o /dev/null -X POST -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Cuatro líneas, de `recalculo 401` a `recalculos/1/reintentar 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.

**Si algo falla:** si alguna ruta da `404`, repetí E1. No sigas con F hasta que dé `401`.

---

## Parte F — Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1, **enseguida de E**.

### F1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
```

Contestá `s` solo si dice `Desplegando a: invoke-equipos`.

### F2. Comprobá

```bash
source ~/invoke-despliegue.env
for js in franjas.js:LEYENDA_CONTROL_FRANJAS recalculo-reglas.js:textoEstadoRecalculo admin.js:recalculo-estado observabilidad.js:htmlRecalculos estacion-reglas.js:liberadoPorRecalculo estacion.js:casoSoltado supervision.js:c.recalculos; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:})"
done
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Siete líneas, todas con un número mayor que `0`: la tarjeta de franjas con su casilla, el aviso y la línea de estado de Parámetros, el bloque de Observabilidad, el puesto que suelta el caso y la ficha del caso están publicados.
- La línea de `DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md` empieza con ✘ y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada — sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario`. Las de `DESPLIEGUE - C90 a C99 …`, `DESPLIEGUE - C101 …` y `DESPLIEGUE - C102 y C103 …` dicen lo mismo. Es la parte G. Si dice algo más, mirá qué: `imagen de sala con 3c6e20f` es C2, `imagen de descargas con 3c6e20f` es D, una ruta es E y una marca de `web/js` es F. Al final de la línea, `(+ a mano: …)` recuerda la revisión del `pacer` de C2, que el verificador no puede mirar.

**Que recarguen.** A todos: administración, supervisión y **los puestos** (Ctrl+Shift+R, o Cmd+Shift+R en macOS). Un puesto sin recargar no suelta solo el caso que un recálculo le sacó: si toca **Llamar**, la llamada no sale (la frena la base) y ve el aviso como un error, sin que le llegue otro caso. Contales:

- A la administración: en **Parámetros**, las franjas se pueden cambiar con el estudio en campo, y está **Control de franjas**. Cada cambio de reintentos, topes, franjas o cuotas de entrevista recalcula los casos: si alguno cambia, antes de guardar aparece el aviso. Ver «Reintentos y franjas» y «El recálculo de los casos» en el capítulo del administrador de `docs/manual.md`.
- A los encuestadores: si ven «Este caso ya no corresponde llamarlo: …», el puesto ya les trae otro. No tienen que hacer nada.

**Si algo falla:** si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o repetí F1.

---

## Parte G — Validar el CHECK de `invoke.evento`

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
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo: en una base descartable tardó 1,1 s con 1.070.000 eventos; en Cloud SQL, algo más (B1 dice cuántos eventos hay).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de `DESPLIEGUE - C90 a C99 …`, de `DESPLIEGUE - C101 …`, de `DESPLIEGUE - C102 y C103 …` y de `DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md` empiezan con ✔.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_despliegue_0048_el_check_queda_not_valid_y_validarlo_pasa`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte H — Prueba de cada criterio

**Dónde:** los navegadores de «Qué necesitás» y la terminal de la VM. H1 a H9 usan llamadas de prueba a los teléfonos A y B: hacelas fuera de horario o con la sala sin llamadas reales. H10 mide y no llama a nadie.

Después de cada **Guardar y recalcular**, el recálculo corre en el trabajo `descargas`: contá de 10 a 60 s de arranque. La línea de estado junto a **Guardar** se actualiza sola cada 3 s.

### H1. El estudio de prueba

1. En tu máquina, el cuestionario (dos pantallas: el sexo, para la cuota, y una pregunta más) y la guía, con tres casos. Cambiá los dos números por los de los teléfonos A y B:

   ```bash
   TELEFONO_A=099123456     # el teléfono A, como lo escribirías
   TELEFONO_B=098765432     # el teléfono B
   cat > ~/c100-prueba.json <<'EOF'
   {"formato": 1, "id": "C100_PRUEBA", "nombre": "Prueba C100", "bloques": [{"id": "B", "pantallas": [
   {"id": "S_SEXO", "preguntas": [{"id": "P_SEXO", "tipo": "simple", "texto": "Sexo", "opciones": [{"codigo": "1", "texto": "Mujer"}, {"codigo": "2", "texto": "Hombre"}]}]},
   {"id": "S_USO", "preguntas": [{"id": "P_USO", "tipo": "simple", "texto": "¿Usa el servicio?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}
   ]}]}
   EOF
   printf 'identificador;telefono;estrato\r\nC1;%s;Sur\r\nC2;%s;Sur\r\nC3;%s;Sur\r\n' "$TELEFONO_A" "$TELEFONO_B" "$TELEFONO_A" > ~/c100-guia.csv
   python3 -m json.tool ~/c100-prueba.json > /dev/null && echo "JSON bien formado"
   cat ~/c100-guia.csv
   ```

   **Comprobá:** imprime `JSON bien formado` y la guía: `C1` y `C3` con el teléfono A, `C2` con el teléfono B.
2. Adm, en **Administración → Estudios → Nuevo estudio**: código `PRUEBA-C100`, nombre «Prueba C100» y **Modo de discado** `preview`. En **Parámetros**, tarjeta **Encuestadores asignados**: tildá a Ana y **Guardar asignación**. Dejá sin marcar **Impedir teléfonos repetidos en este estudio**: `C1` y `C3` comparten el teléfono A.
3. **R100.8, el interruptor.** En **Parámetros**, la tarjeta **Franjas horarias** muestra arriba la casilla **Control de franjas**, **marcada**, con la leyenda «Apagado: los reintentos solo respetan la espera; las franjas se usan para reportes y para el cierre del día.». Abajo, el aviso «Las franjas se pueden cambiar con el estudio en campo…». **Desmarcá Control de franjas** y **Guardar**: sale «Estudio actualizado.», sin aviso del recálculo, porque un estudio que todavía no llamó no recalcula. Con el control apagado, el próximo intento es la hora de la disposición más la espera: así H2 y H3 dan horas exactas.
4. Inés, en el editor del cuestionario de «Prueba C100»: **Importar JSON** y elegí `~/c100-prueba.json`. **Guardar** y **Publicar**.
5. Adm, en **Muestra**, tarjeta **Cargar guía**: `~/c100-guia.csv`, con el nombre «Prueba C100». En el mapeo, `identificador` es el identificador, `estrato` es el estrato y `telefono` es teléfono.
6. Adm: **Parámetros → Activar**.

### H2. R100.5 y R100.8: la primera llamada guarda su franja

1. Ana entra al puesto, elige «Prueba C100» y toca **Pedir caso**. Si le llega `C2` o `C3`, que toque **Devolver a la cola** con cualquier motivo menos el del teléfono, hasta que le llegue `C1`.
2. Ana toca **Llamar** en el teléfono A. Quien tiene el teléfono A **no atiende**: lo deja sonar hasta que la llamada se corta sola. La clasifica el sistema: **6 No contesta**.
3. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT c.identificador, ce.estado, ce.intentos, round(EXTRACT(epoch FROM ce.disponible_desde - d.ocurrido_en) / 60) FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.caso_estado ce ON ce.caso_id = c.id JOIN LATERAL (SELECT ocurrido_en FROM invoke.evento x WHERE x.caso_id = c.id AND x.tipo = 'disposicion_telefono' ORDER BY x.id DESC LIMIT 1) d ON true WHERE s.codigo = 'PRUEBA-C100' ORDER BY c.identificador" -c \
     "SELECT ev.datos ? 'franja', COALESCE(ev.datos ->> 'franja', '(fuera de franja)'), COALESCE(invoke.franja_de(ev.estudio_id, ev.ocurrido_en), '(fuera de franja)') FROM invoke.evento ev JOIN invoke.estudio s ON s.id = ev.estudio_id WHERE s.codigo = 'PRUEBA-C100' AND ev.tipo = 'llamada_originada'"
   ```

   **Comprobá:**

   - `C1|pendiente|1|120`: con el control apagado, el «6 No contesta» queda disponible exactamente 120 minutos después, caiga donde caiga (R100.8).
   - `t|FRANJA|FRANJA`: la llamada guardó su franja, la misma que da la regla en vivo (`manana` o `tarde` con las franjas por defecto, o `(fuera de franja)` si es de noche).

### H3. R100.1 a R100.4: la espera de «6 No contesta» de 120 a 240

1. Adm, en **Parámetros → Reintentos**, la fila de **6 No contesta**: **Espera (min)** `240` y **Guardar**. Aparece **Este cambio recalcula los casos del estudio**, con «Al guardar se recalcula el estudio: 1 caso se reprograma.», la fila **Se reprograman** `1` y, abajo, «Se calcula con la misma función que el recálculo, sobre los 3 casos del estudio…».
2. **Volver.** No se guardó nada: recargá la página y la espera sigue en `120`.
3. Otra vez **Espera (min)** `240`, **Guardar** y ahora **Guardar y recalcular**. Sale «Estudio actualizado. Los casos se recalculan en segundo plano.». Junto a **Guardar** aparece «Recalculando: 0 de 1 caso» y, cuando corre el trabajo, «Recalculado el DD/MM a las HH:MM por Adm: 1 reprogramado, 0 cerrados, 0 reabiertos» (P1).
4. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT c.identificador, ce.estado, ce.intentos, round(EXTRACT(epoch FROM ce.disponible_desde - d.ocurrido_en) / 60) FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.caso_estado ce ON ce.caso_id = c.id JOIN LATERAL (SELECT ocurrido_en FROM invoke.evento x WHERE x.caso_id = c.id AND x.tipo = 'disposicion_telefono' ORDER BY x.id DESC LIMIT 1) d ON true WHERE s.codigo = 'PRUEBA-C100' ORDER BY c.identificador" -c \
     "SELECT ev.tipo, ev.datos ->> 'recalculo', COALESCE(u.nombre, ev.autor), ev.datos ->> 'accion', ev.datos ->> 'motivo', ev.datos -> 'cambios' ? 'reglas', ev.datos -> 'totales' ->> 'reprogramado', ev.datos ? 'segundos' FROM invoke.evento ev JOIN invoke.estudio s ON s.id = ev.estudio_id LEFT JOIN invoke.usuario u ON u.uid = ev.autor WHERE s.codigo = 'PRUEBA-C100' AND ev.tipo IN ('recalculo_iniciado', 'caso_recalculado', 'recalculo_terminado') ORDER BY ev.id"
   ```

   **Comprobá:**

   - `C1|pendiente|1|240`: el próximo intento se calculó con la espera nueva desde la hora de la disposición (R100.3). Si 240 minutos ya pasaron, igual queda así y el pool lo entrega ya.
   - Tres líneas, todas con el mismo número de recálculo N: `recalculo_iniciado|N|Adm||configuracion|t||f` (quién y qué cambió: las reglas de reintento, R100.1), `caso_recalculado|N|Adm|reprogramado|proximo_intento|||f` (R100.4) y `recalculo_terminado|N|sistema||||1|t`, con los totales y la duración. Los casos frescos `C2` y `C3` no tienen evento: un caso que no cambia no deja nada.
5. **R100.4, la ficha.** Sup, en **Corregir clasificaciones** de «Prueba C100»: buscá por el teléfono A y tocá el identificador `C1`. La ficha muestra, debajo de los intentos, «Recalculado por cambio de configuración de Adm: reprogramado para el …».

### H4. R100.3: el tope por caso de 8 a 1 y de vuelta a 8

1. Adm, en **Parámetros**: **Tope de intentos por caso** `1` y **Guardar**. El aviso dice «Al guardar se recalcula el estudio: 1 caso se cierra (1 por tope de intentos).», con la fila **Se cierran por tope de intentos** `1`. **Guardar y recalcular.** La línea de estado termina en «…: 0 reprogramados, 1 cerrado, 0 reabiertos».
2. **Tope de intentos por caso** `8` y **Guardar**: «1 caso se reabre (1 por tope).», fila **Se reabren por tope** `1`. **Guardar y recalcular.** Termina en «…: 0 reprogramados, 0 cerrados, 1 reabierto».
3. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ev.datos ->> 'accion', ev.datos ->> 'motivo', ev.datos ->> 'estado' FROM invoke.evento ev JOIN invoke.caso c ON c.id = ev.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C100' AND c.identificador = 'C1' AND ev.tipo = 'caso_recalculado' ORDER BY ev.id" -c \
     "SELECT ce.estado, ce.intentos, (SELECT count(*) FROM invoke.evento x WHERE x.caso_id = c.id AND x.tipo IN ('llamada_originada', 'disposicion_telefono')) FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.caso_estado ce ON ce.caso_id = c.id WHERE s.codigo = 'PRUEBA-C100' AND c.identificador = 'C1'"
   ```

   **Comprobá:** tres líneas, `reprogramado|proximo_intento|pendiente` (H3), `cerrado|tope_intentos|cerrado` y `reabierto|tope|pendiente`; y `pendiente|1|2`: el caso reabierto conserva su intento y su llamada (R100.3).

### H5. R100.6: el caso en la pantalla de Ana

1. Sup, en **Agendas y asignación** de «Prueba C100»: buscá el teléfono A, tocá **Asignar…** en `C1`, elegí a Ana y **Asignar**. Una asignación de la supervisión no espera el reintento.
2. Ana toca **Pedir caso** (si tiene otro caso en pantalla, primero **Devolver a la cola**): le llega `C1`. **Ana no llama.**
3. Adm: **Tope de intentos por caso** `1` y **Guardar**. El aviso suma la fila **Salen de la pantalla de un encuestador** `1`. **Guardar y recalcular.**
4. En cuanto corre el trabajo, el puesto de Ana muestra «Este caso ya no corresponde llamarlo: está cerrado (llegó al tope de intentos)» y pide el siguiente solo: le llega `C2` o `C3`, o «Listo para el próximo caso» (R100.6).
5. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ev.tipo, ev.datos ->> 'motivo', left(ev.datos ->> 'detalle', 60) FROM invoke.evento ev JOIN invoke.caso c ON c.id = ev.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C100' AND c.identificador = 'C1' AND ev.tipo IN ('caso_liberado', 'caso_recalculado', 'caso_cerrado') ORDER BY ev.id DESC LIMIT 3" -c \
     "SELECT ce.estado, ce.intentos, (SELECT count(*) FROM invoke.evento x WHERE x.caso_id = c.id AND x.tipo IN ('llamada_originada', 'disposicion_telefono')) FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.caso_estado ce ON ce.caso_id = c.id WHERE s.codigo = 'PRUEBA-C100' AND c.identificador = 'C1'"
   ```

   **Comprobá:** las tres, en cualquier orden: `caso_liberado|recalculo|`, con el texto que vio Ana (empieza con «Este caso ya no corresponde llamarlo: está cerrado»), `caso_recalculado|tope_intentos|` y `caso_cerrado|tope_intentos|`. Después, `cerrado|1|2`: la liberación no sumó intento, llamada ni disposición.
6. Adm: **Tope de intentos por caso** `8`, **Guardar** y **Guardar y recalcular**: `C1` se reabre.

Que el servidor rechace discar un caso que ya no corresponde (la carrera entre el recálculo y **Llamar**, o el disparo automático) no se puede provocar a mano: la sala avisa al puesto antes. Lo cubren `test_r100_6_servidor_rechaza_discar_un_caso_no_elegible`, `test_r100_6_carrera_recalculo_contra_llamar` y `test_r100_6_disparo_automatico_y_pacer`. Cada rechazo queda en `invoke.discado_rechazado` (consulta en H9).

### H6. R100.7: los Fuera de Cuota vuelven

1. Adm, en **Cuotas → Nueva cuota**: nombre «Mujeres prueba», **Objetivo absoluto** `1` y, en **Qué casos caen en la cuota**, `P_SEXO` igual a Mujer. Abajo dice «…esta se controla durante la entrevista.». **Crear**: no aparece el aviso (todavía no hay Fuera de Cuota: ningún caso cambia). En la tabla, **Se controla** dice «en la entrevista».
2. **Una completa.** Ana, con `C2` (si tiene otro caso, **Devolver a la cola**, y **Pedir caso** hasta que llegue `C2`): **Llamar** al teléfono B. Atienden. **Calificar llamada → 4 Contesta**, **Calificar encuesta → Acepta**, en `P_SEXO` **Mujer**, en `P_USO` cualquiera y **Terminar como Completa**. La cuota queda 1 de 1.
3. **Un Fuera de Cuota.** Ana, con `C3` (igual que arriba): **Llamar** al teléfono A. Atienden. **4 Contesta**, **Acepta**, en `P_SEXO` **Mujer** y **Siguiente**: aparece **Fuera de cuota**, «La cuota Mujeres prueba ya está completa…», y la entrevista termina como **Fuera de Cuota**.
4. Adm, en **Cuotas**, **Editar** en «Mujeres prueba»: **Objetivo absoluto** `2` y **Guardar**. Aparece el aviso con «1 caso se reabre (1 por Fuera de Cuota).» y la fila **Se reabren por Fuera de Cuota** `1`. **Guardar y recalcular.**
5. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ev.tipo, COALESCE(ev.datos ->> 'codigo', ev.datos ->> 'accion', ev.datos ->> 'variable'), ev.datos ->> 'motivo', ev.datos ->> 'regla', ev.datos -> 'cuotas' FROM invoke.evento ev JOIN invoke.caso c ON c.id = ev.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C100' AND c.identificador = 'C3' AND ev.tipo IN ('disposicion_encuesta', 'caso_recalculado', 'respuesta_descartada') ORDER BY ev.id" -c \
     "SELECT ce.estado, ce.intentos, ce.disponible_desde <= now(), (SELECT count(*) FROM invoke.respuesta_vigente r WHERE r.caso_id = c.id AND r.valor IS NOT NULL) FROM invoke.caso c JOIN invoke.estudio s ON s.id = c.estudio_id JOIN invoke.caso_estado ce ON ce.caso_id = c.id WHERE s.codigo = 'PRUEBA-C100' AND c.identificador = 'C3'"
   ```

   **Comprobá:**

   - En orden: `disposicion_encuesta|6|||[ID]`, la 6 con el id de la cuota que lo sacó; `caso_recalculado|reabierto|fuera_de_cuota||[ID]`, con la misma cuota; y `respuesta_descartada|P_SEXO||reapertura|`, la respuesta que tenía.
   - `pendiente|1|t|0`: volvió pendiente, disponible ya, con su intento y sin respuestas vigentes.
6. **La entrevista empieza de cero.** Ana, **Pedir caso** hasta que le llegue `C3`, **Llamar** al teléfono A, **4 Contesta** y **Acepta**: el cuestionario arranca en `P_SEXO`, sin nada marcado. Que conteste **Hombre** y termine como **Completa**: no cae en la cuota.
7. **Bajar el objetivo no cierra a nadie.** Adm: «Mujeres prueba» **Objetivo absoluto** `1` y **Guardar**: guarda sin aviso, porque ningún caso cambia.
8. En la auditoría, Sup, **Auditoría → Auditoría de caso**, el teléfono A, **Ver** en `C3`: «Disposición de encuesta: 6 Fuera de Cuota (cuotas llenas: Mujeres prueba)», «Recalculado por cambio de configuración de Adm: reabierto (su cuota ya no está llena: Mujeres prueba)» y «Respuesta descartada: P_SEXO (el caso volvió por cuota y la entrevista empieza de cero)».

### H7. R100.1: una cuota de pool no recalcula

1. Adm, en **Cuotas → Nueva cuota**: nombre «Pool prueba», **Objetivo absoluto** `5` y, en **Qué casos caen en la cuota**, **Estrato** igual a `Norte`. **Crear**: sin aviso. En la tabla, **Se controla** dice «antes de discar».
2. **Borrar** en «Pool prueba»: se borra sin aviso.
3. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ev.tipo, ev.datos ->> 'accion', u.nombre FROM invoke.evento ev JOIN invoke.estudio s ON s.id = ev.estudio_id LEFT JOIN invoke.usuario u ON u.uid = ev.autor WHERE s.codigo = 'PRUEBA-C100' AND ev.tipo IN ('estudio_modificado', 'recalculo_iniciado') ORDER BY ev.id DESC LIMIT 4"
   ```

   **Comprobá:** arriba, `estudio_modificado|cuota_borrada|Adm` y `estudio_modificado|cuota_creada|Adm`, sin un `recalculo_iniciado` entre ellos (DI-244): la cuota de pool dejó rastro y no recalculó.

### H8. R100.5 y R100.8: franjas en campo y el control

1. **R100.8, prender.** Adm, en **Parámetros**: marcá **Control de franjas** y **Guardar** (si aparece el aviso, **Guardar y recalcular**: `C1` se reprograma dentro de una franja).
2. **R100.5, cambiar una franja con el estudio en campo.** En **Lunes a viernes**, la franja `tarde`: **hasta** `20:30` en lugar de `21:00`. **Guardar**. Se guarda, aunque el estudio ya llamó.
3. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ev.tipo, ev.datos -> 'cambios' ? 'control_franjas', ev.datos -> 'cambios' ? 'franjas' FROM invoke.evento ev JOIN invoke.estudio s ON s.id = ev.estudio_id WHERE s.codigo = 'PRUEBA-C100' AND ev.tipo IN ('estudio_modificado', 'recalculo_iniciado') ORDER BY ev.id DESC LIMIT 4" -c \
     "SELECT COALESCE(l.franja, '(fuera de franja)'), count(*) FROM invoke.llamada l JOIN invoke.estudio s ON s.id = l.estudio_id WHERE s.codigo = 'PRUEBA-C100' GROUP BY 1 ORDER BY 1"
   ```

   **Comprobá:**

   - Cuatro líneas, de la más nueva a la más vieja: `recalculo_iniciado|f|t` y `estudio_modificado|f|t` (la franja), y `recalculo_iniciado|t|f` y `estudio_modificado|t|f` (el control). Los dos cambios quedaron en el historial del estudio (R100.8) y los dos recalcularon (R100.1).
   - Las llamadas de H2 a H6 por franja: cada una conserva la franja en que se hizo, aunque la tarde ahora termine antes.

### H9. R100.1: pausado recalcula, cerrado no; y Observabilidad

1. Adm: **Pausar** «Prueba C100». **6 No contesta**, **Espera (min)** `120` y **Guardar** (con el aviso, **Guardar y recalcular**). La línea de estado termina en «Recalculado el …»: un estudio pausado recalcula.
2. **P1, Observabilidad.** Adm, en **Administración → Observabilidad**: el bloque **Recálculos de casos** lista los recálculos de esta prueba, el más nuevo arriba, con **Estudio** `PRUEBA-C100`, **Por** Adm, **Estado** `terminado` (o `reemplazado`, el que dejó atrás un cambio que llegó mientras corría), **Casos** y **Duración**. Ninguno tiene **Reintentar**: solo aparece en uno que falló.
3. En la terminal de la VM, el estado de la cola y los rechazos de discado:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT r.estado, count(*), max(round(EXTRACT(epoch FROM r.terminado_en - r.tomado_en))) FROM invoke.recalculo r JOIN invoke.estudio s ON s.id = r.estudio_id WHERE s.codigo = 'PRUEBA-C100' GROUP BY 1 ORDER BY 1" -c \
     "SELECT camino, motivo, count(*) FROM invoke.discado_rechazado GROUP BY 1, 2 ORDER BY 1, 2"
   ```

   **Comprobá:** `terminado|N|S`, con S la corrida más larga en segundos (unos pocos), y quizás `abandonado|…` si guardaste dos veces seguidas (gana el último). Ningún `pendiente`, `corriendo` ni `fallido`. La segunda, normalmente ninguna línea: muchos rechazos dicen que los puestos tardan en enterarse.

El recálculo que falla y su **Reintentar**, y el que gana cuando llegan dos cambios seguidos, no se pueden provocar a mano sin romper algo: los cubren `test_p1_corrida_que_falla_retoma_desde_el_cursor`, `test_p1_reintentar_solo_administracion_y_solo_el_fallido_vivo`, `test_r100_1_segundo_cambio_abandona_el_primero_y_termina_con_la_configuracion_final` y `test_r100_1_gana_el_ultimo_sin_suplentes_ni_agendas_perdidas_por_la_intermedia`.

### H10. Medir: el aviso en el estudio más grande y 20.000 casos en Cloud SQL

**Dónde:** la terminal de la VM, **fuera de horario**. No llama a nadie ni cambia nada de la base `invoke`.

1. **El aviso en el estudio más grande** (R100.2: menos de 10 s). Es la misma cuenta que hace la pantalla al guardar, sin escribir nada:

   ```bash
   GRANDE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT estudio_id FROM invoke.caso_estado ce JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE e.estado <> 'cerrado' GROUP BY estudio_id ORDER BY count(*) DESC LIMIT 1")
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "\timing on" -c \
     "SELECT e.codigo, (SELECT count(*) FROM invoke.caso_estado WHERE estudio_id = e.id) AS casos, invoke.consecuencias_recalculo(e.id, invoke.config_recalculo(e.id)) -> 'reprogramado' FROM invoke.estudio e WHERE e.id = $GRANDE"
   ```

   **Comprobá:** el código del estudio no cerrado con más casos, cuántos tiene y un número, y un `Time:` por debajo de 10.000 ms. Anotalo. Si el estudio tiene menos de 20.000 casos, el paso 2 mide con 20.000.
2. **20.000 casos en el servidor de Cloud SQL** (R100.2 y objetivo 1: el aviso en menos de 10 s y la corrida completa en menos de 5 minutos). `scripts/medir_recalculo.py` crea una base aparte, `tmp_c100_medir`, en el mismo servidor, le aplica las migraciones, carga un estudio de 20.000 casos a mitad de campo, mide con el tope por caso de 8 a 5 y la espera de «6 No contesta» de 120 a 240, y la borra al terminar, aunque algo falle. **Nunca toca la base `invoke`.** Carga el servidor unos minutos:

   ```bash
   sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
     -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
     sh -c 'pip install -q -r requirements.txt && python scripts/medir_recalculo.py'
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT count(*) FROM pg_database WHERE datname = 'tmp_c100_medir'"
   ```

   **Comprobá:** imprime la carga («carga: 20000 casos en … s» y los casos por estado), `mide como invoke_app` (o `mide como postgres`: con PostgreSQL 16, el `postgres` de Cloud SQL no es superusuario y no puede tomar el rol de la aplicación; las funciones son las mismas y el tiempo también), `aviso: … s`, `corrida: … s en … tandas` y al final `OK: aviso … s (< 10), corrida … s (< 300)`. En una base descartable local dio 4,0 s y 9,7 s; en Cloud SQL puede ser de 3 a 5 veces más, y sigue lejos del límite. La última consulta da `0`: la base de la medición ya no está.

**Si algo falla:**

- `NO CUMPLE`: anotá los dos tiempos y pasáselos a desarrollo. No vuelvas nada atrás: el recálculo anda igual, solo tarda más que lo pedido.
- `permission denied to create database`: el usuario `postgres` de Cloud SQL puede crear bases; si no, revisá que `ADMIN_DSN` sea el de B1.
- Si se cortó a mitad y quedó la base, borrala con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "DROP DATABASE IF EXISTS tmp_c100_medir WITH (FORCE)"`.

### H11. Dejar todo como estaba

Adm: en «Prueba C100», **Parámetros → Cerrar** y confirmá con **Cerrar**. Después, **6 No contesta** con **Espera (min)** `240` y **Guardar**: guarda sin aviso y la línea de estado no cambia, porque un estudio cerrado no recalcula (R100.1).

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. No sigas sin copia |
| B1: hay puestos conectados o transacciones abiertas hace más de 5 minutos | La migración frena la sala un momento y C la hace reconectar. Esperá, o averiguá qué son antes de seguir |
| B2: la tabla ya existe con otra forma | Antes de B3, `DROP TABLE invoke.evento_franja_previa` y repetí B2 (ver B2, «Si algo falla») |
| B2: `could not extend file` | No hay disco. Agrandalo en la consola de Cloud SQL (no corta nada) y repetí B2 |
| B3: `lock_not_available` | Alguien tuvo una de las cinco tablas tomada más de 5 s. No cambió nada: repetí B3 |
| B3: «falta invoke.evento_franja_previa…» | La base tiene más de un millón de eventos y B2 no se hizo. No cambió nada: hacé B2 y repetí B3 |
| B3: la migración falla por otra cosa | El mensaje dice por qué. La migración se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: los casos por estado no dan lo mismo que en B1, o el `diff` de las franjas muestra diferencias | No sigas con C: pasale las dos salidas a desarrollo |
| Entre B3 y C o E: `cached plan must not change result type` en `pacer`, `sala` o Functions, o una pantalla que da error | **Es esperable** hasta que cada uno se reinicia (C y E). **No vuelvas atrás**: seguí con C, D y E |
| C2: el error de planes cacheados sigue creciendo cinco minutos después del `update` | Forzá conexiones nuevas con otra revisión de la misma imagen: `gcloud run services update SERVICIO --region=$REGION --update-env-vars=INVOKE_RENOVADO=c100b`, con `pacer` o `sala` en lugar de `SERVICIO` |
| C2: algún servicio no late | Mirá su log. Volvé a su revisión anterior («Volver atrás», punto 4) |
| D: la ejecución del trabajo falla | `gcloud run jobs executions list --job=descargas --region=$REGION` y el log de la última. Si no llega a la base, mirá que conserve la red y el secreto `DATABASE_URL`. Sin el trabajo nuevo **no sigas con E** |
| E2: alguna ruta da `404` | Functions quedó en la versión anterior: repetí E1 |
| F2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí F1 |
| F2: el verificador dice que falta la imagen de `sala` o de `descargas` | C2 o D no quedó: repetilo |
| La línea de estado se queda en «Recalculando: 0 de N casos» más de dos minutos | El trabajo no arrancó. La pantalla lo relanza sola cuando lo ve trabado («(demorado: se volvió a lanzar)»). Si sigue, mirá **Observabilidad → Recálculos de casos** y el log del trabajo (`gcloud run jobs executions list --job=descargas --region=$REGION`); si el último latido de `descargas` no trae `recalculos`, es la imagen vieja: repetí D |
| Un recálculo queda `falló` en Observabilidad | El error está en la fila. Las tandas hechas quedan. Corregí la causa y tocá **Reintentar**: retoma desde donde quedó |
| Guardar Parámetros no muestra el aviso y el estudio igual recalcula | La pantalla vieja: que recargue forzando |
| Un puesto se queda con un caso que ya no corresponde y, al tocar **Llamar**, ve el aviso como un error y no le llega otro caso | El puesto no recargó: Ctrl+Shift+R. La llamada no sale igual: la frena la base |
| G: `lock timeout` o una fila que viola el CHECK | Ver G, «Si algo falla» |
| H10: `NO CUMPLE` | Anotá los tiempos y pasáselos a desarrollo. No vuelvas nada atrás |

## Volver atrás

En orden inverso al despliegue. Ninguno corta llamadas.

**Antes**, en cada estudio con **Control de franjas** apagado, prendelo y guardá: la base lo sigue respetando aunque vuelvas el código, y la pantalla vieja no lo muestra. En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT codigo FROM invoke.estudio WHERE NOT control_franjas AND estado <> 'cerrado' ORDER BY codigo"
```

**Comprobá:** ninguna línea. Si hay alguna, prendé el control en ese estudio desde **Parámetros** antes de seguir.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Que todos recarguen. La pantalla vieja de Parámetros muestra las franjas como fijas en los estudios que ya llamaron, aunque la base ya no lo exige.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/recalculo` da `404`. Con las Functions viejas, la base sigue anotando un recálculo por cada cambio de configuración, pero nadie lanza el trabajo después de guardar: queda pendiente hasta la próxima descarga, que lo corre. Un **Llamar** a un caso que ya no corresponde da un error común en lugar del texto.
3. **El trabajo `descargas`. No hace falta volverlo**: el nuevo arma también todas las descargas de antes. Si igual lo volvés, los recálculos quedan pendientes y ningún caso se recalcula: es como antes de C100. En tu máquina: `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c100.txt)`.
4. **Cloud Run.** En tu máquina, con las revisiones de C2:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(cat ~/sala-antes-c100.txt)=100
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-c100.txt)=100
   ```

   **Comprobá:** cada uno termina con la revisión anterior sirviendo el 100 % del tráfico. Las revisiones anteriores arrancan con conexiones nuevas: no tienen planes cacheados de antes de la migración. Con la `sala` anterior, el puesto no se entera en el momento de que un recálculo le sacó el caso: se entera cuando toca **Llamar** (con las Functions nuevas) o cuando pide otro caso.
5. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c100.commit)`.

**La migración no se deshace.** Los `caso_recalculado`, `recalculo_iniciado` y `recalculo_terminado` son hechos del log, inmutables, y los casos quedaron como los dejaron. Restaurar la copia de A2 perdería todo lo registrado después (llamadas, encuestas, agendas): no lo hagas sin hablar con desarrollo. Lo que deja la `0048` puede quedar con la versión anterior:

- **Las franjas no se vuelven a congelar.** Si alguien ya las editó, cada llamada conserva igual la suya en los reportes. La pantalla vieja las muestra fijas.
- **La franja guardada y `evento_franja_previa`** siguen: la versión anterior no lee la columna nueva de `llamada` y los reportes, que viven en la base, siguen leyendo la guardada.
- **El disparo y la elegibilidad viven en la base**: con cualquier versión, cambiar la configuración anota un recálculo (lo corre el trabajo nuevo, si está) y nadie puede discar un caso cerrado o que espera su reintento sin una agenda o una reserva.
- **El CHECK de `invoke.evento`** es un superconjunto del de antes. Validado o no, no molesta: la versión anterior no escribe los tipos nuevos, y la auditoría vieja muestra los que encuentra con su nombre técnico.
- La columna `control_franjas`, prendida, hace lo mismo que antes de C100.
