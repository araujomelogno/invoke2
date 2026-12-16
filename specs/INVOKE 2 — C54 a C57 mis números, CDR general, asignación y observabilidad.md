# INVOKE 2 — C54 a C57: mis números, CDR general, asignación y observabilidad

Dec 16, 2026 · @Equipos

Encargo para Claude Code. Cuatro pedidos de Equipos, numerados a continuación de C53, evaluados en una sesión de brainstorming antes de especificarlos. Verificado en `816e145` (`main`): la última migración es la `0028`. Tres son chicos y salen solos (C54 a C56). El cuarto, la observabilidad (C57), es el más grande y tiene su alcance como pregunta abierta: lo que sigue es la recomendación, no una decisión de Equipos.

## El pedido

- **C54. El encuestador no ve sus números.** La productividad por encuestador existe, pero solo la ven supervisión y administración (vista Sala del tablero y «Productividad» del estudio). El encuestador no sabe cuántas completas hizo ni cómo le fueron sus llamadas sin preguntarle a alguien.
- **C55. No hay un detalle de llamadas de todo el sistema.** La descarga de C32 es siempre de un estudio, y las llamadas administrativas, que no tienen estudio, no salen en ninguna descarga.
- **C56. Asignar encuestadores a un estudio es tildar uno por uno.** Con 40 encuestadores es lento, y quitar a alguien no avisa de lo que provoca.
- **C56 bis.** Al revisarlo apareció un hueco: quitar a un encuestador que está trabajando no lo saca del estudio. Se corrige en el mismo punto (R56.4).
- **C57. No hay dónde ver si el sistema está sano.** Si se cae el PBX, se llena la base o el audio del tronco viene mal, nadie se entera hasta que lo dice la sala.

### Objetivos

1. Que el encuestador **conozca su propio rendimiento** con las mismas cuentas que usa supervisión, sin pedírselo a nadie.
2. Que administración pueda **mirar todas las llamadas del sistema en un solo archivo**, incluidas las administrativas.
3. Que asignar o quitar a toda la sala de un estudio sea **un clic, y quitar nunca sea sin aviso**.
4. Que una caída se sepa **en minutos y por correo**, sin que nadie esté mirando una pantalla, y que ante «se escucha mal» se pueda decir **de qué tramo es el problema**: del puesto o del tronco.

### No-objetivos

- **Rankings, metas o comparación con la sala en el puesto.** Decisión de Equipos: el encuestador ve solo lo suyo.
- **El CDR general para supervisión o investigación.** Decisión de Equipos: solo administración. Un investigador sigue bajando los estudios que puede ver, como en C32.
- **Reemplazar Cloud Monitoring.** CPU, memoria e instancias se ven en un panel de Google Cloud enlazado, no se copian a la aplicación (si P-C57 no dice otra cosa).
- **Alertas por SMS, WhatsApp o guardias.** Correo alcanza para la primera versión.
- **Visor de logs, trazas o historia larga de la infraestructura.** Para eso está la consola de Google Cloud.

### Historias de usuario

**Encuestador**

- Como encuestador, quiero ver cuántas completas hice esta semana, en total y por estudio, para saber cómo vengo sin preguntarle al supervisor.
- Como encuestador, quiero ver mis completas por hora, para entender mi rendimiento y no solo el volumen.
- Como encuestador, quiero ver cómo terminaron mis llamadas (no contesta, rechazo, agendada), para darme cuenta si algo me pasa más que de costumbre.

**Administración**

- Como administradora, quiero bajar todas las llamadas de un mes, de todos los estudios y también las administrativas, para mirar cómo se usa la telefonía.
- Como administradora, quiero asignar a toda la sala a un estudio nuevo con un clic.
- Como administradora, quiero que al quitar encuestadores de un estudio el sistema me diga cuántos están trabajando en él ahora y cuántas reservas se liberan, antes de confirmar.
- Como administradora, quiero recibir un correo si se cae un servicio, para enterarme antes que la sala.
- Como administradora, quiero ver en una pantalla si los servicios están vivos, cuánto ocupa la base y cómo viene la telefonía y la calidad del audio.
- Como administradora, ante «se escucha mal», quiero saber si el problema es la red del puesto o el tronco del proveedor.

## C54 — Mis números, en el puesto

### Qué pasa hoy

- `invoke.productividad(estudio, desde, hasta)` (migraciones `0007` y `0011`) calcula por encuestador horas de sesión, horas en llamada y completas. `formulas.productividad` saca de ahí las completas por hora y la ocupación. Lo usan la vista Sala del tablero y «Productividad · últimos 30 días» de administración, ambas solo para gestión.
- `invoke.detalle_llamadas(estudio, filtro)` (C32, `0027`) tiene una fila por llamada con la disposición de teléfono (`disp_tel`, con `disp_tel_automatica` si la puso el sistema) y la de encuesta (`disp_enc`).
- El puesto no tiene ninguna pantalla con datos del propio encuestador.

### Decisión

Decisiones de Equipos en el brainstorming:

- Se muestran **completas, horas de sesión y completas por hora juntas**, como pide el documento de fórmulas: un encuestador no se evalúa con un número suelto.
- **Solo lo del propio encuestador.** Sin promedio de la sala ni nombres ajenos.
- Las llamadas se agrupan por **la disposición que les puso el encuestador**, no por el estado final del caso.
- Las fechas son **días de campo en la zona horaria de cada estudio**.

### Requisitos

**P0**

**R54.1 — Una sección «Mis números» en el puesto.** Se llega desde la pantalla de elección de estudio y desde la barra superior del puesto, cuando no hay una llamada ni un caso abierto. Abrirla no cambia el estado del encuestador para el discador (sigue en pausa o disponible como estaba).

- [ ] Con una llamada en curso o un caso abierto, el acceso está apagado y dice por qué.

**R54.2 — Rango de fechas.** Atajos «Hoy», «Ayer», «Últimos 7 días» y «Este mes», y un rango libre de hasta 92 días. Por defecto, «Hoy». Cada estudio cuenta sus días en su zona horaria.

- [ ] Una completa a las 23:30 de Montevideo del día 10 cuenta el día 10, aunque en UTC sea el 11.

**R54.3 — Cuadro de rendimiento.** Una fila por estudio en el que el encuestador trabajó en el rango, y una fila de total:

| Estudio | Completas | Horas de sesión | Completas por hora |
| --- | --- | --- | --- |

- [ ] Los números de un estudio son **idénticos** a los de ese encuestador en la vista Sala del tablero y en «Productividad» para el mismo rango. Un test lo compara: salen de la misma función, `invoke.productividad`, filtrada por el participante.
- [ ] El total suma completas y horas, y calcula las completas por hora sobre esas sumas (no promedia las tasas).
- [ ] Sin horas de sesión en el rango, la tasa dice «—», igual que en el tablero (`formulas.productividad`).

**R54.4 — Mis llamadas, por cómo las clasifiqué.** Dos tablas, para el mismo rango y con un selector «Todos los estudios / un estudio»:

- **Resultado de la línea** (`disp_tel`): cuántas llamadas en cada disposición de teléfono. Las que clasificó el sistema solo (`disp_tel_automatica`) van en su propia columna, para que el encuestador vea qué decidió él y qué no.
- **Resultado de la encuesta** (`disp_enc`): de las llamadas que contestaron, cuántas en cada disposición de encuesta.

Las etiquetas son las del diccionario de la versión que fijó cada estudio (regla 12). Si dos estudios usan versiones con etiquetas distintas para un mismo código, se agrupa por código y se muestra la etiqueta de la versión más nueva.

- [ ] Las llamadas administrativas no entran en ninguna de las dos tablas; se cuentan aparte, en una línea: «Además, N llamadas administrativas».
- [ ] Los códigos 1 y 2 («Aún no llamado», «Llamada en curso») nunca aparecen: son estados, no disposiciones (diccionario).

**R54.5 — Solo lo propio, garantizado por el servidor.** La ruta (`GET /api/estacion/mis-numeros?desde=&hasta=&estudio=`) toma el participante de la sesión, nunca de un parámetro.

- [ ] Un test pide los números con la sesión de un encuestador y verifica que ninguna fila es de otro participante, aunque se mande un `uid` ajeno en la consulta.

**P1**

**R54.6 — Exportar.** El mismo cuadro, en Excel, con el patrón de exportación del tablero.

### Costo

Cero: consultas sobre funciones que ya existen.

## C55 — Detalle de llamadas de todo el sistema

### Qué pasa hoy

- La descarga de C32 (`/api/detalle-llamadas/{id}/…`, `invoke/servicios/detalle_llamadas.py`) es siempre de un estudio. La base decide el permiso con `invoke.puede_descargar_detalle(uid, estudio)`. Hasta 50 000 llamadas baja directo; más que eso va por la cola de C20, cuya tabla `invoke.descarga` exige un `estudio_id`.
- `GET /api/cdr` acepta «sin estudio», pero lee `invoke.cdr_compat`, tiene tope de 5000 filas y es del tablero viejo.
- Las llamadas administrativas (`tipo = 'administrativa'`, sin caso; ADR-008) no salen en ninguna descarga.

### Decisión

- **Solo el rol administrador**, con todas las llamadas de todos los estudios y las administrativas. Decisión de Equipos.
- **Para qué:** para monitorear el uso de la telefonía. El seguimiento continuo (cuántas llamadas, cuántas atendidas, fallas del tronco) va en la pantalla de C57. El archivo sirve para mirar en detalle o armar una planilla.
- **Solo en el formato propio** (`invoke`). El formato `cdr` es por campaña y se retira con el tablero viejo; no se extiende.
- **Una sola zona horaria para todo el archivo**: la del sistema (`America/Montevideo` salvo que P-C55 diga otra cosa). Va escrita en el nombre del archivo y en la pantalla.

### Requisitos

**P0**

**R55.1 — «Todo el sistema» en la descarga.** En la pantalla de Detalle de llamadas, solo para administración, una opción **Todo el sistema** junto a la elección de estudio. Filtros:

- desde y hasta, obligatorios;
- estudios, opcional, con varios a la vez (vacío es todos);
- tipo: encuesta, administrativa o los dos;
- encuestadores, modos de discado, disposiciones de teléfono y de encuesta, como en C32.

Muestra el total y las primeras 10 filas antes de bajar, igual que C32.

**R55.2 — Columnas.** Las de `COLUMNAS_INVOKE` de C32, más `tipo` (`encuesta` o `administrativa`). En una administrativa, `estudio`, `caso`, `identificador` y `muestra` van vacíos, y `disp_enc` también.

**R55.3 — Una función en la base.** `invoke.detalle_llamadas_sistema(filtro jsonb)` devuelve las filas de todos los estudios más las administrativas, con las mismas columnas que `invoke.detalle_llamadas`. Antes de devolver nada verifica que quien pide es administrador (regla 3: la invariante vive en la base). Su GRANT va a `db/accesos_esperados.txt` (regla 5).

- [ ] Las filas de un estudio son las mismas, columna por columna salvo la hora, que en el detalle de ese estudio para el mismo rango. Un test lo compara.
- [ ] Un supervisor o un investigador que llama a la función o a la ruta recibe 403, y la base rechaza aunque se saltee la ruta.

**R55.4 — Grande, por la cola.** Más de 50 000 llamadas va por la cola de C20. `invoke.descarga.estudio_id` pasa a admitir nulo para los pedidos de todo el sistema (migración nueva, regla 4), y el trabajo `descargas` arma el CSV con la función de R55.3.

**R55.5 — Queda registrado.** Bajar el detalle de todo el sistema es un hecho, como en C32: quién, cuándo, con qué filtro y cuántas filas, con `estudio_id` nulo.

**R55.6 — Nombre del archivo.** `detalle-sistema-AAAAMMDD-AAAAMMDD-America_Montevideo.csv`, en UTF-8 con BOM y punto y coma, como el resto.

### Costo

Cero de infraestructura: la misma función, la misma cola y el mismo trabajo.

## C56 — Marcar y desmarcar todos al asignar encuestadores

### Qué pasa hoy

En los parámetros del estudio (`web/js/admin.js`, `parametros()`), los encuestadores se tildan uno por uno, con el filtro de C15 (búsqueda y «asignados / sin asignar»). Los desactivados aparecen atenuados si ya estaban asignados y no se pueden elegir (C19). **Guardar** manda la lista entera con `PUT /api/estudios/{id}/encuestadores`, sin ningún aviso. Quitar a alguien le libera sus reservas en el estudio (`tg_estudio_usuario_baja`, C19), pero **no lo saca si está trabajando en él**: `asignar_caso` mira que tenga sesión en el estudio, no que esté asignado, así que sigue recibiendo casos hasta que cierra la sesión. Pausar y cerrar un estudio, en cambio, sí sacan a quien está trabajando.

### Requisitos

**P0**

**R56.1 — Dos botones sobre la lista.** **Marcar todos (N)** y **Desmarcar todos (N)**, donde N es cuántas casillas va a cambiar cada uno.

- [ ] Actúan **solo sobre los que el filtro deja ver**. Con la búsqueda «turno noche», «Marcar todos» tilda solo a esos.
- [ ] **Marcar todos saltea a los desactivados**, que no se pueden asignar.
- [ ] Desmarcar todos sí destilda a un desactivado que estaba asignado: quitarlo está permitido.
- [ ] Con N = 0, el botón está apagado.
- [ ] Ninguno de los dos guarda: lo hace **Guardar**, como hoy.

**R56.2 — Aviso antes de quitar.** Si lo que se va a guardar quita al menos un encuestador, **Guardar** abre una confirmación antes de mandar nada:

> Vas a quitar a 12 encuestadores de «Satisfacción 2027». 3 están trabajando en este estudio ahora: terminan la llamada en curso y vuelven a la elección de estudio. Se liberan 7 reservas, que vuelven al pool como agendas generales.

con la lista de nombres y **Quitar y guardar** / **Volver**. Si solo se suman encuestadores, guarda sin preguntar.

**R56.3 — Las cuentas las hace la base.** Una función `invoke.consecuencias_quitar_encuestadores(estudio, uids[])` devuelve cuántos están en sesión en el estudio y cuántas reservas se liberarían, con la misma lógica que aplica la liberación de C19. Una ruta la expone para el aviso. El patrón es el de `/api/usuarios/{uid}/consecuencias`.

- [ ] Un test quita encuestadores con reservas y verifica que las reservas liberadas son exactamente las que anunció la función, y que los que estaban en sesión son los que salen por R56.4.

**R56.4 — Quitar saca del estudio.** Quitar a un encuestador que está trabajando en el estudio hace lo mismo que pausar el estudio, pero solo para él: el caso que tenía en pantalla sin llamar vuelve a la cola sin contar intento, una llamada en curso no se corta y, al clasificarla, el puesto dice «Te quitaron de este estudio» y vuelve a la elección de estudio. La base lo hace cumplir: `asignar_caso` rechaza a un participante que ya no está asignado al estudio (regla 3).

- [ ] Un test quita a un encuestador con sesión abierta y verifica que su próximo pedido de caso falla y que su sesión en el estudio queda cerrada con motivo.
- [ ] Un supervisor o administrador con sesión de escucha no se ve afectado: no necesita estar asignado.

**P1**

**R56.5 — Contador.** Arriba de la lista: «18 de 40 asignados», que se actualiza al tildar.

### Costo

Cero.

## C57 — Observabilidad

### Qué pasa hoy

- **Calidad del puesto:** el navegador mide pérdida, jitter, RTT, MOS, códec y si va por TURN del tramo **puesto ↔ PBX** (`web/js/calidad.js`, `getStats()` de WebRTC) y lo guarda en `invoke.calidad_red`. Se ve en la consola de supervisión, puesto por puesto, y en la vista Sala del tablero, con umbral de degradada en pérdida > 3 % o jitter > 30 ms.
- **Calidad del tronco:** del tramo **PBX ↔ proveedor**, que es por donde llega el audio del encuestado, **no se mide nada**.
- **Servicios:** los puestos tienen latido (`invoke.latido`, C16), pero `ari`, `pacer`, `sala` y el trabajo `descargas` no. Que estén vivos solo se ve en Cloud Run y en sus logs. Si `ari` pierde a Asterisk, lo dice en el log (`WebSocket ARI caído; reintento en 2 s`) y nadie se entera.
- **Base:** tamaño y conexiones se ven solo en la consola de Cloud SQL.
- **Telefonía:** todo está en los eventos (llamadas, causas de fin, abandono), pero se ve por estudio, en el tablero; no hay una vista del sistema entero.
- **Alertas:** ninguna.

### Decisión

**El alcance de C57 está abierto (P-C57).** Lo que sigue es la recomendación del brainstorming, con su razón:

- **Una pantalla no sustituye una alerta.** Si el PBX se cae a las 21:00 con la sala llena, nadie está mirando Administración. Por eso las alertas por correo son P0 y no un agregado.
- **En la aplicación, lo que la base sabe:** latidos de los servicios, base, telefonía y calidad de los dos tramos. Respeta las reglas: la aplicación no le pregunta a Asterisk (regla 6); `ari` lo dice con su latido y sus mediciones, guardados en la base.
- **La infraestructura en Cloud Monitoring:** CPU, memoria, disco e instancias se ven en un panel de Google Cloud definido en el repositorio y enlazado desde la pantalla. Copiarlo en la aplicación es mucho trabajo para repetir algo que ya existe.
- **Medir el tronco es la pieza más valiosa:** sin ella, «se escucha mal» no tiene diagnóstico.

### Requisitos

**P0**

**R57.1 — Latido de cada servicio.** Una tabla `invoke.latido_servicio (servicio, instancia, revision, visto_en, datos jsonb)`, con una fila por instancia que se pisa en cada latido. No es un hecho, como `invoke.latido`: es estado operativo y nadie la usa para un reporte (regla 2).

- `ari`: cada 30 s. En `datos`: si el WebSocket con Asterisk está arriba, desde cuándo, y el estado del endpoint del tronco según ARI.
- `pacer`: en cada ciclo, con cuántos estudios en power o predictivo y la duración del ciclo.
- `sala`: cada 30 s por instancia, con cuántos puestos conectados tiene.
- `descargas`: al empezar y al terminar cada ejecución, con el resultado.
- `revision` es `K_REVISION` de Cloud Run, que identifica la versión desplegada sin configurar nada.

Su GRANT va a `db/accesos_esperados.txt`: cada servicio escribe solo su propia fila, y la aplicación solo lee.

**R57.2 — Estado de salud para afuera.** Una ruta pública, `GET /api/salud/sistema`, que responde **200** si cada servicio tiene un latido de menos de 3 minutos y `ari` dice que Asterisk está conectado, y **503** si no. El cuerpo es solo `ok` o `degradado`, sin detalle: la ruta es pública porque la consulta Cloud Monitoring.

- [ ] Con el latido de `pacer` de hace 4 minutos, responde 503.
- [ ] Sin sesión, la respuesta no nombra servicios, versiones ni IP.

**R57.3 — Alertas por correo.** Políticas de Cloud Monitoring, definidas en el repositorio (`infra/monitoreo/`) y creadas por la guía de despliegue:

| Alerta | Condición |
| --- | --- |
| Sistema degradado | La verificación de disponibilidad de `/api/salud/sistema` falla 2 veces seguidas (cada minuto) |
| Asterisk se desconecta | Más de 5 líneas `WebSocket ARI caído` en 5 minutos (métrica basada en logs) |
| Base casi llena | Disco de Cloud SQL > 80 % |
| VM caída | La VM `pbx` o la `turn` deja de responder |

Llegan a la lista de correos de P-C57b, con el nombre de la alerta y un enlace a la pantalla de R57.4.

- [ ] La guía tiene un paso para probar cada alerta sin cortar llamadas (por ejemplo, frenar el `pacer` un minuto fuera de horario).

**R57.4 — La pantalla.** Administración → **Observabilidad**, solo para el rol administrador. Se refresca sola cada 30 s mientras está a la vista. Cuatro bloques, cada uno con un semáforo (verde, amarillo, rojo) y la regla que lo pinta escrita al lado:

1. **Servicios:** `ari`, `pacer`, `sala` (por instancia) y `descargas`, con hace cuánto fue su último latido, su revisión, y para `ari` si Asterisk y el tronco están arriba. Verde < 60 s; amarillo hasta 3 min; rojo más que eso o nunca.
2. **Base:** tamaño total y las 10 tablas más grandes, y conexiones en uso por servicio contra el máximo de la instancia. Para atribuir las conexiones, cada servicio abre las suyas con `application_name` (`invoke-ari`, `invoke-pacer`, `invoke-sala`, `invoke-api`, `invoke-descargas`).
3. **Telefonía, todo el sistema:** de la última hora y de hoy: llamadas originadas, atendidas (%), contestador, fallas del tronco (causas de fin de congestión o no disponible, con su cuenta), llamadas en curso ahora, abandono del predictivo hoy, y las 5 causas de fin más frecuentes. Todo sale de los eventos (regla 2) e incluye las administrativas.
4. **Calidad del audio, por tramo:** para el puesto (de `invoke.calidad_red`) y para el tronco (de R57.5), de la última hora y de hoy: muestras degradadas (%), jitter y pérdida medianos y percentil 95, RTT, y para el puesto los 5 con peor calidad y cuántos van por TURN. Los umbrales son los del tablero (pérdida > 3 %, jitter > 30 ms).

Un enlace **Infraestructura en Google Cloud** abre el panel de R57.6.

- [ ] Con un servicio en rojo, el semáforo general de la pantalla está en rojo y dice cuál.
- [ ] Un supervisor que abre la ruta recibe 403.

**R57.5 — Calidad del tronco.** `ari` mide el tramo PBX ↔ proveedor de cada llamada de encuesta y administrativa: lee las estadísticas RTCP del canal del tronco que Asterisk expone por ARI (variables de `CHANNEL(rtcp,…)`) cada 10 s mientras la llamada está conectada, y al terminar guarda un resumen en `invoke.calidad_tronco (llamada_id, muestras, rx_jitter_ms, rx_perdida_pct, rtt_ms, tx_jitter_ms, tx_perdida_pct, tomada_en)`. Lo guarda `ari`, el único consumidor de ARI (regla 6).

- **Primero se valida en laboratorio (R57.5a)**, contra el Asterisk 22 del apéndice A y una llamada real por el tronco: qué campos devuelve, si el proveedor manda RTCP (sin él, hay datos de recepción pero no de transmisión ni RTT) y si se pueden leer cuando el que corta es el encuestado. El resultado define las columnas finales y va a `docs/decisiones.md`.
- [ ] Una llamada que se corta del lado del encuestado guarda igual el resumen con las muestras que había.
- [ ] Si Asterisk no devuelve un campo, la columna queda vacía y la pantalla dice «sin dato», no 0.

**R57.6 — Panel de Cloud Monitoring.** Definido en `infra/monitoreo/panel.json` y creado por la guía: CPU, memoria y red de las VM `pbx` y `turn`; instancias, CPU, memoria y errores de `ari`, `pacer` y `sala`; CPU, memoria, disco y conexiones de Cloud SQL.

**P1**

**R57.7 — Historia corta.** El `pacer`, una vez por día, guarda el tamaño de la base y de sus 10 tablas mayores en `invoke.medicion_base`. La pantalla muestra el crecimiento de los últimos 30 días y cuántos días faltan para el 80 % del disco al ritmo actual.

**R57.8 — Consultas largas.** En el bloque Base, las consultas en curso de más de 30 s, con su servicio y desde cuándo. Depende de P-C57c.

**P2**

- Alertas por canales que no sean correo.
- Calidad del tronco por destino (fijos, celulares) cuando haya más de un proveedor.

### Costo

- Base: los latidos se pisan (unas 10 filas en total); `calidad_tronco` suma una fila por llamada.
- Cloud Monitoring: verificaciones de disponibilidad, una métrica basada en logs y cuatro políticas de alerta. Es un costo bajo pero no nulo: se confirma con la tabla de precios vigente al desplegar.
- `ari` suma una consulta a ARI cada 10 s por llamada conectada; con una sala de 40 puestos son 4 por segundo, nada para Asterisk.

## Métricas, preguntas abiertas y orden

### Cómo se sabe que funcionó

**Indicadores tempranos** (primer mes)

- Encuestadores que abren «Mis números» al menos una vez por semana: **≥ 50 %**. Si es mucho menos, o no lo encuentran o no les sirve: preguntar.
- Diferencias entre «Mis números» y el tablero: **cero**. Es un test (R54.3), no una métrica.
- Asignaciones que quitan encuestadores sin pasar por el aviso de R56.2: **cero**.
- Alertas de prueba de R57.3 que llegan al correo en menos de **5 minutos**: todas.

**Indicadores tardíos** (primer trimestre)

- Caídas de un servicio de las que Equipos se enteró por la sala antes que por una alerta: **ninguna**.
- Quejas de audio con el tramo identificado (puesto o tronco): **todas** las que tengan una llamada asociada.

### Preguntas abiertas

|  | Pregunta | Quién responde | ¿Bloquea? |
| --- | --- | --- | --- |
| **P-C57** | ¿El alcance de C57 es el recomendado (semáforo en la aplicación, tronco, alertas por correo, infraestructura en Cloud Monitoring), todo dentro de la aplicación, o solo lo que ya se mide? | Equipos | Sí, C57 entero |
| **P-C57b** | ¿A qué correos llegan las alertas? ¿Una lista o personas? | Equipos | Sí, para R57.3 |
| **P-C57c** | ¿El usuario de la base de la aplicación puede ver las sesiones de otros servicios en Cloud SQL (`pg_stat_activity`), o hace falta una función con más permisos? | Ingeniería, al implementar | No; sí para R57.8 y las conexiones de R57.4 |
| **P-C57d** | ¿El proveedor del tronco manda RTCP? Sin él, del tronco se mide la recepción, no la transmisión ni el RTT. | Ingeniería, en R57.5a; si falta, Equipos con el proveedor | No; define las columnas de R57.5 |
| **P-C56** | Quitar de un estudio a un encuestador que está trabajando en él, ¿lo saca del estudio como pausar (R56.4), o lo deja terminar su sesión? | Equipos. Por defecto: lo saca | No; sí para R56.4 |
| **P-C55** | ¿La zona horaria del detalle de todo el sistema es `America/Montevideo`? | Equipos. Por defecto: sí | No |
| **P-C54** | ¿92 días de rango máximo en «Mis números» alcanzan? | Equipos. Por defecto: sí | No |

### Dependencias

- **C54 reusa `invoke.productividad` y `invoke.detalle_llamadas`** tal como están; si alguna cambia, «Mis números» cambia con ella, y el test de R54.3 lo vigila.
- **C55 reusa la cola de C20** y el formato de C32.
- **R57.1 antes que R57.2, R57.3 y R57.4.** Sin latidos no hay estado ni alerta.
- **R57.5a antes que R57.5.** La prueba en laboratorio define qué se guarda del tronco.
- **El bloque Telefonía de R57.4 cubre el «para monitorear» de C55.** Lo que se mira todos los días va en la pantalla; el archivo es para el detalle.

### Orden sugerido

1. **C56**: es el más chico y quita dos riesgos reales: quitar a la sala sin aviso, y que alguien quitado siga recibiendo casos.
2. **C54**: todo es lectura sobre lo que existe.
3. **C55**: una función, una migración chica y el mismo trabajo de descargas.
4. **C57**, si P-C57 se contesta: R57.1 y R57.2, después R57.3 (las alertas, lo que más vale), después R57.4 sin el tronco, R57.5a en laboratorio y por último R57.5 y R57.6.

### Despliegue

Cada punto trae su guía en `docs/DESPLIEGUE - <nombre del pedido>.md` (regla 14), sumada a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py`, con sus marcas.

- **C54** cambia Functions y Hosting. Se puede desplegar en horario de sala.
- **C56** suma una migración (la función de consecuencias y el control en `asignar_caso`) y cambia Functions y Hosting. Como cambia `asignar_caso`, va fuera del horario de sala.
- **C55** suma una migración y cambia Functions, Hosting y la imagen del trabajo `descargas`. Se puede desplegar en horario de sala.
- **C57** suma migraciones, cambia las imágenes de `ari`, `pacer`, `sala` y `descargas`, Functions y Hosting, y crea recursos de Cloud Monitoring. Cambiar `ari` reinicia la conexión con Asterisk: va **fuera del horario de sala**.

Las migraciones nuevas siguen la regla 4 y suman sus GRANT a `db/accesos_esperados.txt` (regla 5). Al terminar cada punto, `docs/manual.md` suma lo nuevo (puesto, administración) y la suite entera sigue verde: `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .`.

### Costo total

C54 a C56: **cero de infraestructura nueva**. C57: el de Cloud Monitoring de R57.3 y R57.6, bajo, a confirmar con los precios vigentes al desplegar.

## Fuera de alcance

- **Comparación con la sala, rankings y metas** en «Mis números». Decisión de Equipos.
- **El detalle de todo el sistema para supervisión o investigación.** Decisión de Equipos.
- **El formato `cdr` para todo el sistema**: es por campaña y se retira con el tablero viejo.
- **Copiar Cloud Monitoring en la aplicación**, salvo que P-C57 lo pida.
- **Alertas por SMS, WhatsApp o un servicio de guardias.**
- **Visor de logs y trazas** dentro de la aplicación.
