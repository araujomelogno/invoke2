# Desplegar C20: descarga de grabaciones — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con **C20** del pedido `specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`: la supervisión pide desde la sala las grabaciones de un estudio con un filtro, un trabajo aparte arma los ZIP y se bajan durante 24 horas (R20.1 a R20.8, DI-107 a DI-113). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado C18b (`docs/DESPLIEGUE - C18b asignación del supervisor y agendas.md`), es decir, la base en la migración `0024`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Migración `0025`. Qué llamadas entran en un pedido (`llamadas_para_descarga`: las de encuesta conectadas del estudio, con los filtros de fecha, disposiciones, encuestador, número llamado, número original y caso) y su resumen. La cola de pedidos (`invoke.descarga`), que la aplicación solo lee: la escriben funciones que validan quién puede, que el pedido tenga grabaciones y que el enlace sea de quien lo pidió y no haya vencido. Pedir, reintentar, quedar listo, fallar y cada enlace generado son hechos nuevos en el log |
| Cloud Storage | Un bucket nuevo, `$PROYECTO-descargas`, con una regla de ciclo de vida que borra los ZIP al día. `invoke-run` pasa a poder **leer** el bucket de grabaciones (hasta ahora solo subía) |
| Cloud Run | Un **trabajo** nuevo (Cloud Run Job, no un servicio), `descargas`, con ffmpeg: arma los ZIP. No queda nada corriendo: lo lanza la API al pedir y termina cuando vacía la cola. `ari`, `sala` y `pacer` no cambian |
| Functions | Rutas nuevas de la sala: opciones del pedido, resumen, pedir, «Mis descargas», reintentar y el enlace firmado. Una variable nueva, `DESCARGAS_JOB`, con el nombre del trabajo a lanzar |
| Hosting | En la consola de supervisión, la vista nueva **Descargar grabaciones**, y el botón **Grabaciones…** en la búsqueda de casos de **Agendas y asignación** |

**No cambia:** el PBX, los servicios `ari`, `sala` y `pacer`, los secretos ni `web/js/config.js`. Las grabaciones no se tocan: el trabajo solo las lee.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: migrar | No | 5 minutos |
| C | Bucket y permisos | No | 5 minutos |
| D | Imagen y trabajo `descargas` | No | 15 minutos (la construcción) |
| E | Functions y Hosting | No | 10 minutos |
| F | Prueba | — | 15 minutos |

Se puede hacer con la sala trabajando: nada de esto toca la telefonía.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte F: un usuario **supervisor** y un estudio con al menos una llamada conectada **de hoy** cuya grabación ya esté en el bucket (`gcloud storage ls gs://$PROYECTO-grabaciones/**` la lista). Puede ser el estudio de prueba de C18b.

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
ls db/migrations/0025_descarga_de_grabaciones.sql infra/cloudrun/Dockerfile.descargas
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los dos archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0025_descarga_de_grabaciones.sql && echo "la versión trae C20"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c20.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C20`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`.

### B2. Migración

**Dónde:** la VM `pbx`, con tu usuario de `gcloud` (paso 7 de `docs/despliegue.md`).

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.descarga" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.descarga', 'INSERT')"
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0025_descarga_de_grabaciones.sql` y termina con `accesos verificados`.
- La primera consulta da `0` (la cola existe, vacía) y la segunda `f`: la aplicación no escribe la cola directo.

Dejá la sesión de la VM abierta: la parte F la vuelve a usar.

---

## Parte C — Bucket y permisos

**Dónde:** tu máquina.

### C1. El bucket de las descargas

Un bucket aparte, y no una carpeta del de grabaciones: así la regla que borra al día no puede alcanzar nunca a una grabación.

```bash
source ~/invoke-despliegue.env
gcloud storage buckets create gs://$PROYECTO-descargas --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention
echo '{"rule": [{"action": {"type": "Delete"}, "condition": {"age": 1}}]}' > /tmp/descargas-ciclo.json
gcloud storage buckets update gs://$PROYECTO-descargas --lifecycle-file=/tmp/descargas-ciclo.json
gcloud storage buckets describe gs://$PROYECTO-descargas --format='value(lifecycle_config)'
```

**Comprobá:** la última línea muestra la regla con `Delete` y `age: 1`.

Cloud Storage aplica la regla una vez por día, así que un ZIP puede quedar en el bucket hasta unas 48 horas. No importa para el acceso: el enlace lo firma la API y nunca vale más allá de las 24 horas del pedido (DI-110).

### C2. Quién puede qué

| Cuenta | Necesita | Para |
| --- | --- | --- |
| `invoke-run` (el trabajo) | Leer el bucket de grabaciones | Armar los ZIP |
| `invoke-run` (el trabajo) | Crear y borrar en el de descargas | Dejar los ZIP, y borrarlos si el armado falla a mitad |
| Cuenta de Compute (Functions) | Leer el de descargas | Firmar el enlace: ya lo tiene, por el `roles/storage.objectViewer` del proyecto (paso 5.2) |
| Cuenta de Compute (Functions) | Ejecutar el trabajo | Lanzarlo al pedir (se da en D2, cuando el trabajo existe) |

```bash
source ~/invoke-despliegue.env
SA_RUN=invoke-run@$PROYECTO.iam.gserviceaccount.com
gcloud storage buckets add-iam-policy-binding gs://$PROYECTO-grabaciones \
  --member=serviceAccount:$SA_RUN --role=roles/storage.objectViewer >/dev/null && echo "invoke-run lee las grabaciones"
gcloud storage buckets add-iam-policy-binding gs://$PROYECTO-descargas \
  --member=serviceAccount:$SA_RUN --role=roles/storage.objectAdmin >/dev/null && echo "invoke-run escribe las descargas"
```

**Comprobá:** imprime las dos líneas.

---

## Parte D — Imagen y trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Construir la imagen

`cloudbuild.yaml` construye las cuatro imágenes (las tres de siempre y `descargas`). Solo se usa la nueva: `ari`, `sala` y `pacer` **no** se vuelven a desplegar.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/descargas --include-tags --format='value(tags)'
```

**Comprobá:** la última línea incluye `$ETIQUETA`.

### D2. Crear el trabajo y dejar que Functions lo lance

Una tarea por ejecución, sin reintentos de Cloud Run: los reintentos los lleva la base (un armado que se cae se retoma a los 15 minutos, y a la tercera vez queda en «falló», DI-109). Tres horas de tope alcanzan para varios GB.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs create descargas --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA \
  --region=$REGION --service-account=invoke-run@$PROYECTO.iam.gserviceaccount.com \
  --vpc-connector=invoke-vpc --vpc-egress=private-ranges-only \
  --tasks=1 --max-retries=0 --task-timeout=3h --cpu=1 --memory=1Gi \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest --set-env-vars=DESCARGAS_BUCKET=$PROYECTO-descargas
gcloud run jobs add-iam-policy-binding descargas --region=$REGION \
  --member=serviceAccount:$SA_COMPUTE --role=roles/run.invoker >/dev/null && echo "Functions puede lanzar el trabajo"
gcloud run jobs execute descargas --region=$REGION --wait
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=descargas" --limit=5 --format='value(textPayload)'
```

**Comprobá:**

- La ejecución termina bien (`Execution [descargas-…] has successfully completed`).
- Los logs muestran `cola vacía: 0 pedidos armados`: el trabajo llega a la base y no había nada para armar.

### D3. La variable de Functions

```bash
source ~/invoke-despliegue.env
grep -q '^DESCARGAS_JOB=' functions/.env.$PROYECTO \
  || echo "DESCARGAS_JOB=projects/$PROYECTO/locations/$REGION/jobs/descargas" >> functions/.env.$PROYECTO
grep '^DESCARGAS_JOB=' functions/.env.$PROYECTO
```

**Comprobá:** imprime `DESCARGAS_JOB=projects/invoke-equipos/locations/…/jobs/descargas`, con tu región.

---

## Parte E — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### E1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO` y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### E2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/supervision/descargas
curl -s https://$PROYECTO.web.app/js/descargas-reglas.js | grep -c textoFiltro
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `{"error": "falta el token de sesión"}` y `401`: la ruta existe. Si da `404`, Functions quedó en la versión anterior.
3. Un número mayor que `0`: la consola nueva está publicada.

Los supervisores recargan la consola (Ctrl+Shift+R, o Cmd+Shift+R en macOS) para ver **Descargar grabaciones**. El puesto no cambia.

---

## Parte F — Prueba

En el navegador, en `https://invoke-equipos.web.app`, como supervisor, con el estudio de «Antes de empezar».

1. **El resumen.** En **Supervisión → Descargar grabaciones**, elegí el estudio y dejá el rango de la última semana. **Comprobá:** abajo aparecen las grabaciones, los minutos, el peso y las llamadas sin grabación. Cambiá a **MP3**: el peso baja a una cuarta parte. Escribí un número llamado que no exista: queda en `0` y **Pedir la descarga** no se puede tocar. Borralo.
2. **Pedir.** Tocá **Pedir la descarga**. **Comprobá:** el aviso «Pedido en cola…», y en **Mis descargas** el pedido «en cola», que en menos de un minuto pasa a «armando» con porcentaje y después a «lista» con su botón (la lista se refresca sola). Si se queda en cola más de dos minutos, ver «Si algo falla».
3. **Bajar.** Tocá **Descargar**. **Comprobá:** el navegador guarda `CODIGO-grabaciones-N.zip`. Adentro, una grabación por llamada con nombres como `2026-12-09_143015_H-17_Ana-Perez_4-3.mp3` y un `indice.csv` que abre en Excel con las tildes bien.
4. **Los hechos.** En la VM `pbx`, con el `ADMIN_DSN` de la parte B:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.tipo, coalesce(u.nombre, e.autor), e.datos ->> 'grabaciones', e.datos ->> 'parte' FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo LIKE 'descarga_%' ORDER BY e.id DESC LIMIT 3"
   ```

   **Comprobá:** de arriba abajo, `descarga_enlace` con tu nombre y la parte `1`, `descarga_lista` de `sistema` con las grabaciones, y `descarga_pedida` con tu nombre y las mismas grabaciones.
5. **El atajo.** En **Agendas y asignación**, buscá un caso con llamadas de hoy y tocá **Grabaciones…**. **Comprobá:** se abre el pedido con «Solo las llamadas del caso…» y el rango de sus llamadas.
6. **El bucket.** En tu máquina: `gcloud storage ls gs://$PROYECTO-descargas/**` lista el ZIP del punto 2. Mañana ya no va a estar.

Si los puntos dan bien, C20 está desplegado. Al terminar, en la VM: `gcloud auth revoke --all`.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: la migración falla | El mensaje dice por qué; la migración entera se deshizo y la versión vieja sigue andando igual. No sigas |
| B2: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| D2: la ejecución de prueba falla con un error de conexión a la base | Falta `--vpc-connector=invoke-vpc` o el secreto: `gcloud run jobs describe descargas --region=$REGION` |
| E2: `/api/supervision/descargas` da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| F1: no aparece **Descargar grabaciones** | Hosting viejo o caché: recargá forzando |
| F1: todo da `0` | No hay llamadas conectadas en el rango, o sus grabaciones siguen en el PBX (el resumen lo dice). Ampliá el rango |
| F2: el pedido queda «en cola» | Functions no pudo lanzar el trabajo. Logs de Functions: `no se pudo lanzar`. Un `403` es el permiso de D2 (si persiste, dale a `$SA_COMPUTE` `roles/run.developer` sobre el trabajo); sin ese mensaje, falta `DESCARGAS_JOB` (D3) y volvé a desplegar Functions. Mientras tanto, `gcloud run jobs execute descargas --region=$REGION` lo arma a mano. Mirar **Mis descargas** vuelve a lanzarlo cada vez que encuentra uno en cola hace más de dos minutos |
| F2: queda en «falló» con `403` o `Forbidden` | Permisos de C2 sobre los buckets. Corregí y tocá **Reintentar** |
| F2: «falló» con «ninguna grabación del pedido está en el bucket» | Las grabaciones del log no están en el bucket (la retención las borró, o se movieron). El índice anota las que falten; si faltan todas, el pedido falla |
| F3: **Descargar** da «error interno» | Functions no puede firmar: el permiso `roles/iam.serviceAccountTokenCreator` de la cuenta de Compute sobre sí misma (paso 5.2), el mismo que usa «Escuchar» |
| F3: «vencido, pedilo de nuevo» | Pasaron 24 horas desde que quedó lista: **Pedir de nuevo** arma otro con el mismo filtro |

## Volver atrás

La migración no se deshace: los pedidos y los hechos quedan, y la versión anterior de la consola simplemente no muestra la vista.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
2. **Functions.** En tu máquina, con el commit anterior (la variable `DESCARGAS_JOB` puede quedar: la versión anterior no la lee):

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

3. **Trabajo y bucket.** Si no se van a usar más, en tu máquina (borra los ZIP que queden; las grabaciones no se tocan):

   ```bash
   source ~/invoke-despliegue.env
   gcloud run jobs delete descargas --region=$REGION
   gcloud storage rm --recursive gs://$PROYECTO-descargas
   gcloud storage buckets remove-iam-policy-binding gs://$PROYECTO-grabaciones \
     --member=serviceAccount:invoke-run@$PROYECTO.iam.gserviceaccount.com --role=roles/storage.objectViewer
   ```

4. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c20.commit)`.
