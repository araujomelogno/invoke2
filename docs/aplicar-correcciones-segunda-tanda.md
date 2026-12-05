# Aplicar la segunda tanda de correcciones — INVOKE 2

Dec 4, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con la segunda tanda de correcciones (`specs/INVOKE 2 — Correcciones del despliegue, segunda tanda.md`, C5 a C10). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicada la primera tanda (`docs/aplicar-correcciones-primer-despliegue.md`): el PBX ya llega a la base por el proxy de Cloud SQL.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué | Corrección |
| --- | --- | --- |
| Base | Migración `0013`: el evento de cada llamada lleva el número normalizado, y un teléfono que no se puede discar ya no entra a la muestra. Migración `0014`: la columna `contact` de `asterisk.ps_aors` | C9, C10 |
| VM `pbx` | `extensions.conf`: los puestos de un dígito conectan su audio. Hay que reconstruir la imagen | C8 |
| Cloud Run `ari` | Disca el número normalizado; `INVOKE_TRUNK` pasa a `PJSIP/+598{numero}@trunk`; reusa el puente del puesto al reiniciarse | C9, DI-46 |
| Cloud Run `pacer` | Manda el número normalizado | C9 |
| Functions | Número normalizado en la llamada manual; carga de muestra que informa los teléfonos no discables; clave inicial de al menos 12 caracteres | C7, C9 |
| Hosting | `web/js/config.js` sale del repositorio: pasa a `config.ejemplo.js`. Formularios de usuarios y de discado | C6, C7, C9 |
| Tu máquina | Functions y Hosting se despliegan con `scripts/desplegar_web.sh` | C5 |

**Importante, antes de traer la versión nueva a tu máquina:** el cambio borra `web/js/config.js` del repositorio. Si hacés `git pull` sin guardarlo antes, desaparece de tu carpeta. La parte A lo guarda y lo repone.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva, `config.js` e imágenes de Cloud Run | No | 15 minutos (las imágenes tardan en construirse) |
| B | VM `pbx`: migraciones, dialplan e imagen nueva | **Sí, alrededor de un minuto.** Fuera del horario de campo | 15 minutos |
| C | Functions, Hosting, `pacer` y `ari` | Un instante, al cambiar la revisión de `ari`. Fuera del horario de campo | 10 minutos |
| D | Prueba de punta a punta | — | 10 minutos |

B y C van en la misma ventana, una después de la otra, en ese orden: el `ari` nuevo exige el número normalizado, que lo mandan la base, Functions y el `pacer` nuevos.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 (`python3.12 --version`; en macOS, `brew install python@3.12`) y el archivo `~/invoke-despliegue.env`.
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Un teléfono propio para la prueba de la parte D.

**Shell.** Si tu terminal es zsh (macOS), corré esto primero en cada terminal nueva:

```bash
setopt interactivecomments
```

---

## Parte A — Tu máquina (no corta llamadas)

### A1. Guardar `config.js` y traer la versión nueva

**Dónde:** tu máquina, en la raíz del repositorio.

```bash
cp web/js/config.js ~/invoke-config.js
git fetch
git checkout VERSION
cp ~/invoke-config.js web/js/config.js
git status --short
```

**Comprobá:** existen `web/js/config.ejemplo.js` y `web/js/config.js`, y `git status` no muestra `config.js`: ya no está versionado y queda ignorado. Guardá `~/invoke-config.js`: es tu copia de la configuración de la web de producción.

### A2. Construir las imágenes de Cloud Run

**Dónde:** tu máquina, en la raíz del repositorio. Es el paso 11.1 de `docs/despliegue.md`, sin crear el repositorio de imágenes, que ya existe:

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
```

**Comprobá:** termina con `SUCCESS`. Todavía no se despliega nada.

---

## Parte B — VM `pbx` (corta llamadas alrededor de un minuto)

**Fuera del horario de campo.** Avisá a supervisión: los puestos conectados pierden la pata de audio y la recuperan solos.

### B1. Entrar y confirmar que no hay llamadas

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0014_ps_aors_contact.sql && echo "la versión trae la segunda tanda"
sudo docker exec invoke-pbx asterisk -rx "core show channels" | grep -c 'PJSIP/trunk'
```

**Comprobá:** imprime `la versión trae la segunda tanda` y después `0`: no hay llamadas hacia afuera.

### B2. Guardar lo necesario para volver atrás, y revisar el arreglo a mano

**Dónde:** la VM `pbx`.

```bash
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-tanda2.commit
sudo git -C /opt/invoke diff | sudo tee /root/invoke-antes-tanda2.diff >/dev/null
sudo docker tag invoke-pbx:actual invoke-pbx:anterior
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff infra/asterisk/extensions.conf
```

Para poder seguir probando, el `extensions.conf` de la VM puede haberse corregido a mano (C8). Lo que tiene que dar:

- `status` vacío, o solo ` M infra/asterisk/extensions.conf`.
- Si está modificado, el `diff` muestra el cambio del patrón: `_sala-X.` por `_sala-.` (o algo equivalente). La versión nueva trae ese mismo arreglo, más los comentarios y `[invoke-entrante]`, así que el cambio local se descarta en B3 y el archivo queda **igual al del repositorio**.

Si aparece otro archivo modificado, o el `diff` de `extensions.conf` cambia algo más que el patrón, pará: alguien tocó algo más en la VM y hay que entender qué antes de descartarlo (está guardado en `/root/invoke-antes-tanda2.diff`).

### B3. Pasar el repositorio a la versión nueva

**Dónde:** la VM `pbx`.

```bash
sudo git -C /opt/invoke checkout -- infra/asterisk/extensions.conf
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke status --short
grep -n '_sala-' /opt/invoke/infra/asterisk/extensions.conf
```

**Comprobá:** el `status` no muestra nada, y el `grep` muestra `exten => _sala-.,1,NoOp(Puesto ${EXTEN:5})`.

### B4. Migraciones

**Dónde:** la VM `pbx`. Es el paso 7.1 de `docs/despliegue.md`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0013_discar_numero_normalizado.sql` y `aplicada 0014_ps_aors_contact.sql`, y termina con `accesos verificados`.

Las dos son aditivas: el `ari` y el `pacer` que siguen corriendo funcionan igual con el esquema nuevo. Los teléfonos ya cargados no se revalidan. Para saber si alguno no se puede discar (el discador lo va a saltear):

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, t.numero, t.numero_normalizado FROM invoke.telefono t JOIN invoke.estudio e ON e.id = t.estudio_id
   WHERE NOT invoke.telefono_discable(t.numero_normalizado) ORDER BY 1, 2"
gcloud auth revoke --all
```

Si la lista no está vacía, esos números hay que corregirlos en la muestra y cargarlos de nuevo.

### B5. Imagen nueva y reinicio

**Dónde:** la VM `pbx`. Desde el `restart`, el PBX está caído unos segundos.

```bash
cd /opt/invoke && sudo docker build -t invoke-pbx:actual infra/asterisk
sudo systemctl restart invoke-pbx
```

### B6. Comprobá

**Dónde:** la VM `pbx`. Esperá unos 15 segundos después del reinicio.

```bash
systemctl is-active invoke-sqlproxy invoke-pbx
sudo docker exec invoke-pbx asterisk -rx "dialplan show sala-1@invoke-puesto"
sudo docker exec invoke-pbx asterisk -rx "realtime show pgsql status"
sudo docker exec invoke-pbx asterisk -rx "pjsip show contacts"
sudo docker exec invoke-pbx asterisk -rx "core reload"
sleep 5
sudo docker logs --since 2m invoke-pbx 2>&1 | grep -c 'ERROR'
```

Lo que tiene que dar, en orden:

1. `active` dos veces.
2. `'_sala-.' => 1. NoOp(Puesto ${EXTEN:5})`: el puesto 1 encuentra la extensión. Antes decía `There is no existence of sala-1@invoke-puesto extension`.
3. `Connected to invoke@127.0.0.1, port 5432 …`.
4. El trunk en estado `Avail`.
5. `0`: ni la recarga ni `pjsip show contacts` dejan errores. Antes cada una dejaba `column "contact" does not exist`.

Si el último número no es `0`, mirá cuáles son con `sudo docker logs --since 2m invoke-pbx 2>&1 | grep ERROR`.

---

## Parte C — Functions, Hosting y Cloud Run

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. Plantilla del trunk

`ari` disca ahora el número normalizado (`99123456`), sin el `+598`, que lo pone la plantilla. En `~/invoke-despliegue.env`, la línea de `INVOKE_TRUNK` tiene que quedar así:

```bash
export INVOKE_TRUNK='PJSIP/+598{numero}@trunk'
```

Si el proveedor no es Twilio y pide otro formato, la plantilla es otra (`docs/despliegue.md`, 0.3). Después:

```bash
source ~/invoke-despliegue.env
echo "$INVOKE_TRUNK"
```

**Comprobá:** imprime `PJSIP/+598{numero}@trunk`.

### C2. Functions y Hosting

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO` y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

**Comprobá:** `curl -s https://$PROYECTO.web.app/api/salud` responde `{"ok": true}`, y la web abre la pantalla de inicio de sesión.

### C3. `pacer` y `ari`

**Dónde:** tu máquina, en la raíz del repositorio, en la misma versión de A1 (la etiqueta de las imágenes es el commit). Primero `pacer` y después `ari`: el `ari` nuevo no disca un comando sin el número normalizado, y el `pacer` viejo no lo manda. `sala` no cambia en esta versión y no hace falta tocarla.

**1. Valores y etiqueta.**

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
COMUN=(--region=$REGION --service-account=invoke-run@$PROYECTO.iam.gserviceaccount.com
       --vpc-connector=invoke-vpc --vpc-egress=private-ranges-only)
echo "proyecto=$PROYECTO etiqueta=$ETIQUETA trunk=$INVOKE_TRUNK"
gcloud artifacts docker images list $IMG --include-tags --filter="tags:$ETIQUETA" --format='value(package)'
```

**Comprobá:** la línea del `echo` muestra `proyecto=invoke-equipos`, la etiqueta de A2 y `trunk=PJSIP/+598{numero}@trunk`; la lista trae las tres imágenes (`ari`, `pacer`, `sala`). Si la lista sale vacía, las imágenes no están construidas con esa etiqueta: repetí A2.

**2. `pacer`.**

```bash
gcloud run deploy pacer --image=$IMG/pacer:$ETIQUETA "${COMUN[@]}" \
  --min-instances=1 --max-instances=1 --no-cpu-throttling --ingress=internal --no-allow-unauthenticated \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest
```

**Comprobá:** termina con `Service [pacer] revision [pacer-…] has been deployed`, y `gcloud run services logs read pacer --region=$REGION --limit=20` no muestra errores de conexión a la base.

**3. `ari`, con el `INVOKE_TRUNK` nuevo.**

```bash
gcloud run deploy ari --image=$IMG/ari:$ETIQUETA "${COMUN[@]}" \
  --min-instances=1 --max-instances=1 --no-cpu-throttling --ingress=internal --no-allow-unauthenticated \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest,ARI_CLAVE=ARI_CLAVE:latest \
  --set-env-vars="ARI_URL=http://$PBX_IP_PRIVADA:8088/ari,INVOKE_TRUNK=$INVOKE_TRUNK,INVOKE_CALLER_ID=$INVOKE_CALLER_ID,GRABACIONES_BUCKET=$PROYECTO-grabaciones"
```

Son los mismos comandos del paso 11.2 de `docs/despliegue.md`. Durante el cambio de revisión de `ari`, los puestos pierden la pata un instante y la recuperan solos.

**Comprobá:**

```bash
gcloud run services describe ari --region=$REGION --format=yaml | grep -A1 'name: INVOKE_TRUNK'
gcloud run services logs read ari --region=$REGION --limit=30
```

- El primero muestra `value: PJSIP/+598{numero}@trunk`.
- Los logs muestran `conectado a ARI`, y ningún `409 Conflict` ni `comando sin numero_normalizado`.
- Los puestos que estaban conectados recuperan el audio solos: `ari` reusa su puente (DI-46).

---

## Parte D — Prueba de punta a punta

Con un encuestador cuyo número de puesto tenga **un solo dígito** (los nueve primeros usuarios del sistema; en **Administración → Usuarios** no se ve, pero cualquier encuestador de un despliegue nuevo lo es) y tu teléfono a mano:

1. **Clave corta (C7).** En **Administración → Usuarios → Nuevo usuario**, una clave inicial de 4 caracteres: el formulario no deja guardar y dice que hacen falta 12.
2. **Muestra (C9).** En un estudio de prueba, cargá una guía con tu número **escrito con espacios**, como `099 123 456`, y una segunda línea con `12345`. El resumen dice que entró un caso y que la otra línea se rechazó porque ningún teléfono es discable.
3. **Audio del puesto (C8).** El encuestador inicia sesión: la barra pasa a **Audio OK**. Antes de C8, con un puesto de un dígito, nunca pasaba.
4. **Discado (C9).** En la VM `pbx`, dejá mirando el log de Asterisk:

   ```bash
   sudo docker exec -it invoke-pbx asterisk -rvvv
   ```

   El encuestador pide el caso y llama. En el log tiene que aparecer `Called +59899123456@trunk` (tu número, sin espacios y con `+598`), y el teléfono tiene que sonar. Salí con `exit`.
5. Clasificá el intento.

Si los cinco puntos dan bien, la segunda tanda está aplicada.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B4: una migración falla | El mensaje dice cuál y por qué. No sigas con B5: el PBX sigue con la versión anterior y la base, sin la migración que falló |
| B6: `There is no existence of sala-1@invoke-puesto` | La imagen no se reconstruyó: repetí B5. `grep _sala- /opt/invoke/infra/asterisk/extensions.conf` tiene que mostrar `_sala-.` |
| B6: sigue el ERROR de `contact` | La `0014` no se aplicó: repetí B4 |
| C2: el script corta | Leé el mensaje: dice qué falta y en qué paso de `docs/despliegue.md` se arregla. No se desplegó nada |
| D3: el puesto no conecta el audio | Logs de `ari`: un `409 Conflict` al crear `puesto-…` quiere decir que `ari` es la versión vieja |
| D4: la llamada termina en 00:00 y el log dice `Called 99123456@trunk` | `INVOKE_TRUNK` sin el `+598`: C1 y redesplegar `ari` |
| D4: los logs de `ari` dicen `comando sin numero_normalizado` | Functions o `pacer` siguen en la versión vieja: C2 y C3 |
| D4: Twilio responde `400 Invalid phone number` | El número de la muestra no es el que creés: mirá `numero_normalizado` en el evento `llamada_originada` |

## Volver atrás

Las migraciones no se deshacen: son aditivas, y la versión anterior funciona con ellas (la `0013` solo agrega un control al cargar teléfonos nuevos y un campo al evento).

1. **Cloud Run.** Para `ari` y `pacer`: `gcloud run services update-traffic SERVICIO --region=$REGION --to-revisions=REVISION_ANTERIOR=100` (`gcloud run revisions list --service=SERVICIO --region=$REGION` las lista). La revisión anterior de `ari` trae su `INVOKE_TRUNK` anterior.
2. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
3. **Functions.** En tu máquina, con el commit anterior: `git checkout COMMIT_ANTERIOR`, y después `firebase deploy --only functions:invoke --project "$PROYECTO"` (esa versión todavía no trae el script). Volvé a `VERSION` al terminar, y reponé `web/js/config.js` desde `~/invoke-config.js`.
4. **PBX.** En la VM `pbx`:

   ```bash
   sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-tanda2.commit)
   sudo docker tag invoke-pbx:anterior invoke-pbx:actual
   sudo systemctl restart invoke-pbx
   ```

   Ojo: la imagen anterior tiene el patrón `_sala-X.` salvo que se haya reconstruido con el arreglo a mano; los puestos de un dígito vuelven a quedar sin audio.

Una semana después, si todo anda: `sudo docker rmi invoke-pbx:anterior` en la VM `pbx`.
