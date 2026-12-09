# Desplegar C17: tipos de número discables — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con la parte **C17** del pedido `specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md` (DI-83 a DI-90). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado C11 a C16 (`docs/DESPLIEGUE - C11 clasificar sin llamada pierde el intento.md`), es decir, la base en la migración `0020`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

Hasta esta versión, solo se podían discar ocho dígitos que empiezan con 2, 4 o 9, con la cadena de `INVOKE_TRUNK`. Desde esta versión, qué se disca lo dice una tabla de **tipos de número** que se administra desde la web, y hay una lista de **números que nunca se discan**.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0021`: las tablas `invoke.tipo_numero` (fijo, celular, gratuito 0800/0805, tarifado 0900 a 0908, corto de 3 o 4 dígitos), `invoke.numero_prohibido` (empieza con el 911) y su historial con autor (`invoke.telefonia_cambio`, que la aplicación solo lee). La base arma la cadena de discado con la plantilla del tipo y la guarda en el evento de la llamada; rechaza toda originación hacia un número prohibido o sin tipo, y que el discador automático origine un tipo que no tiene permitido. La normalización quita el `598` cuando lo que queda es un número de algún tipo (`+598 1930` → `1930`) |
| Cloud Run `ari` | Disca la cadena que trae el comando (la de la plantilla). `INVOKE_TRUNK` queda solo para un comando encolado antes de la migración. Ejecuta la prueba de discado de administración |
| Functions | Rutas de administración `/api/telefonia` (tipos, plantillas, lista de prohibidos, historial) y `POST /api/telefonia/probar`. El puesto disca a mano cualquier tipo; un intento hacia un prohibido responde 409 y queda como hecho (`discado_prohibido`) con quién fue. La carga de guía acepta los tipos que se cargan en la guía, con el formato en palabras armado desde la tabla |
| Hosting | Administración → **Telefonía** (solo administrador). En el puesto, «Este número no se puede discar» para un prohibido, y el teclado acepta números cortos |

**No cambia:** el PBX (`infra/asterisk`), el `pacer` (lo nuevo está en la base), los secretos ni `web/js/config.js`. Los teléfonos ya cargados no cambian de valor: la normalización nueva da lo mismo que la vieja para todo número que ya se podía discar, y B3 cuenta los que serían distintos (debería dar cero).

**El riesgo no es de código** (pregunta abierta P-C17). Twilio pide E.164 y es probable que rechace un corto uruguayo (`PJSIP/1930@trunk`). Si es así, el sistema disca bien y la llamada termina en fallo, que se clasifica como cualquier otro. No se pudo probar contra el tronco desde el laboratorio: lo prueba el paso D4 con la **prueba de discado**. Hasta tener ese resultado, no se le promete a un cliente discar cortos ni 0800.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva y la plantilla que usa hoy `ari` | No | 3 minutos |
| B | VM `pbx`: migrar, copiar la plantilla a los tipos y completar la lista de números que nunca se discan | No. La migración tarda menos de un segundo | 10 minutos |
| C | Cloud Run `ari`, y después Functions y Hosting | **Sí, si hay llamadas en curso**: `ari` se reinicia. Hacelo sin llamadas. Los puestos reconectan el audio solos | 15 minutos |
| D | Prueba en administración, en el puesto y contra el tronco | — | 20 minutos |

Conviene hacerlo **fuera del horario de campo**. B y C van seguidas: entre las dos, la carga de guía y el puesto funcionan como antes, pero un número corto discado a mano todavía saldría con la plantilla vieja.

El orden importa: la base primero (`ari` nuevo lee la cadena que pone la `0021`), después `ari` (antes que Functions: así ningún corto sale con `INVOKE_TRUNK`), y al final Functions y Hosting.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- **La lista de números de emergencia y de servicio que nunca se discan** (pregunta abierta P-C17b). La migración solo trae el 911. Equipos completa los demás en B4: decidilo antes de empezar.
- Un administrador, y un encuestador asignado a un estudio activo en preview o manual, para la parte D. Un celular tuyo a mano para la prueba de discado.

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
ls web/js/config.js db/migrations/0021_tipos_de_numero.sql invoke/servicios/telefonia.py
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los tres archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

### A2. La plantilla que usa hoy `ari`

Desde esta versión, la cadena de discado sale de la plantilla de cada tipo, no de `INVOKE_TRUNK`. Los tipos vienen con `PJSIP/+598{numero}@trunk` para fijos y celulares: si `ari` usa otra, hay que copiarla antes de desplegarlo (B3).

```bash
source ~/invoke-despliegue.env
gcloud run services describe ari --region=$REGION --format=json | python3 -c 'import json, sys; e = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0].get("env", []); print(next((x["value"] for x in e if x["name"] == "INVOKE_TRUNK"), "SIN INVOKE_TRUNK"))'
```

**Comprobá y anotá** lo que imprime. Lo esperado es `PJSIP/+598{numero}@trunk`. Si imprime `SIN INVOKE_TRUNK`, `ari` usa el valor por defecto, que es ese mismo.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0021_tipos_de_numero.sql && echo "la versión trae C17"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c17.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C17`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

### B2. Migración

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT clave, patron, carga_en_guia, pacer, plantilla FROM invoke.tipo_numero ORDER BY orden"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.telefono WHERE numero_normalizado <> invoke.normalizar_telefono(numero)"
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0021_tipos_de_numero.sql` y termina con `accesos verificados`: la aplicación puede editar los tipos y la lista, y no puede escribir su historial.
- La segunda consulta lista cinco tipos: `fijo|^[24][0-9]{7}$|t|t|PJSIP/+598{numero}@trunk`, `celular`, `gratuito`, `tarifado` y `corto|^[0-9]{3,4}$|f|f|PJSIP/{numero}@trunk`.
- La tercera imprime `0`: ningún teléfono cargado cambia de valor. Si da otro número, ver «Si algo falla».

La `0021` es compatible con la versión que sigue corriendo: `ari` viejo sigue discando con `INVOKE_TRUNK` (el comando trae además la cadena, que no lee), y las Functions viejas leen la regla del teléfono en la forma de la `0018`, que la función sigue devolviendo.

### B3. La plantilla de A2 en los tipos

**Dónde:** la VM `pbx`, en la misma sesión (usa `ADMIN_DSN`). Si A2 imprimió `PJSIP/+598{numero}@trunk` o `SIN INVOKE_TRUNK`, salteá este paso: los tipos ya la tienen.

Si imprimió otra, copiala. Fijos y celulares llevan esa; los demás tipos, la misma sin el `+598` (un corto no es E.164). Cada cambio queda en el historial con autor `despliegue-c17`:

```bash
TRUNK='PLANTILLA_DE_A2'      # tal cual la imprimió A2, con {numero}
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c \
  "SELECT set_config('invoke.autor', 'despliegue-c17', true);
   UPDATE invoke.tipo_numero SET plantilla = '$TRUNK' WHERE clave IN ('fijo', 'celular');
   UPDATE invoke.tipo_numero SET plantilla = replace('$TRUNK', '+598{numero}', '{numero}') WHERE clave NOT IN ('fijo', 'celular');"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT clave, plantilla FROM invoke.tipo_numero ORDER BY orden"
```

**Comprobá:** la última consulta muestra la plantilla de A2 en `fijo` y `celular`, y la misma sin `+598` en los otros tres. Si el `UPDATE` falla con `tipo_numero_plantilla`, la plantilla no lleva `{numero}` o tiene caracteres que no van: revisá lo que copiaste.

### B4. Los números que nunca se discan

**Dónde:** la VM `pbx`, en la misma sesión. Al final cierra la sesión de `gcloud`.

La migración trae el 911. Por cada número de la lista que decidió Equipos (pregunta abierta P-C17b), una vez, cambiando `NUMERO` y `MOTIVO`:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c \
  "SELECT set_config('invoke.autor', 'despliegue-c17', true);
   INSERT INTO invoke.numero_prohibido (numero_normalizado, motivo, creado_por)
   VALUES (invoke.normalizar_telefono('NUMERO'), 'MOTIVO', 'despliegue-c17');"
```

También se pueden cargar después, desde Administración → **Telefonía**. Al terminar:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT numero_normalizado, motivo, creado_por FROM invoke.numero_prohibido ORDER BY 1"
gcloud auth revoke --all
```

**Comprobá:** la lista tiene el 911 (`911|Emergencias|migracion_0021`) y los que agregaste. Salí de la VM con `exit`.

---

## Parte C — Cloud Run, Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. `ari`

Solo cambia `ari`. Se construyen las tres imágenes como siempre (`docs/despliegue.md`, paso 11.1) y se actualiza ese servicio: `gcloud run services update` cambia la imagen y conserva cuenta, red, secretos y variables, incluida `INVOKE_TRUNK`. **Sin llamadas en curso.**

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud run services describe ari --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/cloudrun-antes-c17.txt
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services logs read ari --region=$REGION --limit=30
```

**Comprobá:**

- `gcloud builds submit` termina en `SUCCESS`.
- `~/cloudrun-antes-c17.txt` tiene la revisión anterior de `ari`: es la de «Volver atrás».
- El `update` termina sirviendo el 100 % del tráfico, y los logs muestran `conectado a ARI`. Los puestos reconectan el audio solos.

### C2. Functions y Hosting

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO` y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### C3. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/telefonia
curl -s -w '\n%{http_code}\n' -X POST https://$PROYECTO.web.app/api/telefonia/probar
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `{"error": "falta el token de sesión"}` y `401`: las rutas de telefonía existen. Si da `404`, Functions quedó en la versión anterior.
3. Lo mismo para la prueba de discado.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS): hasta recargar, el teclado no acepta números cortos.

---

## Parte D — Prueba

En el navegador, en `https://invoke-equipos.web.app`.

1. **La tabla.** Como administrador, en Administración → **Telefonía**: los cinco tipos, cada uno con su patrón, su ejemplo y la cadena que arma («2400 1234 → PJSIP/+59824001234@trunk»), si se carga en la guía, si lo disca el pacer y la plantilla. Abajo, la lista de los que nunca se discan con el 911 y los de B4, y el historial.
2. **Ningún solapamiento.** Tocá **Editar** en «Corto», cambiá el patrón a `^[0-9]{3,7}$` y **Guardar**: aparece «el patrón ^[0-9]{3,7}$ se solapa con el del tipo «Gratuito (0800, 0805)»…» y no se guarda.
3. **El 911 en el puesto.** Como encuestador, en un estudio en manual (o con un caso abierto en preview, desde el teclado), escribí `911` y tocá **Llamar**: aparece «Este número no se puede discar» y no sale ninguna llamada. En la VM `pbx`, con el `ADMIN_DSN` de la parte B:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ocurrido_en, autor, datos ->> 'numero' FROM invoke.evento WHERE tipo = 'discado_prohibido' ORDER BY id DESC LIMIT 1"
   ```

   **Comprobá:** una fila, con tu usuario de encuestador y `911`.
4. **La prueba contra el tronco** (P-C17). Como administrador, en **Telefonía**, **Probar** en «Celular», con tu celular como número, y **Llamar**: suena tu celular. Atendé: el resultado dice «Atendieron. Causa 16 (Normal Clearing)». Después, **Probar** en «Corto» con `1930`, y en «Gratuito» con un 0800 que conozcas. Anotá lo que dice cada uno:

   | Resultado | Qué quiere decir |
   | --- | --- |
   | «Atendieron» | El tronco completa ese tipo |
   | «No atendieron. Causa 1 (Unallocated…)» o «Causa 3», «Causa 27», «Causa 28» | El tronco no lo completa con esa plantilla. Se puede probar otra plantilla en el mismo cuadro, antes de guardarla (por ejemplo `PJSIP/+598{numero}@trunk`) |
   | «Asterisk no originó la llamada» | La cadena no es un destino de Asterisk: revisá el nombre del endpoint en la plantilla |

   Con el resultado, se decide si se puede ofrecer discar cortos o 0800 en un estudio. Mientras no atiendan, quedan habilitados pero van a terminar en fallo.
5. **La carga de guía.** En un estudio de prueba, **Muestra**: el recuadro del formato dice «Fijo: 8 dígitos que empiezan con 2 o 4 (ej. 2400 1234); Celular: …; Gratuito (0800, 0805): 7 dígitos…; Tarifado (0900 a 0908): …» y «Corto (3 o 4 dígitos) no se carga en la guía».

Si los cinco puntos dan bien, C17 está desplegado.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: la migración falla | El mensaje dice por qué. No sigas con C: la versión vieja sigue andando igual |
| B2: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B2: la tercera consulta da más de `0` | Hay teléfonos cargados que empiezan con `598` y, con nueve dígitos o menos, son de algún tipo (antes no se podían discar). Siguen con su valor viejo: no se discan, como antes. Listalos con `SELECT caso_id, numero, numero_normalizado, invoke.normalizar_telefono(numero) FROM invoke.telefono WHERE numero_normalizado <> invoke.normalizar_telefono(numero)` y, si hace falta, agregá el número bien a esos casos desde **Teléfonos no discables** (C11) |
| B3: el `UPDATE` falla con «un cambio en un catálogo necesita autor» | El `set_config` no corrió en la misma transacción: tienen que ir en el mismo `-c`, como en el bloque |
| C1: después del `update`, las llamadas terminan en 00:00 | `ari` nuevo con plantillas que no son las del tronco: B3. Mirá la cadena con `SELECT datos ->> 'cadena' FROM invoke.evento WHERE tipo = 'llamada_originada' ORDER BY id DESC LIMIT 5` |
| C3: `/api/telefonia` da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| D1: no aparece **Telefonía** en el menú | No sos administrador, o Hosting viejo o caché: recargá forzando |
| D3: el puesto dice «Marcá un número completo» con `911` o `1930` | El puesto no recargó: Ctrl+Shift+R |
| D3: el 911 abre el diálogo «¿Quién es…?» | Functions viejas (`404` en C3): repetí C2. Aun así no sale ninguna llamada: lo impide la base |
| D4: la prueba queda en «Llamando…» y no termina | `ari` viejo: no conoce el comando `probar`. Repetí C1. Si `ari` es el nuevo, mirá sus logs |

## Volver atrás

La migración no se deshace. Las tablas nuevas no las lee la versión anterior, y la regla del teléfono sigue devolviendo la forma que ella espera.

1. **`ari`.** La revisión anterior está en `~/cloudrun-antes-c17.txt` y vuelve a discar con `INVOKE_TRUNK`:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(cat ~/cloudrun-antes-c17.txt)=100
   ```

   **Comprobá:** termina con la revisión anterior sirviendo el 100 % del tráfico.
2. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
3. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

4. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c17.commit)`.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: ninguna llamada sale hacia la lista de números que nunca se discan, y un teléfono de la guía tiene que ser de algún tipo. Lo que se pierde: discar cortos y 0800 a mano (las Functions viejas vuelven a exigir ocho dígitos), la sección **Telefonía** y el registro del intento hacia un prohibido.
