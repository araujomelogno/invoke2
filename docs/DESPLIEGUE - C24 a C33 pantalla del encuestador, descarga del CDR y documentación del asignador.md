# Desplegar C24 a C33: pantalla del encuestador, descarga del CDR y documentación del asignador — INVOKE 2

Dec 14, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C24 el cuestionario queda en pantalla cuando no hay más casos.md`. Los pasos se siguen en orden. El pedido trae diez cambios:

- **C24.** El cuestionario ya no queda en pantalla cuando no hay más casos (DI-124).
- **C25.** Disparo automático en preview (DI-125).
- **C26.** Devolver a la cola, parametrizable por estudio, y la liberación automática del caso sin número discable (DI-126).
- **C27 a C29.** La fila de acciones del puesto: Calificar llamada, Calificar encuesta, Agendar, Interrumpir y Terminar (DI-127 a DI-129).
- **C30.** La muestra en la ficha (DI-130).
- **C31.** Las notas del caso (DI-131).
- **C32.** La descarga del detalle de llamadas (DI-132).
- **C33.** El documento del asignador (DI-133).

Para un despliegue nuevo, de cero, no hace falta esta guía: `docs/despliegue.md` ya incluye todo.

El pedido nombra la guía `DESPLIEGUE - C24 el cuestionario queda en pantalla.md`. Ese nombre es de antes de sumar C25 a C33. Como los diez cambios se despliegan juntos, la guía es una sola y lleva el título del pedido completo (DI-123).

La guía supone aplicado C21 a C23 (`docs/DESPLIEGUE - C21 a C23 cuota llena, guía desactivada y agendas hard y soft.md`), es decir, la base en la migración `0026`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | La migración `0027`. Trae: <ul><li>Dos parámetros del estudio: `disparo_automatico`, apagado en todos (solo vale en preview, y pasar a otro modo lo apaga), y `permite_devolver`, **encendido en los estudios que ya existen**, así que nada cambia hasta que alguien lo apague.</li><li>Con `permite_devolver` apagado, la base rechaza el salteo común. `invoke.liberar_no_discable` saca de circulación, con autor `sistema`, un caso del que no se puede discar ningún número.</li><li>La tabla `invoke.motivo_interrupcion`, con los cinco motivos frecuentes de una interrumpida (P-C27).</li><li>El hecho `caso_nota` (la nota del caso, 500 caracteres como máximo).</li><li>`invoke.detalle_llamadas` y `invoke.detalle_llamadas_cdr`, el detalle de llamadas sacado del log de eventos. Los pedidos grandes usan la cola de descargas de C20.</li></ul>No toca ningún caso, agenda, reserva ni cuota |
| Functions | Rutas nuevas del puesto: `GET /api/estacion/intento` y, por `POST`, `/api/estacion/calificar-llamada`, `/calificar-encuesta`, `/interrumpir`, `/agendar`, `/terminar`, `/casos/{id}/disparar` y `/casos/{id}/notas`. `siguiente` dispara la llamada si el estudio lo pide y avisa de los casos que liberó. Rutas nuevas de la consola: `/api/detalle-llamadas/{id}/…` (opciones, resumen, descargar, pedir). Las rutas viejas del puesto (`/finalizar`, `/iniciar`) siguen, para las pestañas que no recargaron |
| Hosting | El puesto cambia:<ul><li>La fila de pasos y de acciones, con atajos Alt+letra.</li><li>El cuestionario solo abre con **Acepta**, y se sale de él con Agendar, Interrumpir o **Terminar como…**.</li><li>Las notas del caso y la muestra en la ficha.</li><li>Sin casos, la pantalla de espera limpia.</li><li>Un error que nadie atrapó muestra un aviso con **Recargar**.</li></ul>En Administración, los cinco escalones de discado y **El encuestador puede devolver casos a la cola**. En la consola, **Detalle de llamadas** (también para el investigador), los devueltos de la sala, las notas en agendas y parciales y el motivo de las interrumpidas. El tablero suma tres tarjetas en **Sala** |
| Cloud Run | Se cambia la imagen del trabajo `descargas`, que ahora también arma el CSV de un detalle de llamadas grande. `ari`, `pacer` y `sala` **no cambian** |
| Documentación | `docs/Selección de casos y modos de discado — INVOKE 2.md` (C33): no se despliega |

No cambia nada del PBX, de los secretos ni de `web/js/config.js`.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: contar, migrar a `0027` y comparar | No. Mientras migra (de segundos a un minuto, según el tamaño del log), la base no acepta eventos y los puestos esperan | 10 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | La imagen del trabajo `descargas` | No | 15 minutos (la construcción) |
| E | Prueba | — | 45 minutos |

**No corta llamadas, pero hacelo fuera del horario de sala.** La pantalla del puesto cambia mucho: la fila de acciones reemplaza a **Clasificar** y el cuestionario ya no se abre solo al conectar. Un encuestador que recarga en medio de una entrevista la encuentra distinta. Antes de la próxima jornada, mostrale la fila nueva a la sala (el manual, «La fila de acciones»).

Las partes se pueden hacer en cualquier orden, porque cada una anda con las demás en la versión anterior:

- la `0027` anda con las Functions viejas;
- las Functions nuevas atienden al puesto viejo;
- el trabajo `descargas` nuevo arma igual los ZIP de grabaciones.

El orden de abajo es el natural: la base primero, porque las Functions nuevas llaman a funciones de la `0027`.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte E:
  - un **administrador**, un **supervisor** y un usuario con el rol **investigador**;
  - **un encuestador de prueba** (abajo, Ana) asignado a un **estudio de prueba** activo en preview;
  - al menos cuatro casos pendientes con un teléfono que atienda alguien de Equipos.

  Vas a cambiar el modo de discado del estudio de prueba y vaciar su muestra: no uses un estudio real en campo.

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
ls web/js/config.js db/migrations/0027_puesto_disparo_notas_y_detalle.sql web/js/acciones.js
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los tres archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0027_puesto_disparo_notas_y_detalle.sql && echo "la versión trae C24 a C33"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c24.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra services/ari services/pacer services/sala
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C24 a C33`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**, porque no cambia nada del PBX ni de los servicios que corren.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

### B2. Contar antes de migrar

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

La `0027` no tiene que tocar ningún caso. Se guarda cuántos hay en cada estado para compararlo en B3, y cuántos estudios hay.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" > ~/casos-antes-c24.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.estudio" | tee ~/estudios-antes-c24.txt
cat ~/casos-antes-c24.txt
```

**Comprobá:** imprime cuántos estudios hay y una línea `estado|cantidad` por cada estado de caso (`pendiente`, `asignado`, `agendado`, `cerrado`…).

### B3. Migración

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0027_puesto_disparo_notas_y_detalle.sql` y termina con `accesos verificados`.

Ahora, lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname IN ('estudio_disparo', 'evento_validar_salteo', 'evento_validar_interrupcion', 'evento_validar_nota') ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*), count(*) FILTER (WHERE permite_devolver), count(*) FILTER (WHERE disparo_automatico) FROM invoke.estudio"
cat ~/estudios-antes-c24.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT string_agg(clave, ',' ORDER BY orden) FROM invoke.motivo_interrupcion"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" | diff ~/casos-antes-c24.txt - && echo "los casos no cambiaron"
```

**Comprobá**, consulta por consulta:

1. Los cuatro disparadores: `estudio_disparo`, `evento_validar_interrupcion`, `evento_validar_nota` y `evento_validar_salteo`.
2. `N|N|0`, con `N` igual al número que el `cat` vuelve a mostrar. Todos los estudios pueden devolver casos, como hasta ahora, y ninguno tiene el disparo automático.
3. `corto,llamar_despues,no_seleccionado,audio,otro`.
4. `los casos no cambiaron`, sin ninguna línea de `diff` antes. Si en el medio alguien terminó un caso o pidió uno, puede moverse uno entre estados: ver «Si algo falla».

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`, porque la parte E la vuelve a usar. La parte C va en otra terminal, en tu máquina.

---

## Parte C — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO` y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### C2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in estacion/intento detalle-llamadas/1/opciones; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
for js in acciones.js:CALIFICAR_LLAMADA escalera.js:ESCALONES estacion.js:pintarAcciones supervision.js:pintarDetalle tablero.js:hueco; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `estacion/intento 401` y `detalle-llamadas/1/opciones 401`. Falta el token de sesión, así que el 401 confirma que las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. Cinco números mayores que `0`: la fila de acciones, la escalera de discado, el puesto, la consola y el tablero nuevos están publicados.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a supervisión y administración que recarguen la consola. Un puesto sin recargar sigue andando con la pantalla vieja: las rutas que usa siguen.

---

## Parte D — El trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Solo se usa la de `descargas`: `ari`, `pacer` y `sala` no cambian y no se tocan.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/descargas --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

### D2. Cambiar la imagen del trabajo

La imagen actual queda anotada para «Volver atrás». Un pedido que se esté armando termina con la imagen vieja.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c24.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=descargas" --limit=5 --format='value(textPayload)'
```

**Comprobá:**

- `~/descargas-antes-c24.txt` tiene una línea, la imagen anterior.
- La ejecución termina bien (`Execution [descargas-…] has successfully completed`).
- Los logs muestran `cola vacía: 0 pedidos armados`, o los pedidos que había en la cola, armados. Eso solo prueba que el trabajo arranca y llega a la base: con la cola vacía no se abre ningún ZIP. La prueba de verdad es pedir una descarga y abrir el archivo (C53, DI-147). Con esta imagen, una descarga de grabaciones todavía falla al cerrar el ZIP: el arreglo está en `docs/DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md`.

---

## Parte E — Prueba

**Dónde:** el navegador, con el estudio de prueba. Las consultas van en la sesión de la VM de B (con `ADMIN_DSN`); cambiá `CASO` por el número de caso que corresponda. Para ver qué escribió cada paso:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, datos ->> 'codigo', datos ->> 'disparo', datos ->> 'motivo_frecuente', datos ->> 'texto' FROM invoke.evento WHERE caso_id = CASO ORDER BY id"
```

**Comprobá:** lista los hechos del caso en orden, uno por línea. Abajo, cada paso dice qué tiene que aparecer.

### C30, C31 y la fila de acciones (C27 a C29)

1. Ana pide caso. **Comprobá:**
   - La ficha muestra **Muestra** con el nombre del archivo de carga.
   - Arriba de la entrevista, los pasos **Sin llamada · Llamando · Calificar la línea · Calificar la encuesta · En encuesta** y la fila **Calificar llamada**, **Calificar encuesta**, **Agendar** e **Interrumpir**, todas apagadas. Al pasar el mouse por **Interrumpir** dice «Solo se puede interrumpir una entrevista en curso».
   - No hay ningún botón **Clasificar**.
2. En **Notas del caso**, Ana escribe «preguntar por Marta» y toca **Guardar nota**. **Comprobá:** la nota aparece con su nombre y la hora, y el contador baja mientras escribe. En la consulta, una línea `caso_nota|||` con el texto.
3. Ana toca **Llamar** y atienden. **Comprobá:** el paso pasa a **Calificar la línea** y se prende **Calificar llamada** (Alt+L). Elegí **4 Contesta**: se abre **Calificar encuesta**, con **Acepta**, **No es un hogar**, **Rechazada** y **No cumple condición**.
4. **Acepta.** **Comprobá:** recién ahora se abre el cuestionario. Quedan **Agendar** e **Interrumpir**. En la consulta aparecen `disposicion_telefono|4` y `encuesta_iniciada`.
5. **Interrumpir** (Alt+I), motivo **Otro**. **Comprobá:** sin observaciones no deja confirmar. Escribí algo y confirmá: el puesto pasa al caso siguiente, y la consulta muestra `disposicion_encuesta|7||otro|`.
6. Con otro caso, llamá, **4 Contesta**, **Acepta** y **Agendar** (Alt+A), con una nota en el agendado. **Comprobá:** ninguna clase viene marcada. Con **Es una preferencia** queda guardado, y en **Agendas y asignación** la fila muestra la nota.

### C25. Disparo automático

7. En Administración, en el estudio de prueba, elegí el escalón **Preview con disparo automático** y guardá. **Comprobá:**
   - Se ven cinco escalones, de **Manual** a **Predictivo**.
   - Los parámetros del pacer solo aparecen en Power y Predictivo.
   - El listado de estudios dice «Preview con disparo automático».
8. Ana recarga y pide caso. **Comprobá:**
   - La llamada sale sola. Aparece una sola vez «En este estudio la llamada sale sola al llegar el caso: no hace falta tocar «Llamar»».
   - No hay botón **Llamar**.
   - En la consulta, `llamada_originada||automatico`.

   Calificá la línea como **9 Contestador** para cerrar el intento. Volvé el estudio a **Preview**.

### C26. Devolver a la cola

9. En el estudio de prueba, destildá **El encuestador puede devolver casos a la cola** y guardá. Ana recarga y pide caso. **Comprobá:** la ficha no tiene **Devolver a la cola**. Volvé a tildarlo.
10. En la consola, **Sala**. **Comprobá:** en la fila de Ana dice «· devolvió N», y el filtro **Devolvió casos** la deja o la saca.

### C24. Sin más casos

11. Dejá un solo caso disponible en el estudio de prueba (asignale los demás a otro encuestador o cerrales la guía). Ana lo pide, llama, califica **4 Contesta** y después **Rechazada**. **Comprobá:**
    - El panel pasa a «Listo para el próximo caso» con **Pedir caso**.
    - El cuestionario y la fila de acciones ya no están.
    - Aparece «No hay casos disponibles en este momento».
    - La consola del navegador (F12) no muestra ningún error.
12. **Pedir caso**. **Comprobá:** vuelve el aviso y la pantalla queda igual.

### C32. Detalle de llamadas

13. Entrá a la consola como el **investigador**. **Comprobá:** solo aparece **Detalle de llamadas**, sin la sala ni las agendas.
14. Elegí el estudio de prueba y el día de hoy. **Comprobá:**
    - Antes de bajar, dice cuántas llamadas son y cuánto pesa más o menos.
    - **Bajar** descarga un CSV que se abre en Excel con las tildes bien, separado por `;`, con una fila por cada llamada de los pasos anteriores.
    - Con el formato **CDR anterior** aparece el aviso de que ese formato se retira con el tablero viejo.

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT tipo, datos ->> 'formato', datos ->> 'llamadas' FROM invoke.evento WHERE tipo = 'detalle_llamadas_descargado' ORDER BY id DESC LIMIT 2"
    ```

    **Comprobá:** una línea por cada descarga, con el formato y la cantidad de llamadas.
15. Un rango sin llamadas (un día del año pasado). **Comprobá:** dice 0 llamadas y **Bajar** queda apagado.

### Tablero

16. En el **Tablero**, **Sala** del estudio de prueba, con el período de hoy. **Comprobá:**
    - Están las tarjetas **Del caso a la llamada (preview)**, con una fila «Salió sola» que cuenta la llamada del paso 8, **Devueltos a la cola** e **Interrumpidas por motivo**, con «Otro» del paso 5.
    - **Exportar a Excel** trae las hojas «Del caso a la llamada», «Devueltos a la cola» e «Interrumpidas por motivo».

### Exportación

17. En **Exportar** del estudio de prueba. **Comprobá:** arriba del botón está el aviso de que la exportación incluye las notas del caso.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué. Se aplica en una transacción, así que se deshizo entera y la versión que sigue corriendo anda como antes. No sigas con C: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: la consulta 2 no da `N|N|0` | Algún estudio quedó sin poder devolver casos o con el disparo prendido: la migración no corrió entera. Pasale a desarrollo el resultado de `SELECT id, codigo, modo_discado, permite_devolver, disparo_automatico FROM invoke.estudio` |
| B3: el `diff` de los casos muestra líneas | Si la sala estaba trabajando, un caso pasa de `asignado` a `cerrado` o de `pendiente` a `asignado`: es normal. Una diferencia de más de dos o tres casos no debería pasar, porque la `0027` no toca casos: pasásela a desarrollo |
| C2: alguna ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| C2: algún número da `0`, o en E1 sigue el botón **Clasificar** | Hosting viejo o caché del navegador: recargá forzando |
| D2: la ejecución falla | `gcloud logging read` (el último comando de D2) dice por qué. Si no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`) |
| E3: **Calificar llamada** apagado con la llamada atendida | Si el detector de contestador dijo «persona», es lo esperado (P-C29): la línea ya es 4 y se pasa directo a **Calificar encuesta**. Si no, la llamada todavía no figura como conectada: esperá unos segundos |
| E5: «motivo de interrupción desconocido» | Hosting y Functions de versiones distintas: repetí C1 |
| E8: la llamada no sale sola y la ficha dice «La llamada no salió: …» con **Reintentar** | El motivo lo dice: casi siempre, el audio del puesto no está conectado. Probá el audio desde el puesto y tocá **Reintentar** |
| E8: la llamada no sale sola y no dice nada | El estudio no quedó en **Preview con disparo automático**: revisá el paso 7. Si el estudio estaba en otro modo, la base lo apaga |
| E11: queda el cuestionario o un aviso «Algo falló» | Hosting viejo en ese navegador: recargá forzando y repetí. Si sigue, pasale a desarrollo lo que muestra la consola (F12) |
| E13: el investigador no ve **Detalle de llamadas**, o dice que no tiene acceso | El usuario tiene que estar activo y con el rol investigador (Administración → Usuarios). Si lo está, recargá forzando |
| E14: la descarga dice «más de 50000 se arman aparte» | Es lo esperado con más de 50 000 llamadas: el pedido va a **Mis descargas** y lo arma el trabajo de D |

## Volver atrás

La migración no se deshace. Lo que agrega no cambia nada mientras los dos parámetros nuevos estén como los dejó (devolver encendido, disparo apagado), y las Functions y el Hosting viejos andan con ella.

1. **Los parámetros.** Antes de volver el Hosting, y mientras la administración nueva siga publicada, dejá cada estudio que se haya cambiado en **Preview**, **Power**, **Predictivo** o **Manual** (sin disparo automático) y con **El encuestador puede devolver casos a la cola** tildado. Si no, el puesto viejo ofrece **Saltar** y la base lo rechaza. Comprobá en la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT count(*) FROM invoke.estudio WHERE disparo_automatico OR NOT permite_devolver"
   ```

   **Comprobá:** `0`.
2. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
3. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

4. **El trabajo `descargas`.** Un pedido de detalle que quede en la cola falla con la imagen vieja («ninguna grabación del pedido está en el bucket»). Los pedidos de grabaciones andan igual.

   ```bash
   source ~/invoke-despliegue.env
   gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c24.txt)
   ```

   **Comprobá:** termina sin error, y `gcloud run jobs describe descargas --region=$REGION` muestra la imagen anterior.
5. **VM `pbx`.** Para dejar el repositorio de la VM como estaba: `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c24.commit)`. El PBX no cambió.

Con la versión anterior **siguen** las notas y las interrumpidas ya escritas, que quedan en el log y vuelven a verse al redesplegar. **Se pierden:**

- en el puesto: la fila de acciones, las notas y la muestra en la ficha;
- en la consola: el disparo automático y el detalle de llamadas;
- en el tablero: las tres tarjetas;
- el arreglo de C24: la pantalla vuelve a trabarse cuando se agota la muestra.
