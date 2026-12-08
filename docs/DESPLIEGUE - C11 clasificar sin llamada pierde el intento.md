# Desplegar C11: clasificar sin llamada pierde el intento — INVOKE 2

Dec 8, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con el pedido `specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md`: **C11** (DI-55, DI-56) y **C12, el catálogo de propiedades de guía** (DI-57 a DI-60). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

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

**No cambia:** el PBX (`infra/asterisk`), los servicios de Cloud Run (`ari`, `pacer`, `sala`), los secretos ni `web/js/config.js`. El flujo normal (llamar, hablar, colgar, clasificar) es el mismo, y la clasificación automática de las llamadas que no conectan tampoco cambia. Las guías ya cargadas no se tocan: sus columnas siguen «solo para la ficha», y el catálogo arranca vacío.

**Los intentos ya perdidos no se recuperan.** No quedó el evento ni la llamada, y nadie sabe qué disposición se eligió. El paso B2 mide cuántos casos afectó; no se escriben eventos retroactivos para «taparlos», porque un intento inventado entraría en las tasas que se le declaran al cliente.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: medir el alcance y migrar | No. La migración tarda menos de un segundo | 10 minutos |
| C | Functions y Hosting | No, pero un encuestador con un caso abierto tiene que recargar el puesto después | 10 minutos |
| D | Prueba en el puesto y en la supervisión | — | 10 minutos |

Conviene hacerlo **fuera del horario de campo**, o con la sala avisada: en C, los puestos abiertos siguen con la página vieja hasta que recargan, y la API nueva ya les rechaza la clasificación sin llamada (con el mensaje que dice cuál es la salida).

El orden importa: la base primero (las rutas nuevas leen la vista de la `0017` y las tablas de la `0018`), después Functions y al final Hosting. Functions y Hosting se despliegan juntos con el script, en ese orden.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Un usuario encuestador y uno supervisor, asignados a un estudio activo en preview, para la parte D. Para C12, un administrador y un estudio de prueba donde cargar una guía chica.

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
ls web/js/config.js web/js/estacion-reglas.js web/js/guia-mapeo.js db/migrations/0017_telefono_no_discable.sql db/migrations/0018_propiedades_guia.sql
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los cinco archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`: está fuera del repositorio y `git checkout` no lo trae.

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
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c11.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
```

**Comprobá:**

- Imprime `la versión trae C11` y `la versión trae C12`.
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

**Dónde:** la VM `pbx`, en la misma sesión de B2 (usa `ADMIN_DSN`). Es el paso 7.1 de `docs/despliegue.md`:

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.espera_no_discable(), (SELECT count(*) FROM invoke.casos_no_discables)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT invoke.regla_telefono(), (SELECT count(*) FROM invoke.propiedad_guia)"
gcloud auth revoke --all
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0017_telefono_no_discable.sql` y `aplicada 0018_propiedades_guia.sql`, y termina con `accesos verificados`: la aplicación puede leer la lista nueva y no puede escribir la proyección ni el historial del catálogo.
- La primera consulta imprime `04:00:00|0`: la espera de 4 horas, y la lista vacía (nadie usó todavía el motivo nuevo).
- La segunda imprime `{"largos": [8], "primeros": ["2", "4", "9"]}|0`: la regla del teléfono que va a mostrar la pantalla de carga, y el catálogo vacío.

Las dos migraciones son aditivas para la versión que sigue corriendo: las Functions viejas nunca mandan el motivo nuevo ni leen el catálogo, así que para ellas nada cambia.

Salí de la VM con `exit`.

---

## Parte C — Functions y Hosting

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

### C1. Desplegar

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
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `200`: el puesto nuevo está publicado.
3. `{"error": "falta el token de sesión"}` y `401`: la ruta nueva existe y exige sesión. Si da `404`, Functions quedó en la versión anterior.
4. `200`: la administración nueva está publicada.
5. `{"error": "falta el token de sesión"}` y `401`: las rutas del catálogo existen.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS).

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

Si los ocho puntos dan bien, el pedido está desplegado hasta C12. El estudio de prueba se puede cerrar; la propiedad queda en el catálogo (desactivala si no se va a usar).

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
| D7: la carga va directo, sin mapeo | Hosting viejo: recargá forzando. La API nueva sin mapeo carga como antes, así que no hay daño, pero las columnas quedan «solo para la ficha» |

## Volver atrás

Las migraciones no se deshacen. La `0017` solo agrega una función, una vista y un control sobre un motivo que la versión anterior no usa; la `0018`, tablas nuevas que la versión anterior no lee. Lo cargado en el catálogo queda guardado y vuelve a verse al reinstalar la versión nueva.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. El puesto vuelve a dejar clasificar sin llamada **en el navegador**, pero la API vieja también lo acepta, así que hay que volver Functions también.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   `web/js/config.js` no se pierde: está fuera del repositorio.
3. **VM `pbx`.** No hace falta: el PBX no cambió. Si querés dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c11.commit)`.

Volver atrás reabre el defecto: los intentos clasificados sin llamada vuelven a perderse. Hacelo solo si la versión nueva impide trabajar. Con la versión anterior, una guía cargada con la nueva se sigue trabajando; su ficha en el puesto muestra solo lo que fue «solo para la ficha».
