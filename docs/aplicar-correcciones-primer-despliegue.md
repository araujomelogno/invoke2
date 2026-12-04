# Aplicar las correcciones del primer despliegue — INVOKE 2

Dec 4, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con las correcciones del primer despliegue, las del PR #6 (`specs/INVOKE 2 — Correcciones del primer despliegue.md`). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: la sección «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

Hoy el sistema funciona con tres parches provisorios puestos a mano. Este procedimiento los reemplaza por lo que trae el repositorio:

| Qué | Hoy (provisorio) | Después |
| --- | --- | --- |
| `cargar_entorno.sh` en la VM | Con un `exit 0` y una línea `PGSSLMODE=disable` agregados a mano | La versión del repositorio, sin cambios locales |
| Conexión de Asterisk a la base | Directo a la IP privada de Cloud SQL, sin cifrar | En claro hasta el Cloud SQL Auth Proxy de la misma VM; del proxy a Cloud SQL, cifrada |
| Cifrado de la base (`--ssl-mode`) | `ALLOW_UNENCRYPTED_AND_ENCRYPTED` | `ENCRYPTED_ONLY`: rechaza toda conexión sin cifrar |

Además:

- **Servicio nuevo en la VM `pbx`:** `invoke-sqlproxy`. El PBX depende de él: sin el proxy, el PBX no arranca.
- **Permiso nuevo:** `roles/cloudsql.client` para la cuenta de servicio `invoke-pbx`.
- **`/etc/invoke/pbx.conf`:** entran `DB_INSTANCIA` y `CORREO_SISTEMAS`; salen `DB_HOST` y `DB_PUERTO`.

**No hay que redesplegar Functions, Cloud Run ni Hosting**: el PR #6 no los cambia.

## Cuándo y cuánto tarda

El procedimiento tiene tres partes. Solo la B corta llamadas.

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Preparación: permiso, configuración, proxy e imagen nueva | No. Se puede hacer en horario de campo | 20 a 30 minutos (la imagen tarda en construirse) |
| B | Cambio del PBX a la versión nueva | **Sí, alrededor de un minuto.** Fuera del horario de campo | 10 minutos |
| C | Volver a exigir cifrado en la base | No debería. Igual, fuera del horario de campo | 10 minutos |

Conviene hacer B y C en la misma ventana, una después de la otra.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud` y el archivo de valores `~/invoke-despliegue.env` del despliegue original (`docs/despliegue.md`, paso 0.4).
- Rol **Propietario** en el proyecto: para dar el permiso nuevo y cambiar la base.
- La versión a instalar: el commit `519fe50` de `main` (el merge del PR #6) o cualquier etiqueta o commit posterior.

**Shell.** Si tu terminal es zsh (macOS), corré esto primero en cada terminal nueva. Sin esa opción, zsh no reconoce los comentarios `#` de los bloques:

```bash
setopt interactivecomments
```

En la VM el shell es bash y no hace falta.

---

## Parte A — Preparación (no corta llamadas)

### A1. Verificar el estado actual

**Dónde:** tu máquina.

```bash
source ~/invoke-despliegue.env
gcloud config set project $PROYECTO
gcloud sql instances describe invoke --format='value(settings.ipConfiguration.sslMode)'
gcloud sql instances describe invoke --format='value(connectionName)'
gcloud services list --enabled --filter=name:sqladmin.googleapis.com --format='value(name)'
```

**Comprobá:**

- El primer `describe` responde `ALLOW_UNENCRYPTED_AND_ENCRYPTED`: el provisorio sigue puesto.
- El segundo responde el nombre de la instancia con la forma `proyecto:región:invoke`, por ejemplo `invoke-equipos:southamerica-east1:invoke`.
- El último responde `sqladmin.googleapis.com`: la API que usa el proxy está habilitada. Si no responde nada: `gcloud services enable sqladmin.googleapis.com`.

### A2. Dar el permiso a la cuenta del PBX

**Dónde:** tu máquina.

El proxy se autentica ante Cloud SQL con la cuenta de servicio de la VM, que hoy no tiene ese permiso.

```bash
source ~/invoke-despliegue.env
gcloud projects add-iam-policy-binding $PROYECTO \
  --member=serviceAccount:invoke-pbx@$PROYECTO.iam.gserviceaccount.com \
  --role=roles/cloudsql.client --condition=None >/dev/null
gcloud projects get-iam-policy $PROYECTO --flatten='bindings[].members' \
  --filter="bindings.role=roles/cloudsql.client AND bindings.members:invoke-pbx" \
  --format='value(bindings.members)'
```

**Comprobá:** el último comando imprime `serviceAccount:invoke-pbx@…`. Un permiso nuevo puede tardar hasta un par de minutos en aplicarse.

### A3. Agregar los valores nuevos a `/etc/invoke/pbx.conf`

**Dónde:** tu máquina. El comando entra a la VM y hace el cambio allá, con los valores de tu archivo de valores, así no hay que tipearlos.

Por ahora **solo se agregan** `DB_INSTANCIA` y `CORREO_SISTEMAS`. `DB_HOST` queda hasta la parte B, porque el PBX que está corriendo todavía lo necesita si se reinicia. Antes del cambio se guarda una copia del archivo, que sirve para volver atrás.

```bash
source ~/invoke-despliegue.env
INSTANCIA=$(gcloud sql instances describe invoke --format='value(connectionName)')
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap --command="
  sudo test -e /etc/invoke/pbx.conf.antes-proxy || sudo cp -p /etc/invoke/pbx.conf /etc/invoke/pbx.conf.antes-proxy
  sudo grep -q '^DB_INSTANCIA=' /etc/invoke/pbx.conf \
    || printf 'DB_INSTANCIA=%s\nCORREO_SISTEMAS=%s\n' '$INSTANCIA' '$CORREO_SISTEMAS' | sudo tee -a /etc/invoke/pbx.conf >/dev/null
  sudo cat /etc/invoke/pbx.conf"
```

Se puede correr dos veces sin problema: si `DB_INSTANCIA` ya está, no la vuelve a agregar.

**Comprobá:** el archivo que imprime tiene `DB_INSTANCIA=` con el mismo valor que mostró A1, `CORREO_SISTEMAS=` con el correo de sistemas, y **todavía** `DB_HOST=`.

### A4. Traer la versión nueva a una carpeta aparte

**Dónde:** tu máquina para entrar; el resto, en la VM `pbx`.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM. La versión nueva se extrae en `/tmp/invoke-nueva` **sin tocar `/opt/invoke`**: el PBX que está corriendo sigue usando el repositorio como está.

```bash
VERSION=519fe50          # o la etiqueta/commit posterior que vayas a instalar
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke merge-base --is-ancestor 519fe50 $VERSION && echo "la versión incluye el PR #6"
sudo rm -rf /tmp/invoke-nueva && mkdir /tmp/invoke-nueva
sudo git -C /opt/invoke archive $VERSION infra/asterisk | tar -x -C /tmp/invoke-nueva
ls /tmp/invoke-nueva/infra/asterisk/instalar_sqlproxy.sh
```

**Comprobá:** imprime `la versión incluye el PR #6` y el `ls` muestra el archivo, sin error.

### A5. Instalar el proxy de Cloud SQL

**Dónde:** la VM `pbx`.

El script baja el binario del proxy (versión 2.28.0), verifica su hash contra el que está fijo en el repositorio, instala el servicio `invoke-sqlproxy` y lo arranca. El PBX actual no se entera: todavía no depende del proxy ni lo usa.

Opcional, una sola vez: compará el hash que trae el script con el publicado en las notas de la versión 2.28.0 en <https://github.com/GoogleCloudPlatform/cloud-sql-proxy/releases> (fila `cloud-sql-proxy.linux.amd64`). Deberían coincidir.

```bash
grep '^SHA256=' /tmp/invoke-nueva/infra/asterisk/instalar_sqlproxy.sh
sudo /tmp/invoke-nueva/infra/asterisk/instalar_sqlproxy.sh
```

**Comprobá:**

- El script termina con `Proxy v2.28.0 instalado y escuchando en 127.0.0.1:5432`.
- `systemctl is-active invoke-sqlproxy` responde `active`.
- La base responde a través del proxy, con el usuario de Asterisk. Tiene que imprimir un número (los puestos registrados en la base), no un error:

```bash
sudo docker run --rm --network host postgres:16 psql \
  "postgresql://asterisk_rt_login:$(sudo gcloud secrets versions access latest --secret=DB_CLAVE_ASTERISK)@127.0.0.1:5432/invoke?sslmode=disable" \
  -Atc "SELECT count(*) FROM asterisk.ps_endpoints"
```

Si falla, el motivo está en `sudo journalctl -u invoke-sqlproxy -n 30 --no-pager` (ver «Si algo falla»).

### A6. Construir la imagen nueva del PBX

**Dónde:** la VM `pbx`. Tarda unos minutos.

La imagen se construye con otro nombre (`invoke-pbx:nueva`), así el PBX que está corriendo no la toma hasta la parte B.

```bash
sudo docker build -t invoke-pbx:nueva /tmp/invoke-nueva/infra/asterisk
sudo docker image ls invoke-pbx
```

**Comprobá:** la lista muestra `invoke-pbx` con las etiquetas `actual` (la que está corriendo) y `nueva`.

La preparación termina acá. Podés salir de la VM (`exit`) y seguir con la parte B en la ventana sin campo.

---

## Parte B — Cambio del PBX (corta llamadas alrededor de un minuto)

**Fuera del horario de campo.** Avisá a supervisión: los puestos conectados pierden la pata de audio y la recuperan solos.

### B1. Entrar y confirmar que no hay llamadas

**Dónde:** tu máquina para entrar; el resto, en la VM `pbx`.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=519fe50          # la misma de A4
sudo docker exec invoke-pbx asterisk -rx "core show channels" | grep -c 'PJSIP/trunk'
```

**Comprobá:** responde `0`: no hay llamadas hacia afuera. Las patas de los puestos (`PJSIP/p…`) pueden estar y se recuperan solas. En la consola de supervisión, ningún puesto tiene que estar en llamada.

### B2. Guardar lo necesario para volver atrás

**Dónde:** la VM `pbx`.

```bash
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-proxy.commit
sudo git -C /opt/invoke diff | sudo tee /root/invoke-antes-proxy.diff >/dev/null
sudo cp -p /etc/systemd/system/invoke-pbx.service /root/invoke-pbx.service.antes-proxy
sudo docker tag invoke-pbx:actual invoke-pbx:anterior
sudo git -C /opt/invoke status --short
```

**Comprobá:** el último comando muestra **solo** ` M infra/asterisk/cargar_entorno.sh`, que es el parche a mano. Si aparece otro archivo modificado, pará: alguien cambió algo más en la VM y hay que entender qué antes de descartarlo (está guardado en `/root/invoke-antes-proxy.diff`).

### B3. Pasar el repositorio a la versión nueva

**Dónde:** la VM `pbx`.

```bash
sudo git -C /opt/invoke checkout -- infra/asterisk/cargar_entorno.sh
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke status --short
```

**Comprobá:** el `status` no muestra nada: el repositorio de la VM queda igual a la versión, sin cambios locales.

### B4. Configuración, servicio e imagen, y reinicio

**Dónde:** la VM `pbx`. Desde el último comando, el PBX está caído unos segundos.

```bash
sudo sed -i '/^DB_HOST=/d; /^DB_PUERTO=/d' /etc/invoke/pbx.conf
sudo install -m 0644 /opt/invoke/infra/asterisk/invoke-pbx.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo docker tag invoke-pbx:nueva invoke-pbx:actual
sudo systemctl restart invoke-pbx
```

### B5. Comprobá

**Dónde:** la VM `pbx`. Esperá unos 15 segundos después del reinicio.

```bash
systemctl is-active invoke-sqlproxy invoke-pbx
sudo journalctl -u invoke-pbx -n 30 --no-pager
sudo grep -E '^(DB_PUERTO|PGSSLMODE)=' /run/invoke-pbx.env
sudo docker exec invoke-pbx asterisk -rx "realtime show pgsql status"
sudo docker exec invoke-pbx asterisk -rx "pjsip show contacts"
sudo docker exec invoke-pbx asterisk -rx "ari show apps"
```

Lo que tiene que dar, en orden:

1. `active` dos veces.
2. El log no muestra `FAILURE`, `Faltan variables`, `Falta` ni `No se pudo leer el secreto`.
3. `DB_PUERTO=5432` y `PGSSLMODE=disable`.
4. `Connected to invoke@127.0.0.1, port 5432 …`: Asterisk llega a la base por el proxy.
5. El trunk en estado `Avail`.
6. Las aplicaciones de `ari`. Si la lista está vacía, esperá un minuto: `ari` reconecta solo.

**Prueba con un puesto:** un encuestador inicia sesión en la web. El puesto tiene que mostrar el audio conectado, y `sudo docker exec invoke-pbx asterisk -rx "pjsip show contacts"` tiene que listar su endpoint (`p` seguido de un número). Hacé una llamada de prueba en preview.

Si algo de esto falla y no se resuelve en unos minutos, seguí «Volver atrás», punto 1. La base todavía acepta conexiones sin cifrar, así que la versión anterior vuelve a funcionar tal cual.

---

## Parte C — Volver a exigir cifrado en la base

Recién ahora, con el PBX conectado por el proxy (B5, punto 4).

### C1. Cambiar el modo de la base

**Dónde:** tu máquina.

```bash
source ~/invoke-despliegue.env
gcloud sql instances patch invoke --ssl-mode=ENCRYPTED_ONLY
gcloud sql instances describe invoke --format='value(settings.ipConfiguration.sslMode)'
```

**Comprobá:** responde `ENCRYPTED_ONLY`.

### C2. Comprobá que todo sigue conectado

**Dónde:** la VM `pbx` y tu máquina.

En la VM `pbx`:

```bash
sudo docker exec invoke-pbx asterisk -rx "realtime show pgsql status"
```

Tiene que seguir diciendo `Connected to invoke@127.0.0.1, port 5432`.

En tu máquina, unos 10 minutos después del cambio:

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
gcloud logging read 'resource.type="cloudsql_database" AND (textPayload:"no encryption" OR textPayload:"could not accept SSL connection")' \
  --freshness=15m --limit=5 --format='value(timestamp,textPayload)'
gcloud logging read 'resource.type="cloud_run_revision" AND severity>=ERROR' \
  --freshness=15m --limit=10 --format='value(timestamp,resource.labels.service_name,textPayload)'
```

**Comprobá:**

- `/api/salud` responde `{"ok": true}`: Functions llega a la base con cifrado.
- La consulta del log de Cloud SQL **no muestra nada**: ninguna conexión intentó entrar sin cifrar.
- La de Cloud Run no muestra errores de conexión a la base de `ari`, `sala` ni `pacer`.
- Un encuestador inicia sesión y hace una llamada de prueba, como en B5.

Con esto quedan cumplidos los criterios de aceptación de C2 del encargo.

---

## Parte D — Prueba opcional: sin proxy, el PBX no arranca

Es el último criterio de aceptación de C2. Fuera del horario de campo: corta el PBX unos segundos.

**Dónde:** la VM `pbx`.

```bash
sudo systemctl stop invoke-pbx invoke-sqlproxy
sudo mv /usr/local/bin/cloud-sql-proxy /usr/local/bin/cloud-sql-proxy.prueba
sudo systemctl start invoke-pbx
sudo journalctl -u invoke-pbx -n 5 --no-pager
```

**Comprobá:** el `start` falla y el log dice `Dependency failed for PBX de INVOKE 2 (Asterisk)`. Después, dejalo como estaba:

```bash
sudo mv /usr/local/bin/cloud-sql-proxy.prueba /usr/local/bin/cloud-sql-proxy
sudo systemctl start invoke-pbx
systemctl is-active invoke-sqlproxy invoke-pbx
```

Tiene que responder `active` dos veces: arrancar el PBX arranca también el proxy.

---

## Parte E — Limpieza (una semana después)

Cuando el sistema lleva unos días funcionando sin novedad, en la VM `pbx`:

```bash
sudo rm -rf /tmp/invoke-nueva
sudo docker rmi invoke-pbx:nueva invoke-pbx:anterior
sudo rm /root/invoke-antes-proxy.commit /root/invoke-antes-proxy.diff /root/invoke-pbx.service.antes-proxy
sudo rm /etc/invoke/pbx.conf.antes-proxy
```

`docker rmi` solo borra las etiquetas: la imagen en uso sigue como `invoke-pbx:actual`.

---

## Si algo falla

| Dónde | Síntoma | Causa probable | Qué hacer |
| --- | --- | --- | --- |
| A3 | `DB_INSTANCIA` no aparece en el archivo | El comando no llegó a la VM | Revisar el error de `gcloud compute ssh`; correr A3 de nuevo |
| A5 | `El hash del proxy descargado no coincide` | Descarga corrupta o interceptada | No instalar. Reintentar; si persiste, avisar antes de seguir |
| A5 | `Falta DB_INSTANCIA` | A3 no se aplicó | Rehacer A3 |
| A5 | El log del proxy dice `NOT_AUTHORIZED`, `PERMISSION_DENIED` o `403` | Falta `roles/cloudsql.client`, o todavía no se aplicó | Revisar A2; esperar dos minutos y `sudo systemctl restart invoke-sqlproxy` |
| A5 | El log del proxy dice que la instancia no existe | `DB_INSTANCIA` mal escrita | Comparar con A1; corregir con `sudo nano /etc/invoke/pbx.conf` y reiniciar el proxy |
| A5 | El log del proxy habla de `sqladmin.googleapis.com` | API sin habilitar | `gcloud services enable sqladmin.googleapis.com` en tu máquina |
| A5 | El proxy está `active` pero `psql` dice `password authentication failed` | La clave de `asterisk_rt_login` no coincide con `DB_CLAVE_ASTERISK` | Es un problema anterior a este cambio: «Rotar una clave» en `docs/despliegue.md` |
| B5 | `Dependency failed for PBX de INVOKE 2` | El proxy no arrancó | `sudo journalctl -u invoke-sqlproxy -n 30 --no-pager`; ver las filas de A5 |
| B5 | `Faltan variables de entorno: …` | `pbx.conf` incompleto | Comparar con `/etc/invoke/pbx.conf.antes-proxy` |
| B5 | `realtime show pgsql status` dice `Unable to connect` | El proxy no llega a la base | **No busques el motivo en el log de Asterisk**: por un defecto de Asterisk, el mensaje sale vacío. Está en `sudo journalctl -u invoke-sqlproxy` |
| C2 | La consulta del log de Cloud SQL muestra `no encryption` | Algún cliente todavía entra sin cifrar | Mirar la IP de origen en el mensaje. Si es `10.10.0.10`, es el PBX: revisar B5. Si es otra, volver al modo anterior (Volver atrás, punto 2) y avisar |
| C2 | `/api/salud` falla o Cloud Run muestra errores de base | Un servicio no cifra | Volver atrás, punto 2, y avisar con el error |

## Volver atrás

### 1. Si falla la parte B

**Dónde:** la VM `pbx`. Vuelve al PBX exactamente como estaba, con los parches a mano. La base sigue aceptando conexiones sin cifrar, así que funciona.

```bash
sudo git -C /opt/invoke checkout "$(sudo cat /root/invoke-antes-proxy.commit)"
sudo git -C /opt/invoke apply /root/invoke-antes-proxy.diff
sudo cp -p /etc/invoke/pbx.conf.antes-proxy /etc/invoke/pbx.conf
sudo cp -p /root/invoke-pbx.service.antes-proxy /etc/systemd/system/invoke-pbx.service
sudo systemctl daemon-reload
sudo docker tag invoke-pbx:anterior invoke-pbx:actual
sudo systemctl restart invoke-pbx
sudo docker exec invoke-pbx asterisk -rx "realtime show pgsql status"
```

El último comando tiene que decir `Connected to invoke@`, con la IP privada de la base. El proxy queda instalado pero sin uso, y no molesta.

### 2. Si falla la parte C

**Dónde:** tu máquina. Vuelve la base al modo provisorio:

```bash
gcloud sql instances patch invoke --ssl-mode=ALLOW_UNENCRYPTED_AND_ENCRYPTED
```

El PBX no necesita volver atrás: por el proxy funciona con los dos modos.
