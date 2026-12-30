# INVOKE 2 — C105 teléfonos principal y secundarios

Dec 30, 2026 · @Equipos

## Problema y qué existe hoy

Un caso puede tener varios teléfonos, pero el sistema los trata a todos igual: el discador automático hace una llamada por intento y rota entre ellos. C105 distingue el teléfono principal de los secundarios, deja que el estudio decida si el discador automático sigue con los secundarios cuando el principal falla, y le da al encuestador dos botones: llamar a otro número del caso y agregar uno sin discarlo. Lo verificado está en `main`, en `c3ac93d`.

| Tema | Hoy | Dónde |
| --- | --- | --- |
| Varios teléfonos por caso | Sí: `telefono`, `telefono2`… en la guía, guardados con su orden | `invoke.telefono.orden`, `muestra.py` |
| Principal y secundarios | No hay distinción | — |
| Elegir número en manual y en preview sin disparo automático | Sí: un botón «Llamar» por número en la ficha | `estacion.js` |
| Qué número llama el discador automático (disparo automático, power, predictivo) | El menos llamado del caso, una llamada por intento; no encadena números en la misma asignación | `telefono_a_discar` (`0033`) |
| Tope de intentos | Cuenta toda disposición que cuenta como intento, sea al número que sea | `aplicar_evento_caso` |
| Agregar un número | Solo discándolo, con «Otro teléfono del mismo caso» del discado a mano | `agregar_telefono` (`0006`), `estacion.py` |
| Llamar a otro número después de un corte | Solo donde hay botones «Llamar» (manual y preview sin disparo automático) | `estacion.js` |

## Objetivos, no objetivos e historias de usuario

**Objetivos**

1. Todo caso tiene un teléfono principal y, si los tiene, secundarios, y el sistema los trata distinto.
2. En los estudios que lo prenden, un caso cuyo principal no responde se intenta por sus secundarios en la misma asignación, sin intervención del encuestador.
3. Si se corta una llamada, el encuestador puede seguir por otro número del caso, sin perder la entrevista.
4. El encuestador agrega un número que le dan sin tener que discarlo.

**No objetivos**

- **Cambiar el tope de intentos.** Sigue contando cada llamada que cuenta como intento, sea al principal o a un secundario, como hoy.
- **Cambiar el principal desde la pantalla del encuestador.** El principal se define al cargar la guía.
- **Llamar a dos números a la vez.** La cadena es de a una llamada.

**Historias de usuario**

- Como encuestador en manual, quiero ver cuál es el principal y cuáles los secundarios, y elegir a cuál llamar.
- Como responsable del estudio, quiero decidir si el discador automático sigue con los secundarios cuando el principal no contesta, está ocupado, fuera de servicio o atiende un contestador.
- Como encuestador, si se corta la llamada en medio de la encuesta, quiero llamar a otro número del caso y seguir donde estaba.
- Como encuestador, si la persona me da otro número, quiero agregarlo al caso sin llamarlo en ese momento.
- Como administrador, al cargar una guía, quiero indicar qué columna es el teléfono principal y cuáles son secundarias.

## La cadena de discado automático

![Diagram: Si el principal no da resultado, la cadena sigue por los secundarios (cadena de discado automático · 2 decisiones, 1 vuelta)](images/chart-8a9ad9212988aeb9.png)

+ Con el parámetro del estudio prendido. Apagado, se llama solo al principal.
+ Se asigna el caso
+ Llamar al principal
+ ¿Sin resultado? · 3, 6, 7, 8, 9 o 31
+ Sigue el flujo normal
+ ¿Queda un secundario y hay intentos?
+ Llamar al siguiente secundario
+ Reprogramar con la regla del principal (highlighted)
+ Si se llegó al tope por caso, el caso se cierra por tope.
+ Se asigna el caso → Llamar al principal
+ Llamar al principal → ¿Sin resultado?
+ ¿Sin resultado? → Sigue el flujo normal: no
+ ¿Sin resultado? → ¿Queda un secundario y hay intentos?: sí
+ ¿Queda un secundario y hay intentos? → Llamar al siguiente secundario: sí
+ Llamar al siguiente secundario → ¿Sin resultado?: su resultado
+ ¿Queda un secundario y hay intentos? → Reprogramar con la regla del principal: no

Cada llamada de la cadena cuenta como intento. La reprogramación final usa la regla del principal aunque el último número haya dado otro resultado (R105.3).

## Requisitos P0

### R105.1 Principal y secundarios

- Cada teléfono de un caso es **principal** o **secundario**. Hay exactamente un principal por caso que tenga teléfonos.
- **Al cargar una guía**, en el mapeo de columnas, se elige cuál columna de teléfono es el principal; las demás columnas de teléfono son secundarias. Por defecto viene marcada la primera.
- **Casos ya cargados:** la migración marca como principal el de orden 1 y como secundarios los demás.
- **La ficha del puesto y la de la sala** muestran el principal primero, con el rótulo «Principal», y los secundarios después, con «Secundario» y quién lo agregó si no vino en la guía.

Criterios de aceptación:

- [ ] Una guía con `telefono` y `telefono2`, eligiendo `telefono2` como principal, carga casos con `telefono2` principal y `telefono` secundario.
- [ ] Después de la migración, cada caso existente con teléfonos tiene un solo principal: el de orden 1.
- [ ] En manual y en preview sin disparo automático, el encuestador sigue eligiendo a qué número llamar, con un botón «Llamar» por número, ahora rotulados.

### R105.2 Parámetro del estudio: llamar a los secundarios automáticamente

El estudio suma el parámetro «Llamar automáticamente a los teléfonos secundarios», apagado por defecto. Rige en preview con disparo automático, en power y en predictivo.

| Parámetro | Qué llama el discador automático en cada asignación |
| --- | --- |
| Apagado | Solo el principal. Los secundarios se llaman solo a mano (R105.4) |
| Prendido | El principal; si no da resultado, los secundarios en cadena, en su orden (R105.3) |

- Si el principal no se puede discar (lista negra, número prohibido, tipo no habilitado en el estudio), el primer secundario discable hace de principal para ese caso, con el parámetro prendido o apagado. Así un caso no queda sin llamar por su principal.
- Cambiar el parámetro queda en `estudio_modificado` y rige desde la próxima asignación.

### R105.3 La cadena de discado automático

Con el parámetro prendido, después de que el caso se asigna (o el pacer lo toma, en predictivo):

1. Se llama al principal.
2. Si su disposición de teléfono es **3 Ocupado**, **6 No contesta**, **7 Fuera de servicio**, **8 Desconectado**, **9 Contestador verificado** o **31 Contestador detectado**, se llama enseguida al siguiente secundario discable, sin soltar el caso. La disposición la pone el encuestador o el sistema (AMD, sin respuesta), como hoy.
3. Lo mismo con cada secundario, en su orden, hasta que uno da otro resultado o no quedan números.
4. Cualquier otro resultado (por ejemplo, contesta) corta la cadena y el caso sigue su flujo normal.
5. Si la cadena termina sin éxito, el caso se reprograma con la **regla de la disposición del principal**: su espera, su ventana y su tope por disposición.

- Cada llamada de la cadena es una llamada propia, con su `llamada_originada` y su disposición, y **cuenta para el tope de intentos por caso**. Si el tope se alcanza a mitad de la cadena, la cadena se corta y el caso se cierra por tope, como hoy.
- En predictivo, el pacer origina la llamada siguiente sin pasar por un encuestador, dentro del tope global de llamadas simultáneas (C90).
- Un secundario en la lista negra o prohibido se saltea.

Criterios de aceptación:

- [ ] Ejemplo: principal «6 No contesta», secundario 1 «3 Ocupado», secundario 2 contesta. Hay tres llamadas, el caso suma tres intentos y la entrevista sigue en la tercera.
- [ ] Ejemplo: principal «3 Ocupado», único secundario «6 No contesta». El caso suma dos intentos y se reprograma con la regla de Ocupado (la del principal), no con la de No contesta.
- [ ] Ejemplo: tope por caso 5, el caso lleva 4 intentos y tiene principal y dos secundarios. El principal no contesta: el caso llega a 5 y se cierra por tope sin llamar a los secundarios.
- [ ] Con el parámetro apagado, un caso con secundarios hace una sola llamada al principal por asignación.

### R105.4 «Llamar a otro número» después de un corte

Cuando una llamada termina y el caso sigue en la pantalla del encuestador, en cualquier modo, aparece el botón «Llamar a otro número». Abre la lista de los otros teléfonos discables del caso (secundarios y, si la llamada fue a un secundario, también el principal) y llama al que elija.

- Si la llamada que se cortó ya estaba en entrevista, la entrevista **sigue donde quedó** en la llamada nueva: mismas respuestas, misma pantalla.
- La llamada nueva cuenta para el tope de intentos.
- No aparece si el caso no tiene otro número discable.

Criterios de aceptación:

- [ ] Ejemplo: en power, la llamada al principal se corta en la pantalla 5. El encuestador toca «Llamar a otro número», elige el secundario, la persona atiende y la entrevista sigue en la pantalla 5.
- [ ] El botón está en manual, preview, power y predictivo.

### R105.5 «Agregar teléfono» desde la pantalla del encuestador

Con un caso asignado, el encuestador puede agregar un número sin discarlo.

- Se valida con la misma regla que el discado a mano (`clasificar_numero`): número prohibido, lista negra y tipo no habilitado se rechazan con su motivo; si el número ya está en otro caso del estudio, se avisa y no se agrega.
- Se agrega como **secundario**, al final, con `agregar_telefono` y su evento `telefono_agregado` con el encuestador como autor.
- Queda disponible enseguida para «Llamar» y «Llamar a otro número», y para la cadena en las asignaciones siguientes.

Criterios de aceptación:

- [ ] Agregar «099 123 456» a un caso lo muestra en la ficha como secundario, con el nombre del encuestador.
- [ ] Un número en la lista negra no se agrega y el puesto dice por qué.
- [ ] Sin caso asignado, el botón no aparece.

## P1, P2 y decisiones tomadas

**P1, si entra en la misma entrega**

- El detalle de llamadas (C32) y la auditoría de caso (C102) suman si cada llamada fue al principal o a un secundario.
- Un indicador en el tablero: completas logradas en un secundario.

**P2, fuera de esta entrega**

- Que el supervisor cambie el principal de un caso desde la sala.
- Que el encuestador marque un secundario como «mejor número» para el próximo intento.

**Decisiones tomadas.** El documento no tiene preguntas abiertas: todas se definieron con Equipos antes de cerrarlo.

| Tema | Decisión |
| --- | --- |
| Cuál es el principal | Se elige al mapear la guía; por defecto, la primera columna de teléfono. Los casos ya cargados: el de orden 1 |
| Cuándo se llama a los secundarios en automático | Con el parámetro del estudio prendido, en la misma asignación, en cadena |
| Qué hace pasar al número siguiente | 3 Ocupado, 6 No contesta, 7 Fuera de servicio, 8 Desconectado, 9 Contestador verificado, 31 Contestador detectado |
| Reprogramación al terminar la cadena sin éxito | Con la regla de la disposición del principal |
| Tope de intentos | Cuenta cada llamada, al principal o a un secundario |
| Principal no discable | Lo reemplaza el primer secundario discable |
| Llamada cortada en entrevista | «Llamar a otro número» sigue la entrevista donde quedó |
| Números agregados por el encuestador | Secundarios, validados como el discado a mano; uno que ya está en otro caso no se agrega |

## Costo, métricas y despliegue

**Costo: US$0 de infraestructura.** No hay servicios nuevos. Lo que cambia es la telefonía, solo en los estudios que prendan la cadena:

- Las llamadas que no se atienden no se cobran por minuto con Antel. El costo extra son los minutos de las llamadas que se atienden en un secundario, que de otro modo no se habrían hecho en esa asignación.
- Cada eslabón ocupa un canal mientras timbra, dentro del tope global de 30. En predictivo, eso baja un poco la capacidad disponible para otros casos durante los segundos de timbre.
- La cadena gasta intentos más rápido: un caso con tres números puede usar tres en una asignación. Conviene revisar el tope por caso de los estudios que la prendan.

**Métricas de éxito**

- En los estudios con la cadena prendida, sube la tasa de contacto por asignación frente a las semanas anteriores.
- Cantidad de entrevistas retomadas con «Llamar a otro número» después de un corte.
- Cero casos con más de un principal (un test y una consulta de control).

**Despliegue**

- Una migración nueva a continuación de la última aplicada: la marca de principal en `invoke.telefono` (con su relleno: el de orden 1), el parámetro del estudio, la cadena en la selección de teléfono (`telefono_a_discar`, `reservar_casos_pacer`) y en la reprogramación (`aplicar_evento_caso`). Los GRANT nuevos van a `db/accesos_esperados.txt` (regla 5).
- Cambian el puesto (web), Functions y el `pacer`; los motores del cuestionario no se tocan.
- Pruebas automáticas para cada criterio de aceptación, con los ejemplos de este documento.
- Claude Code entrega `docs/DESPLIEGUE - C105 teléfonos principal y secundarios.md` con los comandos completos: conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden. La suma a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py` (regla 14).
- Si el despliegue reinicia el `pacer` o `ari`, corta las llamadas en curso: conviene hacerlo fuera de horario.

## C106 Un cuestionario en varios estudios

Hoy cada cuestionario pertenece a un solo estudio: `invoke.cuestionario` tiene `estudio_id` y sus versiones se numeran por estudio (`UNIQUE (estudio_id, version)`, `0005`). Para usar el mismo cuestionario en otro estudio hay que copiarlo, y cada copia se mantiene por separado. C106 hace que el cuestionario exista por sí mismo y se elija en qué estudios se usa: un cuestionario, muchos estudios; un estudio, un cuestionario.

### R106.1 El cuestionario, independiente del estudio

- El cuestionario tiene nombre propio y sus versiones. Cada estudio apunta al cuestionario que usa.
- Una versión publicada sigue sin modificarse, y cada respuesta sigue atada a la versión con que se tomó.
- **Migración:** cada cuestionario actual pasa a ser un cuestionario con su historial de versiones, usado solo por su estudio de siempre. No cambia ninguna respuesta ni ningún conteo; se compara antes y después, como en las guías anteriores.

Criterios de aceptación:

- [ ] Después de la migración, cada estudio sigue con el mismo cuestionario y la misma versión vigente, y sus entrevistas y exportaciones no cambian.
- [ ] El editor muestra, arriba, «Usado en: BCO-2026, SOC-2026» con los estudios que lo usan.

### R106.2 Elegir en qué estudios está

- Desde el editor del cuestionario se agregan o se quitan estudios. Desde la pantalla del estudio se elige el cuestionario de una lista con buscador.
- **Se puede cambiar en cualquier momento**, también con el estudio en campo:
  - una entrevista ya empezada (incluida una parcial que se retoma) sigue con el cuestionario y la versión con que empezó;
  - las entrevistas nuevas usan el cuestionario nuevo.
- Antes de confirmar el cambio, el sistema avisa: cuántas entrevistas tiene el estudio con el cuestionario anterior, que la base va a mezclar dos estructuras, y qué cuotas de entrevista del estudio quedan sin su variable. El cambio queda en `estudio_modificado`.

Criterios de aceptación:

- [ ] Un estudio con 50 entrevistas cambia de cuestionario: las 50 conservan sus respuestas y su versión; la entrevista 51 usa el nuevo.
- [ ] Una parcial empezada con el cuestionario anterior se retoma con ese cuestionario.
- [ ] El aviso lista la cuota «Usa la app» si su variable `P_APP` no existe en el cuestionario nuevo.

### R106.3 Publicar rige en todos los estudios a la vez

Al publicar una versión nueva, el editor muestra los estudios que usan el cuestionario, marca cuáles están en campo y lista, por estudio, las cuotas de entrevista que quedarían sin su variable. Hay que confirmar. Desde ese momento, las entrevistas nuevas de todos esos estudios usan la versión nueva; las empezadas siguen con la suya.

Criterios de aceptación:

- [ ] Un cuestionario usado por dos estudios en campo: publicar pide confirmar con los dos nombres, y la siguiente entrevista de cada uno usa la versión nueva.
- [ ] Si una pregunta usada por una cuota de otro estudio se borró o renombró, el aviso lo dice antes de confirmar.

### R106.4 Exportar un estudio con dos cuestionarios

- La exportación del estudio trae todas las variables de los dos cuestionarios. Cada caso deja vacías las del cuestionario que no usó.
- Suma las columnas `cuestionario` y `version_cuestionario` (hoy ya existe `version_cuestionario`).
- Una variable con el mismo nombre y el mismo tipo en los dos va en una sola columna. Con el mismo nombre y distinto tipo, va en dos columnas, cada una con el nombre del cuestionario como sufijo, y la ficha de variables lo explica.

Criterios de aceptación:

- [ ] Un estudio de un solo cuestionario exporta igual que hoy, más la columna `cuestionario`.
- [ ] Con dos cuestionarios, cada fila trae el nombre y la versión del que usó.

### Decisiones de C106

| Tema | Decisión |
| --- | --- |
| Relación | Un cuestionario en muchos estudios; un estudio usa un cuestionario |
| Publicar | Rige en todos los estudios que lo usan a la vez, con aviso de cuáles y confirmación |
| Cambiar el cuestionario de un estudio | En cualquier momento; lo empezado sigue con su cuestionario |
| Cuotas que pierden su variable | Se avisan antes de confirmar; no bloquean |
| Exportación con dos cuestionarios | Unión de variables, con el cuestionario y la versión de cada caso |

**Costo:** US$0 de infraestructura. Es un cambio de modelo en la base, el editor y la exportación.

## C107 Tipos de pausa

Hoy la pausa ya guarda un motivo en el evento `estado_participante`, pero solo lo usan las pausas automáticas: `inactividad` (C99, `0045`) y `no_atendio` (`sesiones.py`). Cuando el encuestador se pone en pausa, no dice por qué. C107 suma tipos de pausa administrables, que el encuestador elige al pausar, con dos efectos: la sala y los informes los ven, y cada tipo decide si cuenta como horas trabajadas para el jornal de C104.

### R107.1 Tipos de pausa en Administración

| Campo | Contenido |
| --- | --- |
| Nombre | Lo que ve el encuestador |
| Activo | Un tipo inactivo no se ofrece; un tipo usado no se borra, se desactiva |
| Cuenta como horas trabajadas | Sí o no (R107.4) |
| Minutos máximos | Opcional (R107.3) |
| Orden | El orden en la lista del puesto |

De arranque:

| Tipo | Cuenta como horas trabajadas | Minutos máximos | Editable |
| --- | --- | --- | --- |
| Almuerzo | No | — | Sí |
| Capacitación | Sí | — | Sí |
| Inactividad (automática, C99) | Sí, como hoy | — | No: del sistema |
| No atendió (automática) | Sí, como hoy | — | No: del sistema |

Criterios de aceptación:

- [ ] Solo administración crea, edita y desactiva tipos. Cada cambio queda como hecho, con quién.
- [ ] Los tipos del sistema se ven en la lista pero no se editan ni se ofrecen al encuestador.

### R107.2 El encuestador elige el tipo al pausar

- Al tocar «Pausa» o «Pausa al terminar», el puesto pide el tipo, de la lista de tipos activos. Sin tipo no se pausa.
- El tipo viaja en el `motivo` del evento `estado_participante`, junto con su identificador.
- Para cambiar de tipo, el encuestador vuelve a disponible y pausa de nuevo.

Criterios de aceptación:

- [ ] «Pausa al terminar» pide el tipo al tocarlo, y la pausa empieza con ese tipo al terminar el caso.
- [ ] Un tipo desactivado deja de ofrecerse, pero las pausas ya hechas con él siguen mostrándolo.

### R107.3 La sala ve el tipo y la duración

- La card del encuestador en pausa muestra el tipo y cuánto lleva: «Almuerzo · 18 min».
- Si el tipo tiene minutos máximos y se pasan, la card lo marca: «Almuerzo · 42 min de 30», con el color de aviso. No corta la pausa ni saca al encuestador.

### R107.4 Horas trabajadas

- **Horas trabajadas** = tiempo logueado de C99 menos el tiempo en pausas de tipos que no cuentan como horas trabajadas.
- El informe de inactividad (C99) suma, por encuestador y día, el tiempo en cada tipo de pausa y las horas trabajadas, además del tiempo logueado de hoy, que no cambia.
- **C104 pasa a usar las horas trabajadas** para el mínimo de horas del jornal, en lugar de todo el tiempo logueado. Esto cambia la decisión «Horas para el mínimo» de C104 y la función de cálculo que la implementa.

Criterios de aceptación:

- [ ] Ejemplo: Ana estuvo logueada 5 h, con 45 min de Almuerzo y 30 min de Capacitación. Sus horas trabajadas son 4 h 15 min; con un mínimo de 4 h, cobra el complemento.
- [ ] El mismo día con 1 h 30 min de Almuerzo da 3 h 30 min trabajadas: no cobra complemento.
- [ ] Un mes ya cerrado en C104 no cambia; si se reabre, se recalcula con las horas trabajadas.

### Decisiones de C107

| Tema | Decisión |
| --- | --- |
| Tipos iniciales | Almuerzo (no cuenta) y Capacitación (cuenta); las pausas automáticas quedan como tipos del sistema, que cuentan |
| Quién los administra | Administración |
| Cuentan como horas trabajadas | Se configura por tipo |
| Duración máxima | Opcional por tipo; pasarla solo marca la card en la sala |
| Efecto en C104 | El mínimo de horas usa las horas trabajadas |

**Costo:** US$0 de infraestructura.

## Despliegue de C106 y C107

Mismas reglas que C105: migraciones nuevas a continuación de la última aplicada, con los GRANT en `db/accesos_esperados.txt`; pruebas automáticas por criterio de aceptación, y la guía de despliegue en `docs/` con los comandos completos (conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden), sumada a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py` (regla 14). C107 exige C104 aplicado. La migración de C106 compara conteos y cuestionarios antes y después.
