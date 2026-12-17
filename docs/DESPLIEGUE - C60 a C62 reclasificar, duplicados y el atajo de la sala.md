# Desplegar C60 a C62: reclasificar, duplicados y el atajo de la sala — INVOKE 2

Dec 17, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/INVOKE 2 — C60 a C62 reclasificar, duplicados y el atajo de la sala.md`. Los pasos se siguen en orden. El pedido trae tres cambios:

- **C60. Corregir la disposición de encuesta de un intento.** Desde la consola de supervisión, con motivo y nombre, sin tocar el intento original. Los reportes la leen solos.
- **C61. Impedir teléfonos repetidos en un estudio.** Un parámetro del estudio, apagado por defecto. Prendido, la carga y el número agregado a mano rechazan el teléfono que ya está en otro caso del estudio.
- **C62. Los números de un encuestador desde su tarjeta.** El supervisor toca la tarjeta en la sala y ve lo mismo que el encuestador ve en **Mis números**, con el promedio de la sala al lado.

Los tres van en una sola versión y en una sola guía (DI-163): las Functions nuevas usan las dos migraciones. Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión y no hace falta este documento.

La guía supone aplicado C54 a C59 (`docs/DESPLIEGUE - C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md`), es decir, la base en la migración `0029`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Dos migraciones:<ul><li>`0030` (C61): la columna `estudio.impedir_telefonos_repetidos`, apagada en todos los estudios; un disparador en `invoke.telefono` que, con el parámetro prendido, rechaza un teléfono que ya está en otro caso del estudio; y las funciones del resumen previo de la carga y del listado de repetidos.</li><li>`0031` (C60): la validación de la corrección de un intento, la proyección que la aplica y la «posición» de una disposición (DI-164). Redefine, sin cambiar su forma, la vista `caso_ultima_disp_enc`, `clasificar_casos`, `tablero_calcular` y `productividad`. Suma la búsqueda de intentos, las consecuencias de una corrección, la marca del estudio corregido y el resumen de correcciones.</li></ul>Sin correcciones, todos los números dan lo mismo que antes. No toca ningún caso, evento, respuesta ni cuota |
| Functions | Rutas nuevas:<ul><li>C62: `/api/supervision/estudios/{id}/puestos/{participante}/numeros`.</li><li>C61: `/api/estudios/{id}/telefonos-repetidos`; la revisión de la guía cuenta los repetidos.</li><li>C60: `/api/supervision/estudios/{id}/intentos` (la búsqueda), `/api/supervision/llamadas/{id}/consecuencias`, `/api/supervision/llamadas/{id}/corregir`, `/api/supervision/estudios/{id}/corregir` (varios), `/api/estudios/{id}/correcciones` y `/api/estudios/{id}/correcciones/revisadas`.</li></ul> |
| Hosting | La consola de supervisión, con el panel de la tarjeta (C62) y **Corregir clasificaciones** (C60). Administración, con el parámetro de C61 en **Parámetros**, los repetidos en **Muestra** y la marca del estudio corregido en **Estudios** y **Reportes**. El puesto muestra las correcciones en el historial del caso. El tablero, las correcciones en **Sala** y en **Resumen** |

No cambia nada del PBX, de Cloud Run (ni `ari`, ni `pacer`, ni `sala`, ni `descargas`), de las variables de Functions ni de `web/js/config.js`.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: migrar a `0031` | No. Mientras migra (segundos), la base no acepta eventos y los puestos esperan | 10 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | Prueba de C60 a C62, con la comprobación de la ficha técnica | No | 30 minutos |

**Se puede hacer en horario de sala.** Nada se reinicia. La parte D usa un estudio de prueba, no uno en campo. Después de C, los puestos y las consolas tienen que recargar para ver lo nuevo; mientras tanto, la versión anterior de las pantallas sigue andando.

Las partes van en orden: **B va antes que C.** Las Functions nuevas leen las funciones de la `0030` y la `0031` (la lista de estudios ya pregunta por la marca de C60). Las migraciones andan con las Functions viejas.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte D:
  - un usuario **supervisor**, un **administrador** y un **investigador**;
  - **un encuestador de prueba** (abajo, Ana) asignado a un **estudio de prueba** activo, con casos pendientes;
  - una guía CSV chica con dos líneas que repitan un teléfono (por ejemplo `099 100 200` y `+598 99 100 200`).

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
ls web/js/config.js db/migrations/0030_telefonos_repetidos.sql db/migrations/0031_reclasificar.sql web/js/reclasificar-reglas.js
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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0031_reclasificar.sql && echo "la versión trae C60 a C62"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c60.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk services
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C60 a C62`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX ni los servicios de Cloud Run.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c60.commit)`.

### B2. La foto de antes

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

La `0031` cambia cómo se elige la disposición vigente de un caso. Sin correcciones tiene que dar exactamente lo mismo, así que antes de migrar se anotan los conteos de todos los estudios a un instante fijo (`CORTE`), para compararlos después con el mismo instante.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()")
echo "$CORTE" | tee ~/corte-c60.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, invoke.conteo_tasas(id, 'parcial', '$CORTE') FROM invoke.estudio ORDER BY id" > ~/conteos-antes-c60.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" | tee ~/casos-antes-c60.txt
wc -l ~/conteos-antes-c60.txt
```

**Comprobá:** el `echo` muestra una fecha y hora, y `wc -l` cuenta una línea por estudio.

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0030_telefonos_repetidos.sql` y `aplicada 0031_reclasificar.sql`, y termina con `accesos verificados`.

Ahora, lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FILTER (WHERE impedir_telefonos_repetidos) FROM invoke.estudio"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.evento WHERE tipo = 'disposicion_encuesta' AND datos ->> 'origen' = 'reclasificacion'"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname IN ('evento_reclasificar', 'telefono_repetido') ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT has_function_privilege('invoke_app', 'invoke.buscar_intentos(bigint, jsonb)', 'EXECUTE'), has_table_privilege('invoke_app', 'invoke.evento', 'UPDATE')"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, invoke.conteo_tasas(id, 'parcial', '$(cat ~/corte-c60.txt)') FROM invoke.estudio ORDER BY id" | diff ~/conteos-antes-c60.txt - && echo "los conteos no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estado, count(*) FROM invoke.caso_estado GROUP BY estado ORDER BY estado" | diff ~/casos-antes-c60.txt - && echo "los casos no cambiaron"
```

**Comprobá**, consulta por consulta:

1. `0`: ningún estudio tiene prendido el parámetro de C61 (R61.1).
2. `0`: todavía no hay correcciones.
3. Dos líneas, `evento_reclasificar` y `telefono_repetido`.
4. `t|f`: la aplicación usa la búsqueda y sigue sin poder modificar un hecho.
5. `los conteos no cambiaron`, sin ninguna línea de `diff` antes: la `0031` no movió ningún número (DI-164).
6. `los casos no cambiaron`. Si hay sala trabajando, alguna cuenta puede moverse por la operación normal entre B2 y este paso; lo que importa es el 5, que usa un instante fijo.

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Cada migración se aplica en una transacción: la que falló se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el 5 muestra diferencias, **no sigas**: la `0031` cambió un número sin que nadie corrigiera nada. Guardá la salida del `diff` y pasásela a desarrollo. Mientras tanto, no publiques la versión nueva de Functions (parte C): la anterior no corrige nada.

**Volver atrás:** las migraciones no se deshacen. Lo que agregan no cambia nada para la versión que sigue corriendo: ver «Volver atrás», al final.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: la parte D la vuelve a usar. La parte C va en otra terminal, en tu máquina.

---

## Parte C — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. Desplegar

```bash
source ~/invoke-despliegue.env
bash scripts/desplegar_web.sh
```

El script verifica el proyecto, `python3.12`, `functions/.env.$PROYECTO`, los secretos y `web/js/config.js` antes de tocar nada, y muestra `Desplegando a: invoke-equipos`. Contestá `s` solo si el nombre es ese.

### C2. Comprobá

```bash
source ~/invoke-despliegue.env
curl -s https://$PROYECTO.web.app/api/salud
for ruta in estudios/1/telefonos-repetidos estudios/1/correcciones supervision/estudios/1/puestos/1/numeros supervision/llamadas/1/consecuencias; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -o /dev/null -w "intentos %{http_code}\n" -X POST -H 'Content-Type: application/json' -d '{}' \
  https://$PROYECTO.web.app/api/supervision/estudios/1/intentos
for js in reclasificar-reglas.js:avisosCorreccion mis-numeros-reglas.js:fila-sala guia-mapeo.js:textoRevisionRepetidos supervision.js:pintarCorrecciones; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Cuatro líneas con `401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. `intentos 401`.
4. Cuatro números mayores que `0`: la corrección, el panel de la tarjeta, la revisión de repetidos y la pantalla nueva de la consola están publicados.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a supervisión, administración e investigación que recarguen sus pantallas.

**Si algo falla:**

- Si alguna ruta da `404`, Functions no se desplegó: `bash scripts/desplegar_web.sh functions`.
- Si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o `bash scripts/desplegar_web.sh hosting`.
- Si **Estudios** en Administración da un error que menciona `estudio_correcciones`, la `0031` no está aplicada: repetí B3.

---

## Parte D — Prueba

**Dónde:** el navegador, con los usuarios de «Antes de empezar», y la terminal de la VM para las consultas.

### C62. El atajo de la sala

1. Ana entra al puesto en el estudio de prueba y hace dos o tres llamadas.
2. El supervisor abre **Supervisión → Sala en vivo** y toca la tarjeta de Ana (no un botón): se abre un panel a la derecha con sus completas, horas de sesión, horas en llamada y sus llamadas con las dos disposiciones, y una fila **Promedio de la sala**. Son los mismos números que Ana ve en su **Mis números** de hoy.
3. Con el panel abierto, la sala sigue actualizándose, y **Escuchar** en la tarjeta escucha (no abre ni cierra el panel). **×** o Escape cierra el panel y la sala queda donde estaba.

### C61. Teléfonos repetidos

4. El administrador abre el estudio de prueba → **Muestra** → **Teléfonos repetidos → Ver los que ya hay**: lista los números que ya están en más de un caso, o dice que no hay ninguno.
5. En **Parámetros**, tilda **Impedir teléfonos repetidos en este estudio** y guarda. Si ya había repetidos, antes de guardar avisa cuántos y que no se borra ni se fusiona nada (R61.6).
6. En **Muestra → Cargar guía**, elegí la guía CSV con el teléfono repetido y **Revisar**: la revisión dice «1 línea repite un teléfono… se va a rechazar», con la línea y el caso con el que choca. **Cargar**: la carga termina con esa línea rechazada «por teléfono repetido» y las demás cargadas.
7. Destildá el parámetro y guardá, para dejar el estudio de prueba como estaba.

### C60. Corregir una clasificación, y que la ficha técnica cambie

Esta es la comprobación que no puede faltar: si la corrección queda escrita y la ficha técnica no se mueve, los reportes no la están leyendo, y eso es peor que no tenerla.

8. Ana atiende una llamada y la clasifica **Rechazada** (disposición de encuesta 4). Anotá el teléfono.
9. En la terminal de la VM, los conteos del estudio de prueba, antes (reemplazá `ID_ESTUDIO` por su número):

```bash
ESTUDIO=ID_ESTUDIO
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.conteo_tasas($ESTUDIO, 'parcial') -> 'marco'" | tee ~/marco-antes-c60.txt
```

10. El supervisor abre **Supervisión → Corregir clasificaciones**, elige el estudio de prueba y busca por el teléfono, escrito distinto (con espacios o con `+598`): aparece el intento de Ana, con «4 · Rechazada». **Corregir** → **Pasa a: 3 · Completa**: el aviso dice que suma una completa. Escribí un motivo («prueba del despliegue») y confirmá. La fila queda «3 · Completa», «decía 4 · Rechazada», **corregida**, y la búsqueda sigue ahí.
11. De nuevo en la VM, los conteos después:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.conteo_tasas($ESTUDIO, 'parcial') -> 'marco'" | tee ~/marco-despues-c60.txt
diff ~/marco-antes-c60.txt ~/marco-despues-c60.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, datos ->> 'origen', datos ->> 'desde', datos ->> 'codigo', autor FROM invoke.evento WHERE estudio_id = $ESTUDIO AND tipo = 'disposicion_encuesta' ORDER BY id DESC LIMIT 2"
```

**Comprobá:**

- El `diff` muestra el cambio: en `marco`, `C` sube en 1 y `R` baja en 1.
- La última línea de la segunda consulta es `disposicion_encuesta|reclasificacion|4|3|` seguido del supervisor que corrigió; la anterior, el intento de Ana, tal cual: la corrección no lo tocó.
- En **Administración → Reportes** del estudio de prueba, la ficha técnica cuenta una completa más que antes de la corrección y dice **Correcciones: 1 intento corregido**.

12. Tocá el caso en la fila: la ficha muestra el intento con **Rechazada → Completa**, quién y por qué (R60.6).
13. Volvé a corregir el mismo intento a **4 · Rechazada** con el motivo «deshace la prueba del despliegue»: los conteos vuelven a los de antes (repetí la consulta del paso 11 y compará con `~/marco-antes-c60.txt`). Las dos correcciones quedan en el log: no se borran.
14. Un encuestador no ve **Corregir clasificaciones**, y un investigador tampoco (solo supervisión y administración, R60.5).

### C60. El estudio cerrado

Solo si hay un estudio cerrado **de prueba** para usar; si no, salteá este punto. No lo hagas con un estudio real: lo deja marcado.

15. Con el estudio de prueba cerrado, una corrección avisa antes de confirmar que el estudio está cerrado. Después, **Administración → Estudios** lo muestra con **números cambiados tras el cierre**, y **Reportes** con el aviso y **Dar por revisado**.
16. El investigador entra a **Reportes** y toca **Dar por revisado**: la marca se va y queda «revisadas por» con su nombre.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué. La migración que falló se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: «los conteos no cambiaron» no aparece | La `0031` movió un número sin correcciones. No despliegues C; pasale el `diff` a desarrollo |
| C2: alguna ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| Administración → Estudios da un error | Si menciona `estudio_correcciones`, falta la `0031` (B3) |
| D2: tocar la tarjeta no abre nada | La consola no recargó (C2). Si tocás un botón, hace lo del botón: la tarjeta se toca fuera de los botones |
| D6: la línea repetida se carga igual | El parámetro no quedó prendido (D5): en **Parámetros** tiene que estar tildado. La revisión dice «este estudio admite repetidos: entra igual» cuando está apagado |
| D10: la búsqueda no encuentra el intento | El intento no tiene disposición de encuesta (no fue un «Contesta»), o la fecha está fuera de **Desde** y **Hasta**. Vacías, buscan en todo el estudio |
| D10: «el caso está en uso» | Ana todavía tiene el caso abierto. Se corrige cuando lo suelta |
| D11: el `diff` no muestra nada | **No sigas usando la corrección.** Si el evento de la segunda consulta existe y los conteos no cambiaron, los reportes no la leen: pasale a desarrollo las dos salidas. Si el evento no existe, la corrección no se guardó: mirá el mensaje de la pantalla |
| D11: cambió algo más que `C` y `R` | El intento no decidía el caso (había otro intento después): la pantalla lo avisa. Usá un caso con un solo intento |

## Volver atrás

Las migraciones no se deshacen. Lo que agregan no cambia nada para la versión anterior:

- La `0030` deja el parámetro apagado en todos los estudios, y apagado no hace nada. Si alguien lo prendió y vas a volver a la versión anterior, **apagalo antes** desde **Parámetros**: la versión anterior no muestra el parámetro, pero la base lo sigue haciendo cumplir.
- La `0031` da los mismos números sin correcciones (B3, punto 5). Las correcciones que ya se hicieron **siguen contando**, porque las lee la base: la ficha técnica, las cuotas y el tablero las incluyen con cualquier versión de Functions. Lo que se pierde al volver es la pantalla para hacer más, ver el historial y la marca del estudio cerrado.

1. **Functions y Hosting.** Hosting: consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Functions, en tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/correcciones` da `404`.
2. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c60.commit)`.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: una corrección ya hecha cuenta en todos los reportes, nadie puede escribir una corrección sin pasar por la validación de la `0031`, y un estudio con el parámetro de C61 prendido sigue rechazando teléfonos repetidos.
