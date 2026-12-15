# Desplegar C17 a C20: números cortos, reservas de casos, desactivación y descarga — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con el pedido `specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`: **C17, los tipos de número discables** (DI-83 a DI-90), **C19, desactivar usuarios y estudios** (DI-91 a DI-95), **C18, las reservas de casos** (DI-96 a DI-100) **y la asignación del supervisor** (DI-101 a DI-106), y **C20, la descarga de grabaciones** (DI-107 a DI-113). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado C11 a C16 (`docs/DESPLIEGUE - C11 clasificar sin llamada pierde el intento.md`), es decir, la base en la migración `0020`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

### C17. Tipos de número discables

Hasta esta versión, solo se podían discar ocho dígitos que empiezan con 2, 4 o 9, con la cadena de `INVOKE_TRUNK`. Desde esta versión, qué se disca lo dice una tabla de **tipos de número** que se administra desde la web, y hay una lista de **números que nunca se discan**.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0021`: las tablas `invoke.tipo_numero` (fijo, celular, gratuito 0800/0805, tarifado 0900 a 0908, corto de 3 o 4 dígitos), `invoke.numero_prohibido` (empieza con el 911) y su historial con autor (`invoke.telefonia_cambio`, que la aplicación solo lee). La base arma la cadena de discado con la plantilla del tipo y la guarda en el evento de la llamada; rechaza toda originación hacia un número prohibido o sin tipo, y que el discador automático origine un tipo que no tiene permitido. La normalización quita el `598` cuando lo que queda es un número de algún tipo (`+598 1930` → `1930`) |
| Cloud Run `ari` | Disca la cadena que trae el comando (la de la plantilla). `INVOKE_TRUNK` queda solo para un comando encolado antes de la migración. Ejecuta la prueba de discado de administración |
| Functions | Rutas de administración `/api/telefonia` (tipos, plantillas, lista de prohibidos, historial) y `POST /api/telefonia/probar`. El puesto disca a mano cualquier tipo; un intento hacia un prohibido responde 409 y queda como hecho (`discado_prohibido`) con quién fue. La carga de guía acepta los tipos que se cargan en la guía, con el formato en palabras armado desde la tabla |
| Hosting | Administración → **Telefonía** (solo administrador). En el puesto, «Este número no se puede discar» para un prohibido, y el teclado acepta números cortos |

Los teléfonos ya cargados no cambian de valor: la normalización nueva da lo mismo que la vieja para todo número que ya se podía discar, y B3 cuenta los que serían distintos (debería dar cero).

**El riesgo no es de código** (pregunta abierta P-C17). Twilio pide E.164 y es probable que rechace un corto uruguayo (`PJSIP/1930@trunk`). Si es así, el sistema disca bien y la llamada termina en fallo, que se clasifica como cualquier otro. No se pudo probar contra el tronco desde el laboratorio: lo prueba el punto 4 de la parte F con la **prueba de discado**. Hasta tener ese resultado, no se le promete a un cliente discar cortos ni 0800.

### C19. Desactivar usuarios y estudios

Desactivar un usuario y pausar o cerrar un estudio ya existían. Esta versión les agrega las consecuencias.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0022`. La reserva de un encuestador se libera con un hecho nuevo, `reserva_liberada`, con motivo. Desactivar un usuario deja el hecho `usuario_desactivado` (reactivarlo, `usuario_reactivado`) con quién lo hizo, y libera todas sus reservas. Sacar a un encuestador de un estudio libera las suyas en ese estudio. A un usuario desactivado no se lo puede asignar a un estudio. Cerrar un estudio libera sus reservas; pausarlo no. El discador automático toma el estudio con un bloqueo al reservar casos, así que después de una pausa no sale ninguna llamada nueva |
| Functions | Desactivar a un usuario le cierra la sesión con el mecanismo de C16: corta la llamada, devuelve el caso a la cola y le avisa al puesto. Pausar o cerrar un estudio saca de él a los encuestadores que no están en llamada; los que están en llamada la terminan, la clasifican y recién ahí salen. Ruta nueva `GET /api/usuarios/{uid}/consecuencias` para la advertencia |
| Hosting | Usuarios: por defecto solo los activos. Estudios: por defecto los no cerrados. En «Encuestadores asignados», un desactivado aparece atenuado con la marca «inactivo» y no se puede tildar. Antes de desactivar, la advertencia dice qué se va a cerrar. Antes de pausar o cerrar, una confirmación. En el puesto: «El estudio se pausó», «El estudio se cerró» y «Tu usuario fue desactivado» |

Los reportes, el tablero y las grabaciones siguen mostrando a los usuarios desactivados: la historia no cambia.

### C18. Reservas de casos y asignación del supervisor

Hasta ahora, «Que la retome yo» dejaba el caso a nombre del encuestador solo durante la ventana de la agenda, y una agenda general cercana le ganaba a una personal. Desde esta versión el caso queda **reservado**, y el supervisor puede reservarlo para alguien desde la sala.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0023`. Reservar es un hecho, `caso_reservado`, con origen (`agenda_propia` o `supervisor`), quién y hasta cuándo. La reserva es exclusiva hasta el **cierre del día de operación** en que vence la ventana: el final de la última franja del estudio. Nadie más recibe ese caso: ni el asignador, ni el discador automático, ni una llamada a mano; lo impide la base. El asignador da primero las reservas propias y después las agendas generales. Una reserva vencida se libera con motivo `vencida` y el caso queda en el pool como agenda general vencida. Un «no contesta» no pierde la reserva; cerrar el caso o reagendarlo para cualquiera la libera. **Las agendas personales que existen se convierten en reservas**, y las de usuarios ya desactivados se liberan enseguida |
| Base | Migración `0024`. `reservar_caso` reserva un caso para un encuestador con origen `supervisor` y una nota corta (hasta 200 caracteres); si estaba reservado para otro, deja antes su liberación (reasignar son dos hechos). `liberar_reserva` libera una vez aunque dos supervisores lo pidan a la vez. La base no deja asignar un caso cerrado, sin un teléfono que se pueda llamar o abierto por otro encuestador. Un caso asignado por el supervisor no espera el reintento, pero sí la ventana de su agenda, si tiene |
| Cloud Run `pacer` | Cada 30 s, con los cierres de sesión, libera las reservas vencidas de todos los estudios (el asignador también lo hace antes de elegir) |
| Functions | Rutas nuevas de la sala: buscar un caso (por teléfono escrito como sea, número o identificador), encuestadores del estudio, listado de agendas, asignar y liberar. Y en el puesto: «tus agendas de hoy». La ficha del caso trae la nota del supervisor |
| Hosting | En power y predictivo, el puesto pide caso al quedar disponible, al terminar uno y cada minuto mientras espera: una reserva, una agenda o una abandonada previa le llega **en preview**, con **Llamar**. En la consola de supervisión, la vista nueva **Agendas y asignación**: buscar y asignar, el listado de agendas con filtros, reasignar y liberar por fila o en bloque, y las huérfanas resaltadas. En el puesto, el contador «Tus agendas de hoy: N · próxima HH:MM» y la nota en la ficha |

### C20. Descarga de grabaciones

La supervisión pide desde la sala las grabaciones de un estudio con un filtro, un trabajo aparte arma los ZIP y se bajan durante 24 horas.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0025`. Qué llamadas entran en un pedido (`llamadas_para_descarga`: las de encuesta conectadas del estudio, con los filtros de fecha, disposiciones, encuestador, número llamado, número original y caso) y su resumen. La cola de pedidos (`invoke.descarga`), que la aplicación solo lee: la escriben funciones que validan quién puede, que el pedido tenga grabaciones y que el enlace sea de quien lo pidió y no haya vencido. Pedir, reintentar, quedar listo, fallar y cada enlace generado son hechos nuevos en el log |
| Cloud Storage | Un bucket nuevo, `$PROYECTO-descargas`, con una regla de ciclo de vida que borra los ZIP al día. `invoke-run` pasa a poder **leer** el bucket de grabaciones (hasta ahora solo subía) |
| Cloud Run | Un **trabajo** nuevo (Cloud Run Job, no un servicio), `descargas`, con ffmpeg: arma los ZIP. No queda nada corriendo: lo lanza la API al pedir y termina cuando vacía la cola |
| Functions | Rutas nuevas de la sala: opciones del pedido, resumen, pedir, «Mis descargas», reintentar y el enlace firmado. Una variable nueva, `DESCARGAS_JOB`, con el nombre del trabajo a lanzar |
| Hosting | En la consola de supervisión, la vista nueva **Descargar grabaciones**, y el botón **Grabaciones…** en la búsqueda de casos de **Agendas y asignación** |

**No cambia, en todo el pedido:** el PBX (`infra/asterisk`), el servicio `sala`, los secretos ni `web/js/config.js`. Las grabaciones no se tocan: el trabajo `descargas` solo las lee.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva y la plantilla que usa hoy `ari` | No | 3 minutos |
| B | VM `pbx`: contar las agendas personales, migrar de `0021` a `0025`, copiar la plantilla a los tipos y completar los números que nunca se discan | No las corta, pero mientras migra (unos segundos, más cuanto más grande es el log de eventos) la base no acepta eventos: los puestos esperan | 15 minutos |
| C | Bucket de descargas y permisos | No | 5 minutos |
| D | Imágenes; `ari`, `pacer` y el trabajo `descargas` | **Sí, si hay llamadas en curso**: `ari` se reinicia. Hacelo sin llamadas. Los puestos reconectan el audio solos | 20 minutos (la construcción) |
| E | Functions y Hosting | No | 10 minutos |
| F | Prueba de cada parte | — | 1 hora |

**Hacelo fuera del horario de campo.** `ari` se reinicia, y la `0023` cambia `asignar_caso`, que es el corazón del sistema, y toma el log de eventos y la proyección de casos mientras corre.

El orden importa: la base primero (`ari` nuevo lee la cadena que pone la `0021`; el `pacer` nuevo llama a `vencer_reservas`, de la `0023`), después `ari` (antes que Functions: así ningún corto sale con `INVOKE_TRUNK`) y el `pacer`, y al final Functions y Hosting. Entre B y E la versión vieja sigue andando: las migraciones son compatibles con ella (los detalles, en cada paso).

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- **La lista de números de emergencia y de servicio que nunca se discan** (pregunta abierta P-C17b). La migración solo trae el 911. Equipos completa los demás en B5: decidilo antes de empezar.
- Para la parte F:
  - un **administrador** y un **supervisor**;
  - **dos encuestadores de prueba** (abajo, Ana y Bruno) asignados a un **estudio de prueba** activo en preview, con al menos dos casos pendientes que tengan un teléfono que atienda alguien de Equipos. A Bruno lo vas a desactivar y reactivar, y el estudio lo vas a pausar: no uses un estudio real en campo;
  - un celular tuyo a mano para la prueba de discado;
  - un estudio con al menos una llamada conectada **de hoy** cuya grabación ya esté en el bucket (`gcloud storage ls gs://$PROYECTO-grabaciones/**` la lista). Puede ser el de prueba, después de los puntos de C18.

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
ls web/js/config.js db/migrations/0021_tipos_de_numero.sql db/migrations/0025_descarga_de_grabaciones.sql infra/cloudrun/Dockerfile.descargas
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los cuatro archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

### A2. La plantilla que usa hoy `ari`

Desde esta versión, la cadena de discado sale de la plantilla de cada tipo, no de `INVOKE_TRUNK`. Los tipos vienen con `PJSIP/+598{numero}@trunk` para fijos y celulares: si `ari` usa otra, hay que copiarla antes de desplegarlo (B4).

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0025_descarga_de_grabaciones.sql && echo "la versión trae C17 a C20"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c17.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C17 a C20`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

### B2. Contar las agendas personales antes de migrar

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`. Son los números que la `0023` tiene que convertir, sin perder ninguna: todas las agendas personales de casos abiertos y, de esas, las de usuarios que ya estaban desactivados (se liberan).

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*), count(*) FILTER (WHERE NOT u.activo) FROM invoke.caso_estado ce LEFT JOIN invoke.participante p ON p.id = ce.agenda_participante LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid WHERE ce.agenda_participante IS NOT NULL AND ce.estado <> 'cerrado'" | tee ~/agendas-personales-antes-c18.txt
```

**Comprobá:** imprime dos números separados por `|` (pueden ser `0|0`), y quedan guardados en `~/agendas-personales-antes-c18.txt`.

### B3. Migración

Una sola corrida aplica las cinco migraciones, `0021` a `0025`, cada una en su transacción.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:**

- La salida incluye, en orden, `aplicada 0021_tipos_de_numero.sql`, `aplicada 0022_desactivar_usuarios_y_estudios.sql`, `aplicada 0023_reservas_de_casos.sql`, `aplicada 0024_asignacion_del_supervisor.sql` y `aplicada 0025_descarga_de_grabaciones.sql`, y termina con `accesos verificados`.
- Entre ellas, una línea `NOTICE: 0023: N agendas personales pasaron a reservas; M eran de usuarios desactivados y se liberaron`, con `N` y `M` iguales a los dos números de B2 (`cat ~/agendas-personales-antes-c18.txt`).

Ahora, lo que dejó cada migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT clave, patron, carga_en_guia, pacer, plantilla FROM invoke.tipo_numero ORDER BY orden"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.telefono WHERE numero_normalizado <> invoke.normalizar_telefono(numero)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname IN ('usuario_activo', 'estudio_usuario_alta', 'estudio_usuario_baja', 'estudio_cerrado', 'evento_aplicar_reserva', 'evento_reserva_consecuencias', 'evento_validar_exclusividad', 'evento_validar_reservado') ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.evento WHERE tipo = 'caso_reservado' AND (datos ->> 'migrada')::boolean" -c \
  "SELECT count(*) FROM invoke.caso_estado WHERE agenda_participante IS NOT NULL"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'invoke' AND p.proname IN ('reservar_caso', 'liberar_reserva') AND p.prosecdef ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.descarga" -c \
  "SELECT has_table_privilege('invoke_app', 'invoke.descarga', 'INSERT')"
```

**Comprobá**, consulta por consulta:

1. **C17.** Cinco tipos: `fijo|^[24][0-9]{7}$|t|t|PJSIP/+598{numero}@trunk`, `celular`, `gratuito`, `tarifado` y `corto|^[0-9]{3,4}$|f|f|PJSIP/{numero}@trunk`.
2. **C17.** `0`: ningún teléfono cargado cambia de valor. Si da otro número, ver «Si algo falla».
3. **C19 y C18.** Los ocho disparadores: `estudio_cerrado`, `estudio_usuario_alta`, `estudio_usuario_baja`, `evento_aplicar_reserva`, `evento_reserva_consecuencias`, `evento_validar_exclusividad`, `evento_validar_reservado` y `usuario_activo`.
4. **C18.** El primer número es el mismo `N` de B2: ninguna agenda personal se perdió. El segundo es `0`: la agenda personal vieja ya no se usa.
5. **C18.** `liberar_reserva` y `reservar_caso`.
6. **C20.** `0` (la cola de descargas existe, vacía) y `f`: la aplicación no escribe la cola directo.

Las migraciones son compatibles con la versión que sigue corriendo hasta la parte D: `ari` viejo disca con `INVOKE_TRUNK` (el comando trae además la cadena, que no lee); las Functions viejas leen la regla del teléfono en la forma de la `0018`, que la función sigue devolviendo; el `pacer` viejo no vence reservas, pero el asignador sí; desactivar un usuario o cerrar un estudio ya libera las reservas (lo hace la base), aunque todavía no le cierra la sesión al puesto.

### B4. La plantilla de A2 en los tipos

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

### B5. Los números que nunca se discan

**Dónde:** la VM `pbx`, en la misma sesión.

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
```

**Comprobá:** la lista tiene el 911 (`911|Emergencias|migracion_0021`) y los que agregaste.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: la parte F la vuelve a usar. Las partes C a E van en otra terminal, en tu máquina.

---

## Parte C — Bucket y permisos (C20)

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
| Cuenta de Compute (Functions) | Ejecutar el trabajo | Lanzarlo al pedir (se da en D3, cuando el trabajo existe) |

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

## Parte D — Cloud Run

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Las imágenes

`cloudbuild.yaml` construye las cuatro imágenes (`ari`, `sala`, `pacer` y la nueva `descargas`) con el commit como etiqueta. Se despliegan `ari`, `pacer` y `descargas`; `sala` no cambia.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/descargas --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

### D2. `ari` y `pacer`

`gcloud run services update` cambia la imagen y conserva cuenta, red, secretos y variables, incluida `INVOKE_TRUNK`. Las revisiones actuales quedan anotadas para «Volver atrás». **Sin llamadas en curso**: `ari` se reinicia.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
gcloud run services describe ari --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/ari-antes-c17.txt
gcloud run services describe pacer --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/pacer-antes-c17.txt
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services update pacer --region=$REGION --image=$IMG/pacer:$ETIQUETA
gcloud run services logs read ari --region=$REGION --limit=30
gcloud run services logs read pacer --region=$REGION --limit=30
```

**Comprobá:**

- `~/ari-antes-c17.txt` y `~/pacer-antes-c17.txt` tienen una línea cada uno, la revisión anterior: son las de «Volver atrás».
- Cada `update` termina sirviendo el 100 % del tráfico.
- Los logs de `ari` muestran `conectado a ARI`. Los puestos reconectan el audio solos.
- Los logs del `pacer` no muestran errores de conexión a la base. Si había agendas personales de días anteriores (convertidas en B3, ya vencidas), el primer ciclo las libera: aparece `N reservas vencidas liberadas`.

### D3. El trabajo `descargas`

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

- Imprime `Functions puede lanzar el trabajo`.
- La ejecución termina bien (`Execution [descargas-…] has successfully completed`).
- Los logs muestran `cola vacía: 0 pedidos armados`: el trabajo llega a la base y no había nada para armar. Eso solo prueba que el trabajo arranca y llega a la base: con la cola vacía no se abre ningún ZIP. La prueba de verdad es pedir una descarga y abrir el archivo (C53, DI-147): el punto 20 de la parte F lo hace. Con la imagen de este pedido, ese punto fallaba siempre al cerrar el ZIP; el arreglo y cómo comprobarlo están en `docs/DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md`.

### D4. La variable de Functions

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
for ruta in telefonia usuarios/nadie/consecuencias estacion/agendas-hoy supervision/descargas; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -o /dev/null -w "telefonia/probar %{http_code}\n" -X POST https://$PROYECTO.web.app/api/telefonia/probar
for js in estacion-reglas.js:ESPERA_AUTO_MS agendas-reglas.js:textoAgendasHoy descargas-reglas.js:textoFiltro; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Cinco líneas, cada ruta con `401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. Tres números mayores que `0`: el puesto y la consola nuevos están publicados.

**Avisale a la sala** que recarguen el puesto cuando terminen la llamada en curso (Ctrl+Shift+R, o Cmd+Shift+R en macOS). Hasta recargar, el teclado no acepta números cortos, el puesto no muestra «El estudio se pausó» ni «Tu usuario fue desactivado» (igual sale del estudio), en power y predictivo no pide las reservas (les llegan recién al recargar o al vencer), y no se ven el contador de agendas ni la nota del supervisor. Los supervisores recargan la consola para ver **Agendas y asignación** y **Descargar grabaciones**.

---

## Parte F — Prueba

En el navegador, en `https://invoke-equipos.web.app`, con las personas y el estudio **de prueba** de «Antes de empezar». Para las consultas, la sesión de la VM `pbx` de la parte B, con `ADMIN_DSN`.

### C17. Telefonía

1. **La tabla.** Como administrador, en Administración → **Telefonía**: los cinco tipos, cada uno con su patrón, su ejemplo y la cadena que arma («2400 1234 → PJSIP/+59824001234@trunk»), si se carga en la guía, si lo disca el pacer y la plantilla. Abajo, la lista de los que nunca se discan con el 911 y los de B5, y el historial.
2. **Ningún solapamiento.** Tocá **Editar** en «Corto», cambiá el patrón a `^[0-9]{3,7}$` y **Guardar**: aparece «el patrón ^[0-9]{3,7}$ se solapa con el del tipo «Gratuito (0800, 0805)»…» y no se guarda.
3. **El 911 en el puesto.** Como Ana, en un estudio en manual (o con un caso abierto en preview, desde el teclado), escribí `911` y tocá **Llamar**: aparece «Este número no se puede discar» y no sale ninguna llamada. En la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ocurrido_en, autor, datos ->> 'numero' FROM invoke.evento WHERE tipo = 'discado_prohibido' ORDER BY id DESC LIMIT 1"
   ```

   **Comprobá:** una fila, con el usuario de Ana y `911`.
4. **La prueba contra el tronco** (P-C17). Como administrador, en **Telefonía**, **Probar** en «Celular», con tu celular como número, y **Llamar**: suena tu celular. Atendé: el resultado dice «Atendieron. Causa 16 (Normal Clearing)». Después, **Probar** en «Corto» con `1930`, y en «Gratuito» con un 0800 que conozcas. Anotá lo que dice cada uno:

   | Resultado | Qué quiere decir |
   | --- | --- |
   | «Atendieron» | El tronco completa ese tipo |
   | «No atendieron. Causa 1 (Unallocated…)» o «Causa 3», «Causa 27», «Causa 28» | El tronco no lo completa con esa plantilla. Se puede probar otra plantilla en el mismo cuadro, antes de guardarla (por ejemplo `PJSIP/+598{numero}@trunk`) |
   | «Asterisk no originó la llamada» | La cadena no es un destino de Asterisk: revisá el nombre del endpoint en la plantilla |

   Con el resultado, se decide si se puede ofrecer discar cortos o 0800 en un estudio. Mientras no atiendan, quedan habilitados pero van a terminar en fallo.
5. **La carga de guía.** En el estudio de prueba, **Muestra**: el recuadro del formato dice «Fijo: 8 dígitos que empiezan con 2 o 4 (ej. 2400 1234); Celular: …; Gratuito (0800, 0805): 7 dígitos…; Tarifado (0900 a 0908): …» y «Corto (3 o 4 dígitos) no se carga en la guía».

### C18. Reservas y asignación del supervisor

6. **Ana agenda para sí.** Ana entra al estudio de prueba, llama a un caso, clasifica **Contesta** y **Agendada**, con una ventana que empieza ahora y termina en media hora, y deja tildado **Que la retome yo**. En la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ce.caso_id, p.nombre, ce.reserva_origen, ce.reserva_hasta AT TIME ZONE e.zona_horaria FROM invoke.caso_estado ce JOIN invoke.participante p ON p.id = ce.reservado_para JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE e.codigo = 'CODIGO_DEL_ESTUDIO_DE_PRUEBA'"
   ```

   **Comprobá:** una fila con el caso, el nombre de Ana, `agenda_propia` y, como fin, la hora de cierre de la última franja del estudio de hoy (por ejemplo `21:00`).
7. **Bruno no lo recibe; Ana sí.** Bruno entra al mismo estudio (en otra ventana, privada) y pide caso: no le llega el de Ana. Ana pide caso: le llega el que agendó.
8. **Un no contesta no la pierde; cerrar la libera.** Ana clasifica **No contesta**: la consulta del punto 6 sigue mostrando la reserva. Cuando le vuelva a llegar, clasificalo con una disposición final (por ejemplo **No volver a llamar**, si es un número de prueba): la consulta del punto 6 ya no lo muestra, y esta da `caso_cerrado`:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT datos ->> 'motivo' FROM invoke.evento WHERE tipo = 'reserva_liberada' ORDER BY id DESC LIMIT 1"
   ```

9. **Buscar y asignar.** Como supervisor, en **Supervisión → Agendas y asignación**, elegí el estudio de prueba y buscá el teléfono de otro caso escrito con otro formato (por ejemplo, `+598 99 123 456` para `099123456`): aparece con su estado, intentos y última disposición. Tocá **Asignar…**, elegí a Ana, escribí la nota «prueba de C18b» y confirmá. **Comprobá:** el aviso «Asignado a Ana…: es lo próximo que le llega», y el caso en el listado con Ana, «asignada por la supervisión» y la nota.
10. **Le llega a Ana, con la nota.** Ana recarga: arriba dice «Tus agendas de hoy: 1»; al pedir caso le llega el asignado, con la nota en un recuadro azul en la ficha. En la VM:

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT e.tipo, p.nombre, e.datos ->> 'origen', e.datos ->> 'nota', u.nombre FROM invoke.evento e JOIN invoke.participante p ON p.id = e.participante_id LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo IN ('caso_reservado', 'reserva_liberada') ORDER BY e.id DESC LIMIT 2"
    ```

    **Comprobá:** la primera fila es `caso_reservado`, Ana, `supervisor`, `prueba de C18b` y tu nombre de supervisor.
11. **Reasignar y liberar.** Ana clasifica **No contesta** (la reserva sigue). Como supervisor, **Reasignar** ese caso a Bruno y confirmá: la consulta del punto 10 muestra ahora `caso_reservado` de Bruno y, debajo, `reserva_liberada` de Ana. Después **Liberar** el caso y confirmá: desaparece del listado si no tenía agenda, o queda como «cualquiera (general)».
12. **Lo que no se puede.** Buscá el caso que cerró Ana en el punto 8: aparece, pero sin **Asignar…**, con «El caso está cerrado: no se puede asignar.».
13. **En power, en preview** (solo si tenés un estudio de prueba en power). Repetí el punto 6 en ese estudio, con Ana. Cuando Ana queda disponible, en menos de un minuto le aparece la ficha del caso agendado con **Llamar**, sin que el discador lo llame.

### C19. Desactivar usuarios y estudios

14. **Listas por defecto.** Como administrador, en **Usuarios** el filtro de estado dice «activos»; en **Estudios**, «no cerrados». Elegir «Estado: todos» muestra el resto.
15. **Pausar saca del estudio.** Bruno entra al estudio de prueba. Como administrador, abrí el estudio y tocá **Pausar**: la confirmación explica qué pasa; confirmá. En el puesto de Bruno aparece «El estudio se pausó» y vuelve a la elección de estudio con «Tu sesión se cerró a las HH:MM porque el estudio se pausó.»; el estudio ya no está en la lista. Tocá **Activar** para seguir.
16. **La advertencia y la desactivación.** Bruno vuelve a entrar al estudio. Como administrador, en **Usuarios**, **Editar** a Bruno, destildá **Activo** y **Guardar**: la advertencia dice «… está trabajando en el estudio …: se le cierra la sesión …». Confirmá con **Desactivar**. En el puesto de Bruno aparece «Tu usuario fue desactivado. Si es un error, avisale a la coordinación.». En la VM:

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT e.ocurrido_en, u.nombre AS quien, e.datos ->> 'nombre' AS desactivado FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo = 'usuario_desactivado' ORDER BY e.id DESC LIMIT 1"
    ```

    **Comprobá:** una fila con la hora, tu nombre de administrador y el de Bruno.
17. **No se puede elegir.** En el estudio de prueba, «Encuestadores asignados»: Bruno aparece atenuado, con «inactivo», y su casilla no se puede tocar. Sigue asignado. En **Agendas y asignación**, al tocar **Asignar…** Bruno no aparece para elegir.
18. **Reactivar.** **Usuarios** → «Estado: todos» → **Editar** → tildá **Activo** → **Guardar**. Bruno vuelve a entrar y ve el estudio de prueba.

### C20. Descarga de grabaciones

19. **El resumen.** Como supervisor, en **Supervisión → Descargar grabaciones**, elegí el estudio con grabaciones de hoy y dejá el rango de la última semana. **Comprobá:** abajo aparecen las grabaciones, los minutos, el peso y las llamadas sin grabación. Cambiá a **MP3**: el peso baja a una cuarta parte. Escribí un número llamado que no exista: queda en `0` y **Pedir la descarga** no se puede tocar. Borralo.
20. **Pedir.** Tocá **Pedir la descarga**. **Comprobá:** el aviso «Pedido en cola…», y en **Mis descargas** el pedido «en cola», que en menos de un minuto pasa a «armando» con porcentaje y después a «lista» con su botón (la lista se refresca sola). Si se queda en cola más de dos minutos, ver «Si algo falla».
21. **Bajar.** Tocá **Descargar**. **Comprobá:** el navegador guarda `CODIGO-grabaciones-N.zip`. Adentro, una grabación por llamada con nombres como `2026-12-09_143015_H-17_Ana-Perez_4-3.mp3` y un `indice.csv` que abre en Excel con las tildes bien.
22. **Los hechos.** En la VM:

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT e.tipo, coalesce(u.nombre, e.autor), e.datos ->> 'grabaciones', e.datos ->> 'parte' FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo LIKE 'descarga_%' ORDER BY e.id DESC LIMIT 3"
    ```

    **Comprobá:** de arriba abajo, `descarga_enlace` con tu nombre y la parte `1`, `descarga_lista` de `sistema` con las grabaciones, y `descarga_pedida` con tu nombre y las mismas grabaciones.
23. **El atajo.** En **Agendas y asignación**, buscá un caso con llamadas de hoy y tocá **Grabaciones…**. **Comprobá:** se abre el pedido con «Solo las llamadas del caso…» y el rango de sus llamadas.
24. **El bucket.** En tu máquina: `gcloud storage ls gs://$PROYECTO-descargas/**` lista el ZIP del punto 20. Mañana ya no va a estar.

Si los puntos dan bien, C17 a C20 están desplegados. Al terminar, en la VM, cerrá la sesión de `gcloud` y salí:

```bash
gcloud auth revoke --all
exit
```

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice qué migración y por qué. Cada una se aplica en su transacción: la que falló se deshizo entera y las anteriores quedan aplicadas, compatibles con la versión que sigue corriendo. No sigas con C: corregí la causa y repetí B3, que sigue desde la que falló |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: el `NOTICE` de la `0023` da otros números que B2, o la consulta 4 da menos que `N` | No debería pasar: la migración convierte toda agenda personal de un caso abierto. Mirá en `invoke.evento` las `caso_reservado` con `migrada` y compará con la lista de B2 antes de seguir |
| B3: la consulta 2 da más de `0` | Hay teléfonos cargados que empiezan con `598` y, con nueve dígitos o menos, son de algún tipo (antes no se podían discar). Siguen con su valor viejo: no se discan, como antes. Listalos con `SELECT caso_id, numero, numero_normalizado, invoke.normalizar_telefono(numero) FROM invoke.telefono WHERE numero_normalizado <> invoke.normalizar_telefono(numero)` y, si hace falta, agregá el número bien a esos casos desde **Teléfonos no discables** (C11) |
| B4: el `UPDATE` falla con «un cambio en un catálogo necesita autor» | El `set_config` no corrió en la misma transacción: tienen que ir en el mismo `-c`, como en el bloque |
| D2: después del `update`, las llamadas terminan en 00:00 | `ari` nuevo con plantillas que no son las del tronco: B4. Mirá la cadena con `SELECT datos ->> 'cadena' FROM invoke.evento WHERE tipo = 'llamada_originada' ORDER BY id DESC LIMIT 5` |
| D2: los logs del `pacer` muestran `permission denied for function vencer_reservas` | La migración no terminó: repetí B3 |
| D3: la ejecución de prueba falla con un error de conexión a la base | Falta `--vpc-connector=invoke-vpc` o el secreto: `gcloud run jobs describe descargas --region=$REGION` |
| E2: alguna ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| F1, F9, F14 o F19: no aparece **Telefonía**, **Agendas y asignación**, el filtro por defecto o **Descargar grabaciones** | Hosting viejo o caché: recargá forzando. Para **Telefonía**, además, hay que ser administrador |
| F3: el puesto dice «Marcá un número completo» con `911` o `1930` | El puesto no recargó: Ctrl+Shift+R |
| F3: el 911 abre el diálogo «¿Quién es…?» | Functions viejas (`404` en E2): repetí E1. Aun así no sale ninguna llamada: lo impide la base |
| F4: la prueba queda en «Llamando…» y no termina | `ari` viejo: no conoce el comando `probar`. Repetí D2. Si `ari` es el nuevo, mirá sus logs |
| F6: la consulta no muestra nada | Ana destildó «Que la retome yo», o el estudio no conserva el encuestador (en **Estudios → Parámetros**, «Las agendas vuelven al mismo encuestador»). Probá de nuevo con la casilla tildada |
| F7: a Bruno le llega el caso de Ana | No debería poder pasar: la base lo rechaza. Mirá si la consulta del punto 6 muestra la reserva; si no la muestra, volvé al síntoma de F6 |
| F9: la búsqueda no encuentra el teléfono | El caso es de otro estudio (la búsqueda es del estudio elegido), o el número es otro. Probá con el número de caso |
| F9: «permission denied for function reservar_caso» | La migración no terminó: repetí B3 |
| F10: a Ana no le llega el caso asignado | Ana tenía otro caso abierto (le llega al terminarlo), o el caso tiene una agenda cuya ventana todavía no empezó: no se lo llama antes de la hora que dijo el respondente |
| F10 o F13: el contador o la reserva en preview no aparecen | El puesto no recargó (E2), o la ventana de la agenda todavía no empezó. El caso le llega igual |
| F15: el puesto no se entera de la pausa | El puesto no recargó (E2), o perdió la conexión con la sala. La sesión se cerró igual: al recargar, el puesto muestra el motivo |
| F16: la advertencia no aparece, o la pausa no tuvo confirmación | Hosting viejo: recargá forzando. La acción se hizo igual |
| F19: todo da `0` | No hay llamadas conectadas en el rango, o sus grabaciones siguen en el PBX (el resumen lo dice). Ampliá el rango |
| F20: el pedido queda «en cola» | Functions no pudo lanzar el trabajo. Logs de Functions: `no se pudo lanzar`. Un `403` es el permiso de D3 (si persiste, dale a `$SA_COMPUTE` `roles/run.developer` sobre el trabajo); sin ese mensaje, falta `DESCARGAS_JOB` (D4) y volvé a desplegar Functions. Mientras tanto, `gcloud run jobs execute descargas --region=$REGION` lo arma a mano. Mirar **Mis descargas** vuelve a lanzarlo cada vez que encuentra uno en cola hace más de dos minutos |
| F20: queda en «falló» con `403` o `Forbidden` | Permisos de C2 sobre los buckets. Corregí y tocá **Reintentar** |
| F20: «falló» con «ninguna grabación del pedido está en el bucket» | Las grabaciones del log no están en el bucket (la retención las borró, o se movieron). El índice anota las que falten; si faltan todas, el pedido falla |
| F21: **Descargar** da «error interno» | Functions no puede firmar: el permiso `roles/iam.serviceAccountTokenCreator` de la cuenta de Compute sobre sí misma (paso 5.2), el mismo que usa «Escuchar» |
| F21: «vencido, pedilo de nuevo» | Pasaron 24 horas desde que quedó lista: **Pedir de nuevo** arma otro con el mismo filtro |
| Un encuestador ve «el caso N está reservado para otro encuestador» | Alguien intentó trabajar a mano un caso reservado para otro (desde una pantalla vieja o buscando el número). Es lo esperado: el caso le va a llegar a quien lo tiene reservado |
| Guardar la asignación de un estudio dice «un usuario desactivado no se puede asignar a un estudio» | Es lo esperado: alguien tildó a un usuario desactivado desde una pantalla vieja. Recargá y guardá de nuevo |
| Un supervisor ve «Lo tiene abierto …: se puede asignar cuando lo suelte.» | Es lo esperado: no se le saca un caso a quien lo está trabajando |

## Volver atrás

Las migraciones no se deshacen: los hechos nuevos quedan en el log, la versión anterior del asignador ya no existe en la base y las tablas nuevas no las lee la versión anterior. Si hiciera falta el orden viejo de agendas, se pide una migración nueva.

1. **`ari` y `pacer`.** En tu máquina, con las revisiones de D2:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(cat ~/ari-antes-c17.txt)=100
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-c17.txt)=100
   ```

   **Comprobá:** cada uno termina con la revisión anterior sirviendo el 100 % del tráfico. `ari` vuelve a discar con `INVOKE_TRUNK`. Con el `pacer` viejo, las reservas vencen igual cuando alguien pide caso en ese estudio (lo hace el asignador); solo se demora el hecho en los estudios sin actividad.
2. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Con el puesto viejo, en power y predictivo las reservas no llegan en preview: vencen al cierre del día y las disca el discador.
3. **Functions.** En tu máquina, con el commit anterior (la variable `DESCARGAS_JOB` puede quedar: la versión anterior no la lee):

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

4. **Trabajo y bucket de descargas.** Si no se van a usar más, en tu máquina (borra los ZIP que queden; las grabaciones no se tocan):

   ```bash
   source ~/invoke-despliegue.env
   gcloud run jobs delete descargas --region=$REGION
   gcloud storage rm --recursive gs://$PROYECTO-descargas
   gcloud storage buckets remove-iam-policy-binding gs://$PROYECTO-grabaciones \
     --member=serviceAccount:invoke-run@$PROYECTO.iam.gserviceaccount.com --role=roles/storage.objectViewer
   ```

5. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c17.commit)`.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: ninguna llamada sale hacia la lista de números que nunca se discan; un teléfono de la guía tiene que ser de algún tipo; las reservas son exclusivas hasta su cierre (las que haya hecho el supervisor también); desactivar un usuario o cerrar un estudio libera sus reservas, y a un desactivado no se lo puede asignar a un estudio. Lo que se pierde: discar cortos y 0800 a mano (las Functions viejas vuelven a exigir ocho dígitos), la sección **Telefonía** y el registro del intento hacia un prohibido, el cierre de sesión al desactivar o pausar, las vistas **Agendas y asignación** y **Descargar grabaciones**, y el contador de agendas del puesto.
