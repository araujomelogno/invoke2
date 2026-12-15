# Desplegar C34 a C53: el editor de cuestionarios y la descarga de grabaciones — INVOKE 2

Dec 15, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C34 a C53 lo que le falta al editor de cuestionarios.md`. Los pasos se siguen en orden. El pedido trae tres grupos de cambios.

**El editor de cuestionario:**

- **C34.** Aplicar ya no borra lo que el formulario no muestra.
- **C35.** Mover, duplicar, deshacer y renombrar.
- **C39.** El cuestionario en Word y PDF, con su lógica leída en castellano.
- **C40.** Entrevistas simuladas antes de publicar.
- **C41.** Traer de otro estudio, y la librería.
- **C45.** Comparar versiones y comentar el borrador.
- **C46.** Dos personas editando el mismo borrador.
- **C47.** Armar un borrador desde un Word. Queda apagado: se prende en la parte F, si Equipos lo decide.

**Los motores y el puesto:**

- **C36.** Avisos que no bloquean.
- **C37.** Opciones y filas que vienen de otra pregunta.
- **C38.** Un bloque que se repite por cada respuesta.
- **C42.** Más aleatorización.
- **C43.** Grilla múltiple, ranking y suma constante.
- **C44.** Respuestas precargadas.
- **C48.** Listas largas, con buscador y en cascada.
- **C49.** Tablas.
- **C51.** Texto con formato.
- **C52.** Las respuestas que quedan fuera del recorrido se descartan al completar.

**La descarga de grabaciones:**

- **C53.** La descarga de grabaciones, que fallaba siempre al cerrar el ZIP.

C50 (MaxDiff) quedó afuera por decisión de Equipos.

Para un despliegue nuevo, de cero, no hace falta esta guía: `docs/despliegue.md` ya incluye todo.

El pedido nombra una guía para C53 sola: `DESPLIEGUE - C53 la descarga de grabaciones falla al cerrar el ZIP.md`. Como todo el pedido se despliega junto, la guía es una sola y lleva el título del pedido (DI-136). C53 tiene su propia parte, la E. Si hiciera falta desplegar solo C53, alcanza con la parte A y la E.

La guía supone aplicado C24 a C33 (`docs/DESPLIEGUE - C24 a C33 pantalla del encuestador, descarga del CDR y documentación del asignador.md`), es decir, la base en la migración `0027`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | La migración `0028`. Trae:<ul><li>Tres hechos nuevos:<ul><li>`aviso_confirmado`: el encuestador vio un aviso y siguió.</li><li>`respuesta_descartada`: una respuesta que quedó fuera del recorrido se reemplazó por un nulo al completar.</li><li>`cuestionario_importado`: un borrador armado desde un Word, con su tamaño y sus tokens.</li></ul></li><li>La revisión del borrador (`cuestionario.revision` y `guardado_en`), para que dos personas no se pisen.</li><li>Dos tablas:<ul><li>`invoke.libreria_elemento`, la librería, con 9 piezas de fábrica.</li><li>`invoke.comentario_cuestionario`, los comentarios del borrador.</li></ul></li><li>El disparador `cuota_tipos_permitidos`: una cuota no puede usar un ranking, una suma, una tabla ni una grilla múltiple.</li></ul>No toca ningún caso, respuesta, cuota ni cuestionario publicado |
| Secret Manager | Un secreto nuevo, `ANTHROPIC_API_KEY`, con un valor de relleno. Functions lo declara, así que tiene que existir aunque C47 siga apagado |
| Functions | El motor del servidor, con los tipos y las reglas nuevas, y al completar descarta lo que quedó fuera del recorrido (C52). Rutas nuevas del editor:<ul><li>librería;</li><li>comentarios;</li><li>documento Word o HTML;</li><li>simulación exportada;</li><li>armar desde Word.</li></ul>Guardar un borrador controla la revisión y responde `409` si otro guardó en el medio. Una **segunda función**, `armar_desde_word`, con 30 minutos de plazo. Hosting corta a los 60 segundos, y la API de Claude tarda más. La exportación suma las columnas de vueltas, rankings, celdas y ramas, y los avisos confirmados. Dependencias nuevas: `python-docx` y `anthropic` |
| Hosting | El editor nuevo: <ul><li>la barra de herramientas: traer, librería, armar desde Word, comparar, comentarios, simular, Documento Word y PDF;</li><li>deshacer y rehacer;</li><li>mover, duplicar y renombrar;</li><li>condiciones por opción;</li><li>opciones heredadas.</li></ul>El puesto pinta los tipos nuevos: vueltas, avisos, precarga, buscador, cascada, ranking, suma, tabla y formato |
| Cloud Run | La imagen del trabajo `descargas` (C53): cierra bien el ZIP y explica en castellano por qué falló un pedido. `ari`, `pacer` y `sala` **no cambian** |

No cambia nada del PBX ni de `web/js/config.js`.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: revisar los cuestionarios, contar, migrar a `0028` y comparar | No. Mientras migra (de segundos a un minuto, según el tamaño del log), la base no acepta eventos y los puestos esperan | 10 minutos |
| C | El secreto de la API de Claude, con relleno | No | 3 minutos |
| D | Functions y Hosting | No | 10 minutos |
| E | La imagen del trabajo `descargas` (C53) y una descarga de prueba | No | 20 minutos |
| F | Opcional: prender **Armar desde Word** (C47) | No | 10 minutos |
| G | Prueba | — | 45 minutos |

**No corta llamadas, pero hacelo fuera del horario de sala.** Los motores cambian cómo se ejecutan las entrevistas de los estudios en curso, aunque su versión publicada no cambie. Por ejemplo, al completar se descartan las respuestas que quedaron fuera del recorrido (C52). La condición del pedido es que los cuestionarios existentes den el mismo recorrido que antes. Los tests de la batería compartida lo cubren, y B2 controla que cada cuestionario de la base sigue siendo válido con la versión nueva. Antes de la próxima jornada, todos los puestos tienen que recargar.

Las partes se pueden hacer en cualquier orden, con tres excepciones:

- **B va antes que D.** Las Functions nuevas guardan la revisión del borrador y la librería, que vienen con la `0028`. La `0028` anda con las Functions viejas.
- **C va antes que D.** Sin el secreto, el despliegue de Functions se frena antes de empezar.
- **E es independiente.** Es la única que se puede hacer en horario de sala.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte E, un estudio con grabaciones ya subidas al bucket y un supervisor.
- Para la parte G:
  - un usuario **investigador** (o administrador);
  - **un encuestador de prueba** (abajo, Ana) asignado a un **estudio de prueba** activo, con dos casos pendientes y un teléfono que atienda alguien de Equipos.

  Vas a publicar versiones nuevas del cuestionario del estudio de prueba: no uses un estudio real en campo.
- Solo para la parte F, la decisión de Equipos (P-C47) de mandar el texto de los cuestionarios a la API de Anthropic, con el modelo elegido, y una clave de la API de una cuenta de la empresa en la Claude Console.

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
ls web/js/config.js db/migrations/0028_editor_de_cuestionarios.sql web/js/editor_herramientas.js scripts/revisar_cuestionarios.py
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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0028_editor_de_cuestionarios.sql && echo "la versión trae C34 a C53"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c34.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra services/ari services/pacer services/sala
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C34 a C53`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**, porque no cambia nada del PBX ni de los servicios que corren.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c34.commit)`.

### B2. Revisar los cuestionarios y contar

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

Dos controles antes de tocar la base:

- `scripts/revisar_cuestionarios.py` pasa la última versión publicada y el borrador de cada estudio por la validación nueva. Solo lee: no escribe nada.
- Además, se guarda cuántos casos hay en cada estado, para compararlo en B3.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/revisar_cuestionarios.py'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" > ~/casos-antes-c34.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.cuestionario" | tee ~/cuestionarios-antes-c34.txt
cat ~/casos-antes-c34.txt
```

**Comprobá:**

- La revisión termina con `revisados N cuestionarios: 0 con errores`.
- Imprime cuántos cuestionarios hay (todas las versiones de todos los estudios).
- Imprime una línea `estado|cantidad` por cada estado de caso.

**Si algo falla:** si la revisión lista cuestionarios con errores, **no sigas**. Cada línea dice el estudio, la versión y qué rechaza la validación nueva. Ese cuestionario se seguiría ejecutando, pero no se podría volver a guardar en el editor. Pasale la salida a desarrollo.

**Volver atrás:** nada que deshacer: no se escribió nada.

### B3. Migración

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0028_editor_de_cuestionarios.sql` y termina con `accesos verificados`.

Ahora, lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FILTER (WHERE autor = 'sistema'), count(*) FROM invoke.libreria_elemento"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.comentario_cuestionario"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname = 'cuota_tipos_permitidos'"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*), count(*) FILTER (WHERE revision = 1) FROM invoke.cuestionario"
cat ~/cuestionarios-antes-c34.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" | diff ~/casos-antes-c34.txt - && echo "los casos no cambiaron"
```

**Comprobá**, consulta por consulta:

1. `9|9`: las nueve piezas de fábrica de la librería.
2. `0`: todavía no hay comentarios.
3. `cuota_tipos_permitidos`.
4. `N|N`, con `N` igual al número que el `cat` vuelve a mostrar. Todos los cuestionarios están en la revisión 1, y la migración no tocó ninguno.
5. `los casos no cambiaron`, sin ninguna línea de `diff` antes. Si en el medio alguien terminó un caso o pidió uno, puede moverse uno entre estados: ver «Si algo falla».

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Se aplica en una transacción, así que se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el `diff` muestra un par de casos movidos y la sala estaba trabajando, es normal. Más de dos o tres no debería pasar, porque la `0028` no toca casos: pasáselo a desarrollo.

**Volver atrás:** la migración no se deshace. Lo que agrega no cambia nada para las Functions viejas, que no lo usan: ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`, porque la parte G la vuelve a usar. Las partes C a F van en otra terminal, en tu máquina.

---

## Parte C — El secreto de la API de Claude

**Dónde:** tu máquina.

Functions declara `ANTHROPIC_API_KEY` para **Armar desde Word** (C47). El secreto tiene que existir aunque la función quede apagada. Si no existe, el despliegue de la parte D se frena antes de empezar. Se crea con un valor de relleno, que no es una clave: mientras `INVOKE_CLAUDE_MODELO` no esté en el `.env` de Functions, nadie lo usa. La clave de verdad va en la parte F, solo si Equipos decide prender C47.

```bash
source ~/invoke-despliegue.env
gcloud secrets describe ANTHROPIC_API_KEY >/dev/null 2>&1 && echo "ya existe: no se toca" \
  || printf 'sin-configurar' | gcloud secrets create ANTHROPIC_API_KEY --data-file=-
gcloud secrets add-iam-policy-binding ANTHROPIC_API_KEY --member=serviceAccount:$SA_COMPUTE \
  --role=roles/secretmanager.secretAccessor --condition=None >/dev/null && echo "Functions lee ANTHROPIC_API_KEY"
gcloud secrets versions access latest --secret=ANTHROPIC_API_KEY | wc -c
```

**Comprobá:**

- Imprime `Functions lee ANTHROPIC_API_KEY`.
- El largo es `14`, el de `sin-configurar`. Si dice `ya existe: no se toca` y el largo es otro, alguien ya cargó una clave: está bien, la parte F dice cómo usarla.

**Si algo falla:**

- Si `create` da `PERMISSION_DENIED`, tu usuario necesita `roles/secretmanager.admin` en el proyecto.
- Si `SA_COMPUTE` está vacío, falta en `~/invoke-despliegue.env`: es la línea que agrega el paso 5 de `docs/despliegue.md`.

**Volver atrás:** `gcloud secrets delete ANTHROPIC_API_KEY`, pero solo después de volver Functions a la versión anterior, que no lo declara.

---

## Parte D — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script controla:

- el proyecto, `python3.12`, `functions/.env.$PROYECTO` y `web/js/config.js`;
- además, ahora, que exista cada secreto que declara `functions/main.py`.

Todo eso, antes de tocar nada. Después muestra `Desplegando a: invoke-equipos`: contestá `s` solo si el nombre es ese. Firebase despliega dos funciones, `api` y la nueva `armar_desde_word`.

**Si algo falla:** si dice `falta el secreto ANTHROPIC_API_KEY`, hacé la parte C. Si `firebase deploy` falla en `armar_desde_word` y `api` quedó desplegada, repetí D1: el despliegue es el mismo.

### D2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in libreria cuestionarios/1/comentarios; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -o /dev/null -w "armar_desde_word %{http_code}\n" -X POST \
  "https://southamerica-east1-$PROYECTO.cloudfunctions.net/armar_desde_word?estudio=1"
for js in editor_herramientas.js:urlArmarDesdeWord editor_modelo.js:renombrar simulador.js:simular preguntas.js:usaBuscador motor.js:vueltas; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `libreria 401` y `cuestionarios/1/comentarios 401`. Falta el token de sesión, así que el 401 confirma que las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. `armar_desde_word 401`: la función nueva existe y pide sesión. Un `404` es que no se desplegó.
4. Cinco números mayores que `0`: el editor, la librería de modelo, el simulador, el puesto y el motor nuevos están publicados.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a los investigadores que recarguen el editor. Un editor sin recargar guarda sin revisión: sigue andando, pero no detecta a otro que guardó en el medio.

**Si algo falla:**

- Si alguna ruta da `404`, Functions no se desplegó: `bash scripts/desplegar_web.sh functions`.
- Si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o `bash scripts/desplegar_web.sh hosting`.

**Volver atrás:** «Volver atrás», al final.

---

## Parte E — El trabajo `descargas` (C53)

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1. Esta parte se puede hacer en horario de sala: el trabajo solo corre cuando hay algo en la cola y no toca la telefonía.

Hasta ahora, **toda** descarga de grabaciones fallaba al cerrar el ZIP: `Cannot flush without finalizing upload`. Al cerrar, `zipfile` llama a `flush()`, y el escritor de Cloud Storage lo rechaza. La imagen nueva abre el archivo con `ignore_flush=True` y borra la parte a medio subir si algo falla. Además, el pedido fallido dice en castellano qué hacer y deja el detalle técnico en los registros (DI-147).

### E1. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Solo se usa la de `descargas`: `ari`, `pacer` y `sala` no cambian y no se tocan.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/descargas --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí E1.

### E2. Cambiar la imagen del trabajo

La imagen actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c34.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:**

- `~/descargas-antes-c34.txt` tiene una línea, la imagen anterior.
- La ejecución termina bien (`Execution [descargas-…] has successfully completed`).

Eso solo prueba que el trabajo arranca y llega a la base. Con la cola vacía no se abre ningún ZIP, que es justo lo que fallaba. **La prueba de verdad es E3.**

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`).

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c34.txt)`.

### E3. Una descarga de verdad

**Dónde:** el navegador, como supervisor, y tu máquina.

1. En **Supervisión → Descargar grabaciones**, elegí un estudio con grabaciones ya subidas y un rango de fechas angosto: una sola grabación. **Pedir la descarga**.
2. **Comprobá:** en **Mis descargas**, el pedido pasa a **lista** en menos de un minuto.
3. **Descargar**, abrí el ZIP. **Comprobá:** adentro están el audio y el `indice.csv`, y el índice se abre en Excel.
4. Si tenés un estudio con más de 4 GB de grabaciones, repetí con un pedido que se parta en varias partes y abrí **la última**. Era la que tenía más chance de quedar mal cerrada. Si no tenés uno así, no hace falta: el test `test_r53_3_un_fallo_a_mitad_no_deja_partes_a_medias_y_se_reintenta` arma un pedido de varias partes contra un escritor que se porta como el de Cloud Storage.
5. Los pedidos que fallaron antes de este cambio siguen en **falló**. **Reintentar** los rearma con el mismo filtro: hacelo con uno y comprobá que queda **lista**.

Por último, que no hayan quedado ZIP a medio subir de los pedidos que fallaron:

```bash
source ~/invoke-despliegue.env
gcloud storage ls -l "gs://$PROYECTO-descargas/**" | tail -20
```

**Comprobá:** solo aparecen los ZIP de los pedidos de hoy, los de este paso. El bucket borra todo a las 24 horas, así que un resto de un fallo viejo ya no debería estar. Si ves un objeto de un pedido que figura **falló**, borralo con `gcloud storage rm` y su ruta.

**Si algo falla:**

| Síntoma | Qué mirar |
| --- | --- |
| El pedido queda «en cola» | Functions no pudo lanzar el trabajo. Es el caso F20 de `docs/DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`. Mientras tanto, `gcloud run jobs execute descargas --region=$REGION` lo arma a mano |
| El pedido pasa a **falló** con «No se pudo armar el archivo» | La causa está en los registros del trabajo: `gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=descargas" --limit=20 --format='value(textPayload)'`. Si dice `Cannot flush without finalizing upload`, el trabajo sigue con la imagen vieja: repetí E2 |
| **falló** con «ninguna grabación del pedido está en el bucket» | Las grabaciones de ese rango todavía no subieron, o se borraron: elegí otro rango |

**Volver atrás:** el comando de E2. Con la imagen vieja, las descargas de grabaciones vuelven a fallar siempre.

---

## Parte F — Opcional: prender **Armar desde Word** (C47)

**Hacé esta parte solo si Equipos contestó que sí a P-C47:** que el texto de los cuestionarios de los clientes se puede mandar a la API de Anthropic, y con qué modelo. Si no, saltala: el botón del editor dice que la función no está configurada, y nada más.

**Dónde:** tu máquina, en la raíz del repositorio.

El costo es por uso: del orden de US$2,50 a US$5 al mes con diez importaciones, según el modelo. Cada importación deja el hecho `cuestionario_importado` con los tokens usados (G9).

### F1. La clave

La clave sale de la [Claude Console](https://console.anthropic.com), en la cuenta de la empresa: **Settings → API keys → Create key**. Se escribe sin que se vea ni quede en el historial. Así funciona igual en bash y en zsh.

```bash
source ~/invoke-despliegue.env
printf 'Clave de la API de Claude: ' >&2
read -rs K
printf '%s' "$K" | gcloud secrets versions add ANTHROPIC_API_KEY --data-file=-
unset K; echo
gcloud secrets versions access latest --secret=ANTHROPIC_API_KEY | wc -c
```

**Comprobá:** imprime `Created version [2] of the secret [ANTHROPIC_API_KEY]`, y el largo es mucho mayor que `14` (las claves tienen unos cien caracteres).

**Si algo falla:** si el largo es `0`, el `read` no recibió nada: repetí F1.

### F2. El modelo y desplegar Functions

El modelo es el que eligió Equipos, escrito exactamente como figura en la lista de modelos de Anthropic. No va en el repositorio: va en `functions/.env.$PROYECTO`, que no se versiona. Reemplazá `MODELO_ELEGIDO` en la primera línea antes de pegar.

```bash
MODELO=MODELO_ELEGIDO
source ~/invoke-despliegue.env
if [ "$MODELO" = MODELO_ELEGIDO ] || [ -z "$MODELO" ]; then
  echo "ERROR: poné en MODELO el identificador del modelo y repetí"
else
  sed -i.bak '/^INVOKE_CLAUDE_/d' functions/.env.$PROYECTO
  echo "INVOKE_CLAUDE_MODELO=$MODELO" >> functions/.env.$PROYECTO
  echo "INVOKE_CLAUDE_ESFUERZO=high" >> functions/.env.$PROYECTO
  grep '^INVOKE_CLAUDE_' functions/.env.$PROYECTO
fi
```

**Comprobá:** imprime las dos líneas `INVOKE_CLAUDE_MODELO=…` e `INVOKE_CLAUDE_ESFUERZO=high`. Ahora, Functions:

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh functions
```

**Comprobá:** termina con `Listo`. La prueba de la función es el punto G9.

**Si algo falla:** si la prueba G9 dice «la clave de la API de Claude no es válida», repetí F1 con la clave correcta y volvé a desplegar Functions. Los secretos se leen al arrancar cada instancia.

**Volver atrás (apagar C47):**

```bash
source ~/invoke-despliegue.env
sed -i.bak '/^INVOKE_CLAUDE_/d' functions/.env.$PROYECTO
bash scripts/desplegar_web.sh functions
```

**Comprobá:** **Armar desde Word** vuelve a decir que no está configurado. Para que la clave tampoco quede guardada, borrá su versión: `gcloud secrets versions destroy 2 --secret=ANTHROPIC_API_KEY`, con el número de versión que imprimió F1. El secreto queda, con el relleno de la versión 1.

---

## Parte G — Prueba

**Dónde:** el navegador, con el estudio de prueba, como investigador. Las consultas van en la sesión de la VM de B, con `ADMIN_DSN`. Cambiá `ESTUDIO` por el id del estudio de prueba:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, datos ->> 'pantalla', datos ->> 'variable', datos ->> 'archivo' FROM invoke.evento WHERE estudio_id = ESTUDIO AND tipo IN ('aviso_confirmado', 'respuesta_descartada', 'cuestionario_importado') ORDER BY id"
```

**Comprobá:** lista los hechos nuevos del estudio, uno por línea. Abajo, cada paso dice qué tiene que aparecer.

### El editor (C34, C35, C41, C45, C46)

1. **Editor**, el estudio de prueba. Tocá una pregunta con opciones y, sin cambiar nada, **Aplicar**. **Comprobá:**
   - no aparece ningún «No se aplicó»;
   - **Ver JSON** muestra el mismo documento que antes (C34).
2. **Duplicar** una pantalla, **Mover a…** otro bloque, y después **↶ Deshacer** dos veces. **Comprobá:** vuelve a quedar como estaba (C35).
3. Cambiá el código de una pregunta que otra cita en una condición y **Aplicar**. **Comprobá:** en **Ver JSON**, la condición que la citaba ya usa el código nuevo (C35).
4. **Librería**: buscá «satisfaccion» (sin tilde) e insertá **Satisfacción 1 a 5**. **Comprobá:** aparece en la lista, aunque se buscó sin tilde, y se inserta. Si el código ya existía, la pregunta queda con `_2` (C41).
5. **Comentarios** sobre una pregunta: escribí uno. **Comprobá:** el botón pasa a **Comentarios (1)**. Resolvelo y vuelve a **Comentarios** (C45).
6. **Guardar borrador**. En **otra pestaña**, el mismo estudio, cambiá un texto y **Guardar borrador**. Volvé a la primera, cambiá otra cosa y **Guardar borrador**. **Comprobá:**
   - aparece «Alguien guardó este borrador mientras lo editabas», con **Ver la diferencia**, **Descargar mi JSON** y **Recargar y perder lo mío**;
   - no se guardó nada encima (C46).

   Elegí **Recargar y perder lo mío**.

### Revisar antes de publicar (C39, C40, C45)

7. **Simular** con 300 entrevistas. **Comprobá:**
   - el informe muestra cuántas veces se vio cada pantalla y cada pregunta;
   - **Exportar la misma corrida** baja un CSV con `SIMULADO` en el nombre (C40).
8. **Documento Word** y **Descargar PDF**. **Comprobá:**
   - el Word se abre con las preguntas en orden y las condiciones en castellano;
   - el PDF se abre para imprimir;
   - los dos dicen **BORRADOR** (C39).

   **Publicar**. **Comparar con…** la versión anterior. **Comprobá:** lista lo que cambió en los pasos 1 a 6 (C45).

### Armar desde Word (C47)

9. Si hiciste la parte F: **Armar desde Word** con un `.docx` corto, de cinco o seis preguntas. **Comprobá:**
   - en uno o dos minutos queda un borrador nuevo, con un aviso de lo que la API no interpretó, si hubo algo;
   - en la consulta aparece `cuestionario_importado|||` con el nombre del archivo.

   Si no hiciste la parte F, el botón dice «armar desde Word no está configurado en este despliegue (falta INVOKE_CLAUDE_MODELO)», y no se escribe nada.

### El puesto (C36, C52)

10. En el borrador, agregá a una pregunta numérica una validación de tipo **Aviso: se confirma y sigue**, por ejemplo «edad mayor que 90». Agregá también una pantalla que se muestre solo si P1 es 1. Publicá.
11. Ana recarga, pide caso, llama y entra al cuestionario:
    - contesta P1 = 1 y pasa por la pantalla condicional;
    - vuelve, cambia P1 a 2 y responde 95 en la edad.

    **Comprobá:** aparece el aviso, con **Corregir** y **Confirmar y seguir**. **Confirmar y seguir**.
12. Ana completa. **Comprobá:** en la consulta aparecen:
    - `aviso_confirmado|PANTALLA||` (C36);
    - `respuesta_descartada||VARIABLE|`, una por cada respuesta de la pantalla condicional, que quedó fuera del recorrido (C52).
13. En **Exportar**, el estudio de prueba. **Comprobá:** la columna de la pregunta condicional está vacía para esa completa.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: la revisión lista errores | No sigas. Es un cuestionario que la versión nueva no aceptaría al guardarlo: pasale la salida a desarrollo |
| B3: la migración falla | El mensaje dice por qué. Se deshizo entera, porque es una transacción. Corregí la causa y repetí B3 |
| C: `PERMISSION_DENIED` al crear el secreto | Tu usuario necesita `roles/secretmanager.admin` |
| D1: `falta el secreto ANTHROPIC_API_KEY` | Hacé la parte C |
| D2: alguna ruta o `armar_desde_word` da `404` | Functions no se desplegó entera: `bash scripts/desplegar_web.sh functions` |
| G1: aparece «No se aplicó» al aplicar sin cambios | Hosting viejo en ese navegador: recargá forzando. Si sigue, pasale a desarrollo el JSON de la pregunta (**Ver JSON**) |
| G6: no aparece el aviso de que alguien guardó | Una de las dos pestañas tiene el editor viejo: recargá las dos forzando |
| G9: «la clave de la API de Claude no es válida» | La clave de F1 está mal o es de otra cuenta: repetí F1 y desplegá Functions |
| G9: «la API de Claude no respondió» | Un corte de la API. Reintentá en unos minutos: no se guardó nada, y el hecho queda con los tokens que se hayan usado |
| G9: el navegador dice «Failed to fetch» | El editor no llega a la función `armar_desde_word`. Con F12 → Red, mirá la URL: tiene que ser `https://southamerica-east1-invoke-equipos.cloudfunctions.net/armar_desde_word?estudio=…`. Si es un error de CORS, la página no está en `*.web.app` ni en `*.firebaseapp.com` |
| G12: falta `respuesta_descartada` | Si la pantalla condicional no llegó a tener respuestas (Ana no contestó nada en ella), no hay nada que descartar. Si contestó, Functions sigue en la versión anterior: repetí D2 |
| Al guardar una cuota: «una cuota no puede usar … las preguntas ranking, suma, tabla y las grillas múltiples no entran en cuotas» | Es lo esperado (C43, C49): la cuota tiene que contar otra pregunta |

## Volver atrás

La migración no se deshace. Lo que agrega no cambia nada para las Functions viejas:

- las tablas nuevas no las usan;
- `revision` tiene valor por defecto;
- el disparador de cuotas solo rechaza tipos que la versión vieja no tiene.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   firebase functions:delete armar_desde_word --region southamerica-east1 --project $PROYECTO --force
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" -X POST "https://southamerica-east1-$PROYECTO.cloudfunctions.net/armar_desde_word?estudio=1"` da `404`.

   **Antes de volver**, un cuestionario publicado con los tipos nuevos (vueltas, ranking, suma, tabla, opciones heredadas) no lo ejecuta el motor viejo. Volvé a publicar en ese estudio una versión sin tipos nuevos, o dejalo en pausa.
3. **El trabajo `descargas`.** Solo si hace falta, porque con la imagen vieja las descargas de grabaciones vuelven a fallar siempre: el comando de «Volver atrás» de E2.
4. **El secreto.** Las Functions viejas no lo declaran, así que puede quedar. Si se prendió C47, borrá la versión con la clave, como dice F2.
5. **VM `pbx`.** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c34.commit)`. El PBX no cambió.

Con la versión anterior **siguen** las respuestas, los comentarios y la librería ya escritos: quedan en la base y vuelven a verse al redesplegar.

**Se pierden:**

- el editor nuevo;
- los tipos nuevos en el puesto;
- el descarte de C52: las respuestas fuera del recorrido vuelven a quedar en las completas;
- el control de dos personas editando.
