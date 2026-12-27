# Desplegar C101: respuestas que quedan fuera del recorrido — INVOKE 2

Dec 27, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C101 respuestas que quedan fuera del recorrido.md`. Los pasos se siguen en orden. Lo que trae:

- **R101.1. El flujo lee solo el recorrido actual.** Si el encuestador vuelve atrás y cambia una respuesta que hace saltear pantallas, lo que había contestado en esas pantallas deja de contar. Ya no lo leen los saltos, las condiciones, las listas, las vueltas, los textos con `{VARIABLE}`, las fórmulas ni las validaciones. Vale igual en el puesto, en la vista previa del editor, en el link de prueba y en el servidor.
- **R101.2. Volver a la rama original recupera lo contestado.** Lo salteado no se borra mientras dura la entrevista: si se vuelve a elegir la opción anterior, las pantallas aparecen con lo que tenían.
- **R101.3. Las cuotas de entrevista leen solo el recorrido actual.** Una respuesta salteada ya no saca un caso como Fuera de Cuota.
- **R101.4. Se descarta en cualquier final.** Hasta ahora solo se descartaba al terminar como Completa. Ahora también en Fuera de Cuota, rechazo, terminación por filtro, Interrumpida y Agendada, y en la promoción de una parcial. Una Interrumpida o Agendada descarta solo lo salteado antes del punto donde quedó, y conserva lo posterior para cuando se retome.
- **R101.5. Informe de los casos ya tomados.** Es la tarjeta **Respuestas fuera del recorrido** de **Administración → Exportar**:
  - lista los no completos con respuestas de ramas abandonadas y las completas inconsistentes;
  - baja en Excel;
  - la administración puede **Limpiar** los no completos.
- **P1. El aviso al encuestador.** Una línea discreta en el puesto, en la vista previa y en el link de prueba: «Este cambio deja N respuestas fuera del recorrido. Si volvés a la opción anterior, se recuperan». No frena el avance.

Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión. Lo único que se hace aparte, una sola vez, es la parte F de esta guía (validar el CHECK de `invoke.evento`).

La guía supone aplicado C90 a C99 (`docs/DESPLIEGUE - C90 a C99 tope de llamadas, editor, exportación, suplentes e inactividad.md`), es decir, la base en la migración `0045` y su CHECK validado.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Una migración, `0046_limpieza_fuera_de_recorrido.sql` (R101.5):<ul><li>suma el tipo `fuera_de_recorrido` (formato `xlsx`) a los CHECK `descarga_tipo_check` y `descarga_formato_check` de `invoke.descarga`, para el informe en segundo plano;</li><li>agrega las funciones `invoke.puede_ver_fuera_de_recorrido()` (sin GRANT) e `invoke.pedir_informe_fuera_de_recorrido()`, que es el **único GRANT nuevo** (`invoke_app`, ya en `db/accesos_esperados.txt`);</li><li>reemplaza `invoke.enlace_descarga()`: el informe vuelve a mirar el rol de quien lo pidió, y lo de antes queda igual;</li><li>agrega el disparador `evento_validar_limpieza` en `invoke.evento`: el hecho `limpieza_fuera_de_recorrido` tiene que ser de un estudio, sin caso, y con un administrador activo como autor;</li><li>al final, el CHECK `evento_tipo_check` de `invoke.evento` con el tipo nuevo `limpieza_fuera_de_recorrido`. **Queda `NOT VALID`**: no recorre la tabla, y se valida en la parte F.</li></ul>R101.1 a R101.4 no tocan la base: el descarte escribe lo mismo que C52 (un nulo en `invoke.respuesta` y el hecho `respuesta_descartada`), y el filtro de las cuotas usa `invoke.evaluar_cuotas` como está. La migración no cambia ningún caso, respuesta, cuota ni reporte |
| Functions | Rutas nuevas (R101.5):<ul><li>`GET /api/estudios/{id}/fuera-de-recorrido`, administración e investigación. `?formato=xlsx` baja el Excel. Si no entra en 40 s, responde `202`.</li><li>`POST /api/estudios/{id}/fuera-de-recorrido/pedido`, los mismos roles: el informe en segundo plano.</li><li>`POST /api/estudios/{id}/fuera-de-recorrido/limpiar`, solo administración.</li></ul>Rutas que cambian:<ul><li>Al terminar una entrevista, la validación del servidor usa el recorrido actual.</li><li>Las cuotas en vivo y el Fuera de Cuota se evalúan con el recorrido actual.</li><li>Todo final descarta lo que quedó fuera. Cada disposición del puesto lleva `recorrido: actual`.</li><li>La promoción de una parcial descarta, y la columna **Respuestas** de **Parciales** cuenta solo las no nulas.</li><li>Una corrección (C60) que deja el caso cerrado descarta.</li><li>El aviso confirmado registra lo que cuenta.</li><li>El link de prueba conserva la rama abandonada.</li><li>Con `conservar`, la columna `fuera_de_recorrido` de la exportación también se llena en los no completos.</li></ul> |
| Cloud Run | Se construyen las cuatro imágenes y se despliega **solo el trabajo `descargas`**:<ul><li>`descargas`, **imagen nueva**: arma el informe que no entró en el tiempo de la API (`armar_fuera_de_recorrido`, que importa `invoke/servicios/fuera_de_recorrido.py`). Un trabajo viejo no conoce el tipo nuevo: lo trataría como un pedido de grabaciones y lo dejaría en fallo.</li><li>`ari` y `pacer` **no**: de `invoke/` cargan `config`, `db`, `latidos`, `sesiones` y `dominio/telefonia` o `dominio/pacer`, que no cambian.</li><li>`sala` **no**: importa `supervision`, que cambia, pero solo usa `sala`, `indicadores_discador` y `reparto_del_dia`, que no cambian. Lo que cambia en `supervision` (`promover_parcial` y `parciales`) lo sirve Functions.</li></ul>Ningún servicio se reinicia: **no se corta ninguna llamada** |
| Hosting | En el puesto, el link de prueba y la vista previa del editor:<ul><li>la lógica recibe solo lo que cuenta en la pantalla (`queCuenta`, `previasDe`);</li><li>la línea del aviso (P1).</li></ul>En **Administración → Exportar**, la tarjeta **Respuestas fuera del recorrido**. En la consola de supervisión, el informe en **Mis descargas**. Cambia también `motor.js`, el gemelo de `cuestionario.py` (regla 9) |

No cambia nada del PBX, de los Dockerfile, de `requirements.txt`, de las variables de Functions, de los secretos ni de `web/js/config.js`.

## Cuándo y cuánto tarda

**No corta llamadas, pero hacelo fuera de horario de campo, con la sala vacía.** Hay tres razones:

- **El motor cambia en el servidor y en el navegador al mismo tiempo.** Entre la parte D (Functions) y que cada puesto recargue después de la parte E (Hosting), un puesto con la web vieja evalúa con todo lo guardado y el servidor nuevo, solo con el recorrido actual. Al terminar una completa con una rama abandonada, el servidor puede rechazarla (`422`), o la cuota en vivo puede dar distinto. Con la sala vacía, eso no le pasa a nadie.
- **El `VALIDATE CONSTRAINT` de la parte F** va fuera de horario, como en C90 a C99.
- **La migración frena un instante los eventos** (ver abajo).

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la copia de la base | No | 10 minutos |
| B | VM `pbx`: la foto de antes, con el informe de los estudios en curso, y migrar a `0046` | No. Mientras se aplica, los eventos esperan unos milisegundos | 15 minutos |
| C | El trabajo `descargas` | No | 15 minutos |
| D | Functions | No | 5 minutos |
| E | Hosting, y que recarguen todos | No | 10 minutos |
| F | Validar el CHECK de `invoke.evento` | No | 5 minutos |
| G | Prueba de R101.1 a R101.5 en un estudio de prueba | Usa llamadas de prueba | 60 minutos |
| H | El informe de los estudios en curso y, si Equipos decide, la limpieza | No | 15 minutos por estudio |

**Cuánto frena la migración.** La `0046` arranca con `lock_timeout` de 5 s. Toma `invoke.evento`, esperándolo, y después `invoke.descarga` sin esperar: si `invoke.descarga` está ocupada, suelta todo y reintenta cada 50 ms. Mientras la tiene, los `INSERT` en `invoke.evento` **esperan**: no fallan ni se pierden. Es una migración corta:

- el CHECK de `invoke.evento` entra `NOT VALID` y no recorre la tabla;
- los dos CHECK de `invoke.descarga` sí la recorren, pero tiene unas pocas filas por día de pedidos de descarga;
- lo demás son funciones y un disparador.

Si en 5 s no consigue los candados, **falla limpio** con `lock_not_available`, sin haber cambiado nada, y alcanza con repetir B3. El `VALIDATE` de la parte F tarda unos 0,2 s por millón de eventos (medido en C90 a C99) y toma un candado que no frena las escrituras.

**El orden es obligatorio: C90 a C99 aplicado → copia → Base (B) → trabajo `descargas` (C) → Functions (D) → Hosting (E), enseguida → `VALIDATE` (F).**

- **La base primero.** Las rutas nuevas y el trabajo nuevo usan lo que agrega la `0046`. Lo viejo anda con la base nueva: nadie escribe todavía los tipos nuevos, y `enlace_descarga` hace lo mismo que antes con las grabaciones y el detalle de llamadas.
- **El trabajo `descargas` antes que Functions.** Las Functions nuevas pueden encolar un informe en segundo plano (tipo `fuera_de_recorrido`) y lanzar el trabajo. Un trabajo viejo lo tomaría como un pedido de grabaciones y lo dejaría en fallo («No se pudo armar el archivo…»). El trabajo nuevo arma también todo lo de antes.
- **Functions antes que Hosting, y Hosting enseguida.** La tarjeta nueva llama a rutas que las Functions viejas no tienen (`404`). Entre D y E, un puesto viejo con el servidor nuevo puede terminar con `422` al completar: por eso E va **inmediatamente** después de D, y **todos los puestos recargan** antes de volver a campo.
- **El `VALIDATE` al final (F)**, fuera de horario y por `psql`, a mano y con el nombre de la restricción. **No uses un script genérico que valide todo lo que esté `NOT VALID`**: `telefono_discable` queda así **a propósito** (DI-44). Desde B3 hasta F, la línea de C90 a C99 del verificador vuelve a dar ✘, porque mira el mismo `evento_tipo_check`, que la `0046` reemplaza. Es esperable.

**Lo que cambia para la sala y para investigación apenas está desplegado:**

- **Volver atrás no pierde nada.** Si el encuestador cambia una respuesta que saltea pantallas, sale la línea del aviso. Si vuelve a la opción anterior, recupera lo que había contestado.
- **Al cerrar cualquier entrevista se descarta lo que quedó fuera del recorrido**, con su nulo y el valor anterior registrado. Una **Interrumpida** o **Agendada** descarta solo lo salteado antes del punto donde quedó: lo posterior vuelve al retomar.
- **Una parcial promovida** (7 → 3) se limpia al promoverla, y el hecho lleva al supervisor como autor. La columna **Respuestas** de **Parciales** cuenta solo las no nulas.
- **Un cuestionario publicado con una referencia hacia adelante cambia de recorrido.** Por ejemplo, una condición de la pantalla 3 que mira una pregunta de la pantalla 7. Esa referencia ahora se lee como «no contestada», igual que la veía el encuestador en la primera pasada. El informe de B2 y de la parte H muestra las completas que eso hace inconsistentes.
- Con `conservar` en el cuestionario no se descarta nada, como antes, pero lo de afuera tampoco cuenta para el flujo ni para las cuotas. B2 lista los estudios en campo que lo usan.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` (define `PROYECTO`, `REGION` y `ZONA`) y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Una ventana **fuera de horario de campo**, con la sala vacía, y el aviso a investigación de que **no guarde en el editor** durante la parte B.
- Para la parte G:
  - un usuario **administrador** (abajo, Adm), un **supervisor**, una **investigadora** (abajo, Inés) y **una encuestadora de prueba** (abajo, Ana), cada uno en su navegador;
  - **dos teléfonos de gente del equipo** para las llamadas de prueba.
  - El estudio de prueba lo armás en G1.

**C90 a C99 aplicado.** En tu máquina, en la raíz del repositorio y con `main` al día:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- La línea de `DESPLIEGUE - C90 a C99 …` empieza con ✔ y dice `(+ a mano: el tope bajado de 200 a 30 …)`.
- La de `DESPLIEGUE - C101 respuestas fuera del recorrido.md` empieza con ✘: es lo que falta.
- Si C90 a C99 tiene ✘, aplicá antes esa guía. Si lo único que le falta es `restricción evento_tipo_check de invoke.evento validada`, hacé primero su parte G, que tarda 5 minutos. Así esta parte F parte de un CHECK validado.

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
ls web/js/config.js db/migrations/0046_limpieza_fuera_de_recorrido.sql invoke/dominio/fuera_de_recorrido.py invoke/servicios/fuera_de_recorrido.py web/js/fuera-recorrido-reglas.js
ls db/migrations | tail -1
```

**Comprobá:** `git status` no muestra cambios, el primer `ls` lista los cinco archivos sin error y el segundo dice `0046_limpieza_fuera_de_recorrido.sql`. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

**Si algo falla:** si `git checkout` dice que hay cambios locales, guardalos con `git stash` y repetí.

**Volver atrás:** `git checkout` del commit en el que estabas. Todavía no cambió nada en ningún lado.

### A2. Una copia de la base

La base tiene backup diario y recuperación a un punto en el tiempo (paso 4 de `docs/despliegue.md`). Igual, antes de migrar, una copia a mano con nombre:

```bash
source ~/invoke-despliegue.env
gcloud sql backups create --instance=invoke --description="antes de C101"
gcloud sql backups list --instance=invoke --limit=3
```

**Comprobá:** el `create` termina sin error, y en la lista, la primera línea es de hoy, dice `antes de C101` y su estado es `SUCCESSFUL`.

**Si algo falla:** si el estado queda en `RUNNING`, esperá un minuto y repetí el `list`. Si dice `FAILED`, no sigas: el mensaje de la consola de Cloud SQL (Backups) dice por qué.

---

## Parte B — Base (VM `pbx`)

### B1. Entrar y pasar el repositorio a la versión nueva

**Dónde:** tu máquina, para entrar; después, la VM.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Ya en la VM:

```bash
VERSION=COMMIT_DEL_MERGE     # el mismo de A1
sudo git -C /opt/invoke fetch
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0046_limpieza_fuera_de_recorrido.sql && echo "la versión trae C101"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c101.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk infra/cloudrun requirements.txt
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C101`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX, los Dockerfile de Cloud Run ni las dependencias.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c101.commit)`.

### B2. La foto de antes

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

La migración no tiene que cambiar ningún número. Antes de migrar se anotan, a un instante fijo (`CORTE`), los conteos de todos los estudios y los cuestionarios. Las consultas siguientes dicen:

- quién está conectado;
- qué estudios en campo usan `conservar`;
- cuántos eventos hay.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()")
echo "$CORTE" | tee ~/corte-c101.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$CORTE') FROM invoke.estudio ORDER BY id" > ~/conteos-antes-c101.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, estudio_id, version, revision, md5(definicion::text) FROM invoke.cuestionario ORDER BY id" > ~/cuestionarios-antes-c101.txt
wc -l ~/conteos-antes-c101.txt ~/cuestionarios-antes-c101.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" -c \
  "SELECT e.id, e.codigo, e.estado FROM invoke.estudio e JOIN invoke.cuestionario_vigente q ON q.estudio_id = e.id WHERE q.definicion ->> 'fuera_de_recorrido' = 'conservar' AND e.estado IN ('activo', 'pausado') ORDER BY e.id" -c \
  "SELECT count(*), pg_size_pretty(pg_total_relation_size('invoke.evento')) FROM invoke.evento" -c \
  "SELECT max(nombre) FROM invoke_meta.migracion"
```

**Comprobá**, consulta por consulta:

1. El `echo` muestra una fecha y hora, y `wc -l` cuenta una línea por estudio y una por versión de cuestionario.
2. `0`: no hay nadie conectado. Si da más, la sala no está vacía: esperá o avisá antes de seguir («Cuándo y cuánto tarda»).
3. Los estudios en campo cuyo cuestionario conserva las respuestas fuera del recorrido, uno por línea, o ninguna línea. Pasale la lista a investigación. En esos estudios no se descarta nada, pero desde la parte D lo de afuera deja de contar para el flujo y las cuotas, y el informe no ofrece limpiar.
4. Cuántos eventos hay y cuánto ocupan, por ejemplo `1834201|412 MB`. El `VALIDATE` de F tarda unos 0,2 s por millón.
5. `0045_reloj_e_inactividad.sql`: la base está donde la deja C90 a C99.

**El informe con el código nuevo, antes de desplegar.** Recorre, con el motor nuevo, los casos ya tomados de cada estudio activo o pausado. Es el mismo informe de R101.5, sin el límite de tiempo de la API. No necesita la `0046`, solo lee y no escribe nada. Así se sabe, antes de desplegar, cuántos casos afecta el cambio:

- cuántos no completos tienen respuestas de ramas abandonadas;
- cuántas completas quedan inconsistentes, por ejemplo por una referencia hacia adelante.

```bash
cat > ~/informe-c101.py <<'EOF'
from invoke import db
from invoke.servicios import fuera_de_recorrido as fdr

with db.transaccion() as cur:
    for e in db.todos(cur, """SELECT e.id, e.codigo FROM invoke.estudio e
                              JOIN invoke.cuestionario_vigente q ON q.estudio_id = e.id
                              WHERE e.estado IN ('activo', 'pausado') ORDER BY e.id"""):
        d = fdr.informe(cur, e["id"], presupuesto_s=None)
        print(f"{e['codigo']}|revisados={d['revisados']}|no_completos={len(d['no_completos'])}"
              f"|limpiables={d['totales']['casos']}|respuestas={d['totales']['variables']}"
              f"|completas_inconsistentes={len(d['completas_inconsistentes'])}|sin_revisar={len(d['sin_revisar'])}")
EOF
sudo docker run --rm --network host -v /opt/invoke:/app:ro -v $HOME/informe-c101.py:/informe-c101.py:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONPATH=/app -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python /informe-c101.py' | tee ~/fuera-recorrido-antes-c101.txt
```

**Comprobá:** una línea por estudio activo o pausado, con su código. Por ejemplo, `BCO-2026-11|revisados=412|no_completos=37|limpiables=35|respuestas=81|completas_inconsistentes=3|sin_revisar=0`. Cada campo dice:

- `revisados`: los casos que pasaron el prefiltro, con alguna respuesta cambiada o de otra versión del cuestionario.
- `no_completos`: los no completos con respuestas fuera del recorrido.
- `limpiables` y `respuestas`: los casos y las respuestas que **Limpiar** descartaría. Las entrevistas en curso y los casos con respuestas de otra versión no se limpian.
- `completas_inconsistentes`: las completas que visitaron una pantalla solo porque una respuesta salteada la habilitó.
- `sin_revisar`: los casos donde una expresión del cuestionario no se pudo evaluar.

Pasale el archivo a investigación: es lo que la parte H va a mostrar en pantalla, estudio por estudio. Tarda unos segundos por estudio: unos 10 ms por caso revisado con un cuestionario de 150 preguntas.

**Si algo falla:** si el `docker run` falla por la base (`connection refused`, `password authentication failed`), revisá `ADMIN_DSN`. Si un estudio da `sin_revisar` mayor que `0`, no frena el despliegue. Ese caso tiene una expresión que el motor no puede evaluar: el informe de la parte H dice cuál.

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0046_limpieza_fuera_de_recorrido.sql` y termina con `accesos verificados`.

Ahora, la comparación con la foto de B2:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, version_diccionario, invoke.conteo_tasas(id, 'parcial', '$(cat ~/corte-c101.txt)') FROM invoke.estudio ORDER BY id" | diff ~/conteos-antes-c101.txt - && echo "los conteos no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, estudio_id, version, revision, md5(definicion::text) FROM invoke.cuestionario ORDER BY id" | diff ~/cuestionarios-antes-c101.txt - && echo "los cuestionarios no cambiaron"
```

Y lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT convalidated, pg_get_constraintdef(oid) LIKE '%''limpieza_fuera_de_recorrido''%' FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'" -c \
  "SELECT string_agg(conname || '=' || (pg_get_constraintdef(oid) LIKE '%fuera_de_recorrido%')::text, ' ' ORDER BY conname) FROM pg_constraint WHERE conrelid = 'invoke.descarga'::regclass AND conname IN ('descarga_tipo_check', 'descarga_formato_check')" -c \
  "SELECT string_agg(p.proname || ':' || p.prosecdef::text, ' ' ORDER BY p.proname) FROM pg_proc p WHERE p.pronamespace = 'invoke'::regnamespace AND p.proname IN ('pedir_informe_fuera_de_recorrido', 'puede_ver_fuera_de_recorrido', 'tg_evento_limpieza', 'enlace_descarga')" -c \
  "SELECT string_agg(tgname, ' ') FROM pg_trigger WHERE tgrelid = 'invoke.evento'::regclass AND tgname = 'evento_validar_limpieza'" -c \
  "SELECT has_function_privilege('invoke_app', 'invoke.pedir_informe_fuera_de_recorrido(bigint, text)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.puede_ver_fuera_de_recorrido(text, bigint)', 'EXECUTE'), has_function_privilege('invoke_app', 'invoke.enlace_descarga(bigint, text, integer)', 'EXECUTE')" -c \
  "SELECT count(*) FROM invoke.evento WHERE tipo = 'limpieza_fuera_de_recorrido'" -c \
  "SELECT count(*) FROM invoke.descarga WHERE tipo = 'fuera_de_recorrido'"
```

**Comprobá**, consulta por consulta:

1. `los conteos no cambiaron`, sin ninguna línea de `diff` antes.
2. `los cuestionarios no cambiaron`. Si alguien guardó en el editor durante la parte B, aparece esa versión con otra revisión: es eso y no la migración.
3. `f|t`: el CHECK tiene el tipo nuevo y todavía no está validado. Se valida en la parte F.
4. `descarga_formato_check=true descarga_tipo_check=true`: la cola de descargas acepta el informe.
5. `enlace_descarga:true pedir_informe_fuera_de_recorrido:true puede_ver_fuera_de_recorrido:true tg_evento_limpieza:true`: las cuatro con `SECURITY DEFINER`. `enlace_descarga` lo conserva aunque se reemplazó.
6. `evento_validar_limpieza`.
7. `t|f|t`: la aplicación pide el informe y el enlace, pero no llama directo a la función del rol.
8. `0`: nadie limpió todavía.
9. `0`: nadie pidió todavía un informe en segundo plano.

**Si algo falla:**

- Si la migración falla con `lock_not_available` («la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr»), alguien tenía tomada `invoke.evento` o `invoke.descarga` más de 5 s. No cambió nada: repetí B3. Si falla tres veces seguidas, mirá quién la tiene con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT pid, application_name, state, query_start, left(query, 80) FROM pg_stat_activity WHERE datname = 'invoke' AND pid <> pg_backend_pid() ORDER BY query_start"`.
- Si falla por otra cosa, el mensaje dice por qué. La migración corre en una transacción: se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el 1 o el 2 muestran diferencias que no son el editor, **no sigas**: guardá la salida del `diff` y pasásela a desarrollo. No despliegues C, D ni E.

**Volver atrás:** la migración no se deshace. Lo que agrega no rompe la versión que sigue corriendo: ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: las partes C, F, G y H y «Volver atrás» la vuelven a usar, y abajo se llama «la terminal de la VM». Las partes C, D y E van en otra terminal, en tu máquina, **enseguida**.

Si la sesión se cortó, en tu máquina `source ~/invoke-despliegue.env` y `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap`, y ya en la VM:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT max(nombre) FROM invoke_meta.migracion"
```

**Comprobá:** `0046_limpieza_fuera_de_recorrido.sql`. Si `gcloud` pide credenciales, `gcloud auth login --no-launch-browser`, como en B2.

---

## Parte C — El trabajo `descargas`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Esta vez se usa una sola: `descargas`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/descargas --include-tags --format='value(tags)' | grep -c $ETIQUETA
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS` y el último comando da `1`.

**Si algo falla:** el registro de Cloud Build dice qué paso falló. Nada cambió en lo que corre: corregí y repetí C1.

### C2. Cambiar la imagen del trabajo

`gcloud run jobs update` cambia la imagen y conserva la cuenta, la red, los secretos y las variables. La imagen actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run jobs describe descargas --region=$REGION \
  --format='value(spec.template.spec.template.spec.containers[0].image)' | tee ~/descargas-antes-c101.txt
gcloud run jobs update descargas --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/descargas:$ETIQUETA
gcloud run jobs execute descargas --region=$REGION --wait
```

**Comprobá:** `~/descargas-antes-c101.txt` tiene una línea, la imagen anterior, y la ejecución termina bien (`Execution [descargas-…] has successfully completed`). En la terminal de la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT revision, datos, round(EXTRACT(epoch FROM clock_timestamp() - visto_en)) AS hace_s FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1"
```

Una línea con `"fase": "termino"`, `"resultado": "ok"` y `hace_s` de unos pocos minutos como mucho.

**Si algo falla:** si la ejecución no llega a la base, revisá que el trabajo conserve `--vpc-connector` y el secreto `DATABASE_URL` (`gcloud run jobs describe descargas --region=$REGION`).

**Volver atrás:** `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c101.txt)`. Antes, leé «Volver atrás», al final, punto 3.

---

## Parte D — Functions

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### D1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh functions
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### D2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
curl -s -o /dev/null -w "informe %{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/fuera-de-recorrido
for ruta in pedido limpiar; do
  curl -s -o /dev/null -X POST -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/fuera-de-recorrido/$ruta
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `informe 401`, `pedido 401` y `limpiar 401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.

**Si algo falla:** si alguna ruta da `404`, repetí D1. No sigas con E hasta que dé, pero no dejes pasar mucho entre D y E («Cuándo y cuánto tarda»).

---

## Parte E — Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1, **enseguida de D**.

### E1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh hosting
```

Contestá `s` solo si dice `Desplegando a: invoke-equipos`.

### E2. Comprobá

```bash
source ~/invoke-despliegue.env
for js in motor.js:fueraDeRecorrido preguntas.js:queCuenta estacion-reglas.js:textoFueraDeRecorrido estacion.js:fuera-recorrido editor.js:pv-fuera-recorrido prueba.js:pr-fuera-recorrido admin.js:fr-revisar fuera-recorrido-reglas.js:pasoASegundoPlano comun.js:guardarArchivo supervision.js:fuera_de_recorrido; do
  echo "${js%%:*} $(curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:})"
done
python3 scripts/verificar_despliegues.py
```

**Comprobá:**

- Diez líneas, todas con un número mayor que `0`: el motor, el puesto, el editor, el link de prueba, la administración y la consola de supervisión están publicados.
- La línea de `DESPLIEGUE - C101 respuestas fuera del recorrido.md` empieza con ✘ y abajo dice **una sola** cosa: `FALTA: restricción evento_tipo_check de invoke.evento validada — sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario`. La de `DESPLIEGUE - C90 a C99 …` dice lo mismo. Es la parte F. Si dice algo más, mirá qué: `imagen de descargas con 580c034` es C2, una ruta es D y una marca de `web/js` es E.

**Que recarguen todos.** Fuera de horario, los puestos están cerrados y abren con la versión nueva. Igual:

- **A supervisión:** que recargue la consola y los tableros (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y que **al empezar el turno la sala recargue cada puesto que haya quedado abierto**. Un puesto con la web vieja puede terminar una completa con un rechazo del servidor («Cuándo y cuánto tarda»).
- **A administración e investigación:** que recarguen sus pantallas y el editor. Contales:
  - La vista previa y el link de prueba siguen solo el recorrido actual, con la línea del aviso.
  - En **Exportar** está la tarjeta **Respuestas fuera del recorrido**. Ver «Respuestas fuera del recorrido», después de «Exportar», en el capítulo del investigador de `docs/manual.md`.
- **A la sala:** que lea «Lo que queda fuera del recorrido» en `docs/manual.md`. Volver atrás y cambiar no pierde nada, y la línea gris del aviso no frena.

**Si algo falla:** si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o repetí E1.

---

## Parte F — Validar el CHECK de `invoke.evento`

**Dónde:** la terminal de la VM, **fuera de horario**. Va a mano, por `psql` y con el nombre de la restricción. No lo hagas con un script que valide todo lo que esté `NOT VALID`: `telefono_discable` queda así a propósito (DI-44).

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT convalidated FROM pg_constraint WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 \
  -c "SET lock_timeout = '5s'" -c "SET statement_timeout = 0" -c "\timing on" \
  -c "ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT conname, convalidated FROM pg_constraint WHERE connamespace = 'invoke'::regnamespace AND conname IN ('evento_tipo_check', 'telefono_discable') ORDER BY conname"
```

**Comprobá:**

- La primera consulta da `f`.
- El `ALTER TABLE` termina con `ALTER TABLE` y el tiempo, unos 0,2 s por millón de eventos (B2).
- La última da `evento_tipo_check|t` y `telefono_discable|f`: el nuevo quedó validado y el de DI-44 sigue como estaba.

Y en tu máquina:

```bash
source ~/invoke-despliegue.env
python3 scripts/verificar_despliegues.py
```

**Comprobá:** las líneas de `DESPLIEGUE - C90 a C99 …` y de `DESPLIEGUE - C101 respuestas fuera del recorrido.md` empiezan con ✔.

**Si algo falla:**

- `canceling statement due to lock timeout`: algo tenía `invoke.evento` tomado de una forma que el `VALIDATE` no puede compartir (otra migración, un `VACUUM FULL`). Repetí en unos minutos.
- `check constraint "evento_tipo_check" of relation "evento" is violated by some row`: hay un evento con un tipo que no está en la lista. No pasa con los datos de la aplicación (`test_0046_el_check_queda_not_valid_y_validarlo_no_encuentra_nada_viejo`). No cambies nada: el CHECK sigue `NOT VALID` y frenando los tipos inválidos nuevos. Buscá cuál es con `sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "SELECT tipo, count(*) FROM invoke.evento GROUP BY tipo ORDER BY tipo"` y pasáselo a desarrollo.

**Volver atrás:** no hace falta. Validado o no, el CHECK es el mismo.

---

## Parte G — Prueba de R101.1 a R101.5

**Dónde:** los navegadores de «Qué necesitás» y la terminal de la VM. Usa llamadas de prueba: hacela fuera de horario o con la sala sin llamadas reales.

El cuestionario de prueba reproduce la prueba del pedido, en chico. Tiene seis pantallas:

1. `S_WEB` pregunta `P_WEB`. «No la usa» salta a `S_CANALES`.
2. `S_APP` pregunta `P_APP`.
3. `S_CANALES` pregunta `P_CANAL`.
4. `S_SINWEB` solo se muestra con `P_WEB` = «No la usa».
5. `S_GRILLA` solo se muestra con `P_APP` = «Buena». Es la pantalla que, antes de C101, una respuesta salteada habilitaba.
6. `S_CIERRE` pregunta `P_FIN`.

### G1. El estudio de prueba

1. En tu máquina, el cuestionario:

   ```bash
   cat > ~/c101-prueba.json <<'EOF'
   {"formato": 1, "id": "C101_PRUEBA", "nombre": "Prueba C101", "bloques": [{"id": "B", "pantallas": [
   {"id": "S_WEB", "preguntas": [{"id": "P_WEB", "tipo": "simple", "texto": "¿Cómo califica la web?", "opciones": [{"codigo": "1", "texto": "Buena"}, {"codigo": "2", "texto": "Mala"}, {"codigo": "3", "texto": "No la usa", "ir_a": "S_CANALES"}]}]},
   {"id": "S_APP", "preguntas": [{"id": "P_APP", "tipo": "simple", "texto": "¿Y la aplicación?", "opciones": [{"codigo": "1", "texto": "Buena"}, {"codigo": "2", "texto": "Mala"}]}]},
   {"id": "S_CANALES", "preguntas": [{"id": "P_CANAL", "tipo": "simple", "texto": "¿Qué canal usó por última vez?", "opciones": [{"codigo": "1", "texto": "Sucursal"}, {"codigo": "2", "texto": "Web"}, {"codigo": "3", "texto": "App"}]}]},
   {"id": "S_SINWEB", "mostrar_si": {"op": "==", "args": [{"var": "P_WEB"}, "3"]}, "preguntas": [{"id": "P_SINWEB", "tipo": "simple", "texto": "¿Le interesaría usar la web?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
   {"id": "S_GRILLA", "mostrar_si": {"op": "==", "args": [{"var": "P_APP"}, "1"]}, "preguntas": [{"id": "P_GRILLA", "tipo": "simple", "texto": "¿Recomendaría la aplicación?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
   {"id": "S_CIERRE", "preguntas": [{"id": "P_FIN", "tipo": "simple", "texto": "¿Volvería a usar el servicio?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}
   ]}]}
   EOF
   python3 -m json.tool ~/c101-prueba.json > /dev/null && echo "JSON bien formado"
   ```

   **Comprobá:** imprime `JSON bien formado`.

2. Adm, en **Administración → Estudios → Nuevo estudio**: código `PRUEBA-C101`, nombre «Prueba C101» y **Modo de discado** `preview`. Después, en **Parámetros**, tarjeta **Encuestadores asignados**: tildá a Ana y **Guardar asignación**.
3. **Muestra**, tarjeta **Cargar guía**: una guía con dos casos, identificadores `C1` y `C2`, cada uno con el teléfono de alguien del equipo.
4. Inés, en el editor del cuestionario de «Prueba C101»: **Importar JSON** y elegí `~/c101-prueba.json`. **Guardar** y **Publicar**.
5. Adm, en **Cuotas → Nueva cuota** (solo la administración crea cuotas): nombre «Prueba C101», **Objetivo absoluto** `0` y, en **Qué casos caen en la cuota**, `P_APP` es «Buena» **y** `P_CANAL` es «Web». Abajo dice que «esta se controla durante la entrevista». **Crear**. Con objetivo 0 está llena desde el principio.
6. Adm: **Parámetros → Activar**.

### G2. R101.1, R101.2 y P1 en la vista previa del editor

Inés, en la **Vista previa** del editor de «Prueba C101» (**Reiniciar** si ya tocaste algo):

1. `P_WEB` **Buena**, **Siguiente**. `P_APP` **Buena**, **Siguiente**: estás en `S_CANALES`.
2. **Atrás**, **Atrás**: estás en `S_WEB`. Cambiá a **No la usa** y **Siguiente**. Estás en `S_CANALES`, y una línea en gris dice «Este cambio deja 1 respuesta fuera del recorrido. Si volvés a la opción anterior, se recupera.» (P1). Es `P_APP`.
3. `P_CANAL` **App**, **Siguiente**: `S_SINWEB`. `P_SINWEB` **Sí**, **Siguiente**: sigue `S_CIERRE`, **no** `S_GRILLA` (R101.1: `P_APP` quedó afuera y ya no la habilita).
4. **Atrás** hasta `S_WEB`, elegí **Buena** otra vez y **Siguiente**. `S_APP` muestra **Buena** marcada (R101.2: volvió lo que estaba contestado). La línea dice otra vez «Este cambio deja 1 respuesta fuera del recorrido…»: ahora es `P_SINWEB`, que queda afuera al volver a la rama de la web.
5. **Siguiente**, **Siguiente**: después de `S_CANALES` sigue `S_GRILLA`, porque `P_APP` = «Buena» volvió al recorrido.

**Con un link de prueba.** **Links de prueba → Generar otro link**, **📋 Copiar el link** y abrilo en una ventana privada. Repetí los pasos 1 a 5: tiene que dar lo mismo, con la misma línea del aviso.

### G3. R101.1, R101.3, R101.4 y P1 en el puesto: una completa con una rama abandonada

Ana, en «Prueba C101»: **Pedir caso** y **Llamar**. Que atienda alguien del equipo. **Calificar llamada → 4 Contesta** y **Calificar encuesta → Acepta**.

1. `P_WEB` **Buena**, **Siguiente**. `P_APP` **Buena**, **Siguiente**.
2. **Atrás**, **Atrás**. Cambiá `P_WEB` a **No la usa**, **Siguiente**: está la línea «Este cambio deja 1 respuesta fuera del recorrido…».
3. `P_CANAL` **Web**, **Siguiente**. **No** sale **Fuera de cuota** (R101.3). La cuota pide `P_APP` Buena y `P_CANAL` Web, y `P_APP` Buena quedó fuera del recorrido. Antes de C101 la sacaba.
4. `P_SINWEB` **Sí**, `P_FIN` **Sí**. **Fin del cuestionario → Terminar como Completa**. El servidor la acepta (R101.1).

Anotá cuál de los dos casos le tocó: abajo, `C1`.

**Comprobá**, en la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT c.identificador, e.datos ->> 'variable', e.datos ->> 'regla', coalesce(e.datos ->> 'origen', 'puesto') FROM invoke.evento e JOIN invoke.caso c ON c.id = e.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C101' AND e.tipo = 'respuesta_descartada' ORDER BY e.id" -c \
  "SELECT c.identificador, e.datos ->> 'codigo', e.datos ->> 'recorrido' FROM invoke.evento e JOIN invoke.caso c ON c.id = e.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C101' AND e.tipo = 'disposicion_encuesta' ORDER BY e.id"
```

- La primera da `C1|P_APP|cierre|puesto`: al completar se descartó lo de la rama abandonada, con la regla de cierre.
- La segunda da `C1|3|actual`: la Completa, con la marca de que se tomó con el recorrido actual.

### G4. R101.4 en una Interrumpida: descarta lo salteado antes del corte y conserva lo posterior

Ana: **Pedir caso** (le toca `C2`), **Llamar**, **4 Contesta**, **Acepta**.

1. `P_WEB` **Buena**, `P_APP` **Buena**, `P_CANAL` **Sucursal**, `P_GRILLA` **Sí**, `P_FIN` **Sí**: llega a **Fin del cuestionario**. No termines.
2. **Volver a la última pantalla** (vuelve a `S_CIERRE`) y **Atrás** cuatro veces, hasta `S_WEB`. Cambiá a **No la usa**, **Siguiente**. La línea dice «Este cambio deja 2 respuestas fuera del recorrido. Si volvés a la opción anterior, se recuperan.» Son `P_APP` y `P_GRILLA`.
3. **Siguiente** en `S_CANALES`: estás en `S_SINWEB`, sin contestar. **Interrumpir**, motivo **Cortó**.

`S_SINWEB` es el punto de corte. Por eso:

- `P_APP` está en una pantalla salteada **antes** del corte, y se descarta.
- `P_GRILLA` está **después** del corte, y se conserva para cuando se retome.

**Comprobá**, en la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT c.identificador, e.datos ->> 'variable', e.datos ->> 'regla', coalesce(e.datos ->> 'origen', 'puesto') FROM invoke.evento e JOIN invoke.caso c ON c.id = e.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C101' AND e.tipo = 'respuesta_descartada' AND c.identificador = 'C2' ORDER BY e.id" -c \
  "SELECT c.identificador, r.variable, coalesce(r.valor::text, 'NULL') FROM invoke.respuesta_vigente r JOIN invoke.caso c ON c.id = r.caso_id JOIN invoke.estudio s ON s.id = c.estudio_id WHERE s.codigo = 'PRUEBA-C101' AND c.identificador = 'C2' ORDER BY 1, 2"
```

- La primera da `C2|P_APP|tramo|puesto`.
- La segunda, cinco líneas: `C2|P_APP|NULL`, `C2|P_CANAL|"1"`, `C2|P_FIN|"1"`, `C2|P_GRILLA|"1"` y `C2|P_WEB|"3"`.

**La parcial.** El supervisor, en la consola, **Parciales** de «Prueba C101»: la fila de `C2` dice **Respuestas** `4`, sin contar el nulo. **Promover a completa**, con un motivo («prueba de C101»), y **Promover**.

**Comprobá:** repetí la primera consulta de arriba. Ahora da además `C2|P_GRILLA|cierre|promocion`. Al volverse Completa se aplica la regla de cierre, con el supervisor como autor.

### G5. R101.4 en la exportación

**Administración → Exportar** de «Prueba C101», con **Incluir casos no completos**, **CSV**:

- En `C1` y `C2`, `P_APP` está vacía.
- En `C2`, también `P_GRILLA`.

No queda nada de una rama abandonada.

### G6. R101.5: el informe

1. Adm, en **Administración → Exportar** de «Prueba C101»: abajo está la tarjeta **Respuestas fuera del recorrido**. Tocá **Revisar casos**. Dice «2 casos revisados (los que cambiaron alguna respuesta o tienen respuestas de otra versión).». En **No completos (0)** dice «Ninguno con respuestas fuera del recorrido.» y en **Completas inconsistentes (0)**, «Ninguna.». Los dos casos se tomaron con C101: no quedó nada que limpiar, y no aparece **Limpiar**.
2. **📗 Excel** baja `PRUEBA-C101-fuera-de-recorrido.xlsx`, con las hojas **Ficha**, **No completas** y **Completas inconsistentes**.
3. Inés, en la misma tarjeta: ve el informe y el Excel. **Limpiar** nunca le aparece: es solo de la administración.

La limpieza se prueba en la parte H, sobre los casos de antes que de verdad la necesitan. También la cubren los tests automáticos (`test_r101_5_*` en `tests/test_c101.py`).

### G7. Dejar todo como estaba

1. Adm, en **Cuotas**: **Borrar** en la cuota «Prueba C101».
2. En el editor, **Links de prueba**: **Revocar** el link de G2.
3. Adm: **Parámetros → Cerrar** y confirmá con **Cerrar**. «Prueba C101» queda cerrado.

---

## Parte H — El informe de los estudios en curso

**Dónde:** el navegador del administrador y la terminal de la VM. Se puede hacer en horario: el informe solo lee. La limpieza escribe, pero solo en casos que no están en una entrevista en curso.

### H1. Revisar cada estudio

Con `~/fuera-recorrido-antes-c101.txt` de B2 a mano, por cada estudio activo o pausado: **Administración → Exportar**, elegí el estudio y, en **Respuestas fuera del recorrido**, **Revisar casos**.

- **No completos**: el caso, su disposición y las respuestas fuera del recorrido con su valor (`P_APP = 1`). La columna de la derecha dice por qué un caso no se limpia:
  - «entrevista en curso: se limpia cuando termine (R101.4)»;
  - «tiene respuestas de otra versión del cuestionario: no se limpia».
- **Completas inconsistentes**: la pantalla de más y la respuesta salteada que la habilitó. Solo se señalan: no se corrigen sin volver a preguntar.
- **📗 Excel** baja `CODIGO-fuera-de-recorrido.xlsx` para pasarle a investigación y a procesamiento.

Los números coinciden con los de B2, salvo los casos que se tomaron o cerraron en el medio.

**Si tarda más de un minuto.** La tarjeta dice «El informe tarda más de un minuto: se arma en segundo plano. Te avisamos acá cuando esté listo; también queda en «Mis descargas».».

- Cada 10 s mira si está listo. Cuando lo está, avisa y ofrece **📗 Descargar Excel**.
- El pedido aparece también en la consola de supervisión, en la tarjeta **Mis descargas** de **Descargar grabaciones** o de **Detalle de llamadas**, como «Informe de respuestas fuera del recorrido (C101)».
- Un informe que fue a segundo plano no ofrece **Limpiar** desde la tarjeta.

### H2. Limpiar, si Equipos lo decide

La limpieza es opcional y la decide Equipos estudio por estudio. Aplica el descarte de R101.4 a los no completos: un nulo y su `respuesta_descartada` con el valor anterior. Usa la regla de la disposición de cada caso, así que una Interrumpida conserva lo posterior a su corte. No toca las completas, las entrevistas en curso ni los casos con respuestas de otra versión. Con `conservar`, la tarjeta no ofrece limpiar.

1. Adm, con el informe a la vista: **Limpiar N casos**. La confirmación dice «Se van a limpiar N casos y M respuestas fuera del recorrido. Cada una queda en blanco con su evento «respuesta_descartada» y el valor anterior, y la limpieza queda registrada con tu nombre. Las completas y las entrevistas en curso no se tocan.» Confirmá con **Limpiar N casos**.
2. Sale «Limpieza hecha: N casos, M respuestas.» y el informe se revisa solo: **No completos** queda vacío, salvo los que tienen nota.

**Comprobá**, en la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT e.id, e.ocurrido_en, s.codigo, e.autor, e.datos ->> 'casos', e.datos ->> 'variables' FROM invoke.evento e JOIN invoke.estudio s ON s.id = e.estudio_id WHERE e.tipo = 'limpieza_fuera_de_recorrido' ORDER BY e.id DESC LIMIT 5" -c \
  "SELECT e.datos ->> 'limpieza_evento', e.datos ->> 'regla', count(*), count(DISTINCT e.caso_id) FROM invoke.evento e WHERE e.tipo = 'respuesta_descartada' AND e.datos ->> 'origen' = 'limpieza' GROUP BY 1, 2 ORDER BY 1 DESC, 2"
```

- La primera lista cada limpieza: el id, cuándo, en qué estudio, el uid del administrador, y los casos y respuestas que se confirmaron. Anotá el id: es el que pide «Volver atrás», punto 5.
- La segunda da, por limpieza y por regla, cuántos descartes dejó y en cuántos casos. La suma de una limpieza puede pasar las respuestas que se confirmaron: una fórmula del camino calculada con una respuesta que quedó afuera se reemplaza por su valor recalculado, y lleva su propio `respuesta_descartada` con `valor_recalculado`.

**Si algo falla:**

- «los casos cambiaron desde el informe: revisalos de nuevo antes de limpiar»: alguien retomó o cerró uno de los casos entre que lo revisaste y que limpiaste. No se escribió nada: tocá **Revisar casos** y volvé a limpiar.
- «son demasiados casos para limpiarlos de una vez desde acá»: la limpieza también tiene el tiempo de la API. Pasale el caso a desarrollo.
- «solo la administración limpia las respuestas fuera del recorrido»: el usuario no es administrador, o no está activo.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A2: la copia queda en `FAILED` | La consola de Cloud SQL → Backups dice por qué. No sigas sin copia |
| B2: hay gente conectada | La sala no está vacía. Esperá o avisá: entre D y E un puesto viejo puede ver un rechazo al completar |
| B2: el informe da `sin_revisar` | Un caso con una expresión que el motor no puede evaluar. No frena el despliegue; la parte H dice cuál |
| B3: `lock_not_available` | Alguien tuvo `invoke.evento` o `invoke.descarga` tomada más de 5 s. No cambió nada: repetí B3 (ver B3, «Si algo falla») |
| B3: la migración falla por otra cosa | El mensaje dice por qué. La migración se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: «los conteos no cambiaron» o «los cuestionarios no cambiaron» no aparece | Si no es alguien que guardó en el editor, no despliegues C, D ni E; pasale el `diff` a desarrollo |
| Desde B3: la línea de C90 a C99 del verificador da ✘ con `evento_tipo_check` | Es esperable: la `0046` reemplazó ese CHECK `NOT VALID`. Se arregla en F |
| C2: la ejecución del trabajo falla | `gcloud run jobs executions list --job=descargas --region=$REGION` y el log de la última. Si no llega a la base, mirá que conserve la red y el secreto `DATABASE_URL`. Sin el trabajo nuevo **no sigas con D** |
| D2: alguna ruta da `404` | Functions quedó en la versión anterior: repetí D1 |
| E2: algún número da `0` | Hosting viejo o caché del navegador: recargá forzando, o repetí E1 |
| E2: el verificador dice que falta la imagen de `descargas` | C2 no quedó: repetilo |
| Un puesto, al terminar: «la entrevista no está completa: …» o «el flujo del cuestionario termina con la disposición …», o una cuota en vivo que no coincide | Ese puesto tiene la web vieja: que recargue forzando (Ctrl+Shift+R) y que vuelva a terminar la entrevista. Lo contestado ya está guardado |
| G2: la vista previa visita `S_GRILLA` después de **No la usa**, o no muestra la línea del aviso | El editor tiene la web vieja: recargá forzando |
| G3: sale **Fuera de cuota** en el paso 3 | El puesto o Functions están en la versión anterior: mirá E2 y D2. Cerrá la entrevista y repetí con el otro caso |
| G3: al terminar, «la entrevista no está completa: …» | Puesto con la web vieja: recargá forzando y volvé a **Terminar como Completa** |
| G4: `P_GRILLA` también quedó en nulo con `tramo` | El corte no quedó en `S_SINWEB`, por ejemplo porque contestaste `P_SINWEB` antes de interrumpir. Repetí con otro caso |
| G6 o H1: «el estudio no tiene cuestionario publicado» | Ese estudio no tiene versión publicada: no hay recorrido que revisar |
| H1: «No se armó el informe: …» | El trabajo en segundo plano falló: el detalle está en `gcloud run jobs executions list --job=descargas --region=$REGION` y su log. Si la tarjeta dice «No se pudo armar el archivo…» y el log dice «el rango de fechas es obligatorio», lo tomó el trabajo viejo como un pedido de grabaciones: repetí C2 y pedilo de nuevo desde la tarjeta |
| F: `lock timeout` o una fila que viola el CHECK | Ver F, «Si algo falla» |

## Volver atrás

En orden inverso al despliegue. Ninguno corta llamadas.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
2. **Functions**, **enseguida** del punto 1, por lo mismo que D y E van juntos: un puesto y un servidor con motores distintos pueden no coincidir al completar. En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/fuera-de-recorrido` da `404`. Que recarguen todos. Con las Functions de antes:

   - el flujo vuelve a leer todo lo guardado;
   - solo se descarta al completar;
   - lo que se descartó con C101 queda descartado, con sus eventos.
3. **El trabajo `descargas`. No hace falta volverlo**: el nuevo arma también los pedidos de antes. Si igual lo volvés, que no quede ningún informe en cola: un trabajo viejo lo dejaría en fallo. En la terminal de la VM:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT count(*) FROM invoke.descarga WHERE tipo = 'fuera_de_recorrido' AND estado IN ('en_cola', 'armando')"
   ```

   **Comprobá:** `0`. Después, en tu máquina: `gcloud run jobs update descargas --region=$REGION --image=$(cat ~/descargas-antes-c101.txt)`.
4. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c101.commit)`.
5. **Una limpieza.** Se revierte con los hechos que dejó. Cada `respuesta_descartada` de la limpieza tiene el `limpieza_evento` y el `valor_anterior`. El SQL vuelve a poner el valor anterior como respuesta vigente, solo donde sigue estando lo que dejó la limpieza:
   - para una respuesta, el nulo;
   - para una fórmula, su `valor_recalculado`.

   Si el caso se retomó después y se contestó otra cosa, eso no se pisa. En la terminal de la VM, con el id de la limpieza (H2) en lugar de `ID_DE_LA_LIMPIEZA`:

   ```bash
   LIMPIEZA=ID_DE_LA_LIMPIEZA
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT id, ocurrido_en, autor, datos ->> 'casos', datos ->> 'variables' FROM invoke.evento WHERE tipo = 'limpieza_fuera_de_recorrido' AND id = '$LIMPIEZA'" -c \
     "SELECT count(*) FILTER (WHERE coalesce(v.valor, 'null'::jsonb) = coalesce(e.datos -> 'valor_recalculado', 'null'::jsonb)), count(*) FILTER (WHERE coalesce(v.valor, 'null'::jsonb) <> coalesce(e.datos -> 'valor_recalculado', 'null'::jsonb)) FROM invoke.evento e JOIN invoke.respuesta_vigente v ON v.caso_id = e.caso_id AND v.variable = e.datos ->> 'variable' WHERE e.tipo = 'respuesta_descartada' AND e.datos ->> 'limpieza_evento' = '$LIMPIEZA'"
   ```

   **Comprobá:**

   - La primera consulta muestra la limpieza: cuándo, quién, casos y respuestas.
   - La segunda da `A|B`. `A` es cuántas se van a reponer. `B` es cuántas ya cambiaron después y no se tocan; casi siempre es `0`.

   Si está bien, reponé:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c "BEGIN" -c \
     "INSERT INTO invoke.respuesta (caso_id, cuestionario_id, variable, valor) SELECT e.caso_id, v.cuestionario_id, e.datos ->> 'variable', e.datos -> 'valor_anterior' FROM invoke.evento e JOIN invoke.respuesta_vigente v ON v.caso_id = e.caso_id AND v.variable = e.datos ->> 'variable' WHERE e.tipo = 'respuesta_descartada' AND e.datos ->> 'limpieza_evento' = '$LIMPIEZA' AND coalesce(v.valor, 'null'::jsonb) = coalesce(e.datos -> 'valor_recalculado', 'null'::jsonb) ORDER BY e.id" -c "COMMIT"
   ```

   **Comprobá:**

   - Termina con `INSERT 0 A`, con el mismo `A` de antes, y `COMMIT`.
   - Repetí la segunda consulta: ahora da `0|` y la suma de `A` y `B` (por ejemplo, `0|7`). Lo repuesto ya no es lo que dejó la limpieza, así que repetir el `INSERT` no repone nada dos veces.
   - **Revisar casos** en la tarjeta vuelve a listar esos casos.

   Nada se borra: `invoke.respuesta` es de solo agregar. Las filas nuevas quedan con la hora de la reposición y sin encuestador. El hecho de la limpieza y sus descartes siguen como registro.

**La migración no se deshace.** Lo que deja puede quedar con la versión anterior:

- Los CHECK de `invoke.descarga` y de `invoke.evento` son superconjuntos de los de antes. Validado o no, el de `invoke.evento` no molesta: la versión anterior no escribe el tipo nuevo.
- `enlace_descarga` hace lo mismo que antes con las grabaciones y el detalle de llamadas.
- Las dos funciones nuevas y el disparador no los usa nadie: el disparador solo mira el tipo `limpieza_fuera_de_recorrido`.
