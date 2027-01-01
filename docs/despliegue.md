# Guía de despliegue — INVOKE 2

Dec 4, 2026 · @Equipos

Instrucciones paso a paso para desplegar INVOKE 2 de cero en Google Cloud y Firebase, hasta la primera llamada. Se siguen en orden: cada paso usa lo que dejó el anterior. Las razones de diseño de cada pieza están en `docs/decisiones.md`; acá solo está qué hacer.

**Cómo leer cada paso.** Cada uno dice **dónde** se ejecuta (tu máquina, la VM del PBX, la VM del TURN o la consola web), los comandos para copiar y pegar, y un bloque **Comprobá** con lo que tiene que dar. No sigas al paso siguiente si la comprobación falla: al final hay una tabla de problemas frecuentes.

**Valores para completar.** Casi todos los comandos toman los valores de variables (`$PROYECTO`, `$DB_IP`) y se pegan tal cual. Los pocos valores que hay que escribir a mano aparecen como una PALABRA_EN_MAYÚSCULAS sin `$` delante, por ejemplo `VERSION` o `UID_DEL_USUARIO`: reemplazala antes de ejecutar. El comentario de la misma línea dice qué va ahí.

**Tiempo estimado:** entre 3 y 4 horas, más lo que tarde en propagarse el DNS y lo que demore el proveedor del trunk en habilitar la IP.

## Índice

| Paso | Qué | Dónde |
| --- | --- | --- |
| 0 | Antes de empezar: herramientas, datos y archivo de valores | Tu máquina |
| 1 | Proyecto de Google Cloud y Firebase | Tu máquina |
| 2 | Red, IP fijas, firewall y DNS | Tu máquina y el DNS |
| 3 | Secretos | Tu máquina |
| 4 | Base de datos (Cloud SQL) | Tu máquina |
| 5 | Bucket de grabaciones y cuentas de servicio | Tu máquina |
| 6 | VM del PBX: crearla y prepararla | Tu máquina y la VM `pbx` |
| 7 | Esquema y usuarios de la base | VM `pbx` |
| 8 | PBX Asterisk | Tu máquina y la VM `pbx` |
| 9 | TURN | Tu máquina y la VM `turn` |
| 10 | Firebase: autenticación y app web | Consola de Firebase y tu máquina |
| 11 | Servicios de Cloud Run (`ari`, `sala`, `pacer`) y el trabajo `descargas` | Tu máquina |
| 12 | Functions y Hosting | Tu máquina |
| 13 | Primer administrador | Consola de Firebase y VM `pbx` |
| 14 | Verificación de punta a punta | Navegador y teléfono |

Después: actualizar, operar, problemas frecuentes, PBX de laboratorio (apéndice A), qué se despliega y por qué (apéndice B) y desarrollo local.

## Qué se despliega

```mermaid
flowchart LR
  N[Navegador] -->|HTTPS| F[Firebase<br/>Hosting, Auth, Functions]
  N -->|WebSocket| S[Cloud Run: sala]
  N -->|SIP/WSS, SRTP| A[Asterisk 22 en VM pbx]
  N -.->|si la red lo exige| T[coturn en VM turn]
  T --> A
  F -->|conector VPC| PG[(Cloud SQL Postgres)]
  S --> PG
  ARI[Cloud Run: ari] --> PG
  ARI -->|ARI, IP privada| A
  P[Cloud Run: pacer] --> PG
  A -->|realtime, solo lectura| PG
  A --> TR[Trunk SIP del proveedor]
  ARI --> B[(Bucket de grabaciones)]
```

| Componente | Dónde corre | Tamaño | Origen en el repositorio |
| --- | --- | --- | --- |
| Web (puesto, sala, administración, editor) | Firebase Hosting | CDN | `web/` |
| API | Cloud Functions (2.ª gen.) | 0 a 10 instancias | `functions/` + `invoke/` |
| `sala` (WebSocket de la consola y el puesto) | Cloud Run | 1 a 3 instancias | `services/sala` |
| `ari` (único que le habla a Asterisk) | Cloud Run, interno | **exactamente 1** | `services/ari` |
| `pacer` (discador power y predictivo) | Cloud Run, interno | **exactamente 1** | `services/pacer` |
| Base | Cloud SQL Postgres 16, solo IP privada | 2 vCPU, 8 GB | `db/migrations` |
| PBX | VM Ubuntu 26.04 con Docker: Asterisk 22 | e2-standard-2, 50 GB | `infra/asterisk` |
| TURN | VM Ubuntu 26.04 con Docker: coturn | e2-small | `infra/coturn` |
| Grabaciones | Cloud Storage | ~25 GB por mes a sala llena | — |

`ari` y `pacer` van con una sola instancia porque son consumidores únicos: dos instancias originarían cada llamada dos veces.

## Paso 0 — Antes de empezar

**Dónde:** tu máquina.

### 0.1 Permisos

- Rol **Propietario** (Owner) en el proyecto de Google Cloud, o en la organización si el proyecto todavía no existe.
- Una **cuenta de facturación** activa. Firebase tiene que quedar en el plan **Blaze**: Functions no funciona en el plan gratuito.
- Acceso para crear registros en el **DNS** del dominio.
- Acceso de administración al repositorio en GitHub, para agregar una *deploy key* (paso 6).

### 0.2 Herramientas en tu máquina

| Herramienta | Versión | Cómo comprobarla |
| --- | --- | --- |
| Google Cloud CLI (`gcloud`) | reciente | `gcloud version` |
| Firebase CLI | 13 o superior | `firebase --version` (se instala con `npm install -g firebase-tools`) |
| Node.js | 22 | `node --version` |
| Python | 3.12 | `python3.12 --version` |
| git, openssl, dig | cualquiera | `git --version`, `openssl version`, `dig -v` |

**Python 3.12, no `python3`.** En macOS no viene: instalalo con `brew install python@3.12` y comprobá que `python3.12 --version` responda. El `python3` del sistema es más viejo y **no sirve como reemplazo**: el entorno virtual se crea sin quejarse y el error aparece recién en el `pip install` del paso 12.3, como `Could not find a version that satisfies the requirement firebase-functions`, sin mencionar la versión de Python. El script del paso 12.3 se niega a seguir si no encuentra `python3.12`.

No hace falta Docker en tu máquina: las imágenes de Cloud Run se construyen en Cloud Build, y la del PBX en la propia VM.

**Shell.** Los comandos de «tu máquina» están probados en bash y en zsh, el shell por defecto de macOS. En zsh, corré esto primero en cada terminal (o agregalo a `~/.zshrc`):

```bash
setopt interactivecomments
```

Sin esa opción, zsh no reconoce los comentarios `#` de los bloques: un comentario al final de una línea le llega al comando como argumentos de más. En las VM el shell es bash.

### 0.3 Datos que tenés que tener a mano

**Del proveedor del trunk SIP** (no se reevalúa el proveedor, pero sin estos datos no sale ninguna llamada):

| Dato | Para qué |
| --- | --- |
| Host (o IP) y puerto de su proxy SIP | `TRUNK_HOST`. Si el puerto no es 5060: `host:puerto` |
| IP o red desde la que manda el tráfico | `TRUNK_IP`: firewall y reconocimiento de sus llamadas |
| Dominio para el `From` | `TRUNK_DOMINIO` (muchas veces es el mismo host) |
| Usuario y clave | `TRUNK_USUARIO` y el secreto `TRUNK_CLAVE` |
| ¿Autentica por IP o exige registro? | Por IP: hay que darle la IP pública del PBX (paso 2). Con registro: paso 8.2 |
| Formato del número a discar | La **plantilla de cada tipo de número** (C17), en Administración → **Telefonía**. El sistema disca el número **normalizado**: sin espacios, sin el 0 y sin el 598 (`099 123 456` → `99123456`). El prefijo lo pone la plantilla. Fijos y celulares vienen con `PJSIP/+598{numero}@trunk` (E.164 con el signo, como pide Twilio); 0800, 0900 y cortos con `PJSIP/{numero}@trunk`. Si el proveedor pide otro formato, se cambia la plantilla, sin redesplegar. `INVOKE_TRUNK` queda solo para comandos encolados antes de la migración `0021`: dejalo igual que la plantilla de fijos |
| Número que se presenta (caller ID) | `INVOKE_CALLER_ID`, si el proveedor lo permite |
| Códecs | Tiene que aceptar G.711 A-law (PCMA) |
| Canales simultáneos contratados | En predictivo se originan varias llamadas por encuestador libre |

**Además:**

- Dos nombres DNS para crear: uno para el PBX (por ejemplo `pbx.invoke.equipos.com.uy`) y otro para el TURN (`turn.invoke.equipos.com.uy`).
- Un correo de sistemas para los avisos de Let's Encrypt.
- El **mensaje de disculpas** grabado (`invoke-disculpas.wav`): es lo que oye una persona cuando el discador abandona su llamada (texto: P-06 de `docs/decisiones.md`). Sin este archivo el PBX de producción no arranca.

### 0.4 Repositorio y archivo de valores

```bash
git clone git@github.com:araujomelogno/invoke2.git
cd invoke2
git checkout VERSION      # VERSION: la etiqueta (o el commit) de la versión a desplegar
```

Todos los comandos de tu máquina se corren **desde la raíz del repositorio** y leen los valores de un archivo que armás una sola vez. Editá los valores de ejemplo antes de guardarlo:

```bash
cat > ~/invoke-despliegue.env <<'EOF'
# Valores del despliegue de INVOKE 2. NO van claves acá: las claves viven en Secret Manager (paso 3).
export PROYECTO=invoke-equipos                  # id del proyecto de Google Cloud (es también el de Firebase)
export REGION=southamerica-east1
export ZONA=southamerica-east1-a
export PBX_NOMBRE=pbx.invoke.equipos.com.uy     # nombre DNS del PBX
export TURN_NOMBRE=turn.invoke.equipos.com.uy   # nombre DNS del TURN
export CORREO_SISTEMAS=sistemas@equipos.com.uy  # avisos de vencimiento de Let's Encrypt
export PBX_IP_PRIVADA=10.10.0.10                # IP interna fija del PBX: no la cambies
# Datos del proveedor del trunk (0.3)
export TRUNK_HOST=sip.proveedor.example
export TRUNK_IP=198.51.100.20
export TRUNK_DOMINIO=sip.proveedor.example
export TRUNK_USUARIO=usuario_del_trunk
export INVOKE_TRUNK='PJSIP/+598{numero}@trunk'  # el sistema disca 99123456; el +598 lo pone esto (0.3)
export INVOKE_CALLER_ID=''
EOF
source ~/invoke-despliegue.env
```

A medida que avances, algunos pasos agregan valores a este archivo (IP, URL). **Al abrir una terminal nueva, corré siempre `source ~/invoke-despliegue.env` primero.**

## Paso 1 — Proyecto de Google Cloud y Firebase

**Dónde:** tu máquina.

```bash
source ~/invoke-despliegue.env
gcloud auth login

# Si el proyecto ya existe, saltá las próximas tres líneas.
gcloud projects create $PROYECTO --name="INVOKE 2"
gcloud billing accounts list                                   # anotá el ID de la cuenta
gcloud billing projects link $PROYECTO --billing-account=ID_DE_LA_CUENTA     # el ID que listó el comando anterior

gcloud config set project $PROYECTO
gcloud config set compute/region $REGION
gcloud config set compute/zone $ZONA

gcloud services enable compute.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
  vpcaccess.googleapis.com servicenetworking.googleapis.com run.googleapis.com \
  cloudfunctions.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  iap.googleapis.com storage.googleapis.com firebase.googleapis.com identitytoolkit.googleapis.com \
  eventarc.googleapis.com

firebase login
firebase projects:addfirebase $PROYECTO
```

En la consola de Firebase (<https://console.firebase.google.com>), abrí el proyecto, andá a **Uso y facturación → Detalles y configuración** y confirmá que el plan es **Blaze**.

**Comprobá:**

- `gcloud billing projects describe $PROYECTO --format='value(billingEnabled)'` responde `True`.
- `firebase projects:list` muestra el proyecto.

## Paso 2 — Red, IP fijas, firewall y DNS

**Dónde:** tu máquina, y después el panel de tu proveedor de DNS.

### 2.1 Red

Una VPC propia con tres piezas: acceso privado a servicios (para que Cloud SQL tenga IP privada), un conector serverless (para que Functions y Cloud Run lleguen a la base y a ARI) y las direcciones fijas.

```bash
source ~/invoke-despliegue.env

gcloud compute networks create invoke-vpc --subnet-mode=custom
gcloud compute networks subnets create invoke-sub --network=invoke-vpc --region=$REGION --range=10.10.0.0/24

# Cloud SQL con IP privada dentro de la VPC
gcloud compute addresses create invoke-servicios --global --purpose=VPC_PEERING --prefix-length=16 --network=invoke-vpc
gcloud services vpc-peerings connect --service=servicenetworking.googleapis.com \
  --ranges=invoke-servicios --network=invoke-vpc

# Conector serverless: Functions y Cloud Run salen a la VPC por acá (10.8.0.0/28)
gcloud compute networks vpc-access connectors create invoke-vpc --region=$REGION \
  --network=invoke-vpc --range=10.8.0.0/28

# IP públicas fijas del PBX y del TURN, e IP interna fija del PBX
gcloud compute addresses create pbx-ip turn-ip --region=$REGION
gcloud compute addresses create pbx-ip-interna --region=$REGION --subnet=invoke-sub --addresses=$PBX_IP_PRIVADA

# Guardar las IP públicas en el archivo de valores
echo "export PBX_IP_PUBLICA=$(gcloud compute addresses describe pbx-ip --region=$REGION --format='value(address)')" >> ~/invoke-despliegue.env
echo "export TURN_IP_PUBLICA=$(gcloud compute addresses describe turn-ip --region=$REGION --format='value(address)')" >> ~/invoke-despliegue.env
source ~/invoke-despliegue.env
echo "PBX: $PBX_IP_PUBLICA  TURN: $TURN_IP_PUBLICA"
```

### 2.2 Firewall

La VPC es nueva, así que todo lo que no está en estas reglas queda cerrado:

```bash
# PBX: SIP solo desde el proveedor del trunk
gcloud compute firewall-rules create invoke-pbx-sip --network=invoke-vpc --target-tags=pbx \
  --source-ranges=$TRUNK_IP --allow=udp:5060
# PBX: WSS de los navegadores y RTP (navegadores, TURN y proveedor)
gcloud compute firewall-rules create invoke-pbx-medios --network=invoke-vpc --target-tags=pbx \
  --allow=tcp:8089,udp:10000-20000
# PBX: ARI (8088) solo desde el conector, para el servicio ari
gcloud compute firewall-rules create invoke-ari --network=invoke-vpc --target-tags=pbx \
  --source-ranges=10.8.0.0/28 --allow=tcp:8088
# TURN: señalización y rango de relay
gcloud compute firewall-rules create invoke-turn --network=invoke-vpc --target-tags=turn \
  --allow=udp:3478,tcp:3478,tcp:5349,udp:49152-65535
# Let's Encrypt (certbot usa el puerto 80) en las dos VM
gcloud compute firewall-rules create invoke-acme --network=invoke-vpc --target-tags=pbx,turn --allow=tcp:80
# SSH solo a través de IAP (nunca abierto a internet)
gcloud compute firewall-rules create invoke-ssh-iap --network=invoke-vpc \
  --source-ranges=35.235.240.0/20 --allow=tcp:22
```

### 2.3 DNS

En el panel de tu proveedor de DNS, creá dos registros `A`. El TTL puede ser de 300 segundos.

| Nombre | Tipo | Valor |
| --- | --- | --- |
| el valor de `$PBX_NOMBRE` | A | el valor de `$PBX_IP_PUBLICA` |
| el valor de `$TURN_NOMBRE` | A | el valor de `$TURN_IP_PUBLICA` |

Si el proveedor del trunk autentica por IP, mandale ahora `$PBX_IP_PUBLICA` para que la habilite.

**Comprobá:**

- `gcloud compute networks vpc-access connectors describe invoke-vpc --region=$REGION --format='value(state)'` responde `READY`.
- `gcloud compute firewall-rules list --filter=network:invoke-vpc` muestra las 6 reglas.
- `dig +short $PBX_NOMBRE` y `dig +short $TURN_NOMBRE` devuelven las IP públicas. Puede tardar unos minutos; hace falta para los pasos 8 y 9.

## Paso 3 — Secretos

**Dónde:** tu máquina.

Ninguna clave vive en el repositorio ni en una VM: todas están en Secret Manager. Las claves se generan en hexadecimal porque algunas van dentro de una URL de conexión, donde `/` o `+` la romperían.

```bash
source ~/invoke-despliegue.env
nuevo_secreto() { openssl rand -hex 24 | tr -d '\n' | gcloud secrets create "$1" --data-file=-; }

nuevo_secreto DB_CLAVE_POSTGRES    # usuario postgres de Cloud SQL (solo para administrar)
nuevo_secreto DB_CLAVE_API         # usuario invoke_api (Functions y Cloud Run)
nuevo_secreto DB_CLAVE_ASTERISK    # usuario asterisk_rt_login (PBX, solo lectura)
nuevo_secreto DB_CLAVE_TABLERO     # usuario invoke_tablero (tablero de productividad)
nuevo_secreto ARI_CLAVE            # usuario invoke de ARI (servicio ari ↔ PBX)
nuevo_secreto TURN_SECRETO         # secreto compartido entre la API y coturn
```

La clave de la API de Claude, que usa **Armar desde Word** en el editor de cuestionario (C47), se crea con un valor de relleno. La función queda apagada mientras `INVOKE_CLAUDE_MODELO` no esté en el `.env` de Functions (12.2). Para prenderla, seguí la parte F de `docs/DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md`. El secreto tiene que existir igual, porque la función lo declara: sin él, el despliegue de 12.3 se frena.

```bash
printf 'sin-configurar' | gcloud secrets create ANTHROPIC_API_KEY --data-file=-
```

La clave del trunk la da el proveedor. Se escribe sin que se vea ni quede en el historial (así funciona igual en bash y en zsh: `read -p` en zsh significa otra cosa):

```bash
printf 'Clave del trunk: ' >&2
read -rs T
printf '%s' "$T" | gcloud secrets create TRUNK_CLAVE --data-file=-
unset T; echo
```

El secreto `DATABASE_URL` se crea en el paso 4, cuando se conoce la IP de la base.

**Comprobá:**

- `gcloud secrets list --format='value(name)'` muestra los 8 secretos.
- `gcloud secrets versions access latest --secret=TRUNK_CLAVE | wc -c` muestra el largo de la clave del trunk, no `0`. Un secreto vacío no da error acá: recién lo detecta el PBX, al arrancar (paso 8). Si salió `0`, cargá la clave de nuevo con `gcloud secrets versions add TRUNK_CLAVE --data-file=-` en lugar de `create`.

## Paso 4 — Base de datos (Cloud SQL)

**Dónde:** tu máquina. La creación de la instancia tarda unos 10 minutos.

```bash
source ~/invoke-despliegue.env

# --edition=ENTERPRISE es obligatorio: con Postgres 16 el valor por defecto es Enterprise Plus,
# que no acepta el tipo de máquina db-custom-2-8192.
gcloud sql instances create invoke --database-version=POSTGRES_16 --edition=ENTERPRISE \
  --tier=db-custom-2-8192 --region=$REGION \
  --network=projects/$PROYECTO/global/networks/invoke-vpc --no-assign-ip \
  --backup-start-time=07:00 --enable-point-in-time-recovery --ssl-mode=ENCRYPTED_ONLY \
  --root-password="$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)"

gcloud sql databases create invoke --instance=invoke

# Guardar la IP privada de la base
echo "export DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')" >> ~/invoke-despliegue.env
source ~/invoke-despliegue.env

# Cadena de conexión de la aplicación (usuario invoke_api, que se crea en el paso 7)
printf 'postgresql://invoke_api:%s@%s:5432/invoke' \
  "$(gcloud secrets versions access latest --secret=DB_CLAVE_API)" "$DB_IP" \
  | gcloud secrets create DATABASE_URL --data-file=-
```

El backup diario corre a las 07:00 UTC (04:00 en Montevideo), y además queda activa la recuperación a un punto en el tiempo.

`--ssl-mode=ENCRYPTED_ONLY` hace que la base rechace toda conexión sin cifrar. Functions y Cloud Run cifran solos. Asterisk no puede hacerlo desde su propio proceso, así que entra por el Cloud SQL Auth Proxy de su VM (paso 8.4). **No bajes este modo para que el PBX conecte:** por esa conexión viajan las credenciales SIP de todos los puestos.

**Comprobá:**

- `gcloud sql instances describe invoke --format='value(state)'` responde `RUNNABLE`.
- `echo $DB_IP` muestra una IP privada (empieza con `10.`).

## Paso 5 — Bucket de grabaciones y cuentas de servicio

**Dónde:** tu máquina.

### 5.1 Bucket

Se graban todas las llamadas de encuesta. El servicio `ari` baja cada grabación del PBX, la sube a este bucket y recién después la borra del PBX.

```bash
source ~/invoke-despliegue.env
gcloud storage buckets create gs://$PROYECTO-grabaciones --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention
```

**Descargas (C20).** Un bucket aparte para los ZIP que pide la supervisión, con una regla que los borra al día. Aparte, y no una carpeta del de grabaciones: así esa regla no puede alcanzar nunca a una grabación.

```bash
source ~/invoke-despliegue.env
gcloud storage buckets create gs://$PROYECTO-descargas --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention
echo '{"rule": [{"action": {"type": "Delete"}, "condition": {"age": 1}}]}' > /tmp/descargas-ciclo.json
gcloud storage buckets update gs://$PROYECTO-descargas --lifecycle-file=/tmp/descargas-ciclo.json
```

**Retención.** El plazo está pendiente de decisión (P-11 en `docs/decisiones.md`). Cuando se decida, se aplica como regla de ciclo de vida. Por ejemplo, para borrar a los 365 días:

```bash
echo '{"rule": [{"action": {"type": "Delete"}, "condition": {"age": 365}}]}' > /tmp/retencion.json
gcloud storage buckets update gs://$PROYECTO-grabaciones --lifecycle-file=/tmp/retencion.json
```

### 5.2 Cuentas de servicio

| Cuenta | La usa | Puede |
| --- | --- | --- |
| `invoke-pbx` | VM del PBX | Leer `TRUNK_CLAVE`, `ARI_CLAVE` y `DB_CLAVE_ASTERISK`; conectarse a Cloud SQL por el proxy (`roles/cloudsql.client`) |
| `invoke-turn` | VM del TURN | Leer `TURN_SECRETO` |
| `invoke-run` | `ari`, `sala` y `pacer` en Cloud Run, y el trabajo `descargas` | Leer `DATABASE_URL` y `ARI_CLAVE`; subir y leer grabaciones; escribir y borrar en el bucket de descargas |
| Cuenta por defecto de Compute | Functions y Cloud Build | Leer `DATABASE_URL`, `TURN_SECRETO` y `ANTHROPIC_API_KEY`; firmar URL de grabaciones; crear usuarios en Firebase Auth; construir imágenes |

```bash
source ~/invoke-despliegue.env
NUM=$(gcloud projects describe $PROYECTO --format='value(projectNumber)')
echo "export SA_COMPUTE=$NUM-compute@developer.gserviceaccount.com" >> ~/invoke-despliegue.env
source ~/invoke-despliegue.env

gcloud iam service-accounts create invoke-pbx --display-name="PBX de INVOKE 2"
gcloud iam service-accounts create invoke-turn --display-name="TURN de INVOKE 2"
gcloud iam service-accounts create invoke-run --display-name="Servicios de Cloud Run de INVOKE 2"
SA_PBX=invoke-pbx@$PROYECTO.iam.gserviceaccount.com
SA_TURN=invoke-turn@$PROYECTO.iam.gserviceaccount.com
SA_RUN=invoke-run@$PROYECTO.iam.gserviceaccount.com

leer_secreto() { gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$2" \
                   --role=roles/secretmanager.secretAccessor --condition=None >/dev/null && echo "$2 lee $1"; }
for s in TRUNK_CLAVE ARI_CLAVE DB_CLAVE_ASTERISK; do leer_secreto $s $SA_PBX; done
# El Cloud SQL Auth Proxy del PBX (8.4) se autentica con esta cuenta
gcloud projects add-iam-policy-binding $PROYECTO --member=serviceAccount:$SA_PBX \
  --role=roles/cloudsql.client --condition=None >/dev/null && echo "$SA_PBX se conecta a Cloud SQL"
leer_secreto TURN_SECRETO $SA_TURN
for s in DATABASE_URL ARI_CLAVE; do leer_secreto $s $SA_RUN; done
for s in DATABASE_URL TURN_SECRETO ANTHROPIC_API_KEY; do leer_secreto $s $SA_COMPUTE; done

# Grabaciones: ari sube; Functions lee para firmar la URL de escucha de la consola
gcloud storage buckets add-iam-policy-binding gs://$PROYECTO-grabaciones \
  --member=serviceAccount:$SA_RUN --role=roles/storage.objectCreator
# C20: el trabajo descargas lee las grabaciones y deja (o borra) los ZIP en su bucket
gcloud storage buckets add-iam-policy-binding gs://$PROYECTO-grabaciones \
  --member=serviceAccount:$SA_RUN --role=roles/storage.objectViewer
gcloud storage buckets add-iam-policy-binding gs://$PROYECTO-descargas \
  --member=serviceAccount:$SA_RUN --role=roles/storage.objectAdmin
gcloud storage buckets add-iam-policy-binding gs://$PROYECTO-grabaciones \
  --member=serviceAccount:$SA_COMPUTE --role=roles/storage.objectViewer
# Functions firma URL con su propia identidad
gcloud iam service-accounts add-iam-policy-binding $SA_COMPUTE \
  --member=serviceAccount:$SA_COMPUTE --role=roles/iam.serviceAccountTokenCreator
# Functions crea los usuarios en Firebase Auth (Administración → Usuarios); Cloud Build construye imágenes
for r in roles/firebaseauth.admin roles/artifactregistry.writer roles/logging.logWriter roles/storage.objectViewer; do
  gcloud projects add-iam-policy-binding $PROYECTO --member=serviceAccount:$SA_COMPUTE --role=$r --condition=None >/dev/null && echo "$r"
done
```

**Comprobá:** `gcloud iam service-accounts list --format='value(email)'` muestra `invoke-pbx`, `invoke-turn` e `invoke-run`, y cada comando `leer_secreto` imprimió su línea.

## Paso 6 — VM del PBX: crearla y prepararla

### 6.1 Crear la VM

**Dónde:** tu máquina.

```bash
source ~/invoke-despliegue.env
gcloud compute instances create pbx --zone=$ZONA --machine-type=e2-standard-2 \
  --network-interface=subnet=invoke-sub,private-network-ip=$PBX_IP_PRIVADA,address=pbx-ip \
  --tags=pbx --image-family=ubuntu-2604-lts-amd64 --image-project=ubuntu-os-cloud \
  --boot-disk-size=50GB --boot-disk-type=pd-balanced \
  --service-account=invoke-pbx@$PROYECTO.iam.gserviceaccount.com --scopes=cloud-platform
```

Si la familia de imagen no existe con ese nombre, `gcloud compute images list --project=ubuntu-os-cloud --filter="family~2604"` muestra la vigente.

### 6.2 Entrar y preparar el sistema

**Dónde:** tu máquina para entrar; el resto, en la VM `pbx`.

```bash
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
sudo apt-get update && sudo apt-get install -y docker.io git certbot curl
sudo install -d -m 0750 /etc/invoke /etc/invoke/keys /etc/invoke/sonidos
sudo install -d /var/lib/invoke/grabaciones
```

### 6.3 Traer el repositorio

El repositorio es privado: la VM lo clona con una *deploy key* de solo lectura.

```bash
sudo ssh-keygen -t ed25519 -N '' -C invoke-pbx -f /root/.ssh/invoke_despliegue
sudo cat /root/.ssh/invoke_despliegue.pub
```

Copiá la línea que imprime y, en GitHub, agregala en el repositorio: **Settings → Deploy keys → Add deploy key**, con el título `pbx` y **sin** marcar *Allow write access*. Después, en la VM:

```bash
sudo GIT_SSH_COMMAND='ssh -i /root/.ssh/invoke_despliegue -o StrictHostKeyChecking=accept-new' \
  git clone git@github.com:araujomelogno/invoke2.git /opt/invoke
sudo git -C /opt/invoke config core.sshCommand 'ssh -i /root/.ssh/invoke_despliegue'
sudo git -C /opt/invoke checkout VERSION      # VERSION: la misma del paso 0.4
```

**Comprobá (en la VM):**

- `sudo docker run --rm hello-world` imprime `Hello from Docker!`.
- `sudo gcloud secrets versions access latest --secret=ARI_CLAVE >/dev/null && echo "la VM lee sus secretos"`. Si falla, revisá la cuenta de servicio y el alcance `cloud-platform` de 6.1.
- `ls /opt/invoke/infra/asterisk` muestra los archivos del PBX.

## Paso 7 — Esquema y usuarios de la base

**Dónde:** la VM `pbx`. La base solo tiene IP privada, y la VM está dentro de la VPC.

Para leer las claves de administración, iniciá sesión en `gcloud` **con tu usuario** (no con el de la VM). La sesión queda en tu usuario de Linux y no la usa el servicio del PBX, que corre como root:

```bash
gcloud auth login --no-launch-browser      # seguí el enlace y pegá el código
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
echo $DB_IP                                # la misma IP privada del paso 4
cd /opt/invoke
```

### 7.1 Aplicar las migraciones

Se corren dentro de un contenedor de Python 3.12, para no instalar nada en la VM:

```bash
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida lista `aplicada 0001_…` hasta la última migración y termina con `accesos verificados`.

Si el proveedor no usa `PJSIP/+598{numero}@trunk` (0.3), cambiá las plantillas ahora o desde Administración → **Telefonía** después del paso 13, antes de la primera llamada. Cómo hacerlo desde acá está en `docs/DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`, paso B4. La lista de números que nunca se discan trae solo el 911: completala ahí también (B5).

### 7.2 Crear los usuarios con login

Se crean una sola vez, con las claves del paso 3:

```bash
sudo docker run --rm -i --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -v clave_api="'$(gcloud secrets versions access latest --secret=DB_CLAVE_API)'" \
  -v clave_ast="'$(gcloud secrets versions access latest --secret=DB_CLAVE_ASTERISK)'" \
  -v clave_tab="'$(gcloud secrets versions access latest --secret=DB_CLAVE_TABLERO)'" \
  < db/roles_produccion.sql
```

| Usuario | Rol | Lo usa |
| --- | --- | --- |
| `invoke_api` | `invoke_app` | Functions y los tres servicios de Cloud Run |
| `asterisk_rt_login` | `asterisk_rt` | Asterisk: solo lee los endpoints de los puestos |
| `invoke_tablero` | `invoke_lectura` | Tablero de productividad (vista `cdr_compat`) |

La aplicación nunca se conecta como `postgres`: las invariantes dependen de que `invoke_app` no pueda escribir proyecciones ni modificar hechos.

**Comprobá:**

```bash
sudo docker run --rm --network host postgres:16 psql \
  "postgresql://asterisk_rt_login:$(gcloud secrets versions access latest --secret=DB_CLAVE_ASTERISK)@$DB_IP:5432/invoke" \
  -c "SELECT count(*) FROM asterisk.ps_endpoints"
```

Tiene que responder `0` (todavía no hay puestos). Dejá la sesión de `gcloud` abierta: se usa de nuevo en el paso 13.

## Paso 8 — PBX Asterisk

### 8.1 Configuración

**Dónde:** tu máquina. El archivo se arma con los valores ya cargados, para no tipearlos a mano en la VM, y se copia a la VM:

```bash
source ~/invoke-despliegue.env
cat > /tmp/pbx.conf <<EOF
# Valores NO secretos del PBX (los secretos vienen de Secret Manager).
INVOKE_PBX_DOMINIO=$PBX_NOMBRE
PBX_IP_PUBLICA=$PBX_IP_PUBLICA
PBX_IP_PRIVADA=$PBX_IP_PRIVADA
TRUNK_HOST=$TRUNK_HOST
TRUNK_IP=$TRUNK_IP
TRUNK_DOMINIO=$TRUNK_DOMINIO
TRUNK_USUARIO=$TRUNK_USUARIO
# Instancia de Cloud SQL a la que se conecta el proxy del PBX (8.4)
DB_INSTANCIA=$PROYECTO:$REGION:invoke
DB_NOMBRE=invoke
# Avisos de Let's Encrypt (8.3)
CORREO_SISTEMAS=$CORREO_SISTEMAS
EOF
cat /tmp/pbx.conf                                   # revisalo antes de copiarlo
gcloud compute scp /tmp/pbx.conf pbx:/tmp/pbx.conf --zone=$ZONA --tunnel-through-iap
gcloud compute scp invoke-disculpas.wav pbx:/tmp/invoke-disculpas.wav --zone=$ZONA --tunnel-through-iap
```

`invoke-disculpas.wav` tiene que ser WAV PCM de 16 bits, 8 kHz y mono. Si la grabación viene en otro formato: `sox grabacion.wav -r 8000 -c 1 -b 16 invoke-disculpas.wav`.

**Dónde:** la VM `pbx`.

```bash
sudo install -m 0640 /tmp/pbx.conf /etc/invoke/pbx.conf
sudo install -m 0644 /tmp/invoke-disculpas.wav /etc/invoke/sonidos/invoke-disculpas.wav
rm /tmp/pbx.conf /tmp/invoke-disculpas.wav
```

### 8.2 Solo si el proveedor exige registro

Si el trunk autentica por IP, saltá este punto. Si exige registro, en `/opt/invoke/infra/asterisk/pjsip.conf` descomentá el bloque `[trunk-registro]` (las líneas que empiezan con `;` debajo de «Si el proveedor exige registro»). Conviene hacer ese cambio en el repositorio y desplegarlo como una versión, no editarlo solo en la VM.

### 8.3 Certificado TLS

**Dónde:** la VM `pbx`. El DNS de 2.3 ya tiene que resolver.

El nombre y el correo se leen de `/etc/invoke/pbx.conf` (8.1): en la VM no está tu archivo de valores.

```bash
INVOKE_PBX_DOMINIO=$(sudo sed -n 's/^INVOKE_PBX_DOMINIO=//p' /etc/invoke/pbx.conf)
CORREO_SISTEMAS=$(sudo sed -n 's/^CORREO_SISTEMAS=//p' /etc/invoke/pbx.conf)
sudo certbot certonly --standalone -d "$INVOKE_PBX_DOMINIO" --non-interactive --agree-tos \
  -m "$CORREO_SISTEMAS" --deploy-hook /opt/invoke/infra/asterisk/renovar_certificado.sh
```

certbot deja programada la renovación automática. Cuando renueva, el *hook* copia el certificado nuevo y reinicia Asterisk recién cuando no hay canales; en la práctica, al terminar el turno.

**Comprobá:** `sudo ls -l /etc/invoke/keys/` muestra `pbx.crt` y `pbx.key`.

### 8.4 Proxy de Cloud SQL

**Dónde:** la VM `pbx`.

Asterisk no se conecta directo a la base. La base exige TLS (paso 4), y el módulo de Postgres de Asterisk no logra completar el TLS desde su propio proceso (`docs/decisiones.md`, DI-38). Se conecta en claro a `127.0.0.1:5432`, donde escucha el **Cloud SQL Auth Proxy**, que abre la conexión con Cloud SQL por la IP privada, cifrada y autenticada con la cuenta de servicio de la VM (`roles/cloudsql.client`, 5.2). El tramo en claro no sale de la máquina. Solo el PBX usa el proxy: Functions, Cloud Run y las tareas del paso 7 van directo a la IP privada.

El script instala el binario del proxy (con versión y hash fijos en el repositorio) y el servicio `invoke-sqlproxy`, y lo arranca:

```bash
sudo /opt/invoke/infra/asterisk/instalar_sqlproxy.sh
```

**Comprobá:**

- `systemctl is-active invoke-sqlproxy` responde `active`.
- La base responde a través del proxy, con el usuario de Asterisk. Tiene que dar `0`:

```bash
sudo docker run --rm --network host postgres:16 psql \
  "postgresql://asterisk_rt_login:$(sudo gcloud secrets versions access latest --secret=DB_CLAVE_ASTERISK)@127.0.0.1:5432/invoke?sslmode=disable" \
  -c "SELECT count(*) FROM asterisk.ps_endpoints"
```

Si falla, el motivo está en `sudo journalctl -u invoke-sqlproxy -n 30 --no-pager`. Lo más común: falta `roles/cloudsql.client` (5.2) o `DB_INSTANCIA` en `/etc/invoke/pbx.conf` (8.1) no coincide con `gcloud sql instances describe invoke --format='value(connectionName)'`.

### 8.5 Imagen y servicio

**Dónde:** la VM `pbx`. Construir la imagen tarda unos minutos.

```bash
cd /opt/invoke
sudo docker build -t invoke-pbx:actual infra/asterisk
sudo install -m 0644 infra/asterisk/invoke-pbx.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now invoke-pbx
sudo journalctl -u invoke-pbx -n 50 --no-pager
```

Al arrancar, el servicio arma `/run/invoke-pbx.env` con la configuración y los secretos, recrea el contenedor, y el contenedor completa la configuración, instala el certificado y el mensaje de disculpas y arranca Asterisk como usuario `asterisk`. Si falta algo, el log lo dice (`Faltan variables de entorno: …`, `Falta /etc/invoke/keys/pbx.crt`, `No se pudo leer el secreto …`, `Falta el mensaje de disculpas`).

El PBX depende del proxy: si `invoke-sqlproxy` no arranca, el PBX tampoco, y el log dice `Dependency failed for PBX de INVOKE 2`. Reiniciar o detener el proxy reinicia o detiene también el PBX.

### 8.6 Comprobá

**Dónde:** la VM `pbx`.

```bash
A="sudo docker exec invoke-pbx asterisk -rx"
$A "core show version"                     # Asterisk 22.x
$A "pjsip show transports"                 # transport-udp y transport-wss
$A "pjsip show contacts"                   # el contacto del trunk en estado Avail
$A "pjsip show registrations"              # solo con registro (8.2): Registered
$A "realtime show pgsql status"            # Connected to invoke@127.0.0.1, port 5432 (por el proxy)
$A "http show status"                      # 8088 en la IP privada y 8089 con TLS
sudo ss -lntup | grep asterisk             # solo 5060/udp, 10.10.0.10:8088 y *:8089 (más RTP)
```

Desde tu máquina:

```bash
openssl s_client -connect $PBX_NOMBRE:8089 -servername $PBX_NOMBRE </dev/null 2>/dev/null | grep 'Verify return code'
# Tiene que decir 0 (ok).
curl -m 5 http://$PBX_IP_PUBLICA:8088/ari/asterisk/info
# Tiene que FALLAR por tiempo de espera: ARI nunca se publica.
gcloud logging read 'resource.type="cloudsql_database" AND (textPayload:"no encryption" OR textPayload:"could not accept SSL connection")' \
  --freshness=1h --limit=5 --format='value(timestamp,textPayload)'
# No tiene que mostrar nada: ninguna conexión intentó entrar sin cifrar.
```

Si `realtime show pgsql status` dice `Unable to connect`, no busques el motivo en el log de Asterisk: por un defecto de Asterisk, su mensaje de error sale vacío (`Failed to connect database invoke on 127.0.0.1:` y nada más). El motivo está en el log del proxy (`sudo journalctl -u invoke-sqlproxy`) o en el de Cloud SQL.

Si el trunk aparece `Unavailable`, revisá con el proveedor que tenga habilitada `$PBX_IP_PUBLICA` y la regla `invoke-pbx-sip`. El servicio `ari` todavía no existe: `ari show apps` va a estar vacío hasta el paso 11.

**Recomendado antes de seguir:** correr la prueba de laboratorio (apéndice A) contra la misma imagen. No toca la base ni el PBX de producción.

## Paso 9 — TURN

El TURN es el camino de audio para los puestos cuya red no deja llegar directo al PBX. Va en una VM aparte (`docs/decisiones.md`, ADR-005).

### 9.1 Crear la VM

**Dónde:** tu máquina.

```bash
source ~/invoke-despliegue.env
gcloud compute instances create turn --zone=$ZONA --machine-type=e2-small \
  --network-interface=subnet=invoke-sub,address=turn-ip --tags=turn \
  --image-family=ubuntu-2604-lts-amd64 --image-project=ubuntu-os-cloud \
  --service-account=invoke-turn@$PROYECTO.iam.gserviceaccount.com --scopes=cloud-platform
gcloud compute scp infra/coturn/turnserver.conf turn:/tmp/turnserver.conf --zone=$ZONA --tunnel-through-iap
# Los valores que necesita la VM, para no tipearlos allá
printf 'TURN_NOMBRE=%s\nPBX_IP_PUBLICA=%s\nCORREO_SISTEMAS=%s\n' "$TURN_NOMBRE" "$PBX_IP_PUBLICA" "$CORREO_SISTEMAS" > /tmp/turn.env
gcloud compute scp /tmp/turn.env turn:/tmp/turn.env --zone=$ZONA --tunnel-through-iap
gcloud compute ssh turn --zone=$ZONA --tunnel-through-iap
```

### 9.2 Instalar coturn

**Dónde:** la VM `turn`.

```bash
source /tmp/turn.env                       # TURN_NOMBRE, PBX_IP_PUBLICA y CORREO_SISTEMAS de 9.1
sudo apt-get update && sudo apt-get install -y docker.io certbot gettext-base
sudo certbot certonly --standalone -d "$TURN_NOMBRE" --non-interactive --agree-tos -m "$CORREO_SISTEMAS"

# Instala el certificado para coturn y lo reinstala en cada renovación
sudo tee /etc/letsencrypt/renewal-hooks/deploy/coturn.sh >/dev/null <<EOF
#!/usr/bin/env bash
install -d /etc/coturn/certs
install -m 0644 /etc/letsencrypt/live/$TURN_NOMBRE/fullchain.pem /etc/coturn/certs/turn.crt
install -m 0600 /etc/letsencrypt/live/$TURN_NOMBRE/privkey.pem /etc/coturn/certs/turn.key
chown -R 65534:65534 /etc/coturn/certs        # coturn corre como nobody dentro del contenedor
docker restart turn 2>/dev/null || true
EOF
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/coturn.sh
sudo /etc/letsencrypt/renewal-hooks/deploy/coturn.sh

# Configuración: el secreto se lee de Secret Manager y no queda en el historial
export TURN_NOMBRE PBX_IP_PUBLICA
export TURN_SECRETO="$(sudo gcloud secrets versions access latest --secret=TURN_SECRETO)"
envsubst '${TURN_SECRETO} ${PBX_IP_PUBLICA} ${TURN_NOMBRE}' < /tmp/turnserver.conf | sudo tee /etc/coturn/turnserver.conf >/dev/null
unset TURN_SECRETO; rm /tmp/turnserver.conf /tmp/turn.env
sudo chown 65534:65534 /etc/coturn/turnserver.conf && sudo chmod 0600 /etc/coturn/turnserver.conf

sudo docker run -d --name turn --network host --restart always \
  -v /etc/coturn/turnserver.conf:/etc/coturn/turnserver.conf:ro -v /etc/coturn/certs:/etc/coturn/certs:ro \
  coturn/coturn:4.6 -c /etc/coturn/turnserver.conf
```

El relay solo acepta como destino la IP pública del PBX: no es un proxy abierto.

**Comprobá (en la VM `turn`):**

- `sudo docker logs turn 2>&1 | tail -5` no muestra errores.
- `sudo ss -lntup | grep -E '3478|5349'` muestra coturn escuchando.
- `sudo grep -c '\${' /etc/coturn/turnserver.conf` responde `0`: no quedó ninguna variable sin completar.

La prueba real del TURN es el paso 14, con un puesto en una red que no llega directo.

## Paso 10 — Firebase: autenticación y app web

### 10.1 Habilitar el inicio de sesión

**Dónde:** consola de Firebase.

1. Abrí el proyecto en <https://console.firebase.google.com>.
2. **Authentication → Comenzar → Sign-in method → Correo electrónico/contraseña → Habilitar → Guardar.**
3. En **Authentication → Configuración → Dominios autorizados**, tienen que figurar `PROYECTO.web.app` y `PROYECTO.firebaseapp.com` (con tu id de proyecto). Si vas a usar un dominio propio para la web, agregalo acá.

### 10.2 Registrar la app web

**Dónde:** tu máquina.

```bash
source ~/invoke-despliegue.env
firebase apps:create WEB "INVOKE 2" --project $PROYECTO
firebase apps:sdkconfig WEB --project $PROYECTO
```

Guardá los valores `apiKey`, `authDomain`, `projectId` y `appId` que imprime el último comando: van en `web/js/config.js` en el paso 12. No son secretos (identifican el proyecto).

## Paso 11 — Servicios de Cloud Run

**Dónde:** tu máquina, en la raíz del repositorio.

### 11.1 Construir las imágenes

Cloud Build construye las imágenes de los tres servicios y del trabajo de descargas (`infra/cloudrun/cloudbuild.yaml`). La etiqueta es el commit, así cada versión queda identificada y se puede volver atrás.

```bash
source ~/invoke-despliegue.env
gcloud artifacts repositories create invoke --repository-format=docker --location=$REGION
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
```

**Comprobá:** `gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke --include-tags` muestra `ari`, `sala`, `pacer` y `descargas` con la etiqueta `$ETIQUETA`.

### 11.2 Desplegar

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
COMUN=(--region=$REGION --service-account=invoke-run@$PROYECTO.iam.gserviceaccount.com
       --vpc-connector=invoke-vpc --vpc-egress=private-ranges-only)

# ari: el único que le habla a Asterisk. Exactamente una instancia, sin acceso desde internet.
gcloud run deploy ari --image=$IMG/ari:$ETIQUETA "${COMUN[@]}" \
  --min-instances=1 --max-instances=1 --no-cpu-throttling --ingress=internal --no-allow-unauthenticated \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest,ARI_CLAVE=ARI_CLAVE:latest \
  --set-env-vars="ARI_URL=http://$PBX_IP_PRIVADA:8088/ari,INVOKE_TRUNK=$INVOKE_TRUNK,INVOKE_CALLER_ID=$INVOKE_CALLER_ID,GRABACIONES_BUCKET=$PROYECTO-grabaciones"

# pacer: discador de power y predictivo. Exactamente una instancia.
gcloud run deploy pacer --image=$IMG/pacer:$ETIQUETA "${COMUN[@]}" \
  --min-instances=1 --max-instances=1 --no-cpu-throttling --ingress=internal --no-allow-unauthenticated \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest

# sala: WebSocket del puesto y de la consola. Pública, pero exige el token de Firebase.
gcloud run deploy sala --image=$IMG/sala:$ETIQUETA "${COMUN[@]}" \
  --min-instances=1 --max-instances=3 --timeout=3600 --session-affinity --allow-unauthenticated \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest --set-env-vars=FIREBASE_PROJECT=$PROYECTO

# descargas (C20): un trabajo, no un servicio. Lo lanza la API al pedir y termina al vaciar la cola.
gcloud run jobs create descargas --image=$IMG/descargas:$ETIQUETA --region=$REGION \
  --service-account=invoke-run@$PROYECTO.iam.gserviceaccount.com --vpc-connector=invoke-vpc --vpc-egress=private-ranges-only \
  --tasks=1 --max-retries=0 --task-timeout=3h --cpu=1 --memory=1Gi \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest --set-env-vars=DESCARGAS_BUCKET=$PROYECTO-descargas
gcloud run jobs add-iam-policy-binding descargas --region=$REGION \
  --member=serviceAccount:$SA_COMPUTE --role=roles/run.invoker

echo "export SALA_URL=$(gcloud run services describe sala --region=$REGION --format='value(status.url)')" >> ~/invoke-despliegue.env
source ~/invoke-despliegue.env
echo "$SALA_URL"
```

`ari` pide a Asterisk, al originar, los códecs del tronco en orden: `alaw,ulaw`, para que el INVITE ofrezca alaw primero (C63, DI-171). Si un proveedor pide otro orden, se cambia con `INVOKE_TRUNK_FORMATOS` en `ari` (`gcloud run services update ari --region=$REGION --update-env-vars=INVOKE_TRUNK_FORMATOS=ulaw,alaw`), sin reconstruir la imagen. Los códecs tienen que estar en el `allow` del tronco (`infra/asterisk/pjsip.conf`).

La sala es pública porque el navegador se conecta directo, pero el primer mensaje de cada WebSocket trae el token de Firebase, que se verifica antes de suscribir: sin token válido cierra la conexión con el código 4401.

**Comprobá:**

- `curl -s $SALA_URL/salud` responde.
- `gcloud run services logs read ari --region=$REGION --limit=30` muestra `conectado a ARI`.
- En la VM `pbx`: `sudo docker exec invoke-pbx asterisk -rx "ari show apps"` muestra `invoke`.
- Los logs de `pacer` no muestran errores de conexión a la base.
- `gcloud run jobs execute descargas --region=$REGION --wait` termina bien, y sus logs dicen `cola vacía: 0 pedidos armados`. Eso prueba que el trabajo arranca y llega a la base, no que arma un ZIP: la prueba de verdad es pedir una descarga de grabaciones y abrir el archivo, en cuanto haya llamadas grabadas (el manual, «Descargar grabaciones»; DI-147).

## Paso 12 — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio.

### 12.1 Configuración de la web

`web/js/config.js` es propio de cada entorno y no está en el repositorio (`.gitignore`): se arma copiando el de ejemplo.

```bash
cp web/js/config.ejemplo.js web/js/config.js
```

Editá la copia con los valores de 10.2 y la URL de la sala, cambiando `https://` por `wss://` y agregando `/sala` al final:

```js
window.INVOKE_CONFIG = window.INVOKE_CONFIG || {
  firebase: {
    apiKey: 'API_KEY',                     // apiKey de 10.2
    authDomain: 'PROYECTO.firebaseapp.com',
    projectId: 'PROYECTO',
    appId: 'APP_ID',                       // appId de 10.2
  },
  salaWs: 'wss://sala-xxxxxxxx-rj.a.run.app/sala',
  zonaHoraria: 'America/Montevideo',
};
```

`git status` no lo muestra como modificado, y un clon nuevo no trae los valores de ningún entorno. Guardá una copia fuera del repositorio: es lo que vas a usar en cada actualización. El paso 12.3 se niega a desplegar si el archivo falta, si conserva algún valor de ejemplo o si su `projectId` no es `$PROYECTO`.

### 12.2 Variables de la API

```bash
source ~/invoke-despliegue.env
cat > functions/.env.$PROYECTO <<EOF
INVOKE_DB_POOL=10
INVOKE_DB_ESPERA_S=8
SIP_WSS=wss://$PBX_NOMBRE:8089/ws
SIP_DOMINIO=$PBX_NOMBRE
TURN_URLS=turn:$TURN_NOMBRE:3478?transport=udp,turns:$TURN_NOMBRE:5349?transport=tcp
STUN_URLS=stun:$TURN_NOMBRE:3478
DESCARGAS_JOB=projects/$PROYECTO/locations/$REGION/jobs/descargas
EOF
```

`INVOKE_DB_POOL` coincide con la concurrencia de `functions/main.py`. `DESCARGAS_JOB` es el trabajo que la API lanza cuando la supervisión pide una descarga de grabaciones (C20). **`INVOKE_AUTH_DEV` no se define nunca en un despliegue**: deja entrar sin contraseña. Los secretos (`DATABASE_URL`, `TURN_SECRETO`, `ANTHROPIC_API_KEY`) no van en este archivo: la función los toma de Secret Manager. Armar desde Word (C47) queda apagado: se prende sumando `INVOKE_CLAUDE_MODELO` a este archivo, como dice la parte F de `docs/DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md`. `INVOKE_PANEL_MONITOREO_URL` (el enlace del panel de Cloud Monitoring) e `INVOKE_DISCO_DB_GB` (el disco de Cloud SQL, para la pantalla de Observabilidad) se suman con la parte D de `docs/DESPLIEGUE - C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md`.

### 12.3 Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

Es un script, y no un bloque para pegar, porque un bloque pegado en la terminal no se corta cuando falla una línea: sigue con la siguiente. Así fue como, en el primer despliegue, faltó `python3.12`, `$PROYECTO` quedó vacío y `firebase deploy` eligió solo otro proyecto de la organización.

Antes de tocar nada, el script verifica y corta con un mensaje si:

- `PROYECTO` está vacío (falta el `source`);
- `gcloud config get-value project` no es `$PROYECTO`;
- falta `python3.12` (`python3` no sirve, 0.2) o la Firebase CLI;
- falta `functions/.env.$PROYECTO` (12.2), o define `INVOKE_AUTH_DEV`;
- falta `web/js/config.js`, conserva valores de ejemplo, su `projectId` no es `$PROYECTO` o `salaWs` no es `wss://` (12.1).

Después imprime el destino en una línea propia, `Desplegando a: <proyecto>`, y pregunta si es ese. Recién ahí escribe el `.firebaserc`, arma el entorno virtual de Python que Firebase exige (`functions/venv`), y despliega la API y la web, siempre con `--project "$PROYECTO"`: nunca depende del proyecto activo guardado en la máquina. El `predeploy` de `firebase.json` copia `invoke/` y `schemas/` dentro de `functions/` antes de subir.

`bash scripts/desplegar_web.sh functions` despliega solo la API, y `bash scripts/desplegar_web.sh hosting` solo la web. Si alguna vez corrés `firebase` a mano, pasale siempre `--project "$PROYECTO"`.

**Comprobá:**

- `curl -s https://$PROYECTO.web.app/api/salud` responde `{"ok": true}`.
- `https://$PROYECTO.web.app` abre la pantalla de inicio de sesión.

## Paso 13 — Primer administrador

1. **Consola de Firebase → Authentication → Usuarios → Agregar usuario**: el correo de quien coordina y una contraseña. Copiá el **UID** que aparece en la lista.
2. **En la VM `pbx`**, con la sesión de `gcloud` del paso 7, dalo de alta en la base:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c \
  "INSERT INTO invoke.usuario (uid, email, nombre, roles)
   VALUES ('UID_DEL_USUARIO', 'CORREO_DEL_USUARIO', 'Coordinación', ARRAY['administrador','investigador','supervisor'])"
gcloud auth revoke --all        # cerrá tu sesión en la VM: ya no hace falta
```

Desde ahí, el resto de los usuarios se crean desde la web, en **Administración → Usuarios**. La API los da de alta también en Firebase Auth con una clave inicial de al menos 12 caracteres.

**Comprobá:** al entrar a `https://$PROYECTO.web.app` con ese usuario, aparece el menú de administración.

## Paso 14 — Verificación de punta a punta

Con un encuestador de prueba (creado en **Administración → Usuarios**) y un teléfono propio a mano:

1. Como administrador, creá un estudio marcado como **prueba o capacitación**, importá el cuestionario de ejemplo (`schemas/ejemplos/satisfaccion_clientes.json`, con **Importar JSON** del editor), publicalo y cargá una guía con tu número.
2. Como encuestador, hacé la prueba de audio: la barra superior tiene que pasar a **Audio OK**.
3. Pedí el caso, llamá, atendé y comprobá que hay audio en las dos direcciones.
4. Desde la consola de supervisión, conectá el audio de escucha y escuchá la llamada. La calidad de red del puesto aparece en su tarjeta.
5. Clasificá el intento y abrí **Reportes**: tiene que figurar. Un estudio de prueba no da ficha técnica.
6. `gcloud run services logs read ari --region=$REGION --limit=50` no muestra comandos en error.
7. A los pocos minutos, la grabación está en el bucket: `gcloud storage ls gs://$PROYECTO-grabaciones/** | tail -1`.
8. Repetí el punto 3 desde una red distinta (por ejemplo, una red doméstica o la de un celular compartido). Si fue por relay, la tarjeta del puesto dice «TURN».
9. Abandono: en un estudio en power sin encuestadores libres, la persona oye el mensaje de disculpas completo antes del corte.
10. Códec: con el encuestador sin Opus, la tarjeta dice PCMA, y en el PBX `core show channel` de las dos patas (la del tronco y la del puesto) dice `alaw` y `Transcode: No`. Repetí con un usuario con Opus habilitado y verificá que ahí la pata del puesto está en `opus` y transcodifica. Cómo mirarlo, y cómo ver que el INVITE al proveedor ofrece `8 0 101`: partes E1 y E2 de `docs/DESPLIEGUE - C63 orden de códecs alaw.md`.

Si los diez puntos dan bien, el despliegue está completo.

## Actualizar una versión

En este orden, **fuera del horario de campo**:

1. **Base.** En la VM `pbx`: `sudo git -C /opt/invoke fetch && sudo git -C /opt/invoke checkout VERSION`, y las migraciones como en 7.1 (con `gcloud auth login` como al principio del paso 7, y `gcloud auth revoke --all` al terminar). Son aditivas: el código anterior sigue funcionando con el esquema nuevo.
2. **Functions.** En tu máquina, con el repositorio en la misma versión: `source ~/invoke-despliegue.env` y `bash scripts/desplegar_web.sh functions`.
3. **Cloud Run.** 11.1 y 11.2 con la etiqueta nueva, en el orden `sala`, `pacer` y por último `ari`; el trabajo `descargas` se actualiza con `gcloud run jobs update descargas --region=$REGION --image=$IMG/descargas:$ETIQUETA` (un pedido que se esté armando termina con la imagen vieja). Al reiniciar, `ari` recupera los puestos desde la base y los navegadores reconectan solos, cada uno a su puente `puesto-<id>`, que Asterisk conserva. Para volver atrás: `gcloud run services update-traffic SERVICIO --region=$REGION --to-revisions=REVISION_ANTERIOR=100` (`gcloud run revisions list --service=SERVICIO --region=$REGION` las lista).
4. **Hosting.** `bash scripts/desplegar_web.sh hosting`, con el `web/js/config.js` del entorno en su lugar (12.1).
5. **PBX**, solo si cambió `infra/asterisk`: prueba de laboratorio (apéndice A), y después en la VM `pbx`:
   - si cambió `instalar_sqlproxy.sh` o `invoke-sqlproxy.service`: `sudo /opt/invoke/infra/asterisk/instalar_sqlproxy.sh`;
   - si cambió `invoke-pbx.service`: `sudo install -m 0644 /opt/invoke/infra/asterisk/invoke-pbx.service /etc/systemd/system/ && sudo systemctl daemon-reload`;
   - siempre: `cd /opt/invoke && sudo docker build -t invoke-pbx:actual infra/asterisk && sudo systemctl restart invoke-sqlproxy invoke-pbx`.

   Reiniciar corta las llamadas en curso y las patas de los puestos (los navegadores reconectan solos).

### Qué guías están aplicadas

Cada guía de `docs/` deja marcas que se pueden consultar. `scripts/verificar_despliegues.py` las mira todas y dice cuáles están aplicadas en el entorno y qué falta. No cambia nada: solo lee. Se corre en tu máquina, desde la raíz del repositorio con `main` al día, con la sesión de `gcloud` iniciada:

```bash
source ~/invoke-despliegue.env
git checkout main && git pull
python3 scripts/verificar_despliegues.py
```

Qué mira, por cada guía:

| Dónde | Cómo sabe que está aplicada |
| --- | --- |
| Base | Las migraciones de la guía están en `invoke_meta.migracion`. La consulta corre en la VM `pbx` por IAP (la base solo se alcanza desde la VPC). La clave de `postgres` sale de Secret Manager y viaja por la entrada estándar: no queda en ningún comando ni archivo |
| Cloud Run | La etiqueta de la imagen de cada servicio y del trabajo `descargas` es el commit con que se construyó, y ese commit contiene el cambio de la guía |
| Functions | Una ruta propia de la guía responde 401 sin sesión (existe), no 404 |
| Hosting | Un archivo de `web/js` publicado tiene una marca de esa versión |
| Una sola vez | El bucket, el trabajo, el secreto o la variable de `functions/.env.$PROYECTO` que la guía crea |

Las guías que cambian sobre todo la VM del PBX (`aplicar-correcciones-*`) y la del tronco de Antel dicen «a mano» y a qué **Comprobá** ir.

**Comprobá:** termina con «Todas las guías que se pueden comprobar desde acá están aplicadas» y sale con 0. Cada guía tiene una línea:

- **✔ aplicada.**
- **✘ FALTA**, con el detalle debajo. Seguí esa guía. Si hay más de una, en el orden de la lista, que es el de aplicación.
- **? no se pudo comprobar**: `gcloud` sin sesión o sin permiso, o una etiqueta que todavía no está en tu clon (corré `git fetch`). Arreglá eso y repetí. Sale con 2.
- **· a mano.**

Sin acceso a la VM, `--sin-base` saltea las migraciones y comprueba lo demás. Una guía nueva se suma a `GUIAS` en el script: `tests/test_verificar_despliegues.py` falla si falta, o si una marca deja de existir en el código.

### Una sola vez: PBX desplegado antes del proxy de Cloud SQL

Los despliegues hechos con la versión de noviembre de 2026 conectan Asterisk directo a la base, con la instancia en `ALLOW_UNENCRYPTED_AND_ENCRYPTED` y `cargar_entorno.sh` parchado a mano en la VM. El paso a la versión con el proxy, con preparación sin cortar llamadas, comprobaciones y vuelta atrás, está en `docs/aplicar-correcciones-primer-despliegue.md`.

### Una sola vez: segunda tanda de correcciones

Los despliegues anteriores a la segunda tanda (C5 a C10) tienen `web/js/config.js` versionado, el dialplan que rechaza a los puestos de un dígito y un `INVOKE_TRUNK` sin el `+598`. El paso a la versión nueva, en orden y con la reconciliación del `extensions.conf` corregido a mano en la VM, está en `docs/aplicar-correcciones-segunda-tanda.md`.

### Una sola vez: tablero de operativos

El tablero (Fase 2) suma dos migraciones, rutas nuevas en Functions y una página en Hosting; no toca el PBX ni Cloud Run. El paso desde un entorno ya desplegado, con el armado del rollup y su comparación contra el log, está en `docs/DESPLIEGUE - tablero de operativos.md`.

### Una sola vez: C11, clasificar sin llamada; C12, propiedades de guía; C13, referencias del cuestionario; C14, el armador y las cuotas; C16, la sesión del encuestador, y C15, los filtros

C11 suma la migración `0017` (el salteo por «teléfono no discable» y la lista de la coordinación), la respuesta 400 a una clasificación sin llamada y los cambios del puesto y de la consola de supervisión. C12 suma la `0018` (el catálogo de propiedades de guía, su historial con autor y la regla del teléfono en palabras), la sección **Propiedades de guía** y la carga de guía con mapeo y revisión. C13 no trae migración: `{guia.clave}` reemplaza a `{ficha.x}` en el cuestionario, el servidor valida cada referencia al guardar y al publicar, y el editor las pega desde el catálogo. C14 suma la `0019`: las condiciones se arman sin escribir y una cuota pasa a ser una condición, evaluada en la base, que se controla antes de discar o durante la entrevista según lo que mire; las cuotas existentes se convierten solas, con un control de logradas antes y después. C16 suma la `0020` (el latido de cada puesto y qué sesiones cerrar) y cambia los tres servicios de Cloud Run: la `sala` guarda el latido, el `pacer` cierra las sesiones sin latido o inactivas y no cuenta a los puestos que se fueron, y la consola puede cerrar la sesión de un puesto; el `pacer` va después de que los puestos recarguen el Hosting nuevo. C15 no trae migración: cada listado que crece con el uso suma una caja de búsqueda sin tildes, desplegables, la cuenta «12 de 48» y «Limpiar filtro» (`web/js/filtro.js`), y la revisión de AMD trae el identificador del caso. Ninguno toca el PBX. El paso desde un entorno ya desplegado, con la medición de cuántos casos afectó el defecto de C11, está en `docs/DESPLIEGUE - C11 clasificar sin llamada pierde el intento.md`.

### Una sola vez: C17, números cortos; C19, desactivar usuarios y estudios; C18, reservas de casos y asignación del supervisor, y C20, descarga de grabaciones

C17 suma la migración `0021`: qué se disca lo dice una tabla de tipos de número (fijo, celular, 0800, 0900, corto) con su plantilla de discado, que reemplaza a `INVOKE_TRUNK`, y una lista de números que nunca se discan que la base hace cumplir; cambia `ari` (disca la cadena de la plantilla y hace la prueba de discado) y aparece Administración → **Telefonía**. C19 suma la `0022`: liberar una reserva es un hecho (`reserva_liberada`), y la base libera las de un usuario al desactivarlo, las de un encuestador al sacarlo de un estudio y las de un estudio al cerrarlo; a un usuario desactivado no se lo puede asignar a un estudio, desactivar le cierra la sesión al puesto y pausar o cerrar un estudio saca de él a los encuestadores. C18 suma la `0023` y la `0024`: «Que la retome yo» reserva el caso para quien lo agendó (el hecho `caso_reservado`), exclusivo hasta el cierre del día de operación, el asignador da las reservas propias antes que cualquier agenda general y las agendas personales que ya existían pasan a ser reservas; el supervisor reserva, reasigna y libera casos desde la vista **Agendas y asignación**, y el `pacer` vence las reservas cada 30 s. C20 suma la `0025` (qué llamadas entran en un pedido de descarga y la cola de pedidos, que la aplicación solo lee), un bucket (`$PROYECTO-descargas`, que borra al día), el permiso de `invoke-run` para leer las grabaciones, un Cloud Run **Job** (`descargas`, con ffmpeg) que arma los ZIP fuera de la sala, la variable `DESCARGAS_JOB` de Functions y la vista **Descargar grabaciones** de la consola. Ninguno toca el PBX ni la `sala`. Va fuera del horario de campo: `ari` se reinicia y la `0023` cambia `asignar_caso`. El paso desde un entorno ya desplegado, con la copia de `INVOKE_TRUNK` a las plantillas, el control de que ninguna agenda personal se pierde y la prueba contra el tronco, está en `docs/DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`.

### Una sola vez: C21, cuota llena en reservas y agendas; C22, guía desactivada, y C23, agendas hard y soft

C21, C22 y C23 suman la migración `0026`. C21: una cuota de pool llena deja de entregar sus casos también cuando están reservados o agendados (hasta ahora solo salían del pool); la reserva se conserva y vuelve si la cuota se desocupa, la base no deja asignarlos y la sala los marca. C22: activar y desactivar una guía son hechos con quién, la administración avisa antes cuántos casos agendados y reservados deja sin entregar y puede liberar sus reservas. C23: toda agenda dice si es un compromiso de hora (hard) o una preferencia (soft), la base exige la clase, el asignador da primero las hard y las agendas y reservas que ya existían se convierten (agendas soft, reservas del supervisor hard). Cambian Functions y Hosting; no tocan el PBX ni Cloud Run. Va fuera del horario de sala: entre la migración y que cada puesto recargue, agendar falla. El paso desde un entorno ya desplegado, con la cuenta de lo que el filtro nuevo va a frenar y el control de que las logradas de las cuotas no cambian, está en `docs/DESPLIEGUE - C21 a C23 cuota llena, guía desactivada y agendas hard y soft.md`.

### Una sola vez: C24 a C33, la pantalla del encuestador, la descarga del detalle de llamadas y el documento del asignador

C24 a C32 suman la migración `0027`. Cambian Functions, Hosting y la imagen del trabajo `descargas`. No tocan el PBX ni los servicios `ari`, `pacer` y `sala`. Qué trae cada uno:

- **C24.** El puesto se repinta cuando no quedan casos, y un error que nadie atrapó muestra un aviso con **Recargar**.
- **C25.** El escalón «preview con disparo automático»: la llamada sale sola al llegar el caso.
- **C26.** Cada estudio decide si el encuestador puede devolver casos a la cola, y el caso sin ningún número discable sale solo.
- **C27 a C29.** La fila de acciones reemplaza a **Clasificar**: Calificar llamada, Calificar encuesta, Agendar, Interrumpir con motivo frecuente y Terminar. El cuestionario solo abre con **Acepta**.
- **C30.** La muestra en la ficha.
- **C31.** Las notas del caso.
- **C32.** **Detalle de llamadas** en la consola, también para el investigador, en el formato del sistema o en el del CDR anterior. Los pedidos grandes los arma el trabajo `descargas`.

La migración no cambia nada hasta que alguien toque los parámetros nuevos, y cada parte anda con las demás en la versión anterior. Igual va fuera del horario de sala, porque la pantalla del puesto cambia mucho. El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C24 a C33 pantalla del encuestador, descarga del CDR y documentación del asignador.md`.

C33 no se despliega. Es el documento que explica cómo el sistema elige el próximo caso y qué hace cada modo de discado: `docs/Selección de casos y modos de discado — INVOKE 2.md`. `tests/test_doc_seleccion.py` falla si nombra una función que ya no está en las migraciones.

### Una sola vez: el predictivo trabado al subir N

Hasta DI-135, el `pacer` comparaba el cambio de N en coma flotante y descartaba la mayoría de las subidas de 0,05. Por ejemplo, después de un episodio de abandono alto, el predictivo no pasaba de 1,10. La corrección cambia solo la imagen del `pacer`: no hay migración ni cambian Functions ni Hosting, y se puede hacer en horario de sala. El paso desde un entorno ya desplegado, con la consulta para ver los estudios afectados y cómo comprobar que N vuelve a subir, está en `docs/DESPLIEGUE - pacer predictivo trabado al subir N.md`.

### Una sola vez: C34 a C53, el editor de cuestionarios y la descarga de grabaciones

El editor deja de perder lo que no muestra y suma mover, duplicar, deshacer, renombrar, la librería, comparar, comentar, simular y el documento en Word y PDF. Los motores suman vueltas, opciones heredadas, aleatorización, ranking, suma, tablas, precarga, buscador, cascada, avisos y formato, y al completar descartan lo que quedó fuera del recorrido. La descarga de grabaciones deja de fallar al cerrar el ZIP (C53). Trae la migración `0028`, un secreto nuevo (`ANTHROPIC_API_KEY`, con relleno) y una función nueva, `armar_desde_word`. Armar un borrador desde un Word (C47) queda apagado hasta que Equipos lo decida.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md`. Incluye la revisión de los cuestionarios antes de migrar, una descarga de grabaciones de prueba y cómo prender C47.

### Una sola vez: C54 a C59, mis números, CDR general, asignación, observabilidad y pruebas del cuestionario

El encuestador ve sus números en el puesto (C54); administración baja el detalle de llamadas de todo el sistema (C55); marcar y desmarcar todos los encuestadores de un estudio, con aviso antes de quitar, y quitar saca del estudio (C56); el editor simula y previsualiza con propiedades de guía (C58) y comparte el borrador con un link de prueba que se recorre sin usuario (C59). C57 suma el latido de `ari`, `pacer`, `sala` y `descargas`, la ruta pública `/api/salud/sistema`, Administración → **Observabilidad**, la calidad del tronco, y en Cloud Monitoring las alertas por correo y el panel de infraestructura (`infra/monitoreo/`). Trae la migración `0029`, las cuatro imágenes de Cloud Run, Functions y Hosting, y dos variables de Functions (`INVOKE_PANEL_MONITOREO_URL` e `INVOKE_DISCO_DB_GB`). Va fuera del horario de sala: `ari` y `sala` se reinician y la `0029` cambia `asignar_caso`.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md`. Sus partes D, F y G (crear el monitoreo y probar cada alerta) también van en un despliegue de cero, después de 12.3: el monitoreo no se crea en esta guía.

### Una sola vez: C60 a C62, reclasificar, duplicados y el atajo de la sala

Supervisión corrige la disposición de encuesta de un intento, con motivo y nombre, y los reportes la leen solos; un estudio cerrado que cambia de números queda marcado hasta que investigación lo da por revisado (C60). Un estudio puede impedir teléfonos repetidos entre sus casos, apagado por defecto (C61). Tocar la tarjeta de un encuestador en la sala muestra sus números de hoy con el promedio de la sala (C62). Trae las migraciones `0030` y `0031`, Functions y Hosting. No toca Cloud Run, el PBX ni las variables, y se puede hacer en horario de sala.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C60 a C62 reclasificar, duplicados y el atajo de la sala.md`. Incluye la comparación de los conteos de todos los estudios antes y después de migrar, y la prueba de que corregir un intento cambia la ficha técnica.

### Una sola vez: C63, orden de códecs alaw

El INVITE al proveedor ofrece alaw primero (`8 0 101`) y no ulaw (`0 8 101`), así que un puesto sin Opus queda en alaw de punta a punta y Asterisk solo puentea (ADR-004). Lo fija `ari`, que pide `formats=alaw,ulaw` al originar; el tronco suma `codec_prefs_outgoing_offer=prefer: configured`, y los puestos, con la migración `0032`, contestan en el orden de su `allow`. Trae la `0032`, la imagen de `ari` y la del PBX. Va en una ventana sin operativo: `ari` y Asterisk se reinician.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C63 orden de códecs alaw.md`. Incluye la prueba en el cable: el SDP del INVITE con una prueba de discado y el formato de cada pata de una llamada real.

### Una sola vez: C64 a C69, discado por estudio, franjas por día y vocabulario del editor

Cada estudio declara qué tipos de número disca: los nacionales por defecto, y un internacional (Argentina, por ahora) solo si un administrador lo habilita, con advertencia de costo y rastro (C64). «Que la retome yo» arranca desmarcada al agendar (C65). El puesto tiene **Cambiar de estudio**, sin repetir la prueba de audio (C66). Las franjas se arman por tipo de día, lunes a viernes, sábado y domingo, y quedan fijas con la primera llamada del estudio (C67). El editor ofrece las disposiciones por nombre en «terminar con la disposición» (C68) y dice siempre «aleatorizar» (C69). Trae las migraciones `0033` y `0034`, Functions y Hosting. No toca Cloud Run, el PBX ni las variables, y se puede hacer en horario de sala.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md`. Incluye la comparación de los conteos y de la franja de cada llamada antes y después de migrar, y el aviso de `cached plan must not change result type` en el `pacer`, que se cura solo.

### Una sola vez: C70 a C80, editor de cuestionarios, lista negra y diccionario

El editor busca el estudio en el servidor y muestra los recientes (C70), lleva la estructura a la barra lateral (C71), avisa quién más tiene abierto el cuestionario (C72), guarda listas de opciones en la librería (C73), deja marcar preguntas que el simulador no responde (C74), salta las pantallas que quedan sin preguntas visibles y sin texto (C75), trae un cuestionario entero (C76), muestra los links de prueba del cuestionario con «Generar otro link» (C78) y tiene un solo **Guardar**, con el borrador en el navegador (C79). El encuestador reporta números a la lista negra y la supervisión los valida, descarta o da de baja (C77). El administrador publica versiones nuevas del diccionario de disposiciones, y la migración publica la versión 2, sin los estados extendidos 13 a 17 (C80). Trae las migraciones `0035` a `0037`, la imagen de `sala`, Functions y Hosting. No corta llamadas; `ari`, `pacer`, el PBX y las variables no cambian.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C70 a C80 editor de cuestionarios, lista negra y diccionario.md`. Incluye la comparación de los conteos, las versiones del diccionario y la lista negra antes y después de migrar, y la lista de pantallas que C75 deja de mostrar, para revisarla con investigación antes de desplegar.

### Una sola vez: C81 a C89, lo que quedó pendiente del editor y el simulador

El Word y el PDF del cuestionario salen con la plantilla de Equipos (logo, tipografía, color y pie «Equipos Consultores»), que se cambia en **Administración → Plantilla del documento** sin desplegar (C81), y **Con cambios…** les suma un anexo con lo que cambió desde otra versión (C82). **Simular** estima la duración (mediana y percentil 90, con la real al lado) y avisa de la fatiga (C83), y su cuadro de la guía se guarda con el borrador (C88). El orden de bloques, pantallas, opciones y filas se puede **Aleatorizar** o **Rotar**, y la exportación trae el orden mostrado (C84) y si se corrigió cada precarga (C85). Una columna numérica de una tabla puede tener un total (C86). Quien prueba por el link comenta una pregunta y el comentario llega al editor (C89). El ZIP de grabaciones se prueba contra un emulador de Cloud Storage (C87, solo la batería) y el puesto deja de aceptar `transferir`. Trae las migraciones `0038` a `0041`, Functions y Hosting, en ese orden. **Ninguna imagen de Cloud Run cambia** y no corta llamadas: el índice de la `0041` hace esperar los eventos unos 0,2 s por millón mientras se arma.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C81 a C89 lo que quedó pendiente del editor y el simulador.md`. Incluye cuándo armar el índice según el tamaño de `invoke.evento`, la comparación de conteos, cuestionarios y comentarios antes y después de migrar, la carga del logo de Equipos (`infra/plantilla/logo-equipos.png`) una sola vez y por qué no se publica un cuestionario con **Rotar** hasta que la sala recargó el puesto. En un despliegue de cero, esa carga del logo es lo único que hay que hacer aparte.

### Una sola vez: C90 a C99, tope de llamadas, editor, exportación, suplentes e inactividad

Ninguna llamada nueva sale, ni del discador ni a mano, mientras haya en curso tantas como el tope global, que se cambia en **Administración → Telefonía → Llamadas simultáneas** sin desplegar; el encuestador rechazado conserva el caso, y **Observabilidad** muestra en curso contra el tope, las ignoradas por antigüedad y los rechazos (C90). El editor suma **+ Enunciado** (C91), **Avance automático** en una pantalla de una sola simple (C95) y **Oculta** (C98), y **Guardar** se apaga sin cambios (C97). La exportación puede sacar las abiertas en mayúscula sin tildes (C92), trae la duración neta del caso (C94) y, con una casilla, el archivo de intervenciones (C96). Los suplentes salen de una guía marcada como reserva, uno a uno, por cuota o libres, con lo que levanta suplente decidido por estudio (C93). Pasada la tolerancia del estudio con un caso abierto y sin tocar nada, el puesto avisa y queda en pausa sin perder el caso, y la supervisión lo ve en la sala, los tableros y el informe **Inactividad** (C99). Trae las migraciones `0042` a `0045`, Functions, las imágenes de `pacer` y `sala`, una revisión nueva de `ari` y Hosting, en ese orden. **Va fuera de horario de campo**: reiniciar `ari` corta las llamadas en curso.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C90 a C99 tope de llamadas, editor, exportación, suplentes e inactividad.md`, una sola guía para los dos pedidos. Incluye la copia de la base, la comparación de conteos y cuestionarios antes y después de migrar, el reinicio por los planes cacheados, por qué no se publica un cuestionario con enunciados, ocultas o avance automático hasta que recarguen todos, y que el relevo de suplentes nuevo rige apenas se migra. En un despliegue de cero también hay dos cosas que se hacen aparte, una sola vez: bajar el tope de 200 a 30 (parte F) y validar el CHECK de `invoke.evento` con `psql` (parte G).

### Una sola vez: pasar el tronco de Twilio al de Antel

La salida telefónica pasa del tronco de Twilio al de Antel, sobre el SBC de Isbel. No trae migraciones, imágenes ni cambios en `pjsip.conf`: cambian los valores del tronco en la VM `pbx`, el identificador de llamante de `ari`, las plantillas de discado y el firewall. **Corta llamadas**: reinicia el PBX y `ari`.

El corte, con las pruebas previas al lado del tronco de Twilio, qué mirar el primer día y cómo volver atrás, está en `docs/DESPLIEGUE - pasar el tronco de Twilio al de Antel.md`. Hasta que se haga, lo que esta guía dice del tronco (0.3, pasos 2, 7.1 y 8) vale para Twilio.

### Una sola vez: C101, respuestas fuera del recorrido

Si el encuestador vuelve atrás y cambia una respuesta que hace saltear pantallas, lo contestado en esas pantallas deja de contar para el flujo, las validaciones, las fórmulas y las cuotas en vivo, en el puesto, en la vista previa del editor, en el link de prueba y en el servidor (R101.1 y R101.3), y vuelve si se elige otra vez la opción anterior (R101.2). Una línea gris avisa cuántas respuestas quedaron afuera, sin frenar (P1). Todo final descarta lo que quedó fuera del recorrido, no solo la Completa: una Interrumpida o Agendada descarta solo lo salteado antes del punto donde quedó y conserva lo posterior para retomar, y la promoción de una parcial también limpia (R101.4). **Administración → Exportar** suma la tarjeta **Respuestas fuera del recorrido**: el informe de los casos ya tomados, en pantalla y en Excel, y **Limpiar** los no completos, solo para la administración (R101.5). Trae la migración `0046`, la imagen nueva del trabajo `descargas`, Functions y Hosting, en ese orden. **No corta llamadas**, pero va fuera de horario de campo: un puesto con la web vieja y el servidor nuevo puede no coincidir al terminar una completa.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C101 respuestas fuera del recorrido.md`. Incluye la copia de la base, el informe de los estudios en curso con el código nuevo antes de desplegar, la comparación de conteos y cuestionarios antes y después de migrar, por qué el trabajo `descargas` va antes que Functions y Hosting enseguida de Functions, la prueba de cada requisito en un estudio de prueba y cómo revertir una limpieza con los hechos que dejó. En un despliegue de cero hay una sola cosa que se hace aparte: validar el CHECK de `invoke.evento` con `psql` (parte F).

### Una sola vez: C102 y C103, auditoría de caso y de estudio

La consola de supervisión suma la sección **Auditoría**, solo para supervisión y administración. **Auditoría de caso** (C102): se elige el estudio, se escribe un teléfono como sea y se ve la historia completa de cada caso que lo tiene, por la muestra o por las llamadas, cada evento en palabras, con fecha y hora con segundos, encuestador y autor; las llamadas al número buscado salen resaltadas, con las casillas **Incluir técnicos** y **Solo este número**, y **Descargar** baja lo que se ve en CSV. **Auditoría de estudio** (C103): todos los eventos de un estudio, filtrados por fechas, encuestador y tipo, con el total y las primeras 50 filas; hasta 50.000 eventos el CSV se baja en el momento y, con más, lo arma el trabajo `descargas` y se baja desde **Mis descargas**. La ficha del caso de **Corregir clasificaciones** suma **Ver auditoría**. Cada búsqueda y cada descarga queda registrada con quién la hizo, y nunca se muestran los valores de las respuestas. Trae la migración `0047`, dos índices sobre `invoke.evento` que se arman antes con `CREATE INDEX CONCURRENTLY`, la imagen nueva del trabajo `descargas`, Functions y Hosting, en ese orden. **No corta llamadas**; los índices y la validación del CHECK van fuera de horario de campo.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md`. Incluye la copia de la base, la foto de antes (cuántos eventos y cuánto disco), los dos índices con la definición exacta que exige la guarda de la `0047` y cómo rehacer uno que quedó inválido, por qué el trabajo `descargas` va antes que Functions, la prueba de cada requisito en un estudio de prueba y la medición de la búsqueda y la vista previa en el estudio más grande. En un despliegue de cero la `0047` arma los índices sola; hay una sola cosa que se hace aparte: validar el CHECK de `invoke.evento` con `psql` (parte F).

### Una sola vez: C100, recálculo de casos al cambiar reintentos, franjas, topes y cuota

Guardar un cambio en las reglas de reintento (espera, ventana o tope de una disposición), en el tope por caso o por franja, en las franjas, en la casilla nueva **Control de franjas**, en la zona horaria o en una cuota de entrevista **recalcula todos los casos del estudio** con la configuración nueva (R100.1). También el objetivo de completas, si hay cuotas de entrevista por porcentaje, y una corrección que baja las logradas de una cuota. Las cuotas de pool no recalculan, y un estudio cerrado tampoco. Antes de guardar, si algún caso cambia, la pantalla muestra cuántos se reprograman, se cierran, se reabren y salen de la pantalla de un encuestador, y **Volver** no guarda nada (R100.2). El recálculo corre en segundo plano en el trabajo `descargas`, por tandas, mientras el pool y el discador siguen entregando. Cada caso que cambia deja un hecho `caso_recalculado`: reconstruir da lo mismo aunque la configuración cambie después (R100.3 y R100.4). Junto a **Guardar** se ve el avance y el resultado, y **Observabilidad** suma el bloque **Recálculos de casos**, con **Reintentar** en el que falló (P1).

Además:

- Las franjas se cambian con el estudio en campo. Cada llamada guarda la franja en que se hizo, así que el tablero, el CDR y la tasa de contacto del discador no se mueven (R100.5).
- Con **Control de franjas** apagado, el reintento solo respeta la espera; las franjas quedan para los reportes y el cierre del día (R100.8).
- Si un recálculo cierra o atrasa el caso que un encuestador tiene en pantalla sin llamar, el puesto avisa «Este caso ya no corresponde llamarlo: …» y pide otro. La base rechaza discar un caso que ya no corresponde (R100.6).
- Cuando una cuota de entrevista deja de estar llena, sus Fuera de Cuota vuelven al pool y la entrevista empieza de cero (R100.7).

Trae la migración `0048`, la imagen nueva de la `sala` y del trabajo `descargas`, una revisión nueva del `pacer` con la misma imagen, Functions y Hosting, en ese orden. **No corta llamadas** (`ari` no se toca), pero va fuera de horario de campo: la migración frena los eventos mientras dura, y entre la migración y los reinicios la sala y el discador pueden dar errores de planes cacheados.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md`. Incluye:

- la copia de la base y la foto de antes (eventos, casos por estado y las franjas del estudio con más llamadas);
- el prellenado por tandas de `invoke.evento_franja_previa`, la franja de cada evento anterior, obligatorio con más de un millón de eventos (sin él la `0048` no se aplica);
- la comparación de casos y franjas antes y después de migrar;
- lo que haría el primer recálculo de cada estudio;
- por qué la `sala` y el `pacer` van enseguida de la migración y el trabajo `descargas` antes que Functions;
- la prueba de cada criterio en un estudio de prueba, la medición del aviso en el estudio más grande y la de 20.000 casos en Cloud SQL (`scripts/medir_recalculo.py`).

En un despliegue de cero la `0048` llena esa tabla sola. Hay una sola cosa que se hace aparte: validar el CHECK de `invoke.evento` con `psql` (parte G).

### Una sola vez: C104, liquidación de los encuestadores

La administración carga, con la fecha desde la que rige, el valor del caso de cada estudio y si es calificado (tarjeta **Liquidación** en **Parámetros** del estudio), la condición de cada encuestador, fijo o variable, con sus sobreprecios por antigüedad y por idiomas (**Usuarios**, columna y botón **Liquidación**), y el jornal mínimo, el jornal mínimo calificado y las horas mínimas de lunes a viernes y de sábado y domingo (**Parámetros del sistema**). Cada cambio agrega una vigencia desde hoy o después y nunca pisa la anterior (R104.1). Con eso, la base calcula lo que lleva cobrado cada encuestador en el mes: por casos (las completas vigentes, al encuestador del intento y en el día de la entrevista, por el valor del caso y sus sobreprecios) y, para el fijo que llegó a las horas mínimas, el complemento hasta el jornal (R104.2).

Además:

- La consola de supervisión suma la sección **Liquidación**: el mes, la leyenda «Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo», el estado, los avisos, una fila por encuestador y el detalle día por día. Un mes abierto se recalcula cada vez que se abre (R104.3).
- La administración cierra el mes terminado, en orden y confirmando el total. Lo que cambia después entra como ajuste del primer mes abierto, con su motivo. Puede reabrir el último mes cerrado, con motivo; el cierre anterior queda en el historial (R104.4).
- **Descargar Excel** (tres hojas, la leyenda primero) y **Descargar CSV**, con el mes y el estado en el nombre. Cada descarga deja un hecho (R104.5).
- La ven la supervisión y la administración; configura, cierra y reabre solo la administración (R104.6). En **Sala en vivo**, cada card dice lo cobrado en el mes (P1).

Trae dos índices sobre `invoke.evento` que se arman antes con `CREATE INDEX CONCURRENTLY`, la migración `0049`, la imagen nueva del trabajo `descargas`, Functions y Hosting, en ese orden. **No corta llamadas** (ningún servicio se reinicia), pero los índices, la migración y el `VALIDATE` van fuera de horario de campo: la migración frena los eventos un instante y los otros dos leen `invoke.evento` entera.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C104 liquidación de los encuestadores.md`. Incluye:

- la copia de la base y la foto de antes (eventos, eventos de sesión, puestos conectados y transacciones viejas);
- los dos índices con `CREATE INDEX CONCURRENTLY`, obligatorios con más de un millón de eventos (sin ellos la `0049` no se aplica) y qué hacer si uno queda inválido;
- por qué solo cambia la imagen de `descargas` y por qué va antes que Functions;
- la carga inicial de valores, condiciones y parámetros desde el primer día del mes a liquidar, y por qué el primer cierre fija el inicio de la liquidación;
- la prueba de cada criterio en un estudio de prueba, sin cerrar ningún mes real, y la medición de 100 encuestadores con unas 30.000 completas en Cloud SQL (`scripts/medir_liquidacion.py`).

En un despliegue de cero la `0049` arma los dos índices sola. Se hacen aparte dos cosas: validar el CHECK de `invoke.evento` con `psql` (parte F) y la carga inicial (parte G).

### Una sola vez: C105 a C107, teléfonos principal y secundarios, un cuestionario en varios estudios y tipos de pausa

Tres pedidos en una sola entrega, con tres migraciones que se aplican juntas.

**C105.** Cada teléfono de un caso pasa a ser principal o secundario, con exactamente un principal por caso: la migración `0050` marca como principal el de orden 1 de cada caso ya cargado, y la carga de guía deja elegir la columna principal en el mapeo (por defecto, la primera de teléfono). Las fichas del puesto y de la sala los rotulan (R105.1). En preview con disparo, power y predictivo, el discador llama al principal o, si no se puede discar, al primer secundario discable, y **deja de rotar al menos llamado**, en todos los estudios (R105.2). Con el parámetro del estudio «Llamar automáticamente a los teléfonos secundarios», apagado por defecto, si el principal da ocupado, no contesta, fuera de servicio, desconectado o contestador, la cadena sigue con los secundarios en la misma asignación; cada llamada cuenta para el tope por caso (R105.3). El puesto suma **Llamar a otro número**, que retoma la entrevista cortada donde quedó (R105.4), y **Agregar teléfono** (R105.5). La auditoría de caso dice si cada llamada fue al principal o a un secundario (P1).

**C106.** El cuestionario existe por sí mismo, con nombre propio, y se elige en qué estudios se usa. La migración `0051` pasa cada cuestionario a uno con el código de su estudio como nombre y compara, estudio por estudio, la versión vigente, las versiones, las respuestas, las entrevistas y las completas: si algo difiere, no se aplica (R106.1). El cuestionario de un estudio se cambia en cualquier momento, con un aviso de las entrevistas y las cuotas afectadas; lo empezado sigue con el suyo (R106.2). Publicar rige en todos los estudios que lo usan, con un aviso que los nombra (R106.3). La exportación suma la columna `cuestionario`, y `version_cuestionario` pasa a ser la de cada caso (R106.4).

**C107.** Tipos de pausa en **Administración → Tipos de pausa** (Almuerzo y Capacitación de arranque, e Inactividad y No atendió del sistema), con quién cambió qué (R107.1). **Pausa** y **Pausa al terminar** piden el tipo: sin tipo no se pausa, y lo exige la base desde la `0052` (R107.2). La card de la sala dice el tipo y los minutos, y marca el máximo pasado (R107.3). Las horas trabajadas (logueadas menos las pausas de tipos que no cuentan) van al informe de inactividad y al mínimo de horas del jornal de C104; los meses cerrados no cambian (R107.4).

Trae un índice sobre `invoke.evento` que se arma antes con `CREATE INDEX CONCURRENTLY`, las migraciones `0050`, `0051` y `0052`, la imagen nueva de la `sala` y del trabajo `descargas`, una revisión nueva del `pacer` con la misma imagen, Functions y Hosting, en ese orden. **No corta llamadas** (`ari` no se toca), pero va **fuera de horario de campo y con la sala vacía** de la migración a Hosting: la `0052` rechaza las pausas sin tipo que manda el puesto viejo, la `0051` frena los eventos mientras compara, y la `sala` y el `pacer` dan errores de planes cacheados hasta que arrancan de nuevo.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md`. Incluye:

- la copia de la base, la exportación de un estudio real y la foto de antes (por estudio: versión vigente, versiones, respuestas, entrevistas, completas y teléfonos; los meses cerrados y el mes en curso de la liquidación);
- los estudios en campo a los que les cambia el discado (casos con más de un teléfono en un modo automático);
- el índice con `CREATE INDEX CONCURRENTLY`, obligatorio con más de un millón de eventos (sin él la `0052` no se aplica);
- la comprobación de que no queda nadie en el puesto antes de migrar, lo que deja cada migración y la comparación con la foto;
- por qué la `sala` y el `pacer` van enseguida de la migración, el trabajo `descargas` antes que Functions y por qué el puesto tiene que recargarse;
- la comparación de la exportación antes y después (solo cambia `version_cuestionario` en los casos tomados con una versión anterior, más la columna `cuestionario`);
- la prueba de cada criterio en dos estudios de prueba, con los ejemplos del pedido y tres teléfonos del equipo;
- por qué volver atrás exige la copia de la base o una migración nueva (el puesto viejo no puede pausar con la `0052`).

En un despliegue de cero la `0052` arma su índice sola. Hay una sola cosa que se hace aparte: validar el CHECK de `invoke.evento` con `psql` (parte G).

### Una sola vez: C108, fallas de red en el discado

La migración `0053` publica la versión 3 del diccionario, basada en la 2, con la disposición de teléfono **33 «Falla de red telefónica»**: termina, es reintentable, no cuenta como intento, la pone solo el sistema y tiene su propia regla (30 minutos, tope 5 por caso, ventana «cualquiera»). Las versiones 1 y 2 no se tocan y los estudios nuevos arrancan en la 3 (R108.1). Cuando una llamada termina por una causa Q.850 de red (34, 38, 41 o 42), `ari` la clasifica 33 si el estudio está en la 3 y 6 No contesta si está en la 1 o la 2; antes quedaban como Ocupado o Desconectado (R108.2). La 33 no gasta el tope del caso, la quinta lo cierra por tope de disposición, no activa sustitutos ni suplentes (R108.3) y en la cadena de C105 pasa al número siguiente (R108.4). Con al menos 20 llamadas en 10 minutos y más del 20 % terminadas por la red, aparece un **aviso de caída del tronco** en Observabilidad y en la Sala, que no pausa nada; los tres valores se cambian en **Administración → Telefonía** (R108.5). La causa se muestra con su texto en el detalle de llamadas (`causa_texto`), la ficha del caso y la auditoría (R108.6), el detalle suma el código SIP final cuando Asterisk lo manda (`sip_fin`) y el tablero, las fallas de red por día (P1).

Trae la migración `0053`, las imágenes nuevas de `ari`, `sala` y del trabajo `descargas`, Functions y Hosting, en ese orden. El `pacer` no cambia. **Corta llamadas**: reiniciar `ari` corta las que estén en curso, así que va fuera de horario de campo, con la sala vacía y cero llamadas en curso. Conviene hacerlo **antes del corte a Antel**, para que las primeras fallas del tronco nuevo ya se clasifiquen bien.

El paso desde un entorno ya desplegado está en `docs/DESPLIEGUE - C108 fallas de red en el discado.md`. Incluye:

- el estado de la base antes de migrar (la última versión del diccionario, un borrador abierto en **Disposiciones**, cuántos estudios en campo siguen en la 1 o la 2) y cómo quedaron clasificadas las fallas de red el último mes;
- la foto de las versiones 1 y 2 y de las reglas de cada estudio, antes y después de migrar, que tiene que dar igual;
- por qué la base va antes que `ari` (el `ari` nuevo sin la `0053` deja las llamadas sin disposición) y por qué `ari`, `sala` y Functions van enseguida;
- cómo llenar las fallas de red de los días anteriores en el tablero (opcional);
- la prueba de cada criterio: en pantalla, con llamadas reales a dos teléfonos del equipo y a un número inexistente, y con los ejemplos del pedido corridos en la base de producción dentro de una transacción que termina con `ROLLBACK`;
- los tres valores del aviso, cambiados y vueltos a poner, y qué hacer si aparece;
- la métrica de éxito de los días siguientes: cero llamadas con causa de red clasificadas como 3 u 8;
- qué hace el código anterior sobre el esquema nuevo, para volver atrás sin migración.

En un despliegue de cero no hay nada aparte, salvo validar el CHECK de `invoke.evento` con `psql` (parte G).

## Operar

### Qué mirar todos los días

| Indicador | Cómo | Si da mal |
| --- | --- | --- |
| Comandos de telefonía en error | `SELECT * FROM invoke.comando_telefonia WHERE estado = 'error'` | Revisar el trunk o ARI |
| Grabaciones sin subir | `SELECT count(*) FROM invoke.grabacion_pendiente` | Si crece, la subida falla y el disco del PBX se llena: revisar los logs de `ari` |
| Disco del PBX | En la VM: `df -h /var/lib/invoke/grabaciones` | Arriba del 70 %: ver la fila anterior |
| Trunk | En la VM: `sudo docker exec invoke-pbx asterisk -rx "pjsip show contacts"` | `Unavailable`: no sale ninguna llamada. Hablar con el proveedor |
| CPU del PBX | Consola de Compute Engine | Arriba del 60 % sostenido: cada puesto con Opus transcodifica |
| Puestos en Opus | Consola de supervisión: «N en Opus · Asterisk transcodifica» | Cada uno es transcodificación permanente |
| Proporción por TURN | `avg(relay::int)` sobre `invoke.calidad_red` del día | Insumo de ADR-005 |
| Abandono real | Consola → indicadores del discador | Arriba del objetivo, bajar N |
| Fallas de red mal clasificadas (C108) | En la VM: `psql "$ADMIN_DSN" -Atc "SELECT count(*) FROM invoke.evento d JOIN invoke.evento f ON f.llamada_id = d.llamada_id AND f.tipo = 'llamada_finalizada' WHERE d.tipo = 'disposicion_telefono' AND d.ocurrido_en >= now() - interval '1 day' AND d.datos ->> 'codigo' IN ('3', '8') AND f.datos ->> 'causa' IN ('34', '38', '41', '42')"`: llamadas de las últimas 24 horas con causa 34, 38, 41 o 42 clasificadas como 3 u 8. Tiene que dar `0` | La revisión de `ari` que corre no es la de C108 o posterior: `gcloud run services describe ari --region=$REGION` (parte I de su guía) |
| Aviso de caída del tronco (C108) | **Administración → Observabilidad**, tarjeta **Aviso de caída del tronco**: **Últimos avisos** | Un aviso abierto con el tronco andando: revisar los tres valores en **Administración → Telefonía** (10 minutos, 20 llamadas, 20 %) |

Una grabación ocupa unos 0,96 MB por minuto. Con 30 llamadas conversando todo el tiempo son unos 1,7 GB por hora; con 50 GB de disco hay un día de margen si la subida se corta. Conviene una alerta de Cloud Monitoring sobre disco y CPU de las dos VM (agente de operaciones de GCE).

### Tareas periódicas

| Tarea | Cuándo | Cómo |
| --- | --- | --- |
| Parches de Asterisk | Una vez por mes y ante cada aviso de seguridad del paquete `asterisk` de Ubuntu | En la VM `pbx`: `cd /opt/invoke && sudo docker build --pull --no-cache -t invoke-pbx:actual infra/asterisk`, prueba de laboratorio, y `sudo systemctl restart invoke-pbx` fuera del horario de campo. `core show version` dice cuál quedó |
| Proxy de Cloud SQL | Cuando una versión cambia `VERSION` en `infra/asterisk/instalar_sqlproxy.sh` | Como en «Actualizar una versión», punto 5 |
| Parches del sistema de las VM | Automático | `unattended-upgrades` de Ubuntu viene activo |
| Certificados | Automático | certbot renueva 30 días antes del vencimiento. Comprobar con `sudo certbot certificates` |
| Descargas de grabaciones | Una vez por semana | Quién se llevó qué y cuánto (C20, R20.5): en la VM `pbx`, `psql "$ADMIN_DSN" -c "SELECT date_trunc('week', ocurrido_en)::date AS semana, autor, count(*) AS pedidos, sum((datos ->> 'grabaciones')::int) AS grabaciones, pg_size_pretty(sum((datos ->> 'bytes_estimados')::bigint)) AS peso FROM invoke.evento WHERE tipo = 'descarga_pedida' GROUP BY 1, 2 ORDER BY 1 DESC, 4 DESC"`. El egreso cuesta unos US$0,19 por GiB bajado |
| Copias de la base | Automático | Backup diario y recuperación a un punto en el tiempo (paso 4). Como el log de eventos es inmutable, recuperar a un instante reproduce exactamente los reportes de ese instante |

### Apagar entre pruebas

Mientras no hay campo, la infraestructura se puede apagar y prender desde tu máquina, en la raíz del repositorio. El paso a paso, con qué hacer si algo falla y los comandos sin el script, está en `docs/apagar-y-prender.md`; los costos, en `docs/costos.md`.

```bash
source ~/invoke-despliegue.env
```

```bash
bash scripts/infra.sh estado
```

```bash
bash scripts/infra.sh apagar
```

```bash
bash scripts/infra.sh prender
```

| Qué | Apagado | Sigue cobrando |
| --- | --- | --- |
| `ari`, `pacer` y `sala` | Sin instancias mínimas: Cloud Run cierra la última en unos 15 minutos | Nada |
| VM `pbx` y `turn` | Detenidas | Los discos y las dos IP públicas fijas |
| Cloud SQL | Detenida | El almacenamiento y los backups |
| Conector de VPC | No se apaga: solo se puede borrar | Sus dos instancias |
| Functions, Hosting, Auth | No se tocan: no tienen costo fijo | — |
| Bucket de grabaciones | No se toca | El almacenamiento |

Apagado cuesta unos 40 USD por mes, contra unos 300 prendido (lo medido en la facturación: 10 USD por día). Cada hora prendida suma unos 0,36 USD.

Cómo se comporta:

- **Apagar** pregunta primero al PBX si hay llamadas por el trunk y, si hay, se niega: cortarlas dejaría llamadas sin el evento de cierre. Si no puede preguntar (por ejemplo, falla `gcloud compute ssh pbx`), también se niega.
- Apaga `pacer` primero y `ari` al final, 20 segundos después: un comando de `invoke.comando_telefonia` pendiente no vence, y si `ari` se apagara con uno en la cola lo discaría al prender, horas después. Después detiene las VM y la base. Tarda unos 5 minutos, casi todo en Cloud SQL.
- **Prender** va en el orden inverso: base, VM y Cloud Run. Tarda unos 5 minutos. Asterisk arranca solo con la VM (`invoke-pbx` está habilitado en systemd) y `turn` también (`--restart always`); `ari` reintenta hasta conectarse.
- Ninguno de los dos borra nada: discos, base, IP fijas y grabaciones quedan. Las IP públicas no cambian, así que no hay que tocar el DNS ni `web/js/config.js`.

**Comprobá, después de prender:** `gcloud run services logs read ari --region=$REGION --limit=20` muestra `conectado a ARI`, y un puesto entra y escucha el audio.

Con todo apagado, la web abre pero no puede iniciar sesión en la sala ni cargar datos: es lo esperado. No apagues con encuestadores conectados. Mientras la base está detenida no corre el backup diario; la recuperación a un punto en el tiempo cubre hasta el momento en que se apagó.

### Rotar una clave

| Clave | Pasos |
| --- | --- |
| `ARI_CLAVE` | Versión nueva (`openssl rand -hex 24 \| tr -d '\n' \| gcloud secrets versions add ARI_CLAVE --data-file=-`), en la VM `sudo systemctl restart invoke-pbx`, y redesplegar `ari` (11.2) |
| `TURN_SECRETO` | Versión nueva, rehacer la configuración de 9.2 y `docker restart turn`, y redesplegar Functions |
| `TRUNK_CLAVE` | Versión nueva y `sudo systemctl restart invoke-pbx` |
| `DB_CLAVE_ASTERISK` | Versión nueva, `ALTER ROLE asterisk_rt_login PASSWORD '…'` como `postgres`, y `sudo systemctl restart invoke-pbx` |
| `DB_CLAVE_API` | Versión nueva, `ALTER ROLE invoke_api PASSWORD '…'`, versión nueva de `DATABASE_URL` (paso 4), y redesplegar Functions y los tres servicios |

Las credenciales SIP de los puestos se rotan solas en cada inicio de sesión.

### Herramientas del PBX

| Para | Comando (en la VM `pbx`) |
| --- | --- |
| Ver el log | `sudo journalctl -u invoke-pbx -f` |
| Ver el log del proxy de la base | `sudo journalctl -u invoke-sqlproxy -f` |
| Abrir la consola de Asterisk | `sudo docker exec -it invoke-pbx asterisk -r` |
| Ver llamadas en curso | `sudo docker exec invoke-pbx asterisk -rx "core show channels"` |
| Reiniciar sin cortar llamadas | `sudo docker exec invoke-pbx asterisk -rx "core restart when convenient"` |

## Problemas frecuentes

| Síntoma | Causa probable | Qué hacer |
| --- | --- | --- |
| `gcloud sql instances create` falla con el tipo de máquina | Falta `--edition=ENTERPRISE` | Usar el comando del paso 4 tal cual |
| El servicio del PBX no arranca y el log dice `No se encuentra gcloud` | La imagen de la VM no trae `gcloud` | Instalarlo: `sudo snap install google-cloud-cli --classic` |
| `Faltan variables de entorno` en el log del PBX | `/etc/invoke/pbx.conf` incompleto | Rehacer 8.1 |
| `invoke-pbx.service: Control process exited, code=exited, status=1/FAILURE` | Falló la preparación del arranque | Las líneas anteriores del mismo log dicen qué falta (certificado, secreto, `gcloud`) |
| `Dependency failed for PBX de INVOKE 2` | El proxy de Cloud SQL no arrancó | `sudo journalctl -u invoke-sqlproxy`; revisar 8.4 |
| `realtime show pgsql status` dice `Unable to connect`, y el log de Asterisk trae un `Failed to connect database` sin motivo | Asterisk no informa el motivo (defecto de `res_config_pgsql`) | El motivo está en `sudo journalctl -u invoke-sqlproxy` y en el log de Cloud SQL. Nunca bajar el `--ssl-mode` de la base |
| En zsh: `read: -p: no coprocess`, o `command not found: #` | Bloque pegado sin la opción de comentarios de zsh, o una versión vieja de esta guía | `setopt interactivecomments` (0.2) y copiar el bloque de nuevo |
| `PERMISSION_DENIED` al leer un secreto en la VM | Cuenta de servicio sin acceso, o la VM creada sin `--scopes=cloud-platform` | Revisar 5.2 y 6.1 |
| certbot no obtiene el certificado | El DNS todavía no resuelve o falta la regla `invoke-acme` | `dig +short $PBX_NOMBRE`; esperar y reintentar |
| Trunk `Unavailable` | El proveedor no habilitó la IP, o `TRUNK_HOST`/`TRUNK_IP` mal | Revisar con el proveedor; `sudo docker exec invoke-pbx asterisk -rx "pjsip set logger on"` muestra el tráfico SIP en el log |
| `ari show apps` vacío | `ari` no llega al PBX | Logs de `ari`; revisar la regla `invoke-ari`, el conector y `ARI_URL` |
| `--allow-unauthenticated` rechazado al desplegar `sala` | Política de la organización que restringe el acceso público | Pedir una excepción para el proyecto (`iam.allowedPolicyMemberDomains`) |
| La web no inicia sesión | `web/js/config.js` sin completar, o dominio no autorizado | Revisar 10.1 y 12.1 |
| `=== Deploying to 'otro-proyecto'...` | `firebase` corrido a mano sin `--project` | Cortar con Ctrl-C y usar `bash scripts/desplegar_web.sh` (12.3) |
| `Could not find a version that satisfies the requirement firebase-functions` | El entorno virtual se armó con `python3` y no con `python3.12` | `rm -rf functions/venv` e instalar Python 3.12 (0.2) |
| «Error interno» al crear un usuario | Versión anterior a la que valida la clave inicial | Actualizar; la clave inicial tiene que tener al menos 12 caracteres |
| El encuestador ve «el audio del puesto no está conectado» | La pata del puesto no llegó a Stasis | `sudo docker exec invoke-pbx asterisk -rx "dialplan show sala-1@invoke-puesto"` tiene que encontrar `_sala-.`; si no, el `extensions.conf` de la VM es viejo |
| La llamada termina en 00:00 sin código, o Twilio responde `400 Invalid phone number` | `INVOKE_TRUNK` sin el `+598` | `INVOKE_TRUNK='PJSIP/+598{numero}@trunk'` y redesplegar `ari` (11.2) |
| La carga de una guía informa «teléfonos no discables» | Números que no quedan en ocho dígitos que empiecen con 2, 4 o 9 | Corregirlos en el CSV y cargar esas líneas de nuevo |
| El puesto dice «usuario no habilitado en INVOKE 2» | Existe en Firebase pero no en `invoke.usuario` | Darlo de alta desde Administración → Usuarios |
| Audio en un solo sentido | IP pública mal declarada o RTP bloqueado | `PBX_IP_PUBLICA` en `/etc/invoke/pbx.conf` y la regla `invoke-pbx-medios` |
| No hay audio desde algunas redes | El TURN no está funcionando | Logs de `turn` y `TURN_URLS` en `functions/.env.$PROYECTO` |
| Las grabaciones no llegan al bucket | Falta `GRABACIONES_BUCKET` en `ari` o el permiso de 5.2 | Logs de `ari` |

## Apéndice A — PBX de laboratorio

Antes del primer despliegue, y después de cada cambio en `infra/asterisk` o en `services/ari`, se corre una prueba de punta a punta contra un Asterisk real con la misma imagen. La red telefónica y el navegador se simulan con canales Local (`infra/asterisk/laboratorio/extensions_laboratorio.conf`): no hace falta trunk ni navegador.

| Número simulado | En la muestra de la prueba | Comportamiento |
| --- | --- | --- |
| `+59899000001` | `099 000 001` | Persona: timbra, atiende y habla |
| `+59899000002` | `+598 99 000 002` | Ocupado (causa 17) |
| `+59899000003` | `0059899000003` | No contesta |
| `+59899000004` | `099000004` | Contestador: atiende y reproduce un mensaje largo (AMD → máquina) |
| cualquier otro | `099 009 999` | Número inexistente (causa 1) |

La red simulada atiende solo en E.164, como el trunk real, y la muestra trae los números como los escribe un cliente. Si el discado mandara el texto de la muestra, o el número sin el `+598` de la plantilla, ninguna llamada llegaría a destino (C9 de la segunda tanda).

La base del laboratorio exige TLS, como Cloud SQL con `ENCRYPTED_ONLY`, y Asterisk llega a ella igual que en producción: en claro a un proxy local que pone el TLS. El Cloud SQL Auth Proxy solo habla con Cloud SQL, así que acá lo reemplaza `scripts/proxy_tls_laboratorio.py`. Con una base sin TLS, el laboratorio no habría detectado que Asterisk no completa el TLS por sí mismo (DI-38).

`scripts/probar_pbx.py` verifica primero que la base rechace conexiones sin cifrar y que Asterisk esté conectado por el proxy. Después, el dialplan de los puestos: que `sala-1`, `sala-12` y `sala-123` existan en `[invoke-puesto]`, que quien marca una sala ajena caiga en `Hangup(21)` sin llegar a Stasis, y que la encuestadora de la prueba sea el puesto 1 (C8). Sigue con una recarga del PBX y `pjsip show aors|contacts|endpoints|auths` sin ningún ERROR en el log (C10). Por último recorre pata permanente del puesto, preview (timbre, atención, el número de la muestra discado en E.164, puente, grabación, escucha del supervisor, corte y clasificación), ocupado, no contesta, inexistente, power con persona, power sin encuestadores (abandono con el mensaje de disculpas completo), contestador, subida de la grabación, endpoints realtime con sus códecs y reinicio de `ari` con una llamada en curso. También recorre el camino de clasificar sin llamada: la API lo rechaza con 400 sin escribir nada, y el salteo por «teléfono no discable» empuja el caso y lo deja en la lista de la coordinación (C11). Resultado esperado: `57 de 57 comprobaciones bien`.

La base tiene que ser **nueva** en cada corrida, como la crea el paso 1 de abajo: así la encuestadora es el participante 1 y el camino de un puesto de un dígito queda recorrido. Para leer el log de Asterisk, la prueba agrega por la CLI un canal de log temporal y lo lee con `cat` por el mismo camino que la CLI (`docker exec invoke-pbx-lab cat …`); no hace falta configurar nada.

**Dónde:** una VM aparte (`pbx-lab`, e2-small alcanza) o cualquier máquina Linux con Docker y Python 3.12, en la raíz del repositorio. **Nunca contra la base de producción**: la prueba crea estudios y usuarios `lab-…`.

```bash
# 1. Base descartable que exige TLS, como Cloud SQL con ENCRYPTED_ONLY
mkdir -p lab/tls
openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=pg-lab \
  -keyout lab/tls/server.key -out lab/tls/server.crt
chmod 0644 lab/tls/server.key      # clave descartable: el contenedor la copia con los permisos que exige Postgres
cat > lab/tls/tls.sh <<'EOF'
# Corre una vez, al crear la base. `password` y no scram: sobre TLS, Postgres ofrece SCRAM
# atado al canal cifrado, que un cliente detrás del proxy no puede usar. En Cloud SQL no
# pasa, porque el TLS del Auth Proxy termina en el proxy del lado del servidor.
install -m 0600 /tls/server.key "$PGDATA/server.key"
install -m 0644 /tls/server.crt "$PGDATA/server.crt"
cat > "$PGDATA/pg_hba.conf" <<'HBA'
local     all all     trust
hostssl   all all all password
hostnossl all all all reject
HBA
psql -v ON_ERROR_STOP=1 -U postgres -c "ALTER SYSTEM SET ssl = on"
EOF
docker run -d --name pg-lab --network host -e POSTGRES_PASSWORD=lab \
  -v $PWD/lab/tls:/tls:ro -v $PWD/lab/tls/tls.sh:/docker-entrypoint-initdb.d/tls.sh:ro postgres:16
until docker exec pg-lab pg_isready -q -h 127.0.0.1; do sleep 1; done
export DATABASE_URL='postgresql://postgres:lab@127.0.0.1:5432/postgres?sslmode=require'
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/migrar.py --verificar
docker exec -i pg-lab psql -U postgres -v clave_api="'lab'" -v clave_ast="'lab'" -v clave_tab="'lab'" < db/roles_produccion.sql

# 2. Certificado autofirmado (en el laboratorio no hay navegador)
mkdir -p lab/keys
openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=pbx-lab \
  -keyout lab/keys/pbx.key -out lab/keys/pbx.crt

# 3. Proxy local (en producción, el Cloud SQL Auth Proxy de 8.4) y PBX con la misma
#    imagen y el dialplan de laboratorio
.venv/bin/python scripts/proxy_tls_laboratorio.py --escuchar 127.0.0.1:6432 --base 127.0.0.1:5432 \
  > lab/proxy.log 2>&1 & echo $! > lab/proxy.pid
IP=$(hostname -I | awk '{print $1}')
cat > lab/pbx.env <<EOF
INVOKE_PBX_LABORATORIO=1
PBX_IP_PUBLICA=$IP
PBX_IP_PRIVADA=$IP
TRUNK_HOST=127.0.0.1:5999
TRUNK_IP=127.0.0.2
TRUNK_DOMINIO=lab.invalid
TRUNK_USUARIO=lab
TRUNK_CLAVE=lab
ARI_CLAVE=lab
DB_PUERTO=6432
PGSSLMODE=disable
DB_NOMBRE=postgres
DB_CLAVE_ASTERISK=lab
EOF
docker build -t invoke-pbx:actual infra/asterisk
docker run -d --name invoke-pbx-lab --network host --env-file lab/pbx.env \
  -v $PWD/lab/keys:/run/invoke/keys:ro invoke-pbx:actual

# 4. Servicio ari apuntando a la red simulada, y la prueba
export ARI_URL=http://$IP:8088/ari ARI_USUARIO=invoke ARI_CLAVE=lab \
  INVOKE_TRUNK='Local/+598{numero}@invoke-lab-pstn'
PORT=8790 .venv/bin/python services/ari/main.py > lab/ari.log 2>&1 & echo $! > lab/ari.pid
LAB_ASTERISK_CLI="docker exec invoke-pbx-lab asterisk" \
LAB_REINICIO_ARI="kill \$(cat lab/ari.pid); sleep 1; PORT=8790 .venv/bin/python services/ari/main.py >> lab/ari.log 2>&1 & echo \$! > lab/ari.pid" \
  .venv/bin/python scripts/probar_pbx.py

# 5. Limpiar
kill $(cat lab/ari.pid) $(cat lab/proxy.pid); docker rm -f invoke-pbx-lab pg-lab; rm -rf lab
```

Lo esperado y que no es error:

- El trunk del laboratorio apunta a un puerto donde no hay nadie: `pjsip show contacts` lo muestra `Unavailable`.
- En `lab/ari.log`, el aviso de que `GRABACIONES_BUCKET` no está configurado (la prueba sube a un bucket local).
- En el log de Asterisk, `No audio available on Recorder`: las llamadas simuladas no tienen audio real, y la grabación se registra y se sube igual.

**Qué no cubre el laboratorio:** el trunk del proveedor, el audio real del navegador (SIP.js, ICE, DTLS-SRTP, TURN) y la negociación de Opus, que se verifican en el paso 14. Tampoco la entrada de un puesto por `[invoke-puesto]` con un endpoint PJSIP real: la pata simulada es un canal Local, que entra a Stasis por ARI y no tiene `CHANNEL(endpoint)`; el laboratorio verifica el patrón y el rechazo, y la aceptación la verifica el paso 14, punto 2; y el Cloud SQL Auth Proxy real con sus unidades de systemd, que se verifican en 8.4 a 8.6. `cargar_entorno.sh`, que el laboratorio no usa, tiene su prueba en `tests/test_infra_pbx.py`, en los dos modos.

**El orden de los códecs** (C63) tiene su propio laboratorio, que no usa Docker: `python3 scripts/laboratorio_codecs.py`, con el paquete `asterisk` instalado en la máquina. Mira el SDP del INVITE que sale hacia un tronco falso, originado por ARI como lo hace `ari`, y la respuesta de un puesto a la oferta de Chrome. Con `--dsn`, lee los puestos por realtime de una base con las migraciones. Tiene que terminar con seis ✔.

## Apéndice B — Qué se despliega y por qué

El detalle está en `docs/decisiones.md` (ADR-003, ADR-005, ADR-011 y ADR-013). En resumen:

| Elección | Valor | Por qué |
| --- | --- | --- |
| Versión del PBX | Asterisk 22 LTS del paquete de Ubuntu 26.04 LTS | LTS con soporte hasta 2029; el paquete trae el Opus de código abierto. Validado con la prueba de laboratorio |
| Empaquetado del PBX | Imagen Docker propia, red del host, bajo systemd | La configuración viaja con el repositorio; la red del host evita el NAT de Docker sobre 10.000 puertos RTP |
| Control del PBX | Solo ARI; AMI, CDR y CEL apagados | ADR-003; el registro de llamadas es `invoke.evento` |
| Endpoints de los puestos | Realtime desde Postgres, con un usuario de solo lectura | La API rota la credencial SIP en cada sesión sin recargar Asterisk |
| Conexión del PBX a la base | Por el Cloud SQL Auth Proxy de la VM: Asterisk en claro por loopback, el proxy con TLS | Asterisk no completa el TLS con Postgres desde su proceso (DI-38). La base sigue exigiendo cifrado |
| ARI | Solo en la IP privada | Nunca expuesto a internet |
| NAT de medios | IP pública declarada y candidato ICE mapeado | GCE hace NAT 1:1; no hace falta STUN en el PBX |
| Códec | G.711 por defecto; Opus solo para quien lo tenga habilitado | ADR-004: sin transcodificación salvo excepción visible |
| Secretos | Secret Manager, leídos al arrancar | No quedan en el disco ni en las imágenes |
| TURN | VM propia | El relay hacia la IP pública del PBX desde la misma VM no está garantizado en GCE |
| `ari` y `pacer` | Exactamente una instancia | Son consumidores únicos |

Archivos de `infra/asterisk`:

| Archivo | Para qué |
| --- | --- |
| `*.conf` | Plantillas de configuración de Asterisk; `entrypoint.sh` las completa al arrancar |
| `Dockerfile`, `entrypoint.sh`, `instalar_archivos.sh` | Imagen y arranque del contenedor |
| `invoke-pbx.service` | Unidad de systemd del PBX; exige la del proxy |
| `invoke-sqlproxy.service`, `instalar_sqlproxy.sh` | Cloud SQL Auth Proxy (versión y hash fijos) y su unidad de systemd |
| `cargar_entorno.sh` | Junta `/etc/invoke/pbx.conf` y los secretos en `/run/invoke-pbx.env` |
| `renovar_certificado.sh` | Hook de certbot |
| `laboratorio/` | Red telefónica simulada para el apéndice A. Nunca en producción |

## Desarrollo local

```bash
pip install -r requirements-dev.txt
docker compose up -d postgres
export DATABASE_URL=postgresql://postgres:invoke@127.0.0.1:5432/invoke
python scripts/migrar.py --verificar
python scripts/semilla_demo.py
INVOKE_AUTH_DEV=1 python scripts/servidor_local.py   # http://127.0.0.1:8000/?dev_uid=dev-admin
```

Usuarios de la semilla: `dev-admin`, `dev-sup`, `dev-enc1`, `dev-enc2` y `dev-enc3`. Sin Asterisk funciona todo salvo el audio, y el puesto lo avisa. Para el entorno completo (PBX, TURN y servicios) está `docker compose up` con un `.env` armado a partir de `.env.ejemplo` y un certificado en `infra/asterisk/keys-dev/` (puede ser autofirmado). Con `INVOKE_PBX_LABORATORIO=1` en el `.env` y `INVOKE_TRUNK=Local/+598{numero}@invoke-lab-pstn`, el PBX local usa la red telefónica simulada y se puede correr `scripts/probar_pbx.py`.

### Integración continua

`.github/workflows/ci.yml` corre en cada push: pytest contra un Postgres real (invariantes, fórmulas, API, exportación y verificador de accesos), las baterías JS compartidas con Python y `tsc` sobre el frontend.
