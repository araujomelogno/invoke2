# INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuotas

Dec 25, 2026 · @Equipos

## Problema y cómo funciona hoy

Cuando el supervisor cambia la configuración de reintentos, franjas o topes con el estudio en campo, los casos ya cargados siguen con lo calculado antes del cambio. Lo mismo pasa con los casos cerrados como «Fuera de Cuota» cuando la cuota se desocupa. C100 hace que todo cambio de esa configuración se aplique enseguida a todos los casos del estudio, con un recálculo en segundo plano. Lo verificado está en `main`, en `edf189b`.

**Cómo se programa hoy un reintento.** Al registrarse una disposición de teléfono reintentable, `aplicar_evento_caso` (`0004_eventos.sql`, redefinida en `0017`, `0022`, `0023`, `0026`, `0027`, `0031`) calcula el próximo intento con la regla vigente y lo guarda en `caso_estado.disponible_desde`. Hace tres cosas:

1. Lee `regla_reintento` (espera, tope y ventana) y los topes del estudio.
2. Llama a `calcular_proximo_intento` (`0034`), que lee las franjas y `tope_intentos_franja` en ese momento.
3. Cierra el caso si supera un tope, con el motivo `tope_intentos`, `tope_disposicion` o `tope_franjas`.

El pool (`tomar_del_pool`, `pool_elegible`, `asignar_caso` en `0029`) solo mira `disponible_desde <= ahora`, sin volver a leer reglas ni franjas. Ningún disparador recalcula casos cuando cambia la configuración: `estudios.actualizar` guarda la tabla y deja el evento `estudio_modificado`.

| Configuración | Dónde vive | ¿Se puede cambiar en campo hoy? | Efecto hoy sobre casos ya cargados |
| --- | --- | --- | --- |
| Espera por disposición | `regla_reintento.espera_min` | Sí | Ninguno hasta la próxima disposición del caso |
| Ventana (misma, rotar, cualquiera) | `regla_reintento.ventana` | Sí | Ninguno hasta la próxima disposición |
| Tope por disposición | `regla_reintento.tope` | Sí | Se compara recién en la próxima disposición. Subirlo no reabre casos |
| Tope de intentos por caso | `estudio.tope_intentos_caso` | Sí | Igual que el anterior |
| Tope de intentos por franja | `estudio.tope_intentos_franja` | Sí | Se usa al programar el próximo intento. Subirlo no reabre casos |
| Franjas | `invoke.franja` | No, desde la primera llamada | El disparador `franja_congelada` (`0034`) rechaza el cambio |

**Cuotas hoy.** El momento de control lo deduce la condición (`cuota.momento`, `0019`):

- **Cuotas de pool** (solo propiedades de guía, estrato o área). Son un filtro que se evalúa en cada entrega (`cuota_llena`, `cuotas_pool_llenas`, `caso_excluido_por_cuota`). Desde C21 (`0026`) también filtran agendas y reservas sin liberarlas. Subir el objetivo, bajarlo o desactivar la cuota ya se aplica en la próxima entrega. **Esto está bien y C100 no lo cambia.**
- **Cuotas de entrevista** (usan alguna respuesta). Cuando el caso cae en una cuota llena durante la entrevista, el puesto termina con la disposición de encuesta **6 Fuera de Cuota** (`estacion.terminar`, `FUERA_DE_CUOTA = 6`), cuyo efecto es `cerrar`. Si después la cuota se desocupa, esos casos siguen cerrados. El evento no guarda qué cuota lo sacó.

## Objetivos y no objetivos

**Objetivos**

1. Un cambio de espera, ventana, franjas o topes se aplica a todos los casos del estudio, en segundo plano, en menos de 5 minutos para un estudio de 20.000 casos.
2. Ningún caso se llama si con la configuración nueva no corresponde llamarlo: ni del pool, ni agendado, ni reservado, ni en la pantalla del encuestador antes de discar.
3. Un caso cerrado por un tope que se sube vuelve a llamarse; uno que supera un tope que se baja deja de llamarse en el momento.
4. Un caso «Fuera de Cuota» vuelve a llamarse cuando su cuota se desocupa.
5. El supervisor ve las consecuencias antes de guardar y el estudio deja rastro de cada caso tocado.

**No objetivos**

- **Cuotas de pool.** Ya se evalúan en cada entrega y quedan como están.
- **Llamadas en curso.** No se cortan: la disposición que reciban ya se aplica con las reglas nuevas.
- **La hora de una agenda.** La que acordó la persona no se mueve; el recálculo solo decide si el caso se sigue llamando.
- **Reportes de llamadas pasadas.** No cambian de franja: cada llamada conserva la franja en que se hizo.
- **Casos cerrados por otros motivos** (disposición final, completa, no volver a llamar, lista de no discar, cierre del estudio). No se reabren.

## Historias de usuario

**Supervisor o administrador del estudio**

- Como supervisor, quiero cambiar la espera de «No contesta» a mitad de campo y que los casos ya programados se reprogramen con la espera nueva, para que el cambio se note hoy y no en días.
- Como supervisor, quiero cambiar las franjas después de la primera llamada, para ajustar el horario de campo sin rehacer el estudio.
- Como supervisor, quiero bajar el tope de intentos y que los casos que ya lo superan se cierren en el momento, para no gastar llamadas en casos agotados.
- Como supervisor, quiero subir un tope y que vuelvan los casos que se habían cerrado por ese tope, para trabajar la muestra que queda.
- Como supervisor, quiero ver antes de guardar cuántos casos se reprograman, se cierran y se reabren, para no llevarme sorpresas.
- Como supervisor, quiero subir el objetivo de una cuota de entrevista o liberarla y que los casos «Fuera de Cuota» por esa cuota se vuelvan a llamar, para completarla con gente que ya calificó.

**Encuestador**

- Como encuestador, si el caso que tengo en pantalla ya no corresponde llamarlo, quiero que el puesto me lo saque con un aviso y me traiga otro, para no discar un caso que el estudio ya descartó.
- Como encuestador, quiero que una agenda vigente siga a la hora que acordé con la persona, para cumplir lo que le dije.

**Casos borde**

- Dos cambios seguidos mientras corre un recálculo: gana el último.
- Un caso que se recalcula a una hora ya pasada queda disponible ya.
- El estudio pausado o cerrado: el recálculo corre igual en pausado y no corre en cerrado.

## Requisitos P0

### R100.1 Qué dispara un recálculo

Guardar cualquiera de estos cambios en un estudio no cerrado dispara un recálculo del estudio:

- en `regla_reintento`: espera, tope o ventana de cualquier disposición;
- en `estudio`: `tope_intentos_caso` o `tope_intentos_franja`;
- en `franja`: alta, baja o cambio de horario o de nombre; y prender o apagar el control de franjas (R100.8);
- en una cuota de entrevista (`momento = 'entrevista'`): objetivo, porcentaje, condición o `activa`; y `estudio.objetivo_completas` cuando el estudio tiene cuotas de entrevista por porcentaje; y una reclasificación que baja las logradas de una cuota de entrevista llena.

Criterios de aceptación:

- [ ] Cada cambio guardado deja un evento de estudio `recalculo_iniciado` con quién lo pidió, qué cambió (antes y después) y un identificador de recálculo.
- [ ] Un cambio en una cuota de pool no dispara recálculo (ya se evalúa en cada entrega).
- [ ] En un estudio pausado el recálculo corre; en uno cerrado no se dispara.
- [ ] Si llega un segundo cambio mientras corre un recálculo, el primero se abandona y el segundo recalcula con la configuración final. Ningún caso queda calculado con una configuración intermedia al terminar.

### R100.2 Aviso de consecuencias antes de guardar

Antes de confirmar, la pantalla del estudio muestra lo que va a pasar, calculado con la misma función que el recálculo, en modo simulación (no escribe nada). Es el mismo patrón que `consecuencias_desactivar_guia` (`0026`).

Criterios de aceptación:

- [ ] El aviso dice cuántos casos se reprograman, cuántos se cierran (por motivo: tope de intentos, de disposición, de franjas), cuántos se reabren (por tope y por Fuera de Cuota), cuántos se sacan de la pantalla de un encuestador y cuántos casos cerrados no se reabren porque ya activaron un suplente.
- [ ] El supervisor confirma o cancela. Cancelar no guarda nada.
- [ ] Con 20.000 casos el aviso aparece en menos de 10 segundos.

### R100.3 Qué hace el recálculo con cada caso

El recálculo corre en segundo plano, en tandas de hasta 500 casos por transacción, con el mecanismo de trabajos que ya usa la descarga de grabaciones (Cloud Run Job, `services/descargas`) o el que Claude Code considere equivalente sin infraestructura nueva paga.

Para cada caso calcula, con la configuración vigente:

1. **Intentos por franja**: vuelve a contar los intentos que cuentan según la hora de cada llamada y las franjas actuales (por tipo de día, como `franja_de`), en lugar de los nombres guardados en `intentos_por_franja`.
2. **Topes**, en este orden: tope por caso, tope de la disposición de su última disposición reintentable, tope por franja (ninguna franja posible en 15 días). Si supera uno, el caso se cierra con el mismo motivo que hoy.
3. **Próximo intento**, si no se cerró: `calcular_proximo_intento` con la hora de su última disposición reintentable más la espera vigente, la ventana vigente y la franja de esa llamada según las franjas actuales. Si la hora resultante ya pasó, el caso queda disponible ya.

Qué se aplica según el estado del caso:

| Estado del caso | Topes | Próximo intento |
| --- | --- | --- |
| Pendiente con intentos | Se aplican | Se recalcula `disponible_desde` |
| Pendiente sin intentos (fresco) | No aplican (no tiene intentos) | No cambia |
| Agendado o reservado | Se aplican: si supera uno, se cierra y la agenda o la reserva se pierde | No cambia: ni la hora acordada ni `disponible_desde` se tocan |
| Asignado a un encuestador, sin llamada | Se aplican | Se recalcula. Si queda cerrado o con próximo intento en el futuro, se saca de la pantalla (R100.6) |
| En llamada | No se toca | No se toca: su próxima disposición ya usa las reglas nuevas |
| Cerrado por `tope_intentos`, `tope_disposicion` o `tope_franjas` | Se vuelven a evaluar: si con la configuración nueva no supera ninguno, se reabre como pendiente | Se calcula como un pendiente con intentos |
| Cerrado por Fuera de Cuota | Ver R100.7 | Ver R100.7 |
| Cerrado por cualquier otro motivo | No se toca | No se toca |

Criterios de aceptación:

- [ ] Ejemplo: espera de «6 No contesta» de 120 a 240 min. Un caso con «No contesta» a las 10:00 que estaba para las 16:30 pasa a la hora que da `calcular_proximo_intento` con 14:00 como base.
- [ ] Ejemplo: tope por caso de 8 a 5. Un caso pendiente con 6 intentos se cierra con `tope_intentos` y no se vuelve a entregar.
- [ ] Ejemplo: tope por caso de 5 a 8. Un caso cerrado con `tope_intentos` y 5 intentos vuelve a pendiente; uno cerrado con 5 intentos por «No volver a llamar» sigue cerrado.
- [ ] Ejemplo: agenda hard para el jueves a las 18:00 y el tope sigue sin superarse. Después del recálculo la agenda sigue el jueves a las 18:00.
- [ ] Un caso cerrado por tope que ya activó un suplente (evento `suplente_activado` con ese caso como saliente) no se reabre.
- [ ] Un caso reabierto no pierde sus intentos ni su historial.
- [ ] Mientras corre, el discador y el pool siguen entregando casos: ninguna tanda bloquea `caso_estado` del estudio entero.

### R100.4 Cada caso tocado deja un evento

La base es de eventos (`caso_estado` es una proyección). El recálculo no escribe `caso_estado` con un `UPDATE` suelto: inserta por cada caso que cambia un evento `caso_recalculado` con el identificador del recálculo, la acción (`reprogramado`, `cerrado`, `reabierto`, `sacado_de_pantalla`), el motivo y los valores resultantes (`disponible_desde`, `intentos_por_franja`). `aplicar_evento_caso` aplica esos valores tal cual, sin volver a calcularlos.

Criterios de aceptación:

- [ ] Un caso que no cambia no genera evento.
- [ ] `reconstruir_caso_estado` de un caso recalculado da el mismo `caso_estado` que la proyección en vivo, aunque la configuración haya vuelto a cambiar después.
- [ ] Al terminar queda un evento de estudio `recalculo_terminado` con los totales por acción y la duración.
- [ ] La ficha del caso muestra la línea «Recalculado por cambio de configuración» con la acción y quién hizo el cambio.

### R100.5 Franjas cambiables con el estudio en campo

Las franjas dejan de quedar fijas con la primera llamada. En los reportes, cada llamada ya hecha conserva la franja en que se hizo.

- Se quita el disparador `franja_congelada` (`0034`) y el bloqueo en la pantalla (`franjas_fijas_desde` en `estudios.py`). `estudio_primera_llamada` sigue existiendo: la usa `estudio_modo_suplentes_fijo` (`0044`).
- Cada llamada guarda su franja al originarse (columna o dato del evento, a criterio de Claude Code). Las llamadas existentes se completan con `franja_de` actual, que es correcta porque hasta hoy las franjas no podían cambiar.
- Todos los reportes que hoy calculan la franja en vivo pasan a leer la franja guardada: `0007`, `0008` (CDR compatible, mañana y tarde), `0011`, `0015` (tablero y `tablero_dia`) y `0031`.
- La franja de una llamada solo se usa en vivo para programar reintentos (R100.3, punto 1).

Criterios de aceptación:

- [ ] Se puede editar una franja de un estudio que ya llamó; guardar muestra el aviso de R100.2.
- [ ] Ejemplo: la mañana pasa de 9:00–16:30 a 9:00–13:00. Una llamada de ayer a las 15:00 sigue en «mañana» en el tablero y en el CDR. Para el tope por franja del caso, esa llamada cuenta en la franja que hoy cubre las 15:00.
- [ ] Renombrar una franja no deja intentos huérfanos: el conteo por hora los reubica.

### R100.6 Casos en la pantalla del encuestador

Un caso asignado a un encuestador que todavía no se discó y que, con la configuración nueva, queda cerrado o con próximo intento en el futuro, se libera del puesto.

Criterios de aceptación:

- [ ] El puesto muestra «Este caso ya no corresponde llamarlo: \<motivo>» y pide el siguiente, a más tardar en 10 segundos o en su próxima consulta al servidor.
- [ ] El servidor rechaza discar un caso que no es elegible en ese momento (cerrado, o `disponible_desde` futuro sin agenda vigente), aunque el puesto todavía lo muestre. Cubre la carrera entre el recálculo y el botón Llamar o el disparo automático.
- [ ] La liberación no cuenta como intento ni como disposición.
- [ ] Un caso con la llamada ya originada o conectada no se saca.

### R100.7 Cuotas de entrevista: reabrir los Fuera de Cuota

Cuando una cuota de entrevista deja de estar llena (sube el objetivo o el porcentaje, sube `objetivo_completas`, se desactiva, cambia su condición o bajan sus logradas), los casos cerrados con la disposición de encuesta 6 Fuera de Cuota por esa cuota se reabren y la entrevista empieza de cero.

- Desde C100, el evento de la disposición 6 guarda los identificadores de las cuotas llenas que lo sacaron (las que devuelve `cuotas.evaluar` en `estacion.terminar`).
- Para los casos anteriores a C100, sin ese dato, se deduce: las cuotas de entrevista en que caen sus respuestas.
- Un caso se reabre solo si ninguna de sus cuotas sigue llena.

Criterios de aceptación:

- [ ] El caso reabierto vuelve a pendiente, disponible ya, y se le aplican los topes como a cualquier caso (R100.3).
- [ ] La próxima entrevista arranca desde la primera pregunta, sin respuestas precargadas. Las respuestas anteriores quedan en el historial del caso; no cuentan para cuotas, flujos ni exportación de respuestas vigentes.
- [ ] Un caso Fuera de Cuota que ya activó un suplente no se reabre.
- [ ] Ejemplo: cuota «Mujeres 18–29» de 50 a 60, con 50 logradas y 12 Fuera de Cuota por esa cuota. Los 12 vuelven al pool. Cuando se logra la 60, los siguientes que caigan vuelven a terminar como Fuera de Cuota.
- [ ] Bajar el objetivo de una cuota de entrevista no cierra a nadie por adelantado: se sigue controlando durante la entrevista, como hoy.

### R100.8 Prender y apagar el control de franjas

Hoy no existe: `franja` no tiene campo de activa y el estudio no tiene interruptor (`0003`, `0034`). C100 agrega al estudio un interruptor «Control de franjas», para todo el estudio, prendido por defecto (estudios nuevos y existentes).

|  | Control prendido (como hoy) | Control apagado |
| --- | --- | --- |
| Próximo intento | `calcular_proximo_intento` con franjas, ventana y tope por franja | Hora de la disposición más la espera de la regla |
| Ventana | Rige | No rige |
| Tope por franja | Rige | No rige |
| Tope por caso y por disposición | Rigen | Rigen |
| Franjas definidas | Se usan | Siguen definidas y editables |
| Franja guardada en cada llamada y reportes (R100.5) | Sí | Sí, igual |
| Cierre del día de operación (exclusividad de agendas y reservas, C18 y C23) | Fin de la última franja del día | Igual: se sigue calculando con las franjas definidas |

Criterios de aceptación:

- [ ] Prender o apagar el control dispara el recálculo (R100.1) con el aviso previo (R100.2), y deja el evento `estudio_modificado` con el cambio.
- [ ] Con el control apagado, un caso con «6 No contesta» a las 10:00 y espera de 120 min queda disponible a las 12:00, aunque las 12:00 caigan en la misma franja o fuera de toda franja.
- [ ] Al prender el control, los intentos por franja se cuentan por la hora de cada llamada, incluidas las hechas con el control apagado (R100.3, punto 1). Ejemplo: tope por franja 3 y un caso con 4 llamadas de mañana hechas con el control apagado: su próximo intento va a la tarde; si tampoco le queda tarde, se cierra con `tope_franjas`.
- [ ] Un estudio sin franjas definidas sigue funcionando como hoy (sin franjas no hay control), con el interruptor en cualquier posición.
- [ ] La pantalla del estudio muestra el interruptor junto a las franjas, con la leyenda «Apagado: los reintentos solo respetan la espera; las franjas se usan para reportes y para el cierre del día».

## Requisitos P1 y P2

**P1, si entra en la misma entrega**

- **Estado del recálculo en la pantalla del estudio**: «Recalculando: 4.200 de 12.000 casos» mientras corre, y «Recalculado el 25/12 a las 14:32 por …: 1.240 reprogramados, 35 cerrados, 12 reabiertos» al terminar.
- **Observabilidad**: el recálculo aparece en la sección de Observabilidad con su duración y, si falló, el error y el botón Reintentar. Un recálculo fallido no deja casos a medias: las tandas ya hechas quedan y la siguiente ejecución retoma.

**P2, fuera de esta entrega, pero sin cerrarles la puerta**

- Programar un cambio de configuración para una fecha y hora (por ejemplo, franjas de verano desde el lunes).
- Recalcular a pedido, sin cambiar nada, desde la pantalla del estudio.
- Deshacer el último cambio de configuración con su recálculo.

## Decisiones tomadas

El documento no tiene preguntas abiertas: todas se definieron con Equipos antes de cerrarlo.

| Tema | Decisión |
| --- | --- |
| Alcance del recálculo | Todos los casos del estudio, incluidos los agendados, los reservados y los que están en pantalla sin discar: si ya no corresponde llamarlos, no se llaman |
| Llamadas en curso | No se cortan; su próxima disposición usa las reglas nuevas |
| Hora de una agenda | Se respeta la hora acordada; el recálculo solo decide si el caso se sigue llamando |
| Franjas | Se pueden cambiar con el estudio en campo; en los reportes cada llamada conserva la franja en que se hizo; para reprogramar, los intentos se recuentan por su hora con las franjas nuevas. El control de franjas se prende o apaga para todo el estudio; apagado, los reintentos solo respetan la espera y el cierre del día sigue usando las franjas (R100.8) |
| Bajar un tope | Los casos que ya lo superan se cierran en el recálculo, con el motivo de siempre |
| Subir un tope | Se reabren los casos cerrados por ese tope que con el nuevo todavía tienen intentos; los cerrados por otro motivo no se tocan |
| Cuotas de pool | Sin cambios: ya se evalúan en cada entrega |
| Cuotas de entrevista | Si la cuota se desocupa, los Fuera de Cuota por esa cuota se reabren y la entrevista empieza de cero |
| Casos con suplente activado | No se reabren, ni por tope ni por Fuera de Cuota: el suplente ya ocupa su lugar |
| Aviso previo | Antes de guardar, con los totales de lo que va a pasar |
| Rastro | Un evento por caso tocado y uno de inicio y fin por recálculo |
| Cambios superpuestos | Gana el último |

## Costo, métricas y despliegue

**Costo: del orden de US$0,001 por recálculo, sin infraestructura nueva.** Corre sobre la base que ya está pagada y con el mecanismo de trabajos existente. Las cifras son aproximadas, con precios de lista de Cloud Run Jobs (sin verificar hoy):

| Concepto | Supuesto | Costo aproximado |
| --- | --- | --- |
| Un recálculo de 20.000 casos | 60 s con 1 vCPU y 512 MiB | US$0,001 |
| Un mes con 20 cambios por día | 600 recálculos | menos de US$1, y dentro del nivel gratuito mensual de Cloud Run |
| Cloud SQL | Misma máquina; las tandas de 500 evitan picos | US$0 adicional |

El riesgo no es de plata sino de carga sobre la base mientras corre: por eso las tandas y el criterio de que el pool siga entregando (R100.3).

**Métricas de éxito**

- Cero llamadas originadas a casos que, según la configuración vigente al momento de discar, no correspondía llamar. Se mide cruzando `llamada_originada` con los eventos `caso_recalculado`.
- Recálculo de 20.000 casos terminado en menos de 5 minutos.
- Rechazos de discado por R100.6: se registran y deberían ser pocos; muchos indican que el puesto tarda en enterarse.

**Despliegue**

- Una migración nueva a continuación de `0045_reloj_e_inactividad.sql`, con el relleno de la franja de las llamadas existentes (R100.5).
- Pruebas automáticas que cubran cada criterio de aceptación de R100.1 a R100.7, con los ejemplos de este documento.
- Claude Code entrega su documento de despliegue con los comandos completos: conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden. También actualiza `scripts/verificar_despliegues.py` para que detecte C100.
