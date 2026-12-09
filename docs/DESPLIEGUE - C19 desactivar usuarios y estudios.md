# Desplegar C19: desactivar usuarios y estudios — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con la parte **C19** del pedido `specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md` (DI-91 a DI-95). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado C17 (`docs/DESPLIEGUE - C17 tipos de número discables.md`), es decir, la base en la migración `0021`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

Desactivar un usuario y pausar o cerrar un estudio ya existían. Esta versión les agrega las consecuencias.

| Dónde | Qué |
| --- | --- |
| Base | Migración `0022`. La agenda personal de un encuestador (su «reserva») se libera con un hecho nuevo, `reserva_liberada`, con motivo. Desactivar un usuario deja el hecho `usuario_desactivado` (reactivarlo, `usuario_reactivado`) con quién lo hizo, y libera todas sus agendas personales. Sacar a un encuestador de un estudio libera las suyas en ese estudio. A un usuario desactivado no se lo puede asignar a un estudio. Cerrar un estudio libera sus agendas personales; pausarlo no. El discador automático toma el estudio con un bloqueo al reservar casos, así que después de una pausa no sale ninguna llamada nueva |
| Functions | Desactivar a un usuario le cierra la sesión con el mecanismo de C16: corta la llamada, devuelve el caso a la cola y le avisa al puesto. Pausar o cerrar un estudio saca de él a los encuestadores que no están en llamada; los que están en llamada la terminan, la clasifican y recién ahí salen. Ruta nueva `GET /api/usuarios/{uid}/consecuencias` para la advertencia |
| Hosting | Usuarios: por defecto solo los activos. Estudios: por defecto los no cerrados. En «Encuestadores asignados», un desactivado aparece atenuado con la marca «inactivo» y no se puede tildar. Antes de desactivar, la advertencia dice qué se va a cerrar. Antes de pausar o cerrar, una confirmación. En el puesto: «El estudio se pausó», «El estudio se cerró» y «Tu usuario fue desactivado» |

**No cambia:** el PBX, `ari`, `sala`, `pacer` (lo nuevo del discador está en la base), los secretos ni `web/js/config.js`. Los reportes, el tablero y las grabaciones siguen mostrando a los usuarios desactivados: la historia no cambia.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: migrar | No. La migración tarda menos de un segundo | 5 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | Prueba en administración y en el puesto | — | 15 minutos |

Se puede hacer en horario de campo. La `0022` es compatible con la versión que sigue corriendo: entre B y C, desactivar un usuario o cerrar un estudio ya libera las agendas personales (lo hace la base), pero todavía no le cierra la sesión al puesto.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12 y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte D: un administrador, un **encuestador de prueba** (lo vas a desactivar y reactivar) asignado a un **estudio de prueba** activo en preview o manual (lo vas a pausar). No uses un estudio real en campo.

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
ls web/js/config.js db/migrations/0022_desactivar_usuarios_y_estudios.sql
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista los dos archivos sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0022_desactivar_usuarios_y_estudios.sql && echo "la versión trae C19"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c19.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C19`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`.

### B2. Migración

**Dónde:** la VM `pbx`, con tu usuario de `gcloud` (paso 7 de `docs/despliegue.md`):

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname IN ('usuario_activo', 'estudio_usuario_alta', 'estudio_usuario_baja', 'estudio_cerrado', 'evento_aplicar_reserva') ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.caso_estado ce JOIN invoke.participante p ON p.id = ce.agenda_participante JOIN invoke.usuario u ON u.uid = p.usuario_uid WHERE NOT u.activo AND ce.estado <> 'cerrado'"
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0022_desactivar_usuarios_y_estudios.sql` y termina con `accesos verificados`.
- La segunda consulta lista los cinco disparadores: `estudio_cerrado`, `estudio_usuario_alta`, `estudio_usuario_baja`, `evento_aplicar_reserva` y `usuario_activo`.
- La tercera cuenta las agendas personales que quedaron a nombre de usuarios **ya desactivados** antes de esta versión. Si da más de `0`, liberalas en B3.

### B3. Agendas de usuarios ya desactivados (solo si B2 dio más de `0`)

La migración no toca lo que pasó antes: un usuario desactivado antes de esta versión puede tener agendas personales que nadie más atiende hasta que vence la ventana. Esto las libera con el mismo hecho que deja la desactivación, con autor `despliegue-c19`:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c \
  "SELECT u.nombre, invoke.liberar_reservas(p.id, NULL, 'encuestador_desactivado', 'despliegue-c19') AS liberadas FROM invoke.usuario u JOIN invoke.participante p ON p.usuario_uid = u.uid WHERE NOT u.activo"
```

**Comprobá:** lista cada usuario desactivado con cuántas agendas se liberaron, y la tercera consulta de B2, repetida, da `0`.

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
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/usuarios/nadie/consecuencias
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `{"error": "falta el token de sesión"}` y `401`: la ruta existe. Si da `404`, Functions quedó en la versión anterior.

**Avisale a la sala** que recarguen el puesto cuando terminen la llamada en curso (Ctrl+Shift+R, o Cmd+Shift+R en macOS): hasta recargar, el puesto no muestra «El estudio se pausó» ni «Tu usuario fue desactivado» (igual sale del estudio).

---

## Parte D — Prueba

En el navegador, en `https://invoke-equipos.web.app`, con el encuestador y el estudio **de prueba** de «Antes de empezar».

1. **Listas por defecto.** Como administrador, en **Usuarios** el filtro de estado dice «activos»; en **Estudios**, «no cerrados». Elegir «Estado: todos» muestra el resto.
2. **Pausar saca del estudio.** En otra ventana, entrá como el encuestador de prueba al estudio de prueba. Como administrador, abrí el estudio y tocá **Pausar**: la confirmación explica qué pasa; confirmá. En el puesto aparece «El estudio se pausó» y vuelve a la elección de estudio con «Tu sesión se cerró a las HH:MM porque el estudio se pausó.»; el estudio ya no está en la lista. Tocá **Activar** para seguir.
3. **La advertencia y la desactivación.** El encuestador vuelve a entrar al estudio. Como administrador, en **Usuarios**, **Editar** al encuestador, destildá **Activo** y **Guardar**: la advertencia dice «… está trabajando en el estudio …: se le cierra la sesión …». Confirmá con **Desactivar**. En el puesto aparece «Tu usuario fue desactivado. Si es un error, avisale a la coordinación.». En la VM `pbx`, con el `ADMIN_DSN` de la parte B:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.ocurrido_en, u.nombre AS quien, e.datos ->> 'nombre' AS desactivado FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo = 'usuario_desactivado' ORDER BY e.id DESC LIMIT 1"
   ```

   **Comprobá:** una fila con la hora, tu nombre de administrador y el del encuestador.
4. **No se puede elegir.** En el estudio de prueba, «Encuestadores asignados»: el encuestador aparece atenuado, con «inactivo», y su casilla no se puede tocar. Sigue asignado.
5. **Reactivar.** **Usuarios** → «Estado: todos» → **Editar** → tildá **Activo** → **Guardar**. El encuestador vuelve a entrar y ve el estudio de prueba.

Si los cinco puntos dan bien, C19 está desplegado.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: la migración falla | El mensaje dice por qué. No sigas con C: la versión vieja sigue andando igual |
| B2: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| C2: `/api/usuarios/nadie/consecuencias` da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| D1: las listas muestran todo, sin el filtro por defecto | Hosting viejo o caché: recargá forzando |
| D2: el puesto no se entera de la pausa | El puesto no recargó (C2), o perdió la conexión con la sala. La sesión se cerró igual: al recargar, el puesto muestra el motivo |
| D2: el puesto vuelve a la elección de estudio pero la pausa no tuvo confirmación | Hosting viejo: recargá forzando. La pausa se hizo igual |
| D3: la advertencia no aparece | Hosting viejo: recargá forzando |
| Guardar la asignación de un estudio dice «un usuario desactivado no se puede asignar a un estudio» | Es lo esperado: alguien tildó a un usuario desactivado desde una pantalla vieja. Recargá y guardá de nuevo |

## Volver atrás

La migración no se deshace: la versión anterior no lee los hechos nuevos, y los disparadores solo agregan consecuencias que la versión anterior no tenía (liberar agendas, no asignar desactivados).

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

3. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c19.commit)`.
