# INVOKE 2 — C17 a C20: números cortos, reservas de casos, desactivación y descarga de grabaciones

Dec 8, 2026 · @Equipos

Encargo para Claude Code. Cuatro mejoras operativas acordadas con Equipos, numeradas a continuación de C11 a C16, que todavía no están implementadas: verificado en `eca28c4`, la última migración es la `0016`. Este encargo se implementa **después** de aquel, porque dos de sus partes dependen de C15 y C16.

## El pedido

Cuatro huecos que aparecen en cuanto se piensa la operación diaria de una sala:

- **Hay números que no se pueden discar.** La regla de C9 solo acepta números de 8 dígitos que empiecen con 2, 4 o 9. Quedan afuera los cortos de 3 o 4 dígitos, como el 1930, y también los 0800 y 0900, que normalizan a 7 dígitos y empiezan con 8.
- **No hay forma de dirigir un caso a una persona.** El supervisor no puede asignar un caso concreto a un encuestador. El encuestador sí puede reservarse una agenda con «Que la retome yo», pero la reserva deja de ser suya en cuanto vence la ventana, y la prioridad mezcla agendas personales y generales.
- **Nadie ve las agendas.** No hay una lista de qué casos están agendados, para cuándo ni para quién, así que una agenda de un encuestador que faltó se pierde sin que nadie se entere.
- **Las grabaciones se escuchan de a una.** Para control de calidad o para entregar a un cliente hace falta bajar las de un estudio, o una parte filtrada.

A eso se suma una revisión de lo que pasa al **desactivar** un usuario o un estudio: lo básico ya existe y lo que falta son sus consecuencias.

### Objetivos

1. Que el encuestador pueda discar a mano cualquier número que la red uruguaya complete, y que **el sistema no pueda discar nunca un número de emergencia**.
2. Que una agenda o una asignación hecha para un encuestador **llegue a él**, y que si él no está, **llegue a otro** en vez de perderse.
3. Que el supervisor vea todas las agendas de un estudio y pueda reasignarlas o liberarlas.
4. Que bajar las grabaciones de un estudio filtrado sea una operación de un clic, **registrada**, que no cuelgue la pantalla.

### No-objetivos

- **El discado automático de números cortos.** Detrás de un número corto suele haber un menú de opciones, y el detector de contestador lo cortaría como máquina. Solo se discan a mano.
- **Reservas exclusivas para siempre.** Una promesa a un respondente no puede depender de que un encuestador vuelva. La exclusividad tiene un límite y después el caso vuelve al pool.
- **Borrar usuarios o estudios.** Se desactivan y conservan su historia. El log de eventos es inmutable y los reportes los necesitan.
- **Editar, cortar o transcribir grabaciones.** Se descargan como están, opcionalmente convertidas a MP3.

### Historias de usuario

**Encuestador**

- Como encuestador, quiero discar un número corto con el teclado, porque hay contactos que solo atienden ahí.
- Como encuestador, quiero reservarme la llamada que agendé, porque ya tengo el vínculo con esa persona, y saber que si no estoy alguien la va a hacer igual.
- Como encuestador, quiero que mis agendas me lleguen antes que las de los demás, para cumplir lo que prometí.

**Supervisor**

- Como supervisor, quiero buscar un caso por teléfono, escrito como sea, y asignárselo a un encuestador concreto.
- Como supervisor, quiero ver los casos agendados de un estudio, para cuándo y para quién, y reasignar los de un encuestador que faltó.
- Como supervisor, quiero bajar las grabaciones de las completas de un encuestador de la semana pasada para revisarlas.

**Administrador**

- Como administrador, quiero desactivar a un encuestador que dejó de trabajar y que no quede nada suyo colgado: ni sesión, ni agendas, ni lugar en las listas de asignación.

## C17 — Tipos de número discables

### Qué pasa hoy

La migración 0013 definió `invoke.telefono_discable(numero_normalizado)` como `^[249][0-9]{7}$`: ocho dígitos que empiezan con 2 (fijo), 4 (fijo del interior) o 9 (celular). La estación (`_discable` en `invoke/servicios/estacion.py`) responde 400 con cualquier otro número, y el CHECK `telefono_discable` (NOT VALID) impide cargarlo. Además, `invoke.normalizar_telefono` saca todo lo que no sea dígito, quita el prefijo 598 o 00598 solo si quedan más de 9 dígitos y quita los ceros de adelante. Eso deja tres casos mal resueltos:

| Lo que se escribe | Queda normalizado | Hoy |
| --- | --- | --- |
| 1930 | 1930 | Rechazado |
| 0800 1234 | 8001234 (7 dígitos) | Rechazado |
| +598 1930 | 5981930 (7 dígitos, el prefijo no se quita) | Rechazado, y aunque se aceptara quedaría mal |

El tronco discа lo que arma `INVOKE_TRUNK`, hoy `PJSIP/+{numero}@trunk` con `{numero}` igual a `598` más el número normalizado. Funciona para fijos y celulares porque esos son E.164 válidos. **Un número corto no es E.164**: `+5981930` no existe como número internacional, y no está probado que Twilio, ni el tronco uruguayo definitivo, lo complete.

### Decisiones tomadas

- El sistema **tiene que permitir** discar números cortos.
- **Por ahora, solo a mano**: el encuestador lo escribe en el teclado de la estación. El pacer nunca los origina (ver no-objetivos).
- Hay una **lista de números que nunca se discan**, empezando por el 911.

### Requisitos

**P0**

**R17.1 — Tabla de tipos de número.** Reemplazar la regla fija por una tabla administrable de tipos, cada uno con un patrón sobre el número normalizado, un nombre y dos permisos: si se puede cargar en la guía y si el pacer lo puede discar. Tipos iniciales:

| Tipo | Patrón normalizado | Carga en guía | Pacer |
| --- | --- | --- | --- |
| Fijo | `^[24][0-9]{7}$` | Sí | Sí |
| Celular | `^9[0-9]{7}$` | Sí | Sí |
| Gratuito y tarifado (0800, 0900) | `^[89]00[0-9]{4}$` | Sí | No |
| Corto | `^[0-9]{3,4}$` | No | No |

Los patrones de 0800/0900 son un punto de partida: Claude Code los verifica contra el plan de numeración de URSEC antes de fijarlos.

- [ ] `invoke.telefono_discable` pasa a consultar la tabla y devuelve el tipo, no un booleano.
- [ ] Ningún patrón se solapa con otro; la base lo impide.
- [ ] La estación usa la misma función que la base. No hay una segunda implementación en JavaScript.

**R17.2 — Plantilla de discado por tipo.** Cada tipo tiene su plantilla, que reemplaza a `INVOKE_TRUNK` como fuente de la cadena de discado. Por defecto, fijos y celulares usan `PJSIP/+598{numero}@trunk` y los cortos y gratuitos `PJSIP/{numero}@trunk`. Las plantillas se editan desde administración sin redesplegar.

- [ ] Dado un 1930 discado a mano, cuando se origina la llamada, la cadena que recibe Asterisk sale de la plantilla de su tipo.
- [ ] Cambiar una plantilla afecta solo a las llamadas que empiezan después.
- [ ] El evento de la llamada guarda el tipo y la cadena discada, para poder diagnosticar.

**R17.3 — Normalización corregida.** El prefijo 598 se quita cuando lo que queda es un número de algún tipo válido, no según el largo. `+598 1930` normaliza a `1930`; `598 2 900 1234` a `29001234`.

- [ ] Los casos de prueba de la tabla de arriba quedan en `tests/compartidos/` y pasan.
- [ ] La normalización de números ya cargados no cambia: se agrega una migración nueva, no se edita la 0001 (regla 4).

**R17.4 — Números que nunca se discan.** Una lista administrable de números bloqueados, que la base hace cumplir: ninguna originación, manual o del pacer, puede salir hacia un número de la lista. Viene cargada con 911; Equipos completa los demás números de emergencia.

- [ ] Dado que el encuestador escribe 911, cuando aprieta Llamar, la estación muestra «Este número no se puede discar» y no se crea ninguna llamada.
- [ ] El intento queda registrado como evento, con quién lo intentó.
- [ ] Ni siquiera un administrador puede discar un número bloqueado; para hacerlo hay que sacarlo de la lista, y eso también queda registrado.

**R17.5 — Discado manual de cualquier tipo.** Desde la estación, el encuestador puede discar a mano un número de cualquier tipo que no esté bloqueado, aunque no se pueda cargar en guía. La llamada queda atada al caso abierto como cualquier otra.

**P1**

**R17.6 — Prueba de discado.** En administración, un botón para probar una plantilla contra un número: origina la llamada desde el PBX hacia el puesto del administrador y muestra la respuesta SIP. Sirve para saber, antes de usarlo en campo, si el tronco completa un tipo.

**R17.7 — Formato de carga derivado.** El texto que explica a quien carga la guía qué formatos se aceptan (requisito de formato de C12) se arma a partir de la tabla, no está escrito a mano.

**P2**

- Habilitar cortos o gratuitos en el pacer: la tabla ya tiene el permiso; falta decidir qué hace el detector de contestador frente a un menú de opciones.
- Tipos internacionales, si algún estudio llama fuera de Uruguay.

### Riesgo y costo

El riesgo grande no es de código: **puede que el tronco no complete números cortos**. Twilio Elastic SIP Trunking pide E.164, y es probable que rechace un corto uruguayo igual que rechazaba números sin `+` (error 32101). Si es así, el sistema va a discar bien y la llamada va a terminar en fallo, que se clasifica como cualquier otro. Hay que probarlo con R17.6 o desde la consola de Asterisk antes de prometerlo a un cliente, y considerarlo al elegir el tronco uruguayo definitivo.

Costo de infraestructura: cero. Costo por minuto: lo que cobre el tronco por ese destino, que hoy no está publicado para cortos uruguayos; los 0800 suelen ser gratuitos para quien llama desde Uruguay, pero no necesariamente desde un tronco extranjero.

## C18 — Reservas de casos para un encuestador

Los puntos 2, 3 y 5 del pedido son el mismo concepto visto desde tres lugares: **un caso reservado para un encuestador**. La reserva puede nacer de una agenda personal del encuestador o de una asignación del supervisor, y en los dos casos se comporta igual: exclusividad, prioridad, vencimiento y liberación.

### Qué pasa hoy

- El encuestador ya puede agendar para sí: la casilla «Que la retome yo» (marcada por defecto) manda `preservar_encuestador`, y el trigger de eventos llena `agenda_participante` en la proyección (migración 0004).
- `invoke.asignar_caso` (migración 0010) recorre las agendas en cuatro pasos: (1) mías dentro de ±30 minutos, (2) generales dentro de ±30 minutos, (3) mías fuera de ese margen, (4) el resto. **Una general cercana le gana a una personal lejana**, que es lo que el pedido quiere cambiar.
- `invoke.pool_elegible` manda al pool general toda agenda con `agenda_hasta` vencida, sea personal o no. La exclusividad dura exactamente la ventana.
- El supervisor no tiene forma de asignar un caso, ni de ver las agendas.

### Decisiones tomadas

- **Exclusividad con límite**: la reserva es exclusiva durante la ventana y hasta el fin de ese día de operación; después el caso vuelve al pool general como agenda vencida. Se libera antes si el encuestador se desactiva o sale del estudio.
- **Prioridad**: toda reserva personal va antes que toda agenda general, sin importar cuán cerca esté la general.
- El supervisor asigna desde la sala, buscando el caso por teléfono.

### Requisitos

**P0**

**R18.1 — La reserva es un hecho.** Reservar, reasignar y liberar son eventos en `invoke.evento` (`caso_reservado`, `reserva_liberada`), con origen (`agenda_propia` o `supervisor`), quién lo hizo y, si corresponde, el motivo de la liberación (`vencida`, `encuestador_desactivado`, `encuestador_fuera_del_estudio`, `supervisor`, `caso_cerrado`). El trigger mantiene en `caso_estado` el participante reservado y el fin de la exclusividad; la exclusividad la hace cumplir la base (regla 3).

- [ ] Dado un caso reservado para Ana, cuando Bruno pide caso, `asignar_caso` nunca se lo entrega, ni en preview, ni en power, ni discado a mano buscándolo.
- [ ] La agenda personal que ya existe se migra como reserva de origen `agenda_propia`, sin perder ninguna.
- [ ] `reconstruir_caso_estado` reproduce las reservas a partir de los eventos.

**R18.2 — Vencimiento.** La exclusividad termina al cierre del día de operación en que vence la ventana (el horario de cierre ya configurado para el estudio). Vencida, el caso pasa al pool como agenda general vencida, con la prioridad que hoy tienen esas agendas. El vencimiento se registra como `reserva_liberada` con motivo `vencida`.

- [ ] Dada una agenda personal para las 15:00 a 15:30, a las 17:00 sigue siendo exclusiva; al día siguiente la puede atender cualquiera.
- [ ] Una reserva del supervisor sin horario dura hasta el cierre de ese día.

**R18.3 — Prioridad.** `asignar_caso` pasa a este orden: (1) reservas mías dentro de la ventana, (2) reservas mías fuera de la ventana, del mismo día, (3) agendas generales dentro de ±30 minutos, (4) agendas generales fuera de ese margen, (5) pool. Es una migración nueva que reemplaza la función; la 0010 no se edita.

- [ ] Dadas una reserva mía para dentro de dos horas y una agenda general para ahora, me llega la mía.
- [ ] Una reserva mía cuya ventana todavía no empezó solo me llega si no hay nada antes que ella; nunca antes del inicio de su ventana si el estudio no permite adelantar agendas (lo que hoy define `pool_elegible`).

**R18.4 — Asignación del supervisor.** En la sala, con un estudio elegido, el supervisor busca un caso por teléfono, escrito en cualquier formato (se normaliza con la misma función que la carga), o por identificador del caso. Ve el caso, su estado, intentos y última disposición, y lo asigna a un encuestador que esté asignado al estudio y activo. Puede dejarle una nota corta que el encuestador ve al recibirlo.

Bordes:

| Situación | Qué pasa |
| --- | --- |
| El teléfono está en más de un caso | Se listan todos y el supervisor elige |
| El caso está cerrado (completa, rechazo definitivo, intentos agotados) | Se muestra, pero no se puede asignar |
| El número está en lista negra | No se puede asignar; se dice por qué |
| El caso lo tiene abierto otro encuestador en este momento | No se puede asignar hasta que lo suelte; se dice quién lo tiene |
| El caso ya está reservado para otro | Se puede reasignar; queda el evento de liberación y el nuevo de reserva |
| El estudio está en power o predictivo | El caso le llega al encuestador en preview, como hoy las agendas: lo ve y lo disca él |

- [ ] Dado un caso libre, cuando el supervisor lo asigna a Ana, el próximo caso que pide Ana es ese.
- [ ] Si Ana tiene otro caso abierto, el asignado le llega al terminarlo, no la interrumpe.

**R18.5 — Listado de agendas en la sala.** Para el estudio elegido, una lista de todos los casos agendados o reservados con: caso, teléfono, desde y hasta, si es personal o general, para quién, origen, fin de la exclusividad y nota. Ordenada por hora de la ventana, con los filtros de C15 (encuestador, personal o general, vencidas, rango de fecha).

- [ ] Acciones por fila: **reasignar** a otro encuestador y **liberar** al pool general. Las dos piden confirmación y dejan evento.
- [ ] Se puede elegir varias filas y reasignarlas o liberarlas juntas (el caso de un encuestador que faltó).

**R18.6 — Liberación automática.** Cuando un encuestador se desactiva (C19) o se lo saca del estudio, todas sus reservas de ese estudio se liberan en la misma transacción, con el motivo correspondiente.

**P1**

**R18.7 — Aviso al encuestador.** En la estación, un contador de «tus agendas de hoy» con la próxima hora. Sirve para que sepa que tiene algo prometido antes de irse.

**R18.8 — Agendas huérfanas.** En el listado, resaltar las reservas de encuestadores que no están conectados y cuya ventana empieza en menos de 30 minutos.

**P2**

- Que el encuestador elija para qué compañero deja agendado un caso.
- Reservas que duren más de un día, si algún estudio lo pide.

## C19 — Desactivar usuarios y estudios

### Qué pasa hoy

Lo básico ya está, así que este punto trata de las consecuencias:

- **Usuarios.** La edición de usuario tiene la casilla «Activo» (`web/js/admin.js`). `invoke/auth.py` rechaza cualquier pedido de un usuario inactivo, así que no puede entrar ni seguir usando la API. Pero desactivarlo **no toca nada más**: sigue en `invoke.estudio_usuario` y figura en «Encuestadores asignados» (`estudios.py`, sin filtro de `activo`), sus agendas personales quedan exclusivas hasta que vence la ventana, y si estaba conectado su puesto sigue registrado en el PBX hasta que la estación hace el próximo pedido y falla.
- **Estudios.** Existen los estados borrador, activo, pausado y cerrado, con los botones Activar, Pausar y Cerrar. La estación solo ofrece estudios activos (`estacion.py`), el pacer solo disca en activos y la consola de supervisión solo lista activos. La lista de administración muestra todos, con los cerrados al final.

No está claro qué más esperaba el pedido. Esta sección supone que «no aparecen para trabajar con ellos» significa que un usuario desactivado o un estudio cerrado **desaparece de todo lo que sirve para operar**, y sigue apareciendo en todo lo que sirve para consultar historia. Hay que confirmarlo (pregunta abierta P-C19).

### Requisitos

**P0**

**R19.1 — Desactivar un usuario cierra todo lo suyo, en una transacción.** Al desactivar:

- se cierra su sesión de sala con el mismo mecanismo que el deslogueo forzado de C16 (sale del pool del pacer, se corta su puesto, la estación muestra «Tu usuario fue desactivado»);
- si tenía un caso abierto, se libera sin disposición y queda el evento;
- se liberan todas sus reservas (R18.6);
- **no** se lo saca de `estudio_usuario`: si se lo reactiva, vuelve a sus estudios.

Criterios:

- [ ] Dado un encuestador en llamada, cuando se lo desactiva, la llamada se corta y el caso queda con el intento registrado como hoy queda una llamada cortada.
- [ ] Todo queda como eventos, con quién desactivó y cuándo.
- [ ] Reactivarlo no le devuelve las reservas liberadas.

**R19.2 — Un usuario desactivado no se puede elegir.** No aparece como opción al asignar encuestadores a un estudio, al asignar o reasignar un caso (R18.4, R18.5), ni en filtros de la sala que sirven para actuar. En «Encuestadores asignados» de un estudio se muestra atenuado, con la marca «inactivo».

- [ ] La lista de usuarios de administración muestra por defecto solo activos, con el filtro de C15 para ver los inactivos.
- [ ] Reportes, tablero y descarga de grabaciones (C20) lo siguen mostrando: la historia no cambia.

**R19.3 — Estudios.** Pausado y cerrado siguen funcionando como hoy. Se agrega:

- la lista de estudios de administración muestra por defecto los no cerrados, con el filtro de C15 para ver los cerrados;
- pausar o cerrar un estudio desconecta de ese estudio a los encuestadores que estaban trabajando en él (vuelven a la elección de estudio con el aviso «El estudio se pausó»), con el mismo mecanismo de C16;
- cerrar un estudio libera sus reservas con motivo `caso_cerrado`; pausarlo no, para que vuelvan a valer si se reactiva el mismo día.

Criterios:

- [ ] Dado un estudio en power con cinco encuestadores conectados, cuando se pausa, el pacer deja de originar en ese estudio antes de 5 segundos y ninguna llamada nueva sale.
- [ ] Las llamadas en curso no se cortan al pausar: terminan y se clasifican.

**P1**

**R19.4 — Advertencia antes de desactivar.** Antes de confirmar, la pantalla dice qué se va a cerrar: «Ana está en llamada en el estudio X y tiene 4 agendas para hoy, que van a quedar libres».

**P2**

- Desactivación programada (un usuario que deja de trabajar el viernes).

## C20 — Descarga de grabaciones desde la sala

### Qué pasa hoy

- Asterisk graba el puente de la llamada en WAV (`services/ari/main.py`, `format="wav"`): PCM de 16 bits a 8 kHz, unos **0,96 MB por minuto**. `services/ari/grabaciones.py` las sube al bucket como `<estudio>/<AAAA>/<MM>/<DD>/<llamada>.wav`, deja el evento `grabacion_subida` y las borra del PBX.
- **No se graban todas las llamadas.** Las del preview se sortean con `muestreo_grabacion` del estudio (10 % por defecto); las que origina el pacer se graban todas desde la 0013. Quien baja las grabaciones de un estudio en preview va a encontrar una de cada diez, y tiene que saberlo antes de pedir.
- La única forma de obtener una grabación es `escuchar`: una URL firmada de 15 minutos, de a una llamada, desde la consola de supervisión.

### Requisitos

**P0**

**R20.1 — Pedido filtrado.** En la sala, con un estudio elegido, el supervisor arma un pedido de descarga con estos filtros, combinables y todos opcionales salvo la fecha:

| Filtro | Sobre qué |
| --- | --- |
| Rango de fechas | Fecha de la llamada. Obligatorio, para que nadie pida un estudio entero sin querer |
| Disposición de teléfono | La de esa llamada, una o varias (ej.: solo 4, contestó una persona) |
| Disposición de encuesta | La del intento, una o varias (ej.: completa, parcial) |
| Encuestador | Uno o varios, incluidos los inactivos (R19.2) |
| Número llamado | El que efectivamente se discó en esa llamada, que puede ser un número agregado durante la encuesta |
| Número original del caso | El que vino en la guía |

Los números se escriben en cualquier formato y se normalizan con la misma función de la carga.

- [ ] Antes de confirmar, la pantalla muestra cuántas grabaciones hay, cuántos minutos y cuánto va a pesar el archivo, y cuántas llamadas del filtro no tienen grabación (por el muestreo o porque todavía no se subieron).
- [ ] Un pedido sin resultados no se puede confirmar.

**R20.2 — Armado en segundo plano.** Confirmar el pedido no descarga nada: encola un trabajo que arma un ZIP en el bucket. La pantalla queda libre, y el pedido aparece en una lista de «Mis descargas» con su estado (en cola, armando con porcentaje, lista, falló) y su filtro.

- [ ] El trabajo corre fuera de la sala (Cloud Run Job o similar, a decidir por Claude Code) y no compite con la telefonía.
- [ ] Si un pedido pasa de 4 GB, se parte en varios ZIP numerados.
- [ ] Si el trabajo falla, el pedido queda en «falló» con el motivo y se puede reintentar.

**R20.3 — Contenido del ZIP.** Una grabación por llamada, con un nombre que se entiende sin abrir nada: `<fecha>_<hora>_<caso>_<encuestador>_<disp-tel>-<disp-enc>.wav`. Junto a las grabaciones, un `indice.csv` con una fila por grabación: llamada, caso, identificador del caso en la guía, encuestador, fecha y hora, duración, disposición de teléfono y de encuesta, número llamado, número original y nombre de archivo.

**R20.4 — Enlace de 24 horas y borrado.** Cuando el ZIP está listo, el pedido ofrece un botón de descarga con URL firmada que vale 24 horas. El ZIP se borra del bucket a las 24 horas por una regla de ciclo de vida del propio bucket (o de una carpeta), no por un proceso que se pueda olvidar.

- [ ] Después de 24 horas el botón dice «Vencido, pedilo de nuevo» y el pedido se puede repetir con el mismo filtro.

**R20.5 — Registro.** Pedir y descargar son eventos: quién, cuándo, con qué filtro, cuántas grabaciones y cada vez que se generó el enlace. Las grabaciones son la voz de personas; tiene que poder responderse quién se llevó qué.

**R20.6 — Quién puede.** Supervisores y administradores, solo de estudios donde tienen acceso. Los encuestadores no.

**P1**

**R20.7 — MP3.** Una opción al pedir: WAV original o MP3. El MP3 a 32 kbps mono pesa unas cuatro veces menos y alcanza para escuchar voz telefónica, que ya viene a 8 kHz.

**R20.8 — Atajo desde la consola.** Desde la ficha de un caso o un listado filtrado, «Descargar grabaciones de esto» arma el pedido con ese filtro.

**P2**

- Pasar el ZIP directo a una carpeta de Drive del cliente.
- Unir en un solo archivo todas las llamadas de un caso.

### Costo

Lo grueso es el egreso del bucket hacia internet, a US$0,19 por GiB al bajar desde San Pablo a Sudamérica:

| Ejemplo | Tamaño WAV | Costo WAV | Tamaño MP3 | Costo MP3 |
| --- | --- | --- | --- | --- |
| 500 completas de 10 minutos | ≈ 4,7 GB | ≈ US$0,90 | ≈ 1,2 GB | ≈ US$0,22 |
| Las completas de un encuestador en una semana (60 × 10 min) | ≈ 0,6 GB | ≈ US$0,11 | ≈ 0,15 GB | ≈ US$0,03 |

El cómputo del armado (y de la conversión a MP3, que ffmpeg hace a más de 100 veces tiempo real) queda en centavos por pedido; el ZIP en el bucket durante 24 horas, en fracciones de centavo. Lo que sí puede crecer es el egreso si alguien pide estudios enteros a repetición: el registro de R20.5 permite verlo. Ninguna de estas cifras incluye el almacenamiento de las grabaciones mismas, que ya existe y no cambia.

## Métricas, preguntas abiertas y orden

### Cómo se sabe que funcionó

**Indicadores tempranos** (primera semana de uso)

- Agendas personales que las atiende quien las agendó: **≥ 90 %** de las que vencen dentro del horario de la sala. Hoy no se puede medir porque no hay listado; el propio C18 lo deja medible.
- Agendas que vencen sin que nadie las llame: **≤ 5 %**.
- Casos asignados por un supervisor que llegan al encuestador indicado: **100 %**. Cualquier otro valor es un error, no una métrica.
- Discados a mano a números cortos que terminan en fallo del tronco: sirve para decidir si el tronco uruguayo definitivo tiene que completarlos.

**Indicadores tardíos** (primer mes)

- Pedidos de descarga de grabaciones por semana y egreso en dólares: dice si hace falta poner un tope.
- Casos que vuelven al pool por desactivación de un encuestador: si crece, algo del proceso de alta y baja no se está usando bien.

### Preguntas abiertas

|  | Pregunta | Quién responde | ¿Bloquea? |
| --- | --- | --- | --- |
| **P-C17** | ¿El tronco completa números cortos y 0800 uruguayos? | Claude Code lo prueba antes de implementar R17.2 | No bloquea el diseño; sí la promesa a campo |
| **P-C17b** | Lista completa de números que nunca se discan, además del 911 | Equipos | Sí, antes de desplegar |
| **P-C18** | ¿«Fin del día de operación» es el cierre configurado del estudio o una hora fija de Equipos? | Equipos. Por defecto: el cierre del estudio | No |
| **P-C18b** | ¿El supervisor puede asignar un caso a un encuestador desconectado? | Equipos. Por defecto: sí, le llega cuando entra | No |
| **P-C19** | ¿Qué faltaba de desactivar, además de lo que ya existe? | Equipos. Por defecto: lo de esta sección | Sí, para no construir de más |
| **P-C20** | ¿Cuánto tiempo se guardan las grabaciones? (sigue abierta desde P-11) | Equipos | No para C20; sí para el costo del bucket |
| **P-C20b** | ¿Se entregan grabaciones a clientes? Si sí, ¿con qué consentimiento? | Equipos / legal | No bloquea el código |

### Depende de C11 a C16

C11 a C16 **no están implementados** (verificado en `eca28c4`, última migración 0016). Este pedido se implementa después, porque reutiliza:

- **C15 (filtros en todo listado)**: los listados de C18.5, C19.2, C19.3 y C20 usan ese mismo mecanismo. Si se hacen antes, se hacen dos veces.
- **C16 (deslogueo y ping de inactividad)**: el cierre de sesión de R19.1 y R19.3 es el mismo mecanismo.
- **C12 (propiedades de guía)**: el texto de formatos de carga de R17.7 sale de ahí.

Y al revés, C17 toca la regla de números que C12 usa al cargar: conviene que C12 ya esté hecho para que R17.7 encaje sin retrabajo.

### Orden sugerido

1. **C17** primero y solo: es chico, no depende de nada y desbloquea discados que hoy no se pueden hacer. Incluye probar el tronco (P-C17) temprano, porque el resultado puede cambiar lo que se le promete a un cliente.
2. **C19** después: es mayormente conectar cosas que ya existen y deja el terreno listo para las liberaciones automáticas de C18.
3. **C18**, el más grande: toca el asignador, que es el corazón del sistema. Conviene entregarlo en dos partes: primero reservas, prioridad y vencimiento (R18.1 a R18.3), que se puede verificar con los tests del asignador; después la pantalla del supervisor y el listado (R18.4 a R18.6).
4. **C20** al final: es independiente de los otros tres y se puede cortar si aprieta el tiempo, porque hoy se puede escuchar de a una.

Cada uno con su guía de despliegue en `docs/DESPLIEGUE - <nombre>.md` (regla 14). El único que corta llamadas al desplegarse es C18, por el cambio de `asignar_caso`: conviene fuera del horario de sala.
