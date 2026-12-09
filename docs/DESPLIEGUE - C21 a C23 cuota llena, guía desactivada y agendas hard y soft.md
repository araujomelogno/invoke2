# Desplegar C21 a C23: cuota llena, guía desactivada y agendas hard y soft — INVOKE 2

Dec 9, 2026 · @Equipos

Instrucciones paso a paso para llevar el entorno ya desplegado (`invoke-equipos`) a la versión con el pedido `specs/INVOKE 2 — C21 y C22 cuota llena y guía desactivada en casos reservados y agenda.md`: **C21, la cuota llena también frena reservas y agendas** (DI-114 a DI-116), **C22, desactivar una guía avisa y deja un hecho** (DI-117) y **C23, las agendas hard y soft** (DI-118 a DI-121). Se siguen en orden. Para un despliegue nuevo, de cero, no hace falta este documento: `docs/despliegue.md` ya incluye todo.

El pedido nombra esta guía `DESPLIEGUE - C21 y C22 cuotas y guías en reservas.md`, de antes de sumar C23; se nombró por el título del pedido (DI-122).

Supone aplicado C17 a C20 (`docs/DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`), es decir, la base en la migración `0025`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar, y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Base | Migración `0026`. **C21**: el asignador deja de entregar los casos de una cuota de pool llena también en las reservas y las agendas (hasta ahora solo en el pool); la reserva se conserva y vuelve si la cuota se desocupa. La base rechaza que el supervisor asigne un caso fuera de cuota. **C22**: activar y desactivar una guía dejan los hechos `guia_activada` y `guia_desactivada`, con quién y cuántos casos agendados y reservados tenía; `liberar_reservas_guia` libera las reservas de una guía desactivada con el motivo nuevo `guia_desactivada`. **C23**: toda agenda lleva su clase, `hard` (compromiso de hora) o `soft` (preferencia), y la base rechaza una sin clase; la proyección la guarda (`agenda_clase`, `reserva_clase`) y el asignador ordena primero las hard y después las soft, cada una con lo propio antes que lo general. El margen de ±30 minutos de C18 desaparece. **Lo que ya existe se convierte**: las agendas vivas pasan a soft, las reservas del supervisor a hard y las propias a soft |
| Functions | El puesto tiene que mandar la clase al agendar (sin ella, 400). Al agendar un caso de una cuota llena, la respuesta trae el aviso. La búsqueda de la sala dice «Este caso está fuera de cuota («…»): no se le va a entregar a nadie» y no deja asignar; el listado de agendas trae la clase, la cuota que frena, si la guía está desactivada y la alerta de las hard. Ruta nueva `GET /api/guias/{id}/consecuencias`; `PATCH /api/guias/{id}` acepta `liberar_reservas` al desactivar. El tablero suma el cumplimiento de las agendas hard |
| Hosting | En el puesto, el diálogo de agenda pide **Se comprometió a esa hora** o **Es una preferencia**, sin ninguna marcada, y sugiere el «hasta». En **Agendas y asignación**, la columna y el filtro de clase, el filtro «Entrega», el aviso de las que no se van a entregar y las alertas de las hard. En Administración, el aviso antes de desactivar una guía, con **Liberar también las reservas de esta guía**. En el tablero, **Agendas hard** en **Muestra y cuotas** |

No cambia nada del PBX ni de Cloud Run: `ari`, `pacer`, `sala` y `descargas` siguen con su imagen. El `pacer` disca el pool, que ya filtraba por cuota; el filtro nuevo es de las reservas y agendas, que el pacer nunca disca.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: versión nueva | No | 2 minutos |
| B | VM `pbx`: contar lo que el filtro nuevo va a frenar, guardar el avance de las cuotas, migrar a `0026` y comparar | No. Mientras migra (unos segundos) la base no acepta eventos: los puestos esperan | 10 minutos |
| C | Functions y Hosting | No | 10 minutos |
| D | Prueba | — | 40 minutos |

**No corta llamadas, pero hacelo fuera del horario de sala.** Desde que termina B, la base no acepta una agenda sin clase, y el puesto viejo no la manda: entre B y C, y en cada puesto hasta que recarga, **agendar falla** («una agenda lleva su clase…» o «elegí si la hora es un compromiso…»). El resto del puesto anda. Además la `0026` cambia `asignar_caso`, y de un momento a otro las agendas y reservas de una cuota llena dejan de salir.

El orden importa: la base primero (las Functions nuevas llaman a funciones de la `0026`) y Functions y Hosting enseguida.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, la Firebase CLI, Python 3.12, el archivo `~/invoke-despliegue.env` y `functions/.env.invoke-equipos`, como en las guías anteriores.
- Tu `web/js/config.js` de producción (o la copia `~/invoke-config.js`).
- La versión a instalar: el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para la parte D:
  - un **administrador** y un **supervisor**;
  - **dos encuestadores de prueba** (abajo, Ana y Bruno) asignados a un **estudio de prueba** activo en preview, con al menos tres casos pendientes que tengan un teléfono que atienda alguien de Equipos. Vas a llenar una cuota y desactivar una guía de ese estudio: no uses un estudio real en campo.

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
ls web/js/config.js "db/migrations/0026_cuota_guia_y_agendas_hard_soft.sql"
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
sudo git -C /opt/invoke cat-file -e $VERSION:db/migrations/0026_cuota_guia_y_agendas_hard_soft.sql && echo "la versión trae C21 a C23"
sudo git -C /opt/invoke rev-parse HEAD | sudo tee /root/invoke-antes-c21.commit
sudo git -C /opt/invoke status --short
sudo git -C /opt/invoke diff --stat HEAD $VERSION -- infra services
sudo git -C /opt/invoke checkout $VERSION
sudo git -C /opt/invoke log --oneline -1
```

**Comprobá:**

- Imprime `la versión trae C21 a C23`.
- `status` no muestra nada. Si muestra archivos modificados, alguien tocó la VM a mano: pará y averiguá qué antes de seguir.
- El `diff --stat` **no muestra nada**: no cambia nada del PBX ni de los servicios.
- El `log` muestra el commit de `VERSION`. El PBX sigue corriendo con su imagen: no se reconstruye ni se reinicia.

### B2. Contar antes de migrar

**Dónde:** la VM `pbx`. Iniciá sesión en `gcloud` con tu usuario, como en el paso 7 de `docs/despliegue.md`.

Tres cosas, que B3 vuelve a mirar: cuántas agendas y reservas vivas hay (las que la `0026` tiene que convertir), cuántas de ellas son de una cuota de pool ya llena (las que el filtro nuevo va a frenar desde ese momento) y el avance de cada cuota (las logradas no tienen que cambiar).

```bash
gcloud auth login --no-launch-browser
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FILTER (WHERE ce.agenda_desde IS NOT NULL), count(*) FILTER (WHERE ce.reservado_para IS NOT NULL AND ce.reserva_origen = 'supervisor'), count(*) FILTER (WHERE ce.reservado_para IS NOT NULL AND ce.reserva_origen <> 'supervisor'), count(*) FILTER (WHERE invoke.caso_excluido_por_cuota(ce.caso_id, invoke.cuotas_pool_llenas(ce.estudio_id))), count(*) FILTER (WHERE NOT g.activa) FROM invoke.caso_estado ce JOIN invoke.guia g ON g.id = ce.guia_id WHERE ce.estado <> 'cerrado' AND (ce.estado = 'agendado' OR ce.reservado_para IS NOT NULL)" | tee ~/agendas-antes-c21.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT cuota_id, logradas FROM invoke.cuota_avance ORDER BY cuota_id" > ~/cuotas-antes-c21.txt
wc -l ~/cuotas-antes-c21.txt
```

**Comprobá:** la primera consulta imprime cinco números separados por `|` (pueden ser ceros), en este orden:

1. agendas vivas (con horario);
2. reservas del supervisor;
3. reservas propias («Que la retome yo»);
4. agendas o reservas de una cuota de pool ya llena: **desde la `0026` no se entregan**. Si da más de `0`, avisale a la coordinación del estudio antes de seguir: hasta ahora se seguían llamando aunque la cuota estuviera completa;
5. agendas o reservas de una guía desactivada (ya no se entregaban; desde ahora se ven en la sala).

El `wc -l` dice cuántas cuotas quedaron guardadas en `~/cuotas-antes-c21.txt`.

### B3. Migración

```bash
sudo docker run --rm --network host -v /opt/invoke:/app:ro -w /app \
  -e DATABASE_URL="$ADMIN_DSN" -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim \
  sh -c 'pip install -q -r requirements.txt && python scripts/migrar.py --verificar'
```

**Comprobá:** la salida incluye `aplicada 0026_cuota_guia_y_agendas_hard_soft.sql` y termina con `accesos verificados`.

Ahora, lo que dejó la migración:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tgname FROM pg_trigger WHERE tgname IN ('evento_validar_clase_agenda', 'guia_activa') ORDER BY 1"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FILTER (WHERE ce.agenda_clase = 'soft'), count(*) FILTER (WHERE ce.reservado_para IS NOT NULL AND ce.reserva_origen = 'supervisor' AND ce.reserva_clase = 'hard'), count(*) FILTER (WHERE ce.reservado_para IS NOT NULL AND ce.reserva_origen <> 'supervisor' AND ce.reserva_clase = 'soft'), count(*) FILTER (WHERE invoke.cuota_que_excluye(ce.caso_id, invoke.cuotas_pool_llenas_detalle(ce.estudio_id)) IS NOT NULL), count(*) FILTER (WHERE NOT g.activa) FROM invoke.caso_estado ce JOIN invoke.guia g ON g.id = ce.guia_id WHERE ce.estado <> 'cerrado' AND (ce.estado = 'agendado' OR ce.reservado_para IS NOT NULL)"
cat ~/agendas-antes-c21.txt
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.caso_estado WHERE (agenda_desde IS NOT NULL AND agenda_clase IS NULL) OR (reservado_para IS NOT NULL AND reserva_clase IS NULL)"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT cuota_id, logradas FROM invoke.cuota_avance ORDER BY cuota_id" | diff ~/cuotas-antes-c21.txt - && echo "las logradas no cambiaron"
```

**Comprobá**, consulta por consulta:

1. Los dos disparadores: `evento_validar_clase_agenda` y `guia_activa`.
2. Cinco números **iguales a los de B2**, que el `cat` vuelve a mostrar: todas las agendas vivas son soft, todas las reservas del supervisor son hard, todas las propias son soft, y la cuenta de las frenadas por cuota y por guía es la misma con la función nueva. Si el día cambió entre B2 y B3 (una reserva venció, alguien agendó), puede variar en uno o dos; más que eso, ver «Si algo falla».
3. `0`: ninguna agenda ni reserva viva quedó sin clase.
4. `las logradas no cambiaron`, sin ninguna línea de `diff` antes.

**Dejá la sesión de la VM abierta**, con `ADMIN_DSN`: la parte D la vuelve a usar. La parte C va en otra terminal, en tu máquina, **enseguida**: hasta que esté, los puestos no pueden agendar.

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
curl -s -o /dev/null -w "guias/consecuencias %{http_code}\n" https://$PROYECTO.web.app/api/guias/1/consecuencias
for js in estacion-reglas.js:hastaSugerido agendas-reglas.js:textoNoSeEntregan admin.js:consecuencias tablero.js:cumplimiento_hard; do
  curl -s https://$PROYECTO.web.app/js/${js%%:*} | grep -c ${js#*:}
done
```

Lo que tiene que dar, en orden:

1. `{"ok": true}`.
2. `guias/consecuencias 401` (falta el token de sesión): la ruta nueva existe. Si da `404`, Functions quedó en la versión anterior.
3. Cuatro números mayores que `0`: el puesto, la consola, la administración y el tablero nuevos están publicados.

**Avisale a la sala** que recarguen el puesto (Ctrl+Shift+R, o Cmd+Shift+R en macOS) **antes de agendar**: un puesto sin recargar no tiene dónde elegir la clase, y al agendar dice «elegí si la hora es un compromiso…». Los supervisores y la administración recargan la consola para ver la clase, los filtros nuevos y el aviso de la guía.

---

## Parte D — Prueba

**Dónde:** el navegador, con el estudio de prueba. Las consultas, en la sesión de la VM de B (con `ADMIN_DSN`); cambiá `CASO` por el número de caso que corresponda.

### C23. Agendas hard y soft

1. Ana atiende un caso, contesta 4 y elige **5 Agendada**. **Comprobá:** ninguna de las dos opciones viene marcada y **Clasificar** está apagado, con «Elegí una para poder clasificar».
2. Elige **Se comprometió a esa hora**. **Comprobá:** el «hasta» pasa a media hora después del «desde». Cambiá a **Es una preferencia**: pasa a tres horas. Dejá **Se comprometió a esa hora**, con la ventana empezando ya, sin «Que la retome yo», y clasificá.

   ```bash
   sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
     "SELECT agenda_clase, reserva_clase FROM invoke.caso_estado WHERE caso_id = CASO" -c \
     "SELECT datos ->> 'clase' FROM invoke.evento WHERE caso_id = CASO AND tipo = 'disposicion_encuesta' ORDER BY id DESC LIMIT 1"
   ```

   **Comprobá:** `hard|` y `hard`.
3. Bruno agenda otro caso como **Es una preferencia**, con «Que la retome yo» y la ventana empezando ya. **Comprobá** en **Agendas y asignación**: la del paso 2 aparece primero, con la clase «hard», y la de Bruno después, «soft». El filtro **Clase** deja una u otra.
4. Bruno pide caso. **Comprobá:** le llega el compromiso de Ana (una hard general va antes que su propia preferencia). Clasificalo como 6 No contesta; el siguiente que pide es su preferencia.

### C21. Cuota llena

5. En **Agendas y asignación**, asignale a Ana un caso pendiente. En **Muestra y cuotas**, creá una cuota «Prueba C21», objetivo `0`, con una condición que cumpla ese caso (su área, su estrato o una propiedad de guía), que se controle **antes de discar**.
6. **Comprobá** en **Agendas y asignación** (recargá): la fila lleva «no se entrega: fuera de cuota («Prueba C21»)», arriba aparece «Una agenda o reserva no se va a entregar: 1 fuera de cuota.» y **Ver solo esas** la filtra. Buscá el caso: dice «Este caso está fuera de cuota («Prueba C21»): no se le va a entregar a nadie» y **Asignar…** no está.
7. Ana pide caso. **Comprobá:** no le llega el asignado (le llega otro, o ninguno).
8. Subile el objetivo de «Prueba C21» a `1000`. **Comprobá:** la marca desaparece del listado y, al pedir, a Ana le llega el caso asignado. Después borrá la cuota.

### C22. Guía desactivada

9. Asignale a Ana otro caso de la guía del estudio de prueba. En Administración, en la fila de esa guía, tocá **Desactivar**. **Comprobá:** el aviso dice «Esta guía tiene N casos agendados, uno de ellos reservado para un encuestador. Mientras esté desactivada no se van a entregar.» (con las cuentas de la guía) y ofrece **Liberar también las reservas de esta guía**. Sin tildarla, confirmá.
10. **Comprobá** en **Agendas y asignación**: la reserva sigue siendo de Ana, con «no se entrega: guía desactivada («…»)».
11. Volvé a **Activar** la guía. **Comprobá:** la marca desaparece.

    ```bash
    sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
      "SELECT e.tipo, u.nombre, e.datos ->> 'agendados', e.datos ->> 'reservados' FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor WHERE e.tipo IN ('guia_activada', 'guia_desactivada') ORDER BY e.id DESC LIMIT 2"
    ```

    **Comprobá:** dos filas, `guia_activada` y `guia_desactivada`, con tu nombre y las cuentas del aviso.

### Tablero

12. En el **Tablero**, **Muestra y cuotas** del estudio de prueba. **Comprobá:** aparece la tarjeta **Agendas hard (compromiso de hora)**. Las cuentas se llenan a medida que terminan las ventanas: hoy pueden estar en cero.

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| B3: la migración falla | El mensaje dice por qué. Se aplica en una transacción: se deshizo entera y la versión que sigue corriendo anda como antes. No sigas con C: corregí la causa y repetí B3 |
| B3: termina sin `accesos verificados` | El verificador lista los privilegios que sobran o faltan. No sigas |
| B3: la consulta 2 da números distintos de B2, por más de uno o dos | Las agendas que no quedaron soft, o las reservas que no quedaron con su clase, salen en la consulta 3. Listalas con `SELECT caso_id, estado, agenda_desde, agenda_clase, reserva_origen, reserva_clase FROM invoke.caso_estado WHERE (agenda_desde IS NOT NULL AND agenda_clase IS NULL) OR (reservado_para IS NOT NULL AND reserva_clase IS NULL)` y pasale el resultado a desarrollo antes de seguir |
| B3: el `diff` de las cuotas muestra líneas | No debería pasar: la `0026` no toca las cuotas ni las completas. Si alguien completó una encuesta entre B2 y B3, sube una logradas en uno; otra diferencia, pasásela a desarrollo |
| Entre B y C, o en un puesto sin recargar: «una agenda lleva su clase» o «elegí si la hora es un compromiso…» | Es lo esperado mientras el puesto es el viejo. Terminá C y recargá el puesto |
| C2: la ruta da `404` | Functions no se desplegó: `bash scripts/desplegar_web.sh functions` |
| C2 o D1: no aparecen las dos opciones al agendar, o algún número da `0` | Hosting viejo o caché: recargá forzando |
| D2: `agenda_clase` vacío | Esa agenda no se guardó con la versión nueva: Functions viejas (C2). Repetí C1 |
| D4: a Bruno le llega su preferencia antes que el compromiso de Ana | La ventana del compromiso de Ana todavía no empezó: una agenda no se entrega antes de su hora. Repetilo con una ventana que empiece ya |
| D6: la fila no lleva la marca | La cuota no se controla antes de discar (mira una respuesta): en **Muestra y cuotas** tiene que decir «antes de discar». O el caso no cumple la condición |
| D7: a Ana le llega el caso de la cuota llena | Lo tenía abierto antes de crear la cuota: un caso que alguien ya tiene no se le saca. Si no, la migración no está: repetí B3 |
| D9: no aparece el aviso al desactivar | Hosting viejo: recargá forzando. Si la guía no tiene casos agendados, no hay aviso: es lo esperado |
| D11: la consulta no muestra tu nombre | Functions viejas: el hecho se registró igual, con autor `sistema`. Repetí C1 |

## Volver atrás

La migración no se deshace: los hechos nuevos quedan en el log y la versión anterior del asignador ya no existe en la base. Si hiciera falta el orden viejo de agendas, se pide una migración nueva.

**Functions y Hosting no se pueden volver solos a la versión anterior** sin perder la posibilidad de agendar: el puesto viejo no manda la clase, y la base la exige. Si de todos modos hay que volver (por ejemplo, la consola nueva no anda), primero, en la VM, se apaga ese control de la base; mientras esté apagado, toda agenda sin clase se guarda como soft:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c \
  "ALTER TABLE invoke.evento DISABLE TRIGGER evento_validar_clase_agenda"
```

**Comprobá:** imprime `ALTER TABLE`. Después:

1. **Hosting.** Consola de Firebase → Hosting → historial de versiones → restaurar la anterior.
2. **Functions.** En tu máquina, con el commit anterior:

   ```bash
   git checkout COMMIT_ANTERIOR
   source ~/invoke-despliegue.env
   bash scripts/desplegar_web.sh functions
   git checkout VERSION
   ```

3. **VM `pbx`.** Para dejar el repositorio de la VM como estaba, `sudo git -C /opt/invoke checkout $(sudo cat /root/invoke-antes-c21.commit)`. El PBX no cambió.

Cuando se vuelva a desplegar la versión nueva, se prende de nuevo el control (si no, la versión nueva anda, pero una agenda sin clase se guardaría como soft en vez de rechazarse):

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 -c \
  "ALTER TABLE invoke.evento ENABLE TRIGGER evento_validar_clase_agenda"
```

Lo que **sigue valiendo** con la versión anterior, porque lo hace la base: la cuota llena frena también reservas y agendas; la base no deja asignar un caso fuera de cuota; activar y desactivar una guía quedan como hechos (con autor `sistema`); el orden hard antes que soft (las agendas nuevas sin clase son soft). Lo que se pierde: elegir la clase al agendar, las marcas, filtros y alertas de la sala, el aviso al desactivar una guía y liberar sus reservas, el aviso al agendar en una cuota llena y la tarjeta del tablero.
