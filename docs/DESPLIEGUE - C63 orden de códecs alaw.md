# Desplegar C63: orden de códecs alaw — INVOKE 2

Dec 18, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C63 códec alaw de punta a punta.md`. Los pasos se siguen en orden.

Hoy el INVITE que la PBX manda al tronco ofrece `0 8 101`, ulaw primero, aunque el tronco diga `allow=alaw,ulaw`. Después de esta guía ofrece `8 0 101`. Los puestos sin Opus ya contestan en alaw, así que el tronco y el puesto quedan en el mismo códec y Asterisk solo puentea, como pide ADR-004.

**Una diferencia con el pedido.** El pedido proponía resolverlo solo con la configuración del tronco, y advertía que podía no alcanzar con una llamada originada por ARI. Se midió en laboratorio, contra un Asterisk real (`scripts/laboratorio_codecs.py`), y no alcanza: con `prefer: configured` el INVITE sigue saliendo `0 8 101`. Lo que fija el orden es el camino de reserva del pedido: `services/ari` pide `formats=alaw,ulaw` al originar (DI-171). Por eso esta guía también actualiza `ari` en Cloud Run.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión y no hace falta este documento.

La guía supone aplicado C60 a C62 (`docs/DESPLIEGUE - C60 a C62 reclasificar, duplicados y el atajo de la sala.md`), es decir, la base en la migración `0031`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | La migración `0032` agrega `codec_prefs_incoming_offer` a `asterisk.ps_endpoints`, con su valor para todos los puestos: cada puesto contesta en el orden de su `allow` (alaw primero; Opus primero solo donde está habilitado). Medido en laboratorio, hoy no cambia la respuesta de ningún puesto: deja el orden fijado para que no dependa del valor por defecto de Asterisk. No toca casos, eventos ni nada de `invoke` |
| Cloud Run | `ari`: al originar una llamada o una prueba de discado, pide a ARI `formats=alaw,ulaw`. La lista sale de `INVOKE_TRUNK_FORMATOS`, que no hace falta configurar: sin ella es `alaw,ulaw`. `pacer`, `sala` y `descargas` no cambian |
| PBX | `infra/asterisk/pjsip.conf`: `codec_prefs_outgoing_offer=prefer: configured` en el tronco (R63.1). La imagen se reconstruye y Asterisk se reinicia |

No cambian Functions, Hosting, los secretos, `allow` del tronco ni de los puestos, ni las llamadas entrantes.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: la foto de antes y la migración `0032` | No | 15 minutos |
| C | Cloud Run: `ari` | **Sí**: `ari` se reinicia y los puestos reconectan | 10 minutos |
| D | VM `pbx`: imagen nueva y reinicio de Asterisk | **Sí**: corta todo lo que esté en curso | 5 minutos |
| E | Prueba en el cable | No: usa una prueba de discado y un estudio de prueba | 30 minutos |

**Hacelo en una ventana sin operativo** (R63, «El despliegue corta llamadas»). C y D van seguidas, en la misma ventana.

Las partes van en orden. La `0032` anda con la imagen vieja del PBX, y el `ari` nuevo anda con el PBX viejo: si algo obliga a parar a mitad de camino, lo que quedó aplicado no rompe nada. Con C ya hecha, el INVITE sale `8 0 101`; D agrega la configuración del tronco.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud` y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte E:
  - un usuario **administrador** y un **supervisor**;
  - un teléfono de alguien del equipo, para la prueba de discado (abajo, `TELEFONO_DE_PRUEBA`);
  - **dos encuestadores de prueba**, uno sin Opus y otro con **Habilitar Opus en su puesto** (Administración → Usuarios), en un **estudio de prueba** activo en preview con un caso cuyo teléfono sea el de alguien del equipo;
  - los navegadores que usa la sala (P-C63e): la prueba del puesto sin Opus se repite en cada uno.

**Shell.** Si tu terminal es zsh (macOS), corré esto primero en cada terminal nueva:

```bash
setopt interactivecomments
```

**Opcional, antes del día.** Si tenés el paquete `asterisk` en una máquina Linux (`sudo apt-get install asterisk asterisk-modules`), el laboratorio mide lo mismo que la parte E, sin red ni proveedor:

```bash
python3 scripts/laboratorio_codecs.py
```

Tiene que terminar con seis ✔, y la línea «INVITE al tronco como lo origina ari» tiene que decir `8 0 101`.

---

## Parte A — Tu máquina

### A1. Traer la versión nueva

**Dónde:** tu máquina, en la raíz del repositorio.

```bash
git fetch
git checkout VERSION
git status --short
grep -n codec_prefs_outgoing_offer infra/asterisk/pjsip.conf
grep -n '"formats"' services/ari/main.py
ls db/migrations/0032_orden_de_codecs.sql
```

**Comprobá:** `git status` no muestra cambios; el primer `grep` muestra la línea con `prefer: configured, operation: union, keep: all, transcode: allow`; el segundo, dos líneas (la llamada y la prueba de discado); el `ls` lista la migración.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0032_orden_de_codecs.sql && echo "la versión trae C63"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c63.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C63`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` muestra **solo** `infra/asterisk/pjsip.conf`. El PBX sigue corriendo con su imagen: se reconstruye en la parte D.
- El `log` muestra el commit de `VERSION`.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c63.commit)`.

### B2. La foto de antes

**Dónde:** la VM `pbx`.

Lo que Asterisk tiene cargado hoy, para comparar después:

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | grep -E "codec_prefs|^ allow " | tee ~/tronco-antes-c63.txt
sudo docker exec invoke-pbx asterisk -rx "core show version" | tee ~/version-pbx-antes-c63.txt
```

**Comprobá:** `allow : (alaw|ulaw)` y `codec_prefs_outgoing_offer : prefer:pending, …`, como encontró el pedido el 17 de diciembre.

### B3. Migración

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0032_orden_de_codecs.sql` y termina con `accesos verificados`.

Ahora, lo que dejó la migración y lo que ve Asterisk de un puesto:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT codec_prefs_incoming_offer, allow, count(*) FROM asterisk.ps_endpoints GROUP BY 1, 2 ORDER BY 2"
PUESTO=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT id FROM asterisk.ps_endpoints ORDER BY id LIMIT 1")
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint $PUESTO" | grep -E "codec_prefs_incoming_offer|^ allow "
```

**Comprobá:**

1. Una línea por cada `allow` (`alaw,ulaw` y, si hay puestos con Opus, `opus,alaw,ulaw`), todas con `prefer: configured, operation: intersect, keep: all, transcode: allow`. Ninguna línea con la primera columna vacía.
2. Asterisk ya lee el valor nuevo del puesto, sin reiniciar: `codec_prefs_incoming_offer : prefer:configured, operation:intersect, keep:all, transcode:allow`.

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Se aplica en una transacción: si falló, se deshizo entera y todo sigue como antes. No sigas.
- Si el punto 2 sigue diciendo `prefer:pending`, Asterisk no está leyendo los puestos de la base: `sudo docker exec invoke-pbx asterisk -rx "realtime show pgsql status"` tiene que decir `Connected to invoke@127.0.0.1`.

**Volver atrás:** la migración no se deshace (regla 4). La columna no molesta a la versión anterior. Para devolver un puesto al valor por defecto de Asterisk, ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes D y E la vuelven a usar. La parte C va en otra terminal, en tu máquina.

---

## Parte C — Cloud Run: `ari`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. **Sin llamadas en curso.**

### C1. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usa solo la de `ari`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/ari --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1.

### C2. Actualizar `ari`

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
gcloud run services describe ari --region=$REGION --format='value(status.latestReadyRevisionName)' > ~/ari-antes-c63.txt
cat ~/ari-antes-c63.txt
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services describe ari --region=$REGION --format=json | grep -c INVOKE_TRUNK_FORMATOS
gcloud run services logs read ari --region=$REGION --limit=30
```

**Comprobá:**

- El `cat` muestra la revisión anterior: es la de «Volver atrás».
- El `update` termina sirviendo el 100 % del tráfico.
- El `grep -c` da `0`: la variable no está, y `ari` usa `alaw,ulaw`. Si da `1`, alguien la configuró: mirá su valor con `gcloud run services describe ari --region=$REGION --format=json | grep -A1 INVOKE_TRUNK_FORMATOS`. Tiene que empezar con `alaw`.
- Los logs muestran `conectado a ARI`. Los puestos reconectan solos.

**Si algo falla:** si `ari` no dice `conectado a ARI`, mirá los logs completos (`--limit=100`). El cambio de C63 no toca la conexión con ARI.

**Volver atrás:** «Volver atrás», al final, punto 1.

---

## Parte D — VM `pbx`: imagen nueva y reinicio

**Dónde:** la VM `pbx`, en la sesión de B. **Sin llamadas en curso:** desde el `restart`, el PBX está caído unos segundos y se cortan las patas de los puestos (los navegadores reconectan solos).

### D1. Guardar la imagen actual, construir la nueva y reiniciar

```bash
sudo docker tag invoke-pbx:actual invoke-pbx:antes-c63
cd /opt/invoke && sudo docker build -t invoke-pbx:actual infra/asterisk
sudo systemctl restart invoke-pbx
```

**Comprobá:** el `build` termina sin error. Si el `tag` dice que no existe `invoke-pbx:actual`, pará: la VM no está como dice `docs/despliegue.md`.

### D2. Comprobá

Esperá unos 15 segundos después del reinicio.

```bash
systemctl is-active invoke-sqlproxy invoke-pbx
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | grep -E "codec_prefs|^ allow "
sudo docker exec invoke-pbx asterisk -rx "realtime show pgsql status"
sudo docker exec invoke-pbx asterisk -rx "pjsip show contacts"
sudo docker logs --since 2m invoke-pbx 2>&1 | grep -c 'ERROR'
```

Lo que tiene que dar, en orden:

1. `active` dos veces.
2. `allow : (alaw|ulaw)`, igual que en B2, y `codec_prefs_outgoing_offer : prefer:configured, operation:union, keep:all, transcode:allow`. Lo demás de `codec_prefs` queda como en B2: el tronco no cambia nada de las entrantes.
3. `Connected to invoke@127.0.0.1, port 5432 …`.
4. El trunk en estado `Avail`.
5. `0`. Si no, mirá cuáles son con `sudo docker logs --since 2m invoke-pbx 2>&1 | grep ERROR`.

**Si algo falla:** si el PBX no arranca, `sudo docker logs --since 5m invoke-pbx` dice por qué. Volvé a la imagen anterior («Volver atrás», punto 2) y mirá la causa con calma.

---

## Parte E — Prueba en el cable

El pedido se verifica en el SDP, no leyendo la configuración. Se enciende el registro SIP solo mientras se prueba: deja mucho ruido.

### E1. La oferta al tronco, con una prueba de discado

**Dónde:** la VM `pbx` y el navegador, con el administrador.

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger on"
```

En **Administración → Telefonía**, en la fila **Celular**, **Probar** con `TELEFONO_DE_PRUEBA`. Atienda o no, en la VM:

```bash
sudo docker logs --since 2m invoke-pbx 2>&1 | grep -B2 -A8 "m=audio" | head -60
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger off"
```

**Comprobá:** el primer `m=audio` es el del INVITE que sale hacia el proveedor (`Transmitting SIP request` hacia la IP del tronco, con `s=Asterisk`) y dice `m=audio … RTP/AVP 8 0 101`, con `a=rtpmap:8 PCMA/8000` antes de `a=rtpmap:0 PCMU/8000`. Antes decía `0 8 101`. Lo que sigue es la respuesta del proveedor: anotá qué códec eligió.

### E2. Un puesto sin Opus no transcodifica

**Dónde:** el puesto del encuestador sin Opus, la consola del supervisor y la VM.

1. El encuestador entra al estudio de prueba en preview y llama al caso de prueba. Alguien del equipo atiende y la llamada queda conectada.
2. En la VM, con la llamada en curso:

```bash
sudo docker exec invoke-pbx asterisk -rx "core show channels concise" | cut -d'!' -f1
for c in $(sudo docker exec invoke-pbx asterisk -rx "core show channels concise" | cut -d'!' -f1 | grep -E '^PJSIP/'); do
  echo "== $c"; sudo docker exec invoke-pbx asterisk -rx "core show channel $c" | grep -E "NativeFormats|WriteFormat|ReadFormat|WriteTranscode|ReadTranscode"
done
```

**Comprobá:**

- La pata del tronco (`PJSIP/trunk-…`) y la del puesto (`PJSIP/p…`) dicen `NativeFormats: (alaw)`, `WriteFormat: alaw` y `ReadFormat: alaw`, y ninguna dice `Transcode: Yes`. Si la del tronco dice `(ulaw)`, el proveedor eligió ulaw aunque se le ofreció alaw primero: ver «Si algo falla».
- La tarjeta del encuestador en la consola dice el códec de su navegador (PCMA) sin «transcodifica», y arriba dice «Todos los puestos en G.711». Ojo: la consola marca solo la transcodificación por Opus. La de alaw contra ulaw, la que este pedido saca, no la ve: por eso se mira `core show channel`.

3. Repetí 1 y 2 en cada navegador que usa la sala (P-C63e), con el mismo encuestador.

### E3. Un puesto con Opus no cambia

Igual que E2, con el encuestador que tiene Opus habilitado.

**Comprobá:** la pata del puesto dice `(opus)` y la del tronco `(alaw)`: Asterisk transcodifica, como antes. La consola lo sigue marcando: la tarjeta dice «códec opus · transcodifica» y arriba se cuenta «1 en Opus · Asterisk transcodifica».

### E4. Un proveedor que solo habla ulaw

No se puede forzar desde acá: lo cubre el laboratorio (`scripts/laboratorio_codecs.py`, «un proveedor que solo habla PCMU conecta»). `union` y `keep: all` dejan ulaw en la oferta, y la lista de `ari` también lo lleva.

Al terminar, el encuestador de Opus vuelve a como estaba en **Administración → Usuarios**, si lo habilitaste para la prueba.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué. La migración que falló se deshizo entera. No sigas |
| C2: `ari` no conecta | Los logs de `ari`. C63 no cambia la conexión: es otra cosa. Volvé a la revisión anterior (punto 1) |
| D: el PBX no arranca | `sudo docker logs --since 5m invoke-pbx`. Volvé a la imagen anterior (punto 2) |
| E1: el INVITE sigue diciendo `0 8 101` | `ari` no quedó en la revisión nueva (C2), o `INVOKE_TRUNK_FORMATOS` empieza con `ulaw`. La configuración del tronco sola no lo cambia (DI-171) |
| E1: el proveedor contesta `488 Not Acceptable Here` | No acepta la oferta con alaw primero, aunque lleve ulaw. Volvé al orden anterior sin desplegar nada: `gcloud run services update ari --region=$REGION --update-env-vars=INVOKE_TRUNK_FORMATOS=ulaw,alaw` (reinicia `ari`, sin llamadas en curso) y avisá a desarrollo con el registro SIP |
| E2: el tronco queda en `(ulaw)` | El proveedor elige ulaw aunque se le ofrezca alaw primero (en la captura del pedido, Twilio contestaba con la lista entera). Es del lado del proveedor: guardá el registro SIP de E1 para el reclamo. Mientras tanto, Asterisk transcodifica alaw ↔ ulaw, como antes de C63 |
| E2: el puesto queda en `(ulaw)` | Ese navegador no ofrece PCMA. Anotá cuál es (P-C63e) y avisá a desarrollo. El audio anda: Asterisk transcodifica |
| E2: un puesto no tiene audio en un navegador | No es lo esperado: en laboratorio, la respuesta de los puestos es la misma que antes. Devolvé ese puesto al valor por defecto de Asterisk («Volver atrás», punto 3) y avisá a desarrollo |

## Volver atrás

La migración no se deshace. La columna queda: es aditiva, y la versión anterior no la nombra.

1. **`ari`.** En tu máquina, con la revisión de C2:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(cat ~/ari-antes-c63.txt)=100
   ```

   **Comprobá:** termina con la revisión anterior sirviendo el 100 % del tráfico, y la prueba de E1 vuelve a decir `0 8 101`. Para volver solo al orden anterior, sin cambiar de versión, alcanza con `INVOKE_TRUNK_FORMATOS=ulaw,alaw` («Si algo falla»).
2. **PBX.** En la VM:

   ```bash
   sudo docker tag invoke-pbx:antes-c63 invoke-pbx:actual
   sudo systemctl restart invoke-pbx
   sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c63.commit)
   ```

   **Comprobá:** `sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | grep codec_prefs_outgoing_offer` vuelve a decir `prefer:pending`. Corta llamadas, como D.
3. **Un puesto, al valor por defecto de Asterisk.** Solo si un puesto no tiene audio después de B (no pasó en laboratorio). En la VM, con el puesto (`p` y el número de participante):

   ```bash
   PUESTO=p12     # el del encuestador: p y su número de participante
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
     "UPDATE asterisk.ps_endpoints SET codec_prefs_incoming_offer = NULL WHERE id = '$PUESTO'"
   sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint $PUESTO" | grep codec_prefs_incoming_offer
   ```

   **Comprobá:** dice `prefer:pending`. Asterisk lo lee en la próxima llamada, sin reiniciar. La rotación de la clave al iniciar sesión no lo vuelve a poner.

Al terminar, `gcloud auth revoke --all` en la VM.
