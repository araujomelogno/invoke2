# Selección de casos y modos de discado — INVOKE 2

Dec 14, 2026 · @Equipos

> **Si este documento y el código discrepan, manda el código.** Este texto describe lo que hacen las funciones de la base y el discador en el commit y la migración de abajo; si alguien cambió una función después y no actualizó el documento, lo cierto es la función. `tests/test_doc_seleccion.py` falla si el documento nombra una función que ya no existe, pero no puede probar que lo que dice de ella siga siendo verdad.

| | |
| --- | --- |
| **Escrito contra** | commit `788a51f`, releído contra el commit `b59f285` (C24 a C33) y la corrección del pacer (DI-135) |
| **Última migración leída** | migración `0027` (`0027_puesto_disparo_notas_y_detalle.sql`) |
| **Cadena del asignador** | `0006` → `0010` → `0012` → `0013` → `0019` → `0021` → `0023` → `0024` → `0026` → `0029` |
| **Discador** | `invoke/dominio/pacer.py` (las cuentas) y `services/pacer/main.py` (el ciclo) |
| **Decisiones** | `docs/decisiones.md`: DI-09, DI-18, DI-24, DI-25, DI-96 a DI-135, P-23 |

Lo que está marcado **«desde la migración `0027`»** es de C25 y C26. Se escribió mientras la `0027` se implementaba y se releyó contra la migración ya escrita.

## Propósito

Este documento explica **por qué a un encuestador le llega el caso que le llega** y **cómo decide el sistema cuántas llamadas sacar**. Está escrito para dos lectores, en este orden: primero coordinación y supervisión, que tienen que entenderlo y poder explicárselo a un cliente; y al final de cada sección, en «Referencia técnica», quien va a tocar el código.

Existe porque el orden de selección es una **decisión metodológica**, no un detalle de implementación: qué proporción de frescos contra reintentos, cómo se aleatoriza la muestra, qué casos quedan afuera. Todo eso afecta la representatividad, y hasta acá estaba repartido en nueve migraciones que se reemplazan unas a otras con `CREATE OR REPLACE`.

### Vocabulario

| Palabra | Qué quiere decir acá |
| --- | --- |
| **Caso** | Una unidad de la muestra, con uno o más teléfonos |
| **Guía** | Un archivo de muestra cargado en un estudio. Un estudio puede tener varias |
| **Pool** | Los casos que no tienen dueño ni agenda vigente y están listos para llamarse |
| **Fresco** | Un caso que nunca tuvo un intento que cuente |
| **Reintento** | Un caso que ya tuvo al menos un intento |
| **Agenda general** | «Llamar a esta hora», para cualquier encuestador |
| **Reserva** | Un caso que es exclusivo de un encuestador: su propia agenda («Que la retome yo») o una asignación del supervisor |
| **Hard / soft** | La clase de la agenda (C23): hard es un compromiso de hora con la persona; soft, una preferencia. Una asignación del supervisor es siempre hard |
| **Pedido** | Cada vez que un puesto pide caso, o cada llamada que el discador decide sacar |

## 1. El orden de selección, paso por paso

Cuando un encuestador pide caso, el sistema hace siempre lo mismo, en este orden:

1. **Si ya tiene un caso abierto, le devuelve ese.** Pedir caso dos veces no da dos casos. Si el caso abierto es de otro estudio, no le da nada y le dice que lo clasifique primero.
2. **Vence las reservas que ya terminaron** (las que pasaron el cierre del día de operación), para que no ocupen lugar.
3. **Si el estudio llegó a su objetivo de completas, no entrega nada.**
4. **Mira qué cuotas de pool están llenas**, una sola vez para todo el pedido.
5. Recorre los **siete pasos**, y entrega el primer caso que encuentra:

| Paso | Qué casos entran | Entre ellos, primero |
| --- | --- | --- |
| **1** | **Hard reservada para mí**, con la ventana abierta ahora | La ventana que empezó antes |
| **2** | **Hard reservada para mí**, con la ventana ya pasada (mientras dure la reserva), o **asignada por el supervisor** sin agenda | La ventana que empezó antes; las sin agenda, al final |
| **3** | **Hard general**, con la ventana abierta ahora | La ventana que empezó antes |
| **4** | **Soft reservada para mí**, con la ventana abierta ahora | La ventana que empezó antes |
| **5** | **Soft reservada para mí**, con la ventana ya pasada (mientras dure la reserva) | La ventana que empezó antes |
| **6** | **Soft general**, con la ventana abierta ahora | La ventana que empezó antes |
| **7** | **El pool**: casos pendientes y agendas generales cuya ventana ya terminó | Sorteo de frescos o reintentos, guía de mayor prioridad, orden aleatorio fijo (secciones 3 y 4) |

Si en los siete pasos no hay nada, el puesto muestra «No hay casos disponibles en este momento».

La regla en una frase: **la clase manda; dentro de cada clase, lo mío antes que lo general; dentro de cada paso, la ventana que empezó antes.** De ahí salen las dos preguntas que siempre aparecen:

- **Una hard va antes que toda soft.** Siempre: los pasos 1 a 3 van antes que los 4 a 6.
- **Una reserva mía va antes que toda agenda general de su misma clase.** Una hard mía (pasos 1 y 2) gana a toda hard general (paso 3), y una soft mía (4 y 5) a toda soft general (6), aunque la general esté más cerca de su hora. Pero **entre clases manda la clase**: una hard general (paso 3) va antes que una soft reservada para mí (paso 4). El pedido C33 lo enuncia sin esa salvedad; el código, desde C23, la tiene.

Tres cosas que no hacen los pasos:

- **No adelantan una agenda.** Una reserva mía cuya ventana todavía no empezó no llega antes de tiempo, ni siquiera si es lo único que hay.
- **Una reserva propia espera el reintento; una del supervisor, no.** Si el caso tuvo un «no contesta» hace diez minutos, la reserva propia espera la regla de reintento; la asignación del supervisor sale igual (el supervisor decidió que se llame ya). Las dos respetan la ventana de la agenda si la hay.
- **Ninguna mira la guía ni el azar.** La prioridad de las guías y el orden aleatorio solo cuentan en el paso 7.

> **El pedido C23 y el código discrepan en los pasos 2 y 3.** La tabla del pedido C23 pone la *hard general* antes de la *hard reservada mía con la ventana pasada*. El texto del mismo pedido y su criterio de aceptación dicen lo contrario, y así se implementó (DI-119). Está anotado como pregunta abierta (**P-23** en `docs/decisiones.md`). **Manda el código**: hoy la reservada mía pasada (paso 2) va antes que la hard general (paso 3). Si coordinación confirma que la intención era la tabla, es cambiar dos números en una migración nueva.

```mermaid
flowchart TD
  A["Pide caso"] --> B{"¿Ya tiene un caso abierto?"}
  B -->|"sí, de este estudio"| B1["Le devuelve ese"]
  B -->|"sí, de otro estudio"| B2["Error: clasificalo primero"]
  B -->|no| C["Vence reservas terminadas"]
  C --> D{"¿Estudio completo?"}
  D -->|sí| Z["Sin caso"]
  D -->|no| E["Calcula cuotas de pool llenas"]
  E --> P1{"1. ¿Hard mía en ventana?"}
  P1 -->|sí| OK["caso_asignado con su paso"]
  P1 -->|no| P2{"2. ¿Hard mía pasada o del supervisor?"}
  P2 -->|sí| OK
  P2 -->|no| P3{"3. ¿Hard general en ventana?"}
  P3 -->|sí| OK
  P3 -->|no| P4{"4. ¿Soft mía en ventana?"}
  P4 -->|sí| OK
  P4 -->|no| P5{"5. ¿Soft mía pasada?"}
  P5 -->|sí| OK
  P5 -->|no| P6{"6. ¿Soft general en ventana?"}
  P6 -->|sí| OK
  P6 -->|no| P7["7. Pool: sortea frescos o reintentos"]
  P7 --> G{"¿Hay caso en la población sorteada?"}
  G -->|sí| OK
  G -->|no| H{"¿Y en la otra?"}
  H -->|sí| OK
  H -->|no| Z
```

### Qué pasa cuando dos encuestadores piden caso al mismo tiempo

Nunca reciben el mismo caso, y ninguno espera al otro. Cada paso toma el caso con un candado de base de datos que dice «si este caso lo está tomando otro, salteálo y seguí con el próximo» (`FOR UPDATE SKIP LOCKED`). Si Ana y Beto piden en el mismo instante y los dos califican para el mismo caso, el primero que llega a la fila se lo lleva; el otro no se queda esperando: recibe el siguiente en el mismo orden. Cuando la transacción de Ana termina, el caso ya figura como suyo y deja de calificar para cualquier otro pedido.

Además, la base tiene dos seguros que no dependen del asignador: un encuestador no puede tener más de un caso abierto, y un disparador rechaza entregar (o llamar) un caso reservado para otro, venga por el camino que venga.

El discador usa el mismo candado: si el pacer está reservando casos para sacar llamadas mientras un puesto pide caso, tampoco se pisan.

### En power y predictivo

En esos modos el pool lo disca el discador, no el encuestador. Por eso el paso 7 del asignador, en power y predictivo, **solo entrega casos con un abandono previo** (que no se vuelven a discar en automático, por regla del diccionario), y los pasos 1 a 6 llegan **como en preview**: el encuestador ve la ficha y llama él. El discador, al revés, nunca toma reservas, agendas en ventana ni abandonadas previas.

### Referencia técnica

- **Función:** `invoke.asignar_caso(participante, estudio)`, versión vigente en la migración `0029` (reemplaza a las de `0006`, `0010`, `0012`, `0023`, `0024` y `0026`, que no se editan). La `0029` (C56) solo agrega una condición antes de elegir: el participante tiene que estar asignado al estudio (`invoke.participante_habilitado`; el supervisor, el administrador y un participante que no es un usuario no lo necesitan). Los pasos son los de la `0026`.
- Los pasos 1 a 6 son **una sola consulta** que calcula el número de paso con un `CASE` (`reserva_clase`, `agenda_clase` y si la ventana está abierta) y ordena por `paso, agenda_desde NULLS LAST, caso_id`, con `LIMIT 1 FOR UPDATE OF ce SKIP LOCKED`. El paso 7 es `invoke.pedir_al_pool` (sección 3).
- El hecho `caso_asignado` lleva en `datos` el `paso` (1 a 7), el `modo`, la `clase` y `reserva`; los del paso 7 llevan además `poblacion` y `sorteo`.
- Antes de elegir: `invoke.vencer_reservas(estudio)` (`0023`), `invoke.estudio_completo(estudio)` (`0006`) e `invoke.cuotas_pool_llenas(estudio)` (`0019`).
- `ignorar_agendados` (en `invoke.estudio`) saltea los pasos 3 y 6, no las reservas.
- Exclusividad en la base: índice único sobre `invoke.caso_estado (asignado_a)` (`0004`) y el disparador `invoke.tg_evento_validar_exclusividad` (`0023`).
- Decisiones: DI-99, DI-102, DI-114, DI-119, P-23.

## 2. Los filtros que recortan antes del orden

Antes de ordenar, el sistema saca del conjunto los casos que no pueden salir. Ojo: **no todos los filtros valen en todos los pasos**. Esta es la tabla completa.

| Filtro | Qué lo saca | En los pasos 1 a 6 | En el pool (paso 7) | Efecto |
| --- | --- | --- | --- | --- |
| **Estudio no activo** | Estudio en borrador, pausado o cerrado | Sí | Sí | El pedido falla con «el estudio no está activo» |
| **Estudio completo** | Llegó a `objetivo_completas` | Sí | Sí | No se entrega nada, ni por el discador |
| **Caso inactivo** | Un sustituto que todavía no se activó (solo se discan los activos) | Sí | Sí | No sale hasta que se active |
| **Ya asignado o en llamada** | El caso lo tiene otro encuestador o el discador lo está llamando | Sí | Sí | Nunca sale hasta que se libere |
| **Cerrado** | Disposición final o tope de intentos alcanzado | Sí | Sí | Nunca sale |
| **Reservado para otro** | Reserva vigente de otro encuestador | Sí | Sí | Solo le llega a su dueño |
| **`disponible_desde` futuro** | Espera de reintento («no contesta», «ocupado»…) o empuje de «teléfono no discable» | Sí, salvo una asignación del supervisor | Sí | Vuelve solo cuando se cumple la espera |
| **Ventana de agenda** | Agenda cuya ventana todavía no empezó | Sí | Sí (la agenda en ventana no está en el pool) | No se adelanta; cuando termina la ventana, una general pasa al pool |
| **Guía desactivada** | La guía del caso está apagada | Sí | Sí | No sale; la reserva sobrevive y vuelve si se reactiva |
| **Cuota de pool llena** (C21) | El caso cae en una cuota de momento «pool» que ya se llenó | Sí, desde `0026` | Sí | No sale mientras la cuota esté llena; la reserva se conserva |
| **Sin teléfono discable** | Ningún teléfono de un tipo que se pueda discar | **No** (ver abajo) | Sí | El pool no lo entrega |
| **Número en lista negra** | «No volver a llamar» | **No** (ver abajo) | Sí, teléfono por teléfono | El teléfono no cuenta; si era el único, el caso no sale del pool |
| **Número prohibido** (C17) | Emergencias y los que agregó la administración | **No** (ver abajo) | Sí, teléfono por teléfono | Igual que la lista negra; la base además impide discarlo por cualquier camino |
| **Tipo que el discador no disca** | Un caso que solo tiene un 0800, un 0900 o un número corto | No aplica | Solo para el discador | Sale para un puesto, nunca para el pacer |
| **Abandono previo** | El caso tuvo una llamada abandonada | No aplica | En power y predictivo, el discador no lo toma; el puesto lo recibe en preview | Nunca se vuelve a discar en automático |

**El hueco de los teléfonos en los pasos 1 a 6.** El asignador no mira los teléfonos en las reservas y las agendas: un caso agendado cuyo único número entró después en la lista negra llega igual al encuestador, y hoy la única salida es que él lo devuelva con «teléfono no discable». La asignación del supervisor sí lo controla al reservar (la base rechaza reservar un caso sin teléfono que se pueda llamar), pero no después.

**Desde la migración `0027` (C26)**, ese hueco lo cierra el sistema: cuando a un encuestador se le asigna un caso del que no se puede discar nada (`invoke.telefono_a_discar` no devuelve ningún teléfono: lista negra, prohibido o de ningún tipo), la función `invoke.liberar_no_discable(caso, participante)` lo libera con motivo `telefono_no_discable` y autor `sistema`: el caso se corre cuatro horas (`invoke.espera_no_discable()`, también si estaba agendado), queda en la lista de la coordinación, pierde la reserva si la tenía, y la API le pide el siguiente caso al encuestador. No es un intento.

### Referencia técnica

- Pasos 1 a 6: el `WHERE` de `invoke.asignar_caso` (`0026`) — `activo`, `asignado_a IS NULL`, estado, reserva y ventana, `disponible_desde` (salvo `reserva_origen = 'supervisor'`), `JOIN` con la guía activa y `NOT invoke.caso_excluido_por_cuota(caso, llenas)`.
- Pool: `invoke.tomar_del_pool` (`0023`, que reemplaza a la de `0021`): los mismos filtros más `reservado_para IS NULL`, `invoke.caso_tiene_telefono(caso, pacer)` (`0021`: tipo de número, lista negra y prohibidos) y la población. `invoke.pool_elegible` (`0023`) es la misma definición en forma de consulta, para mirar el pool; el asignador y el pacer no la usan.
- Cuotas: `invoke.cuotas_pool_llenas` y `invoke.caso_excluido_por_cuota` (`0019`); el nombre de la cuota que excluye, `invoke.cuota_que_excluye` (`0026`).
- Estudio completo: `invoke.estudio_completo` (`0006`), sobre la vista `invoke.caso_completo`.
- Teléfono no discable: `invoke.espera_no_discable()` y la lista `invoke.casos_no_discables` (`0017`); desde la `0027`, `invoke.liberar_no_discable`.
- Decisiones: DI-44, DI-87, DI-88, DI-97, DI-103, DI-114, DI-115.

## 3. El azar: qué se sortea y cuándo

Esta es la parte que más se malentiende. Hay **dos** cosas distintas, y solo una es un sorteo en vivo.

### El orden de la muestra se sortea una sola vez, al cargar la guía

- Al cargar una guía, el sistema sortea una **semilla** (un número grande) o usa la que escribió el administrador. La semilla queda guardada en la guía y en el hecho **`muestra_cargada`**, junto con el resumen de la carga.
- Cada caso recibe un **número de orden** que sale de mezclar la semilla con la fila del archivo de la que vino el caso (la fila 1 es el encabezado, así que el primer caso es la fila 2). La mezcla es un hash MD5: `md5(semilla, posición)`. El resultado parece al azar, pero depende solo de esos dos números.
- **Ese orden no cambia nunca.** Un disparador de la base rechaza cualquier intento de modificarlo después de que el caso nació.
- **La misma guía con la misma semilla da exactamente el mismo orden.** El recorrido de una muestra es reproducible y auditable: con la semilla del hecho `muestra_cargada` cualquiera puede recalcular en qué orden se iban a ofrecer los casos.

Dentro de una guía, el pool entrega siempre el caso disponible con el número de orden más bajo. Es un orden aleatorio fijo, no un `rand()` en cada pedido como hacía el sistema anterior.

### Lo único que se sortea en vivo: frescos o reintentos

En **cada pedido al pool** —cada vez que un puesto llega al paso 7, y cada llamada que el discador decide sacar— el sistema tira una moneda cargada: con probabilidad `proporcion_frescos` (0,5 por defecto) busca entre los **frescos**; si no, entre los **reintentos**. Si la población que salió está vacía, usa la otra: nadie se queda sin caso porque «su mitad» se agotó.

No es un cupo: con 0,5, en 100 pedidos pueden salir 46 frescos y 54 reintentos. La consola muestra el reparto efectivo del día al lado del configurado; si se alejan mucho, una de las dos poblaciones se está agotando. Cada entrega deja en su hecho qué salió en el sorteo (`sorteo`) y de qué población vino el caso (`poblacion`), así que el reparto se audita sobre el log.

Este sorteo **no es reproducible** (no tiene semilla): lo que se puede auditar es su resultado, que queda escrito.

### Por qué con pocos casos el orden «no parece aleatorio»

Porque con pocos casos es muy probable que el azar coincida con el orden del archivo. Con tres casos hay seis órdenes posibles (3 × 2 × 1 = 6) y uno solo de ellos es el del archivo: **una chance en seis** (17 %) de que la permutación sorteada sea justo 1, 2, 3. Y una chance en tres de que el primero del archivo salga primero. Quien prueba un estudio con tres casos y los ve salir en orden no encontró un defecto: le tocó la sexta parte. Con cinco casos la chance baja a una en 120; con cien, es despreciable.

### Referencia técnica

- Semilla: columna `semilla` de `invoke.guia` (`0010`); la sortea `invoke/servicios/muestra.py::cargar_guia` (52 bits al azar si no viene una) y la escribe en el hecho `muestra_cargada`.
- Orden: `invoke.orden_determinista(semilla, posición)` (`0010`) = los primeros 13 dígitos hexadecimales de `md5('semilla:posición')`, divididos por 2⁵², un número en [0, 1). Lo calcula el disparador `invoke.tg_caso_orden` al insertar (sin posición, usa el id del caso); `invoke.tg_caso_orden_fijo` impide cambiarlo.
- El pool lee el orden del índice `caso_pool_idx (estudio_id, guia_id, orden_aleatorio)`, sin ordenar (DI-25).
- Sorteo de población: `invoke.pedir_al_pool` (`0021`): `random() < proporcion_frescos`; si no hay caso, la otra población. Fresco es `caso_estado.intentos = 0`. Reparto: `invoke.reparto_frescos` (`0010`).
- Decisiones: DI-24, DI-25, H1 y H3.

## 4. La prioridad entre guías

Cuando un estudio tiene varias guías, el pool las recorre **de mayor a menor `prioridad`** (a igual prioridad, la que se cargó primero) y **toma de la primera guía que tenga un caso**; recién cuando esa guía no tiene ninguno disponible pasa a la siguiente. Dentro de cada guía, el orden aleatorio fijo de la sección 3.

Dos precisiones que el pedido C33 no hace y el código sí:

- **«Agotada» quiere decir «agotada en la población sorteada».** El sorteo de frescos o reintentos va **antes** que la guía. Si la guía A (prioridad 10) solo tiene reintentos disponibles y la guía B (prioridad 5) tiene frescos, un pedido al que le tocó «fresco» sale de B, aunque A todavía tenga casos. Las guías no se mezclan dentro de una población, pero sí se alternan a través del sorteo.
- **«Agotada» también quiere decir «sin casos disponibles ahora».** Si los casos de A están esperando el reintento, A no tiene nada para dar en este momento y se pasa a B; cuando se cumpla la espera, A vuelve a tener prioridad.

La prioridad de la guía **solo cuenta en el pool**. Las reservas y las agendas (pasos 1 a 6) no la miran.

### Referencia técnica

- `invoke.tomar_del_pool` (`0023`): un `FOR` sobre las guías activas `ORDER BY prioridad DESC, id`; para cada una, la consulta de la población pedida `ORDER BY orden_aleatorio LIMIT ... FOR UPDATE OF ce SKIP LOCKED`; corta cuando juntó lo que pidió. `invoke.pedir_al_pool` (`0021`) la llama con la población sorteada y, si no hay nada, con la otra.
- La prioridad es la columna `prioridad` de `invoke.guia` (`0003`).
- Decisiones: DI-09, DI-25.

## 5. Los cinco modos de discado

De menos a más agresivo. El modo es del estudio y lo elige la administración.

| | Modo | Quién origina la llamada | Cuándo el caso es del encuestador | ¿Puede haber abandono? | Lo gobiernan |
| --- | --- | --- | --- | --- | --- |
| 1 | **Manual** | El encuestador, marcando en el teclado (o tocando **Llamar** en un caso que pidió) | Si pide caso, desde que lo pide; si marca un número que no está en la muestra, desde que lo clasifica | No | `modo_discado = 'manual'`; casos fuera de marco (`fuera_marco_habilitado`) |
| 2 | **Preview** | El sistema, cuando el encuestador toca **Llamar** | Desde que lo pide: ve la ficha antes de llamar | No | `modo_discado = 'preview'` |
| 3 | **Preview con disparo automático** (desde la migración `0027`) | El sistema, solo, en cuanto el caso se asigna | Desde que se le asigna; la llamada ya está saliendo | No | `modo_discado = 'preview'` y `disparo_automatico` |
| 4 | **Power** | El discador, antes de que haya encuestador libre para esa llamada | Recién cuando la persona atiende | **Sí** | `modo_discado = 'power'`, `n_inicial`, `n_maximo`, `ajuste_automatico` |
| 5 | **Predictivo** | El discador, igual que power | Igual que power | **Sí**, controlado | Lo de power más `abandono_objetivo`, `ventana_abandono_min`, `min_agentes_predictivo` |

En los cinco, **qué caso** sale lo decide la sección 1: en los modos 1 a 3 el asignador completo; en los 4 y 5, el discador pide al pool (paso 7) y las reservas, agendas y abandonadas previas le llegan al encuestador como en preview.

### 1. Manual

El encuestador marca. Puede pedir un caso de la muestra (le llega igual que en preview) o marcar un número que no está: antes de llamar, el sistema le pregunta quién es (otro teléfono del caso, un derivado, un reemplazo o una llamada administrativa; ver `docs/Política de casos fuera de marco — INVOKE 2.md`). Las llamadas administrativas solo existen en este modo. Una llamada siempre tiene encuestador del otro lado, así que no hay abandono.

### 2. Preview

Le llega el caso con la ficha y el historial; el encuestador elige el teléfono y toca **Llamar**. El sistema origina la llamada desde su puesto. Si el caso no le sirve y el estudio lo permite, lo devuelve a la cola (desde la migración `0027`, eso depende de `permite_devolver`; con el parámetro apagado el botón no está y la API rechaza el salteo común).

### 3. Preview con disparo automático (desde la migración `0027`)

Igual que preview, pero **sin el clic**: en cuanto el caso queda asignado, la API origina la llamada sola, al teléfono que elige `invoke.telefono_a_discar`: desde la migración `0050` (C105), el principal del caso o, si no se puede discar (lista negra, prohibido, tipo que el estudio no disca), el primer secundario discable (`invoke.telefonos_discables`, que ordena el principal primero y los secundarios por orden). Antes de la `0050` era el menos llamado del caso y, a igualdad, el primero de la carga. Vale para todo lo que llega por el asignador: pool, reserva propia, asignación del supervisor, agenda general y agenda vencida. Es **una llamada por encuestador**: nunca hay una llamada sin alguien que la atienda, así que no hay abandono. No es un quinto valor de `modo_discado` (sigue habiendo cuatro): es un campo aparte de `invoke.estudio`, `disparo_automatico`, que la base solo deja encender si el modo es `preview`. No toca el discador. Si no se puede discar (audio desconectado, ningún teléfono discable), no sale; en el segundo caso, el sistema libera el caso con `invoke.liberar_no_discable` y entrega el siguiente.

### 4. Power

El discador (`pacer`) se despierta cada 2 segundos y, para cada estudio activo en power, hace la cuenta:

```text
objetivo   = piso(disponibles × n)
a_originar = objetivo − en_curso        (si da negativo, cero)
a_originar = mínimo(a_originar, tope − en curso en todo INVOKE)   (C90, si da negativo, cero)
```

- **`disponibles`**: encuestadores **con el audio del puesto conectado y sin caso**, en estado «disponible» (no en pausa) y con latido en los últimos 90 segundos. Un encuestador que está mirando un caso en preview, clasificando o en pausa no cuenta.
- **`en_curso`**: llamadas que sacó el discador y que todavía están timbrando (ni atendidas, ni terminadas, ni descartadas, de los últimos 2 minutos).
- **`n`**: cuántas llamadas por encuestador disponible.
- **`tope`** (C90): `max_llamadas_simultaneas` de `invoke.parametro_global`, los canales del tronco. Lo que está en curso en todo el sistema lo cuenta `invoke.llamadas_en_curso` (de todos los estudios y también el discado manual, sin las huérfanas de más de `umbral_huerfanas_min`). La base lo hace cumplir de todos modos en cada originación: el pacer descuenta antes para no chocar contra ella.

**De dónde sale `n`:**

- Con **`ajuste_automatico` encendido** (el valor por defecto): `n = 1 / tasa de contacto` de la franja horaria actual, acotado entre 1 y `n_maximo`. La tasa de contacto es la proporción de llamadas con disposición, en esa franja y en los últimos 14 días, en las que atendió una persona (contestó, o fue un abandono). Desde la migración `0053` (C108) solo entran las llamadas cuya disposición cuenta como intento: una 33 Falla de red telefónica no baja la tasa, así que una caída del tronco no hace subir N. Si hay menos de 30 llamadas para calcularla, se usa `n_inicial`.
- Con **`ajuste_automatico` apagado**: `n` fijo. Es el último valor que fijó el supervisor con **Fijar N** en la consola, o `n_inicial` si nadie fijó ninguno. (El pedido C33 dice «`n_inicial` fijo»; el código prefiere el valor fijado a mano si existe.)
- Valores por defecto: **`n_inicial` = 1,5** y **`n_maximo` = 3,0**. `n` se redondea a dos decimales.

Cuando alguien atiende, el detector de contestador decide si es una persona; si lo es, la llamada pasa al encuestador disponible que **lleva más tiempo esperando**. Si en ese momento no hay ninguno libre, la persona oye el mensaje de disculpas y la llamada queda **abandonada**: el caso no se vuelve a discar en automático y le llega más tarde a un encuestador en preview. Si la sala se vacía (todos en pausa) con llamadas todavía timbrando, el discador las corta antes de que atiendan: son **descartadas**, no son intento ni abandono.

Power **no mira el abandono**: si el abandono sube, `n` no baja solo. Lo baja el supervisor (**Fijar N**) o se pasa a predictivo.

### 5. Predictivo

Lo mismo que power, más un **lazo de control** que ajusta `n` contra el **abandono real** de la ventana deslizante (los últimos `ventana_abandono_min` minutos, 30 por defecto). El abandono real es (abandonadas + falsos positivos del detector de contestador) sobre (abandonadas + conectadas + falsos positivos).

En cada ciclo:

1. **Con menos de `min_agentes_predictivo` disponibles (8 por defecto), cae a power**: usa el `n` de power y el lazo no actúa. Con pocos encuestadores, el azar de quién atiende pesa demasiado para controlarlo.
2. **Con menos de 20 conexiones en la ventana, mantiene `n`**: no hay muestra para medir el abandono.
3. **Si el abandono real supera `abandono_objetivo` (3 % por defecto), baja rápido: `n × 0,75`.**
4. **Si no, y hay encuestadores disponibles esperando en promedio más de 15 segundos, sube lento: `n + 0,05`.**
5. Si no, mantiene.

Siempre acotado entre 1 y `n_maximo`. La asimetría es deliberada: un abandono quema un caso para siempre; un encuestador esperando es tiempo que se recupera.

**El ritmo.** El lazo parte del `n` vigente guardado (si no hay ninguno, del `n` de power). Cada ajuste se guarda como `n` vigente, con un hecho `pacer_ajuste`, **como mucho uno por minuto** y solo si cambia al menos 0,05, o si llega a un extremo (1 o `n_maximo`). El cambio se cuenta en centésimas, como lo guarda la base. Entre un ajuste guardado y el siguiente, el discador ya trabaja con el escalón siguiente al guardado: lo que origina va un paso adelante de lo que muestra la consola.

**Tres cosas del código que conviene saber**, porque cambian lo que se ve en la sala:

- **Con `ajuste_automatico` apagado, el lazo no acumula.** El ajuste no se guarda, así que cada ciclo calcula un solo escalón desde el `n` fijo (fijo × 0,75 si hay abandono, fijo + 0,05 si hay ocio) y nunca baja más.
- **Cuando cae a power, pisa la memoria del lazo.** El `n` de power (1 / contacto) se guarda como vigente, y al volver a predictivo el lazo arranca de ahí.
- **Hasta DI-135, la subida se trababa.** El umbral de «cambia al menos 0,05» se comparaba con números de punto flotante. Para dos de cada tres valores (por ejemplo, de 1,10 a 1,15) la diferencia daba 0,0499… y el ajuste no se guardaba. El vigente quedaba en 1,10 y el lazo no subía más de ahí. Desde DI-135 la comparación es en centésimas enteras (`cambio_significativo`), y cada escalón se guarda. Bajar nunca tuvo este problema.

```mermaid
flowchart TD
  A["Cada 2 s, estudio en predictivo"] --> B{"¿Disponibles menor que min_agentes_predictivo?"}
  B -->|sí| PW["Trabaja como power: n = 1 / contacto"]
  B -->|no| C{"¿20 conexiones o más en la ventana?"}
  C -->|no| M["Mantiene n"]
  C -->|sí| D{"¿Abandono real mayor que el objetivo?"}
  D -->|sí| BA["Baja rápido: n × 0,75"]
  D -->|no| E{"¿Disponibles esperando más de 15 s?"}
  E -->|sí| SU["Sube lento: n + 0,05"]
  E -->|no| M
  BA --> AC["Acota entre 1 y n_maximo"]
  SU --> AC
  M --> AC
  PW --> AC
  AC --> O["a_originar = piso(disponibles × n) − en_curso"]
  O --> G{"¿Pasó un minuto desde el último ajuste y cambió 0,05 o más, o llegó a un extremo?"}
  G -->|sí| GU["Guarda n vigente y pacer_ajuste"]
  G -->|no| FIN["Sigue con el n guardado"]
```

### La cadena de discado automático (C105, desde la migración `0050`)

Con el parámetro del estudio **«Llamar automáticamente a los teléfonos secundarios»** (`invoke.estudio.llamar_secundarios`) prendido, en preview con disparo automático, power y predictivo, un caso cuyo principal no responde se llama enseguida por sus secundarios, en su orden, **en la misma asignación**:

- Sigue con las disposiciones 3 Ocupado, 6 No contesta, 7 Fuera de servicio, 8 Desconectado, 9 Contestador verificado, 31 Contestador detectado y, desde la `0053` (C108, R108.4), 33 Falla de red telefónica (`invoke.disposiciones_de_eslabon()`), siempre que sean reintentables en el diccionario del estudio. Cualquier otra corta la cadena y el caso sigue su flujo normal.
- Cada llamada es un intento, salvo una 33 (no cuenta como intento, DI-280): cuenta para el tope por caso, y si el tope se alcanza a mitad de la cadena el caso se cierra por tope. A mitad de la cadena no se miran el tope por disposición ni el de franjas, y el caso no se reprograma.
- Si la cadena termina sin éxito, el caso se reprograma con la **regla de la disposición del principal**: su espera (contada desde la última llamada), su ventana y su tope por disposición.
- El próximo número es el primer teléfono discable (`invoke.telefonos_discables`) que la cadena todavía no llamó (`invoke.siguiente_eslabon`): un secundario en la lista negra, prohibido o de un tipo que no se disca se saltea. Una llamada que el pacer descartó no cuenta: se vuelve a discar.
- El parámetro se lee solo al empezar la cadena: cambiarlo rige desde la próxima asignación.
- La cadena vive dentro de su asignación: si el caso se libera (el encuestador lo devuelve o cierra la sesión) o se vuelve a asignar, la cadena termina. Esa liberación se reprograma con la regla del principal, desde su disposición; la asignación siguiente empieza por el principal.
- De a una llamada por caso: el pacer no origina el eslabón siguiente mientras la llamada anterior siga abierta (`invoke.caso_con_llamada_abierta`).

Todo queda en los hechos (regla 2). El disparador `evento_validar_telefono_eslabon` (`invoke.tg_evento_eslabon`) marca cada `llamada_originada` de encuesta con `rol_telefono` (principal o secundario) y, si es automática, con `eslabon` {raiz, n, por}; y cada `disposicion_telefono` de una llamada con eslabón con `eslabon` {raiz, n, por, sigue, regla}. La cadena está abierta (`invoke.eslabon_abierto(caso)`) si la última disposición dice que sigue y después no salió otra llamada (salvo descartadas) ni hubo una liberación o una asignación. Con una cadena abierta, `invoke.telefono_a_discar` devuelve el próximo número, y una llamada automática a otro número se rechaza; si quien origina no puede discar el número que toca (el pacer y un tipo que no disca), vuelve al principal efectivo y la llamada empieza una cadena nueva. El núcleo de la proyección (`invoke.aplicar_evento_caso_0004`, rehecho en la `0050`) aplica `sigue` (no reprograma; en preview con disparo automático el caso sigue asignado al encuestador; con el pacer vuelve sin participante) y `regla`, y `invoke.recalculo_objetivos` (C100) repite esa decisión: con la misma configuración, un recálculo no mueve un caso de una cadena.

Quién origina el eslabón siguiente:

- **Power y predictivo**: el pacer, en una primera vuelta de `invoke.reservar_casos_pacer` antes del pool: `invoke.eslabones_pendientes(estudio, cantidad)` (cadenas del pacer de la última media hora, casos libres, `SKIP LOCKED`). Va dentro del presupuesto del ciclo y del tope global (C90); un rechazo se cuenta y la cadena espera a la vuelta siguiente. Esas llamadas no llevan `poblacion` ni `sorteo`: no son entregas del pool. Una cadena más vieja la retoma el pool, y `telefono_a_discar` sigue por el número que toca.
- **Preview con disparo automático**: el puesto. Si la disposición la pone el encuestador (9 u 8), `finalizar` no suelta el caso y dispara al siguiente número en la misma respuesta (si la línea todavía está abierta, el puesto la corta y vuelve a pedir el disparo cuando termina). Si la pone el sistema, el puesto ve la cadena abierta en la ficha (`eslabon`) y pide el disparo (`POST /api/estacion/casos/{id}/disparar`).

**«Llamar a otro número» (C105, R105.4, desde la `0050`).** Con el caso en la pantalla y la llamada terminada, en cualquier modo, el encuestador llama a otro teléfono discable del caso (`invoke.otros_telefonos(caso, llamada)`: todos los de `telefonos_discables` menos el de la última llamada; ninguno si el caso llegó al tope de intentos). Es una llamada del encuestador, nunca un eslabón de la cadena, y cuenta como intento. Si el caso tenía una entrevista abierta con él (`invoke.entrevista_abierta(caso, participante)`), el mismo disparador marca la llamada con `retoma`; al contestar, la entrevista sigue en ella. Si no contesta, la disposición lleva `retener` y el núcleo deja el caso asignado al encuestador sin reprogramarlo ni cerrarlo por tope (`recalculo_objetivos` tampoco lo mueve): la entrevista se cierra con Agendar, Interrumpir o Terminar. El tope igual vale: con el caso en el tope, el disparador rechaza otra llamada que retomaría la entrevista, también desde el «Llamar» de la ficha (DI-275). Decisión: DI-262.

### Cuándo sale la llamada y cuándo aparece el encuestador

```mermaid
sequenceDiagram
  participant E as Encuestador
  participant S as Sistema
  participant P as Persona
  rect rgb(235, 242, 250)
    Note over E,P: Preview (y manual)
    E->>S: Pide caso
    S-->>E: Ficha en pantalla
    Note over E: Lee la ficha
    E->>S: Toca Llamar
    S->>P: Llamada (el encuestador oye el tono)
    P-->>E: Atiende y habla con el encuestador
  end
  rect rgb(238, 248, 238)
    Note over E,P: Preview con disparo automático (desde la 0027)
    E->>S: Pide caso
    S-->>E: Ficha en pantalla
    S->>P: Llamada al instante, sin clic
    P-->>E: Atiende y habla con el encuestador
  end
  rect rgb(250, 240, 232)
    Note over E,P: Power y predictivo
    Note over E: Disponible, sin caso
    S->>P: n llamadas por cada disponible
    P-->>S: Atiende una persona
    S-->>E: Llamada conectada y ficha a la vez
    Note over S,P: Si nadie está libre: abandono y mensaje de disculpas
  end
```

### Referencia técnica

- Manual y preview: `invoke/servicios/estacion.py::llamar` inserta `llamada_originada` con el participante y encola `originar` en `invoke.comando_telefonia`; `services/ari` es el único que habla con Asterisk.
- Disparo automático y salteo (desde la migración `0027`): columnas `disparo_automatico` y `permite_devolver` de `invoke.estudio`; el teléfono, `invoke.telefono_a_discar(caso)` (`0050`: el principal efectivo, sobre `invoke.telefonos_discables(caso)`); el caso no discable, `invoke.liberar_no_discable(caso, participante)`.
- Power y predictivo: `invoke/dominio/pacer.py` — `decidir` (la cuenta, con `math.floor(disponibles × n + 1e-9)` y `max(0, ...)`), `n_power`, `ajustar_predictivo`, `acotar` (entre `N_MINIMO = 1.0` y `n_maximo`, redondeo a 2 decimales), `cambio_significativo` (en centésimas, con `UMBRAL_CAMBIO = 0.05`), `BAJADA = 0.25`, `SUBIDA = 0.05`, `MUESTRA_MINIMA_CONTACTO = 30`, `CONEXIONES_MINIMAS_LAZO = 20`, umbral de ocio de 15 s.
- El ciclo: `services/pacer/main.py` — `observar` (disponibles con `invoke.participante_vivo`, en curso, `invoke.tasa_contacto_observada` de 14 días, desde la `0053` sin las disposiciones que no cuentan como intento y `invoke.tasa_abandono` de la ventana), `parametros` (con ajuste apagado, `n_vigente` o `n_inicial`), `ciclo_estudio` (guarda `n_vigente` y `pacer_ajuste` si `cambio_significativo` y pasaron 60 s). Intervalo: `PACER_INTERVALO_S`, 2 s por defecto.
- Reserva de casos del discador: `invoke.reservar_casos_pacer(estudio, cantidad)` (`0022`, que reemplaza a las de `0010`, `0013` y `0021`): un `invoke.pedir_al_pool` por llamada, sin abandonadas previas y solo con tipos que el pacer disca, y `invoke.telefono_a_discar(caso, true)` (desde la `0050`, el principal efectivo entre los números que el pacer disca). Desde la `0050`, antes del pool, los eslabones de las cadenas abiertas (`invoke.eslabones_pendientes`).
- La cadena de discado automático (`0050`): `invoke.disposiciones_de_eslabon`, `invoke.siguiente_eslabon`, `invoke.eslabon_abierto`, `invoke.eslabones_pendientes`, el disparador `invoke.tg_evento_eslabon`, `invoke.aplicar_evento_caso_0004` y `invoke.recalculo_objetivos`; en la estación, `finalizar` y `disparar`. Decisiones: DI-260, DI-261. La `0053` (C108) rehace `disposiciones_de_eslabon` (suma la 33), `aplicar_evento_caso_0004` y `recalculo_objetivos` (la 33 suma a su contador por disposición y no a los intentos del caso; el cierre por tope por caso mira solo las que cuentan como intento): DI-280.
- «Llamar a otro número» (`0050`): `invoke.otros_telefonos`, `invoke.entrevista_abierta`, las marcas `retoma` y `retener` del mismo disparador y la rama de `retener` en `invoke.aplicar_evento_caso_0004`; en la estación, `llamar` con `otro_numero`, `calificar_llamada` y `finalizar`. Decisión: DI-262.
- Entrega de la atendida: `invoke.tomar_participante_para(llamada, sin_latido)` (`0020`): el disponible con audio, sin caso y con latido que espera hace más, con `SKIP LOCKED`.
- Parámetros y valores por defecto: `invoke.estudio` en `0003` (`n_inicial` 1,5; `n_maximo` 3,0; `abandono_objetivo` 0,03; `ajuste_automatico` encendido; `ventana_abandono_min` 30; `min_agentes_predictivo` 8) y `proporcion_frescos` 0,5 en `0010`.
- Decisiones: DI-05, DI-17, DI-18, DI-73, DI-74, DI-100.

## 6. Ejemplos trabajados

Casos concretos, para seguir con lápiz. Los números salen de las funciones de las secciones anteriores.

### Ejemplo 1 — Una guía de 5 casos: el orden es fijo y reproducible

Se carga una guía con cinco casos (filas 2 a 6 del archivo) y la semilla **20261214**. El orden de cada caso es `orden_determinista(20261214, fila)`:

| Caso (fila del archivo) | Orden | Sale en el lugar |
| --- | --- | --- |
| 1 (fila 2) | 0,5838 | 3.º |
| 2 (fila 3) | 0,5433 | 2.º |
| 3 (fila 4) | 0,6462 | 4.º |
| 4 (fila 5) | 0,0140 | **1.º** |
| 5 (fila 6) | 0,8058 | 5.º |

Si todos son frescos y están disponibles, el pool los entrega en el orden **4, 2, 1, 3, 5**. Si mañana alguien carga el mismo archivo con la misma semilla en otro estudio, el orden es el mismo; con otra semilla (por ejemplo 777) da otro (1, 5, 3, 2, 4), y también es fijo. Lo único que puede alterar el recorrido es el sorteo de frescos y reintentos: cuando el caso 4 tuvo un «no contesta», pasa a reintentos, y el próximo pedido al que le toque «fresco» recibe el 2.

### Ejemplo 2 — Una reserva hard propia contra una agenda general más cercana: gana la propia

Son las 17:20. Ana tiene una reserva propia **hard** con ventana de 15:00 a 15:30 (le dijeron «llamame a las tres», no llegó, y la reserva sigue vigente hasta el cierre del día). Además hay una agenda **hard general** con ventana de 17:15 a 17:45, mucho más cerca de su hora.

Ana pide caso: el asignador encuentra la suya en el **paso 2** y la general en el **paso 3**. Le llega **la suya**. La general queda para el próximo que pida.

Dos variantes que muestran los bordes:

- Si la reserva de Ana fuera **soft**, estaría en el paso 5 y la **hard general** (paso 3) le ganaría: entre clases manda la clase.
- Si coordinación decidiera que la tabla del pedido C23 era la intención (P-23), la hard general pasaría a ganar también en el caso original. Hoy no.

### Ejemplo 3 — Power con 6 disponibles y 35 % de contacto

Un estudio en power, con `ajuste_automatico` encendido, los valores por defecto (`n_inicial` 1,5 y `n_maximo` 3,0) y 400 llamadas en la franja de la tarde de los últimos 14 días, de las que en 140 atendió una persona: **35 % de contacto**.

- `n = 1 / 0,35 = 2,857…`, redondeado a **2,86**. Está entre 1 y 3,0, así que **`n_maximo` no lo toca**: queda en 2,86.
- Con 6 encuestadores disponibles: `objetivo = piso(6 × 2,86) = piso(17,16) = 17`.
- Si en este momento no hay ninguna llamada del discador timbrando, saca **17**. Si hay 12 timbrando, saca 5. El discador mantiene **17 llamadas en el aire** mientras haya 6 libres.

Si el contacto de la franja fuera 30 %, `1 / 0,30 = 3,33` y ahí sí actúa el techo: `n` = 3,0 y 18 llamadas. Con menos de 30 llamadas medidas en la franja se usaría `n_inicial`: piso(6 × 1,5) = 9.

### Ejemplo 4 — El mismo estudio cuando el abandono se va al 5 %

**En power no pasa nada.** Power no mira el abandono: `n` sigue en 2,86, salen 17 llamadas y el abandono sigue en 5 % hasta que el supervisor baje `n` con **Fijar N**.

**En predictivo con 6 disponibles, tampoco**: el mínimo por defecto para predictivo es 8 encuestadores (`min_agentes_predictivo`), así que con 6 el estudio trabaja como power. Para que el lazo actúe hacen falta 8 disponibles o bajar ese mínimo a 6.

**En predictivo, con `min_agentes_predictivo` en 6** (y la ventana con al menos 20 conexiones y 5 % de abandono real, contra el objetivo de 3 %), el lazo baja `n` un 25 % por escalón:

| Escalón | `n` guardado | Cuenta | Llamadas con 6 disponibles |
| --- | --- | --- | --- |
| Antes | 2,86 | — | 17 |
| 1 | 2,15 | 2,86 × 0,75 = 2,145 | 12 |
| 2 | 1,61 | 2,15 × 0,75 = 1,6125 | 9 |
| 3 | 1,21 | 1,61 × 0,75 = 1,2075 | 7 |
| 4 | **1,00** | 1,21 × 0,75 = 0,91, acotado al mínimo | 6 |

**Cuatro escalones.** En la consola se ven a razón de uno por minuto (minutos 0, 1, 2 y 3, cada uno con su `pacer_ajuste`); lo que origina el discador va un escalón adelante, así que a los dos minutos ya trabaja con 1,00. Como la ventana es de 30 minutos, los abandonos de antes siguen adentro un buen rato: en la práctica el lazo llega al piso de 1,00 antes de que el abandono de la ventana baje del 3 %. Con `n` = 1,00 hay una llamada por encuestador libre.

Cuando el abandono de la ventana vuelve a estar por debajo del objetivo y los encuestadores esperan más de 15 segundos, `n` sube de a 0,05: 1,00 → 1,05 → 1,10 → … Volver de 1,00 a donde estaba (2,86) toma 38 escalones, hasta 2,90, y al menos 38 minutos, porque se guarda como mucho un ajuste por minuto. El lazo no se detiene ahí: mientras haya ocio y el abandono no pase el objetivo, sigue hasta `n_maximo` (3,0). Antes de DI-135 la subida se trababa en 1,10 (sección 5).

### Ejemplo 5 — Un caso cuya cuota se llenó mientras estaba agendado

El caso 812 es de Salto. A las 11:00 la persona pide que la llamen de 18:00 a 18:30, soft, para cualquiera (agenda general). A las 16:00 se llena la cuota de pool «Interior, 60 completas».

A las 18:05 un encuestador pide caso. El 812 calificaría para el **paso 6**, pero cae en una cuota de pool llena: el asignador lo saca. Tampoco lo entrega el pool cuando su ventana termina. **Desde C21 (`0026`) ya no se entrega**, en ningún paso. Antes de la `0026` el asignador solo filtraba cuotas en el pool, y este caso habría llegado a las 18:05 para terminar en «fuera de cuota».

No es una liberación: la agenda (o la reserva, si la tuviera) se conserva. Si la cuota se desocupa —por ejemplo, se sube su objetivo— y la ventana sigue abierta, el caso vuelve con su prioridad. En **Agendas y asignación** la supervisión lo ve marcado con el nombre de la cuota que lo excluye.

## 7. Qué tocar para cambiar cada cosa

| Si querés… | Tocá esto | Dónde | Ojo |
| --- | --- | --- | --- |
| Más frescos (o más reintentos) | `proporcion_frescos` | Administración, parámetros del estudio | Es una probabilidad por pedido, no un cupo. 1 = solo frescos mientras haya |
| Que una guía salga antes que otra | `prioridad` de la guía | Administración, guías | Solo cuenta en el pool, y dentro de la población sorteada |
| Sacar una guía de circulación | Desactivar la guía | Administración, guías | Las reservas se conservan; liberarlas es aparte |
| Otro orden para la misma muestra | Cargar la guía con otra semilla | Administración, cargar guía | El orden de una guía ya cargada no se puede cambiar |
| Reproducir el orden de una muestra | Cargarla con la semilla de su `muestra_cargada` | Administración, cargar guía | Mismo archivo, misma semilla, mismo orden |
| Menos abandono en power | Bajar `n` con **Fijar N**, o bajar `n_maximo` | Consola de supervisión / Administración | Power no corrige solo |
| Menos abandono en predictivo | Bajar `abandono_objetivo` | Administración | Con menos de `min_agentes_predictivo` disponibles no actúa |
| Que el predictivo actúe con salas chicas | Bajar `min_agentes_predictivo` | Administración | Con pocos encuestadores el abandono es muy ruidoso |
| Un abandono medido sobre más o menos tiempo | `ventana_abandono_min` (30 a 60) | Administración | Más ventana: reacciona más lento |
| `n` fijo, sin ajuste | Apagar `ajuste_automatico` y fijar `n` | Consola (**Fijar N**) | En predictivo, apagado el lazo no acumula |
| Que no haya abandono posible | Modo preview (con o sin disparo automático) | Administración | Menos llamadas por hora |
| Que en preview la llamada salga sola | `disparo_automatico` (desde la migración `0027`) | Administración, escalón 3 | Solo con `modo_discado = 'preview'` |
| Que el discador automático siga con los secundarios si el principal no responde | `llamar_secundarios` (desde la migración `0050`) | Administración, Discado | En preview con disparo automático, power y predictivo; cada llamada cuenta para el tope por caso |
| Que el encuestador no pueda saltear casos | Apagar `permite_devolver` (desde la migración `0027`) | Administración | El caso no discable igual sale solo |
| Que un estudio no respete agendas generales | `ignorar_agendados` | Administración | Saltea los pasos 3 y 6, no las reservas; la agenda vuelve por el pool recién cuando termina su ventana |
| Que un caso le llegue a alguien en particular | **Asignar…** (reserva del supervisor) | Consola, Agendas y asignación | Es hard, no espera reintento, sí la ventana; dura hasta el cierre del día |
| Menos intentos por caso | `tope_intentos_caso`, `tope_intentos_franja` | Administración | Al tope, el caso se cierra como no contacto |
| Más o menos espera para un caso no discable | `invoke.espera_no_discable()` | Migración nueva | Hoy son 4 horas |
| Cambiar el orden de los pasos (P-23) | `invoke.asignar_caso` | Migración nueva con `CREATE OR REPLACE` | Una migración aplicada no se edita (regla 4) |
| Cambiar cómo sube o baja el predictivo | `BAJADA`, `SUBIDA` y umbrales | `invoke/dominio/pacer.py` y `tests/test_pacer.py` | Despliegue del `pacer` |

## Cómo se mantiene este documento

- **El encabezado** dice contra qué commit y qué migración se escribió. Quien cambie una de las funciones de abajo actualiza la sección que corresponde y el encabezado, en el mismo PR.
- **`tests/test_doc_seleccion.py`** extrae cada función y tabla `invoke.…` que nombra el documento y falla si no está definida en `db/migrations/*.sql` o si la última migración que la toca la borra o la renombra; también falla si cita una migración que no existe.
- El test no prueba que lo que se dice sea verdad. Si el documento y el código discrepan, **manda el código**.

### Funciones que define cada sección

| Sección | Funciones | Migración vigente |
| --- | --- | --- |
| 1. Orden | `invoke.asignar_caso`, `invoke.vencer_reservas`, `invoke.estudio_completo`, `invoke.cuotas_pool_llenas` | `0029`, `0023`, `0006`, `0019` |
| 2. Filtros | `invoke.tomar_del_pool`, `invoke.pool_elegible`, `invoke.caso_tiene_telefono`, `invoke.caso_excluido_por_cuota`, `invoke.cuota_que_excluye`, `invoke.espera_no_discable`, `invoke.liberar_no_discable` | `0023`, `0023`, `0021`, `0019`, `0026`, `0017`, `0027` |
| 3. Azar | `invoke.orden_determinista`, `invoke.tg_caso_orden`, `invoke.tg_caso_orden_fijo`, `invoke.pedir_al_pool`, `invoke.reparto_frescos` | `0010`, `0010`, `0010`, `0021`, `0010` |
| 4. Guías | `invoke.tomar_del_pool`, `invoke.pedir_al_pool` | `0023`, `0021` |
| 5. Modos | `invoke.reservar_casos_pacer`, `invoke.telefono_a_discar`, `invoke.telefonos_discables`, `invoke.eslabon_abierto`, `invoke.siguiente_eslabon`, `invoke.eslabones_pendientes`, `invoke.tomar_participante_para`, `invoke.participante_vivo`, `invoke.tasa_contacto_observada`, `invoke.tasa_abandono`; `invoke/dominio/pacer.py`, `services/pacer/main.py` | `0022`, `0050`, `0050`, `0050`, `0050`, `0050`, `0020`, `0020`, `0053`, `0011` |
