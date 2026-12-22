# Desplegar C70 a C80: editor de cuestionarios, lista negra y diccionario — INVOKE 2

Dec 22, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C70 a C80 editor de cuestionarios, lista negra y diccionario.md`. Los pasos se siguen en orden. El pedido trae once cambios:

- **C70. El estudio se busca en el editor**, por código, nombre o cliente, contra el servidor y con tope. Sin escribir nada, muestra los estudios que esa persona editó hace poco.
- **C71. La estructura del cuestionario pasa a la barra lateral.** El formulario gana ancho; la vista previa queda igual. En pantallas angostas la barra se pliega.
- **C72. Se ve quién más tiene abierto el cuestionario**, con nombre y desde cuándo. Avisa, no bloquea.
- **C73. Listas de opciones en la librería**: se guardan desde una pregunta cerrada con sus códigos y se insertan en otra, al final o reemplazando.
- **C74. Una pregunta puede marcarse «El simulador no la responde»**: el simulador la deja vacía.
- **C75. Una pantalla que se queda sin preguntas visibles y sin texto no se muestra**, ni en el puesto, ni en la vista previa, ni en el simulador.
- **C76. Traer un cuestionario entero** de otro estudio, en el mismo diálogo de «Traer de otro estudio»: reemplaza el borrador, con confirmación.
- **C77. Lista negra reportada y validada.** El encuestador reporta un número con un motivo del catálogo; el número **sigue saliendo** hasta que la supervisión lo valida. La supervisión valida o descarta en bloque, da de baja y ve el historial de cada número. El catálogo de motivos lo administra el administrador.
- **C78. Los links de prueba del cuestionario se ven en el editor**, con «Generar otro link» en un clic. El link se sigue mostrando una sola vez.
- **C79. Un solo Guardar.** El formulario del elemento no tiene más «Aplicar»: lo que se edita entra al borrador enseguida y queda en el navegador hasta guardarlo. Si al volver el servidor tiene algo más nuevo, el editor pregunta.
- **C80. Administración de disposiciones.** El administrador clona la versión vigente del diccionario, la edita (etiquetas, comportamiento, símbolo de cálculo, qué disposiciones quedan) y la publica como una versión nueva. La migración publica la **versión 2**: la 1 sin los estados extendidos 13 a 17. Supervisión e investigación ven el diccionario sin editarlo. El cierre de un caso «no discable» (C11) pasa a ser siempre con 20 «Filtrada».

Los once van en una sola versión y en esta guía. Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión y no hace falta este documento.

La guía supone aplicado C64 a C69 (`docs/DESPLIEGUE - C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md`), es decir, la base en la migración `0034`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Tres migraciones:<ul><li>`0035` (C72 y C73): la tabla efímera `presencia_editor` (quién tiene abierto el editor; **no es un hecho**, no va a `evento`) con su función `presencia_editor_latir`, y el tipo `opciones` en la librería.</li><li>`0036` (C77): cuatro tipos de evento nuevos (`lista_negra_reporte`, `lista_negra_validada`, `lista_negra_descartada`, `lista_negra_baja`); el catálogo `motivo_lista_negra` con tres motivos iniciales; la columna `lista_negra.origen` (`disposicion` o `reporte`); la vista `lista_negra_pendientes`; el disparador que valida cada reporte (el número es del caso, el motivo está activo, no está ya en la lista), y `lista_negra_historial`. **Un reporte no bloquea nada**: la lista que lee el discador solo cambia con una validación, una baja o el «No volver a llamar» de siempre.</li><li>`0037` (C80): el borrador del diccionario, las funciones que lo revisan y lo publican, un disparador que impide editar una versión publicada, y la **versión 2** del diccionario, publicada por la migración. **Ningún estudio existente cambia de versión** (regla 12); los estudios nuevos toman la última. El cierre de un caso «no discable» queda en la base como un `disposicion_encuesta` 20 con origen `no_discable`.</li></ul>No toca ningún caso, respuesta, cuota ni reporte |
| Functions | Rutas nuevas:<ul><li>C70 y C72: `GET /api/editor/estudios`, `POST` y `DELETE /api/editor/estudios/{id}/presencia`.</li><li>C77: `GET`/`POST /api/lista-negra/motivos`, `DELETE /api/lista-negra/motivos/{id}`, `POST /api/estacion/casos/{id}/lista-negra`, y en supervisión `GET /api/supervision/lista-negra`, `…/pendientes`, `…/historial`, `POST …/resolver` y `…/baja`.</li><li>C78: `GET /api/cuestionarios/{id}/links-prueba`.</li><li>C80: `GET /api/diccionario`, `GET /api/diccionario/versiones/{id}`, `POST`, `PATCH` y `DELETE /api/diccionario/borrador`, `POST /api/diccionario/borrador/publicar`, y `POST /api/supervision/casos/{id}/cerrar-no-discable`.</li></ul>El motor del cuestionario del servidor sigue la regla de C75 |
| Cloud Run | **Solo `sala`** cambia: le manda al puesto la ficha del caso, que ahora dice si un teléfono está reportado. `ari`, `pacer` y `descargas` no cambian |
| Hosting | El editor nuevo (C70 a C79); en el puesto, **Reportar** y la marca **Reportado** en cada teléfono; en la sala, **Lista negra** y **Disposiciones**; en administración, **Motivos de lista negra** y **Disposiciones** |

No cambia nada del PBX, de las variables de Functions ni de `web/js/config.js`.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: revisar cuestionarios y migrar a `0037` | No. Mientras migra (segundos), la base no acepta eventos y los puestos esperan | 15 minutos |
| C | Cloud Run: la imagen de `sala` | No. Los puestos y la sala reconectan solos en segundos | 15 minutos |
| D | Functions y Hosting | No | 10 minutos |
| E | Prueba de C70 a C80 | No | 40 minutos |

**Se puede hacer en horario de sala**, salvo por un detalle de C75: las pantallas que el motor nuevo deja de mostrar (B2) cambian el recorrido de las entrevistas que empiecen después de D. Si B2 lista alguna pantalla «con reglas» de un estudio en campo, hacelo fuera de horario y avisale a investigación antes.

Las partes van en orden y **D va enseguida de B.** Las migraciones andan con las Functions viejas.

**Una advertencia sobre la `0036` y la `0037`.** Reemplazan los disparadores que corren al escribir cada evento y agregan una columna a `lista_negra`. Como pasó con la `0027` y la `0034`, las conexiones abiertas del `pacer` conservan planes preparados y, durante unos minutos, su log puede mostrar `cached plan must not change result type`. **Se cura solo** y no amerita volver atrás: ver «Si algo falla».

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte E:
  - un usuario **administrador**, uno **supervisor** y **dos investigadores** (abajo, Inés y Pablo), cada uno en su navegador;
  - **un encuestador de prueba** (abajo, Ana) asignado a un **estudio de prueba** activo con casos pendientes (abajo, «Prueba A»), y con un cuestionario publicado en ese estudio;
  - otro estudio con una versión publicada del cuestionario (abajo, «Prueba B»), para traerlo entero.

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
ls web/js/config.js db/migrations/0035_editor_presencia_y_listas.sql db/migrations/0036_lista_negra_reportada.sql db/migrations/0037_administracion_de_disposiciones.sql web/js/diccionario.js web/js/lista-negra-reglas.js
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los seis archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0037_administracion_de_disposiciones.sql && echo "la versión trae C70 a C80"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c70.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk services
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C70 a C80`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX ni el código de los servicios. (`sala` cambia por el núcleo `invoke/` que empaqueta, no por `services/`.)
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c70.commit)`.

### B2. La foto de antes y las pantallas que C75 deja de mostrar

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

La `0036` y la `0037` reemplazan los disparadores de los eventos. Tienen que dar exactamente lo mismo, así que antes de migrar se anotan, a un instante fijo (`CORTE`), los conteos de todos los estudios, la versión del diccionario de cada uno y la lista negra. Después, el script de C75 dice qué pantallas de los cuestionarios actuales el motor nuevo deja de mostrar.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()")
echo "$CORTE" | tee ~/corte-c70.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$CORTE') FROM invoke.estudio ORDER BY id" > ~/conteos-antes-c70.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT numero_normalizado FROM invoke.lista_negra ORDER BY 1" > ~/lista-negra-antes-c70.txt
wc -l ~/conteos-antes-c70.txt ~/lista-negra-antes-c70.txt
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/revisar_cuestionarios.py --vacias' | tee ~/vacias-c70.txt
```

**Comprobá:**

- El `echo` muestra una fecha y hora, y `wc -l` cuenta una línea por estudio en los conteos y una por número en la lista negra.
- El script termina con una lista (puede estar vacía) de pantallas por estudio y versión. Cada una es una pantalla cuyas preguntas pueden quedar todas ocultas y que no tiene texto propio: hoy se muestra en blanco y, desde la parte D, se salta. **Las marcadas «con reglas»** tienen reglas de flujo que, al saltarse la pantalla, no corren: el recorrido de esas entrevistas puede cambiar. Si alguna es de un estudio en campo, mostrásela a investigación antes de seguir: o le agregan un texto a la pantalla (entonces se sigue mostrando) o confirman que está bien saltarla.

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0035_editor_presencia_y_listas.sql`, `aplicada 0036_lista_negra_reportada.sql` y `aplicada 0037_administracion_de_disposiciones.sql`, y termina con `accesos verificados`.

Ahora, lo que dejó la migración, y la comparación con la foto de B2:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$(cat ~/corte-c70.txt)') FROM invoke.estudio ORDER BY id" | diff ~/conteos-antes-c70.txt - && echo "los conteos y las versiones no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT numero_normalizado FROM invoke.lista_negra ORDER BY 1" | diff ~/lista-negra-antes-c70.txt - && echo "la lista negra no cambió"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT origen, count(*) FROM invoke.lista_negra GROUP BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT string_agg(nombre, ' / ' ORDER BY id) FROM invoke.motivo_lista_negra WHERE activo"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT version, publicada_por, basada_en FROM invoke.version_diccionario ORDER BY version" -c \
  "SELECT invoke.ultima_version_diccionario()" -c \
  "SELECT string_agg(codigo::text, ',' ORDER BY codigo) FROM invoke.disposicion_encuesta WHERE version_diccionario = 2"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT has_table_privilege('invoke_app', 'invoke.presencia_editor', 'INSERT'), has_table_privilege('invoke_app', 'invoke.lista_negra', 'INSERT'), has_table_privilege('invoke_app', 'invoke.version_diccionario', 'INSERT')"
```

**Comprobá**, consulta por consulta:

1. `los conteos y las versiones no cambiaron`, sin ninguna línea de `diff` antes: ningún estudio cambió de versión del diccionario y ningún reporte se movió.
2. `la lista negra no cambió`.
3. Una línea, `disposicion|` y la cantidad de números: todos los que había vienen del «No volver a llamar».
4. `Número equivocado / Trato agresivo / Fuera del marco del estudio`.
5. Dos líneas de versiones: `1|migracion_0002|` y `2|migracion_0037|1`; después `2` (la vigente para estudios nuevos), y los códigos de encuesta de la versión 2, `1,2,3,4,5,6,7,8,18,20,21,22,50`: los de la 1 **sin 13, 14, 15, 16 ni 17**.
6. `t|f|f`: la aplicación escribe su presencia, pero la lista negra y las versiones del diccionario las escribe solo la base.

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Cada migración se aplica en una transacción: la que falló se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el 1 o el 2 muestran diferencias, **no sigas**: guardá la salida del `diff` y pasásela a desarrollo. No publiques las partes C y D.

**Volver atrás:** las migraciones no se deshacen. Lo que agregan no cambia nada para la versión que sigue corriendo: ver «Volver atrás», al final.

### B4. El pacer, unos minutos después

**Dónde:** tu máquina, en otra terminal.

```bash
source ~/invoke-despliegue.env
gcloud run services logs read pacer --region=$REGION --limit=50
gcloud run services logs read pacer --region=$REGION --limit=50 | grep -c "cached plan must not change result type"
```

**Comprobá:** en los primeros minutos después de B3, el log puede mostrar `cached plan must not change result type`: **se cura solo**. Repetí los dos comandos diez minutos después de B3: el segundo da `0` y el log muestra al `pacer` dando vueltas sin errores. Si a los quince minutos sigue apareciendo, ver «Si algo falla».

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: la parte E la vuelve a usar. Las partes C y D van en otra terminal, en tu máquina.

---

## Parte C — Cloud Run: `sala`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usa solo la de `sala`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/sala --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1.

### C2. Cambiar la imagen

`gcloud run services update` cambia la imagen y conserva cuenta, red, secretos y variables. La revisión actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROYECTO/invoke
gcloud run services describe sala --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/sala-antes-c70.txt
gcloud run services update sala --region=$REGION --image=$IMG/sala:$ETIQUETA
gcloud run services logs read sala --region=$REGION --limit=30
```

**Comprobá:**

- El `tee` muestra la revisión anterior: es la de «Volver atrás».
- El `update` termina sirviendo el 100 % del tráfico.
- El log de `sala` no muestra errores. Los puestos y la sala reconectan solos; las llamadas en curso siguen, porque el audio no pasa por `sala`.

Un minuto después, en la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT servicio, revision, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'sala'" -c \
  "SELECT invoke.salud_sistema()"
```

**Comprobá:** una línea de `sala` por instancia, con su revisión nueva y `hace_s` menor que 60. La salud da `t`.

**Volver atrás:** «Volver atrás», al final, punto 2.

---

## Parte D — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### D2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in editor/estudios diccionario lista-negra/motivos supervision/lista-negra/pendientes cuestionarios/1/links-prueba; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -o /dev/null -w "POST presencia %{http_code}\n" -X POST https://$PROYECTO.web.app/api/editor/estudios/1/presencia
for js in editor_modelo.js:recuperacionLocal lista-negra-reglas.js:AVISO_REPORTE diccionario-reglas.js:porQueObligatoria diccionario.js:montarDiccionario editor.js:enVivo; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Cinco líneas con `401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. `POST presencia 401`.
4. Cinco números mayores que `0`: el editor, el puesto, la sala y administración están publicados.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a supervisión, administración e investigación que recarguen sus pantallas. **A investigación, además:** el editor ya no tiene «Aplicar» en el formulario y guarda con un solo **Guardar** (ver «Editor de cuestionario» en `docs/manual.md`).

**Si algo falla:**

- Si alguna ruta da `404`, Functions no se desplegó: `bash scripts/desplegar_web.sh functions`.
- Si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o `bash scripts/desplegar_web.sh hosting`.

---

## Parte E — Prueba

**Dónde:** el navegador, con los usuarios de «Antes de empezar», y la terminal de la VM para las consultas.

### C70, C71 y C72. Buscar, la barra lateral y la presencia

1. Inés abre el **Editor**: el buscador ya está abierto y lista estudios sin que escriba nada (sus recientes, si editó alguno, y los demás). Escribe parte del código de Prueba A, o del cliente: queda en la lista; lo elige (R70.1 a R70.3).
2. La **estructura** está en la barra lateral oscura, con el filtro, las marcas (🔀, 🔁, ⓘ, 💬) y **+ Bloque**. El formulario usa el resto y la vista previa tiene el ancho de siempre. Con la ventana angosta (menos de 1100 px), **☰ Estructura** la muestra y **«** la pliega (C71).
3. Pablo, en su navegador, abre el mismo estudio: arriba dice «También lo tiene abierto Inés (desde …)». En menos de 20 segundos Inés ve lo mismo con Pablo. Pablo cierra la pestaña: a Inés el aviso se le va en menos de un minuto (R72.1, R72.2).
4. En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.presencia_editor" -c \
  "SELECT count(*) FROM invoke.evento WHERE ocurrido_en > now() - interval '10 minutes' AND tipo ~ 'editor|presencia'"
```

**Comprobá:** el primero da 1 o más (la presencia está en su tabla); el segundo `0`: la presencia no es un hecho (R72.4).

### C79. Un solo Guardar

5. Inés cambia el texto de una pregunta: **sin apretar nada**, la estructura y la vista previa lo muestran y arriba aparece «Cambios sin guardar desde …» (R79.1, R79.4). El formulario no tiene **Aplicar**.
6. Cambia otra pantalla y cierra la pestaña (el navegador pregunta si salir: sí). Vuelve a abrir el editor y el estudio: dice «Se recuperaron tus cambios sin guardar» y los dos cambios están (R79.3).
7. Mientras tanto Pablo cambia algo y **Guardar**. Inés recarga y vuelve a abrir el estudio: el editor avisa que quedaron cambios suyos en el navegador y que lo guardado es más nuevo, y ofrece **Quedarme con lo guardado** o **Recuperar lo mío** (R79.7). Elige **Recuperar lo mío** y **Guardar**: aparece el aviso de siempre de que alguien guardó en el medio, con **Ver la diferencia** (R79.6). Elige **Recargar y perder lo mío**.
8. Los diálogos de condición, columna y pegar opciones siguen teniendo su botón (ahora **Usar esta condición**, **Listo** y **Cargar en la lista**).

### C73, C74 y C75. Opciones en la librería, el simulador y las pantallas vacías

9. En una pregunta cerrada, **Guardar la lista en la librería**: el diálogo dice que se guardan códigos, textos y marcas, y si alguna opción tenía condición avisa que eso no se guarda. En otra pregunta cerrada, **Insertar lista de la librería**: antes de **Insertar** dice cuántas se agregan al final (o cuántas se reemplazan, con la otra opción) (R73.1 a R73.4).
10. Una pregunta con **El simulador no la responde** marcada: **Simular** deja esa variable vacía en todas las entrevistas (C74).
11. Si B2 listó alguna pantalla de Prueba A, recorré en la vista previa un camino que la deje sin preguntas visibles: se salta. Una pantalla con texto propio se sigue mostrando aunque no le quede ninguna pregunta (C75).

### C76 y C78. Traer entero y los links de prueba

12. **Traer de otro estudio** → buscá Prueba B → versión → **Traer entero (reemplaza el borrador)**: aparece la confirmación. **Cancelar** no cambia nada. Repetí y **Sí, reemplazar el borrador**: la estructura es la de Prueba B entera. Ctrl+Z lo deshace. **No guardes** (R76.1 a R76.3).
13. **Links de prueba**: lista los de este cuestionario con estado y contadores, sin el link. **Generar otro link**: aparece el link una sola vez, con **📋 Copiar el link** y el aviso de que no se recupera (R78.1 a R78.3). Abrí el link en otra ventana: anda. Generá otro: el primero **sigue andando** (R78.5).
14. Descartá los cambios del editor (no guardes).

### C77. Lista negra reportada y validada

15. El administrador abre **Administración → Motivos de lista negra**: los tres motivos. Agrega «Prueba de despliegue».
16. Ana, en Prueba A, con un caso en mano: **Reportar** junto a un teléfono, motivo «Prueba de despliegue». El puesto dice que el número **sigue saliendo** hasta que lo valide la supervisión y el teléfono queda con **Reportado** (R77.1, R77.2). Clasificá el intento como siempre.
17. El supervisor abre **Sala → Lista negra → Pendientes**: el número aparece bajo «Prueba de despliegue», con quién lo reportó. Lo marca y **Descartar**, con una nota. Desaparece de pendientes.
18. Ana lo vuelve a reportar (u otro número). El supervisor lo **Valida**: pasa a **En la lista**. **Historial** muestra el reporte, el descarte y la validación con autor y hora. **Dar de baja** con una nota lo saca (R77.3 a R77.8).
19. En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, datos ->> 'numero_normalizado', autor FROM invoke.evento WHERE tipo ~ '^lista_negra_' ORDER BY id DESC LIMIT 6" -c \
  "SELECT count(*) FROM invoke.lista_negra_pendientes"
```

**Comprobá:** los hechos de los pasos 16 a 18, de abajo hacia arriba, cada uno con su autor; pendientes `0`.

20. El administrador da de baja el motivo «Prueba de despliegue»: deja de ofrecerse al reportar y el historial lo sigue mostrando.

### C80. Disposiciones

21. El supervisor abre **Sala → Disposiciones**: ve las versiones (la 2 dice «vigente») y la tabla, sin poder editar. El investigador, en **Administración → Disposiciones**, lo mismo.
22. El administrador, en **Administración → Disposiciones → Clonar para editar**: aparece el borrador basado en la versión 2. Cambia la etiqueta de una disposición; desmarca la 4 de teléfono: aparece el problema «Falta la disposición de teléfono 4 «Contesta»…» y **Publicar** no deja. Volvé a marcarla. Cambiá un símbolo de cálculo: aparece el aviso de que cambia el mapeo AAPOR y hay que actualizar el documento de fórmulas. **Descartar** el borrador: **no publiques** una versión 3 de prueba, porque las versiones publicadas no se borran (regla 12).
23. Un caso «no discable» (C11) que el supervisor cierra desde la sala queda con **20 · Filtrada**, sin elegir de una lista.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: el script de vacías falla | Es solo lectura: el mensaje dice qué cuestionario no pudo leer. Pasáselo a desarrollo; no frena la migración, pero investigación no sabrá qué pantallas se saltan |
| B3: la migración falla | El mensaje dice por qué. La migración que falló se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: «los conteos y las versiones no cambiaron» o «la lista negra no cambió» no aparece | Un disparador nuevo movió un número. No despliegues C ni D; pasale el `diff` a desarrollo |
| B4: `cached plan must not change result type` en el `pacer` | **Es esperable los primeros minutos** y se cura solo. **No vuelvas atrás.** Si a los quince minutos sigue, forzá conexiones nuevas con una revisión de la misma imagen: `gcloud run services update pacer --region=$REGION --update-env-vars=INVOKE_RENOVADO=c70` |
| C2: `sala` no late | Mirá su log: `gcloud run services logs read sala --region=$REGION --limit=50`. Volvé a la revisión anterior («Volver atrás», punto 2) |
| D2: alguna ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| E1: el buscador no lista nada | Functions viejo: `/api/editor/estudios` da `404`. Repetí D1 |
| E3: no aparece el aviso de presencia | El navegador de Pablo tiene el Hosting viejo: recargá forzando. Sin `presencia_editor` (E4 da `0`), la `0035` no se aplicó |
| E6: no se recuperan los cambios | El navegador no deja guardar datos del sitio (modo privado o bloqueado): el editor sigue andando como antes, solo en memoria |
| E16: «Reportar» no aparece en el puesto | Hosting viejo en ese puesto: recargá forzando |
| E16: el teléfono no queda «Reportado» al recibir el próximo caso | `sala` sigue en la imagen anterior: repetí C2 |
| E16: «ese número no es de este caso» o «elegí un motivo de la lista» | Es la base validando el reporte: el teléfono cambió o el motivo se dio de baja. Recargá el puesto |
| E22: «una versión publicada del diccionario no se edita» | Alguien intentó cambiar una versión publicada a mano: es la regla 12. Los cambios van en un borrador |

## Volver atrás

Las migraciones no se deshacen. Lo que agregan no cambia nada para la versión anterior:

- La `0035` agrega una tabla y una función que la versión anterior no usa, y un tipo más que la librería acepta.
- La `0036` deja la lista negra con los mismos números (B3, 2). Los reportes que se hicieron quedan como hechos y no bloquean nada; los números **validados** con la versión nueva siguen en la lista con la anterior. Si vas a volver, revisá antes en **Lista negra → En la lista** los de origen «Reporte validado».
- La `0037` deja cada estudio existente en su versión del diccionario. Los estudios creados después de la migración toman la versión 2, que la versión anterior lee como cualquier otra. Las versiones publicadas no se borran.

1. **Functions y Hosting.** Hosting: consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Functions, en tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/editor/estudios` da `404`.
2. **`sala`.** En tu máquina, con la revisión de C2:

   ```bash
   source ~/invoke-despliegue.env
   gcloud run services update-traffic sala --region=$REGION --to-revisions=$(cat ~/sala-antes-c70.txt)=100
   ```

   **Comprobá:** termina con la revisión anterior sirviendo el 100 % del tráfico.
3. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c70.commit)`.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: una versión publicada del diccionario no se edita, un reporte no bloquea, y un estudio conserva la versión del diccionario que fijó.
