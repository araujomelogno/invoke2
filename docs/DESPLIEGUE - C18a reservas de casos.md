# Desplegar C18a: reservas de casos — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con la primera parte de **C18** del pedido `specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`: reservas, vencimiento y prioridad del asignador (R18.1 a R18.3, DI-96 a DI-100). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado C19 (`docs/DESPLIEGUE - C19 desactivar usuarios y estudios.md`), es decir, la base en la migración `0022`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

Hasta ahora, «Que la retome yo» dejaba el caso a nombre del encuestador solo durante la ventana de la agenda, y una agenda general cercana le ganaba a una personal. Desde esta versión el caso queda **reservado**.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0023`. Reservar es un hecho, `caso_reservado`, con origen (`agenda_propia`; `supervisor` llega con C18b), quién y hasta cuándo. La reserva es exclusiva hasta el **cierre del día de operación** en que vence la ventana: el final de la última franja del estudio. Nadie más recibe ese caso: ni el asignador, ni el discador automático, ni una llamada a mano; lo impide la base. El asignador da primero las reservas propias y después las agendas generales. Una reserva vencida se libera con motivo `vencida` y el caso queda en el pool como agenda general vencida. Un «no contesta» no pierde la reserva; cerrar el caso o reagendarlo para cualquiera la libera. Las agendas personales que existen se convierten en reservas |
| Cloud Run `pacer` | Cada 30 s, con los cierres de sesión, libera las reservas vencidas de todos los estudios (el asignador también lo hace antes de elegir) |
| Hosting | En power y predictivo, el puesto pide caso al quedar disponible, al terminar uno y cada minuto mientras espera: una reserva, una agenda o una abandonada previa le llega **en preview**, con **Llamar**, como en preview. Hasta ahora no pedía nunca, así que en esos modos las agendas solo volvían al vencer su ventana, por el discador |

**No cambia:** Functions, el PBX, `ari`, `sala`, los secretos ni `web/js/config.js`. El encuestador ve el mismo diálogo de agenda; cambia qué caso le llega.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: contar las agendas personales y migrar | No las corta, pero mientras migra (unos segundos, más cuanto más grande es el log de eventos) la base no acepta eventos: los puestos esperan | 10 minutos |
| C | Cloud Run `pacer` y Hosting | No. Durante el reinicio del `pacer` (unos segundos) no se originan llamadas nuevas de power y predictivo | 15 minutos |
| D | Prueba con dos encuestadores de prueba | — | 15 minutos |

**Hacelo fuera del horario de campo.** La migración cambia `asignar_caso`, que es el corazón del sistema, y toma el log de eventos y la proyección de casos mientras corre. Entre B y C la versión vieja del `pacer` sigue andando: no vence reservas, pero el asignador sí.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte D: **dos encuestadores de prueba** (abajo, Ana y Bruno) asignados a un **estudio de prueba** activo en preview, con al menos un caso que tenga un teléfono que atienda alguien de Equipos. No uses un estudio real en campo.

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
ls db/migrations/0023_reservas_de_casos.sql
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista el archivo sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0023_reservas_de_casos.sql && echo "la versión trae C18a"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c18a.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C18a`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`.

### B2. Contar las agendas personales antes de migrar

**Dónde:** la VM `pbx`, con tu usuario de `gcloud` (paso 7 de `docs/despliegue.md`). Es el número que la migración tiene que convertir, sin perder ninguna:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.caso_estado WHERE agenda_participante IS NOT NULL AND estado <> 'cerrado'" | tee ~/agendas-personales-antes-c18a.txt
```

**Comprobá:** imprime un número (puede ser `0`) y queda guardado en `~/agendas-personales-antes-c18a.txt`.

### B3. Migración

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.evento WHERE tipo = 'caso_reservado' AND (datos ->> 'migrada')::boolean"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.caso_estado WHERE agenda_participante IS NOT NULL"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname IN ('evento_validar_reservado', 'evento_validar_exclusividad', 'evento_reserva_consecuencias', 'evento_aplicar_reserva') ORDER BY 1"
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0023_reservas_de_casos.sql`, una línea `NOTICE: 0023: N agendas personales pasaron a reservas; M eran de usuarios desactivados y se liberaron`, y termina con `accesos verificados`.
- La segunda consulta da **el mismo número** que `~/agendas-personales-antes-c18a.txt` (`cat ~/agendas-personales-antes-c18a.txt`): ninguna agenda personal se perdió.
- La tercera da `0`: la agenda personal vieja ya no se usa.
- La cuarta lista los cuatro disparadores: `evento_aplicar_reserva`, `evento_reserva_consecuencias`, `evento_validar_exclusividad` y `evento_validar_reservado`.

---

## Parte C — Cloud Run `pacer` y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. La imagen y el `pacer`

Las tres imágenes se construyen como en `docs/despliegue.md`, paso 11.1, con el commit como etiqueta. Acá se despliega solo el `pacer`: `gcloud run services update` cambia la imagen y conserva todo lo demás del servicio (cuenta, red, secretos, variables).

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud run services describe pacer --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/pacer-antes-c18a.txt
gcloud run services update pacer --region=$REGION --image=$IMG/pacer:$ETIQUETA
gcloud run services logs read pacer --region=$REGION --limit=30
```

**Comprobá:**

- `gcloud builds submit` termina en `SUCCESS`.
- `~/pacer-antes-c18a.txt` tiene una línea, la revisión actual del `pacer`: es la de «Volver atrás».
- El `update` termina con `Service [pacer] revision [pacer-…] has been deployed and is serving 100 percent of traffic`.
- Los logs no muestran errores de conexión a la base. Si había agendas personales de días anteriores (convertidas en B3, ya vencidas), el primer ciclo las libera: aparece `N reservas vencidas liberadas`.

### C2. Hosting

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
curl -s https://$PROYECTO.web.app/js/estacion-reglas.js | grep -c ESPERA_AUTO_MS
```

El script verifica el proyecto y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

**Comprobá:** el `grep` imprime un número mayor que `0`: el puesto nuevo está publicado.

**Avisale a la sala** que recarguen el puesto cuando terminen la llamada en curso (Ctrl+Shift+R, o Cmd+Shift+R en macOS). Hasta recargar, en power y predictivo el puesto no pide las reservas: les llegan recién al recargar o al vencer.

---

## Parte D — Prueba

En el navegador, en `https://invoke-equipos.web.app`, con Ana y Bruno en dos ventanas (una de ellas privada) y el estudio **de prueba** de «Antes de empezar».

1. **Ana agenda para sí.** Ana entra al estudio, llama al caso de prueba, clasifica **Contesta** y **Agendada**, con una ventana que empieza ahora y termina en media hora, y deja tildado **Que la retome yo**. En la VM `pbx`, con el `ADMIN_DSN` de la parte B:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT ce.caso_id, p.nombre, ce.reserva_origen, ce.reserva_hasta AT TIME ZONE e.zona_horaria FROM invoke.caso_estado ce JOIN invoke.participante p ON p.id = ce.reservado_para JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE e.codigo = 'CODIGO_DEL_ESTUDIO_DE_PRUEBA'"
   ```

   **Comprobá:** una fila con el caso, el nombre de Ana, `agenda_propia` y, como fin, la hora de cierre de la última franja del estudio de hoy (por ejemplo `21:00`).
2. **Bruno no lo recibe.** Bruno entra al mismo estudio y pide caso: no le llega el de Ana (le llega otro, o «No hay casos disponibles en este momento.»).
3. **Ana sí.** Ana pide caso: le llega el que agendó.
4. **Un no contesta no la pierde.** Ana clasifica **No contesta**. La consulta del punto 1 sigue mostrando la reserva de Ana.
5. **Cerrar libera.** Cuando le vuelva a llegar a Ana, clasificalo con una disposición final (por ejemplo **No volver a llamar**, si es un número de prueba). La consulta del punto 1 ya no lo muestra, y esta da `caso_cerrado`:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT datos ->> 'motivo' FROM invoke.evento WHERE tipo = 'reserva_liberada' ORDER BY id DESC LIMIT 1"
   ```

6. **En power, en preview** (solo si tenés un estudio de prueba en power). Repetí el punto 1 en ese estudio, con Ana. Cuando Ana queda disponible, en menos de un minuto le aparece la ficha del caso agendado con **Llamar**, sin que el discador lo llame.

Si los puntos dan bien, C18a está desplegado. Al terminar, en la VM: `gcloud auth revoke --all`.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué; la migración entera se deshizo y la versión vieja sigue andando igual. No sigas con C |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: la segunda consulta da menos que B2 | No debería pasar: la migración convierte toda agenda personal de un caso abierto. Mirá en `invoke.evento` las `caso_reservado` con `migrada` y compará con la lista de B2 antes de seguir |
| C1: los logs del `pacer` muestran `permission denied for function vencer_reservas` | La migración no terminó: repetí B3 |
| D6: en power, la reserva no aparece en el puesto | El puesto no recargó (C2), o la ventana de la agenda todavía no empezó |
| D1: la consulta no muestra nada | Ana destildó «Que la retome yo», o el estudio no conserva el encuestador (en **Estudios → Parámetros**, «Las agendas vuelven al mismo encuestador»). Probá de nuevo con la casilla tildada |
| D2: a Bruno le llega el caso de Ana | No debería poder pasar: la base lo rechaza. Mirá si la consulta del punto 1 muestra la reserva; si no la muestra, volvé al síntoma de D1 |
| Un encuestador ve un error «el caso N está reservado para otro encuestador» | Alguien intentó trabajar a mano un caso reservado para otro (desde una pantalla vieja o buscando el número). Es lo esperado: el caso le va a llegar a quien lo tiene reservado |

## Volver atrás

La migración no se deshace: los hechos nuevos quedan en el log, y la versión anterior del asignador ya no existe en la base. Si hiciera falta el orden viejo de agendas, se pide una migración nueva.

1. **`pacer`.** En tu máquina:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-c18a.txt)=100
   ```

   Con el `pacer` viejo, las reservas vencen igual cuando alguien pide caso en ese estudio (lo hace el asignador); solo se demora el hecho en los estudios sin actividad.
2. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Con el puesto viejo, en power y predictivo las reservas no llegan en preview: vencen al cierre del día y las disca el discador.
3. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c18a.commit)`.
