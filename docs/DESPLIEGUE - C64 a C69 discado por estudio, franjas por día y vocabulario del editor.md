# Desplegar C64 a C69: discado por estudio, franjas por día y vocabulario del editor — INVOKE 2

Dec 18, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión del pedido `specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md`. Los pasos se siguen en orden. El pedido trae seis cambios:

- **C64. Cada estudio declara qué tipos de número disca.** Un estudio nuevo arranca con los tipos nacionales. El catálogo trae **un destino del exterior por código de país** (todos los países, unos doscientos): ninguno se disca hasta que un administrador lo agrega al estudio en **Parámetros**, con una advertencia de costo y rastro de quién y cuándo. La base lo hace cumplir donde arma la cadena de discado: la carga de guía, el discado manual y el discador rechazan un tipo que el estudio no tiene. El 911 sigue sin discarse nunca.
- **C65. «Que la retome yo» arranca desmarcada** en el diálogo de agendar.
- **C66. Botón «Cambiar de estudio»** en el puesto: pasa a otro estudio sin repetir la prueba de audio, avisa antes si el caso en mano vuelve a la cola y no deja cambiar con un caso sin clasificar.
- **C67. Franjas por tipo de día** (lunes a viernes, sábado, domingo). El reintento respeta el tipo de día, y un día sin franjas no se llama. Las franjas quedan fijas con la primera llamada del estudio.
- **C68. El editor ofrece las disposiciones por nombre** en «terminar con la disposición», de la versión del diccionario del estudio, y no un número libre con un 20 precargado.
- **C69. «Aleatorizar» es el único término** del editor (antes había «barajar», «rotar» y «randomizar»).

> **Después de C100.** Desde C100 (`docs/DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md`) las franjas ya no quedan fijas: se cambian con el estudio en campo y cada llamada conserva la suya (R100.5, que reemplaza a R67.4 y R67.5). En un entorno con C100 aplicado, lo de esta guía sobre franjas fijas ya no se cumple y no se comprueba: la consulta 8 de B3 solo cuenta estudios con llamadas, `franjas.js` ya no tiene `avisoFijas` (en E2 su línea da `0`) y los pasos 15, 17 y 18 de la prueba muestran el aviso de C100 («Las franjas se pueden cambiar con el estudio en campo…») y las franjas editables. Lo demás de C67 sigue igual.

Los seis van en una sola versión y en esta guía. Para un despliegue nuevo, de cero, `docs/despliegue.md` instala esta versión y no hace falta este documento.

La guía supone aplicado C63 (`docs/DESPLIEGUE - C63 orden de códecs alaw.md`), es decir, la base en la migración `0032`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Dos migraciones:<ul><li>`0033` (C64): en el catálogo de tipos, las columnas `predeterminado` e `internacional` (los cinco tipos nacionales quedan predeterminados) y **un tipo internacional por código de país** (Argentina (+54), Brasil (+55), Estados Unidos y Canadá (+1)…, unos doscientos), ninguno predeterminado y todos fuera del discador automático. La lista sale de libphonenumber de Google y la escribe `scripts/generar_destinos.py`; la migración tarda unos 20 segundos por esa carga. La tabla `estudio_tipo_numero` (qué tipos disca cada estudio) con su historial `estudio_tipo_numero_cambio`. **Cada estudio que ya existe queda con todos los tipos que había**, así que nada deja de discarse. La cadena de discado, la validación de `llamada_originada`, el teléfono a discar, la regla de la carga y la clasificación de un número marcado a mano miran el estudio.</li><li>`0034` (C67): la columna `franja.tipo_dia`, en la clave. **Cada franja existente se copia a los tres tipos de día**, con el mismo nombre y horario: los reportes, el CDR de compatibilidad y el reintento dan lo mismo que antes. `franja_de`, `calcular_proximo_intento` y `cierre_de_operacion` miran el tipo de día. Un disparador congela las franjas de un estudio que ya tiene una llamada; otro expande a los tres tipos una franja que llega sin tipo de día.</li></ul>No toca ningún caso, evento, respuesta, cuota ni reporte |
| Functions | Rutas nuevas:<ul><li>C64: `GET` y `PUT /api/estudios/{id}/tipos-numero` (el `PUT`, solo administrador); `/api/regla-telefono` acepta `?estudio=`.</li><li>C68: `GET /api/estudios/{id}/disposiciones-fin`.</li></ul>La carga de guía, el discado manual y la corrección de un teléfono en supervisión dicen el motivo «tipo no habilitado en este estudio». Parámetros guarda las franjas por tipo de día y, con el estudio ya en campo, no las toca |
| Hosting | Administración: en **Parámetros**, la tarjeta **Tipos de número que disca** y las franjas por tipo de día, con el aviso antes de la primera llamada; en **Telefonía**, las casillas «internacional» y «para estudios nuevos», y los destinos del exterior plegados, con un buscador. El puesto: «Que la retome yo» desmarcada y el botón **Cambiar de estudio**. El editor: el desplegable de disposiciones y «aleatorizar» |

No cambia nada del PBX, de Cloud Run (ni `ari`, ni `pacer`, ni `sala`, ni `descargas`), de las variables de Functions ni de `web/js/config.js`. La cadena de discado la arma la base y `ari` la toma del comando: C64 no toca su imagen.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva | No | 2 minutos |
| B | VM `pbx`: migrar a `0034` | No. Mientras migra (segundos), la base no acepta eventos y los puestos esperan | 10 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | Prueba de C64 a C69 | No | 30 minutos |

**Se puede hacer en horario de sala.** Nada se reinicia. La parte D usa un estudio de prueba, no uno en campo. Después de C, los puestos y las pantallas tienen que recargar para ver lo nuevo; mientras tanto, la versión anterior sigue andando.

Las partes van en orden y **C va enseguida de B.** Las migraciones andan con las Functions viejas, con dos detalles hasta que C termina: la pantalla vieja de **Parámetros** muestra cada franja tres veces (una por tipo de día) y no puede guardar franjas, y el tablero viejo puede repetir el nombre de una franja. **Entre B y C, nadie guarda Parámetros.**

**Una advertencia sobre la `0034`.** Reemplaza funciones que el `pacer` consulta en cada vuelta de su bucle. Ya pasó con la `0027`: las conexiones abiertas conservan planes preparados y, durante unos minutos, el log del `pacer` puede mostrar `cached plan must not change result type`. **Se cura solo** cuando las conexiones se renuevan y no amerita volver atrás: ver «Si algo falla».

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte D:
  - un usuario **administrador**, uno **supervisor** y uno **investigador**;
  - **un encuestador de prueba** (abajo, Ana) asignado a **dos estudios de prueba** activos, con casos pendientes. El primero (abajo, «Prueba A») **no tiene ninguna llamada todavía**; el segundo («Prueba B») puede tener;
  - una guía CSV chica con un número uruguayo y uno argentino, por ejemplo `099 100 200` y `+54 11 4123 4567`.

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
ls web/js/config.js db/migrations/0033_tipos_de_numero_por_estudio.sql db/migrations/0034_franjas_por_tipo_de_dia.sql web/js/tipos-estudio.js web/js/franjas.js web/js/disposiciones-fin.js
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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0034_franjas_por_tipo_de_dia.sql && echo "la versión trae C64 a C69"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c64.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk services
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C64 a C69`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambian el PBX ni los servicios de Cloud Run.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

**Volver atrás:** `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c64.commit)`.

### B2. La foto de antes

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

La `0034` copia las franjas a los tres tipos de día. Tiene que dar exactamente lo mismo, así que antes de migrar se anotan, a un instante fijo (`CORTE`), los conteos de todos los estudios y la franja de cada llamada que ya se hizo, para compararlos después.

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
CORTE=$(sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc "SELECT now()")
echo "$CORTE" | tee ~/corte-c64.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, invoke.conteo_tasas(id, 'parcial', '$CORTE') FROM invoke.estudio ORDER BY id" > ~/conteos-antes-c64.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estudio_id, invoke.franja_de(estudio_id, ocurrido_en), count(*) FROM invoke.evento WHERE tipo = 'llamada_originada' AND ocurrido_en <= '$CORTE' GROUP BY 1, 2 ORDER BY 1, 2" > ~/franjas-llamadas-antes-c64.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.franja" | tee ~/franjas-antes-c64.txt
wc -l ~/conteos-antes-c64.txt ~/franjas-llamadas-antes-c64.txt
```

**Comprobá:** el `echo` muestra una fecha y hora, el tercer comando un número (las franjas que hay hoy), y `wc -l` cuenta una línea por estudio en los conteos.

### B3. Migración

**Dónde:** la VM `pbx`, en la misma sesión.

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0033_tipos_de_numero_por_estudio.sql` y `aplicada 0034_franjas_por_tipo_de_dia.sql`, y termina con `accesos verificados`.

Ahora, lo que dejó la migración. Primero C64:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT clave, predeterminado, internacional FROM invoke.tipo_numero WHERE NOT internacional OR clave !~ '^int_' ORDER BY internacional, clave"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*), count(*) FILTER (WHERE predeterminado OR pacer), string_agg(clave, ',' ORDER BY clave) FILTER (WHERE clave IN ('int_ar', 'int_br', 'int_us', 'int_es')) FROM invoke.tipo_numero WHERE clave ~ '^int_'"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.estudio e, invoke.tipo_numero t WHERE NOT t.internacional AND NOT EXISTS (SELECT 1 FROM invoke.estudio_tipo_numero x WHERE x.estudio_id = e.id AND x.tipo = t.clave)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT (SELECT count(*) FROM invoke.estudio_tipo_numero WHERE tipo ~ '^int_'), (SELECT count(*) FROM invoke.estudio)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT has_table_privilege('invoke_app', 'invoke.estudio_tipo_numero', 'INSERT'), has_table_privilege('invoke_app', 'invoke.estudio_tipo_numero_cambio', 'INSERT')"
```

**Comprobá**, consulta por consulta:

1. Cinco líneas: `celular|t|f`, `corto|t|f`, `fijo|t|f`, `gratuito|t|f` y `tarifado|t|f`. Si el catálogo tenía otros tipos cargados a mano, también aparecen, con `t|f`.
2. `202|0|int_ar,int_br,int_es,int_us`: los destinos del exterior, ninguno predeterminado ni en el discador automático. Si la salida de la migración tuvo un `NOTICE: 0033: … destino(s) no se cargaron`, el primer número es menor: había un tipo cargado a mano que se solapa con esos destinos, y se quedó como estaba. Anotá cuáles nombra.
3. `0`: ningún estudio perdió un tipo nacional (R64.1 para los que ya existían).
4. Dos números: el primero es `0` (ningún estudio disca al exterior: los destinos son nuevos y la migración habilita en cada estudio solo los tipos que había); el segundo, la cantidad de estudios.
5. `t|f`: la aplicación habilita y deshabilita, pero el historial lo escribe solo la base.

Después C67, y la comparación con la foto de B2:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo_dia, count(*) FROM invoke.franja GROUP BY 1 ORDER BY 1"
echo "antes: $(cat ~/franjas-antes-c64.txt) por tipo de día"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT id, invoke.conteo_tasas(id, 'parcial', '$(cat ~/corte-c64.txt)') FROM invoke.estudio ORDER BY id" | diff ~/conteos-antes-c64.txt - && echo "los conteos no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT estudio_id, invoke.franja_de(estudio_id, ocurrido_en), count(*) FROM invoke.evento WHERE tipo = 'llamada_originada' AND ocurrido_en <= '$(cat ~/corte-c64.txt)' GROUP BY 1, 2 ORDER BY 1, 2" | diff ~/franjas-llamadas-antes-c64.txt - && echo "las franjas de las llamadas no cambiaron"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.estudio e WHERE invoke.estudio_primera_llamada(e.id) IS NOT NULL"
```

**Comprobá:**

5. Tres líneas, `domingo`, `sabado` y `semana`, cada una con el número de `antes`: cada franja se copió a los tres tipos de día (R67.6).
6. `los conteos no cambiaron`, sin ninguna línea de `diff` antes.
7. `las franjas de las llamadas no cambiaron`: cada llamada hecha cae en la misma franja que antes, y con eso el CDR de compatibilidad (`intentos_manana`, `intentos_tarde`) y el tablero.
8. Un número: los estudios que ya hicieron alguna llamada. **Sus franjas quedaron fijas** (R67.4): desde ahora, Parámetros no las deja cambiar. (Desde C100 ya no: ver la nota del principio.)

**Si algo falla:**

- Si la migración falla, el mensaje dice por qué. Cada migración se aplica en una transacción: la que falló se deshizo entera y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3.
- Si termina sin `accesos verificados`, el verificador lista los privilegios que sobran o faltan. No sigas.
- Si el 6 o el 7 muestran diferencias, **no sigas**: la `0034` movió un número. Guardá la salida del `diff` y pasásela a desarrollo. No publiques la parte C.

**Volver atrás:** las migraciones no se deshacen. Lo que agregan no cambia nada para la versión que sigue corriendo: ver «Volver atrás», al final.

### B4. El pacer, unos minutos después

**Dónde:** tu máquina, en otra terminal.

```bash
source ~/invoke-despliegue.env
gcloud run services logs read pacer --region=$REGION --limit=50
gcloud run services logs read pacer --region=$REGION --limit=50 | grep -c "cached plan must not change result type"
```

**Comprobá:** en los primeros minutos después de B3, el log puede mostrar `cached plan must not change result type`: es el aviso de planes preparados, y **se cura solo**. Repetí los dos comandos diez minutos después de B3: el segundo da `0` y el log muestra al `pacer` dando vueltas sin errores. Si a los quince minutos sigue apareciendo, ver «Si algo falla».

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
for ruta in estudios/1/tipos-numero estudios/1/disposiciones-fin; do
  curl -s -o /dev/null -w "$ruta %{http_code}\n" https://$PROYECTO.web.app/api/$ruta
done
curl -s -o /dev/null -w "PUT tipos-numero %{http_code}\n" -X PUT -H 'Content-Type: application/json' -d '{}' \
  https://$PROYECTO.web.app/api/estudios/1/tipos-numero
for js in tipos-estudio.js:destinoPorTexto franjas.js:avisoFijas estacion-reglas.js:cambioDeEstudio disposiciones-fin.js:finPrecargado; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. Dos líneas con `401` (falta el token de sesión): las rutas nuevas existen. Si alguna da `404`, Functions quedó en la versión anterior.
3. `PUT tipos-numero 401`.
4. Cuatro números mayores que `0`: Parámetros (tipos y franjas), el puesto y el editor están publicados. Con C100 aplicado, el segundo (`franjas.js:avisoFijas`) da `0`: es lo esperado (ver la nota del principio).

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS), y a administración e investigación que recarguen sus pantallas.

**Si algo falla:**

- Si alguna ruta da `404`, Functions no se desplegó: `bash scripts/desplegar_web.sh functions`.
- Si algún número da `0`, es el Hosting viejo o la caché del navegador: recargá forzando, o `bash scripts/desplegar_web.sh hosting`.

---

## Parte D — Prueba

**Dónde:** el navegador, con los usuarios de «Antes de empezar», y la terminal de la VM para las consultas.

### C64. Qué tipos de número disca el estudio

1. El administrador abre **Prueba A → Parámetros**: la tarjeta **Tipos de número que disca** tiene marcados los cinco nacionales y, en **Destinos del exterior**, dice «Este estudio no disca al exterior» y ofrece **Agregar un país**.
2. En **Muestra → Cargar guía**, elegí la guía con el número argentino y **Revisar**: el número uruguayo entra, y el argentino se rechaza con el motivo «es de tipo «Argentina (+54)», que este estudio no disca: un administrador lo habilita en los parámetros del estudio». No dice «no es un teléfono válido» (R64.3). **No cargues** la guía.
3. Ana entra al puesto en Prueba A y marca a mano `+54 11 4123 4567`: el puesto dice «Este estudio no disca números de tipo «Argentina (+54)»…» y no llama (R64.4). Marca a mano `911`: dice que ese número no se puede discar.
4. El administrador escribe `+54` (o «argentina») en **Agregar un país**, **Agregar** (aparece **Argentina (+54)** marcada, con la marca «internacional») y **Guardar tipos de número**: antes de guardar, un diálogo avisa que las llamadas internacionales se cobran según el destino y que hay que mirar la tarifa de ese destino en la página de precios del proveedor, **sin dar una tarifa**. Confirmá. Debajo de la tarjeta aparece **Cambios** con la hora, su nombre y «habilitó Argentina (+54)» (R64.6).
5. En la terminal de la VM (reemplazá `ID_ESTUDIO` por el número de Prueba A):

```bash
ESTUDIO=ID_ESTUDIO
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, accion, autor FROM invoke.estudio_tipo_numero_cambio WHERE estudio_id = $ESTUDIO ORDER BY id DESC LIMIT 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.cadena_de_discado('541141234567', $ESTUDIO) ->> 'habilitado', invoke.cadena_de_discado('541141234567', $ESTUDIO) ->> 'plantilla'"
```

**Comprobá:** la primera da `int_ar|habilita|` seguido del usuario del administrador; la segunda `true|PJSIP/+{numero}@trunk`. **No hagas una llamada real al exterior** para probar: discar a Argentina depende de que el proveedor lo permita, y eso es una decisión de Equipos (P-C64a), no de este despliegue.

6. Desmarcá **Argentina (+54)** y guardá: el estudio vuelve a como estaba, y el historial suma «deshabilitó».
7. El supervisor abre Parámetros: ve la tarjeta, pero no puede cambiarla (P-C64b, solo administrador).
8. El administrador crea un estudio nuevo de prueba (o mirá uno creado después de C): tiene marcados los cinco nacionales y ningún destino del exterior (R64.1).
9. En **Telefonía**, **Destinos del exterior** está plegado; abrilo y buscá `brasil`: queda una fila, **Brasil (+55)**.

### C65. Agendar

10. Ana, en Prueba B, con un caso: **Agendar**. La casilla **Que la retome yo** aparece **desmarcada** (R65.1).

### C66. Cambiar de estudio

11. Ana, en Prueba B, en **pausa** y sin caso: **Cambiar de estudio** (arriba, junto a **Mis números**). El diálogo lista Prueba A (no Prueba B) y no avisa nada de casos. Elegila: pasa a Prueba A **sin la prueba de audio**, y en unos segundos la barra dice **Audio OK** (R66.2, R66.4).
12. Ana pide un caso en Prueba A y, sin llamar, **Cambiar de estudio**: el diálogo dice, **antes** de elegir, «Tenés el caso … en mano. Al cambiar de estudio se libera y vuelve a la cola» (R66.3). Elegí Prueba B.
13. Con un caso en llamada, o con la llamada terminada y sin clasificar, el botón aparece apagado y dice «clasificalo primero» (R66.5).
14. En la terminal de la VM, los eventos de Ana (reemplazá `UID_DE_ANA`):

```bash
ANA=UID_DE_ANA
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT e.tipo, e.estudio_id, e.datos ->> 'motivo' FROM invoke.evento e JOIN invoke.participante p ON p.id = e.participante_id WHERE p.usuario_uid = '$ANA' AND e.tipo IN ('sesion_finalizada', 'sesion_iniciada', 'caso_liberado') ORDER BY e.id DESC LIMIT 5"
```

**Comprobá:** de abajo hacia arriba, por cada cambio, un `sesion_finalizada|ESTUDIO_DE_ANTES|nueva_sesion` y un `sesion_iniciada|ESTUDIO_NUEVO|`; en el cambio del paso 11, antes de esos dos, el `caso_liberado` del caso que tenía.

### C67. Franjas por tipo de día

15. El administrador abre **Prueba A → Parámetros** (sin llamadas todavía): las franjas aparecen en tres bloques, **Lunes a viernes**, **Sábado** y **Domingo**, con el aviso «Las franjas quedan fijas en cuanto se disque la primera llamada del estudio…» (R67.5).
16. En **Domingo**, quitá las franjas (✕) y guardá: el bloque dice «Sin franjas: ese día no se llama.». Volvé a agregarlas con **Agregar** y guardá, para dejarlo como estaba.
17. Abrí **Prueba B → Parámetros** (con llamadas): las franjas se ven pero no se editan, con «Las franjas quedaron fijas con la primera llamada (fecha y hora)…» (R67.4). Con C100 aplicado, se editan: ver la nota del principio.
18. Si Ana hizo alguna llamada en Prueba A en los pasos anteriores, Prueba A ya quedó fija también: es lo esperado.

### C68 y C69. El editor

19. El investigador abre el editor con el cuestionario de Prueba A, una pantalla → **+ Regla** → **terminar con la disposición**: aparece un desplegable con código y etiqueta, preseleccionado en **3 · Completa** (la primera de la lista, no 20), con **20 · Filtrada (pide motivo)** y un grupo **Revisión** al final. **Disponible**, **En Progreso** y **Agendada** no están (R68.1, R68.3, R68.5).
20. Si algún cuestionario guardado tiene una regla con un código que no está en la lista, al abrirlo se ve con «fuera de lista», y guardar sin tocarlo no lo cambia (R68.4).
21. En las propiedades de un bloque, una pregunta y una pantalla, los textos dicen **Aleatorizar** (opciones, filas, preguntas, pantallas, bloques). En ninguna parte del editor dice «barajar», «rotar» ni «randomizar» (C69).
22. Descartá los cambios del editor (no guardes).

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué. La migración que falló se deshizo entera, y la versión que sigue corriendo anda como antes. No sigas: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: «los conteos no cambiaron» o «las franjas de las llamadas no cambiaron» no aparece | La `0034` movió un número. No despliegues C; pasale el `diff` a desarrollo |
| B4: `cached plan must not change result type` en el `pacer` | **Es esperable los primeros minutos** y se cura solo: las conexiones abiertas tenían preparadas las funciones que la `0034` reemplazó. **No vuelvas atrás.** Si a los quince minutos sigue, forzá conexiones nuevas con una revisión de la misma imagen: `gcloud run services update pacer --region=$REGION --update-env-vars=INVOKE_RENOVADO=c64` |
| Entre B y C, Parámetros muestra cada franja tres veces | Es la pantalla vieja leyendo las franjas por tipo de día. Terminá C y recargá. No guardes Parámetros antes |
| C2: alguna ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| D2: el argentino entra en la revisión | Hosting viejo: la revisión no le pasa el estudio a `/api/regla-telefono`. Recargá forzando |
| D3: el puesto llama al argentino | No puede pasar: la base rechaza el `llamada_originada`. Si pasó, el tipo estaba habilitado en el estudio: mirá la tarjeta del paso 1 |
| D4: «Guardar tipos de número» da «permiso» | Solo un administrador cambia los tipos (P-C64b) |
| D10: después de cambiar de estudio, la barra queda en «Sin audio» | El puesto reconecta el audio con las credenciales nuevas en segundo plano. Si a los diez segundos sigue, recargá el puesto: no hace falta repetir la prueba de audio para seguir |
| D10: «Abriste el puesto en otra pestaña» al cambiar | Hosting viejo en ese puesto: recargá forzando |
| D15: «Las franjas de este estudio ya no se pueden cambiar» | El estudio ya tiene una llamada (D17). Es la regla de C67 |
| D18: el desplegable está vacío | Functions viejo: `/api/estudios/{id}/disposiciones-fin` da `404`. Repetí C1 |

## Volver atrás

Las migraciones no se deshacen. Lo que agregan no cambia nada para la versión anterior:

- La `0033` deja a cada estudio existente con todos los tipos nacionales, que es lo que discaban antes. Los destinos del exterior quedan en el catálogo, sin habilitar en ningún estudio. Si alguien habilitó uno en un estudio y vas a volver a la versión anterior, **deshabilitalo antes** desde **Parámetros**: la versión anterior no muestra la tarjeta, pero la base la sigue haciendo cumplir.
- La `0034` deja cada franja en los tres tipos de día, con el mismo horario: el reintento y los reportes dan lo mismo (B3, 6 y 7). La versión anterior de Parámetros no puede guardar franjas de un estudio (las ve tres veces y la base la frena); las de un estudio en campo ya no se cambian con ninguna versión.

1. **Functions y Hosting.** Hosting: consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Functions, en tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   **Comprobá:** `curl -s -o /dev/null -w "%{http_code}\n" https://$PROYECTO.web.app/api/estudios/1/tipos-numero` da `404`.
2. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c64.commit)`.

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: un estudio no disca un tipo que no tiene habilitado, el 911 no se disca nunca, el reintento respeta los días sin franjas, y las franjas de un estudio con llamadas no se cambian.
