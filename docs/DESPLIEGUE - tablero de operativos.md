# Desplegar el tablero de operativos — INVOKE 2

Dec 8, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con el **tablero propio de operativos** (`specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md`, DI-48 a DI-54), incluida la **exportación a Excel** de cada vista. Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicadas las dos tandas de correcciones (`docs/aplicar-correcciones-primer-despliegue.md` y `docs/aplicar-correcciones-segunda-tanda.md`).

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Migración `0015`: el rollup diario del tablero (`invoke.tablero_dia`), sus funciones y un índice nuevo sobre `invoke.evento`. Migración `0016`: `clasificar_casos` más rápida, con el mismo resultado (también acelera la ficha técnica) |
| Functions | Cuatro rutas nuevas: `/api/estudios/{id}/tablero/operativo`, `…/sala`, `…/muestra` y `/api/tablero/resumen`, cada una también con `?formato=xlsx` |
| Hosting | La página `tablero.html`, el acceso **Tablero** en la barra lateral y el botón **Exportar a Excel** |

**No cambia:** el PBX (`infra/asterisk`), los servicios de Cloud Run (`ari`, `pacer`, `sala`), los secretos ni `web/js/config.js`. No hay que reconstruir imágenes ni reiniciar nada que lleve audio.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: migraciones y armado del rollup | No corta llamadas, pero el índice nuevo frena unos segundos la escritura de eventos. **Fuera del horario de campo** | 10 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | Prueba con cada rol | — | 10 minutos |

El orden importa: la base primero (las rutas nuevas llaman a funciones de la `0015`), después Functions y al final Hosting (la página llama a las rutas nuevas). Functions y Hosting se despliegan juntos con el script; si se hacen por separado, primero Functions.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 y el archivo `~/invoke-despliegue.env`, como en la segunda tanda.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js` que guardó la segunda tanda).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Usuarios con cada rol para la prueba de la parte D: administrador, supervisor, investigador y encuestador.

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
ls web/js/config.js web/tablero.html db/migrations/0015_tablero.sql db/migrations/0016_clasificar_casos_rendimiento.sql
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los cuatro archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`: está fuera del repositorio (C6) y `git checkout` no lo trae.

---

## Parte B — Base (VM `pbx`, fuera del horario de campo)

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0015_tablero.sql && echo "la versión trae el tablero"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-tablero.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
```

**Comprobá:**

- Imprime `la versión trae el tablero`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El último comando **no muestra nada**: entre la versión instalada y la nueva no cambia nada del PBX. Si lista archivos de `infra/asterisk`, la VM está en una versión anterior a la segunda tanda: aplicá primero `docs/aplicar-correcciones-segunda-tanda.md`.

Después:

```bash
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:** el `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

### B2. Migraciones

**Dónde:** la VM `pbx`. Es el paso 7.1 de `docs/despliegue.md`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7:

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0015_tablero.sql` y `aplicada 0016_clasificar_casos_rendimiento.sql`, y termina con `accesos verificados`. Esa última línea quiere decir que la aplicación puede leer el rollup pero no escribirlo.

Las dos son aditivas: las Functions que siguen corriendo no usan nada de la `0015`, y la `0016` da los mismos números que antes, más rápido.

### B3. Armar el rollup y compararlo con el log

**Dónde:** la VM `pbx`, en la misma sesión de B2 (usa `ADMIN_DSN`).

El rollup se arma solo la primera vez que alguien abre el tablero de un estudio. Armarlo ahora evita que esa primera apertura tarde, y permite comprobar que da lo mismo que el log:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, invoke.reconstruir_tablero(e.id) FROM invoke.estudio e WHERE e.estado <> 'borrador' ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT e.codigo, (SELECT count(*) FROM (
     (SELECT * FROM invoke.tablero_dia t WHERE t.estudio_id = e.id
      EXCEPT SELECT * FROM invoke.tablero_calcular(e.id, r.d0, r.d1))
     UNION ALL
     (SELECT * FROM invoke.tablero_calcular(e.id, r.d0, r.d1)
      EXCEPT SELECT * FROM invoke.tablero_dia t WHERE t.estudio_id = e.id)) x) AS diferencias
   FROM invoke.estudio e
   CROSS JOIN LATERAL (SELECT min(dia) AS d0, max(dia) AS d1 FROM invoke.tablero_dia WHERE estudio_id = e.id) r
   WHERE r.d0 IS NOT NULL ORDER BY 1"
gcloud auth revoke --all
```

**Comprobá:** el primero lista cada estudio no borrador (la segunda columna sale vacía: la función no devuelve nada). El segundo muestra `0` en `diferencias` para cada estudio con actividad: el rollup coincide fila por fila con la consulta directa sobre los eventos. Un estudio sin ninguna llamada todavía no aparece en el segundo, y está bien.

Si algún estudio da distinto de `0` y hubo llamadas entre los dos comandos, repetí los dos: el log cambió en el medio. Si sin llamadas sigue distinto de `0`, no sigas y mirá «Si algo falla».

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
curl -s -o /dev/null -w '%{http_code}\n' https://$PROYECTO.web.app/tablero.html
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/tablero/resumen
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `200`: la página existe.
3. `{"error": "falta el token de sesión"}` y `401`: la ruta nueva existe y exige sesión. Si da `404`, Functions quedó en la versión anterior.

---

## Parte D — Prueba con cada rol

En el navegador, en `https://invoke-equipos.web.app`. Si ya tenías la web abierta, recargá forzando (Ctrl+Shift+R, o Cmd+Shift+R en macOS) para no ver la versión anterior.

1. **Administrador.** En la barra lateral aparece **Tablero**. Entrá: hay cuatro pestañas (Operativo, Sala, Muestra y cuotas, Resumen) y cada una carga en pocos segundos.
2. **Los números coinciden.** En **Muestra y cuotas**, tamaño del marco, casos trabajados y completas entregadas son los mismos que la ficha técnica parcial de **Admin → Reportes** del mismo estudio.
3. **Operativo.** En un estudio power o predictivo: abandono real y reportado juntos, descartadas en su propia tarjeta, y el gráfico de N en escalones; al pasar el mouse por una marca se ve el motivo del ajuste.
4. **Exportar a Excel.** En cada pestaña, **Exportar a Excel** baja un `.xlsx` (por ejemplo `tablero-CODIGO-operativo-2026-12-01_2026-12-08.xlsx`). Abrilo: la primera hoja es «Ficha», con el estudio y el período, y los números son los de la pantalla.
5. **Supervisor.** Ve solo **Sala**, con cooperación y completas por hora en la misma tabla, y puede exportarla.
6. **Investigador.** Ve solo **Muestra y cuotas**.
7. **Encuestador.** Escribí a mano `https://invoke-equipos.web.app/tablero.html`: aparece «403 · Sin acceso al tablero» con un botón para volver a su pantalla. No hay acceso **Tablero** en su barra.

Si los siete puntos dan bien, el tablero está desplegado.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: una migración falla | El mensaje dice cuál y por qué. No sigas con C: la base queda sin esa migración y las Functions viejas siguen andando igual |
| B2: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas: es la garantía de que la aplicación no puede escribir el rollup |
| B3: `diferencias` distinto de `0` sin llamadas en curso | Guardá la salida y no despliegues C: el tablero mostraría números distintos de los reportes. Se puede repetir `reconstruir_tablero` y volver a comparar; si sigue distinto, es un error del rollup |
| C2: `/api/tablero/resumen` da `404` | Functions no se desplegó: repetí C1 con `bash scripts/desplegar_web.sh functions` |
| D1: no aparece **Tablero** en la barra | Hosting viejo o caché del navegador: recargá forzando. Si sigue, `bash scripts/desplegar_web.sh hosting` |
| D1: una pestaña dice «error interno; quedó registrado» | Logs de Functions (`firebase functions:log --only invoke --project "$PROYECTO"`). Si dicen `function invoke.tablero_actualizar(bigint) does not exist`, las migraciones no se aplicaron: B2 |
| D1: la primera apertura de un estudio tarda mucho | El rollup no se armó en B3 y se está armando ahora. Las siguientes aperturas son rápidas |
| D4: **Exportar a Excel** muestra un error | El mensaje viene de la API. Un `403` es el rol del usuario; un `error interno` queda registrado en los logs de Functions |

## Volver atrás

Las migraciones no se deshacen. La `0015` solo agrega tablas y funciones que la versión anterior no usa, y la `0016` da los mismos resultados que antes. Quedan donde están.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior. Desaparecen la página y el acceso **Tablero**.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

   `web/js/config.js` no se pierde: está fuera del repositorio.
3. **VM `pbx`.** No hace falta: el PBX no cambió. Si querés dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-tablero.commit)`.
