# Desplegar C108: fallas de red en el discado — INVOKE 2

Dec 31, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C108 fallas de red en el discado.md`. Los pasos se siguen en orden. Lo que trae:

- **R108.1. La disposición 33 «Falla de red telefónica», en la versión 3 del diccionario.** Una migración publica la versión 3, basada en la 2, con la 33: termina, es reintentable, **no cuenta como intento**, símbolo `UD`, no activa sustituto y la pone solo el sistema. Su regla por defecto: 30 minutos, tope 5 por caso, ventana «cualquiera». Las versiones 1 y 2 no se tocan, ningún estudio cambia de versión y los estudios nuevos arrancan en la 3.
- **R108.2. Las causas de red van a la 33.** Cuando una llamada termina por una causa Q.850 34, 38, 41 o 42, `ari` la clasifica 33 si la versión del estudio la tiene y **6 No contesta** si no (los estudios en curso, en la 1 o la 2). Hasta hoy quedaban como 3 Ocupado u 8 Desconectado. Las demás causas se clasifican igual que antes.
- **R108.3. No gasta el tope del caso, pero tiene uno propio.** Una 33 no suma intentos del caso ni de la franja; suma a su propio contador, y la quinta cierra el caso por tope de disposición. No activa sustituto ni suplente.
- **R108.4. La cadena de secundarios de C105.** La 33 también hace pasar al número siguiente.
- **R108.5. Aviso de caída del tronco.** Si en los últimos 10 minutos hay al menos 20 llamadas originadas y más del 20 % terminó por una causa de red, aparece un aviso en **Observabilidad** y un cartel en la **Sala**: «Más del 20 % de las llamadas de los últimos 10 minutos fallan por la red del operador. Revisá el tronco antes de seguir». Se va solo cuando el porcentaje baja del umbral. Los tres valores se cambian en **Administración → Telefonía**. No pausa el discador. El inicio y el fin quedan como hechos, con el porcentaje.
- **R108.6. La causa Q.850 con su texto.** Una tabla única de causas en castellano («41 Falla temporaria»). El detalle de llamadas suma `causa_texto` al lado de `causa_fin`; la ficha del caso dice «causa 41, Falla temporaria» en cada intento que no conectó; la auditoría dice «Disposición de teléfono: 33 Falla de red telefónica (causa 41, Falla temporaria)».
- **P1, los dos entran.** El código SIP final (`sip_fin` en el detalle de llamadas), cuando Asterisk lo manda (DI-285), y las fallas de red por día en el tablero (DI-282).
- **P2 no entra.** La tabla de causas no se edita desde Administración y el aviso nunca pausa el discador.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión. Lo único que se hace aparte, una sola vez, es la parte G de esta guía (validar el CHECK de `invoke.evento`).

La guía supone aplicado C105 a C107 (`docs/DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md`): la base en la migración `0052` y su CHECK validado.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Una migración, **`0053_fallas_de_red_en_el_discado.sql`**, en una sola transacción (si falla, no cambia nada):<ul><li>**Candados.** Arranca con `lock_timeout` de 5 s y toma `invoke.evento` entera (esperando), y sin esperar `version_diccionario`, `estudio` y `tablero_dia`; si alguna está tomada, suelta todo y reintenta. Si en 5 s no los consigue, falla limpio: «la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr».</li><li>**La tabla de causas** `invoke.causa_q850`, con 19 causas y su texto; solo 34, 38, 41 y 42 marcadas «de red».</li><li>**La versión 3 del diccionario** (la última más uno, basada en la última), con las filas de la 2 copiadas tal cual más la 33 y su regla. La 33 pasa a ser obligatoria: un borrador de **Disposiciones** (C80) abierto antes del despliegue ya no se puede publicar. Un disparador nuevo, `evento_validar_falla_de_red`, rechaza una 33 que no venga del sistema con una causa de red.</li><li>**El núcleo** (`aplicar_evento_caso_0004`): una disposición que no cuenta como intento suma igual a su contador por disposición; el cierre por tope por caso mira solo las que cuentan. También cambian la cadena (`disposiciones_de_eslabon` suma la 33), las condiciones de suplente, el recálculo y `levantar_suplente`.</li><li>**La tasa de contacto del discador** (`tasa_contacto_observada`) y el tablero cuentan como intento solo lo que cuenta como intento. `invoke.tablero_dia` suma la columna `fallas_red` (los días anteriores quedan en 0; ver B5).</li><li>**La vista `invoke.llamada`** suma `causa_texto` y `sip_fin` al final; `detalle_llamadas` y `detalle_llamadas_sistema` se rehacen con esas dos columnas al lado de `causa_fin`.</li><li>**El aviso**: tres parámetros del sistema (`alerta_red_ventana_min` 10, `alerta_red_minimo_llamadas` 20, `alerta_red_umbral_pct` 20), la medición (`medicion_red_telefonica`), la evaluación (`evaluar_alerta_red`, que llama `ari`) y el disparador que la protege.</li><li>**Al final**, el CHECK `evento_tipo_check` con los dos tipos nuevos, `alerta_red_iniciada` y `alerta_red_terminada`: **queda `NOT VALID`** y se valida en la parte G.</li></ul>Los GRANT nuevos (SELECT de `causa_q850` a `invoke_app` e `invoke_lectura`; EXECUTE de `disposicion_falla_de_red`, `medicion_red_telefonica`, `alerta_red_vigente` y `evaluar_alerta_red` a `invoke_app`, y otra vez el de las dos funciones del detalle) ya están en `db/accesos_esperados.txt`. Ninguno a PUBLIC, y la aplicación no puede escribir la tabla de causas ni los hechos del aviso |
| Cloud Run | Se construyen las cuatro imágenes y se despliegan dos servicios y un trabajo:<ul><li>**`ari`, imagen nueva**: clasifica las causas de red con la 33 (le pregunta a la base, en la consulta que ya hace por cada llamada, `invoke.disposicion_falla_de_red`), guarda el texto de la causa y el código SIP, y evalúa el aviso cada 30 s en su latido. **Reiniciar `ari` corta las llamadas en curso.**</li><li>**`sala`, imagen nueva**: el cartel del aviso en la Sala (la foto trae `alerta_red`, y los dos hechos del aviso refrescan a todos los supervisores) y la causa con su texto en la ficha del caso.</li><li>**El trabajo `descargas`, imagen nueva**: el detalle de llamadas por la cola trae `causa_texto` y `sip_fin`, y la auditoría por la cola traduce la causa y los dos hechos del aviso. (El Excel del tablero, con «Fallas de red», lo arman las Functions: parte E.)</li><li>**`pacer` no**: su código no cambia (`invoke/dominio/pacer`, `latidos`, `sesiones`). La tasa de contacto que usa es una función de la base, que la `0053` reemplaza con la misma forma, e `invoke.estudio` no tiene columnas nuevas: su `SELECT *` sobre esa tabla no falla. No necesita imagen ni revisión nueva.</li></ul> |
| Functions | **Ninguna ruta nueva.** Cambian: `GET /api/observabilidad` (trae `alerta_red`, y los textos de las causas salen de la tabla única), `GET /api/parametros-globales` y `PUT /api/parametros-globales/{clave}` (las tres claves del aviso), la ficha del caso (la causa con su texto), el detalle de llamadas (dos columnas), la auditoría de caso y de estudio, y el tablero (`fallas_red`) con su Excel |
| Hosting | Administración (`admin.js`): la tarjeta **Aviso de caída del tronco** en **Telefonía**. Observabilidad (`observabilidad.js`): el cartel y la tarjeta del aviso. La consola de supervisión (`supervision.js`): el cartel de la Sala y la causa en la ficha. El puesto (`estacion.js`): la causa en el historial del caso. El tablero (`tablero.js`): **Fallas de red** y **Fallas de red por día** |

No cambia nada del PBX, de los Dockerfile, de `requirements.txt`, de las variables de Functions, de los secretos ni de `web/js/config.js`.

**Cambia el comportamiento en todos los estudios, no solo en los nuevos.** Contáselo a la coordinación antes de desplegar:

- **Los estudios en curso (en la versión 1 o la 2) no reciben la 33**: su versión no cambia (regla 12). Desde el despliegue, una falla de red en esos estudios queda como **6 No contesta**, con la regla y el tope del 6, y **sigue contando como intento**. Antes quedaba como 3 Ocupado (34 y 42) u 8 Desconectado (38 y 41). B1 lista cuántos estudios en campo hay en cada versión.
- **Solo los estudios creados después del despliegue** están en la versión 3. Ahí la 33 no gasta intentos: con el tronco caído, cada caso se reintenta a los 30 minutos y se cierra a la quinta falla de red. En la cadena de C105, con el tronco caído, un caso pasa por todos sus números en la misma asignación sin gastar intentos.
- **El discador predictivo** no cuenta la 33 en su tasa de contacto: durante una caída del tronco no sube el ritmo de discado.
- **Observabilidad** cambia textos: la causa 41 deja de decir «Falla temporal» y dice «Falla temporaria»; cambian también los de 1, 16, 17, 18, 19, 21, 28 y 42, y 2, 3, 20 y 22 ahora tienen texto. La fila **Fallas del tronco** (última hora, 34, 38, 41, 42, 44 y 47) y su regla del semáforo no cambian; el bloque **Telefonía, todo el sistema** se pinta además en rojo mientras hay un aviso de caída del tronco abierto.
- **El CDR del sistema anterior** (`cdr_compat`) muestra la 33 como `NO ANSWER`, y en la columna `disposicion`, `SIN_EQUIVALENTE:33`, como los otros códigos sin equivalente (30, 31 y 32).

## Cuándo y cuánto tarda

**Corta llamadas: va fuera de horario de campo, con la sala vacía y cero llamadas en curso.** Reiniciar `ari` (parte C2) corta las que estén en curso, y la especificación pide hacerlo fuera de horario. El `VALIDATE` de la parte G va fuera de horario por la misma razón que en las guías anteriores.

**Conviene aplicarlo antes del corte a Antel** (`docs/DESPLIEGUE - pasar el tronco de Twilio al de Antel.md`): así las primeras fallas del tronco nuevo ya se clasifican bien y el aviso puede avisar en la primera hora. Si el corte ya se hizo, no cambia nada de esta guía.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la copia de la base | No | 10 minutos |
| B | VM `pbx`: el estado, la foto de las versiones 1 y 2, la migración y la comparación | No | 15 minutos |
| C | Cloud Run: las imágenes, `ari` y `sala` | **Sí**: `ari` se reinicia y se cortan las llamadas en curso | 20 minutos |
| D | El trabajo `descargas` | No | 10 minutos |
| E | Functions | No | 5 minutos |
| F | Hosting | No | 10 minutos |
| G | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| H | Prueba de cada criterio: en pantalla, con llamadas reales y con los ejemplos del pedido en la base | Usa llamadas de prueba a dos teléfonos del equipo | 1 hora a 1 hora y media |
| I | La métrica de éxito, los días siguientes | No | 5 minutos por día |

**Cuánto tarda la migración.** Medido en una base descartable con PostgreSQL 16 y 2.400.000 eventos: la `0053` entera, 0,03 s. No recorre `invoke.evento`: el CHECK se repone `NOT VALID`. El `VALIDATE` de la parte G sí la recorre: 0,72 s con esos 2.400.000 eventos. En Cloud SQL contá de 3 a 5 veces más, como en las guías anteriores.

**El orden es obligatorio: C105 a C107 aplicado → copia (A) → estado y foto (B1, B2) → migración (B3) → comparación (B4) → `ari` y `sala` (C) → trabajo `descargas` (D) → Functions (E) → Hosting (F) → `VALIDATE` (G) → prueba (H).**

- **La base antes que `ari`. Nunca al revés.** El `ari` nuevo le pregunta a la base `invoke.disposicion_falla_de_red` cada vez que termina una llamada: sobre una base sin la `0053`, esa consulta falla y **ninguna llamada recibe su disposición**. Si B3 falla, no sigas con C.
- **`ari` y `sala` enseguida de la base.** Entre B3 y C2, el `ari` viejo sigue andando sobre la base nueva: clasifica las fallas de red como antes (3 u 8, la base las acepta) y nadie evalúa el aviso. Con la sala vacía no afecta a nadie.
- **Functions enseguida, en la misma ventana.** Las Functions viejas tienen consultas preparadas con `SELECT *` sobre `invoke.tablero_dia` y sobre `invoke.detalle_llamadas`, que cambian de forma: hasta que E las reemplaza, el tablero y el detalle de llamadas pueden fallar con «cached plan must not change result type». Fuera de horario nadie los mira.
- **El trabajo `descargas` antes que Functions**, como en las guías anteriores: desde E, un pedido de detalle o de auditoría lo arma el trabajo, y el viejo no trae `causa_texto` ni traduce los hechos del aviso.
- **Functions antes que Hosting.** La administración nueva guarda los tres parámetros del aviso, que las Functions viejas no aceptan.
- **El `VALIDATE` (G)**, fuera de horario y por `psql`, a mano y con el nombre de la restricción. **No uses un script genérico que valide todo lo que esté `NOT VALID`**: `telefono_discable` queda así **a propósito** (DI-44). Desde B3 hasta G, las líneas de C90 a C99, C101, C102 y C103, C100, C104, C105 a C107 y esta guía en el verificador dan ✘, porque miran el mismo `evento_tipo_check`, que la `0053` reemplaza. Es esperable.

**Lo que cambia para la sala apenas está desplegado:**

- **Encuestadores.** Nada que hacer distinto: la 33 no aparece entre las disposiciones que eligen. En el historial del caso, cada intento que no conectó dice la causa («causa 17, Usuario ocupado»). Al entrar tienen que recargar el puesto (F lo explica).
- **Supervisión.** Si el tronco se cae, la **Sala** muestra el cartel arriba del reparto. **No pausa el discador**: lo decide la supervisión (pausar el estudio, como siempre). La ficha del caso dice la causa de cada intento.
- **Administración.** La tarjeta **Aviso de caída del tronco** en **Telefonía**, y la tarjeta del aviso en **Observabilidad**. Los estudios nuevos están en la versión 3. En **Disposiciones**, la vigente es la 3; un borrador abierto antes del despliegue dice «El borrador está basado en la versión 2, que no tiene la disposición de teléfono 33 «Falla de red telefónica»: descartalo y cloná la vigente.».
- **Coordinación.** En el tablero, **Fallas de red** y **Fallas de red por día**. En el detalle de llamadas, `causa_texto` y `sip_fin`.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` (define `PROYECTO`, `REGION` y `ZONA`) y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo**, con la supervisión avisada de que **nadie entra al puesto** desde B3 hasta el final de F.
- Para la parte H:
  - un usuario **administrador** (abajo, Adm), un **supervisor** (abajo, Sup) y **una encuestadora de prueba** (abajo, Ana), cada uno en su navegador. Ana tiene que ser una usuaria de prueba, no una encuestadora real;
  - **dos teléfonos de gente del equipo** (abajo, los teléfonos A y B), con quien los atienda durante la prueba, y **un número que no exista** (abajo, el número X): un celular que la operadora no tenga asignado. Si no conocés ninguno, sirve uno con un dígito de menos, que da otra causa (ver H2).

**C105 a C107 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- La línea de `DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md` empieza con ✔.
- La de `DESPLIEGUE - C108 fallas de red en el discado.md` empieza con ✘: es lo que falta.
- Si C105 a C107 tiene ✘, aplicá antes esa guía. Si lo único que le falta es `restricción evento_tipo_check de invoke.evento validada`, hacé primero su parte G, que tarda 5 minutos. Así la parte G de esta guía parte de un CHECK validado.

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
ls web/js/config.js db/migrations/0053_fallas_de_red_en_el_discado.sql
ls db/migrations | tail -1
grep -c "evaluar_alerta_red" services/ari/main.py
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los dos archivos sin error, el segundo dice `0053_fallas_de_red_en_el_discado.sql` y el `grep` da un número mayor que `0`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de tocarla, una copia a mano con nombre:

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C108"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C108` y su estado es `SUCCESSFUL`.

**Si algo falla:** si el estado queda en `RUNNING`, esperá un minuto y repetí el `list`. Si dice `FAILED`, no sigas: el mensaje de la consola de Cloud SQL (Backups) dice por qué.

---

## Parte B — Base (VM `pbx`)

### B1. Entrar, pasar el repositorio a la versión nueva y el estado de la base

**Dónde:** tu máquina, para entrar; después, la VM.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0053_fallas_de_red_en_el_discado.sql && echo "la versión trae C108"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c108.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C108`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, los Dockerfile de Cloud Run ni las dependencias. (`services/ari` sí cambia, pero corre en Cloud Run: su imagen se construye en C1.)
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

Ahora, el estado de la base. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT reltuples::bigint FROM pg_class WHERE oid = 'invoke.evento'::regclass" -c \
  "SELECT max(version), (SELECT count(*) FROM invoke.diccionario_borrador) FROM invoke.version_diccionario" -c \
  "SELECT count(*) FROM invoke.disposicion_telefono WHERE codigo = 33" -c \
  "SELECT conname, convalidated FROM pg_constraint WHERE connamespace = 'invoke'::regnamespace AND conname IN ('evento_tipo_check', 'telefono_discable') ORDER BY conname" -c \
  "SELECT version_diccionario, count(*) FROM invoke.estudio WHERE estado IN ('activo', 'pausado') GROUP BY 1 ORDER BY 1" -c \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT pid, application_name, now() - xact_start, state, left(query, 60) FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '5 minutes'"
```

**Comprobá**, línea por línea:

1. `0052_tipos_de_pausa.sql`: la base está donde la deja C105 a C107.
2. Cuántos eventos hay, por ejemplo `4812033`: dice cuánto va a tardar el `VALIDATE` de G (unos 0,3 s por millón en la base descartable).
3. `2|0`: la última versión del diccionario es la 2 y no hay ningún borrador abierto en **Disposiciones**.
   - Si la primera cifra es mayor (la administración publicó otra versión con C80), la migración publica la siguiente: donde esta guía dice «versión 3», leé esa. No hace falta nada más.
   - Si la segunda es `1`, hay un borrador abierto. La migración no falla, pero después de ella ese borrador no se puede publicar (le falta la 33). Avisale a la administración: que lo publique antes de B3, o que después lo descarte y clone la vigente.
4. `0`: ninguna versión tiene todavía una disposición 33. Si da más, alguien ya aplicó la `0053` o cargó una 33 a mano: la migración aborta («la versión N del diccionario ya tiene un código 33») sin cambiar nada. Pará y averiguá.
5. `evento_tipo_check|t` y `telefono_discable|f`: el CHECK quedó validado por C105 a C107 y el de DI-44 sigue `NOT VALID`, como siempre.
6. Una línea por versión con estudios en campo, por ejemplo `1|3` y `2|14`: esos estudios **no reciben la 33**, y desde el despliegue sus fallas de red quedan como 6 No contesta (ver «Qué cambia»). Pasale los números a la coordinación.
7. Cuántos puestos están conectados. Para B3 tiene que ser `0`; ahora es solo para saber.
8. Ninguna línea: no hay transacciones abiertas hace más de 5 minutos. Si hay alguna, la migración la va a esperar hasta 5 s y va a fallar limpio. Si es de `invoke-*` (la aplicación), suele terminar sola en segundos. Si lleva mucho, averiguá qué es antes de seguir.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c108.commit)`.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes B, C, D, G, H e I y «Volver atrás» la vuelven a usar, y abajo se llama «la terminal de la VM». Las partes C, D, E y F van en otra terminal, en tu máquina.

Si la sesión se cortó, en tu máquina `source ~/invoke-despliegue.env` y `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap`, y ya en la VM:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(nombre) FROM invoke_meta.migracion"
```

**Comprobá:** `0052_tipos_de_pausa.sql` antes de B3, o `0053_fallas_de_red_en_el_discado.sql` después. Si `gcloud` pide credenciales, `gcloud auth login --no-launch-browser`, como en B1. Los archivos `~/c108-*` siguen en la VM.

### B2. La foto de las versiones 1 y 2, y cómo se clasificaron las fallas de red hasta hoy

**Dónde:** la terminal de la VM.

R108.1 pide que las versiones 1 y 2 queden iguales. **La foto**: una huella (`md5`) de todas las filas de las versiones 1 y 2, tabla por tabla (el documento, la versión, las disposiciones de teléfono y de encuesta y las reglas por defecto), y, por estudio, su versión y una huella de sus reglas de reintento. Las mismas consultas valen antes y después de migrar:

```bash
cat > ~/c108-foto.sql <<'EOF'
\pset footer off
SELECT 'diccionario', t.tabla, count(*), md5(string_agg(t.fila, '|' ORDER BY t.fila))
FROM (SELECT 'version_documento' AS tabla, x::text AS fila FROM invoke.version_documento x WHERE documento = 'diccionario' AND version IN (1, 2)
      UNION ALL SELECT 'version_diccionario', x::text FROM invoke.version_diccionario x WHERE version IN (1, 2)
      UNION ALL SELECT 'disposicion_telefono', x::text FROM invoke.disposicion_telefono x WHERE version_diccionario IN (1, 2)
      UNION ALL SELECT 'disposicion_encuesta', x::text FROM invoke.disposicion_encuesta x WHERE version_diccionario IN (1, 2)
      UNION ALL SELECT 'regla_reintento_defecto', x::text FROM invoke.regla_reintento_defecto x WHERE version_diccionario IN (1, 2)) t
GROUP BY t.tabla ORDER BY t.tabla;
SELECT 'estudio', e.codigo, e.estado, e.version_diccionario,
       (SELECT md5(COALESCE(string_agg(r::text, '|' ORDER BY r.codigo_telefono), '')) FROM invoke.regla_reintento r WHERE r.estudio_id = e.id)
FROM invoke.estudio e ORDER BY e.codigo;
EOF
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 \
  -f /h/c108-foto.sql > ~/c108-foto-antes.txt
grep '^diccionario|' ~/c108-foto-antes.txt
grep -c '^estudio|' ~/c108-foto-antes.txt
```

**Comprobá:** termina sin error; el primer `grep` da cinco líneas, una por tabla, con su cantidad de filas y su huella (por ejemplo `diccionario|disposicion_telefono|24|98ebda9f…`), y el segundo, cuántos estudios hay.

Ahora, **cómo quedaron clasificadas las fallas de red los últimos 30 días**: las llamadas que terminaron con causa 34, 38, 41 o 42, por la disposición que les puso el sistema. Es lo que C108 corrige de acá en adelante; lo de antes no cambia (es el log):

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT f.datos ->> 'causa' AS causa, d.datos ->> 'codigo' AS disposicion, count(*) FROM invoke.evento d JOIN invoke.evento f ON f.llamada_id = d.llamada_id AND f.tipo = 'llamada_finalizada' WHERE d.tipo = 'disposicion_telefono' AND d.ocurrido_en >= now() - interval '30 days' AND f.datos ->> 'causa' IN ('34', '38', '41', '42') GROUP BY 1, 2 ORDER BY 1, 2" \
  | tee ~/c108-fallas-antes.txt
```

**Comprobá:** una tabla, quizás vacía, con filas como `34 | 3 | 120` o `41 | 8 | 15`: cuántas fallas de red quedaron como Ocupado o Desconectado en el último mes. La parte I mira la misma cuenta después del despliegue, que tiene que dar 3 y 8 en cero.

### B3. Sin llamadas en curso, y la migración

**Dónde:** la terminal de la VM, en la misma sesión, **fuera de horario**.

Primero, que no haya nadie en el puesto ni llamadas en curso. Con la supervisión: que los encuestadores toquen **Salir**, o cerrales la sesión desde la consola (**Sala en vivo**, el puesto, **Cerrar sesión**).

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT count(*) FROM invoke.llamada WHERE finalizada_en IS NULL AND NOT descartada AND originada_en > now() - interval '2 hours'"
```

**Comprobá:** `0` y `0`: ningún puesto conectado y ninguna llamada en curso. Una sesión abandonada se cierra sola a los 90 segundos sin latido. Si la segunda no da `0`, esperá a que terminen: C2 las cortaría.

Ahora, la migración:

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0053_fallas_de_red_en_el_discado.sql` y termina con `accesos verificados`.

Y lo que dejó:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT max(nombre) FROM invoke_meta.migracion" -c \
  "SELECT version, basada_en, publicada_por FROM invoke.version_diccionario ORDER BY version DESC LIMIT 1" -c \
  "SELECT (SELECT count(*) FROM invoke.disposicion_telefono d WHERE d.version_diccionario = v.basada_en), (SELECT count(*) FROM invoke.disposicion_telefono d WHERE d.version_diccionario = v.version) FROM invoke.version_diccionario v WHERE v.publicada_por = 'migracion_0053'" -c \
  "SELECT codigo, etiqueta, comportamiento, estado, cuenta_intento, simbolo, activa_sustituto, sin_equivalente FROM invoke.disposicion_telefono WHERE codigo = 33" -c \
  "SELECT espera_min, tope, ventana FROM invoke.regla_reintento_defecto WHERE codigo_telefono = 33" -c \
  "SELECT count(*), string_agg(codigo::text, ',' ORDER BY codigo) FILTER (WHERE de_red) FROM invoke.causa_q850" -c \
  "SELECT count(*) FILTER (WHERE invoke.disposicion_falla_de_red(id) = 6), count(*) FROM invoke.estudio" -c \
  "SELECT string_agg(clave || '=' || valor, ' ' ORDER BY clave) FROM invoke.parametro_global WHERE clave LIKE 'alerta_red%'" -c \
  "SELECT conname, convalidated FROM pg_constraint WHERE connamespace = 'invoke'::regnamespace AND conname IN ('evento_tipo_check', 'telefono_discable') ORDER BY conname" -c \
  "SELECT pg_get_constraintdef(oid) LIKE '%''alerta_red_terminada''%' AND pg_get_constraintdef(oid) LIKE '%''tipo_pausa_configurado''%' FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'" -c \
  "SELECT string_agg(tgname, ' ' ORDER BY tgname) FROM pg_trigger WHERE tgname IN ('evento_validar_falla_de_red', 'evento_validar_alerta_red', 'estudio_defectos_version')" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.causa_q850', 'SELECT'), has_table_privilege('invoke_app', 'invoke.causa_q850', 'INSERT'), has_function_privilege('invoke_app', 'invoke.evaluar_alerta_red()', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke._evaluar_alerta_red(timestamptz)', 'EXECUTE')" -c \
  "SELECT count(*), sum(fallas_red) FROM invoke.tablero_dia" -c \
  "SELECT llamadas, fallas, ventana_min, minimo, umbral_pct, supera, baja FROM invoke.medicion_red_telefonica()" -c \
  "SELECT (SELECT id FROM invoke.alerta_red_vigente()) IS NULL"
```

**Comprobá**, consulta por consulta:

1. `0053_fallas_de_red_en_el_discado.sql`.
2. `3|2|migracion_0053`: la versión 3, basada en la 2 (o la siguiente de la que dijo B1).
3. `12|13`: la versión nueva tiene las disposiciones de teléfono de la anterior más una.
4. `33|Falla de red telefónica|20|reintentable|f|UD|f|t`: termina, es reintentable, no cuenta como intento, `UD`, no activa sustituto y no tiene equivalente en el CDR (R108.1).
5. `30|5|cualquiera`: su regla por defecto.
6. `19|34,38,41,42`: la tabla de causas, con las cuatro de red.
7. `N|N`, con `N` la cantidad de estudios: ninguno quedó en la versión nueva; en todos, una causa de red da 6 (R108.2).
8. `alerta_red_minimo_llamadas=20 alerta_red_umbral_pct=20 alerta_red_ventana_min=10`: los parámetros del aviso (R108.5).
9. `evento_tipo_check|f` y `telefono_discable|f`: el CHECK nuevo todavía no está validado (se valida en G) y el de DI-44 sigue `NOT VALID`, como antes.
10. `t`: el CHECK tiene los tipos nuevos y conserva el último de C107.
11. `estudio_defectos_version evento_validar_alerta_red evento_validar_falla_de_red`.
12. `t|f|t|f`: la aplicación lee la tabla de causas y no la escribe; puede pedir la evaluación del aviso, pero no la función interna que escribe los hechos.
13. Las filas del tablero y `0`: la columna nueva arranca en cero (B5 la llena para los días anteriores, si querés).
14. `0|0|10|20|20|f|f`: fuera de horario, ninguna llamada en los últimos 10 minutos, con los parámetros de arranque.
15. `t`: ningún aviso abierto.

**Si algo falla:**

- **`lock_not_available`** («la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr»): alguien tenía tomada `invoke.evento`, `version_diccionario`, `estudio` o `tablero_dia` más de 5 s. No cambió nada: repetí la migración. Si falla tres veces seguidas, mirá quién las tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
- **«la versión N del diccionario ya tiene un código 33»**: ver B1, punto 4. No cambió nada.
- Si falla por otra cosa, el mensaje dice por qué y la migración se deshizo entera. No sigas con C: el `ari` nuevo necesita la `0053`. Pasáselo a desarrollo.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.

**Volver atrás:** la migración no se deshace. Ver «Volver atrás», al final.

### B4. Comparar con la foto

**Dónde:** la terminal de la VM, enseguida de B3.

```bash
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 \
  -f /h/c108-foto.sql > ~/c108-foto-despues.txt
diff ~/c108-foto-antes.txt ~/c108-foto-despues.txt && echo "la foto es la misma"
```

**Comprobá:** imprime `la foto es la misma`. Es R108.1: las filas de las versiones 1 y 2 no cambiaron, ningún estudio cambió de versión y sus reglas de reintento son las mismas. `test_r108_1_las_versiones_1_y_2_quedan_iguales_un_test_compara_sus_filas_antes_y_despues` hace lo mismo en cada corrida de las pruebas.

**Si algo falla:** si `diff` muestra diferencias, no sigas con C y pasáselas a desarrollo. Una línea `estudio|…` distinta, con la sala vacía, quiere decir que alguien cambió las reglas de un estudio entre B2 y B3 desde **Parámetros**: mirá su historial antes de preocuparte.

### B5. Las fallas de red de los días anteriores en el tablero (opcional)

**Dónde:** la terminal de la VM, **fuera de horario**.

El tablero muestra **Fallas de red por día** desde la columna nueva de `invoke.tablero_dia`, que arranca en 0. El tablero rehace solo hoy y ayer cada vez que alguien lo abre; los días anteriores quedan en 0 hasta que se rehace el estudio entero. Rehacerlo cuenta las fallas de red de todo el campo, también las que entonces quedaron como 3 u 8 (se cuentan por causa, no por disposición). Las demás columnas no tienen que cambiar: el script lo compara.

```bash
cat > ~/c108-tablero.sql <<'EOF'
\pset footer off
SELECT e.codigo, count(t.dia),
       md5(COALESCE(string_agg((t.dia, t.franja, t.llamadas, t.conectadas, t.abandonadas, t.fp_amd, t.amd_maquina, t.intentos, t.contactos,
                                t.contactos_humanos, t.descartadas, t.completas, t.completas_fuera_marco, t.frescos, t.reintentos)::text,
                               '|' ORDER BY t.dia, t.franja), ''))
FROM invoke.estudio e LEFT JOIN invoke.tablero_dia t ON t.estudio_id = e.id
WHERE e.estado <> 'borrador' AND e.estado <> 'cerrado' GROUP BY e.codigo ORDER BY 1;
EOF
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 -f /h/c108-tablero.sql > ~/c108-tablero-antes.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c "\timing on" -c \
  "SELECT e.codigo, invoke.reconstruir_tablero(e.id) FROM invoke.estudio e WHERE e.estado IN ('activo', 'pausado') ORDER BY 1"
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 -f /h/c108-tablero.sql > ~/c108-tablero-despues.txt
diff ~/c108-tablero-antes.txt ~/c108-tablero-despues.txt && echo "el tablero es el mismo, con las fallas de red"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, sum(t.fallas_red) AS fallas_de_red FROM invoke.tablero_dia t JOIN invoke.estudio e ON e.id = t.estudio_id GROUP BY e.codigo HAVING sum(t.fallas_red) > 0 ORDER BY 1"
```

**Comprobá:** una línea por estudio en campo y, abajo, el tiempo de todos (`Time: …`); `el tablero es el mismo, con las fallas de red`; y una tabla con los estudios que tuvieron fallas de red, que se compara con `~/c108-fallas-antes.txt` (aquella, de los últimos 30 días; esta, de todo el campo).

**Si algo falla:** si el `diff` muestra un estudio, mirá si es uno en la versión 1 o la 2 con días de hoy o de ayer y si alguien trabajó en el medio. Si no, pasáselo a desarrollo: el tablero quedó rehecho igual, y los reportes oficiales no lo leen (DI-48).

**Volver atrás:** no hace falta: es una proyección que se rehace desde los eventos.

---

## Parte C — Cloud Run: `ari` y `sala`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1, **enseguida de B**.

### C1. Las imágenes

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usan tres: `ari` y `sala` acá, y `descargas` en la parte D.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
for s in ari sala descargas; do
  gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/$s --include-tags --format='value(tags)' | grep -c $ETIQUETA
done
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y el `for` da tres veces `1`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1. Mientras tanto, el `ari` viejo sigue andando sobre la base nueva (clasifica como antes).

### C2. `ari` y `sala` nuevos

`gcloud run services update` cambia la imagen y conserva cuenta, red, secretos y variables. La revisión actual de cada servicio queda anotada para «Volver atrás». **Este paso corta las llamadas en curso**, al reiniciar `ari`. El `pacer` no se toca (ver «Qué cambia»).

Primero, en la terminal de la VM, que siga sin haber llamadas:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.llamada WHERE finalizada_en IS NULL AND NOT descartada AND originada_en > now() - interval '2 hours'"
```

**Comprobá:** `0`.

Después, en tu máquina:

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
for s in ari sala; do
  gcloud run services describe $s --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/$s-antes-c108.txt
done
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
```

**Comprobá:**

- El `for` muestra dos revisiones, una por servicio: son las de «Volver atrás».
- Los dos `update` terminan sirviendo el 100 % del tráfico.

Dos minutos después, los logs:

```bash
source ~/invoke-despliegue.env
gcloud run services logs read ari --region=$REGION --limit=50 | grep -c "conectado a ARI"
gcloud run services logs read ari --region=$REGION --limit=200 | grep -c "no se pudo evaluar el aviso de caída del tronco"
echo "sala: $(gcloud run services logs read sala --region=$REGION --limit=200 | grep -c 'cached plan must not change result type')"
gcloud run services logs read ari --region=$REGION --limit=30
gcloud run services logs read sala --region=$REGION --limit=30
```

**Comprobá:**

- El primer número es mayor que `0`: `ari` volvió a conectarse a Asterisk.
- El segundo es `0`: `ari` evalúa el aviso cada 30 s sin error. Fuera de horario no dice nada más: el aviso no aparece sin llamadas.
- `sala: 0`, o un número que no crece si repetís el `echo` a los cinco minutos.
- Los logs más recientes no muestran errores. Los puestos y la consola reconectan solos.

Y en la terminal de la VM, los latidos y **el momento del despliegue**, que usa la parte I:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT servicio, revision, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio IN ('ari', 'sala') ORDER BY servicio, visto_en DESC" -c \
  "SELECT invoke.salud_sistema()"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()" | tee ~/c108-corte.txt
```

**Comprobá:** al menos una línea de cada servicio con su revisión nueva y `hace_s` menor que 60; la salud da `t`; y `~/c108-corte.txt` tiene la fecha y hora de ahora. Desde ese momento, las fallas de red se clasifican con la regla nueva.

**Si algo falla:** ver «Si algo falla». Para volver a la revisión anterior de un servicio, «Volver atrás», punto 4.

---

## Parte D — El trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. La imagen es la de C1.

`gcloud run jobs update` cambia la imagen y conserva la cuenta, la red, los secretos y las variables. La imagen actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c108.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c108.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT revision, datos, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1"
```

Una línea con la revisión nueva, `"fase": "termino"`, `"resultado": "ok"` y `hace_s` de unos pocos minutos como mucho.

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`). Sin el trabajo nuevo **no sigas con E**.

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c108.txt)`. Antes, leé «Volver atrás», al final, punto 3.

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

C108 no tiene rutas nuevas: lo que cambia es lo que devuelven las de siempre, y sin sesión no se ve. Se comprueba que el despliegue terminó y que las rutas responden; lo que devuelven, en F2 y en la parte H.

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in observabilidad parametros-globales; do
  curl -s -o /dev/null -w "GET $ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
gcloud functions describe api --region=southamerica-east1 --format='value(updateTime)'
date -u
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `GET observabilidad 401` y `GET parametros-globales 401` (falta el token de sesión).
3. Una fecha y hora en UTC de hace unos minutos, cercana a la del `date -u`: la función `api` es la nueva. Si `gcloud` no la encuentra, mirá la misma fecha en la consola de Firebase → Functions.

**Si algo falla:** si la fecha es vieja, el despliegue no terminó: repetí E1. No sigas con F hasta que sea la de hoy.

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
for js in "observabilidad.js:export function textoAlertaRed" observabilidad.js:obs-aviso-red supervision.js:alerta-red supervision.js:causa_descripcion estacion.js:causa_descripcion admin.js:alerta_red_umbral_pct admin.js:card-aviso-red tablero.js:fallas_red; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c -- "${js#*:}")"
done
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Ocho líneas, todas con un número mayor que `0`: Observabilidad (el cartel y la tarjeta del aviso), la consola (el cartel de la Sala y la causa en la ficha), el puesto (la causa en el historial), la administración (la tarjeta de Telefonía) y el tablero (las fallas de red) están publicados.
- La línea de `DESPLIEGUE - C108 fallas de red en el discado.md` empieza con ✘, con `(+ a mano: …)` al lado (el verificador no distingue las Functions de C108: no hay rutas nuevas, y ya las comprobaste en E2), y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada — sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario`. Es la parte G. Las de C90 a C99, C101, C102 y C103, C100, C104 y C105 a C107 dicen lo mismo. Si dice algo más, mirá qué: `imagen de ari con 0b8e2a7` o `imagen de sala con 0b8e2a7` es C2, `imagen de descargas con 0b8e2a7` es D y una marca de `web/js` es F.

En el navegador, como Adm (recargá con Ctrl+Shift+R, o Cmd+Shift+R en macOS):

- **Administración → Telefonía**: la tarjeta **Aviso de caída del tronco**, con **Ventana del aviso (minutos)** en `10`, **Mínimo de llamadas en la ventana** en `20` y **Umbral de fallas de red (%)** en `20`. Si la tarjeta está pero los campos vacíos, las Functions son las viejas: volvé a E.
- **Administración → Observabilidad**: la tarjeta **Aviso de caída del tronco**, en verde, **Sin aviso**, con «Ahora: 0 de 0 llamadas (sin dato) terminaron por la red del operador en los últimos 10 minutos. Hacen falta al menos 20 para que el aviso aparezca o se vaya.» y «Todavía no hubo ningún aviso.».

**Que recarguen.** A todos: que recarguen el puesto, la consola, Administración y el tablero. Contales:

- A los encuestadores: nada cambia en lo que hacen; el historial del caso dice la causa de cada intento que no conectó.
- A la supervisión: el cartel del aviso en la Sala, qué hacer si aparece («Si aparece el aviso», en la parte H6) y que no pausa nada solo.
- A la coordinación y la administración: los estudios en curso clasifican las fallas de red como 6 No contesta y los nuevos como 33; la tarjeta de Telefonía; el tablero y el detalle de llamadas con las columnas nuevas.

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
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo: en la base descartable, 0,72 s con 2.400.000 eventos; en Cloud SQL, algo más (B1 dice cuántos eventos hay).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de C90 a C99, de C101, de C102 y C103, de C100, de C104 y de C105 a C107 empiezan con ✔, y la de `DESPLIEGUE - C108 fallas de red en el discado.md` también, con su `+ a mano` de Functions.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`, un `CREATE INDEX CONCURRENTLY` que sigue corriendo). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_0053_check_not_valid_y_validarlo_pasa`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte H — Prueba de cada criterio

**Dónde:** los navegadores de «Qué necesitás» y la terminal de la VM. Las llamadas van a los teléfonos A y B y al número X: hacelas fuera de horario o con la sala sin llamadas reales. El estudio de prueba se marca como prueba o capacitación, así no aparece en los reportes de campo.

**Qué se prueba dónde.** Una falla de red de verdad no se puede provocar sin romper el tronco. Por eso:

- **Con llamadas reales** (H2): que las causas que no son de red se clasifican igual que antes, y que la causa con su texto aparece en la ficha, el detalle de llamadas y la auditoría (R108.2 y R108.6).
- **Con los ejemplos del pedido, en la base de producción y sin dejar nada** (H4): las causas de red (R108.2), el tope propio (R108.3), la cadena (R108.4) y el aviso (R108.5). Corre las funciones reales de la base sobre estudios que se crean y se borran en la misma transacción, que termina con `ROLLBACK`: nadie los ve, ni siquiera `ari`.
- **En pantalla** (H1, H3 y H5): la versión 3, la 33 que el encuestador no ve, la tarjeta del aviso y sus tres valores, que se cambian y se vuelven a poner.
- **La primera caída real** la cuenta la parte I.

Las pruebas automáticas que se nombran en cada paso corren los mismos ejemplos en cada cambio.

### H1. R108.1: el estudio nuevo está en la versión 3

1. Adm: **Administración → Estudios → Nuevo estudio**. Código `C108_PRUEBA`, nombre «Prueba C108», modo **preview**, y marcá **Es una prueba o capacitación (no sale en reportes)**. Guardá.
2. En **Parámetros**, la tabla **Reintentos por disposición** tiene la fila **33 Falla de red telefónica**, con espera 30, tope 5 y ventana «cualquiera».
3. Prendé **Usa grupos de sustitutos** (en **Estudio y muestra**) y elegí un modo de suplentes: en la tarjeta **Cuándo se pasa a suplente** no hay ninguna fila 33. Apagá **Usa grupos de sustitutos** y guardá.
4. Asigná a Ana al estudio, cargá un cuestionario de prueba de una pantalla y publicalo, y activá el estudio.
5. **Administración → Disposiciones**: la vigente es la versión 3, y en sus disposiciones de teléfono está la 33 «Falla de red telefónica».

En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT e.version_diccionario, invoke.disposicion_falla_de_red(e.id), r.espera_min, r.tope, r.ventana FROM invoke.estudio e JOIN invoke.regla_reintento r ON r.estudio_id = e.id AND r.codigo_telefono = 33 WHERE e.codigo = 'C108_PRUEBA'"
```

**Comprobá:** `3|33|30|5|cualquiera`: un estudio creado después del despliegue tiene la versión 3 y la disposición 33, y una causa de red le da 33. Lo mismo prueban `test_r108_1_un_estudio_creado_despues_del_despliegue_tiene_la_version_3_y_la_disposicion_33` y `test_r108_1_en_c93_falla_de_red_no_se_ofrece_como_condicion_de_suplente`.

### H2. R108.2 y R108.6: llamadas reales, la causa en la ficha, el detalle y la auditoría

1. Adm: cargá en `C108_PRUEBA` una guía de tres casos con estas filas (identificador y teléfono): `H2A` con el teléfono A, `H2B` con el teléfono B y `H2X` con el número X.
2. Ana entra al puesto, elige «Prueba C108» y toma un caso. Según cuál le toque:
   - **`H2A`**: **Llamar**, y quien tiene el teléfono A **no atiende** hasta que se corte solo.
   - **`H2B`**: **Llamar**, y quien tiene el teléfono B **rechaza** la llamada (botón de cortar mientras suena).
   - **`H2X`**: **Llamar** al número que no existe.
3. Después de cada una, la ficha del caso en el puesto, en el historial, dice al lado de la disposición la causa con su texto, por ejemplo « · causa 17, Usuario ocupado». Sup, en **Sala en vivo**, abre la ficha del mismo caso y ve lo mismo.

En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT c.identificador AS caso, l.causa_fin, l.causa_texto, l.sip_fin, d.datos ->> 'codigo' AS disposicion, d.datos ->> 'causa_texto' AS texto_en_el_hecho FROM invoke.llamada l JOIN invoke.caso c ON c.id = l.caso_id JOIN invoke.estudio e ON e.id = l.estudio_id LEFT JOIN invoke.evento d ON d.llamada_id = l.llamada_id AND d.tipo = 'disposicion_telefono' WHERE e.codigo = 'C108_PRUEBA' ORDER BY l.originada_en"
```

**Comprobá:** una fila por llamada, con la causa, su texto de la tabla, el mismo texto guardado en el hecho de la disposición, y la disposición **igual que antes de C108** (R108.2):

| Causa que suele dar | Texto | Disposición |
| --- | --- | --- |
| `H2A`, no atiende: 19, 18 o 16 | «No atiende (timbró)», «El usuario no responde» o «Liberación normal» | 6 No contesta |
| `H2B`, rechaza: 17 o 21 | «Usuario ocupado» o «Llamada rechazada» | 3 Ocupado (17) o 6 No contesta (21) |
| `H2X`, no existe: 1, o 28 con un dígito de menos | «Número no asignado» o «Formato de número inválido» | 7 Fuera de servicio |

La causa exacta la decide el operador: si da otra, mirá que el texto sea el de la tabla (o «causa no descripta» si no está) y que la disposición sea la que daba antes. Si da 34, 38, 41 o 42, es una falla de red de verdad: la disposición tiene que ser **33**.

**`sip_fin`** es el código SIP final (P1): con `H2X` suele ser `404` y con `H2B`, `486` o `603`. **Si queda vacío no es un error**: quiere decir que el Asterisk del PBX no manda ese dato en el evento que consume `ari` (DI-285), y C108 lo guarda solo cuando viene. Anotalo para desarrollo.

Después:

4. Sup: **Supervisión → Detalle de llamadas**, estudio «Prueba C108», el rango de hoy, formato **INVOKE 2**, **Descargar el CSV** (con tres llamadas la descarga es directa). En el archivo, al lado de `causa_fin`, las columnas `causa_texto` y `sip_fin`, con lo mismo que la consulta de arriba (R108.6; `test_r108_6_la_exportacion_del_detalle_de_llamadas_trae_causa_fin_41_y_causa_texto_falla_temporaria`).
5. Sup: **Auditoría → Auditoría de caso**, estudio «Prueba C108», el teléfono B, **Buscar**. La historia dice, por ejemplo, «Llamada finalizada (causa 17, Usuario ocupado)» y, con autor `sistema`, «Disposición de teléfono: 3 Ocupado (causa 17, Usuario ocupado)» (`test_r108_6_auditoria_disposicion_automatica_con_causa`).
6. Ana: en una llamada que atienda alguien (cualquiera de los teléfonos A o B, que esta vez atienden), al terminar, los botones para clasificar no tienen ninguno «Falla de red telefónica» (R108.1; `test_r108_1_la_33_no_aparece_entre_las_disposiciones_que_el_encuestador_puede_elegir`).

### H3. Observabilidad y el tablero

1. Adm: **Administración → Observabilidad**. En **Telefonía, todo el sistema**, la tabla **Causas de fin más frecuentes hoy** muestra las causas de H2 con el texto de la tabla («17 Usuario ocupado»). La tarjeta **Aviso de caída del tronco** dice **Sin aviso** y «Ahora: N de M llamadas (…) terminaron por la red del operador en los últimos 10 minutos.», con las llamadas de H2 si fueron hace menos de 10 minutos.
2. Adm: **Tablero → Operativo**, estudio «Prueba C108». El indicador **Fallas de red** en `0`, con «Causas Q.850 34, 38, 41 y 42. No cuentan como intento.», y la tarjeta **Fallas de red por día** con el día de hoy (P1; `test_p1_tablero_fallas_de_red_por_dia`).

### H4. R108.2 a R108.5: los ejemplos del pedido, en la base y sin dejar nada

**Dónde:** la terminal de la VM, fuera de horario.

El script crea cinco estudios de prueba, sus casos y sus llamadas, y escribe lo mismo que escribe `ari` cuando una llamada termina por una causa de red (la disposición la elige con `invoke.disposicion_falla_de_red`, la consulta de `ari`). Mira la proyección de cada caso y, para el aviso, mide y evalúa con un reloj fijo en 2001, donde no hay ninguna llamada real. **Todo va en una transacción que termina con `ROLLBACK`**: nada de esto se confirma, así que no queda ningún estudio, caso, llamada ni aviso, ni lo ven la sala, `ari` o los reportes. Mientras corre (un segundo), la evaluación del aviso de `ari` espera.

```bash
cat > ~/c108-prueba-red.sql <<'EOF'
-- C108, parte H4: los ejemplos del pedido con causas de red, en una transacción que termina con ROLLBACK.
\set ON_ERROR_STOP 1
\pset footer off
\pset tuples_only on
\pset format unaligned
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';
SELECT 'en fila con la evaluación de ari' FROM pg_advisory_xact_lock(hashtextextended('invoke.alerta_red', 0));
SELECT (SELECT id FROM invoke.alerta_red_vigente()) IS NULL AS sin_aviso \gset
\if :sin_aviso
\else
  \echo '✘ hay un aviso de caída del tronco abierto: la prueba del aviso no se puede correr así. No cambió nada.'
  ROLLBACK;
  \quit
\endif

CREATE FUNCTION pg_temp.ok(p_que text, p_cond boolean, p_dio text) RETURNS text LANGUAGE sql AS $$
  SELECT CASE WHEN p_cond THEN '✔ ' || p_que ELSE '✘ ' || p_que || ' — dio: ' || COALESCE(p_dio, 'nada') END
$$;

CREATE FUNCTION pg_temp.estudio(p_codigo text, p_version smallint, p_cadena boolean) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE e bigint;
BEGIN
  INSERT INTO invoke.estudio (codigo, nombre, es_estudio, modo_discado, tope_intentos_caso, tope_intentos_franja,
                              llamar_secundarios, version_diccionario)
  VALUES (p_codigo, 'Prueba C108 (se deshace)', false, 'power', 10, 10, p_cadena,
          COALESCE(p_version, invoke.ultima_version_diccionario()))
  RETURNING id INTO e;
  DELETE FROM invoke.franja WHERE estudio_id = e;
  INSERT INTO invoke.franja VALUES (e, 'todo', '00:00', '23:59:59');
  INSERT INTO invoke.cuestionario (estudio_id, version, definicion, publicado_en) VALUES (e, 1,
    '{"formato": 1, "id": "c108", "nombre": "C108", "bloques": [{"id": "B", "pantallas": [{"id": "S1", "preguntas": [{"id": "P1", "tipo": "simple", "texto": "P1", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}]}]}',
    now());
  UPDATE invoke.estudio SET estado = 'activo' WHERE id = e;
  INSERT INTO invoke.guia (estudio_id, nombre, semilla) VALUES (e, 'base', 7);
  RETURN e;
END $$;

CREATE FUNCTION pg_temp.caso(p_estudio bigint, VARIADIC p_numeros text[]) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE c bigint;
BEGIN
  INSERT INTO invoke.caso (estudio_id, guia_id, propiedades)
  VALUES (p_estudio, (SELECT id FROM invoke.guia WHERE estudio_id = p_estudio), '{}') RETURNING id INTO c;
  FOR i IN 1 .. array_length(p_numeros, 1) LOOP
    INSERT INTO invoke.telefono (caso_id, estudio_id, numero, orden) VALUES (c, p_estudio, p_numeros[i], i);
  END LOOP;
  RETURN c;
END $$;

-- Una vuelta del pacer con lugar para una llamada, y lo que escribe ari cuando termina sin conectar.
CREATE FUNCTION pg_temp.llamada(p_estudio bigint, p_causa int, OUT caso_id bigint, OUT numero text, OUT llamada_id uuid,
                                OUT codigo smallint) LANGUAGE plpgsql AS $$
BEGIN
  SELECT r.caso_id, r.numero_normalizado, r.llamada_id INTO caso_id, numero, llamada_id
  FROM invoke.reservar_casos_pacer(p_estudio, 1) r;
  IF llamada_id IS NULL THEN
    RETURN;
  END IF;
  codigo := CASE WHEN EXISTS (SELECT 1 FROM invoke.causa_q850 q WHERE q.codigo = p_causa AND q.de_red)
                 THEN invoke.disposicion_falla_de_red(p_estudio) ELSE 6 END;
  INSERT INTO invoke.evento (tipo, caso_id, llamada_id, datos)
  VALUES ('llamada_finalizada', caso_id, llamada_id, jsonb_build_object('causa', p_causa));
  INSERT INTO invoke.evento (tipo, caso_id, llamada_id, autor, datos)
  VALUES ('disposicion_telefono', caso_id, llamada_id, 'sistema', jsonb_build_object(
    'codigo', codigo, 'automatica', true, 'causa', p_causa,
    'causa_texto', (SELECT q.texto FROM invoke.causa_q850 q WHERE q.codigo = p_causa)));
END $$;

CREATE TEMP TABLE c108_id (clave text PRIMARY KEY, id bigint) ON COMMIT DROP;
CREATE TEMP TABLE c108_llamada (orden serial, clave text, caso_id bigint, numero text, llamada_id uuid, codigo smallint)
  ON COMMIT DROP;

-- R108.1 y R108.2: un estudio nuevo está en la versión 3; uno en la 2 sigue con 6.
INSERT INTO c108_id VALUES ('e1', pg_temp.estudio('C108_PRUEBA_1', NULL, false)),
                           ('e2', pg_temp.estudio('C108_PRUEBA_V2', 2::smallint, false));
SELECT pg_temp.ok('R108.1 un estudio nuevo está en la versión 3 y tiene la regla de la 33 (30 minutos, tope 5, cualquiera)',
  e.version_diccionario = 3 AND (r.espera_min, r.tope, r.ventana) = (30, 5, 'cualquiera'),
  e.version_diccionario || ' ' || COALESCE(r.espera_min || '/' || r.tope || '/' || r.ventana, 'sin regla'))
FROM invoke.estudio e LEFT JOIN invoke.regla_reintento r ON r.estudio_id = e.id AND r.codigo_telefono = 33
WHERE e.id = (SELECT id FROM c108_id WHERE clave = 'e1');
SELECT pg_temp.ok('R108.2 las causas de red dan 33 en la versión 3 y 6 en la 2',
  invoke.disposicion_falla_de_red(a.id) = 33 AND invoke.disposicion_falla_de_red(b.id) = 6,
  invoke.disposicion_falla_de_red(a.id) || ' y ' || invoke.disposicion_falla_de_red(b.id))
FROM c108_id a, c108_id b WHERE a.clave = 'e1' AND b.clave = 'e2';
SELECT pg_temp.ok('R108.3 la 33 no se ofrece como condición de suplente',
  NOT EXISTS (SELECT 1 FROM invoke.condiciones_suplente((SELECT id FROM c108_id WHERE clave = 'e1')) x
              WHERE x.tabla = 'telefono' AND x.codigo = 33), 'aparece');

-- R108.3, el ejemplo: un caso con 2 intentos recibe tres fallas de red seguidas.
INSERT INTO c108_id SELECT 'c1', pg_temp.caso(id, '099 108 001') FROM c108_id WHERE clave = 'e1';
UPDATE invoke.regla_reintento SET espera_min = 0
WHERE estudio_id = (SELECT id FROM c108_id WHERE clave = 'e1') AND codigo_telefono IN (6, 33);
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'r3-no-atiende', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 19) l WHERE clave = 'e1';
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'r3-no-atiende', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 19) l WHERE clave = 'e1';
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'r3-red', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 41) l WHERE clave = 'e1';
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'r3-red', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 41) l WHERE clave = 'e1';
UPDATE invoke.regla_reintento SET espera_min = 30
WHERE estudio_id = (SELECT id FROM c108_id WHERE clave = 'e1') AND codigo_telefono = 33;
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'r3-red', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 41) l WHERE clave = 'e1';
SELECT pg_temp.ok('R108.2 en la versión 3, causa 41 queda como 33 Falla de red telefónica, con su texto',
  count(*) = 3 AND bool_and(d.datos ->> 'codigo' = '33' AND d.datos ->> 'causa_texto' = 'Falla temporaria'),
  string_agg(d.datos::text, ' '))
FROM c108_llamada l JOIN invoke.evento d ON d.llamada_id = l.llamada_id AND d.tipo = 'disposicion_telefono'
WHERE l.clave = 'r3-red';
SELECT pg_temp.ok('R108.3 sigue con 2 intentos, {"6": 2, "33": 3}, pendiente y reprogramado a los 30 minutos',
  ce.intentos = 2 AND ce.intentos_por_disposicion = '{"6": 2, "33": 3}' AND ce.estado = 'pendiente'
  AND ce.disponible_desde = (SELECT max(ocurrido_en) FROM invoke.evento
                             WHERE caso_id = ce.caso_id AND tipo = 'disposicion_telefono') + interval '30 minutes',
  ce.intentos || ' ' || ce.intentos_por_disposicion || ' ' || ce.estado || ' ' || ce.disponible_desde)
FROM invoke.caso_estado ce WHERE ce.caso_id = (SELECT id FROM c108_id WHERE clave = 'c1');
SELECT pg_temp.ok('R108.6 la vista de llamadas trae causa_fin 41 y causa_texto Falla temporaria',
  bool_and(v.causa_fin = '41' AND v.causa_texto = 'Falla temporaria'), string_agg(v.causa_fin || ' ' || v.causa_texto, ', '))
FROM c108_llamada l JOIN invoke.llamada v ON v.llamada_id = l.llamada_id WHERE l.clave = 'r3-red';

-- R108.3: la quinta falla de red del caso lo cierra con tope_disposicion.
INSERT INTO c108_id VALUES ('e3', pg_temp.estudio('C108_PRUEBA_3', NULL, false));
INSERT INTO c108_id SELECT 'c3', pg_temp.caso(id, '099 108 003') FROM c108_id WHERE clave = 'e3';
UPDATE invoke.regla_reintento SET espera_min = 0
WHERE estudio_id = (SELECT id FROM c108_id WHERE clave = 'e3') AND codigo_telefono = 33;
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'cinco', l.* FROM c108_id, unnest(ARRAY[34, 38, 41, 42, 41]) WITH ORDINALITY c(causa, n),
     LATERAL pg_temp.llamada(id, c.causa) l
WHERE clave = 'e3';
SELECT pg_temp.ok('R108.3 la quinta falla de red lo cierra con tope_disposicion, con 0 intentos',
  ce.estado = 'cerrado' AND ce.motivo_cierre = 'tope_disposicion' AND ce.intentos = 0
  AND ce.intentos_por_disposicion = '{"33": 5}',
  ce.estado || ' ' || COALESCE(ce.motivo_cierre, '-') || ' ' || ce.intentos || ' ' || ce.intentos_por_disposicion)
FROM invoke.caso_estado ce WHERE ce.caso_id = (SELECT id FROM c108_id WHERE clave = 'c3');
SELECT pg_temp.ok('R108.3 ninguna 33 activó un suplente', count(*) = 0, count(*)::text)
FROM invoke.evento WHERE tipo = 'suplente_activado' AND caso_id IN (SELECT id FROM c108_id WHERE clave IN ('c1', 'c3'));

-- R108.4: en la cadena de C105, la 33 hace pasar al número siguiente.
INSERT INTO c108_id VALUES ('e4', pg_temp.estudio('C108_PRUEBA_4', NULL, true));
INSERT INTO c108_id SELECT 'c4', pg_temp.caso(id, '099 108 101', '099 108 102') FROM c108_id WHERE clave = 'e4';
UPDATE invoke.regla_reintento SET espera_min = 120
WHERE estudio_id = (SELECT id FROM c108_id WHERE clave = 'e4') AND codigo_telefono = 6;
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'cadena-principal', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 41) l WHERE clave = 'e4';
INSERT INTO c108_llamada (clave, caso_id, numero, llamada_id, codigo)
SELECT 'cadena-secundario', l.* FROM c108_id, LATERAL pg_temp.llamada(id, 19) l WHERE clave = 'e4';
SELECT pg_temp.ok('R108.4 la 33 del principal pasa al secundario sin soltar el caso',
  string_agg(l.numero, ' ' ORDER BY l.orden) = '99108101 99108102'
  AND (SELECT (d.datos #>> '{eslabon,sigue}')::boolean FROM invoke.evento d
       WHERE d.llamada_id = min(l.llamada_id::text) FILTER (WHERE l.clave = 'cadena-principal')::uuid
         AND d.tipo = 'disposicion_telefono'),
  string_agg(l.numero, ' ' ORDER BY l.orden))
FROM c108_llamada l WHERE l.clave LIKE 'cadena-%';
SELECT pg_temp.ok('R108.4 la cadena termina con 1 intento y se reprograma con la regla del principal, la 33 (30 minutos)',
  ce.intentos = 1 AND ce.estado = 'pendiente' AND ce.intentos_por_disposicion = '{"6": 1, "33": 1}'
  AND ce.disponible_desde = (SELECT max(ocurrido_en) FROM invoke.evento
                             WHERE caso_id = ce.caso_id AND tipo = 'disposicion_telefono') + interval '30 minutes',
  ce.intentos || ' ' || ce.estado || ' ' || ce.intentos_por_disposicion || ' ' || ce.disponible_desde)
FROM invoke.caso_estado ce WHERE ce.caso_id = (SELECT id FROM c108_id WHERE clave = 'c4');

-- R108.5: el aviso, con un reloj fijo en 2001. Tanda A: 30 llamadas originadas hace 19 a 15 minutos, 9 con causa 41
-- (30 %). Tanda B: 30 hace 5 a 1 minutos, 4 con causa 41 (13 %). Las demás terminan con 16. Tanda C, un día después:
-- 10 llamadas, las 10 con causa 41.
INSERT INTO c108_id VALUES ('e5', pg_temp.estudio('C108_PRUEBA_5', NULL, false));
CREATE TEMP TABLE c108_tanda ON COMMIT DROP AS
SELECT t.n, t.ocurrido, t.causa, gen_random_uuid() AS llamada_id,
       pg_temp.caso((SELECT id FROM c108_id WHERE clave = 'e5'), '099 2' || lpad(t.n::text, 5, '0')) AS caso_id
FROM (SELECT n, timestamptz '2001-01-01 12:00:00+00' - interval '19 minutes' + (n - 1) * interval '8 seconds' AS ocurrido,
             CASE WHEN n <= 9 THEN 41 ELSE 16 END AS causa FROM generate_series(1, 30) n
      UNION ALL
      SELECT n, timestamptz '2001-01-01 12:00:00+00' - interval '5 minutes' + (n - 31) * interval '8 seconds',
             CASE WHEN n <= 34 THEN 41 ELSE 16 END FROM generate_series(31, 60) n
      UNION ALL
      SELECT n, timestamptz '2001-01-02 12:00:00+00' - interval '9 minutes' + (n - 61) * interval '50 seconds', 41
      FROM generate_series(61, 70) n) t;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, datos)
SELECT x.tipo, x.t, x.t, (SELECT id FROM c108_id WHERE clave = 'e5'), d.caso_id, d.llamada_id, x.datos
FROM c108_tanda d JOIN invoke.telefono f ON f.caso_id = d.caso_id
CROSS JOIN LATERAL (VALUES
  ('llamada_originada', d.ocurrido, jsonb_build_object('tipo', 'encuesta', 'numero', f.numero, 'modo', 'power', 'telefono_id', f.id)),
  ('llamada_finalizada', d.ocurrido + interval '2 seconds', jsonb_build_object('causa', d.causa))) x(tipo, t, datos)
ORDER BY d.n, x.t;
SELECT pg_temp.ok('R108.5 a las 11:50: 30 llamadas, 9 con causa 41 (30 %), supera el umbral',
  (m.llamadas, m.fallas, m.porcentaje::numeric, m.supera) = (30, 9, 30.0, true),
  m.llamadas || ' ' || m.fallas || ' ' || m.porcentaje || ' ' || m.supera)
FROM invoke.medicion_red_telefonica(timestamptz '2001-01-01 11:50:00+00') m;
SELECT pg_temp.ok('R108.5 aparece el aviso', invoke._evaluar_alerta_red(timestamptz '2001-01-01 11:50:00+00') = 'iniciada', 'otra cosa');
SELECT pg_temp.ok('R108.5 el aviso guarda el porcentaje: 30 % de 30 llamadas, umbral 20 %',
  (a.datos -> 'porcentaje')::numeric = 30.0 AND (a.datos -> 'llamadas')::int = 30 AND (a.datos -> 'umbral_pct')::int = 20,
  a.datos::text)
FROM invoke.alerta_red_vigente() a;
SELECT pg_temp.ok('R108.5 a las 12:00: 4 de 30 (13,3 %), baja del umbral',
  (m.llamadas, m.fallas, m.porcentaje::numeric, m.baja) = (30, 4, 13.3, true),
  m.llamadas || ' ' || m.fallas || ' ' || m.porcentaje || ' ' || m.baja)
FROM invoke.medicion_red_telefonica(timestamptz '2001-01-01 12:00:00+00') m;
SELECT pg_temp.ok('R108.5 el aviso se va solo', invoke._evaluar_alerta_red(timestamptz '2001-01-01 12:00:00+00') = 'terminada', 'otra cosa');
SELECT pg_temp.ok('R108.5 con 10 llamadas, aunque las 10 fallen, no hay aviso (mínimo 20)',
  (m.llamadas, m.fallas, m.supera) = (10, 10, false)
  AND invoke._evaluar_alerta_red(timestamptz '2001-01-02 12:00:00+00') IS NULL,
  m.llamadas || ' ' || m.fallas || ' ' || m.supera)
FROM invoke.medicion_red_telefonica(timestamptz '2001-01-02 12:00:00+00') m;
-- Los parámetros rigen desde la evaluación siguiente: con el mínimo bajado a 10, las mismas 10 llamadas abren el aviso.
SELECT set_config('invoke.autor', 'prueba C108 (se deshace)', true) IS NOT NULL AS autor \gset
UPDATE invoke.parametro_global SET valor = 10 WHERE clave = 'alerta_red_minimo_llamadas';
SELECT pg_temp.ok('R108.5 con el mínimo bajado a 10, las mismas 10 llamadas abren el aviso',
  invoke._evaluar_alerta_red(timestamptz '2001-01-02 12:00:00+00') = 'iniciada', 'otra cosa');

ROLLBACK;
\echo 'ROLLBACK: no quedó nada de esta prueba.'
EOF
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -q -f /h/c108-prueba-red.sql
```

**Comprobá:** primero `en fila con la evaluación de ari`; después diecisiete líneas, **todas con ✔** (tres de R108.1 a R108.3, tres del ejemplo de R108.3 y la vista de R108.6, dos de la quinta falla y los suplentes, dos de la cadena y siete del aviso); y al final `ROLLBACK: no quedó nada de esta prueba.`. Son los ejemplos del pedido:

- R108.2: en la versión 3, una llamada con causa 41 queda como 33 Falla de red telefónica; en la 2, como 6 No contesta.
- R108.3: un caso con 2 intentos recibe tres fallas de red seguidas: sigue con 2 intentos y queda reprogramado a los 30 minutos. La quinta falla de red lo cierra con `tope_disposicion`. Ninguna activa un suplente.
- R108.4: la 33 del principal hace pasar al secundario, y la cadena se reprograma con la regla de la 33.
- R108.5: 30 llamadas en 10 minutos, 9 con causa 41 (30 %): aparece el aviso. Cuando baja a 4 de 30 (13 %), se va. Con 10 llamadas, aunque las 10 fallen, no hay aviso. Con el mínimo en 10, sí: los parámetros rigen desde la evaluación siguiente.

Y que no quedó nada:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.estudio WHERE codigo LIKE 'C108\_PRUEBA\_%'" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo LIKE 'alerta_red%' AND ocurrido_en < '2002-01-01'" -c \
  "SELECT valor FROM invoke.parametro_global WHERE clave = 'alerta_red_minimo_llamadas'"
```

**Comprobá:** `0`, `0` y `20`. (`C108_PRUEBA`, el de H1, no entra en la cuenta.)

**Si algo falla:**

- **`✘ hay un aviso de caída del tronco abierto`**: hay un aviso real abierto. La prueba no se corrió (no cambió nada). Mirá Observabilidad: si es real, es más importante que esta prueba. Repetila cuando el aviso se haya ido.
- **Una línea con ✘** dice qué esperaba y qué dio. Las pruebas automáticas corren lo mismo en cada cambio, así que en producción es raro. Si dice `dio: nada` en R108.2, R108.3 o R108.4, el pacer no reservó ninguna llamada: lo más probable es que el tipo de número celular (los números de prueba son `099 108 …`) no esté habilitado por defecto en los estudios nuevos (**Telefonía → Tipos de número**). Si es otra cosa, guardá la salida y pasásela a desarrollo. Igual no quedó nada: el `ROLLBACK` corre siempre.
- **Un error de `psql`** (por ejemplo `lock timeout`): la transacción se deshizo sola al cortarse la conexión. Repetí en unos minutos.

### H5. R108.5: los tres valores del aviso, cambiados y vueltos a poner

**Dónde:** el navegador de Adm y la terminal de la VM.

Bajar los valores hasta que aparezca el aviso necesitaría fallas de red reales: con estos cambios no puede aparecer ninguno (fuera de horario no hay llamadas, y sin fallas de red no hay aviso). Se prueban los rangos, que los valores rigen sin reiniciar nada y el historial.

1. Adm: **Administración → Telefonía**, tarjeta **Aviso de caída del tronco**. En **Umbral de fallas de red (%)** escribí `100` y tocá **Guardar**: sale «Poné un número entero entre 1 y 99.» y no se guarda. Lo mismo con `121` en **Ventana del aviso (minutos)**: «Poné un número entero entre 1 y 120.».
2. En **Mínimo de llamadas en la ventana**, `19`, **Guardar**: sale «Guardado. Rige desde la próxima evaluación del aviso (cada 30 s), sin reiniciar nada.».
3. **Administración → Observabilidad**: la tarjeta del aviso dice «Hacen falta al menos 19 para que el aviso aparezca o se vaya.», y abajo la regla dice «al menos 19 llamadas originadas».
4. **Volvé a poner `20`** en **Mínimo de llamadas en la ventana** y **Guardar**. Observabilidad vuelve a decir «al menos 20».
5. Sup no ve **Telefonía** en Administración: los parámetros los cambia solo la administración.

En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT string_agg(clave || '=' || valor, ' ' ORDER BY clave) FROM invoke.parametro_global WHERE clave LIKE 'alerta_red%'" -c \
  "SELECT clave, antes, despues, autor FROM invoke.parametro_global_cambio WHERE clave LIKE 'alerta_red%' ORDER BY id"
```

**Comprobá:** `alerta_red_minimo_llamadas=20 alerta_red_umbral_pct=20 alerta_red_ventana_min=10`: quedaron como estaban. Y el historial: las tres altas de `migración 0053` y los dos cambios de Adm (`alerta_red_minimo_llamadas|20|19|…` y `…|19|20|…`). Lo mismo prueba `test_r108_5_parametros_editables_solo_por_la_administracion_y_con_rango`.

### H6. Si aparece el aviso, y dejar todo como estaba

**Si aparece el aviso** (en Observabilidad, arriba de todo, y en la Sala, arriba del reparto): más del 20 % de las llamadas de los últimos 10 minutos terminaron por la red del operador. El discador sigue: **lo decide la supervisión**. Lo razonable:

1. Mirar el tronco: en la VM, `sudo docker exec invoke-pbx asterisk -rx "pjsip show contacts"`. `Unavailable` es que el operador no contesta.
2. Si sigue, pausar los estudios en power y predictivo (en la versión 3 los casos no pierden intentos; en la 1 y la 2, cada falla de red es un 6 No contesta que sí gasta uno).
3. Llamar al operador con la hora de inicio que dice el aviso y las causas de **Causas de fin más frecuentes hoy**.

El aviso se va solo cuando el porcentaje baja del umbral **con al menos 20 llamadas en la ventana**: si se pausó todo, queda abierto hasta que vuelva el tráfico. Es a propósito (DI-286): sin llamadas no se sabe si el tronco volvió.

**Dejar todo como estaba.** El estudio `C108_PRUEBA` puede quedar para la próxima prueba: está marcado como prueba y no sale en los reportes. Si no lo querés, cerralo desde **Estudios**. Ana sale del puesto. Nada más quedó de H4.

---

## Parte I — La métrica de éxito, los días siguientes

**Dónde:** la terminal de la VM (o, cada día, `gcloud compute ssh pbx` y el bloque de B1 que arma `ADMIN_DSN`).

El pedido pide: cero llamadas con causa 34, 38, 41 o 42 clasificadas como 3 Ocupado u 8 Desconectado después del despliegue; cero sustitutos o suplentes activados por una falla de red (desde C93 los dos quedan como el mismo hecho, `suplente_activado`); y que, ante una caída real del tronco, el aviso aparezca en menos de 10 minutos. Las cuatro consultas, desde el momento de C2 (`~/c108-corte.txt`):

```bash
cat > ~/c108-metrica.sql <<'EOF'
\pset footer off
SELECT 'clasificadas 3 u 8 con causa de red', d.datos ->> 'codigo', f.datos ->> 'causa', count(*)
FROM invoke.evento d
JOIN invoke.evento f ON f.llamada_id = d.llamada_id AND f.tipo = 'llamada_finalizada'
WHERE d.tipo = 'disposicion_telefono' AND d.ocurrido_en >= :'corte'
  AND d.datos ->> 'codigo' IN ('3', '8') AND f.datos ->> 'causa' IN ('34', '38', '41', '42')
GROUP BY 2, 3 ORDER BY 2, 3;
SELECT 'fallas de red por disposición', d.datos ->> 'codigo', count(*)
FROM invoke.evento d
JOIN invoke.evento f ON f.llamada_id = d.llamada_id AND f.tipo = 'llamada_finalizada'
WHERE d.tipo = 'disposicion_telefono' AND d.ocurrido_en >= :'corte' AND f.datos ->> 'causa' IN ('34', '38', '41', '42')
GROUP BY 2 ORDER BY 2;
SELECT 'sustitutos o suplentes por una falla de red', count(*)
FROM invoke.evento s JOIN invoke.evento d ON d.id = (s.datos ->> 'evento')::bigint
WHERE s.tipo = 'suplente_activado' AND s.ocurrido_en >= :'corte'
  AND (d.datos ->> 'codigo' = '33' OR d.datos #>> '{eslabon,regla}' = '33');
SELECT 'avisos de caída del tronco', tipo, ocurrido_en, datos ->> 'porcentaje', datos ->> 'llamadas'
FROM invoke.evento WHERE tipo LIKE 'alerta_red%' AND ocurrido_en >= :'corte' ORDER BY id;
EOF
sudo docker run --rm --network host -v "$HOME":/h:ro postgres:16 psql "$ADMIN_DSN" -At -v ON_ERROR_STOP=1 \
  -v corte="$(cat ~/c108-corte.txt)" -f /h/c108-metrica.sql
```

**Comprobá:**

1. **Ninguna línea** `clasificadas 3 u 8 con causa de red`. Es la métrica principal: tiene que quedar en cero todos los días.
2. Las líneas `fallas de red por disposición`: solo `33` (estudios en la versión 3) y `6` (estudios en la 1 o la 2). Comparalas con `~/c108-fallas-antes.txt` de B2, donde estaban en 3 y 8.
3. `sustitutos o suplentes por una falla de red|0`.
4. Una línea por cada inicio y cada fin del aviso, con el porcentaje y las llamadas. Ante una caída real, el inicio tiene que estar a menos de 10 minutos de las primeras fallas (en Observabilidad, **Últimos avisos** dice lo mismo).

**Si algo falla:** si la línea 1 trae algo, mirá la hora de esas llamadas: si son de los minutos entre B3 y C2, las clasificó el `ari` viejo (es esperable y no se repite). Si son posteriores, la revisión de `ari` que corre no es la nueva (`gcloud run services describe ari --region=$REGION`): volvé a C2.

La línea 1 queda además entre lo que se mira todos los días (`docs/despliegue.md`, «Qué mirar todos los días»).

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. No sigas sin copia |
| B1: la última versión del diccionario no es la 2, o hay un borrador abierto | Ver B1, punto 3. No impide migrar |
| B1: ya hay una disposición 33 | Alguien aplicó la `0053` o la cargó a mano: la migración aborta. Averiguá antes de seguir |
| B3: hay puestos conectados o llamadas en curso | No migres todavía: C2 cortaría esas llamadas. Esperá o cerrá las sesiones desde la Sala |
| B3: `lock_not_available` | Alguien tuvo una tabla tomada más de 5 s. No cambió nada: repetí la migración |
| B3: falla por otra cosa, o termina sin `accesos verificados` | La migración se deshizo entera. **No sigas con C**: el `ari` nuevo necesita la `0053` (sin ella, ninguna llamada recibe su disposición). Pasáselo a desarrollo |
| B4: `diff` muestra diferencias | Ver B4, «Si algo falla». No sigas con C |
| B5: el `diff` del tablero muestra un estudio | Ver B5, «Si algo falla». El tablero quedó rehecho; los reportes oficiales no lo leen |
| Desde B3: las líneas de C90 a C99, C101, C102 y C103, C100, C104, C105 a C107 y C108 del verificador dan ✘ con `evento_tipo_check` | Es esperable: la `0053` reemplazó ese CHECK `NOT VALID`. Se arregla en G |
| Entre B3 y E: el tablero o el detalle de llamadas dicen «error interno; quedó registrado» | Las Functions viejas, con planes preparados sobre la forma anterior. Se arregla en E. Los logs (`firebase functions:log --only invoke --project "$PROYECTO"`) dicen `cached plan must not change result type` |
| C2: `ari` no dice `conectado a ARI` | Mirá su log entero: `gcloud run services logs read ari --region=$REGION --limit=100`. Si no se conecta, volvé a su revisión anterior («Volver atrás», punto 4) y avisá: sin `ari` no sale ninguna llamada. El `ari` viejo anda sobre la base nueva |
| C2: `no se pudo evaluar el aviso de caída del tronco` en el log de `ari` | El latido sigue y las llamadas también; solo el aviso no se evalúa. El log trae el error de la base: si es `permission denied for function evaluar_alerta_red`, faltan los GRANT (B3 tendría que haber dicho que faltan accesos); si no, pasáselo a desarrollo |
| C2: «cached plan must not change result type» en la `sala` sigue creciendo | Una instancia vieja sigue viva. `gcloud run services describe sala --region=$REGION` tiene que mostrar la revisión nueva con el 100 % del tráfico. Si la muestra, `gcloud run services update sala --region=$REGION --update-env-vars=INVOKE_RENOVADO=c108` |
| C2: la salud da `f` o falta un latido | El log del servicio dice por qué. Sin la `sala` nueva, la consola no muestra la sala en vivo |
| D: la ejecución del trabajo falla | `gcloud run jobs executions list --job=descargas --region=$REGION` y el log de la última. Si no llega a la base, mirá que conserve la red y el secreto `DATABASE_URL`. Sin el trabajo nuevo **no sigas con E** |
| E2: la fecha de la función es vieja | El despliegue no terminó: repetí E1 |
| F2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí F1 |
| F2: la tarjeta de Telefonía con los campos vacíos | Functions viejas: volvé a E |
| F2: el verificador dice que falta la imagen de `ari`, de `sala` o de `descargas` | C2 o D no quedaron: repetilos |
| G: `lock timeout` o una fila que viola el CHECK | Ver G, «Si algo falla» |
| H2: `sip_fin` vacío en todas las llamadas | No es un error: el Asterisk del PBX no manda `tech_cause` (DI-285). Anotalo para desarrollo |
| H2: una causa que no es de red con otra disposición que la de antes | No debería pasar (`test_r108_2_las_causas_1_17_18_19_20_21_22_27_28_se_clasifican_igual_que_antes`). Guardá la fila de la consulta y pasásela a desarrollo |
| H4: una línea con ✘ | Ver H4, «Si algo falla». No quedó nada |
| El aviso queda abierto con el discador pausado | Es a propósito: con menos llamadas que el mínimo no aparece ni se va (ver H6) |
| La coordinación pregunta por qué un estudio en curso tiene más «No contesta» | Desde C108, en los estudios en la versión 1 o la 2, las fallas de red son 6 No contesta (antes 3 u 8). Solo los estudios nuevos tienen la 33 |
| Un estudio en power gasta los intentos de golpe con el tronco caído | Si está en la versión 1 o la 2, cada falla de red es un 6 que cuenta como intento: pausalo mientras dure la caída (H6) |
| I: la métrica trae 3 u 8 con causa de red | Ver I, «Si algo falla» |

## Volver atrás

**Los hechos no se deshacen y la migración tampoco.** Lo que se registró mientras C108 estuvo desplegado queda: las disposiciones 33, los textos de causa en los hechos, los avisos de caída y los cambios de los tres parámetros. La versión 3 del diccionario queda publicada (una versión publicada no se toca), y los estudios creados en ella siguen en ella. Restaurar la copia de A2 pierde todo lo registrado después: solo si se vuelve enseguida del despliegue, antes de que la sala trabaje.

**No hace falta ninguna migración para volver**: el código anterior anda sobre el esquema nuevo. Lo que hace:

- **El `ari` anterior** no llama a ninguna función nueva. Clasifica las fallas de red como antes de C108 (3 u 8), también en los estudios en la versión 3 (la 3 tiene la 3 y la 8), no guarda el texto de la causa ni el código SIP, y **nadie evalúa el aviso**: si hay uno abierto cuando volvés `ari`, queda abierto en Observabilidad y en la Sala hasta que vuelva el `ari` nuevo. Antes de volverlo, mirá que no haya ninguno: `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT (SELECT id FROM invoke.alerta_red_vigente()) IS NULL"` tiene que dar `t`.
- **La `sala` anterior** no muestra el cartel ni la causa en la ficha.
- **Las Functions anteriores** sirven el detalle de llamadas sin `causa_texto` ni `sip_fin`, Observabilidad sin el aviso y con los textos viejos, y no dejan guardar los tres parámetros. Lo demás, como antes. Con el Hosting nuevo, la tarjeta de Telefonía queda con los campos vacíos: volvé los dos juntos.
- **El trabajo `descargas` anterior** arma el detalle sin las dos columnas y muestra los hechos del aviso con su nombre técnico en la auditoría.
- **La base** sigue clasificando como la decida `ari`, sigue sin dejar que el encuestador ponga una 33 y sigue midiendo; la 33 no gasta intentos en los estudios en la versión 3.

En orden inverso al despliegue:

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Que todos recarguen. No corta llamadas.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `gcloud functions describe api --region=southamerica-east1 --format='value(updateTime)'` da la hora de ahora, y en **Administración → Telefonía** ya no está la tarjeta **Aviso de caída del tronco** (con el Hosting anterior). No corta llamadas.
3. **El trabajo `descargas`. No hace falta volverlo**: el nuevo arma también todo lo de antes. Si igual lo volvés, en tu máquina: `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c108.txt)`.
4. **Cloud Run.** En tu máquina, con las revisiones de C2. **Volver `ari` corta las llamadas en curso**: hacelo fuera de horario, con la comprobación de cero llamadas de C2, y solo si el problema es de `ari`.

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(cat ~/sala-antes-c108.txt)=100
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(cat ~/ari-antes-c108.txt)=100
   ```

   **Comprobá:** cada uno termina con la revisión anterior sirviendo el 100 % del tráfico, y el log de `ari` dice `conectado a ARI`. Esas revisiones arrancan con conexiones nuevas, así que no fallan por planes cacheados.
5. **El `VALIDATE`.** No hace falta volverlo: el CHECK es un superconjunto del de antes.
6. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c108.commit)`.

**Lo que deja la base, con cualquier versión:**

- **La versión 3 del diccionario**, vigente para los estudios nuevos. Si se vuelve `ari` por mucho tiempo, los estudios nuevos siguen en la 3 sin recibir ninguna 33: clasifican las fallas de red como antes.
- **La tabla de causas, los tres parámetros y sus funciones.** Sin el `ari` nuevo, nadie las usa.
- **La columna `fallas_red` del tablero.** El tablero anterior no la muestra.
- **El CHECK de `invoke.evento`**, superconjunto del de antes: validado o no, no molesta.
