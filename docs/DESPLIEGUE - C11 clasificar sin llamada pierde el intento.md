# Desplegar C11: clasificar sin llamada pierde el intento — INVOKE 2

Dec 8, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con el pedido `specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md`: **C11** (DI-55, DI-56), **C12, el catálogo de propiedades de guía** (DI-57 a DI-60), **C13, las referencias del cuestionario** (DI-61 a DI-63) **C14, el armador de condiciones y las cuotas como condición** (DI-64 a DI-69), **C16, la sesión del encuestador** (DI-70 a DI-76) y **C15, los filtros de los listados** (DI-77 a DI-82). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado el tablero (`docs/DESPLIEGUE - tablero de operativos.md`), es decir, la base en la migración `0016`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

Hasta esta versión, un encuestador que clasificaba un caso sin haber llamado no dejaba ningún registro: el intento no existía para los reportes y el caso le volvía enseguida, una y otra vez. Desde esta versión:

| Dónde | Qué |
| --- | --- |
| Base | Migración `0017`: el salteo con motivo «teléfono no discable» empuja el caso 4 horas y lo deja en una lista para la coordinación (`invoke.casos_no_discables`). No es un intento: no cuenta en ninguna tasa |
| Functions | `POST /api/estacion/finalizar` sin llamada responde **400** («no se puede clasificar un intento sin llamada: devolvé el caso a la cola») y no escribe nada. Dos rutas nuevas para la supervisión: `GET /api/supervision/estudios/{id}/no-discables` y `POST /api/supervision/casos/{id}/telefono` |
| Hosting | En el puesto, **Clasificar** y **Empezar encuesta** quedan apagados hasta que haya una llamada, con la explicación al lado. **Devolver a la cola** pregunta el motivo y ofrece «El teléfono no se puede discar». En la consola de supervisión, la pestaña nueva **Teléfonos no discables** |

Y con C12, los datos de la muestra dejan de entrar como texto suelto:

| Dónde | Qué |
| --- | --- |
| Base | Migración `0018`: el catálogo de propiedades de guía (`propiedad_guia`, `propiedad_categoria`, `caso_propiedad`) con sus reglas, el historial de cambios con autor (`propiedad_guia_cambio`, que la aplicación solo lee) y la regla del teléfono en palabras (`invoke.regla_telefono()`, `invoke.ejemplos_telefono()`) |
| Functions | Rutas del catálogo (`/api/propiedades`, `/api/categorias/{id}`), el análisis de una guía sin cargarla (`POST /api/estudios/{id}/guias/analizar`) y `GET /api/regla-telefono`. La carga de guía acepta el mapeo; sin mapeo hace lo de siempre |
| Hosting | Administración → **Propiedades de guía**. La carga de guía pasa a tres pasos: el formato del teléfono antes de elegir el archivo, el mapeo de columnas y la revisión antes de confirmar. La ficha del puesto muestra las propiedades de guía del caso |

Y con C13, el cuestionario cita los datos de la guía de una sola forma, y se verifica antes de publicar:

| Dónde | Qué |
| --- | --- |
| Base | Nada: C13 no trae migración |
| Functions | `{guia.clave}` reemplaza a `{ficha.x}`. **Guardar borrador** devuelve las referencias rotas con su ubicación y guarda igual; **Publicar** responde 422 si hay una sola, y una versión publicada no se vuelve a publicar (409). Al activar un estudio, avisa de cada propiedad citada que ninguna guía del estudio carga. La ficha del caso trae los valores de guía para el motor |
| Hosting | En el editor, **+ Propiedad de guía** y **+ Respuesta** al lado de cada texto, y la lista de referencias rotas. En el puesto, la ayuda, las opciones y las filas de grilla también reemplazan las referencias |

**`{ficha.x}` deja de mostrarse.** Una versión **ya publicada** que use `{ficha.nombre}` sigue funcionando, pero desde la parte C esa llave sale vacía en el puesto. El paso B4 lista las que hay; el encargo parte de que no hay cuestionarios en uso real.

Y con C14, las condiciones se arman sin escribir, y una cuota pasa a ser una condición:

| Dónde | Qué |
| --- | --- |
| Base | Migración `0019`: el lenguaje de condiciones evaluado en la base (`invoke.condicion_eval`, solo los operadores que produce el armador), la cuota como `condicion` con su `momento` (antes de discar o en la entrevista), la conversión de las cuotas existentes y el pool que saca los casos de las cuotas llenas por esa condición. El catálogo deja de aceptar las claves `estrato` y `area` |
| Functions | Las cuotas se crean y editan con `condicion` (sin `tipo` ni `valores`) y se validan contra la base y el catálogo. Ruta nueva `POST /api/estudios/{id}/cuotas/vista-previa`. En las condiciones del cuestionario, el operando `{"guia": clave}` reemplaza a `{"ficha": …}` y se valida al guardar y al publicar, como las referencias de C13. Nuevo operador `entre` |
| Hosting | En el editor, «Mostrar solo si», las reglas de flujo y las validaciones se arman con el **armador** (sin campo de JSON a la vista). En Administración → **Cuotas**, la condición en castellano, dónde se controla y el formulario con el armador y la vista previa |

**La migración cambia el pool en el momento.** Desde B3, una cuota llena que solo mira propiedades de guía, `estrato` o `area` saca del pool a los casos que la cumplen, con la misma regla que antes para área y propiedad, pero leyendo el catálogo (DI-66). Entre B3 y C, la administración vieja muestra las cuotas pero **no puede crear ni editar** ninguna: la base ya exige la condición.

**`{"ficha": …}` deja de funcionar en las condiciones.** Un cuestionario vigente que lo use en un «mostrar solo si», una regla o una validación da error en el puesto desde la parte C. B4 lo lista junto con `{ficha.x}`.

Y con C16, una sesión ya no queda abierta para siempre cuando el encuestador se va sin tocar «Salir»:

| Dónde | Qué |
| --- | --- |
| Base | Migración `0020`: la tabla operativa `invoke.latido` (el último latido de cada puesto, que no es un hecho), `invoke.sesiones_vencidas` (qué sesiones cerrar, por qué y a qué hora), `invoke.participante_vivo`, y `invoke.tomar_participante_para` que no le entrega una llamada atendida a un puesto sin latido |
| Cloud Run `sala` | Guarda el latido que manda cada puesto cada 30 s, y le pasa al puesto el motivo cuando le cierran la sesión |
| Cloud Run `pacer` | Cada 30 s, para todos los estudios, cierra las sesiones **sin latido hace 90 s** (a la hora del último latido) y las que pasaron **20 minutos sin interacción y sin llamada** (a la hora de la última actividad); el caso vuelve a la cola sin contar intento. En power y predictivo no cuenta a los puestos sin latido, y pasa a pausa al que no interactuó en los 15 s siguientes a una llamada entregada |
| Cloud Run `ari` | Le pasa a la base el umbral del latido al entregar una llamada atendida |
| Functions | `POST /api/supervision/puestos/{participante}/cerrar` (cuelga, devuelve el caso, registra quién) y `GET /api/estacion/ultimo-cierre`. La sala en vivo trae los segundos sin latido y la marca «no atendió» |
| Hosting | El puesto late, vuelve a la elección de estudio cuando le cierran la sesión y, al volver, dice por qué y a qué hora. En la sala en vivo, **Cerrar sesión** en cada tarjeta, «sin señal hace…» y la marca de la llamada no atendida. Las horas se muestran en formato de 24 horas |

**El orden de C16 importa.** El `pacer` nuevo cierra toda sesión sin latido a los 90 s, y solo el puesto nuevo late. Por eso la parte C despliega primero la `sala`, después Functions y Hosting, pide recargar los puestos, y recién entonces el `pacer` (C3). Desplegar el `pacer` con puestos viejos abiertos los saca a todos del turno en minuto y medio. Las sesiones que quedaron abiertas de días anteriores (sin pestaña) se cierran en el primer ciclo del `pacer`, a la hora de su último cambio de estado: es lo esperado.

Y con C15, cada listado que crece con el uso tiene arriba una caja de búsqueda (sin distinguir mayúsculas ni tildes), uno o dos desplegables donde sirven, la cuenta «12 de 48» y, si no queda nada, «Limpiar filtro». Son diecisiete: los dieciséis del pedido y los teléfonos no discables de C11.

| Dónde | Qué |
| --- | --- |
| Base | Nada. C15 no tiene migración |
| Functions | `GET /api/supervision/estudios/{id}/amd` trae además el identificador del caso, para poder buscar por él |
| Hosting | `web/js/filtro.js` (nuevo) y el filtro en administración (estudios, encuestadores asignados, guías, cuotas, productividad, usuarios, propiedades de guía), supervisión (puestos de la sala, parciales, AMD, fuera de marco, revisión prioritaria, no discables), el puesto (sus estudios), el tablero (resumen y sala) y el editor (la estructura, con la coincidencia resaltada) |

C15 va con el mismo paso C1 que el resto: no tiene un orden propio. El filtro de la sala no se pierde con cada actualización automática; al recargar la página, todos los filtros se limpian.

**No cambia:** el PBX (`infra/asterisk`), los secretos ni `web/js/config.js`. Los umbrales tienen valores por defecto (90 s, 20 minutos, 15 s, cada 30 s); no hace falta configurar nada. El flujo normal (llamar, hablar, colgar, clasificar) es el mismo, y la clasificación automática de las llamadas que no conectan tampoco cambia. Las guías ya cargadas no se tocan: sus columnas siguen «solo para la ficha», y el catálogo arranca vacío.

**Los intentos ya perdidos no se recuperan.** No quedó el evento ni la llamada, y nadie sabe qué disposición se eligió. El paso B2 mide cuántos casos afectó; no se escriben eventos retroactivos para «taparlos», porque un intento inventado entraría en las tasas que se le declaran al cliente.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: medir el alcance, revisar las cuotas, migrar y listar los cuestionarios con `{ficha.x}` o `{"ficha": …}` | No. Las migraciones tardan menos de un segundo | 15 minutos |
| C | Cloud Run `sala`, Functions y Hosting, recargar los puestos, y Cloud Run `pacer` y `ari` | Hacelo sin llamadas en curso: `ari` se reinicia. Los puestos reconectan la sala y el audio solos | 25 minutos |
| D | Prueba en el puesto, la supervisión, la administración, el tablero y el editor | — | 45 minutos |

Conviene hacerlo **fuera del horario de campo**, o con la sala avisada: en C, los puestos abiertos siguen con la página vieja hasta que recargan, y la API nueva ya les rechaza la clasificación sin llamada (con el mensaje que dice cuál es la salida).

El orden importa: la base primero (las rutas nuevas leen la vista de la `0017`, las tablas de la `0018`, la columna `condicion` de la `0019` y el latido de la `0020`), después la `sala`, Functions y Hosting (juntos con el script, en ese orden), y al final el `pacer` y `ari`, con los puestos ya recargados.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Un usuario encuestador y uno supervisor, asignados a un estudio activo en preview, para la parte D. Para C12, un administrador y un estudio de prueba donde cargar una guía chica.
- Para C16, permiso para desplegar en Cloud Run (el mismo de `docs/despliegue.md`, paso 11).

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
ls web/js/config.js web/js/estacion-reglas.js web/js/guia-mapeo.js web/js/referencias.js web/js/condiciones.js web/js/armador.js web/js/latido.js web/js/filtro.js
ls db/migrations/0017_telefono_no_discable.sql db/migrations/0018_propiedades_guia.sql db/migrations/0019_cuotas_como_condicion.sql db/migrations/0020_latido_y_cierre_de_sesion.sql
```

**Comprobá:** `git status` no muestra cambios, y los dos `ls` listan los doce archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`: está fuera del repositorio y `git checkout` no lo trae.

---

## Parte B — Base (VM `pbx`)

Las migraciones se corren desde la VM `pbx`, como siempre, porque es la que llega a la base por la red privada. El PBX no se toca.

### B1. Entrar y pasar el repositorio a la versión nueva

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0017_telefono_no_discable.sql && echo "la versión trae C11"
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0018_propiedades_guia.sql && echo "la versión trae C12"
sudo git -C /opt/invoke cat-file -e $VERSION:web/js/referencias.js && echo "la versión trae C13"
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0019_cuotas_como_condicion.sql && echo "la versión trae C14"
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0020_latido_y_cierre_de_sesion.sql && echo "la versión trae C16"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c11.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
```

**Comprobá:**

- Imprime `la versión trae C11`, `la versión trae C12`, `la versión trae C13`, `la versión trae C14` y `la versión trae C16`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El último comando **no muestra nada**: no cambia nada del PBX.

Después:

```bash
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:** el `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

### B2. Medir cuántos casos afectó el defecto

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, count(*) AS casos_afectados
   FROM invoke.caso_estado ce JOIN invoke.estudio e ON e.id = ce.estudio_id
   WHERE ce.intentos = 0
     AND EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = ce.caso_id AND x.tipo = 'caso_liberado'
                 AND x.datos ->> 'motivo' = 'clasificado')
   GROUP BY 1 ORDER BY 1"
```

Los casos afectados dejaron una huella: fueron liberados con motivo «clasificado» y siguen con cero intentos.

**Comprobá y anotá el resultado.** Lo que hay que hacer según lo que dé:

- **Ninguna fila, o solo estudios de prueba:** el defecto no llegó a producir daño. Seguí.
- **Casos de un operativo real:** no hay nada corrupto, hay trabajo que se perdió. Esos casos están en el pool y se van a trabajar de nuevo solos. Avisale a la coordinación de ese estudio cuántos son: los intentos que se hicieron sobre ellos no figuran en la ficha técnica ni en la productividad, y no se pueden recuperar.

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión de B2 (usa `ADMIN_DSN`).

**Antes de migrar, las cuotas.** La `0019` convierte cada cuota en su condición. Se guarda cuántas logradas tiene cada una, para compararlas después, y se miran dos cosas que la harían fallar o cambiar:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT cuota_id, nombre, logradas FROM invoke.cuota_avance ORDER BY 1" | tee ~/cuotas-antes.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT 'clave reservada en el catálogo: ' || clave FROM invoke.propiedad_guia WHERE clave IN ('estrato', 'area')"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT 'cuota por propiedad que no está en el catálogo: ' || e.codigo || ' / ' || q.nombre || ' (' || q.propiedad || ')'
   FROM invoke.cuota q JOIN invoke.estudio e ON e.id = q.estudio_id
   WHERE q.tipo = 'propiedad' AND NOT EXISTS (SELECT 1 FROM invoke.propiedad_guia p WHERE p.clave = q.propiedad)"
```

**Comprobá:**

- El primer comando lista las cuotas (o nada, si no hay) y las guarda en `~/cuotas-antes.txt`.
- El segundo **no imprime nada**. Si imprime una clave, la migración va a fallar: ver «Si algo falla».
- El tercero, lo mismo. Si lista cuotas de un estudio activo real, después de migrar van a contar **cero**: leían una columna cargada «solo para la ficha», y desde C12 una cuota lee el catálogo. Anotalas: después del despliegue hay que crear esa propiedad en el catálogo y volver a cargar la guía con el mapeo. De estudios de prueba o cerrados, seguí.

**La migración.** Es el paso 7.1 de `docs/despliegue.md`:

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.espera_no_discable(), (SELECT count(*) FROM invoke.casos_no_discables)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.regla_telefono(), (SELECT count(*) FROM invoke.propiedad_guia)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT cuota_id, nombre, logradas FROM invoke.cuota_avance ORDER BY 1" > ~/cuotas-despues.txt
diff ~/cuotas-antes.txt ~/cuotas-despues.txt && echo "mismas logradas"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT nombre, momento, condicion FROM invoke.cuota ORDER BY id"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT (SELECT count(*) FROM invoke.latido), (SELECT count(*) FROM invoke.sesiones_vencidas(interval '90 seconds', interval '20 minutes'))"
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0017_telefono_no_discable.sql`, `aplicada 0018_propiedades_guia.sql`, `aplicada 0019_cuotas_como_condicion.sql` y `aplicada 0020_latido_y_cierre_de_sesion.sql`, y termina con `accesos verificados`: la aplicación puede leer la lista nueva, evaluar las condiciones y escribir el latido (sin borrarlo), y no puede escribir la proyección ni el historial del catálogo.
- La primera consulta imprime `04:00:00|0`: la espera de 4 horas, y la lista vacía (nadie usó todavía el motivo nuevo).
- La segunda imprime `{"largos": [8], "primeros": ["2", "4", "9"]}|0`: la regla del teléfono que va a mostrar la pantalla de carga, y el catálogo vacío.
- El `diff` imprime `mismas logradas`. Si difiere, mirá qué cuotas: deberían ser solo las que listó el tercer comando de antes (ver «Si algo falla»).
- La anteúltima lista cada cuota con su condición: un área como `{"op": "in", "args": [{"guia": "area"}, …]}`, una pregunta como `contiene`, y `momento` en `pool` (área y propiedad) o `entrevista` (pregunta).
- La última imprime dos números: `0|N`. Ningún latido todavía (solo los siembra una sesión abierta desde ahora), y `N` sesiones abiertas que el `pacer` nuevo va a cerrar en su primer ciclo: las de puestos que ya no están. Si hay puestos trabajando ahora, también entran en `N`: por eso C3 va después de que recarguen.

Las `0017` y `0018` son aditivas para la versión que sigue corriendo, y la `0020` también: la `sala`, el `pacer` y `ari` viejos no leen el latido, y `invoke.tomar_participante_para` sigue aceptando la llamada sin el umbral. La `0019` no del todo: las cuotas se siguen contando y el pool las respeta, pero la administración vieja ya no puede crear ni editar cuotas hasta la parte C.

### B4. Cuestionarios vigentes que todavía usan `{ficha.x}` o `{"ficha": …}`

**Dónde:** la VM `pbx`, en la misma sesión de B2 y B3 (usa `ADMIN_DSN`). Al final cierra la sesión de `gcloud`.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, e.estado, q.version,
          q.definicion::text LIKE '%{ficha.%' AS en_textos,
          q.definicion::text LIKE '%\"ficha\":%' AS en_condiciones
   FROM invoke.cuestionario_vigente q JOIN invoke.estudio e ON e.id = q.estudio_id
   WHERE q.definicion::text LIKE '%{ficha.%' OR q.definicion::text LIKE '%\"ficha\":%' ORDER BY 1"
gcloud auth revoke --all
```

**Comprobá y anotá el resultado.**

- **Ninguna fila, o solo estudios de prueba o cerrados:** seguí.
- **Un estudio activo de un operativo real con `en_textos`:** desde la parte C, su speech muestra vacío donde decía `{ficha.x}`.
- **Un estudio activo de un operativo real con `en_condiciones`:** desde la parte C, el puesto da error al evaluar esa condición. Es más grave: no lo despliegues sin antes acordar con quien lo diseñó cuándo publicar la versión corregida.

En los dos casos, después del despliegue hay que crear esas propiedades en el catálogo, volver a cargar la guía con el mapeo y publicar una versión con `{guia.x}` y `{"guia": …}`. El editor no deja publicar mientras quede uno.

Salí de la VM con `exit`.

---

## Parte C — Cloud Run y Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C0. Las imágenes y la `sala`

Las tres imágenes se construyen como en `docs/despliegue.md`, paso 11.1, con el commit como etiqueta. Acá se despliega solo la `sala`: `gcloud run services update` cambia la imagen y conserva todo lo demás del servicio (cuenta, red, secretos, variables).

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
for S in sala pacer ari; do gcloud run services describe $S --region=$REGION --format='value(status.latestReadyRevisionName)'; done | tee ~/cloudrun-antes-c16.txt
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
curl -s $SALA_URL/salud
```

**Comprobá:**

- `gcloud builds submit` termina en `SUCCESS`.
- `~/cloudrun-antes-c16.txt` tiene tres líneas, la revisión actual de `sala`, `pacer` y `ari`: son las de «Volver atrás».
- El `update` termina con `Service [sala] revision [sala-…] has been deployed and is serving 100 percent of traffic`, y `curl` responde como antes. Los puestos abiertos se reconectan solos a la `sala` nueva.

### C1. Desplegar Functions y Hosting

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO` y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese. Despliega primero Functions y después Hosting.

### C2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/estacion-reglas.js
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/supervision/estudios/1/no-discables
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/guia-mapeo.js
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/propiedades
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/referencias.js
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/condiciones.js
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/armador.js
curl -s -w '\n%{http_code}\n' -X POST https://$PROYECTO.web.app/api/estudios/1/cuotas/vista-previa
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/estacion/ultimo-cierre
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/latido.js
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/js/filtro.js
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `200`: el puesto nuevo está publicado.
3. `{"error": "falta el token de sesión"}` y `401`: la ruta nueva existe y exige sesión. Si da `404`, Functions quedó en la versión anterior.
4. `200`: la administración nueva está publicada.
5. `{"error": "falta el token de sesión"}` y `401`: las rutas del catálogo existen.
6. `200`: el editor nuevo está publicado.
7. `200`: el armador está publicado.
8. `200`: lo mismo, su otra mitad.
9. `{"error": "falta el token de sesión"}` y `401`: la vista previa de cuotas existe. Si da `404`, Functions quedó en la versión anterior.

10. `{"error": "falta el token de sesión"}` y `401`: el aviso del cierre de sesión existe (C16).
11. `200`: el latido del puesto está publicado.
12. `200`: el filtro de los listados está publicado (C15). Si da `404`, Hosting quedó en la versión anterior.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS). Antes de C3, **todos** los puestos abiertos tienen que haber recargado: los que no, se cierran a los 90 s.

### C3. El `pacer` y `ari`

**Dónde:** tu máquina, en la misma terminal de C0 (usa `ETIQUETA` e `IMG`).

```bash
gcloud run services update pacer --region=$REGION --image=$IMG/pacer:$ETIQUETA
gcloud run services update ari --region=$REGION --image=$IMG/ari:$ETIQUETA
gcloud run services logs read pacer --region=$REGION --limit=30
gcloud run services logs read ari --region=$REGION --limit=30
```

**Comprobá:**

- Los dos `update` terminan sirviendo el 100 % del tráfico.
- Los logs del `pacer` no muestran errores de conexión a la base. Si en B3 había sesiones abandonadas, el primer ciclo las cierra: aparece una línea `sesión del participante N cerrada: sin_latido (hora)` por cada una.
- Los de `ari` muestran `conectado a ARI`. Al reiniciar, `ari` recupera los puestos desde la base y los navegadores reconectan solos (`docs/despliegue.md`, «Actualizar una versión»).

---

## Parte D — Prueba en el puesto y en la supervisión

En el navegador, en `https://invoke-equipos.web.app`, con un estudio activo en preview.

1. **Sin llamada, no se clasifica.** Como encuestador, entrá al estudio y pedí un caso. **Clasificar** y **Empezar encuesta** están apagados y debajo dice «Para clasificar el intento hay que haber llamado. Si el teléfono no se puede discar, usá «Devolver a la cola».». **Devolver a la cola** está habilitado.
2. **Con llamada, sí.** Tocá **Llamar**: **Clasificar** se habilita y la explicación desaparece. Colgá: **Clasificar** sigue habilitado. Clasificá el intento como siempre. En el **Historial** del caso, la próxima vez que salga, figura el intento.
3. **Teléfono no discable.** Con otro caso, sin llamar, tocá **Devolver a la cola**, elegí **El teléfono no se puede discar**, escribí un comentario y tocá **Devolver**. El puesto pasa al caso siguiente.
4. **La lista de la coordinación.** Como supervisor, en la consola de supervisión entrá a **Teléfonos no discables** y elegí el estudio: está el caso del punto 3, con el número, el encuestador y el comentario.
5. **Corregir.** Tocá **Agregar teléfono** y escribí un número inválido (por ejemplo `099 12 34`): aparece el error que explica el formato. Con un número válido, el caso sale de la lista.

Si los cinco puntos dan bien, C11 está desplegado.

Para C12, como administrador, en Administración:

6. **El catálogo.** En **Propiedades de guía**, tocá **Nueva propiedad**: etiqueta `Departamento` (la clave se propone sola, `departamento`), tipo categórica, y agregá las categorías `Montevideo` y `Canelones`. Creala. Probá otra con la clave `Mal Clave`: la pantalla la rechaza antes de mandarla. En **Ver historial** figura el alta con tu nombre.
7. **La carga.** En un estudio de prueba, **Muestra**. Antes de elegir el archivo, el recuadro dice el formato del teléfono, con ejemplos. Cargá un CSV como este, guardado como `prueba-c12.csv`:

   ```
   telefono;Departamento;Notas
   099 111 222;Montevideo;
   099 111 223;Salto;
   0991112240;Canelones;nueve dígitos
   ```

   En el mapeo, `Departamento` aparece **propuesto** hacia la propiedad, con `Montevideo` → Montevideo y `Salto` → «no mapear». **Siguiente: revisar** muestra la línea 4 con el teléfono de 9 dígitos y una fila sin valor en «Departamento» (`Salto`). **Confirmar carga** está apagado hasta tildar «Revisé lo que va a quedar mal…». Confirmá: el resumen repite las mismas cuentas.
8. **Lo que no se puede.** Volvé a **Propiedades de guía**: «Departamento» tiene valores cargados. En **Editar**, la clave y el tipo están bloqueados y no hay botón **Borrar**; se puede desactivar.

Si los ocho puntos dan bien, C12 está desplegado.

Para C13, como investigador, en el **Editor** con el mismo estudio de prueba (o uno con borrador):

9. **Pegar, no escribir.** En una pantalla, poné el cursor en el medio del **Speech** y tocá **+ Propiedad de guía**. Buscá `depar`, elegí «Departamento»: se pega `{guia.departamento}` donde estaba el cursor. Probá **+ Respuesta** en una opción: lista las variables con «Código» y «Etiqueta».
10. **Lo roto se lista y no se publica.** Escribí a mano `{guia.departamento }` (con un espacio antes de la llave) y `{ficha.nombre}` en el speech, **Aplicar** y **Guardar borrador**: el borrador se guarda y arriba aparece «2 referencias rotas» con el bloque, la pantalla y el campo de cada una. **Publicar** dice «No se publicó». Corregí las dos y publicá.
11. **En el puesto.** Activá el estudio de prueba y pedí un caso de la guía del punto 7 con departamento Montevideo: donde dice `{guia.departamento}` el puesto muestra «Montevideo», la etiqueta.

Para C14, en el mismo estudio de prueba, con la propiedad «Departamento» del punto 6:

12. **El armador.** En el **Editor**, abrí una pregunta. «Mostrar solo si» ya no tiene campos para escribir: tocá **+ Condición**, buscá `depar`, elegí «Departamento», operador **es**, valor **Montevideo**. Debajo se lee «Departamento es Montevideo». **Aplicar**, abrí otra pregunta y volvé: la condición está igual. **Ver JSON** muestra `{"op": "==", "args": [{"guia": "departamento"}, "montevideo"]}`. Escribí a mano, en otra pregunta, una condición con **Editar como texto** y `{"op": "==", "args": [{"guia": "noexiste"}, 1]}`: al **Guardar borrador**, la lista de referencias rotas la marca con su campo («mostrar solo si»). Borrala y publicá.
13. **Una cuota antes de discar.** Como administrador, en **Cuotas** del estudio de prueba, **Nueva cuota**: nombre «Montevideo», objetivo `100`, y en la condición «Departamento es Montevideo». Abajo dice «Se controla antes de discar» y la vista previa «1 de 2 casos de la muestra cargada caen en esta cuota» (la línea con el teléfono de 9 dígitos no entró), con el aviso «Cuota imposible con la muestra cargada». Cambiá el objetivo a `0` y creala. En la tabla aparece «Departamento es Montevideo», «antes de discar».
14. **El pool la respeta.** Como encuestador, pedí casos en el estudio de prueba y devolvelos a la cola: sale el de Salto, y el de Montevideo ya no, porque la cuota está llena con objetivo 0. No hace falta llamar. Borrá la cuota al terminar.

Si los catorce puntos dan bien, C14 está desplegado. El estudio de prueba se puede cerrar; la propiedad queda en el catálogo (desactivala si no se va a usar).

Para C16, con el estudio en preview del principio, el encuestador en una ventana y el supervisor en otra (o en otra máquina):

15. **El puesto se fue.** Como encuestador, empezá el turno y quedá **Disponible**. Como supervisor, en **Sala en vivo**, la tarjeta del encuestador no dice «sin señal». Cerrá la pestaña del puesto (no toques «Salir»). Antes de un minuto la tarjeta dice «sin señal hace…», y antes de dos minutos desaparece. Volvé a entrar como encuestador: arriba de la lista de estudios dice «Tu sesión se cerró a las HH:MM porque se perdió la conexión», con la hora en que cerraste la pestaña.
16. **Cerrar desde la sala.** Como encuestador, empezá el turno y pedí un caso, sin llamar. Como supervisor, en la tarjeta, **Cerrar sesión**: la confirmación dice que el caso vuelve a la cola sin contar intento. Confirmá. El puesto muestra «La supervisión cerró tu sesión», vuelve a la elección de estudio y arriba dice «… porque la cerró la supervisión (tu nombre)». El caso vuelve a salir para otro encuestador, sin un intento nuevo en el **Historial**.
17. **Lo que quedó registrado.** En la VM `pbx`, con el `ADMIN_DSN` de la parte B:

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT ocurrido_en, autor, datos ->> 'motivo' FROM invoke.evento WHERE tipo = 'sesion_finalizada' ORDER BY id DESC LIMIT 2"
    ```

    **Comprobá:** dos filas: la de D16 con tu usuario y `supervisor`, y la de D15 con `pacer` y `sin_latido`, a la hora en que cerraste la pestaña (no la de la detección).

Si los diecisiete puntos dan bien, C16 está desplegado. La pausa por una llamada no atendida en power (15 s) se prueba solo con un estudio en power y llamadas reales: está cubierta por los tests y el laboratorio.

Para C15, con las mismas ventanas:

18. **Sin tildes.** Como administrador, en **Usuarios**, escribí el apellido de alguien que lleve tilde, sin la tilde y en minúsculas (por ejemplo «nunez» para «Núñez»): aparece, y a la derecha la cuenta dice «1 de N» con N el total. Escribí `zzzz`: dice «Ningún resultado con este filtro» con **Limpiar filtro**; tocalo y vuelven todos, con la caja vacía. Andá a **Estudios** y volvé a **Usuarios** con un texto puesto: sigue ahí. Recargá la página: se limpió.
19. **La sala se sigue actualizando.** Como supervisor, en **Sala en vivo**, con un encuestador en turno, escribí parte de su nombre en la caja de **Puestos**: queda su tarjeta y la cuenta «1 de N». Esperá medio minuto sin tocar nada: el reloj «en el estado» de la tarjeta sigue corriendo, y el filtro y la cuenta siguen iguales. Elegí **Estado: pausa** con el encuestador disponible: «Ningún resultado con este filtro».
20. **El editor y el puesto.** Como investigador, en el **Editor**, elegí el estudio y escribí el nombre de una variable en **Estructura**: queda la pantalla que la tiene, dentro de su bloque, con la variable resaltada en amarillo y el texto de la pregunta debajo. Como encuestador, en la lista de estudios, la caja de búsqueda está arriba de los botones.

Si los veinte puntos dan bien, el pedido está desplegado entero.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué. No sigas con C: la base queda sin la `0017` y las Functions viejas siguen andando igual |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas: es la garantía de que la aplicación no puede escribir la proyección |
| C2: la ruta nueva da `404` | Functions no se desplegó: repetí C1 con `bash scripts/desplegar_web.sh functions` |
| D1: **Clasificar** está habilitado sin llamada | Hosting viejo o caché del navegador: recargá forzando. Si sigue, `bash scripts/desplegar_web.sh hosting` |
| Un encuestador ve «no se puede clasificar un intento sin llamada» | Es el comportamiento nuevo: tiene el puesto viejo abierto, o no llamó. Que recargue el puesto y, si el número no sirve, use **Devolver a la cola** → **El teléfono no se puede discar** |
| D3: «el caso … no está asignado a ese participante sin llamada» | El caso ya tenía una llamada: se clasifica, no se devuelve |
| D4: la pestaña dice «error interno; quedó registrado» | Logs de Functions (`firebase functions:log --only invoke --project "$PROYECTO"`). Si dicen `relation "invoke.casos_no_discables" does not exist`, la migración no se aplicó: B3 |
| D6: «un cambio en el catálogo de propiedades necesita autor» | Functions viejas contra la base nueva no pueden escribir el catálogo: repetí C1 |
| D6: **Propiedades de guía** no aparece en el menú | Hosting viejo o caché: recargá forzando |
| D10: guarda sin listar nada, o publica con `{ficha.nombre}` | Functions viejas: repetí C1. El editor nuevo contra Functions viejas no recibe la lista |
| D11: el puesto muestra `{guia.departamento}` tal cual, o vacío | Tal cual: Hosting viejo, recargá forzando. Vacío: el caso no tiene valor en esa propiedad (una categoría sin mapear no tiene valor), o es de una guía cargada sin mapeo |
| Al activar aparece «ninguna guía del estudio carga esa propiedad» | Es un aviso, no un error: el estudio quedó activo. Cargá la guía con esa columna mapeada a la propiedad |
| B3: la migración falla con `propiedad_guia_clave_no_reservada` | Hay una propiedad del catálogo que se llama `estrato` o `area`, que desde C14 son las columnas del caso. Si no tiene valores cargados, cambiale la clave desde **Propiedades de guía** con la versión vieja y repetí B3. Si tiene valores, no sigas: hay que decidir con quien la creó |
| B3: el `diff` de las cuotas difiere | Si son las cuotas por propiedad que listó el chequeo previo, es lo esperado (leían lo cargado «solo para la ficha»): creá la propiedad y recargá la guía con el mapeo. Si es otra, anotá cuál y cuánto, y avisá: la conversión está en DI-66 |
| Entre B3 y C, «no se pudo guardar la cuota» en la administración | Es lo esperado: la base ya exige la condición. Seguí con C |
| D12: «Mostrar solo si» sigue con campos para escribir | Hosting viejo o caché: recargá forzando |
| D12: al publicar, «referencia `{"guia": "x"}`» en la lista | La propiedad no existe o está desactivada en el catálogo |
| D13: la vista previa no aparece o da error | Functions viejas (`404` en C2): repetí C1 |
| D7: la carga va directo, sin mapeo | Hosting viejo: recargá forzando. La API nueva sin mapeo carga como antes, así que no hay daño, pero las columnas quedan «solo para la ficha» |
| C0: el `update` de la `sala` falla | La imagen no se construyó: mirá el log de `gcloud builds submit`. La `sala` vieja sigue sirviendo |
| Después de C3, varios puestos vuelven solos a la elección de estudio con «se perdió la conexión» | Tenían el puesto viejo abierto (no recargaron antes de C3): que recarguen y vuelvan a entrar. El caso que tenían volvió a la cola sin intento |
| D15: la tarjeta no dice «sin señal», o no desaparece | Si nunca dice «sin señal», la `sala` es la vieja y no guarda el latido: repetí C0. Si dice «sin señal» pero no desaparece, el `pacer` es el viejo: repetí C3, y mirá sus logs |
| D15: al volver no aparece el motivo | Hosting viejo o caché: recargá forzando. Si `ultimo-cierre` dio `404` en C2, Functions viejas: repetí C1 |
| Un puesto en power queda en pausa sin que nadie la haya pedido | El encuestador no tocó nada en los 15 s siguientes a una llamada que le entregó el discador: la tarjeta lo marca «No atendió la llamada». Es el comportamiento nuevo. Si pasa con alguien que sí atendió, ese puesto tiene el Hosting viejo: que recargue |
| C2: `filtro.js` da `404`, o D18: no hay caja de búsqueda arriba de un listado | Hosting viejo o caché del navegador: recargá forzando. Si sigue, `bash scripts/desplegar_web.sh hosting` |
| D18: la cuenta dice «3 de 40» y faltan cosas que deberían estar | Hay un filtro puesto, quizás un desplegable: **Limpiar filtro** o recargar. El filtro se conserva mientras la página esté abierta |
| La revisión de AMD tiene la columna «Caso» vacía | Functions viejas: repetí C1. Con Hosting nuevo y Functions viejas, el filtro sigue buscando por número |
| D19: el filtro de la sala se borra solo | Hosting viejo en esa pestaña: recargá forzando |
| Un encuestador dice que se le cerró la sesión estando en el puesto | Mirá el motivo que le mostró el puesto. «No hubo actividad durante 20 minutos»: no tocó nada ni tuvo llamada en ese lapso. «Se perdió la conexión»: su red cortó más de 90 s, o el navegador congeló la pestaña (que no la deje en segundo plano minimizada) |

## Volver atrás

Las migraciones no se deshacen. La `0017` solo agrega una función, una vista y un control sobre un motivo que la versión anterior no usa; la `0018`, tablas nuevas que la versión anterior no lee. Lo cargado en el catálogo queda guardado y vuelve a verse al reinstalar la versión nueva.

La `0019` tampoco se deshace, y es la que deja una diferencia con la versión anterior: las cuotas siguen contándose y el pool las sigue respetando por su condición, pero con Functions viejas **no se pueden crear ni editar cuotas** (la base exige `condicion`, que la versión vieja no manda). Las columnas viejas de la cuota (`tipo`, `pregunta`, `propiedad`, `valores`) se conservaron con sus valores, así que la tabla de cuotas vieja las sigue mostrando.

1. **Cloud Run** (C16), antes que nada: el puesto viejo no late, y el `pacer` nuevo lo sacaría del turno a los 90 s. Primero el `pacer`, después la `sala` y `ari`. Las revisiones anteriores están en `~/cloudrun-antes-c16.txt`, en ese orden: `sala`, `pacer`, `ari`.

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(sed -n 2p ~/cloudrun-antes-c16.txt)=100
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(sed -n 1p ~/cloudrun-antes-c16.txt)=100
   gcloud run services update-traffic ari --region=$REGION --to-revisions=$(sed -n 3p ~/cloudrun-antes-c16.txt)=100
   ```

   **Comprobá:** cada comando termina con la revisión anterior sirviendo el 100 % del tráfico. La `0020` queda: el latido deja de actualizarse y nadie lo lee.
2. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. El puesto vuelve a dejar clasificar sin llamada **en el navegador**, pero la API vieja también lo acepta, así que hay que volver Functions también.
3. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   `web/js/config.js` no se pierde: está fuera del repositorio.
4. **VM `pbx`.** No hace falta: el PBX no cambió. Si querés dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c11.commit)`.

Con Functions viejas, **Publicar** vuelve a aceptar referencias rotas, y una versión publicada con `{guia.x}` muestra esas llaves vacías en el puesto: el motor viejo no las conoce. Una condición con `{"guia": …}` o `entre`, publicada con la versión nueva, da error en el puesto viejo: antes de volver atrás, buscalas con la consulta de B4 cambiando `ficha` por `guia`.

C15 se vuelve atrás con Hosting y Functions (pasos 2 y 3): los listados vuelven a mostrarse sin filtro y la revisión de AMD, sin el identificador. No deja nada en la base.

Con el `pacer` viejo, las sesiones vuelven a cerrarse solo con «Salir», y en power un puesto que se fue vuelve a recibir llamadas. **Cerrar sesión** desde la sala desaparece con el Hosting viejo.

Volver atrás reabre el defecto: los intentos clasificados sin llamada vuelven a perderse. Hacelo solo si la versión nueva impide trabajar. Con la versión anterior, una guía cargada con la nueva se sigue trabajando; su ficha en el puesto muestra solo lo que fue «solo para la ficha».
