# INVOKE 2 — C101 respuestas que quedan fuera del recorrido

Dec 25, 2026 · @Equipos

## Problema y cómo funciona hoy

Cuando el encuestador vuelve atrás y cambia una respuesta que provoca un salto, las respuestas de las preguntas que el nuevo recorrido saltea siguen siendo vigentes para todo el sistema hasta que el caso termina como Completa. Mientras tanto, el flujo, las condiciones y las cuotas las siguen leyendo, y si el caso termina de otra forma quedan en la base y en la exportación. C101 hace que solo cuente lo que está en el recorrido actual. Lo verificado está en `main`, en `edf189b`.

**Cómo funciona hoy (C52):**

- El puesto guarda en `invoke.respuesta` las preguntas visibles de cada pantalla al avanzar (`paraGuardar` en `estacion.js`). Al volver atrás y cambiar, lo contestado en la rama abandonada sigue en `respuesta_vigente`.
- Al aceptar una **Completa**, `_validar_fin(..., descartar=True)` en `estacion.py` rehace el recorrido con `Motor.recorrer`. Por cada variable de `fuera_de_recorrido` agrega un nulo y deja el evento `respuesta_descartada` con el valor anterior.
- Con `fuera_de_recorrido: "conservar"` en el cuestionario no se descarta nada, y la exportación suma la columna `fuera_de_recorrido` (`exportacion.py`).

**Tres huecos:**

| Hueco | Dónde | Consecuencia |
| --- | --- | --- |
| 1. El descarte corre solo con Completa | `_validar_fin` se llama con `descartar=True` solo desde la ruta de Completa; las demás llamadas no descartan | Terminación por filtro, Fuera de Cuota, rechazo durante la encuesta o interrumpida: las respuestas de la rama abandonada quedan en la base y en la exportación |
| 2. El flujo lee respuestas salteadas | `Motor.recorrer`, `siguiente` y las condiciones reciben todas las respuestas guardadas; el motor del navegador es gemelo (regla 9) | Una pantalla posterior cuya condición mira una pregunta salteada se muestra o se oculta según el valor viejo. Al completar, la pregunta salteada se borra pero lo contestado por su culpa queda: datos inconsistentes |
| 3. Las cuotas de entrevista leen respuestas salteadas | `evaluar_cuotas` combina `caso_respuestas` (todas las vigentes) con las de la pantalla actual | Un caso puede terminar como Fuera de Cuota por una respuesta que ya no vale |

**La prueba del hueco 2**, con el motor Python sobre `schemas/ejemplos/satisfaccion_clientes.json` (bloque ATENCION sin aleatorizar):

1. Se cambió la condición de `S_GRILLA` a «P\_APP = 1».
2. Respuestas finales: P\_WEB = 3 («No la usa», salta a `S_CANALES` y saltea `S_APP`).
3. Sin P\_APP guardada, `recorrer` visita `S_FILTRO, S_SUC, S_WEB, S_CANALES, S_CIERRE`.
4. Con P\_APP = 1 guardada de un primer recorrido, visita además `S_GRILLA`, y `fuera_de_recorrido` devuelve solo `P_APP`. Al completar se borra P\_APP y queda la grilla contestada.

El hueco 3 se deduce del código; no se probó.

## Objetivos y no objetivos

**Objetivos**

1. Los saltos, las condiciones, los textos que citan respuestas, las fórmulas y las cuotas de entrevista leen solo las respuestas del recorrido actual, en el puesto y en el servidor.
2. Ningún caso, termine como termine, queda en la base ni en la exportación con respuestas de una rama abandonada (salvo con `conservar`, marcadas).
3. Si el encuestador vuelve a la rama original, recupera lo que había contestado.
4. Equipos sabe qué casos ya tomados están afectados y puede limpiar los que no son completas.

**No objetivos**

- **Corregir completas ya tomadas con datos inconsistentes.** No se puede sin volver a preguntar; solo se señalan.
- **Cambiar cómo se arman los saltos en el editor.** El lenguaje del cuestionario no cambia.
- **Cuotas de pool.** No leen respuestas; no les afecta.

## Historias de usuario

- Como encuestador, si vuelvo atrás y cambio una respuesta que salta preguntas, quiero que lo que sigue dependa solo del recorrido nuevo, para no hacer preguntas que no corresponden.
- Como encuestador, si me equivoqué y vuelvo a la opción original, quiero ver lo que ya había contestado, para no repreguntar.
- Como encuestador, quiero que el sistema no me saque un caso como Fuera de Cuota por una respuesta que ya cambié.
- Como responsable de procesamiento, quiero que la base exportada no tenga respuestas de ramas abandonadas en ningún caso, para no limpiarlas a mano.
- Como administrador, quiero un informe de los casos ya tomados que están afectados, y poder limpiar los que no son completas, para entregar bases coherentes de estudios en curso.

**Casos borde**

- Una pregunta salteada que además está oculta (C98): lo contestado antes de ocultarla se sigue conservando, como hoy.
- Vueltas (C38): una respuesta de una vuelta que deja de existir (se desmarcó la marca) está fuera del recorrido.
- Propiedades de la guía: no son respuestas del cuestionario y no se tocan. Una pregunta precargada que queda fuera del recorrido se trata como cualquier otra (su marca de C85 queda en «No se vio»).

## Requisitos P0

### R101.1 El flujo lee solo el recorrido actual

En cada paso, los dos motores (`cuestionario.py` y `motor.js`, regla 9) calculan el recorrido desde la primera pantalla con las respuestas guardadas, y todo lo que evalúan usa solo las respuestas de las pantallas de ese recorrido: saltos por opción, saltos de pantalla, `mostrar_si`, filtros de opciones, listas desde otra pregunta, vueltas, textos con `{VARIABLE}`, fórmulas y validaciones. Una respuesta guardada fuera del recorrido vale como no contestada.

Criterios de aceptación:

- [ ] La prueba de la sección anterior entra en la batería compartida (`tests/compartidos/`): con P\_APP = 1 guardada y P\_WEB = 3, `recorrer` no visita `S_GRILLA` y `fuera_de_recorrido` devuelve `P_APP`, `G.a` y `G.b` si estaban guardadas. Python y JS dan la misma salida.
- [ ] La validación del servidor (`_validar_fin`) usa la misma regla: una completa no se acepta ni se rechaza por una respuesta fuera del recorrido.
- [ ] Entre pantallas no se agrega demora perceptible: el cálculo del recorrido en el servidor tarda menos de 100 ms para un cuestionario de 150 preguntas con vueltas.

### R101.2 Recuperar lo contestado al volver a la rama original

Las respuestas fuera del recorrido no se borran mientras dura la entrevista: se guardan y no cuentan. Si el encuestador vuelve a elegir la opción que llevaba a esa rama, las preguntas aparecen con lo que había contestado.

Criterios de aceptación:

- [ ] P\_WEB = 1, se contesta P\_APP = 1, se vuelve, P\_WEB = 3, se vuelve otra vez, P\_WEB = 1: la pantalla de P\_APP muestra 1.
- [ ] Si la entrevista se corta y se retoma (Recall, Retomar), las respuestas fuera del recorrido que se conservaron (R101.4) también reaparecen al volver a esa rama.

### R101.3 Las cuotas de entrevista leen solo el recorrido actual

El control de cuotas en vivo (`evaluar_cuotas`, ruta `/api/estacion/casos/{caso}/cuotas`) y el chequeo de Fuera de Cuota en `estacion.terminar` evalúan las cuotas con las respuestas del recorrido actual, no con todas las vigentes.

Criterios de aceptación:

- [ ] Cuota llena «Usa la app = 1». P\_APP = 1 guardada y después salteada por P\_WEB = 3: el caso no termina como Fuera de Cuota.
- [ ] El conteo de logradas (`cuota_avance`) no cambia: cuenta completas, cuyas respuestas ya quedan limpias por R101.4.

### R101.4 Descartar en cualquier final

El descarte de C52 corre con **cualquier** final del cuestionario, no solo con Completa: terminación por el flujo, Fuera de Cuota, rechazo o cualquier disposición de encuesta con la que se cierre la entrevista, e interrumpida.

- **Completa y finales que cierran el cuestionario:** se descartan todas las respuestas de pantallas fuera de `visitadas`, como hoy.
- **Interrumpida** (la entrevista no llegó al final): se recorre desde el principio hasta donde llega el recorrido con las respuestas actuales. Se descartan las de pantallas salteadas dentro de ese tramo. Las de pantallas posteriores al punto de corte se conservan para cuando se retome.
- Cada descarte deja, como hoy, un nulo en `invoke.respuesta` y el evento `respuesta_descartada` con el valor anterior.
- Con `fuera_de_recorrido: "conservar"` no se descarta en ningún final, y la exportación marca las variables en la columna `fuera_de_recorrido`. Aun así, R101.1 y R101.3 rigen: no cuentan para el flujo ni para las cuotas.

Criterios de aceptación:

- [ ] Un caso que termina como Fuera de Cuota, rechazo o terminación por filtro no exporta respuestas de ramas abandonadas.
- [ ] Ejemplo de interrumpida: se llegó a la pantalla 10, se volvió a la 3, se cambió una respuesta que salta a la 7 y se cortó en la 8. Se descartan las respuestas de las pantallas 4 a 6; las de 9 y 10 se conservan.
- [ ] Con `conservar`, la exportación de un caso no completo también lista sus variables fuera del recorrido.

### R101.5 Informe de casos ya tomados y limpieza opcional

La pantalla del estudio (sección de exportación o de calidad, a criterio de Claude Code) suma el informe «Respuestas fuera del recorrido», que recorre los casos ya tomados con el motor nuevo.

| Tipo de caso | Qué muestra | Qué se puede hacer |
| --- | --- | --- |
| No completo con respuestas fuera del recorrido | Caso, disposición, variables y valores | **Limpiar**: aplica el descarte de R101.4, con su nulo y su evento |
| Completa inconsistente (visitó una pantalla solo porque una respuesta salteada la habilitó) | Caso, la pantalla de más y la respuesta salteada que la habilitó | Solo se señala: no se puede corregir sin volver a preguntar |

Criterios de aceptación:

- [ ] Solo un administrador puede limpiar. La limpieza se confirma con el total de casos y variables, y deja el evento de estudio `limpieza_fuera_de_recorrido` con quién la hizo.
- [ ] El informe se descarga en Excel.
- [ ] Un estudio con `conservar` muestra el informe pero no ofrece limpiar.
- [ ] Para un estudio de 5.000 casos el informe tarda menos de 1 minuto; si tarda más, se arma en segundo plano y avisa al terminar.

## Requisitos P1 y P2

**P1, si entra en la misma entrega**

- **Aviso al encuestador.** Cuando un cambio deja respuestas fuera del recorrido, el puesto muestra una línea discreta: «Este cambio deja 4 respuestas fuera del recorrido. Si volvés a la opción anterior, se recuperan». No frena el avance.
- **Simulación del editor.** La simulación del cuestionario en el editor muestra las respuestas que quedan fuera del recorrido al volver atrás, igual que el puesto.

**P2, fuera de esta entrega**

- Que el validador del editor avise cuando una condición lee una pregunta que puede quedar salteada por un salto anterior, para revisar el diseño antes de publicar.

## Decisiones tomadas

El documento no tiene preguntas abiertas: todas se definieron con Equipos antes de cerrarlo.

| Tema | Decisión |
| --- | --- |
| Qué cuenta durante la entrevista | Solo las respuestas del recorrido actual, para el flujo, los textos, las fórmulas y las cuotas |
| Respuestas salteadas durante la entrevista | Se guardan sin contar; si se vuelve a la rama original, reaparecen |
| Finales en que se descarta | Todos. En una interrumpida, solo lo salteado dentro del tramo recorrido; lo posterior al corte se conserva |
| Casos ya tomados | Informe por estudio; limpieza opcional de las no completas por un administrador; las completas inconsistentes solo se señalan |
| Opción `conservar` | Se mantiene: no se descarta y se marca en la exportación, pero igual no cuenta para el flujo ni las cuotas |
| Camino descartado | Borrar al cambiar la respuesta: pierde trabajo si el encuestador vuelve atrás |

## Costo, métricas y despliegue

**Costo: US$0 de infraestructura.** Es código en los dos motores, en el puesto y en el servidor. Recalcular el recorrido en cada pantalla usa CPU de la instancia que ya existe; el límite de 100 ms de R101.1 evita que se note. El informe de R101.5 corre en la misma instancia o, si es largo, con el mecanismo de trabajos que ya existe (Cloud Run Job), del orden de US$0,001 por ejecución.

**Métricas de éxito**

- Cero casos exportados, de cualquier disposición, con respuestas fuera del recorrido sin marcar (se mide con el propio informe de R101.5 sobre casos posteriores al despliegue).
- Cero completas nuevas inconsistentes.
- Los Fuera de Cuota posteriores al despliegue tienen, todos, su cuota cumplida con respuestas del recorrido.

**Despliegue**

- El tipo de evento `limpieza_fuera_de_recorrido` va en una migración nueva, a continuación de la última aplicada (regla 4: `invoke.evento` restringe sus tipos con un CHECK).
- El cambio de semántica va en `cuestionario.py`, `motor.js` y la batería compartida, regenerada con `generar_motor.py` y con el diff revisado (regla 9).
- Pruebas automáticas para cada criterio de aceptación de R101.1 a R101.5.
- Claude Code entrega `docs/DESPLIEGUE - C101 respuestas fuera del recorrido.md` con los comandos completos: conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden. También la suma a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py` (regla 14).
- No corta llamadas, pero conviene desplegar fuera del horario de campo: un puesto con la web vieja y el servidor nuevo podría mostrar una pantalla que el servidor después no valida.
