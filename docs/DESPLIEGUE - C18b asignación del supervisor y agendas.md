# Desplegar C18b: asignación del supervisor y agendas — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con la segunda parte de **C18** del pedido `specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`: el supervisor asigna casos y administra las agendas desde la sala, y el encuestador ve las suyas (R18.4 a R18.8, DI-101 a DI-106). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

Supone aplicado C18a (`docs/DESPLIEGUE - C18a reservas de casos.md`), es decir, la base en la migración `0023`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Migración `0024`. `reservar_caso` reserva un caso para un encuestador con origen `supervisor` y una nota corta (hasta 200 caracteres); si estaba reservado para otro, deja antes su liberación (reasignar son dos hechos). `liberar_reserva` libera una vez aunque dos supervisores lo pidan a la vez. La base no deja asignar un caso cerrado, sin un teléfono que se pueda llamar (lista de no volver a llamar, número prohibido) o abierto por otro encuestador. En el asignador, un caso asignado por el supervisor no espera el reintento, pero sí la ventana de su agenda, si tiene |
| Functions | Rutas nuevas de la sala: buscar un caso (por teléfono escrito como sea, número o identificador), encuestadores del estudio, listado de agendas, asignar y liberar. Y en el puesto: «tus agendas de hoy». La ficha del caso trae la nota del supervisor |
| Hosting | En la consola de supervisión, la vista nueva **Agendas y asignación**: buscar y asignar, el listado de agendas con filtros, reasignar y liberar por fila o en bloque, y las huérfanas resaltadas. En el puesto, el contador «Tus agendas de hoy: N · próxima HH:MM» y la nota en la ficha |

**No cambia:** Cloud Run (`ari`, `sala`, `pacer`), el PBX, los secretos ni `web/js/config.js`.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: migrar | No. Mientras migra (unos segundos) los puestos que piden caso esperan | 5 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | Prueba con dos encuestadores de prueba | — | 15 minutos |

Se puede hacer con la sala trabajando, pero mejor fuera del horario de campo: la migración cambia `asignar_caso`.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte D: un usuario **supervisor** y **dos encuestadores de prueba** (abajo, Ana y Bruno) asignados a un **estudio de prueba** activo en preview, con al menos dos casos pendientes que tengan un teléfono que atienda alguien de Equipos. No uses un estudio real en campo.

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
ls db/migrations/0024_asignacion_del_supervisor.sql
```

**Comprobá:** `git status` no muestra cambios, y el `ls` lista el archivo sin error. Si falta `web/js/config.js`, reponelo con `cp ~/invoke-config.js web/js/config.js`.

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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0024_asignacion_del_supervisor.sql && echo "la versión trae C18b"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c18b.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra/asterisk
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C18b`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX.
- El `log` muestra el commit de `VERSION`.

### B2. Migración

**Dónde:** la VM `pbx`, con tu usuario de `gcloud` (paso 7 de `docs/despliegue.md`).

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'invoke' AND p.proname IN ('reservar_caso', 'liberar_reserva') AND p.prosecdef ORDER BY 1"
```

**Comprobá:**

- La salida de `migrar.py` incluye `aplicada 0024_asignacion_del_supervisor.sql` y termina con `accesos verificados`.
- La consulta lista `liberar_reserva` y `reservar_caso`.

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
curl -s -w '\n%{http_code}\n' https://$PROYECTO.web.app/api/estacion/agendas-hoy
curl -s https://$PROYECTO.web.app/js/agendas-reglas.js | grep -c textoAgendasHoy
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `{"error": "falta el token de sesión"}` y `401`: la ruta existe. Si da `404`, Functions quedó en la versión anterior.
3. Un número mayor que `0`: la consola y el puesto nuevos están publicados.

**Avisale a la sala** que recarguen el puesto cuando terminen la llamada en curso (Ctrl+Shift+R, o Cmd+Shift+R en macOS): hasta recargar no ven el contador ni la nota. Los casos asignados les llegan igual. Los supervisores recargan la consola para ver **Agendas y asignación**.

---

## Parte D — Prueba

En el navegador, en `https://invoke-equipos.web.app`, con el supervisor en una ventana, Ana en otra y Bruno en una tercera (privada), y el estudio **de prueba** de «Antes de empezar».

1. **Buscar.** Como supervisor, en **Supervisión → Agendas y asignación**, elegí el estudio de prueba y buscá el teléfono de uno de los casos escrito con otro formato (por ejemplo, `+598 99 123 456` para `099123456`). **Comprobá:** aparece el caso con su estado, intentos y última disposición, y el botón **Asignar…**.
2. **Asignar.** Tocá **Asignar…**, elegí a Ana, escribí una nota («prueba de C18b») y confirmá. **Comprobá:** el aviso «Asignado a Ana…: es lo próximo que le llega», y el caso aparece en el listado de abajo con Ana, «asignada por la supervisión» y la nota.
3. **Le llega a Ana, no a Bruno.** Bruno entra al estudio y pide caso: no le llega ese. Ana entra: arriba dice «Tus agendas de hoy: 1»; al pedir caso le llega el asignado, con la nota en un recuadro azul en la ficha.
4. **Los hechos.** En la VM `pbx`, con el `ADMIN_DSN` de la parte B:

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT e.tipo, p.nombre, e.datos ->> 'origen', e.datos ->> 'nota', u.nombre FROM invoke.evento e JOIN invoke.participante p ON p.id = e.participante_id LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo IN ('caso_reservado', 'reserva_liberada') ORDER BY e.id DESC LIMIT 2"
   ```

   **Comprobá:** la primera fila es `caso_reservado`, Ana, `supervisor`, `prueba de C18b` y tu nombre de supervisor.
5. **Reasignar y liberar.** Ana clasifica el intento como **No contesta** (la reserva sigue). Como supervisor, en el listado, **Reasignar** ese caso a Bruno y confirmá. La consulta del punto 4 muestra ahora `caso_reservado` de Bruno y, debajo, `reserva_liberada` de Ana. Después **Liberar** el caso y confirmá: desaparece del listado si no tenía agenda, o queda como «cualquiera (general)».
6. **Lo que no se puede.** Buscá un caso cerrado del estudio: aparece, pero sin **Asignar…**, con «El caso está cerrado: no se puede asignar.».

Si los puntos dan bien, C18b está desplegado. Al terminar, en la VM: `gcloud auth revoke --all`.

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B2: la migración falla | El mensaje dice por qué; la migración entera se deshizo y la versión vieja sigue andando igual. No sigas con C |
| B2: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| C2: `/api/estacion/agendas-hoy` da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| D1: no aparece **Agendas y asignación** | Hosting viejo o caché: recargá forzando |
| D1: la búsqueda no encuentra el teléfono | El caso es de otro estudio (la búsqueda es del estudio elegido), o el número es otro. Probá con el número de caso |
| D2: «permission denied for function reservar_caso» | La migración no terminó: repetí B2 |
| D2: el encuestador no aparece para elegir | No está asignado al estudio o está desactivado (C19). Se asigna en **Administración → Estudios** |
| D3: el contador no aparece | El puesto no recargó (C2). El caso le llega igual |
| D3: a Ana no le llega el caso asignado | Ana tenía otro caso abierto (le llega al terminarlo), o el caso tiene una agenda cuya ventana todavía no empezó: no se lo llama antes de la hora que dijo el respondente |
| Un supervisor ve «Lo tiene abierto …: se puede asignar cuando lo suelte.» | Es lo esperado: no se le saca un caso a quien lo está trabajando |

## Volver atrás

La migración no se deshace: los hechos nuevos quedan en el log, y la versión anterior de la consola simplemente no muestra la vista. Las reservas que el supervisor haya hecho siguen valiendo hasta su cierre, como las de C18a.

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

3. **VM `pbx`.** No hace falta: el PBX no cambió. Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c18b.commit)`.
