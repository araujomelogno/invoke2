# C64 a C69 discado por estudio, franjas por día y vocabulario del editor

Dec 18, 2026 · @Equipos

Seis pedidos para INVOKE 2, surgidos de la sesión de ideación del 18 de diciembre. Un séptimo se descartó durante la discusión al comprobar que ya está implementado.

## Resumen

| Pedido | Qué | Dónde pega | Tamaño |
| --- | --- | --- | --- |
| C64 | El estudio declara qué tipos de número puede discar | Base, API, administración | Mediano |
| C65 | «Que la retome yo» viene desmarcada | Puesto | Chico |
| C66 | Botón Cambiar de estudio | Puesto | Mediano |
| C67 | Franjas por tipo de día, congeladas al empezar | Base, API, administración, reportes | Grande |
| C68 | Nombres de disposición en el editor | Editor, API | Mediano |
| C69 | «Aleatorizar» como único término | Editor | Chico |

C67 es el único que toca la base de forma que afecta reportes históricos, y por eso lleva una restricción propia. C65 y C69 son de una tarde. Los otros tres son de tamaño medio y no dependen entre sí: se pueden implementar y desplegar en cualquier orden.

## C64 — El estudio declara qué tipos de número puede discar

### El problema no es el que parece

El pedido original fue «impedir llamadas internacionales salvo que el estudio las habilite». Al revisar el código resultó que **hoy no se puede llamar al exterior en ningún estudio**.

Un número solo se disca si coincide con el `patron` de algún `invoke.tipo_numero`, y los cinco tipos del catálogo son nacionales: fijo `^[24][0-9]{7}$`, celular `^9[0-9]{7}$`, gratuito, tarifado y corto. La normalización saca el `598` o el `00598` y lo que queda tiene que ser de algún tipo. Un `+5411...` normaliza a `5411...`, no coincide con nada, y se rechaza tanto en la carga de la guía como en el discado manual.

Así que el candado ya está. Lo que falta es **la llave**: una forma de habilitarlo cuando haga falta, por estudio, y que quede registrado quién lo habilitó.

Y eso cambia la forma de la solución. Un interruptor «internacional sí/no» habilita el mundo entero de una vez: el día que haya que llamar a Buenos Aires, un dedo mal puesto en la muestra puede terminar discando un satelital. En cambio, si el estudio declara **qué tipos de número puede discar**, el riesgo queda acotado a lo que de verdad se va a llamar, y de paso se puede apagar 0900 en un estudio donde nadie tiene por qué llamar a un número tarifado. Es el mismo trabajo.

### Requisitos

**R64.1 — Permiso por estudio sobre el catálogo global.** `invoke.tipo_numero` sigue siendo el catálogo de telefonía, común a todos los estudios. Encima de él, una tabla nueva dice qué tipos puede discar cada estudio. Un estudio recién creado arranca con los tipos marcados como predeterminados en el catálogo, que son los nacionales de hoy.

**R64.2 — El control vive en la base.** Por regla 3, la restricción se aplica donde ya se arma la cadena de discado a partir de la plantilla del tipo, no en Python y no en la pantalla. Así queda cubierto el discador automático y el discado manual con el mismo código, y una ruta nueva no puede saltearlo.

**R64.3 — La carga de guía rechaza y explica.** Un teléfono de un tipo que el estudio no habilita entra en `rechazadas` con el motivo, igual que hoy entran los que no coinciden con ningún tipo. El motivo tiene que distinguir «no es un teléfono válido» de «es de un tipo que este estudio no disca»: son dos problemas distintos para quien carga la muestra.

**R64.4 — El discado manual rechaza y explica.** Mismo criterio, con el mensaje en la pantalla del encuestador.

**R64.5 — Los internacionales entran como tipos del catálogo.** Con su propio patrón y su propia plantilla de discado, que no es `PJSIP/+598{numero}@trunk`. Qué países entran es una decisión de Equipos (ver preguntas abiertas).

**R64.6 — Cambiar el permiso deja rastro.** Quién lo cambió y cuándo, como ya hace el catálogo de propiedades de guía con `propiedad_guia_cambio`. Habilitar llamadas caras es una decisión que alguien toma, no un estado que aparece solo.

**R64.7 — `numero_prohibido` sigue por encima de todo.** El 911 y los números de emergencia no se discan aunque su tipo esté habilitado.

### Costo

Este pedido existe por el costo, así que conviene decirlo explícito. Hoy Twilio cobra **US$ 0,3255 por minuto** a celular uruguayo y **US$ 0,1045** a fijo. Las tarifas internacionales varían enormemente por destino y algunas superan el dólar por minuto. Antes de habilitar un tipo internacional en un estudio hay que mirar la tarifa de ese destino en la página de precios de Twilio: no hay un número único que sirva de referencia.

La pantalla de administración debería mostrar esa advertencia al habilitar un tipo internacional, sin inventar una cifra.

### Criterios de aceptación

- Dado un estudio con los tipos predeterminados, cuando se carga una guía con un número argentino, entonces esa fila entra en `rechazadas` con el motivo de tipo no habilitado, y el resto de la guía carga normal.
- Dado ese mismo estudio, cuando un encuestador intenta discar manualmente un número argentino, entonces la llamada no se origina y la pantalla explica por qué.
- Dado un estudio con el tipo «Argentina» habilitado, cuando se disca ese número, entonces se origina con la plantilla de ese tipo y la llamada sale.
- Dado cualquier estudio, con cualquier combinación de tipos habilitados, cuando se intenta discar el 911, entonces se rechaza.
- Dado un cambio en los tipos habilitados de un estudio, cuando se consulta el historial, entonces figura quién lo hizo y cuándo.

## C65 — «Que la retome yo» viene desmarcada

En el diálogo de agendar, la casilla «Que la retome yo» está marcada por omisión. Es una línea en `web/js/estacion.js`.

**Por qué importa más de lo que parece.** Por C18, una reserva personal es exclusiva de ese encuestador durante la ventana más el margen hasta el fin del día, y recién después vuelve al pool. Si el encuestador marca la casilla sin pensarlo y después no está en turno a esa hora, el caso queda reservado para alguien que no está y la devolución de llamada se atrasa hasta un día. El respondente quedó esperando un llamado que no llegó.

Ese es el diagnóstico que confirmó Equipos: el problema no es el valor por omisión en sí, es que se marca sin pensar.

**R65.1 — La casilla arranca desmarcada, siempre.** El encuestador que quiere retomarla él la marca a propósito. No es parámetro del estudio: es el mismo comportamiento en todos.

**R65.2 (P1) — Avisar cuando la hora agendada cae fuera del turno.** Desmarcar la casilla ayuda pero no resuelve el caso en que sí la marcan y igual no van a estar. El aviso sí lo resuelve. Equipos decidió empezar por el cambio simple; queda anotado para después.

**Criterio de aceptación.** Dado un encuestador que abre el diálogo de agendar, cuando se dibuja, entonces «Que la retome yo» está desmarcada, y una agenda guardada sin tocarla queda como agenda general.

## C66 — Botón Cambiar de estudio

### Casi todo está hecho

El encuestador que quiere pasarse a otro estudio hoy tiene que recargar la página y volver a entrar. No porque falte lógica, sino porque falta el botón.

El servidor ya hace todo lo necesario. `estudios_disponibles` devuelve los estudios activos a los que esa persona está asignada. `iniciar_sesion` valida la asignación, cierra la sesión anterior con el motivo `nueva_sesion`, y **rechaza el cambio** si la persona tiene un caso `en_llamada` sin clasificar en otro estudio, con un mensaje que nombra el caso. La ruta ya existe.

Entonces este pedido es casi todo pantalla.

### Requisitos

**R66.1 — El botón vive en la pantalla del encuestador** y lista los estudios activos a los que está asignado, los mismos que ve al entrar.

**R66.2 — No se repite la prueba de audio.** La pata de audio es del participante, no del estudio: sigue abierta al cambiar. Ahorrarla es la mitad del valor del botón; si hubiera que repetirla, el encuestador seguiría prefiriendo recargar.

**R66.3 — Avisar antes qué pasa con el caso en mano.** Si tiene un caso asignado, al cambiar se libera y vuelve a la cola. El diálogo lo dice **antes** de confirmar, nombrando el caso, no después.

**R66.4 — En pausa no hay caso.** Un encuestador en pausa no tiene caso asignado, así que el aviso de R66.3 no aparece y el cambio es directo.

**R66.5 — Un caso sin clasificar bloquea el cambio.** Si la llamada todavía está sin clasificar, el servidor ya rechaza. La pantalla tiene que detectarlo antes y decir qué hacer: clasificar ese caso primero. No alcanza con mostrar el error del servidor.

### Criterios de aceptación

- Dado un encuestador en pausa asignado a dos estudios, cuando usa el botón, entonces pasa al otro estudio sin aviso de caso y sin repetir la prueba de audio.
- Dado un encuestador con un caso asignado y sin llamada, cuando usa el botón, entonces el diálogo avisa que ese caso vuelve a la cola, y al confirmar el caso queda liberado.
- Dado un encuestador con un caso sin clasificar, cuando usa el botón, entonces la pantalla no ofrece el cambio y le dice que clasifique primero.
- Dado cualquier cambio exitoso, cuando se mira el log de eventos, entonces hay un `sesion_finalizada` con motivo `nueva_sesion` y un `sesion_iniciada` en el estudio nuevo.

## C67 — Franjas por tipo de día

### El problema

Una franja es hoy `(estudio_id, nombre, desde, hasta)`: solo un rango de horas. Las 18 a 21 de un miércoles y las 18 a 21 de un domingo son la misma franja, y rinden muy distinto. El pacer calcula su N con la tasa de contacto de la franja, así que está promediando dos realidades.

Equipos decidió separar en **tres tipos de día: semana, sábado y domingo**. Los feriados quedan fuera: se siguen manejando a mano.

### Por qué este es el pedido más delicado de los seis

De la franja cuelga más de lo que su tabla sugiere:

| Quién la usa | Para qué |
| --- | --- |
| `invoke.franja_de()` | etiqueta a qué franja pertenece un instante |
| `tasa_contacto_observada()` | insumo del N del pacer |
| `tope_intentos_franja` | límite de intentos por franja |
| `calcular_proximo_intento()` | cuándo vuelve el caso, con ventana `misma`, `rotar` o `cualquiera` |
| Tablero (`0015`, `0031`) | agrupa por día y franja |
| C23 | usa `max(hasta)` para el margen de las agendas |
| `cdr_compat` (`0008`) | cuenta intentos con los nombres `manana` y `tarde` escritos a mano |

Y lo central: **los reportes se calculan sobre eventos y resuelven la franja al momento de la consulta**. Cambiar las franjas de un estudio en curso cambia sus reportes históricos. No es un riesgo teórico: es cómo está construido, y la regla 12 ya dice que cambiar una definición es una versión nueva, no una edición.

La decisión de Equipos resuelve esto de forma simple: **las franjas no se pueden cambiar una vez que el estudio empezó**.

### Requisitos

**R67.1 — La franja declara su tipo de día.** `semana`, `sabado` o `domingo`. La clave primaria pasa a incluirlo, así que puede existir «Tarde» en los tres con horarios distintos.

**R67.2 — `franja_de` resuelve primero por tipo de día.** Según el día de la semana del instante en la zona horaria del estudio, y después por hora, como ahora.

**R67.3 — El próximo intento respeta el tipo de día.** `calcular_proximo_intento` recorre los próximos días; cada día candidato tiene que mirar las franjas de **su** tipo. Un tipo de día sin franjas se saltea: así, un estudio que no carga franjas de domingo deja de agendar reintentos para los domingos, sin parámetro nuevo.

**R67.4 — Las franjas se congelan cuando el estudio empieza.** «Empezó» significa que el estudio ya tiene al menos una llamada originada. A partir de ahí, editar franjas se rechaza con un mensaje que explica por qué. El control va en la base, no solo en la pantalla.

**R67.5 — La advertencia aparece antes, no al ser rechazado.** La pantalla de edición avisa, mientras todavía se puede editar, que las franjas quedan fijas en cuanto se disque la primera llamada. Enterarse por un error es enterarse tarde.

**R67.6 — La migración no cambia ningún reporte histórico.** Cada franja existente se replica en los tres tipos de día con los mismos horarios. Así, todo estudio en curso se comporta exactamente igual que antes y ningún número ya publicado se mueve.

**R67.7 — Revisar `cdr_compat`.** La vista de compatibilidad cuenta intentos buscando los nombres `manana` y `tarde` escritos a mano. Hay que verificar que sigue dando lo mismo, o retirarla si ya cumplió su criterio de caducidad de ADR-009.

### Criterios de aceptación

- Dado un estudio migrado y sin cambios, cuando se recalculan sus reportes, entonces dan exactamente lo mismo que antes de la migración.
- Dado un estudio nuevo con franjas distintas para semana y domingo, cuando se llama un domingo a las 19, entonces el evento queda etiquetado con la franja de domingo y no con la de semana.
- Dado un estudio sin franjas de domingo, cuando se calcula el próximo intento de un caso, entonces nunca cae en domingo.
- Dado un estudio con al menos una llamada originada, cuando se intenta editar sus franjas, entonces se rechaza con un mensaje que lo explica.
- Dado un estudio activo sin llamadas todavía, cuando se editan sus franjas, entonces se guarda y la pantalla ya había advertido que es la última oportunidad.

## C68 — Nombres de disposición en el editor de cuestionarios

### El problema

En el editor, una regla de flujo puede «terminar con la disposición». Hoy eso es un campo numérico libre, con `20` precargado y un `title` que da un ejemplo. Quien arma el cuestionario tiene que saberse los códigos de memoria.

Dos cosas pueden salir mal, y la segunda es peor. Un dedazo pone un código que no existe. O pone uno que **sí existe pero no tiene sentido como final de cuestionario**, y entonces el cuestionario termina escribiendo una disposición con un efecto sobre el caso que nadie quiso: el diccionario define para cada disposición si cierra el caso, lo reabre o lo agenda.

### Requisitos

**R68.1 — Desplegable con los nombres, no un número.** Cada opción muestra el código y la etiqueta, para que quien ya conoce los códigos siga reconociéndolos.

**R68.2 — De la versión de diccionario del estudio.** Por la regla 12, un estudio fija su versión del diccionario al activarse. La lista sale de esa versión, no de la última.

**R68.3 — Filtrada a las válidas como fin de cuestionario.** No la lista completa: los estados internos quedan afuera. Equipos confirmó que **las de revisión sí entran**. El conjunto exacto se toma del documento de diccionario, que según la regla del repositorio se implementa literalmente; no se inventa un criterio en código.

**R68.4 — Un valor que ya está guardado y no está en la lista se sigue mostrando.** Un cuestionario viejo puede tener un código que hoy no se ofrecería. El editor lo muestra marcado como fuera de lista en vez de cambiarlo solo, igual que ya hace con una pantalla de destino que no existe.

**R68.5 — El valor precargado deja de ser un número fijo.** Hoy al elegir «terminar con la disposición» se precarga `20`. Con la lista, se precarga la primera opción válida de esa versión.

### Criterios de aceptación

- Dada una regla de flujo, cuando se elige «terminar con la disposición», entonces aparece un desplegable con código y etiqueta, y ningún campo numérico libre.
- Dado un estudio con una versión de diccionario anterior, cuando se abre su cuestionario, entonces la lista es la de esa versión.
- Dado un cuestionario guardado con un código que no está en la lista, cuando se abre, entonces ese valor se conserva y se señala, y guardar sin tocarlo no lo cambia.
- Dada una disposición que es estado interno, cuando se despliega la lista, entonces no aparece.

## C69 — «Aleatorizar» como único término

### El problema son tres palabras, no una

El pedido fue cambiar «barajar», que suena poco profesional. Al revisarlo apareció algo más: el editor usa **tres términos distintos para la misma idea**.

| Dónde | Qué dice hoy |
| --- | --- |
| Etiquetas de bloque y pantalla | «Barajar el orden de sus pantallas», «Barajar el orden de sus preguntas» |
| Etiquetas de pregunta | «Barajar opciones», «Barajar filas» |
| Etiqueta de bloques | «Rotar bloques» |
| Campos del modelo | `aleatorizar`, `aleatorizar_opciones`, `aleatorizar_filas`, `aleatorizar_bloques` |

Cambiar «barajar» por «randomizar» dejaría tres términos igual: randomizar, rotar y aleatorizar.

Equipos decidió usar **«aleatorizar»** en los tres lugares. Es el término profesional en castellano, y es el que ya usa el modelo de datos, así que el vocabulario queda alineado de punta a punta sin inventar nada.

### Requisitos

**R69.1 — Todas las etiquetas visibles dicen «aleatorizar».** «Barajar el orden de sus pantallas» pasa a «Aleatorizar el orden de sus pantallas», y así con las demás, incluida «Rotar bloques».

**R69.2 — También los textos de ayuda y los avisos.** No solo las etiquetas de los campos: cualquier texto del editor que le hable al usuario de barajar o rotar.

**R69.3 — Los nombres de campo del modelo no cambian.** Ya son `aleatorizar*`: esto es alinear la interfaz con el modelo, no al revés. Un cuestionario guardado sigue abriendo igual y no hace falta migración.

**R69.4 (fuera de alcance) — La función interna `barajar()` no se toca.** Vive en `invoke/dominio/cuestionario.py` y en `web/js/motor.js`, que por la regla 9 son dos implementaciones gemelas con una batería de pruebas compartida. Renombrarla es un cambio de código sin efecto para el usuario y con riesgo de desincronizar las gemelas. Si Equipos lo quiere igual, va como pedido aparte.

### Criterios de aceptación

- Dado el editor completo, cuando se busca «barajar», «baraja», «rotar» o «randomizar» en lo que ve el usuario, entonces no aparece ninguno.
- Dado un cuestionario guardado antes del cambio, cuando se abre, entonces funciona igual y sus casillas están en el mismo estado.
- Dadas las pruebas compartidas del motor, cuando se corren, entonces pasan sin cambios.

## Lo que se descartó

El pedido original incluía un séptimo punto: que el botón **Agendar** estuviera disponible siempre, esté o no en llamada. El motivo era concreto y legítimo: la persona dice «llamame el martes» y corta antes de que el encuestador llegue a agendar.

**Ese caso ya funciona.** La condición que habilita el botón es que la llamada sea de este caso, haya **conectado** con este encuestador, no tenga todavía disposición de encuesta y el caso sea suyo. Que la llamada haya terminado no entra en la fórmula. El comentario del código lo dice explícitamente:

> «La línea puede haberse cortado ya: si la persona cortó a mitad de la entrevista, lo que queda es justamente interrumpirla o agendarla.»

Así que si la persona atendió, habló y cortó, Agendar sigue habilitado. Lo único que no permite es agendar una llamada que **nunca conectó**, y eso es deliberado: por C11, clasificar un intento sin llamada se rechaza, y por la invariante del diccionario una disposición de encuesta exige que la línea esté en 4 (Contesta). Permitirlo obligaría a escribir «Contesta» en una llamada que nadie contestó, lo que inflaría la tasa de contacto; y como el pacer calcula su N como 1 dividido esa tasa, el discador terminaría marcando de menos. Un número mal no es solo un reporte feo: son encuestadores esperando.

Equipos verificó el comportamiento y retiró el pedido.

**Si alguna vez aparece apagado después de una llamada que conectó y terminó, es un error puntual y hay que reportarlo como tal**, con el caso y la hora, no pedir un cambio de diseño.

## Despliegue

| Pedido | Base | Functions | Hosting |
| --- | --- | --- | --- |
| C64 | migración: tipos internacionales, permiso por estudio, historial | rutas de administración del permiso | pantalla del estudio |
| C65 | — | — | diálogo de agendar |
| C66 | — | — | pantalla del encuestador |
| C67 | migración: `tipo_dia`, `franja_de`, `calcular_proximo_intento`, congelado | validación al editar franjas | pantalla del estudio |
| C68 | — | lista de disposiciones válidas por versión | editor de cuestionarios |
| C69 | — | — | editor de cuestionarios |

Orden: primero las migraciones, después Functions, después Hosting. Los servicios de Cloud Run no cambian: la cadena de discado la arma la base y `ari` la toma del comando, así que C64 no toca su imagen.

**No corta llamadas.** No hay reinicio de Asterisk ni de los servicios.

**Una advertencia sobre la migración de C67.** Reemplaza funciones que el pacer consulta en cada vuelta de su bucle. Ya pasó en el despliegue de la migración `0027`: las conexiones abiertas conservan planes preparados y tiran `cached plan must not change result type` durante unos minutos hasta que se renuevan solas. Se cura sola y no amerita volver atrás, pero conviene que la guía lo diga para que nadie revierta un despliegue sano.

**Regla 14.** Todo esto va con su `docs/DESPLIEGUE - C64 a C69 ...md`, sumada a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py`, y enlazada desde `docs/despliegue.md`. Las marcas para el verificador: las migraciones de C64 y C67, una ruta nueva de C64, y una marca de web por cada uno de los tres cambios de Hosting.

**Costo.** Ninguno recurrente: no agrega servicios, imágenes ni almacenamiento. El único costo que este paquete mueve es el que C64 **evita**, que es discar al exterior sin querer.

## Preguntas abiertas

**P-C64a — ¿Qué destinos internacionales se cargan en el catálogo?** Se puede entregar C64 con el catálogo solo nacional y agregar destinos cuando aparezca el primer operativo que los necesite. Equipos tiene actividad en Buenos Aires, así que Argentina es la candidata obvia. Decide Equipos.

**P-C64b — ¿Quién habilita un tipo en un estudio?** ¿Solo administrador, o también supervisor? Habilitar un destino caro es una decisión con consecuencia económica.

**P-C67a — Tres tipos de día, ¿alcanza?** Está escrito como semana, sábado y domingo. Si en algún momento hace falta distinguir el martes del jueves, el esquema cambia, así que conviene decirlo ahora y no después.

**P-C67b — ¿Cómo cuenta `tope_intentos_franja`?** Hoy cuenta por nombre de franja. Con tipos de día, ¿dos intentos en «Tarde» de semana y uno en «Tarde» de domingo son tres contra el mismo tope, o dos topes separados? Cambia cuántas veces se llama a un caso.

**P-C67c — ¿Hay salida si un estudio empieza con las franjas mal?** Con la regla de congelado, nadie las puede corregir después de la primera llamada. Las opciones son asumirlo, o dejar que un administrador fuerce el cambio dejando rastro y sabiendo que los reportes históricos de ese estudio se mueven. Decide Equipos.

**P-C68a — El conjunto exacto de disposiciones válidas como fin.** Equipos confirmó que entran las de revisión. El resto se toma del documento de diccionario, que se implementa literalmente; conviene que alguien lo lea en voz alta contra la lista antes de cerrar el desarrollo.

**P-C69a — ¿Se renombra también la función interna `barajar()`?** Está fuera de alcance por ahora. No cambia nada para el usuario.

**P-C65a — ¿Cuándo entra el aviso de turno?** R65.2, avisar cuando la hora agendada cae fuera del turno del encuestador, es lo que resuelve de verdad el problema. Quedó para después del cambio simple.
