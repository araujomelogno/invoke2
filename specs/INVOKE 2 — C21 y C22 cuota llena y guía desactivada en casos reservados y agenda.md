# INVOKE 2 — C21 a C23: cuota llena, guía desactivada y agendas hard y soft

Dec 9, 2026 · @Equipos

Dos defectos del asignador hallados al revisar `invoke.asignar_caso` después de mergear C17 a C20 (verificado en `e83c00b`, última migración `0025`). Los dos están en las mismas dos consultas y conviene arreglarlos en el mismo cambio. Se numeran C21 y C22 a continuación de C20. C23 se agregó después, a pedido de Equipos: no es un defecto sino una capacidad nueva, pero toca el mismo orden de prioridades del asignador, así que va en el mismo cambio.

## El pedido

El asignador entrega casos por cinco caminos. Dos de ellos — las reservas y las agendas — **no pasan por los filtros que sí aplica el pool**. Eso deja dos agujeros de signo opuesto:

- **C21.** Si la cuota en la que cae un caso se llena mientras el caso estaba reservado o agendado, el caso **igual se entrega**. El encuestador disca, contacta a la persona, arranca la entrevista y recién en la primera pantalla el sistema le dice «Fuera de cuota». Se gastó una llamada y se molestó a alguien para nada. Un caso equivalente que estuviera en el pool nunca habría salido.
- **C22.** Si se desactiva la guía de un caso reservado o agendado, el caso **deja de entregarse en silencio**. Llega la hora prometida y no aparece. Nadie se entera, ni el encuestador que lo agendó ni el supervisor.

Los dos defectos viven en las mismas dos consultas de `invoke.asignar_caso` (migración `0024`, líneas 146 a 185), así que se arreglan juntos.

### Objetivos

1. Que un caso reservado o agendado se entregue bajo **las mismas condiciones** que uno del pool: lo que saca a un caso del pool tiene que sacarlo también de la agenda.
2. Que ninguna promesa a un respondente se pierda **sin que alguien lo vea**: si una agenda no se va a cumplir, tiene que estar dicho en la pantalla del supervisor.
3. Que ninguno de los dos arreglos rompa la exclusividad ni la prioridad que acaba de entrar con C18.

### No-objetivos

- **Rehacer el orden de prioridades del asignador.** Quedó decidido en C18 y no se toca.
- **Chequear cuotas de entrevista antes de discar.** Una cuota que depende de respuestas no se puede evaluar sin haber hablado; esas siguen controlándose pantalla por pantalla, como hoy.
- **Impedir que se desactive una guía con agendas vivas.** Desactivar tiene que seguir siendo posible: lo que falta es que se sepa qué se lleva puesto.
- **Reconstruir las agendas que ya se perdieron** por cualquiera de los dos defectos. No hay dato para distinguirlas de una agenda vencida normal.

### Historias de usuario

**Encuestador**

- Como encuestador, no quiero que me entreguen un caso cuya cuota ya está llena, para no hacer una llamada que termina en «Fuera de cuota».
- Como encuestador, si agendé una llamada para las 15:00 y el caso ya no se puede trabajar, quiero enterarme, no quedarme esperando un caso que nunca llega.

**Supervisor**

- Como supervisor, quiero ver en el listado de agendas cuáles no se van a entregar y por qué, para avisar o liberar a tiempo.
- Como supervisor, antes de asignar un caso a un encuestador quiero que me diga si ese caso está fuera de cuota, para no mandarlo a perder el tiempo.

**Administrador**

- Como administrador, antes de desactivar una guía quiero saber cuántas agendas y reservas vivas tiene, igual que ya me avisa al desactivar un encuestador.

## C21 — Una cuota llena no frena un caso reservado ni uno agendado

### Qué pasa hoy

La exclusión por cuota existe en un solo lugar: el pool. `invoke.pool_elegible` y `invoke.tomar_del_pool` (`0023`, líneas 353 y 380) terminan con

```sql
AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, invoke.cuotas_pool_llenas(p_estudio))
```

Ese filtro **no aparece en ninguna otra parte del repositorio**. Las dos consultas que entregan reservas (pasos 1 y 2) y agendas generales (pasos 3 y 4) en `invoke.asignar_caso` no lo tienen. Tampoco lo tiene `invoke.reservar_caso`, que es por donde el supervisor asigna.

El recorrido completo del caso:

| Momento | Qué pasa |
| --- | --- |
| El encuestador agenda el caso para las 15:00 | Queda `estado = 'agendado'`, con reserva si marcó «Que la retome yo» |
| 14:10, la cuota se llena con otros casos | `cuota_llena` pasa a incluirla. El pool deja de entregar casos de esa cuota |
| 15:00, el encuestador pide caso | `asignar_caso` lo entrega igual: la rama de reservas no mira cuotas |
| El encuestador disca, contacta, abre el cuestionario | Nada lo frena todavía |
| Manda la primera pantalla | `evaluar_cuotas` devuelve la cuota llena → modal «Fuera de cuota» → se cierra como teléfono 4 + Fuera de Cuota |

La cuota no se rompe — el caso no cuenta — pero se perdió una llamada, un contacto útil y el tiempo de una persona que aceptó atender. Con C18 el agujero se agrandó: una reserva del supervisor ni siquiera espera a `disponible_desde`, y la exclusividad puede durar hasta el cierre del día, así que hay más casos que esquivan el filtro y por más tiempo.

### Decisión

El arreglo es **el mismo filtro, en los mismos términos que el pool**: solo cuotas de `momento = 'pool'`, que son las que se pueden evaluar sin respuestas. Las de `momento = 'entrevista'` siguen controlándose pantalla por pantalla, porque antes de hablar no se sabe si el caso cae en ellas.

Y es un filtro **dinámico, no una liberación**: mientras la cuota esté llena el caso no se entrega, y si la cuota se desocupa (una completa reclasificada, una parcial promovida) el caso vuelve a entregarse con su reserva intacta. No se libera la reserva ni se cierra el caso: una cuota llena hoy puede no estarlo mañana, y perder la reserva por algo reversible es peor que no entregarla un rato.

### Requisitos

**P0**

**R21.1 — El filtro en las dos ramas del asignador.** Las consultas de reservas (pasos 1 y 2) y de agendas (pasos 3 y 4) de `invoke.asignar_caso` suman la misma condición que el pool. Como las dos consultas corren en la misma llamada, `invoke.cuotas_pool_llenas(p_estudio)` se calcula una sola vez en una variable, no una vez por consulta.

- [ ] Dado un caso reservado para Ana cuya cuota de pool está llena, cuando Ana pide caso, no se lo entregan: pasa al siguiente paso.
- [ ] Lo mismo con una agenda general.
- [ ] Dado el mismo caso, cuando la cuota se desocupa, la próxima vez que Ana pide caso **sí** se lo entregan, con su reserva y su prioridad intactas.
- [ ] Una cuota de `momento = 'entrevista'` no frena ninguna entrega: el comportamiento de hoy no cambia.
- [ ] Un estudio sin cuotas llenas no paga nada: `cuotas_pool_llenas` devuelve `[]` y la condición no lee la guía de ningún caso.

**R21.2 — Nada se entrega por la ventana del pacer.** `invoke.reservar_casos_pacer` ya pasa por `pedir_al_pool`, así que hereda el filtro. Queda como criterio de no regresión.

- [ ] En power, ningún caso de una cuota de pool llena se origina, ni por el pacer ni por la rama de abandonadas previas.

**R21.3 — El supervisor lo ve antes de asignar.** La búsqueda de casos (`agendas.buscar`, borde de R18.4) suma un aviso: si el caso cae en una cuota de pool llena, se muestra **«Este caso está fuera de cuota: no se le va a entregar a nadie»** y no se puede asignar. Es un borde más de la tabla de C18, junto a «cerrado» y «lista negra».

- [ ] El chequeo de `_asignable` y el de la base dicen lo mismo: `invoke.reservar_caso` también lo rechaza, así que una pantalla vieja no puede saltearlo.
- [ ] El mensaje nombra la cuota.

**R21.4 — El listado de agendas lo dice.** El listado de la sala (`agendas.listado`, R18.5) suma una columna o marca **«fuera de cuota»** para las filas que no se van a entregar por este motivo, con el nombre de la cuota, y un filtro para verlas solas. Es lo que convierte un caso que desaparece en silencio en uno que el supervisor puede liberar o dejar.

- [ ] La marca se calcula en vivo, como `vencida` y `huerfana`: si la cuota se desocupa, desaparece sola.

**P1**

**R21.5 — Aviso al agendar.** Cuando el encuestador agenda un caso que **ya** está en una cuota llena, la estación se lo dice en el momento: «Esta cuota ya está completa; si no se desocupa, esta agenda no se va a entregar». No lo impide — puede desocuparse — pero evita prometer una llamada que no va a salir.

**R21.6 — Contador.** En el tablero del estudio, cuántas agendas y reservas vivas están frenadas por cuota. Si el número crece, es señal de que hay que liberar o cerrar esa parte de la muestra.

**P2**

- Liberar automáticamente las reservas frenadas por una cuota que lleva más de N días llena.

### Daño ya hecho

Los casos que se entregaron de más cerraron como **Fuera de Cuota** con un intento y un contacto real. No hay nada corrupto: la cuota no los cuenta y la ficha técnica los clasifica bien. Lo que se perdió es trabajo. Para dimensionarlo en un estudio:

```sql
SELECT e.codigo, count(*) AS llamadas_evitables
FROM invoke.evento x
JOIN invoke.estudio e ON e.id = x.estudio_id
WHERE x.tipo = 'caso_asignado'
  AND (x.datos ->> 'paso')::int < 5
  AND EXISTS (SELECT 1 FROM invoke.evento y
              WHERE y.caso_id = x.caso_id AND y.tipo = 'disposicion_encuesta'
                AND y.ocurrido_en > x.ocurrido_en
                AND (y.datos ->> 'codigo')::int = (SELECT codigo FROM invoke.disposicion_encuesta
                                                   WHERE etiqueta ILIKE 'fuera de cuota' LIMIT 1))
GROUP BY 1 ORDER BY 2 DESC;
```

Es una cota superior: incluye los casos que cayeron fuera de cuota por una cuota de entrevista, que nunca se podrían haber evitado. Claude Code la ajusta con el código de «Fuera de Cuota» de la versión de diccionario de cada estudio.

## C22 — Desactivar una guía se lleva puestas las agendas en silencio

> Este punto no estaba en el pedido original: apareció al revisar la misma función. Está acá porque se arregla en las mismas dos consultas que C21. Si Equipos prefiere dejarlo para después, se saca sin tocar nada de C21.

### Qué pasa hoy

Las dos consultas del asignador empiezan con

```sql
JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
```

y lo mismo hacen `pool_elegible` y `tomar_del_pool`. Desactivar una guía saca sus casos de todas partes, **incluidos los que tenían hora prometida**. El botón «Desactivar» de administración (`web/js/admin.js`, línea 237) manda un `PATCH` y nada más: no avisa, no deja constancia de qué agendas quedó arrastrando y no las libera.

El resultado, visto desde la operación:

- Llega la hora de la agenda y el caso no le aparece a nadie. El encuestador que prometió llamar no entiende por qué.
- El listado de agendas de la sala **lo sigue mostrando** como si fuera a entregarse: su consulta no mira `guia.activa`.
- Cuando se reactiva la guía, la ventana ya pasó, así que el caso vuelve por la vía de agenda vencida al **pool general**: pierde la reserva personal y la hora acordada.

Esto contrasta con lo que C19 acaba de hacer bien: desactivar un **usuario** cierra su sesión, libera sus reservas con motivo y avisa antes («Ana está en llamada y tiene 4 agendas para hoy»). Desactivar una guía tiene las mismas consecuencias y ninguna de esas tres cosas.

### Decisión

Desactivar una guía **sigue siendo posible y sigue frenando las entregas**: es para lo que existe. Lo que cambia es que deja de ser silencioso, y se parece a lo que ya hace C19 con los usuarios.

### Requisitos

**P0**

**R22.1 — Aviso antes de desactivar.** El botón muestra qué se lleva puesto antes de confirmar: «*Esta guía tiene 12 casos agendados, 5 de ellos reservados para un encuestador. Mientras esté desactivada no se van a entregar.*» Mismo patrón que el aviso de desactivar un usuario (`usuarios.py`, línea 53).

- [ ] Una guía sin agendas vivas se desactiva sin ningún diálogo extra.
- [ ] El número se calcula en el momento, no al cargar la pantalla.

**R22.2 — Queda como hecho.** Activar y desactivar una guía dejan evento, con quién y cuántos casos agendados había. Hoy es un `UPDATE` sin huella.

**R22.3 — El listado de agendas dice la verdad.** El listado de la sala marca **«guía desactivada»** en las filas cuya guía no está activa, junto a la marca de C21, y las incluye en el filtro de «no se van a entregar».

- [ ] Un supervisor que mira el listado puede decidir: reactivar la guía, liberar las reservas o avisarle a los encuestadores.

**R22.4 — La reserva sobrevive a la desactivación.** Desactivar una guía **no** libera las reservas: si se reactiva dentro del día, las agendas siguen siendo de quien las tenía. Las que ya vencieron durante la desactivación siguen el camino de siempre (`vencer_reservas`), sin trato especial.

**P1**

**R22.5 — Liberar al desactivar, si el administrador lo elige.** En el mismo diálogo de R22.1, una opción: «liberar las reservas de esta guía», que llama a la función de liberación de C18 con un motivo nuevo, `guia_desactivada`. Para el caso de una guía que se desactiva porque estaba mal cargada y no va a volver.

**P2**

- Un aviso al encuestador cuando una agenda suya deja de ser entregable, por cuota o por guía. Depende de tener notificaciones en la estación, que hoy no existen.

## C23 — Agendas hard y soft

### De qué se trata

Hoy todas las agendas son iguales. Pero detrás de un «volvé a llamar» hay dos cosas muy distintas:

- **Hard**: la persona se comprometió a una hora concreta. «Llamame el jueves a las 15:00 que ahí puedo hablar.» Si no se llama a esa hora, se rompió un acuerdo y lo más probable es perder el caso.
- **Soft**: es una pista, no un compromiso. «Probá a la tarde», «en general estoy después de las 18». Llamar a otra hora no rompe nada; llamar a esa hora rinde más.

El sistema las trata igual, así que una pista compite de igual a igual con un compromiso, y en una sala ocupada el compromiso puede quedar atrás.

### Decisiones tomadas

- **Toda agenda hard va antes que toda agenda soft**, cruce incluido: una hard general le gana a una soft reservada para mí. Esto **cambia la regla de C18** «toda personal antes que toda general», que pasa a ordenar adentro de cada clase.
- **Soft no cambia la ventana**: el caso se entrega solo dentro de su ventana, como hoy. No sale antes aunque la sala esté sin casos.
- **No hay opción por defecto**: al agendar, el encuestador tiene que elegir hard o soft para poder confirmar.
- Hard/soft es **independiente** de «Que la retome yo». Son dos preguntas distintas: *cuándo* hay que llamar y *quién* tiene que llamar.

### El orden nuevo del asignador

| Paso | Qué entrega |
| --- | --- |
| 1 | Hard reservada para mí, dentro de su ventana |
| 2 | Hard general, dentro de su ventana |
| 3 | Hard reservada para mí con la ventana pasada, mientras viva la reserva |
| 4 | Soft reservada para mí, dentro de su ventana |
| 5 | Soft general, dentro de su ventana |
| 6 | Soft reservada para mí con la ventana pasada, mientras viva la reserva |
| 7 | El pool, que ya incluye las agendas generales vencidas |

Dentro de cada paso, primero la de ventana más temprana. Una reserva del supervisor (R18.4), que no nace de una agenda, cuenta como **hard**: es una instrucción deliberada y tiene que llegar pronto.

Esto reemplaza el margen de ±30 minutos que hoy separa los pasos 3 y 4 en `invoke.asignar_caso`. Ese margen existía para adivinar cuál agenda era urgente; hard lo dice sin adivinar. Queda como pregunta abierta por si Equipos prefiere conservarlo como desempate adentro de cada clase.

### Requisitos

**P0**

**R23.1 — La clase es parte de la agenda.** El evento que agenda un caso lleva su clase (`hard` o `soft`), el trigger la guarda en `caso_estado` y `reconstruir_caso_estado` la reproduce. Como todo lo demás de agendas, es un hecho, no un campo editable.

- [ ] Una agenda sin clase se rechaza: la API devuelve 400 y lo dice.
- [ ] Cambiar de clase es volver a agendar, con su evento; no se edita en el lugar.

**R23.2 — El encuestador elige al agendar.** En el diálogo de clasificación, cuando la disposición es «agendar», dos opciones excluyentes sin ninguna preseleccionada, con el texto que explica la diferencia en los términos de arriba (compromiso contra preferencia), no con las palabras «hard» y «soft» solas.

- [ ] El botón de confirmar queda deshabilitado hasta que elija una.
- [ ] La casilla «Que la retome yo» sigue funcionando igual y es independiente de la elección.

**R23.3 — El orden nuevo.** `invoke.asignar_caso` implementa la tabla de arriba. Es una migración nueva; la `0024` no se edita (regla 4).

- [ ] Dada una hard general para ahora y una soft reservada para mí para ahora, me llega la hard.
- [ ] Dadas dos hard, me llega primero la reservada para mí.
- [ ] Con solo agendas soft, el orden entre ellas es el mismo que da C18 hoy.
- [ ] La exclusividad de C18 no cambia: una reserva de otro no me llega nunca, sea hard o soft.
- [ ] Los filtros de C21 (cuota llena) y la marca de C22 (guía desactivada) se aplican a los siete pasos por igual.

**R23.4 — Se ve en la sala.** El listado de agendas de C18 muestra la clase, deja filtrar por ella y la usa para ordenar igual que el asignador. Una agenda **hard cuya ventana está por empezar o ya pasó sin llamada** se resalta, como hoy se resaltan las huérfanas (R18.8): es el caso que hay que rescatar.

- [ ] El resaltado distingue «por empezar» de «ya se pasó».

**R23.5 — Las agendas que ya existen son soft.** La migración las convierte todas a soft, sin excepción: ninguna fue creada con la distinción, y ponerlas en hard haría que se adelanten a las hard reales. Las reservas del supervisor ya existentes quedan hard.

**P1**

**R23.6 — Ventana sugerida por clase.** Al elegir hard, la ventana por defecto se angosta alrededor de la hora acordada (media hora en lugar de la hora que propone hoy la pantalla); al elegir soft, se ensancha. Es ayuda de carga, no una regla: el encuestador puede cambiarla.

**R23.7 — Cumplimiento de las hard.** En el tablero, qué porcentaje de las agendas hard se llamó dentro de su ventana. Es la medida de si la distinción sirve para algo.

**P2**

- Un tope de agendas hard por encuestador o por franja, si empiezan a amontonarse en el mismo horario y el sistema no puede cumplirlas todas.
- Que una hard incumplida genere un aviso al supervisor en el momento, no solo una marca en el listado.

### Riesgo

El riesgo de verdad no es técnico: es que **todo termine siendo hard**. Si el encuestador aprende que hard le asegura el caso, va a marcar hard siempre, y en seis meses la distinción no distingue nada. Por eso no hay opción por defecto y por eso R23.7 mide el cumplimiento: si el porcentaje de hard sube y el cumplimiento baja, la etiqueta se está usando mal y hay que hablarlo con la sala, no cambiar el código.

Costo de infraestructura: **cero**.

## Métricas, preguntas abiertas y despliegue

### Cómo se sabe que funcionó

- **Llamadas que terminan en Fuera de Cuota viniendo de una reserva o una agenda** (pasos 1 a 4): tienen que caer a **cero** por cuotas de pool. Las que queden son de cuotas de entrevista, que no se pueden evitar. Se mide con la consulta de «Daño ya hecho», partida por `momento` de la cuota.
- **Agendas que vencen sin llamada**: no tiene que subir. Si sube, es que el filtro de C21 está frenando más de lo esperado y hay que mirar qué cuotas están llenas.
- **Agendas marcadas «no se van a entregar» que un supervisor libera o reasigna**: si nadie las toca nunca, la marca no se está viendo y hay que cambiar dónde aparece.
- **Agendas hard llamadas dentro de su ventana** (C23): es la medida de si la distinción sirve. Si el porcentaje de agendas marcadas hard sube y este número baja, la etiqueta se está usando como atajo para que el caso vuelva antes.

Costo de infraestructura: **cero**. Ninguno de los dos cambios agrega servicios, trabajos en segundo plano ni almacenamiento. El único costo es de cómputo en la base, y es a la baja: con el filtro, el asignador deja de entregar casos que después generan una llamada paga por minuto.

### Preguntas abiertas

|  | Pregunta | Quién responde | ¿Bloquea? |
| --- | --- | --- | --- |
| **P-C21** | Un caso frenado por cuota, ¿debe seguir ocupando la reserva de un encuestador o liberarse al pool? | Equipos. Por defecto: sigue reservado, porque la cuota puede desocuparse | No |
| **P-C21b** | ¿Vale la pena R21.5 (avisar al agendar), o alcanza con no entregarlo después? | Equipos | No |
| **P-C22** | ¿Se incluye C22 en este pedido o va aparte? | Equipos | Sí, antes de empezar |
| **P-C22b** | Al desactivar una guía, ¿el administrador decide si libera las reservas (R22.5) o siempre se conservan? | Equipos. Por defecto: siempre se conservan | No |
| **P-C23** | ¿Se conserva el margen de ±30 minutos como desempate adentro de cada clase, o lo reemplaza hard/soft? | Equipos. Por defecto: lo reemplaza | No |
| **P-C23b** | Si se amontonan varias hard en la misma franja y no alcanzan los encuestadores, ¿se avisa al agendar o se deja pasar? | Equipos. Por defecto: se deja pasar (es el P2 de C23) | No |

### Dependencias y riesgo

Todo esto se apoya en C18 y C14, que ya están en `main` (`e83c00b`, migraciones `0019`, `0023` y `0024`). No depende de nada pendiente. C23 se apoya en lo mismo y hay que implementarlo junto con C21: los dos reescriben la misma función, y hacerlos por separado significa migrar el asignador dos veces.

El riesgo real es de **regresión en el asignador**, que es la pieza más delicada del sistema y se tocó dos veces en el último mes. Mitigación: el cambio de C21 es una condición agregada a dos `WHERE`, idéntica a la que ya corre en el pool, sin tocar el orden de pasos ni la exclusividad. Los tests del asignador tienen que cubrir que la prioridad de C18 **no cambia** cuando no hay cuotas llenas.

Un borde para no dejar pasar: una cuota que se llena **mientras el encuestador ya tiene el caso abierto** no lo saca de la mano; el control de entrevista sigue siendo el que decide. Eso es lo correcto y tiene que quedar como criterio explícito, para que nadie lo «arregle» después.

### Despliegue

Una migración nueva (`0026`) que reemplaza `invoke.asignar_caso` y suma la clase de cada agenda con la conversión de las existentes a soft (C23) y, si entra C22, el evento de activación de guía. La `0024` no se edita (regla 4). Más los cambios de `agendas.py` y de las pantallas de sala y administración.

Va con su guía `docs/DESPLIEGUE - C21 y C22 cuotas y guías en reservas.md` (regla 14). **No corta llamadas**: `asignar_caso` se reemplaza con `CREATE OR REPLACE` y la próxima asignación usa la versión nueva. Igual conviene desplegar fuera del horario de sala, porque a partir de ese momento algunos casos agendados dejan de entregarse y es mejor que el supervisor lo vea al empezar el turno y no en el medio.

Dos cosas para la guía, antes de migrar: contar cuántas agendas y reservas vivas quedan frenadas por cuota con el filtro nuevo (si son muchas, avisarle a coordinación antes de que se note en la sala) y guardar `cuota_avance` para comprobar que las logradas no cambian, igual que en el despliegue anterior.
