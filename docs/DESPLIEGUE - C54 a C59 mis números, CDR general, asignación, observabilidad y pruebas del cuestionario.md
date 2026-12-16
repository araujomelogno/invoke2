# Desplegar C54 a C59: mis números, CDR general, asignación, observabilidad y pruebas del cuestionario — INVOKE 2

Dec 16, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md`. Los pasos se siguen en orden. El pedido trae seis cambios:

- **C54. Mis números.** El encuestador ve su rendimiento y cómo clasificó sus llamadas, desde el puesto.
- **C55. El detalle de llamadas de todo el sistema.** Solo administración.
- **C56. Marcar y desmarcar todos, y quitar saca del estudio.** En los encuestadores asignados a un estudio.
- **C57. Observabilidad.** Latido de cada servicio, salud del sistema, la pantalla de Observabilidad, la calidad del tronco, las alertas por correo y el panel de Cloud Monitoring.
- **C58. Simular y previsualizar con la guía.** En el editor de cuestionario.
- **C59. El link de prueba del cuestionario.** Compartir un borrador para que lo recorra alguien sin usuario.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión. Hay una excepción: el monitoreo de C57 se crea siempre con las partes D, F y G de esta guía.

La guía supone aplicado C34 a C53 (`docs/DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md`), es decir, la base en la migración `0028`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | La migración `0029`. Trae:<ul><li>C56: `asignar_caso` rechaza a un encuestador que ya no está asignado al estudio (los supervisores y administradores no lo necesitan), y la función que anuncia qué pasa al quitar.</li><li>C54: `mis_numeros` y `mis_llamadas`.</li><li>C55: `detalle_llamadas_sistema`, que solo responde a un administrador, y `invoke.descarga.estudio_id` admite nulo para los pedidos de todo el sistema.</li><li>C59: dos tablas, `link_prueba` y `entrevista_prueba`, aparte de casos, eventos y respuestas.</li><li>C57: `latido_servicio`, `calidad_tronco` (inmutable), `medicion_base` y las funciones `latir_servicio`, `salud_sistema`, `estado_base` y `medir_base`.</li></ul>No toca ningún caso, evento, respuesta ni cuota |
| Cloud Run | Las cuatro imágenes cambian. `ari`, `pacer`, `sala` y `descargas` laten en la base y abren sus conexiones con su nombre (`invoke-ari`, …). `ari` además mide la calidad del tronco (RTCP) y la guarda al terminar cada llamada; el `pacer` mide el tamaño de la base una vez por día; `descargas` arma el detalle de todo el sistema |
| Functions | Rutas nuevas:<ul><li>`/api/estacion/mis-numeros` (C54);</li><li>el detalle de todo el sistema (C55);</li><li>`/api/estudios/{id}/encuestadores/consecuencias` (C56);</li><li>`/api/salud/sistema`, pública, y `/api/observabilidad` (C57);</li><li>`/api/cuestionarios/{id}/guia-real` (C58);</li><li>los links de prueba y las rutas públicas `/api/prueba/…` (C59).</li></ul>Dos variables nuevas en `functions/.env.invoke-equipos`: `INVOKE_PANEL_MONITOREO_URL` e `INVOKE_DISCO_DB_GB` |
| Hosting | El puesto con **Mis números**; la consola con **Todo el sistema**; Administración con los botones de marcar, el aviso al quitar y **Observabilidad**; el editor con la guía simulada, la guía del caso en la vista previa y **Links de prueba**; y la página nueva `prueba.html` |
| Cloud Monitoring | Recursos nuevos, creados una sola vez:<ul><li>los canales de correo de `ALERTAS_CORREOS`;</li><li>la métrica basada en logs `ari_websocket_caido`;</li><li>la verificación de disponibilidad de `/api/salud/sistema`;</li><li>cuatro políticas de alerta;</li><li>el panel «INVOKE: infraestructura».</li></ul>Las definiciones están en `infra/monitoreo/` |

No cambia nada del PBX (la VM `pbx` solo baja la versión nueva del repositorio) ni de `web/js/config.js`.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: migrar a `0029` | No. Mientras migra (segundos), la base no acepta eventos y los puestos esperan | 10 minutos |
| C | Cloud Run: las cuatro imágenes | **Sí**: `ari` se reinicia y `sala` reconecta los puestos | 15 minutos |
| D | Monitoreo, primera mitad: correos, métrica, panel y variables | No | 10 minutos |
| E | Functions y Hosting | No | 10 minutos |
| F | Monitoreo, segunda mitad: verificación y alertas | No | 5 minutos |
| G | Probar cada alerta | **Sí**: G1 apaga Asterisk 6 minutos | 30 minutos |
| H | La calidad del tronco con una llamada real (R57.5a) | No | 10 minutos |
| I | Prueba de C54 a C59 | — | 45 minutos |

**Hacelo fuera del horario de sala.** La `0029` cambia cómo se asignan los casos (C56), C reinicia `ari` y `sala`, y G1 apaga Asterisk. Antes de la próxima jornada, todos los puestos tienen que recargar.

Las partes van en orden, con tres reglas:

- **B va antes que C y E.** Los servicios y las Functions nuevos usan las tablas y funciones de la `0029`. La `0029` anda con los servicios y las Functions viejos.
- **D va antes que E.** D anota en `functions/.env.$PROYECTO` las dos variables que E despliega.
- **F va después de C y E.** La verificación consulta `/api/salud/sistema`, que existe recién con E y da `ok` recién cuando los servicios de C laten. Creada antes, la alerta saltaría sola.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud` (con el componente `beta`), la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- **Los correos que reciben las alertas (P-C57b).** Una dirección (una lista de distribución, por ejemplo) o varias separadas por comas, sin espacios. Abajo se llama `ALERTAS_CORREOS`.
- Para la parte H, un teléfono de alguien de Equipos que atienda una llamada por el tronco.
- Para la parte I:
  - un usuario **administrador** y un **investigador**;
  - **un encuestador de prueba** (abajo, Ana) asignado a un **estudio de prueba** activo, con casos pendientes;
  - otro navegador, o una ventana privada, para entrar sin usuario al link de prueba.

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
ls web/js/config.js db/migrations/0029_numeros_sistema_asignacion_observabilidad_pruebas.sql web/prueba.html infra/monitoreo/panel.json
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los cuatro archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0029_numeros_sistema_asignacion_observabilidad_pruebas.sql && echo "la versión trae C54 a C59"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c54.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C54 a C59`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c54.commit)`.

### B2. Migración

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" | tee ~/casos-antes-c54.txt
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0029_numeros_sistema_asignacion_observabilidad_pruebas.sql` y termina con `accesos verificados`.

Ahora, lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.link_prueba" -c "SELECT count(*) FROM invoke.latido_servicio" -c "SELECT count(*) FROM invoke.calidad_tronco"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT has_table_privilege('invoke_app', 'invoke.latido_servicio', 'INSERT'), has_table_privilege('invoke_app', 'invoke.entrevista_prueba', 'INSERT')"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.salud_sistema()" -c "SELECT jsonb_array_length(invoke.estado_base() -> 'tablas')"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT pg_has_role(current_user, 'pg_read_all_stats', 'member')"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" | diff ~/casos-antes-c54.txt - && echo "los casos no cambiaron"
```

**Comprobá**, consulta por consulta:

1. `0`, `0` y `0`: las tablas nuevas existen, vacías.
2. `f|f`: la aplicación no escribe latidos ni entrevistas de prueba directo, solo por sus funciones (DI-158, DI-159).
3. `f` y `10`. La salud da `f` porque los servicios viejos no laten todavía: es lo esperado hasta la parte C. `estado_base` ve las tablas.
4. `t`: las funciones de la base ven las consultas de todos los servicios (R57.8). Si da `f`, ver «Si algo falla»: lo demás anda igual.
5. `los casos no cambiaron`, sin ninguna línea de `diff` antes.

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Se aplica en una transacción, así que se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B2.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si la consulta 4 da `f`, Cloud SQL no le dio a `postgres` el rol que lee la actividad de otros usuarios. Probá `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "GRANT pg_read_all_stats TO postgres"` y repetí la consulta. Si Cloud SQL no lo deja, seguí igual: la pantalla no va a mostrar las consultas largas.

**Volver atrás:** la migración no se deshace. Lo que agrega no cambia nada para la versión que sigue corriendo: ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes G y H la vuelven a usar. Las demás van en otra terminal, en tu máquina.

---

## Parte C — Cloud Run

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. **Sin llamadas en curso.**

### C1. Las imágenes

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usan las cuatro.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/ari --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1.

### C2. `ari`, `pacer` y `sala`

`gcloud run services update` cambia la imagen y conserva cuenta, red, secretos y variables. Las revisiones actuales quedan anotadas para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
for s in ari pacer sala; do
  gcloud run services describe $s --region=$REGION --format='value(status.latestReadyRevisionName)' > ~/$s-antes-c54.txt
done
cat ~/ari-antes-c54.txt ~/pacer-antes-c54.txt ~/sala-antes-c54.txt
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services update pacer --region=$REGION --image=$IMG/pacer:$ETIQUETA
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
gcloud run services logs read ari --region=$REGION --limit=30
```

**Comprobá:**

- El `cat` muestra tres líneas, las revisiones anteriores: son las de «Volver atrás».
- Cada `update` termina sirviendo el 100 % del tráfico.
- Los logs de `ari` muestran `conectado a ARI`. Los puestos reconectan solos.

Un minuto después, en la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT servicio, revision, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s, datos FROM invoke.latido_servicio ORDER BY servicio" -c \
  "SELECT invoke.salud_sistema()"
```

**Comprobá:** una línea de `ari`, una de `pacer` y una de `sala` (una por instancia), cada una con su revisión nueva y `hace_s` menor que 60. La de `ari` dice `"asterisk": true`. La salud da `t`.

**Si algo falla:**

- Si `ari` no dice `conectado a ARI`, ver «Si algo falla», al final.
- Si un servicio no aparece en `latido_servicio`, mirá sus logs: `gcloud run services logs read pacer --region=$REGION --limit=50`. Un `permission denied for function latir_servicio` es que la migración no terminó: repetí B2.

**Volver atrás:** «Volver atrás», al final, punto 1.

### C3. El trabajo `descargas`

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c54.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c54.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la VM, `latido_servicio` tiene ahora una línea de `descargas` con `"fase": "termino"` y `"resultado": "ok"`.

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c54.txt)`.

---

## Parte D — Monitoreo, primera mitad

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. Ninguno de estos recursos manda nada todavía: las alertas se crean en F.

### D1. Los correos de las alertas

Un canal de correo por dirección. Reemplazá el ejemplo por los correos de P-C57b, separados por comas y sin espacios.

```bash
source ~/invoke-despliegue.env
ALERTAS_CORREOS=alertas@equipos.com.uy
for c in $(echo $ALERTAS_CORREOS | tr ',' ' '); do
  gcloud beta monitoring channels create --type=email --display-name="INVOKE alertas $c" \
    --channel-labels=email_address=$c --format='value(name)'
done
gcloud beta monitoring channels list --filter='displayName:"INVOKE alertas"' --format='value(displayName)'
```

**Comprobá:** el `list` muestra una línea `INVOKE alertas …` por cada correo, una sola vez cada uno.

**Si algo falla:** si pide instalar el componente `beta`, aceptá y repetí. Si un correo quedó dos veces (por repetir el paso), borrá uno con `gcloud beta monitoring channels delete` y el nombre que da `gcloud beta monitoring channels list --filter='displayName:"INVOKE alertas"' --format='value(name,displayName)'`.

### D2. La métrica de «WebSocket ARI caído»

```bash
source ~/invoke-despliegue.env
gcloud logging metrics create ari_websocket_caido --config-from-file=infra/monitoreo/metrica-ari-caido.yaml
gcloud logging metrics describe ari_websocket_caido --format='value(filter)'
```

**Comprobá:** el `describe` muestra el filtro, con `service_name="ari"` y `textPayload:"WebSocket ARI caído"`.

### D3. El panel «INVOKE: infraestructura»

```bash
source ~/invoke-despliegue.env
sed "s|__PROYECTO__|$PROYECTO|g" infra/monitoreo/panel.json > /tmp/invoke-panel.json
gcloud monitoring dashboards create --config-from-file=/tmp/invoke-panel.json --format='value(name)'
PANEL=$(gcloud monitoring dashboards list --filter='displayName="INVOKE: infraestructura"' --format='value(name)' | head -1)
echo "https://console.cloud.google.com/monitoring/dashboards/builder/${PANEL##*/}?project=$PROYECTO"
```

**Comprobá:** imprime un enlace. Abrilo: es el panel «INVOKE: infraestructura», con las VM, Cloud Run y Cloud SQL. El gráfico de memoria de las VM puede quedar vacío si no tienen el agente de operaciones; lo demás tiene datos.

### D4. Las variables de Functions

El enlace del panel, para el botón **Infraestructura en Google Cloud**, y el tamaño del disco de Cloud SQL, para calcular el uso y los días hasta el 80 %.

```bash
source ~/invoke-despliegue.env
PANEL=$(gcloud monitoring dashboards list --filter='displayName="INVOKE: infraestructura"' --format='value(name)' | head -1)
DISCO=$(gcloud sql instances describe invoke --format='value(settings.dataDiskSizeGb)')
grep -q '^INVOKE_PANEL_MONITOREO_URL=' functions/.env.$PROYECTO \
  || echo "INVOKE_PANEL_MONITOREO_URL=https://console.cloud.google.com/monitoring/dashboards/builder/${PANEL##*/}?project=$PROYECTO" >> functions/.env.$PROYECTO
grep -q '^INVOKE_DISCO_DB_GB=' functions/.env.$PROYECTO || echo "INVOKE_DISCO_DB_GB=$DISCO" >> functions/.env.$PROYECTO
grep -E '^INVOKE_(PANEL_MONITOREO_URL|DISCO_DB_GB)=' functions/.env.$PROYECTO
```

**Comprobá:** imprime las dos líneas: el enlace de D3 y el tamaño del disco en GB (por ejemplo `INVOKE_DISCO_DB_GB=10`). Si Cloud SQL tiene el aumento automático de disco, el número queda viejo cuando el disco crece: actualizalo a mano y volvé a desplegar Functions.

---

## Parte E — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### E1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### E2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
curl -s -w " %{http_code}\n" https://$PROYECTO.web.app/api/salud/sistema
for ruta in observabilidad estacion/mis-numeros cuestionarios/1/guia-real estudios/1/links-prueba; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -o /dev/null -w "prueba/abrir %{http_code}\n" -X POST -H 'Content-Type: application/json' \
  -d '{"token": "nada"}' https://$PROYECTO.web.app/api/prueba/abrir
curl -s -o /dev/null -w "prueba.html %{http_code}\n" https://$PROYECTO.web.app/prueba.html
for js in observabilidad.js:htmlObservabilidad prueba-reglas.js:tokenDeHash mis-numeros-reglas.js:rangoAtajo asignacion.js:cuentasMarcar guia-simulada.js:htmlSelectorGuia; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `ok 200`: los servicios laten y `ari` tiene a Asterisk. Si da `degradado 503`, ver «Si algo falla».
3. Cuatro líneas con `401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
4. `prueba/abrir 404`: la ruta pública existe y rechaza un token que no es de ningún link.
5. `prueba.html 200`.
6. Cinco números mayores que `0`: la pantalla de Observabilidad, la página de prueba, Mis números, la asignación y la guía simulada están publicadas.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a supervisión, administración e investigación que recarguen sus pantallas.

**Si algo falla:**

- Si alguna ruta da `404`, Functions no se desplegó: `bash scripts/desplegar_web.sh functions`.
- Si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o `bash scripts/desplegar_web.sh hosting`.

---

## Parte F — Monitoreo, segunda mitad

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. Antes, `/api/salud/sistema` tiene que dar `ok 200` (E2, punto 2).

### F1. La verificación de disponibilidad

Cada minuto, desde varias regiones, Cloud Monitoring pide `/api/salud/sistema` y espera un `200` con `ok`.

```bash
source ~/invoke-despliegue.env
gcloud monitoring uptime create "INVOKE salud del sistema" --resource-type=uptime-url \
  --resource-labels=host=$PROYECTO.web.app,project_id=$PROYECTO \
  --protocol=https --path=/api/salud/sistema --period=1 --timeout=10 --validate-ssl=true \
  --status-codes=200 --matcher-content=ok
gcloud monitoring uptime list-configs --filter='displayName="INVOKE salud del sistema"' --format='value(name)'
```

**Comprobá:** el `list-configs` muestra una línea, `projects/…/uptimeCheckConfigs/…`. En la consola, **Monitoring → Verificaciones de disponibilidad**, la verificación queda en verde a los pocos minutos.

### F2. Las alertas

Cada archivo de `infra/monitoreo/` lleva marcas que se reemplazan antes de crearlo: el proyecto, la verificación de F1 y el enlace a la pantalla. Las alertas llegan a los canales de D1.

```bash
source ~/invoke-despliegue.env
CHECK=$(gcloud monitoring uptime list-configs --filter='displayName="INVOKE salud del sistema"' --format='value(name)' | head -1)
CANALES=$(gcloud beta monitoring channels list --filter='displayName:"INVOKE alertas"' --format='value(name)' | paste -sd, -)
for a in sistema-degradado ari-desconectado base-llena vm-caida; do
  sed -e "s|__PROYECTO__|$PROYECTO|g" -e "s|__CHECK_ID__|${CHECK##*/}|g" \
    -e "s|__URL_OBS__|https://$PROYECTO.web.app/admin.html|g" infra/monitoreo/alerta-$a.json > /tmp/invoke-alerta-$a.json
  gcloud monitoring policies create --policy-from-file=/tmp/invoke-alerta-$a.json --notification-channels=$CANALES --format='value(displayName)'
done
gcloud monitoring policies list --filter='displayName:"INVOKE:"' --format='value(displayName,enabled)'
```

**Comprobá:** el `list` muestra las cuatro, cada una con `True`: `INVOKE: sistema degradado`, `INVOKE: ari se desconecta de Asterisk`, `INVOKE: base casi llena` e `INVOKE: VM pbx o turn caída`. Ninguna está disparada: en **Monitoring → Alertas**, «Incidentes» está vacío.

**Si algo falla:** si una sola falla, el mensaje dice por qué; corregí y creala de nuevo con su archivo de `/tmp`. Si repetiste el bloque entero, quedaron alertas dobles: borrá las de más con `gcloud monitoring policies delete` y su nombre (`gcloud monitoring policies list --filter='displayName:"INVOKE:"' --format='value(name,displayName)'`).

---

## Parte G — Probar cada alerta

**Fuera del horario de sala**: G1 apaga Asterisk 6 minutos. Cada alerta tiene que llegar por correo con su nombre y el enlace a la pantalla, y cerrarse sola cuando vuelve todo.

### G1. Asterisk caído: «ari se desconecta» y «sistema degradado»

**Dónde:** la terminal de la VM `pbx`.

```bash
sudo systemctl stop invoke-pbx
date
```

Esperá **6 minutos**. Mientras tanto, en tu máquina:

```bash
source ~/invoke-despliegue.env
curl -s -w " %{http_code}\n" https://$PROYECTO.web.app/api/salud/sistema
gcloud run services logs read ari --region=$REGION --limit=5
```

**Comprobá**, en tu máquina:

- La salud da `degradado 503`.
- Los logs de `ari` repiten `WebSocket ARI caído; reintento en 2 s`.
- Llegan dos correos: «INVOKE: ari se desconecta de Asterisk» (a los pocos minutos) e «INVOKE: sistema degradado» (unos 3 minutos después de apagar).
- En **Administración → Observabilidad**, el semáforo general está en rojo y dice `ari: sin conexión con Asterisk`.

Después, en la VM:

```bash
sudo systemctl start invoke-pbx
sudo systemctl status invoke-pbx --no-pager | head -5
```

**Comprobá:** `active (running)`. En uno o dos minutos los logs de `ari` dicen `conectado a ARI`, la salud vuelve a `ok 200` y la pantalla a verde. Las dos alertas se cierran solas y llega un correo de cierre de cada una.

### G2. La VM `turn` apagada

**Dónde:** tu máquina. Sin la VM `turn`, los puestos detrás de redes cerradas no tienen audio: fuera de horario no afecta a nadie.

```bash
source ~/invoke-despliegue.env
gcloud compute instances stop turn --zone=$ZONA
date
```

Esperá **7 minutos**.

**Comprobá:** llega «INVOKE: VM pbx o turn caída». Después:

```bash
source ~/invoke-despliegue.env
gcloud compute instances start turn --zone=$ZONA
gcloud compute instances describe turn --zone=$ZONA --format='value(status)'
```

**Comprobá:** `RUNNING`. La alerta se cierra sola a los pocos minutos.

### G3. «Base casi llena», con una copia de prueba

No hay que llenar el disco: se crea una copia de la alerta con umbral 0, que salta enseguida, y se borra.

```bash
source ~/invoke-despliegue.env
CANALES=$(gcloud beta monitoring channels list --filter='displayName:"INVOKE alertas"' --format='value(name)' | paste -sd, -)
sed -e "s|__PROYECTO__|$PROYECTO|g" -e "s|__URL_OBS__|https://$PROYECTO.web.app/admin.html|g" \
  -e 's|"thresholdValue": 0.8|"thresholdValue": 0|' -e 's|INVOKE: base casi llena|INVOKE: prueba de base casi llena|' \
  infra/monitoreo/alerta-base-llena.json > /tmp/invoke-alerta-prueba.json
gcloud monitoring policies create --policy-from-file=/tmp/invoke-alerta-prueba.json --notification-channels=$CANALES --format='value(name)'
```

Esperá **10 minutos**.

**Comprobá:** llega «INVOKE: prueba de base casi llena». Eso prueba la métrica del disco y los correos. Después, borrá la copia:

```bash
source ~/invoke-despliegue.env
PRUEBA=$(gcloud monitoring policies list --filter='displayName="INVOKE: prueba de base casi llena"' --format='value(name)')
gcloud monitoring policies delete $PRUEBA --quiet
gcloud monitoring policies list --filter='displayName:"INVOKE:"' --format='value(displayName)'
```

**Comprobá:** quedan las cuatro de F2, sin la de prueba.

**Si algo falla:** si no llega ningún correo en G1 a G3, mirá la carpeta de spam y que la dirección de D1 esté bien escrita (`gcloud beta monitoring channels describe`). Un correo que nunca llega se cambia borrando su canal y repitiendo D1 para esa dirección, y después agregando el canal nuevo a cada alerta en la consola.

---

## Parte H — La calidad del tronco con una llamada real (R57.5a)

`ari` mide el tramo PBX ↔ proveedor con las estadísticas RTCP que Asterisk da por ARI. Lo que llega con el proveedor real se valida acá (DI-162): las unidades, los campos y si el proveedor manda RTCP (P-C57d).

1. Con Ana, desde el puesto, llamá al teléfono de Equipos por el tronco. Hablen al menos **un minuto**. Que **corte el que atiende**, no Ana.
2. Clasificá la llamada.
3. En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT llamada_id, muestras, rx_jitter_ms, rx_perdida_pct, rtt_ms, tx_jitter_ms, tx_perdida_pct, tomada_en FROM invoke.calidad_tronco ORDER BY tomada_en DESC LIMIT 3"
```

**Comprobá:**

- Hay una fila de esa llamada, con `muestras` alrededor de 6 por minuto hablado. Que haya cortado el que atiende no la pierde.
- `rx_jitter_ms` entre 0 y unos 50, y `rx_perdida_pct` entre 0 y unos pocos puntos. Un jitter de miles, o siempre `0.0x`, es que las unidades no son las supuestas.
- `rtt_ms`, `tx_jitter_ms` y `tx_perdida_pct`:
  - **con números**: el proveedor manda RTCP;
  - **vacíos**: no manda. La pantalla dice «sin dato» y solo se mide la recepción. Es la pregunta P-C57d, para Equipos con el proveedor.

**Anotá el resultado** en `docs/decisiones.md`, en DI-162 (pasa de «Pendiente de R57.5a» a «Tomada», con lo que se vio), en un PR aparte. Si las unidades no son las supuestas, pasáselo a desarrollo: se corrige `services/ari/tronco.py`.

**Si algo falla:** si no hay ninguna fila, mirá los logs de `ari` (`gcloud run services logs read ari --region=$REGION --limit=50`). Una línea `medición del tronco falló` trae el error de ARI y dice qué devolvió Asterisk.

---

## Parte I — Prueba

**Dónde:** el navegador, con los usuarios de «Antes de empezar».

### C54. Mis números

1. Ana entra al puesto. En la elección de estudio, **Mis números**: ve el cuadro de hoy con sus completas, horas y completas por hora, y las dos tablas de llamadas.
2. Con un caso abierto, el botón **Mis números** de la barra está apagado y dice por qué.
3. **Excel** baja el mismo cuadro.

### C55. El detalle de todo el sistema

4. El administrador, en **Supervisión → Detalle de llamadas**, tilda **Todo el sistema**, elige el rango de hoy y baja el archivo: `detalle-sistema-AAAAMMDD-AAAAMMDD-America_Montevideo.csv`, con la columna `tipo`.
5. Un supervisor no ve la casilla.

### C56. Asignación

6. En **Administración → Estudios → (el de prueba) → Parámetros → Encuestadores asignados**, el contador dice «N de M asignados». Con una búsqueda, **Marcar todos (N)** tilda solo a los que se ven.
7. Con Ana en sesión en el estudio, destildala y **Guardar**: el aviso dice que hay 1 trabajando en el estudio. Confirmá. El puesto de Ana vuelve a la elección de estudio («Te quitaron de este estudio»). Volvé a asignarla.

### C57. Observabilidad

8. El administrador abre **Administración → Observabilidad**: los cuatro bloques en verde (o gris donde no hay datos), los cuatro servicios con su revisión y, en **Base**, conexiones de `invoke-api`, `invoke-ari`, `invoke-pacer` e `invoke-sala`.
9. **Infraestructura en Google Cloud** abre el panel de D3.
10. Un supervisor no ve **Observabilidad**, y la ruta le da 403.

### C58. Simular con la guía

11. El investigador abre el editor del estudio de prueba → **Simular**: el cuadro **Guía simulada** tiene las propiedades que usa el cuestionario. **Copiar de la guía del estudio** llena el cuadro; simulá 200 entrevistas: el informe muestra la guía usada.
12. En la vista previa, **Guía del caso** cambia el recorrido según el valor elegido.

### C59. Links de prueba

13. En el editor, **Links de prueba → Nuevo link**. Copiá el link (se muestra una sola vez).
14. En otro navegador, sin usuario, abrí el link: la página dice el estudio, la fecha y la revisión. **Empezar**, contestá dos pantallas y recargá: sigue donde estaba.
15. De vuelta en el editor, el link muestra la entrevista. **Revocar**: en el otro navegador, la página dice que el link fue revocado.
16. En la VM, nada entró a los hechos del estudio:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.entrevista_prueba" -c \
  "SELECT count(*) FROM invoke.evento WHERE ocurrido_en > now() - interval '30 minutes' AND tipo LIKE 'entrevista%'"
```

**Comprobá:** el primer número es `1` (o las que hayas hecho) y el segundo `0`.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: la migración falla | El mensaje dice por qué. Se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B2 |
| B2: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| C2: los logs de `ari` no dicen `conectado a ARI` | Asterisk no está arriba: en la VM, `sudo systemctl status invoke-pbx`. Si está arriba, el `ari` nuevo no llega: volvé atrás `ari` (punto 1 de «Volver atrás») y pasáselo a desarrollo |
| C2: `latido_servicio` no tiene un servicio | Logs de ese servicio. `permission denied for function latir_servicio`: la migración no terminó (B2). Sin errores: el servicio quedó en la imagen vieja (`gcloud run services describe … --format='value(spec.template.spec.containers[0].image)'`) |
| E2: `/api/salud/sistema` da `degradado 503` | Abrí **Observabilidad**: dice qué servicio no late o si `ari` no tiene a Asterisk. Mientras dé `503`, no hagas F |
| E2: alguna ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| F2: «sistema degradado» salta apenas se crea | La verificación todavía no daba `ok` (F se hizo antes que C o E, o algún servicio no late). Arreglá la causa: la alerta se cierra sola |
| G: no llega ningún correo | Spam, la dirección de D1 o el canal sin verificar. Mirá **Monitoring → Alertas**: si el incidente está abierto, el problema es el correo, no la alerta |
| «VM caída» salta al apagar el PBX a propósito (`docs/apagar-y-prender.md`) | Es lo esperado: avisa que la VM no responde. Para evitarlo, en **Monitoring → Alertas** se puede pausar la alerta (posponer) mientras está apagado |
| **Observabilidad**: en **Base** solo aparece `invoke-api`, o `(sin nombre)` | Los servicios siguen con la imagen vieja (C2), o son conexiones de otras herramientas (psql, Cloud SQL Studio) |
| **Observabilidad**: «Días para el 80 %» dice «—» | Hace falta más de un día de mediciones (el `pacer` mide una vez por día), o la base no crece, o falta `INVOKE_DISCO_DB_GB` (D4) |
| **Observabilidad**: el tronco siempre «sin dato» en RTT y transmisión | El proveedor no manda RTCP (P-C57d, parte H). La recepción se mide igual |
| **Infraestructura en Google Cloud** abre una página vacía | El formato del enlace de la consola cambió: abrí **Monitoring → Paneles → INVOKE: infraestructura**, copiá su dirección en `INVOKE_PANEL_MONITOREO_URL` y volvé a desplegar Functions |
| I7: a Ana no la saca del estudio | El puesto no recargó (E2). La base igual le rechaza el próximo caso: `no está asignado al estudio` |
| I14: el link dice «no existe» | Se copió incompleto. El link se ve una sola vez: creá otro, o **Duplicar** |

## Volver atrás

Las migraciones no se deshacen. Lo que agrega la `0029` no cambia nada para la versión anterior, salvo una cosa: `asignar_caso` rechaza a un encuestador que no está asignado al estudio. Con la versión anterior, eso pasa a verse como un error genérico en el puesto, en lugar de «Te quitaron de este estudio».

1. **`ari`, `pacer` y `sala`.** En tu máquina, con las revisiones de C2:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(cat ~/ari-antes-c54.txt)=100
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-c54.txt)=100
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(cat ~/sala-antes-c54.txt)=100
   ```

   **Comprobá:** cada uno termina con la revisión anterior sirviendo el 100 % del tráfico. Los servicios viejos no laten: `/api/salud/sistema` da `degradado` y la alerta salta. Si vas a quedarte con la versión anterior, deshabilitá las alertas (punto 4).
2. **El trabajo `descargas`.** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c54.txt)`.
3. **Functions y Hosting.** Hosting: consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Functions, en tu máquina, con el commit anterior (las dos variables de D4 pueden quedar: la versión anterior no las lee):

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

4. **El monitoreo.** Si no se va a usar, en tu máquina:

   ```bash
   source ~/invoke-despliegue.env
   for p in $(gcloud monitoring policies list --filter='displayName:"INVOKE:"' --format='value(name)'); do gcloud monitoring policies delete $p --quiet; done
   for u in $(gcloud monitoring uptime list-configs --filter='displayName="INVOKE salud del sistema"' --format='value(name)'); do gcloud monitoring uptime delete $u --quiet; done
   gcloud logging metrics delete ari_websocket_caido --quiet
   for d in $(gcloud monitoring dashboards list --filter='displayName="INVOKE: infraestructura"' --format='value(name)'); do gcloud monitoring dashboards delete $d --quiet; done
   for c in $(gcloud beta monitoring channels list --filter='displayName:"INVOKE alertas"' --format='value(name)'); do gcloud beta monitoring channels delete $c --quiet; done
   ```

   **Comprobá:** `gcloud monitoring policies list --filter='displayName:"INVOKE:"'` no muestra nada.
5. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c54.commit)`.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: a un encuestador que se quitó del estudio no se le asignan casos, y el detalle de todo el sistema solo lo puede leer un administrador. Lo que se pierde: **Mis números**, **Todo el sistema** en el detalle, el aviso al quitar, **Observabilidad**, la medición del tronco, la guía simulada y los links de prueba (los links creados dejan de abrir, y sus entrevistas quedan en la base).
