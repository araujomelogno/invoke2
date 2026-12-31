# Manual de uso — INVOKE 2

Nov 19, 2026 · @Equipos

Cómo trabaja cada rol: el encuestador en su puesto remoto, el supervisor en la sala en vivo, el administrador que configura el estudio y el investigador que diseña el cuestionario y lee los reportes.

## Roles y acceso

Todos entran a la misma dirección con su correo y contraseña. Cada uno llega directo a su pantalla.

| Rol | Pantalla | Qué hace |
| --- | --- | --- |
| Encuestador | Puesto | Recibe el caso y el audio juntos, aplica el cuestionario, clasifica y agenda |
| Supervisor | Sala en vivo | Ve quién está y en qué estado, escucha llamadas, controla el discador, promueve parciales, revisa el AMD, corrige clasificaciones, audita casos y estudios y ve la liquidación de los encuestadores |
| Administrador | Administración | Crea estudios, elige el modo de discado, carga la muestra, define cuotas, da de alta usuarios y configura, cierra y reabre la liquidación de los encuestadores |
| Investigador | Administración y editor | Diseña el cuestionario, sigue el avance de cuotas, lee los reportes, exporta y baja el detalle de llamadas |

Una persona puede tener varios roles. En ese caso, la barra lateral muestra accesos a las demás pantallas (Admin, Sala, Editor, Tablero, Puesto).

**Tablero de operativos.** Administración, supervisión e investigación tienen además el **Tablero** (`/tablero.html`), cada uno con sus vistas: se describe en el capítulo de cada rol. Un encuestador que lo abre ve un aviso de acceso denegado (403).

**Opus por encuestador.** En **Administración → Usuarios** se puede marcar «Habilitar Opus en su puesto». Por defecto ningún puesto lo tiene: hablan G.711 y el servidor solo puentea el audio. Opus es para una conexión doméstica que lo justifique, porque obliga al servidor a transcodificar. Toma efecto en el próximo inicio de turno.

**Filtrar un listado.** Arriba de cada listado que crece con el uso (estudios, encuestadores, guías, cuotas, usuarios, propiedades de guía, puestos de la sala, parciales, revisión de AMD, casos fuera de marco, teléfonos no discables, agendas, mis descargas de grabaciones, productividad, el resumen y la sala del tablero, la estructura del cuestionario y la lista de estudios del puesto) hay una caja de búsqueda y, donde sirve, uno o dos desplegables (estado, modo, rol, tipo…). Funciona igual en todas las pantallas:

- Busca mientras escribís, sin distinguir mayúsculas ni tildes: «nunez» encuentra «Núñez» y «montevideo» encuentra «Montevideo». Con varias palabras, tienen que aparecer todas.
- A la derecha, la cuenta de lo que se ve: «12 de 48».
- Si nada coincide, lo dice y ofrece **Limpiar filtro**. Una lista vacía sin ese aviso significa que de verdad no hay nada.
- El filtro se conserva mientras la página esté abierta, aunque cambies de sección y vuelvas. Al recargar la página se limpia.

![Un filtro sin resultados ofrece limpiarlo](img/filtro-sin-resultados.jpg)

**Olvidé la contraseña.** Escribí tu correo en el ingreso y tocá «Olvidé mi contraseña»: llega un enlace para crear una nueva. Si tu cuenta existe pero no está habilitada en INVOKE 2, pedí el alta a la coordinación.

## Encuestador

### Antes del turno

Cero instalación: alcanza con el navegador, un auricular USB con micrófono y una conexión estable.

- **Navegador:** Chrome o Edge actualizado. Permití el micrófono cuando lo pida.
- **Auricular:** USB, con micrófono. Elegilo como entrada y salida del sistema antes de entrar.
- **Conexión:** cable o buen Wi-Fi. Evitá descargas o videos en la misma red durante el turno.

Para empezar:

1. Al entrar ves los estudios activos en los que estás asignado. Tocá el del día. Si tenés muchos, escribí parte del código, del nombre o del cliente en la caja de búsqueda.
2. **Escuchar tono**: confirmá que lo oís por el auricular.
3. **Probar micrófono**: decí tu nombre en voz normal. Si aparece «No se oyó tu voz», subí el volumen del micrófono en el sistema y repetí.
4. **Empezar el turno**: el puesto conecta el audio. En la barra superior tiene que aparecer **Audio OK**.

![Prueba de audio previa al turno](img/prueba-audio.jpg)

**Si dice «Sin audio».** Podés ver la ficha y el cuestionario, pero no se pueden hacer llamadas. Revisá la conexión; el puesto reintenta solo. Si sigue, avisá a la supervisión: ellos ven la calidad de red de tu puesto.

**Cambiar de estudio.** Con el turno abierto, **Cambiar de estudio** (arriba, junto a **Mis números**) lista tus otros estudios activos y te pasa al que elijas, **sin repetir la prueba de audio**: el audio se reconecta solo en unos segundos. Si tenés un caso en mano sin llamar, el diálogo te avisa antes de elegir que ese caso vuelve a la cola. Si tenés un caso con llamada sin clasificar, el botón aparece apagado: clasificalo primero. En pausa y sin caso, el cambio es directo.

### El turno según el modo de discado

El modo lo elige la administración para cada estudio y figura al lado del nombre del estudio, arriba.

| Modo | Quién llama | Qué hacés vos |
| --- | --- | --- |
| preview | El sistema, cuando vos tocás «Llamar» | Quedás **Disponible** y el caso aparece solo. Leés la ficha y el historial, y tocás **Llamar** en el teléfono que corresponda |
| preview con disparo automático | El sistema, apenas te llega el caso | Como preview, pero la llamada sale sola, al teléfono principal: no hay botón **Llamar**. La ficha, la nota de la supervisión y la última nota del caso ya están en pantalla mientras suena, y **Colgar** anda desde el primer segundo. La primera vez en el turno, la barra de llamada lo avisa. Si tu audio no está conectado, la llamada no sale: la ficha lo dice y ofrece **Reintentar** |
| manual | Vos, con el teclado | Pedí un caso o marcá un número en el **Teclado**. Si el número no está en la muestra, el sistema te pregunta quién es antes de llamar |
| power / predictivo | El sistema, antes de que estés libre | Quedás **Disponible** y esperás. Cuando alguien atiende, su ficha y la primera pantalla aparecen al instante y la llamada ya está conectada. Un caso que reservaste («Que la retome yo»), una agenda o un caso que el sistema abandonó antes te llega **como en preview**: ves la ficha y tocás **Llamar** |

![Puesto en modo preview con el caso en pantalla, antes de llamar](img/puesto-caso.jpg)

Lo que ves en el puesto:

- **Barra de llamada** (oscura, arriba a la izquierda): estado, número, tiempo, y los botones **Colgar**, **Mudo** y **Pausa al terminar**.
- **Ficha del contacto**: las propiedades de guía del caso, los datos que se cargaron «solo para la ficha» y los teléfonos. Un número marcado **No llamar** pidió no ser llamado nunca más, en ningún estudio. Ver «Los teléfonos del caso».
- **Muestra**: en la ficha, la carga de la que salió el caso. Sirve para saber, por ejemplo, si es de la base del cliente o de una muestra de refuerzo.
- **Notas del caso**: debajo de la ficha. Ver «Las notas del caso».
- **Historial**: los intentos anteriores, con su resultado, quién llamó y la nota si la hubo. Un intento que no conectó dice además cómo terminó, con el código de corte y su texto: « · causa 17, Usuario ocupado» o « · causa 41, Falla temporaria».
- **Los pasos y la fila de acciones**: arriba de la entrevista. Ver «La fila de acciones».
- Si el caso dice **derivado**, alguien lo agregó fuera de la muestra original.

**Pausas.** Con **Pausa** dejás de recibir casos. El puesto te pide el **tipo de pausa** (por ejemplo **Almuerzo** o **Capacitación**; los define la administración, y algunos dicen «hasta 30 min»): sin tipo no se pausa. Arriba queda «Estás en pausa · Almuerzo», y la supervisión ve el tipo y cuánto llevás. Para seguir, **Quedar disponible**. Para cambiar de tipo, volvé a disponible y pausá de nuevo. En medio de una llamada no se puede pausar: usá **Pausa al terminar**, que también pide el tipo; el botón queda «Pausa al terminar ✓ · Almuerzo» y quedás en pausa apenas se cierre el intento. Si un tipo tiene máximo y lo pasás, la supervisión lo ve marcado, pero la pausa no se corta: volvé cuando corresponda. Si el puesto dice «No hay tipos de pausa activos: avisale a la coordinación.», no hay ninguno para elegir.

Las horas de sesión se cuentan desde que empezás el turno hasta que salís, así que salí con **Salir** al terminar. Las **horas trabajadas** son esas horas menos las pausas de tipos que no cuentan (por ejemplo, Almuerzo): son las que se miran para el mínimo del jornal.

### Los teléfonos del caso

Cada teléfono de la ficha dice si es el **Principal** (arriba) o **Secundario**. Un número que agregó un encuestador dice «Secundario · agregado por Ana».

- **En manual y en preview** elegís vos a cuál llamar: cada número tiene su **Llamar**.
- **Con disparo automático, en power y en predictivo** el sistema llama al principal. Si el principal no se puede llamar (por ejemplo, está marcado **No llamar**), llama al primer secundario que sí.
- **Si el estudio llama a los secundarios automáticamente** (lo decide la administración) y el principal da ocupado, no contesta, fuera de servicio, desconectado o contestador, el sistema sigue enseguida con el secundario siguiente, sin soltar el caso. En preview con disparo lo ves pasar en tu pantalla: «No contesta: llamando al siguiente número del caso.». Cada llamada cuenta como un intento.

**Llamar a otro número.** Cuando una llamada termina y el caso sigue en tu pantalla (se cortó, no contestó), la fila de acciones ofrece **Llamar a otro número** con los otros teléfonos del caso que se pueden llamar. La llamada nueva cuenta como intento. Si la llamada que se cortó estaba en la entrevista, la nueva **la retoma donde quedó**: mismas respuestas, misma pantalla, sin volver a calificar la encuesta («La entrevista sigue donde quedó.»). Si no aparece, el caso no tiene otro número que se pueda llamar.

**Agregar teléfono.** Con un caso en pantalla, **Agregar teléfono** (debajo de los teléfonos) suma un número sin llamarlo: escribilo en **Número** (por ejemplo «099 123 456») y tocá **Agregar**. Queda como secundario, con tu nombre, y enseguida aparece para **Llamar** y **Llamar a otro número**. Si no se puede, el puesto dice por qué y no lo agrega: «Ese número pidió no ser llamado nunca más: no se agrega.», «Ese número ya está en el caso N de este estudio: no se agrega.», «Ese número ya es de este caso.» o «Este número no se puede discar: no se agrega.». Sin un caso en pantalla, el botón no aparece.

**Si no hay canales libres.** Las líneas para llamar son las que da el proveedor, y se comparten entre todos los estudios y el discador. Cuando están todas ocupadas, al tocar **Llamar** el puesto dice «No hay canales libres en este momento: todas las líneas están ocupadas. Volvé a intentar en unos segundos.». No pasó nada con el caso: sigue en tu pantalla, no se gastó un intento y no hay nada que clasificar. Esperá unos segundos y tocá **Llamar** otra vez, sin recargar. Con disparo automático, la ficha dice «La llamada no salió: …» y ofrece **Reintentar**.

### Cuándo se cierra la sesión sin que toques «Salir»

El puesto le avisa al sistema cada 30 segundos que sigue abierto, y cuándo fue la última vez que tocaste el mouse, el teclado o la pantalla. Con eso, la sesión se cierra sola en dos casos:

| Qué pasó | Cuándo se cierra | A qué hora queda cerrada |
| --- | --- | --- |
| Cerraste la pestaña o se cortó internet | A los 90 segundos sin aviso del puesto | La del último aviso |
| Dejaste el puesto abierto sin usarlo | A los 20 minutos sin tocar nada y sin llamada en curso | La de tu última actividad |

Una llamada larga no cierra la sesión: mientras estás en una llamada no corre la inactividad, y el reloj vuelve a empezar cuando termina.

**Si te quedás quieto con un caso abierto.** Antes de eso hay un aviso. Con un caso en pantalla y sin llamada, si pasan unos minutos sin tocar nada (5 por omisión; cada estudio tiene los suyos), el puesto queda **en pausa** y lo dice en un aviso: «Pasaron 5 minutos sin actividad con el caso abierto y el puesto quedó en pausa. El caso sigue siendo tuyo: tocá cualquier cosa (mouse o teclado) para seguir.». Arriba dice **En pausa por inactividad**. El caso no se pierde y el discador no te manda otro: mové el mouse o tocá una tecla y seguís donde estabas. Escribir una respuesta larga cuenta como actividad, aunque no cambies de pantalla. Ese tiempo quieto queda registrado como inactividad: la supervisión lo ve, y no cuenta en la duración del caso. Una pausa que pediste vos no se deshace sola. La supervisión también puede cerrar tu sesión desde la sala; en ese caso el puesto te lo dice en el momento («La supervisión cerró tu sesión») y vuelve a la elección de estudio.

En los tres casos, si tenías un caso en pantalla vuelve a la cola sin contar intento, y si había una llamada en curso se corta. Cuando volvés a entrar, arriba de la lista de estudios ves por qué y a qué hora se cerró:

![Al volver, el motivo y la hora del cierre](img/puesto-sesion-cerrada.jpg)

**En power y predictivo, atendé enseguida.** La llamada llega ya conectada. Si en los 15 segundos siguientes no tocás nada en el puesto, el puesto pasa a **pausa** para que el discador no te mande otra, y la supervisión lo ve marcado. La llamada sigue siendo tuya: atendé a la persona y, al clasificar, el puesto vuelve a disponible.

**Una sola pestaña.** Si abrís el puesto en otra pestaña o en otro equipo, la sesión anterior se cierra y esa pestaña deja de trabajar.

**Si el estudio se pausa o se cierra.** El puesto dice «El estudio se pausó» (o «se cerró») y vuelve a la elección de estudio, donde ese estudio ya no aparece; el caso que tenías en pantalla sin llamar vuelve a la cola sin contar intento. Si estabas en una llamada, no se corta: terminala y clasificala como siempre, y recién ahí el puesto sale del estudio. El discador automático deja de llamar en ese estudio en segundos.

**Si te desactivan.** El puesto dice «Tu usuario fue desactivado» y deja de trabajar: la llamada en curso se corta, el caso vuelve a la cola y las agendas que dejaste para vos quedan libres para cualquier encuestador. Si es un error, avisale a la coordinación: al reactivarte volvés a tus estudios, pero las agendas liberadas no vuelven.

### La fila de acciones

Arriba de la entrevista, una línea de pasos dice en qué momento está el intento, y debajo explica qué toca hacer:

**Sin llamada → Llamando → Calificar la línea → Calificar la encuesta → En encuesta → Fin del cuestionario**

Debajo está la **fila de acciones**. Solo se prende lo que corresponde al momento, y al pasar el mouse por un botón apagado dice por qué. Cada acción tiene su atajo con **Alt** y una letra (en macOS, Option):

| Acción | Atajo | Cuándo | Qué hace |
| --- | --- | --- | --- |
| **Calificar llamada** | Alt+L | Atendieron | Elegís qué pasó con la línea: **4 Contesta**, **5 No volver a llamar**, **9 Contestador verificado** u **8 Desconectado**. Cualquiera que no sea 4 cierra el intento. Con 4 se abre enseguida **Calificar encuesta** |
| **Calificar encuesta** | Alt+E | La línea quedó en 4 | Cuatro salidas: **Acepta** abre el cuestionario y no cierra nada; **No es un hogar**, **Rechazada** y **No cumple condición** cierran el caso (la última pide motivo) |
| **Agendar** | Alt+A | Con la llamada en curso, también en medio del cuestionario | La persona pide que la llamen en otro momento: ver «Agendar», más abajo. Podés dejar una nota para el que la llame |
| **Interrumpir** | Alt+I | Con la entrevista empezada, aunque la persona ya haya cortado | La entrevista queda **Interrumpida** (parcial), con un motivo de la lista |
| **Terminar como…** | Alt+T | Al final del cuestionario | Confirma cómo terminó: **Completa**, **Filtrada** o lo que diga el cuestionario |

Dentro de cada diálogo, las opciones también tienen su tecla, que se ve en el botón.

**Si el detector dijo que es una persona.** En power y predictivo, cuando el detector de contestador ya dijo que atendió una persona, la línea no se califica: **Calificar llamada** queda apagado y se pasa directo a **Calificar encuesta**. El 4 se registra solo con lo que elijas.

**El cuestionario se abre con Acepta.** Que la llamada conecte no abre el cuestionario: primero se califica la línea y después la encuesta. Así, quien no quiere responder no tiene una entrevista empezada a su nombre.

**Interrumpir.** Elegí el motivo: **Cortó**, **Pidió que lo llamen después**, **No era el seleccionado**, **Problema de audio** u **Otro**. Con **Otro** hay que escribir qué pasó. Las observaciones siempre se pueden agregar. El caso sale de circulación con lo que ya respondió, y la supervisión lo ve en **Parciales**. Si pidió que lo llamen después y te dio una hora, usá **Agendar**, no **Interrumpir**.

**Cuando no quedan casos.** Al cerrar el último caso, el puesto vuelve a «Listo para el próximo caso» con **Pedir caso**, sin el cuestionario ni la fila de acciones, y avisa que no hay casos disponibles. Si algo falla de una forma que el puesto no esperaba, aparece arriba un aviso fijo con **Recargar**. Recargar no pierde nada: lo registrado ya está en el servidor.

### Las notas del caso

Debajo de la ficha, **Notas del caso** junta en orden lo que se sabe del caso: las notas de los encuestadores, los motivos de cada clasificación anterior y la nota de la supervisión. La más reciente se ve sin abrir nada, y **Ver las otras** despliega el resto.

Escribí lo que ayuda a conseguir la entrevista: cuándo llamar, por quién preguntar, qué pasó la vez anterior («atiende la hija; la señora vuelve a las 18»). Lo que la persona contesta en la encuesta no va acá, va en las respuestas. Hasta 500 caracteres; el contador dice cuántos quedan. **Guardar nota** la registra con tu nombre y la hora, y ya no se puede editar ni borrar. La ve cualquier encuestador que reciba el caso, la supervisión y la coordinación, y sale en la exportación de datos.

**Por qué te llega el caso que te llega.** El orden en que el sistema entrega los casos, el sorteo y cómo trabaja cada modo de discado están explicados en `docs/Selección de casos y modos de discado — INVOKE 2.md`.

### Durante la entrevista

1. El cuestionario se abre cuando, después de calificar la línea como **4 Contesta**, elegís **Acepta** (ver «La fila de acciones»).
2. Leé el recuadro naranja tal cual: es el speech, con los datos de la guía ya reemplazados. La ayuda, las opciones y las filas de una grilla también los traen.
3. Marcá la respuesta y tocá **Siguiente**. Si falta algo o está fuera de rango, aparece en rojo debajo de la pregunta. Algunas preguntas aparecen solo según lo que respondiste antes en la misma pantalla.
4. **Atrás** vuelve a la pantalla anterior sin perder lo respondido. Cambiar una respuesta no borra la anterior: queda registrado el cambio.
5. Al llegar al final, el sistema dice cómo termina la entrevista (por ejemplo **Completa** o **Filtrada**). Confirmalo.

![Una pantalla del cuestionario: las opciones pueden aparecer en otro orden en cada caso, salvo «No sabe»](img/puesto-entrevista.jpg)

**El orden de las opciones cambia.** Cuando el cuestionario lo pide, las opciones, las filas, las preguntas o las pantallas se aleatorizan (salen al azar) o rotan (cada caso las ve corridas un lugar respecto del anterior). Es a propósito, y el orden es siempre el mismo para un mismo caso: si retomás la entrevista, aunque sea en otra llamada, la ves igual.

**Avisos que no frenan.** Algunas validaciones no son errores sino avisos, por ejemplo «¿seguro que tiene 95 años?». Aparecen con dos botones:
- **Corregir** vuelve a la pantalla.
- **Confirmar y seguir** pasa igual.

Si confirmás, queda registrado: la supervisión lo ve en la exportación.

**Lo que ya viene contestado.** Una pregunta puede venir **precargada** con un dato de la guía o de una respuesta anterior (por ejemplo, la ciudad). Debajo dice que vino precargada. Confirmalo con la persona: si cambia, marcá lo que te dice.

**Preguntas que se repiten.** Un grupo de preguntas puede repetirse por cada marca, persona o producto que se nombró antes. El rótulo dice cuál toca y cuántas son, por ejemplo «Marca C (2 de 2)». **Atrás** recorre las vueltas sin perder lo respondido.

**Opciones que vienen de otra pregunta.** Una lista puede armarse con lo que se eligió (o no se eligió) en una pregunta anterior. Si allí se especificó un «otro», aparece con lo especificado, por ejemplo «Otra: Marca Z».

**Listas largas.** Con más de 30 opciones aparece un buscador:
- no distingue tildes ni mayúsculas, y encuentra también por código;
- muestra las primeras 50 coincidencias.

En una lista **en cascada** (por ejemplo, la localidad después del departamento), solo aparecen las opciones que corresponden. Si cambiás el departamento, la localidad se borra si ya no corresponde.

**Ranking, suma y tablas.**
- En un **ranking** se elige, para cada posición, qué opción va ahí, como se pregunta por teléfono: «¿cuál va primero?». No se puede repetir una opción.
- En una **suma** (por ejemplo, porcentajes que tienen que dar 100), el total parcial está a la vista, y no deja seguir hasta que dé.
- Una **tabla** se carga fila por fila, con Tab entre celdas. Si una columna tiene que sumar un total (por ejemplo, porcentajes que cierran en 100), abajo, en la fila **Total**, se ve cuánto lleva, «90 de 100», y no deja seguir hasta que dé. Una fila que no se muestra no cuenta.

**Texto con formato.** Las palabras en **negrita**, *cursiva* o subrayadas se leen con énfasis: así las marcó quien armó el cuestionario.

**Textos para leer.** Entre las preguntas puede haber un texto sin número y sin lugar para responder, por ejemplo «Ahora le voy a leer unas frases». Leelo tal cual: no pide respuesta y no frena **Siguiente**.

**Pantallas que pasan solas.** En una pantalla de una sola pregunta de opción única, el cuestionario puede estar armado para pasar a la siguiente apenas marcás la respuesta, sin tocar **Siguiente**. Si te equivocaste, **Atrás** vuelve y corregís. En la última pantalla no pasa sola: confirmás vos.

**Lo que queda fuera del recorrido.** Si volvés atrás y cambiás una respuesta que hace saltear pantallas que ya habías contestado, lo que contestaste en esas pantallas deja de contar enseguida: no lo leen los saltos, las condiciones, los textos con datos de respuestas anteriores, las fórmulas, las validaciones ni las cuotas. No se pierde:

- En la pantalla siguiente aparece una línea gris: «Este cambio deja 2 respuestas fuera del recorrido. Si volvés a la opción anterior, se recuperan» (con una sola, «deja 1 respuesta… se recupera»). Es solo un aviso: no frena **Siguiente**.
- Si volvés y elegís otra vez la opción anterior, las pantallas salteadas aparecen de nuevo con lo que habías marcado.
- Al cerrar la entrevista, con cualquier final (**Completa**, **Fuera de cuota**, un rechazo, el fin del cuestionario, **Interrumpir** o **Agendar**), lo que quedó fuera del recorrido se descarta, y el valor anterior queda registrado. Si la interrumpís o la agendás, se descarta solo lo salteado antes de la pantalla donde quedó; lo de después se guarda, y vuelve si al retomar se elige la rama original.

Si el cuestionario está armado para conservar esas respuestas, no se descarta nada, pero igual dejan de contar.

**Fuera de cuota.** Si una respuesta hace caer el caso en una cuota que ya está completa, aparece el aviso **Fuera de cuota**. Agradecé, despedite y tocá **Cerrar entrevista**: queda clasificada sola.

**Se corta o hay que terminar antes.** Usá **Interrumpir** o **Agendar** en la fila de acciones. Una entrevista cortada a la mitad queda como **Interrumpida**, con su motivo. Solo un supervisor puede convertirla en completa.

### Clasificar el intento

Cada intento tiene dos respuestas: qué pasó con la línea y, si contestaron, qué pasó con el caso.

![Clasificación de un intento que termina en agenda](img/clasificar.jpg)

**No se puede clasificar sin haber llamado.** Un intento es una llamada: mientras no llamaste, toda la fila de acciones está apagada y, al pasar el mouse, dice por qué. Si el teléfono **no se puede discar** (le faltan dígitos, es de otro país, está mal cargado), no lo clasifiques: tocá **Devolver a la cola** y elegí **El teléfono no se puede discar**. El caso no vuelve a salir por unas horas, no cuenta como intento y le aparece a la supervisión para que corrija el número.

**Devolver a la cola.** Cada estudio decide si el encuestador puede devolver un caso sin llamarlo. Si no puede, el botón no está y la salida por «el teléfono no se puede discar» sigue. Un caso que ya no tiene ningún número que se pueda discar (por ejemplo, porque su número pasó a la lista de los que nunca se discan) no te llega: el sistema lo saca solo y te avisa «El caso … volvió a la cola solo: …».

![Sin llamada, «Clasificar» está apagado y la salida es «Devolver a la cola»](img/sin-llamada.jpg)

Si la llamada **no llegó a conectarse** (no contesta, ocupado, fuera de servicio, contestador detectado), el sistema la clasifica solo y vos no hacés nada. Si **atendió alguien**, elegí así:

| Situación | Línea | Caso |
| --- | --- | --- |
| Hablaste con la persona y no quiere responder | 4 Contesta | 4 Rechazada |
| Pide que la llamen en otro momento | 4 Contesta | 5 Agendada (día y franja) |
| Se cortó o tuvo que irse a mitad de la entrevista | 4 Contesta | 7 Interrumpida (con motivo) |
| No cumple la condición del estudio (edad, cliente…) | 4 Contesta | 8 No cumple condición (con motivo) |
| La persona falleció | 4 Contesta | 21 Fallecido |
| No es un hogar (empresa, comercio) | 4 Contesta | 22 No es un hogar |
| Atendió un contestador o un fax y lo verificaste vos | 9 Contestador verificado | — |
| Pidió que no lo llamen nunca más | 5 No volver a llamar | — |
| Un mensaje de la compañía dice que el número no existe | 7 Fuera de servicio | — |

**Agendar.** Con **Agendar** (Alt+A), en cualquier momento de la llamada, también en medio del cuestionario. Elegí el día y la franja horaria en que la persona dijo que puede, y si querés dejá una nota para quien la llame: queda como una nota del caso. **Que la retome yo** viene desmarcada: marcala a propósito si querés el caso. Marcada, el caso queda **reservado para vos**: nadie más lo recibe, ni a mano, y te llega antes que cualquier otra agenda, desde que empieza la ventana. Si en la ventana no lo llamaste, o no contestaron, sigue siendo tuyo hasta el cierre de ese día (el final de la última franja del estudio); después lo puede atender cualquiera. Sin la casilla, la agenda es para cualquier encuestador. Si un caso que tenías reservado lo volvés a agendar sin la casilla, deja de ser tuyo.

**Compromiso o preferencia.** Toda agenda pide elegir una de dos, y hasta que no elegís, **Agendar** está apagado (no viene ninguna marcada):

| Elegí | Cuando la persona dijo | Qué pasa |
| --- | --- | --- |
| **Se comprometió a esa hora** (hard) | «Llamame el jueves a las 15, que ahí puedo hablar» | Es un acuerdo: se llama antes que cualquier preferencia, aunque sea de otro encuestador. Se sugiere una ventana de media hora |
| **Es una preferencia** (soft) | «Probá a la tarde», «en general estoy después de las 18» | A esa hora rinde más, pero llamar a otra hora no rompe nada. Se sugiere una ventana de tres horas |

La ventana sugerida es ayuda: la podés cambiar. La elección es aparte de **Que la retome yo**: un compromiso puede ser para cualquiera, y una preferencia puede quedar reservada para vos. No marques todo como compromiso para que salga antes: la supervisión ve qué parte de los compromisos se cumplió, y si se usa de atajo deja de servir.

**Agendar un caso de una cuota llena.** Si el caso ya está en una cuota completa, al clasificar aparece «La cuota «…» ya está completa: si no se desocupa, esta agenda no se va a entregar». La agenda queda igual; si la cuota se desocupa, el caso vuelve a salir.

**Qué caso te llega.** Primero los compromisos, después las preferencias, y dentro de cada uno, lo tuyo antes que lo de cualquiera: (1) tus compromisos cuya ventana es ahora; (2) tus compromisos cuya ventana ya pasó, hasta el cierre del día, y los casos que te asignó la supervisión sin agenda; (3) los compromisos para cualquiera que están en su ventana; (4) tus preferencias cuya ventana es ahora; (5) tus preferencias cuya ventana ya pasó; (6) las preferencias para cualquiera que están en su ventana; (7) los demás casos. Dentro de cada paso, la ventana que empezó antes primero. Un caso de una cuota llena o de una guía desactivada no te llega, aunque sea tuyo. Una reserva tuya para más tarde no te llega antes de su ventana. Un caso que te asignó la supervisión cuenta como reservado para vos: si tiene agenda, llega en su ventana; si no, es lo próximo que te llega (sin esperar el reintento). Si estás con otro caso, te llega al terminarlo.

**Tus agendas de hoy.** Arriba, junto al estado del audio, el puesto muestra «Tus agendas de hoy: N · próxima HH:MM»: cuántos casos tenés reservados hasta el cierre de hoy y a qué hora empieza la ventana de la próxima. Se actualiza al terminar cada caso y cada minuto. Sirve para no irte con algo prometido: si te vas antes, avisale a la supervisión para que lo reasigne.

**La nota de la supervisión.** Si la supervisión te asignó el caso con una nota («pidió que la llame una mujer», «llamar al celular»), la ves en un recuadro azul arriba de la ficha, con el nombre de quien la dejó.

**«Este caso ya no corresponde llamarlo».** Si la administración cambia los reintentos, los topes, las franjas o las cuotas mientras tenés un caso en pantalla y todavía no llamaste, el sistema recalcula los casos del estudio. Si con la configuración nueva ese caso ya no se llama ahora, el puesto lo suelta y te dice por qué, por ejemplo «Este caso ya no corresponde llamarlo: está cerrado (llegó al tope de intentos)» o «Este caso ya no corresponde llamarlo: su próximo intento es el 28/12 a las 16:30», y te trae el siguiente (si estás en pausa, quedás en pausa). No hacés nada: no cuenta como intento ni como clasificación. Si ya llamaste, el caso es tuyo hasta que lo clasifiques. Y si tocás **Llamar** justo cuando el caso dejó de corresponder, la llamada no sale y el puesto te dice lo mismo.

**No vuelvas a llamar a mano a quien el sistema abandonó.** Si alguien atendió en power o predictivo y no había encuestador libre, la llamada queda como abandonada y el caso vuelve más tarde en preview, con la ficha en pantalla. Es para no molestar dos veces a la misma persona.

### Discado manual y números nuevos

Toda llamada pertenece a un caso. Si marcás un número que no está en la muestra, antes de llamar el sistema te pregunta quién es.

| Opción | Ejemplo | Qué hace |
| --- | --- | --- |
| Otro teléfono del mismo caso | «El titular no está, llamalo al celular» | Agrega el número al caso que tenés abierto |
| Persona nueva derivada | «Hablá con mi colega, este es su interno» | Crea un caso nuevo, atribuido a vos, con el caso origen y el motivo. Hay que cerrar el caso actual antes |
| Llamada administrativa | Coordinar, verificar, supervisar | Registra el tiempo, sin disposición. No cuenta como intento |

- El diálogo **no se puede saltear**: es el único momento en que sabés la respuesta.
- Si el estudio no admite casos fuera de marco, la opción «persona derivada» aparece deshabilitada y explica por qué. No clasifiques mal para poder llamar.
- Si el número ya estaba en otro caso de la muestra, el sistema te avisa y no crea un duplicado.

**Qué números se pueden marcar.** Además de fijos y celulares (con o sin 0 o +598), el teclado disca un **0800**, un **0900** y un **número corto** de 3 o 4 dígitos (por ejemplo un interno o el 1930). Si el número no es de ningún tipo, el puesto te dice cuáles se aceptan con un ejemplo de cada uno. Los números de emergencia (911 y los que agregue el administrador) **nunca se discan**: el puesto dice «Este número no se puede discar.» y queda registrado que se intentó. El discador automático (power y predictivo) solo disca los tipos que el administrador habilitó para él; por defecto, fijos y celulares: un caso que solo tiene un 0800 o un corto no sale en power ni en predictivo, se llama desde un puesto en modo manual.

### Reportar un número a la lista negra

Junto a cada teléfono del caso está **Reportar**: para un número que no debería llamarse más (número equivocado, trato agresivo, fuera del marco del estudio). Elegís el motivo de la lista y listo. **Reportar no bloquea**: el número sigue saliendo hasta que la supervisión lo valide, y en la ficha queda marcado **Reportado**. Si la persona pidió que no la llamen más, no lo reportes: clasificá la llamada con **No volver a llamar**, que bloquea en el acto. Clasificá el intento como siempre: el reporte no es una disposición.

### Mis números

**Mis números** muestra tu rendimiento y cómo clasificaste tus llamadas. Se abre desde la elección de estudio, o desde la barra del puesto cuando no tenés una llamada ni un caso abierto; si los tenés, el botón está apagado y dice por qué. Mirarlos no te saca de la cola: el discador te sigue viendo en pausa o disponible, como estabas.

- **El rango.** Por defecto, **Hoy**. Hay atajos (**Ayer**, **Últimos 7 días**, **Este mes**) y un rango libre de hasta 92 días. Cada estudio cuenta sus días en su propia zona horaria.
- **Rendimiento.** Una fila por estudio en el que trabajaste: completas, horas de sesión y completas por hora, y una fila de total. Son los mismos números que ve la supervisión en el tablero y en Productividad. Sin horas de sesión, la tasa dice «—».
- **Mis llamadas.** Dos tablas, de todos los estudios o de uno: el **resultado de la línea** (lo que clasificó el sistema solo va en su propia columna) y el **resultado de la encuesta** de las que contestaron. Las llamadas administrativas se cuentan aparte, en una línea.
- **Excel.** El botón baja el mismo cuadro.

Solo ves lo tuyo: el servidor toma tu usuario de la sesión, no de lo que pide la pantalla.

## Supervisor

### Sala en vivo

Con la sala 100% remota, esta consola es el único mecanismo de control. Se actualiza sola; el indicador «en vivo» lo confirma.

![Sala en vivo: una tarjeta por puesto](img/sala.jpg)

**Buscar un puesto.** Arriba de las tarjetas podés escribir el nombre del encuestador o elegir un estado (por ejemplo, solo los que están clasificando). La sala se sigue actualizando sola y el filtro **sigue aplicado** en cada actualización: no hace falta volver a escribirlo. La cuenta «1 de 3» dice cuántos puestos del estudio quedan a la vista.

![La sala filtrada por encuestador](img/sala-filtro.jpg)

| Color del borde | Estado |
| --- | --- |
| Verde | Disponible, esperando caso o llamada |
| Azul | Con un caso en pantalla, todavía sin conectar (preview) |
| Naranja | En llamada |
| Ámbar | Clasificando: la llamada terminó y falta la disposición |
| Gris | En pausa |

**Pausas con tipo.** Una tarjeta en pausa dice el tipo y cuánto lleva: «Almuerzo · 18 min». Si el tipo tiene minutos máximos y se pasaron, se marca con el color de aviso: «Almuerzo · 42 min de 30». No se corta la pausa ni se saca al encuestador: si hace falta, hablale. Un encuestador en una pausa con tipo no se desconecta por estar 20 minutos sin tocar nada (sí si cierra la pestaña). Los tipos los define la administración (**Tipos de pausa**).

**Los teléfonos del caso.** En la ficha de un caso, los teléfonos dicen **Principal** (arriba) o **Secundario**, y «Secundario · agregado por Ana» si lo sumó un encuestador. Cada intento que no conectó dice la causa con su texto, por ejemplo «causa 41, Falla temporaria».

**Aviso de caída del tronco.** Si más del 20 % de las llamadas de los últimos 10 minutos (de todos los estudios, con al menos 20 llamadas) terminaron por una falla de la red del operador, arriba del reparto aparece en rojo: «Más del 20 % de las llamadas de los últimos 10 minutos fallan por la red del operador. Revisá el tronco antes de seguir», con «Desde las HH:MM» y cuántas fallaron. **No pausa el discador: lo decide la supervisión.** Lo razonable es avisar a sistemas y, si sigue, pausar los estudios en power y predictivo. Se va solo cuando el porcentaje baja del umbral con al menos 20 llamadas en la ventana: si pausaste todo, queda hasta que vuelva el tráfico. Los valores los cambia la administración (**Telefonía**); el detalle de cada aviso está en **Observabilidad**.

**Casos devueltos.** En los estudios donde el encuestador puede devolver casos a la cola, cada tarjeta dice «· devolvió N»: cuántos devolvió en el turno. No cuenta los que el sistema liberó solo por no tener un número discable. El filtro **Devolvió casos** deja solo a quienes devolvieron alguno. Muchos devueltos seguidos suelen ser alguien eligiendo qué casos llamar.

**Lo cobrado en el mes.** Cada tarjeta dice «· cobrado en diciembre $1.200,00»: lo que ese encuestador lleva cobrado en el mes según la **Liquidación**, el total de su fila (sin aportes ni impuestos). Se pide al entrar a **Sala en vivo** y cada 5 minutos, así que puede ir unos minutos atrás. Quien todavía no trabajó en el mes dice $0,00; un agente IA no se liquida y su tarjeta no lo dice. Lo ven la supervisión y la administración.

**Calidad de red del puesto.** Cada tarjeta muestra la pérdida de paquetes y el jitter de los últimos segundos, si la llamada va por TURN (relay) y el códec. Lo normal es G.711 (PCMA o PCMU): Asterisk solo puentea. Si un puesto habla Opus, la tarjeta dice «transcodifica» y arriba se cuenta cuántos están así: cada uno le suma trabajo al servidor. Con **más de 3 % de pérdida o más de 30 ms de jitter** la tarjeta se marca en rojo: ese encuestador probablemente se oye entrecortado. «Sin audio» quiere decir que el puesto no tiene la conexión de audio levantada.

**Escuchar y susurrar.**

1. Tocá **Conectar audio de escucha** una vez por turno. Esa conexión abre una sesión de escucha que no se cierra por inactividad, pero sí si cerrás la consola: dejala abierta mientras escuchás.
2. En una tarjeta en llamada, **Escuchar** te deja oír a las dos partes sin que nadie lo note.
3. **Susurrar** te deja hablarle solo al encuestador; el respondente no te oye.
4. **Dejar** corta la escucha.

**Los números de un encuestador.** Tocá la tarjeta (fuera de sus botones) y se abre un panel a la derecha con lo mismo que ese encuestador ve en su **Mis números**, para el turno de hoy y el estudio que estás mirando: completas, horas de sesión, horas en llamada, completas por hora y sus llamadas con las dos disposiciones. La fila **Promedio de la sala** pone al lado el promedio de los encuestadores que trabajaron hoy en el estudio: un número suelto no dice nada. La sala se sigue actualizando detrás, y los botones de la tarjeta (**Escuchar**, **Susurrar**, **Dejar**, **Cerrar sesión**) siguen a un clic. **×** o Escape cierran el panel. Para otro período, está el **Tablero**.

**Puestos que se fueron.** Si una tarjeta dice «sin señal hace…», el puesto dejó de avisar que está abierto: probablemente cerraron la pestaña o se cortó la conexión. A los 90 segundos la sesión se cierra sola y la tarjeta desaparece; el caso que tenía vuelve a la cola sin contar intento. Un puesto que pasa 20 minutos sin que nadie lo toque y sin llamada en curso también se cierra solo.

**Inactividad.** Con un caso abierto y sin llamada, un encuestador que no toca nada durante la tolerancia del estudio (**Tolerancia de inactividad (min)**, 5 por omisión) recibe un aviso y su puesto pasa a pausa, sin perder el caso. Su tarjeta lo marca y dice «Inactivo hace 06:12 (desde 14:03)», contado desde lo último que tocó y no desde el aviso, y arriba se cuentan los inactivos («2 inactivos ahora»). Cuando vuelve a tocar algo, la marca se va y la tarjeta acumula lo del día: «inactivo hoy 12:30 · 3 tramos». El filtro **Inactividad** (**inactivo ahora** o **no está inactivo**) deja solo a unos u otros. La tarjeta cuenta lo del estudio que estás mirando. Para otros días, está la vista **Inactividad** y el **Tablero**.

**«No atendió la llamada».** En power y predictivo, si a un puesto le llega una llamada ya conectada y el encuestador no toca nada en 15 segundos, el puesto pasa a pausa para que el discador no le mande otra, y la tarjeta se marca con un borde ámbar y ese aviso. La persona sigue en línea con ese puesto: intervení (escuchá, o avisale al encuestador por otro medio). Cuando el encuestador clasifica, el puesto vuelve a disponible y la marca desaparece.

**Cerrar la sesión de un puesto.** Cada tarjeta tiene **Cerrar sesión**. Pide confirmación y, al confirmar:

1. si hay una llamada en curso, se cuelga;
2. si el puesto tiene un caso, vuelve a la cola sin contar intento;
3. queda registrado que la cerraste vos, y a qué hora;
4. el encuestador ve «La supervisión cerró tu sesión» y vuelve a la elección de estudio.

Si la llamada ya terminó pero el encuestador todavía no la clasificó, la confirmación lo advierte: ese intento queda sin disposición.

![Cerrar sesión con un intento sin clasificar](img/sala-cerrar-sesion.jpg)

**Reparto de frescos y reintentos.** Arriba de los puestos se ve cuántos casos del pool se entregaron hoy, cuántos fueron frescos (nunca llamados) y cuántos reintentos, junto a la proporción configurada en el estudio. Se sortea en cada pedido, así que el efectivo puede diferir del configurado; si se aleja mucho, una de las dos poblaciones se está agotando.

### Discador en power y predictivo

En los estudios con sobre-discado, arriba de los puestos aparecen los indicadores del discador:

- **N vigente**: cuántas llamadas se originan por cada encuestador disponible.
- **Abandono real** en la ventana deslizante (30 a 60 minutos), con su umbral. Incluye los falsos positivos del detector de contestador, así que es la cifra que importa.
- **Abandono reportado**: sin falsos positivos. Siempre es menor o igual al real.
- **Descartadas**: llamadas que el sistema cortó antes de que atendieran porque la sala se vació. No son abandonos.

**Si el abandono real supera el umbral**, bajá N desde la consola con **Fijar N**. Si desmarcás «ajuste automático», el valor queda fijo hasta que lo vuelvas a cambiar. Un abandono quema el caso: es preferible tener encuestadores esperando que números quemados.

**Las agendas no las disca el discador.** Un caso reservado para un encuestador le llega a él en preview: lo ve y lo disca él, como hoy las agendas. El discador nunca lo toma, aunque ese encuestador no esté conectado; si no lo atiende, la reserva vence al cierre del día y el caso vuelve al pool como agenda vencida.

### Agendas y asignación

En **Supervisión → Agendas y asignación**, con el estudio elegido arriba.

**Asignar un caso a un encuestador.** Buscá el caso por teléfono (escrito como sea: `099 123 456`, `+598 99 123 456`, `0059899123456` son el mismo), por número de caso o por identificador. Ves su estado, los intentos y la última disposición. Si el teléfono está en más de un caso, se listan todos y elegís. Tocá **Asignar…**, elegí al encuestador (solo aparecen los activos asignados al estudio, con si están conectados) y, si querés, dejale una nota de hasta 200 caracteres. El caso queda **reservado** para él hasta el cierre del día de operación: es lo próximo que le llega (si está con otro caso, al terminarlo; si no está conectado, al entrar). No espera el reintento, pero si el caso tenía agenda no se llama antes de su ventana. En power y predictivo le llega en preview: lo ve y lo disca él.

| Si el caso… | Qué pasa |
| --- | --- |
| está cerrado (completa, rechazo definitivo, intentos agotados) | Se muestra, pero no se puede asignar |
| tiene el número en la lista de no volver a llamar, o un número que ya no se disca | No se puede asignar; se dice por qué |
| lo tiene abierto otro encuestador ahora | No se puede asignar hasta que lo suelte; se dice quién lo tiene |
| ya está reservado para otro | Se puede: asignarlo lo **reasigna**. Queda la liberación del anterior y la reserva nueva, con tu nombre |
| está en una cuota que ya se llenó | No se puede asignar: «Este caso está fuera de cuota («…»): no se le va a entregar a nadie» |
| es de una guía desactivada | Se puede, con el aviso de que no se entrega hasta que se reactive la guía |

Lo que asignás vos cuenta como un **compromiso** (hard): va antes que las preferencias de todos.

**El listado de agendas.** Debajo están todos los casos agendados o reservados del estudio, en el orden en que salen: primero los compromisos (hard), después las preferencias (soft), y dentro de cada clase por hora de la ventana. Por fila: caso y teléfono, la clase, ventana y hasta cuándo es exclusiva, para quién (o «cualquiera») y si la agendó él o se la asignó la supervisión, la situación, la nota de la supervisión y, debajo, la última nota del caso. Se filtra por encuestador, tipo (personal o general), clase, situación (vigentes, huérfanas, vencidas), entrega (las que no se van a entregar), muestra y fecha (hoy, mañana, próximos 7 días, más adelante, días anteriores, sin horario), y se busca por caso, teléfono, encuestador o cualquiera de las dos notas.

**Lo que no se va a entregar.** Una fila de una cuota que ya se llenó lleva «no se entrega: fuera de cuota («nombre de la cuota»)», y una de una guía desactivada, «no se entrega: guía desactivada («nombre»)». Arriba del listado, el aviso las cuenta («3 agendas o reservas no se van a entregar: 2 fuera de cuota, 1 por guía desactivada») y **Ver solo esas** las filtra. La marca se calcula en el momento: si la cuota se desocupa (se sube el objetivo, se anula una completa) o se reactiva la guía, desaparece sola y el caso vuelve a salir con su reserva. Si no va a volver, liberala o decidí qué hacer con la persona a la que se le prometió el llamado.

**Compromisos por rescatar.** Un compromiso cuya ventana empieza en menos de 30 minutos se resalta con «compromiso por empezar», y uno cuya ventana terminó sin que nadie llamara, con «compromiso: se pasó sin llamada». Son los que hay que mirar primero: alguien quedó esperando el llamado a esa hora.

**Reasignar y liberar.** Cada fila tiene **Reasignar** (elegís a otro encuestador) y **Liberar** (el caso deja de ser de alguien: queda como agenda para cualquiera, o vuelve al pool si no tenía horario). Las dos piden confirmación y quedan registradas con tu nombre. Para el encuestador que faltó: marcá las filas (o todas con la casilla del encabezado, después de filtrar por él) y usá **Reasignar…** o **Liberar** arriba del listado.

**Agendas huérfanas.** Una reserva de alguien que no está conectado a este estudio y cuya ventana empieza en menos de 30 minutos se resalta, y arriba del listado aparece el aviso con cuántas hay. Reasignala o liberala: si nadie la toma, vence al cierre del día. El listado se actualiza solo cada minuto.

Cuando un encuestador se desactiva o se lo saca del estudio, sus reservas se liberan solas (ver «Desactivar un usuario», en la sección del administrador).

### Descargar grabaciones

En **Supervisión → Descargar grabaciones**, con el estudio elegido arriba. Sirve para llevarse muchas grabaciones juntas (las completas de un encuestador, las de un día, las de un caso); para escuchar una sola, **Escuchar** sigue estando en la revisión de AMD y en la de fuera de marco.

![Descargar grabaciones: el pedido, su resumen y «Mis descargas»](img/descargas.jpg)

**Armar el pedido.** Lo único obligatorio es el rango de fechas (de la llamada, inclusive), para que nadie pida un estudio entero sin querer. Los demás filtros se combinan y, si no tocás ninguno, valen todos:

| Filtro | Qué elige |
| --- | --- |
| Disposición de teléfono | La de esa llamada, una o varias (por ejemplo, solo 4: contestó una persona) |
| Disposición de encuesta | La del intento, una o varias (por ejemplo, completa) |
| Encuestador | Uno o varios, también los que ya no están activos |
| Número llamado | El que se discó en esa llamada, aunque se haya agregado durante la encuesta. Escrito como sea |
| Número original del caso | El que vino en la guía. Escrito como sea |

Entran solo las llamadas de encuesta que conectaron: son las que se graban. Mientras cambiás el filtro, abajo se ve cuántas grabaciones hay, cuántos minutos, cuánto va a pesar y cuántas llamadas del filtro **no tienen grabación**, con el porqué: en power y predictivo el discador graba una muestra (el porcentaje del estudio), y una grabación recién hecha tarda unos minutos en subir desde el PBX. Si no hay ninguna grabación, el pedido no se puede confirmar.

**WAV o MP3.** WAV es la grabación original, unos 0,96 MB por minuto. MP3 pesa cuatro veces menos y alcanza de sobra para voz telefónica: elegilo salvo que necesites el original.

**Pedir y esperar.** **Pedir la descarga** no baja nada todavía: el pedido se arma aparte, sin frenar la sala, y aparece en **Mis descargas** «en cola», después «armando» con el porcentaje y al final «lista». La lista se actualiza sola; podés seguir trabajando en otra vista y volver. Si pasa de 4 GB, llega en varios ZIP numerados («Parte 1 de 3»…).

**Bajar.** Con el pedido listo, **Descargar** baja el ZIP. Vale **24 horas**: después el botón dice «Vencido, pedilo de nuevo», el archivo se borra solo y **Pedir de nuevo** abre el mismo filtro. Adentro, una grabación por llamada con un nombre que se entiende sin abrir nada, `fecha_hora_caso_encuestador_disptel-dispenc` (por ejemplo `2026-12-09_143015_H-17_Ana-Perez_4-3.mp3`; «sin» si la llamada no tiene esa disposición), y un `indice.csv` que abre en Excel con una fila por grabación: llamada, caso, identificador, encuestador, fecha y hora, duración, disposiciones, número llamado, número original, archivo y parte. Si una grabación ya no está en el bucket, el índice lo anota.

**Si falla.** El pedido queda en «falló» con el motivo y **Reintentar** lo vuelve a poner en la cola.

**Las grabaciones de un caso.** En **Agendas y asignación**, buscá el caso y tocá **Grabaciones…**: se abre el pedido con solo ese caso y el rango de sus llamadas.

**Queda registrado.** Las grabaciones son la voz de personas: cada pedido (quién, cuándo, con qué filtro y cuántas grabaciones) y cada vez que se genera el enlace de descarga quedan en el log. Cada uno ve solo sus pedidos; los encuestadores no tienen acceso.

### Detalle de llamadas

En **Supervisión → Detalle de llamadas** se baja una fila por cada llamada del estudio, para analizarla en Excel. Lo ven el supervisor, el administrador y el investigador. El investigador entra a la consola solo a esta vista.

**El filtro.** El estudio y el rango de fechas son obligatorios. Además se puede elegir encuestador, disposición de teléfono, disposición de encuesta y modo de discado; si no tocás ninguno, valen todos.

**Ver antes de bajar.** Mientras cambiás el filtro, abajo dice cuántas llamadas son, cuánto va a pesar más o menos y las primeras filas. Si son cero, **Bajar** queda apagado.

**El archivo.** Un CSV que Excel abre con las tildes bien, separado por punto y coma. Viene en uno de dos formatos:

- **INVOKE 2**: las dos disposiciones en columnas separadas, con código y nombre, y las horas en la zona del estudio. Al lado de `causa_fin` (el código de corte Q.850, por ejemplo `41`) vienen `causa_texto` (su texto, «Falla temporaria»; «causa no descripta» si no está en la tabla) y `sip_fin`, el código SIP final (por ejemplo `503`), cuando la central lo manda; si no, va vacío.
- **CDR anterior**: las columnas del CDR del sistema viejo, para las planillas que ya existen. Este formato se retira junto con el tablero viejo, y la pantalla lo avisa.

**Pedidos grandes.** Hasta 50 000 llamadas, el archivo se baja en el momento. Con más, el pedido se arma aparte, como las grabaciones, y se baja desde **Mis descargas** durante 24 horas.

**Queda registrado.** Cada descarga (quién, cuándo, con qué filtro y cuántas llamadas) queda en el log. En **Mis descargas** se ve como «N llamadas · CSV INVOKE 2» (o «CDR anterior»), y **Pedir de nuevo** vuelve al filtro.

**Todo el sistema (solo administración).** El administrador ve además la casilla **Todo el sistema**. Con ella el detalle trae las llamadas de todos los estudios (o de los que elijas) y las administrativas, con una columna `tipo` (`encuesta` o `administrativa`). El rango es obligatorio y las horas van todas en la zona del sistema (`America/Montevideo`), que el nombre del archivo dice: `detalle-sistema-AAAAMMDD-AAAAMMDD-America_Montevideo.csv`. En una administrativa, caso, identificador, muestra y disposición de encuesta van vacíos. Las filas de cada estudio son las mismas que en el detalle de ese estudio. La base rechaza el pedido si no lo hace un administrador.

### Parciales, AMD y casos derivados

**Promover una parcial.** En **Parciales** están las entrevistas interrumpidas, con el motivo frecuente, las observaciones, la última nota del caso y la muestra de la que salió. Se filtran por muestra y por motivo. Muchas de «Problema de audio» no son un problema de campo: mirá la calidad de red de esos puestos. La columna **Respuestas** cuenta las que tienen valor: lo que se descartó por quedar fuera del recorrido no cuenta. Una parcial nunca cuenta sola como completa: solo vos podés promoverla (**Promover a completa**), con un motivo, y queda registrado quién lo hizo y cuándo. Al promoverla se descarta lo que la entrevista había guardado fuera del recorrido para cuando se retomara, con vos como autor: a la completa llega solo lo del recorrido.

**Revisión del detector de contestador (AMD).** El detector a veces confunde a una persona con un contestador y le corta la llamada: es un abandono que no se ve. En **Revisión de AMD** se listan llamadas grabadas que el detector marcó como máquina, con el identificador del caso (se puede buscar por él o por el número, y elegir solo las pendientes o solo las que ya marcaste como persona). Tocá **Escuchar** (la grabación se abre en la consola) y, si era una persona, tocá **Era una persona**. La tasa de error se recalcula y entra en el abandono real. Conviene hacerlo todas las semanas, no una sola vez.

**Casos fuera de marco por encuestador.** Muestra cuántos casos derivados creó cada encuestador y cuántos terminaron en completa, y marca a quien se desvía mucho del resto de la sala. No implica mala fe: es el control normal sobre un procedimiento que crea casos.

**Revisión prioritaria de grabaciones.** En la misma pantalla están las completas de origen fuera de marco, con su grabación: se escuchan antes que el resto.

Las listas de esta sección tienen el mismo filtro: en **Parciales** y en la revisión prioritaria se busca por encuestador o por identificador del caso; en **Casos fuera de marco**, por encuestador; en **Teléfonos no discables**, por caso, número o quien lo reportó; en **Agendas y asignación**, como se explica arriba.

**Teléfonos no discables.** Cuando un encuestador devuelve un caso porque el número no se puede discar, el caso aparece en **Teléfonos no discables** con el número, quién lo reportó y su comentario. No es un intento y no entra en ninguna tasa. El caso vuelve a salir solo a las 4 horas, así que conviene resolverlo antes: con **Agregar teléfono** cargás el número correcto (el viejo queda en la muestra, pero el discado ya no lo elige) o con **Cerrar caso** lo cerrás como **20 · Filtrada**, con un motivo. En los dos casos sale de la lista. Si el caso traía respuestas de una entrevista anterior, al cerrarlo se descarta lo que quedó fuera del recorrido, como en cualquier final.

### Lista negra

**Sala → Lista negra** tiene dos pestañas:

- **Pendientes**: los números que reportaron los encuestadores y nadie resolvió, agrupados por motivo, con quién reportó, cuándo y desde qué caso. Marcás los que quieras (o un grupo entero) y **Validar** o **Descartar**, con una nota si hace falta. **Validar** saca el número del discado en **todos los estudios**, presentes y futuros; **Descartar** lo deja salir y el reporte queda descartado con tu nombre. Un número reportado varias veces se resuelve una vez.
- **En la lista**: los números bloqueados, con su origen («No volver a llamar» o «Reporte validado»), con buscador. **Dar de baja** (con una nota) lo vuelve a discar; alcanza también a los de «No volver a llamar».

**Historial**, en cualquier número, muestra todo lo que le pasó: cada reporte, validación, descarte, baja y cada «No volver a llamar», con quién, cuándo y por qué.

### Disposiciones

**Sala → Disposiciones** muestra el diccionario de disposiciones: cada versión publicada, la vigente (la que toman los estudios nuevos) y cuántos estudios usa cada una. Desde acá se mira; los cambios los hace la administración.

### Corregir clasificaciones

Un encuestador clasificó mal un intento: puso «Rechazada» a lo que era una completa, o confundió dos códigos. **Corregir clasificaciones** cambia la disposición de encuesta de ese intento. No borra ni edita nada: la corrección es un registro nuevo, con tu nombre, la hora y un motivo, y lo que el intento decía queda a la vista. Lo pueden hacer la supervisión y la administración.

1. Elegí el estudio y buscá el intento: por **teléfono** (escrito como sea: `099 123 456` y `+598 99 123 456` son el mismo; encuentra también los otros números del caso), por **fechas** del intento, por **encuestador** o por **número de caso**. Se combinan. **Solo los ya corregidos** deja los que alguien corrigió.
2. Cada fila dice lo que el intento dice hoy y, si se corrigió, lo que decía antes y cuántas veces se corrigió. «No decide el caso» quiere decir que el caso tuvo un intento después, y el resultado del caso sale de ese.
3. Tocá **Corregir** en la fila, elegí a qué código pasa y escribí el motivo. Antes de confirmar, la pantalla dice qué más cambia: si suma o resta una completa, si el caso se cierra o vuelve a la cola, si el estudio está cerrado.

Para corregir **varios a la vez** (un encuestador que clasificó mal toda una tarde), tildá las filas y tocá **Corregir N elegidos**: el mismo código y el mismo motivo para todos. Al final dice cuántos se corrigieron, cuántos ya decían eso y cuáles no se pudieron corregir, y por qué.

**Lo que no se puede corregir**, y la pantalla lo dice:

- un intento sin disposición de encuesta (que no fue un «Contesta»): no hay nada que corregir;
- a un código que agenda: eso es reagendar el caso, no corregir;
- a un código interno del sistema, o a uno que no está habilitado ni para el encuestador ni para la supervisión;
- un caso que un encuestador tiene abierto en este momento: esperá a que lo clasifique;
- sin motivo.

**Qué cambia.** La corrección cuenta como si el encuestador hubiera puesto ese código en ese intento: la ficha técnica, las tasas, las cuotas, la productividad de ese encuestador ese día y el detalle de llamadas la leen solos. Si el código nuevo cierra el caso, el caso se cierra; si lo devuelve a la cola, vuelve, salvo que se haya cerrado por un tope de intentos. Si corregís el último intento de una **Interrumpida** a un código que cierra (por ejemplo, **Completa**), se descarta lo que la entrevista había guardado fuera del recorrido para retomarla, igual que al promover una parcial. Una corrección se puede volver a corregir; queda la cadena entera.

**Un estudio cerrado** también se corrige, pero su informe puede estar entregado: la pantalla lo avisa antes de confirmar y el estudio queda marcado, «números cambiados después del cierre», hasta que investigación lo da por revisado en **Reportes**.

En la ficha del caso, y en las notas que ve el encuestador, cada intento corregido dice qué decía, qué dice ahora, quién lo corrigió y por qué.

Si un cambio de configuración recalculó el caso, la ficha lo dice debajo de los intentos, con la fecha, quién hizo el cambio y qué le pasó al caso: «Recalculado por cambio de configuración de Laura: reprogramado para el 2026-12-28 16:30», «… cerrado (tope de intentos)», «… reabierto (ya no supera los topes)», «… reabierto (su cuota ya no está llena: Mujeres 18–29)», «… sacado de la pantalla del encuestador; próximo intento el …» o «… intentos por franja recontados con las franjas nuevas (el próximo intento no cambia)».

Para ver todo lo que le pasó al caso, no solo sus intentos, la ficha tiene **Ver auditoría**: abre la **Auditoría de caso** con ese caso.

### Inactividad

**Inactividad**, en la barra lateral de la consola, es el informe por encuestador y día del tiempo quieto con un caso abierto. Lo ven la supervisión y la administración.

1. Elegí **Desde** y **Hasta** (los dos días entran; a lo sumo 92 días por informe) y, en **Estudios**, uno, varios o ninguno marcado para todos.
2. La vista previa trae una fila por día y encuestador: **Fecha**, **Encuestador**, **Estudios**, **Tiempo logueado**, **Tiempo asignado** (con un caso en pantalla), **Tiempo inactivo** y **Tramos inactivos**; después, una columna por cada tipo de pausa usado en el período (por ejemplo **Almuerzo** o **Capacitación**, también los desactivados) con su tiempo, y **Horas trabajadas**; con el total al final.
3. **Descargar CSV** o **Descargar Excel** bajan lo mismo. El Excel trae además una hoja «Ficha» con el período, los estudios y la hora del corte.

**Horas trabajadas** = tiempo logueado menos las pausas de tipos que no cuentan como horas trabajadas (por ejemplo, logueada 5 h con 45 min de Almuerzo y 30 de Capacitación: 4 h 15). Son las mismas que usa la **Liquidación** para el mínimo de horas del jornal. Las pausas de antes de los tipos de pausa no tienen tipo y no restan; cambiar si un tipo cuenta no cambia las pausas ya hechas.

Un tramo inactivo empieza en lo último que tocó el encuestador (no en el aviso) y se cuenta entero: con una tolerancia de 3 minutos, una parada de 10 son 10 minutos inactivos, no 7. Quieto en una llamada o sin caso no es inactividad. Un tramo se cuenta el día en que empieza. Los días son los del sistema; los tableros usan la zona del estudio, así que un tramo cerca de la medianoche puede caer en otro día.

### Auditoría de caso

Para responder un reclamo («me llamaron diez veces», «nunca me llamaron», «me cortaron») sin pedir datos a nadie. En la barra lateral de la consola, sección **Auditoría → Auditoría de caso**. La ven solo la supervisión y la administración, en todos los estudios, también los cerrados; la investigación no la ve.

1. Arriba, elegí el estudio. Escribí el teléfono como sea (`099 123 456`, `099123456` o `+598 99 123 456` son el mismo) y tocá **Buscar**.
2. Aparecen los casos del estudio que tienen ese número en la muestra y también los que lo llamaron aunque no esté en su muestra (un número que agregó el encuestador). Las llamadas administrativas no son casos y no aparecen. Si el número no está en ningún caso, dice «Ese número no tiene casos ni llamadas en este estudio».
3. Con un solo caso, su historia se abre directo. Con varios, se listan con **Identificador**, **Muestra**, **Estado**, **Última disposición** y **Por qué aparece** («en la muestra», «llamado desde el caso» o, con las dos, «en la muestra y llamado»), y elegís uno con **Ver**. Se muestran hasta 20; si hay más, lo dice.

**La historia del caso.** Todo lo que le pasó, del más viejo al más nuevo y sin límite de cantidad: desde la carga de su muestra (o desde que el encuestador lo creó), cada asignación, cada llamada a cualquiera de sus teléfonos con lo que pasó en la central, cada disposición, las pantallas de la entrevista con su hora y su tiempo, las correcciones de clasificación, las notas, las reservas y agendas, los cierres con su motivo, la escucha de la supervisión y el suplente que lo trajo. Cada fila tiene **Fecha** y **Hora** (con segundos, en la hora del estudio), **Caso**, **Identificador**, **Número** (el discado, en los eventos de una llamada), **Evento** (el nombre técnico), **Descripción** (el evento en palabras), **Encuestador**, **Autor**, **Llamada** y **Detalle** (**ver** abre los datos crudos del evento). Por ejemplo:

- «Seleccionado del estudio y asignado a Ana Pérez»: el sistema se lo dio a Ana del estudio. En power y predictivo, la primera fila de cada intento es «Seleccionado del estudio por el discador predictivo» (o power), y después «Conectado con Ana Pérez».
- «Asignado por el supervisor Juan Gómez»: vino de **Agendas y asignación**, y el autor es ese supervisor.
- «Llamada al 099123456», «Atendida», «Llamada finalizada (causa 16, Liberación normal)»: la central anota cómo terminó cada llamada. La causa es el código de corte (Q.850), con su texto; una que no está en la tabla dice «causa no descripta».
- «Disposición de teléfono: 6 No contesta (causa 19, No atiende (timbró))» con autor `sistema`: la clasificó el sistema solo, por la causa con que terminó la llamada; el encuestador sigue en su columna. Una falla de la red del operador dice, por ejemplo, «Disposición de teléfono: 33 Falla de red telefónica (causa 41, Falla temporaria)». La que pone el encuestador no lleva la causa.
- «Pantalla S_SUC, 42 s»: la pantalla y cuánto estuvo en ella.
- «Seleccionado del estudio por el discador power (principal)» o «Llamada al 099123456 (secundario, retoma la entrevista)»: a qué teléfono del caso fue cada llamada y, si siguió una entrevista cortada, que la retomó. «Entrevista retomada en otra llamada» marca dónde siguió.

**Autor** se llena solo cuando no fue el encuestador: un supervisor, la administración, `sistema` o `pacer` (el discador). Al clasificar, el caso se suelta sin una fila propia: no busques un «Liberado» después de cada disposición. «Liberado» aparece cuando el caso se devolvió o se soltó por otra razón (devuelto a la cola, sesión cerrada, inactividad).

**Lo que nunca muestra:** lo que contestó la persona. Ni la descripción ni el detalle traen valores de respuestas: solo qué pantallas, cuándo y cuánto tiempo.

**Las casillas.** Por defecto se ven los eventos operativos. **Incluir técnicos** suma, más tenues, los de la central y el sistema («Timbrando», «Grabación terminada», «Grabación subida»). Las llamadas al número buscado salen resaltadas, y **Solo este número** deja solo las filas de esas llamadas. A la derecha, la cuenta: «4 de 12 eventos». Las casillas filtran lo que ya llegó: no vuelven a consultar.

**Descargar.** **Descargar** baja en CSV lo que estás viendo, con las casillas como están: un archivo que Excel abre con las tildes bien, separado por punto y coma, con las mismas columnas. Se llama `{código del estudio}_auditoria_caso_{el número como lo escribiste}.csv`, por ejemplo `BCO24_auditoria_caso_099123456.csv`. Con varios casos, **Descargar todos** baja la historia de todos en el mismo archivo, una detrás de la otra; la columna `caso` dice de cuál es cada fila.

**Desde la ficha del caso.** En **Corregir clasificaciones**, la ficha de un caso tiene **Ver auditoría**: abre esta pantalla con ese caso, sin escribir el teléfono. Como no hay un número buscado, no hay filas resaltadas ni casilla **Solo este número**.

**Queda registrado.** Cada búsqueda (quién, qué estudio, qué número y cuántos casos encontró), cada apertura de un caso y cada descarga (quién, de qué caso, con qué casillas y cuántas filas) quedan en el log, y se ven en la **Auditoría de estudio**. Los archivos tienen teléfonos y notas de personas: bajá lo que necesites y borralo cuando termines.

### Auditoría de estudio

El registro de todo lo que pasó en un estudio, con filtros: qué casos tomó una encuestadora y cómo los clasificó, quién cambió la configuración, quién bajó qué. En **Auditoría → Auditoría de estudio**, con el estudio elegido arriba (también los cerrados). La ven solo la supervisión y la administración.

**El filtro.**

| Filtro | Qué elige |
| --- | --- |
| Desde y Hasta | Los días, los dos incluidos, en la hora del estudio (la pantalla dice cuál). Por defecto, los últimos 7 días |
| Encuestador | Uno, varios o «todos». Están los asignados al estudio y quienes trabajaron en él, también los inactivos y los que ya no están asignados. Un evento es de una encuestadora si es suyo o de una de sus llamadas: la disposición que puso el sistema en su llamada cuenta para ella |
| Tipo de evento | Grupos (**Asignaciones**, **Llamadas**, **Disposiciones**, **Entrevista**, **Agenda y cierres**, **Sesiones e inactividad**, **Supervisión**, **Muestra**, **Configuración**, **Lista negra**, **Descargas y auditorías**, **Recálculos**, **Liquidación**) y, en **por tipo**, tipos sueltos. Sin marcar nada, entran todos los operativos |
| Incluir técnicos | Apagada por defecto. Suma los técnicos (estado del puesto, ajustes del discador, descargas listas o fallidas…) |

Entran los eventos del estudio tengan o no caso: asignaciones, llamadas, sesiones e inactividad de sus encuestadores, cambios de configuración, cargas de muestra, descargas y las propias auditorías. Lo que no es de un estudio no entra, aunque marques **Incluir técnicos**: la lista negra de todo el sistema, el timbrado y la subida de grabaciones (están en la auditoría de caso), las pruebas de audio y de discado y los usuarios. Las escuchas que terminaron antes de esta versión tampoco.

**Ver antes de bajar.** **Ver** cuenta y muestra arriba «N eventos», el peso aproximado y el nombre del archivo; abajo, las primeras 50 filas en orden de fecha y hora, con las mismas columnas que la auditoría de caso. Un clic en una fila con caso abre su **Auditoría de caso** (eso queda registrado como una consulta); al volver, el resultado sigue ahí. Si cambiás el filtro, el resultado se borra: tocá **Ver** de nuevo. Mirar el total y las primeras filas no queda registrado.

**Bajar.** El archivo trae exactamente lo que se contó al tocar **Ver**, aunque sigan llegando eventos, con el mismo formato de la auditoría de caso. Se llama `{código del estudio}_auditoria_estudio_{desde}_a_{hasta}.csv`, por ejemplo `BCO24_auditoria_estudio_2026-12-01_a_2026-12-28.csv`.

- Hasta 50.000 eventos, **Descargar** lo baja en el momento.
- Con más, el botón dice **Pedir la descarga**: se arma aparte, sin frenar la sala ni el discador, y aparece en **Mis descargas**, en la misma pantalla, como «Auditoría de estudio · del … al … · todos los encuestadores · solo operativos» con «N eventos» y «CSV». Pasa por «en cola», «armando» con el porcentaje y «lista». **Descargar** lo baja durante **24 horas**, y solo vos podés usar ese enlace. Vencido, **Pedir de nuevo** abre esta pantalla con el mismo filtro y vuelve a contar. Si falla, **Reintentar**.

**Queda registrado.** Cada descarga, directa o pedida (quién, con qué filtro y cuántas filas), queda en el log y se ve acá mismo, en el grupo **Descargas y auditorías**.

### Liquidación

Lo que lleva cobrado cada encuestador en el mes por su producción: las completas por el valor del caso, con sus sobreprecios, y el complemento hasta el jornal mínimo de los fijos. En la consola, sección **Liquidación** de la barra lateral. La ven la supervisión y la administración; la investigación y los encuestadores no.

Arriba dice siempre: «Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo». Los aportes, el IRPF, el aguinaldo, la licencia y el recibo siguen en la liquidación contable.

**El mes.** Por defecto, el actual. El selector lista los últimos 24 meses; el actual dice «(actual)». **Actualizar** vuelve a calcular.

**Estado del mes.**

- **Abierto**: «diciembre de 2026: abierto. Se recalcula cada vez que se abre: cifras al 29/12/26, 14:05.». Cada vez que abrís la pantalla o tocás **Actualizar**, refleja las completas y las correcciones hasta ese momento.
- **Cerrado**: «noviembre de 2026: cerrado el … por …, con $1.430,00 para 2 encuestadores. No cambia salvo que la administración lo reabra.». Muestra lo que se guardó al cerrar.

Al lado dice en qué zona se cuentan los días («Días en America/Montevideo.»): una completa cuenta el día de la entrevista en esa zona. Debajo, los avisos: los estudios con completas y sin valor del caso (suman $0 y el mes no se puede cerrar), quienes no tienen condición cargada (se liquidan como variables, sin sobreprecios) y los fijos sin parámetros del sistema. Sin nada que avisar, dice «Sin avisos: todos los estudios con completas tienen valor y todos los encuestadores, condición.».

**Encuestadores.** Una fila por encuestador con completas u horas en el mes: **Encuestador**, **Condición** (fijo, variable, «fijo y variable» si cambió en el mes, o «Sin condición cargada»), **Completas**, **Por casos**, **Complementos**, **Ajustes** y **Total**, y abajo la fila **Total**. Si nadie trabajó, dice «Nadie tuvo completas ni horas en este mes.». Un monto negativo se escribe en rojo y así: «−$230,00».

**El detalle.** Tocá una fila (o llegá con Tab y apretá Enter) y se abre día por día:

| Columna | Qué dice |
| --- | --- |
| Día | «lun 02/11» |
| Completas por estudio | «3 en A, 1 en B»; un estudio sin valor lo aclara |
| Por casos | Lo de ese día, redondeado al centavo |
| Horas trabajadas | El tiempo logueado del día menos las pausas de tipos que no cuentan (por ejemplo, Almuerzo): las mismas **Horas trabajadas** del informe de **Inactividad** |
| Mínimo de horas | El de lunes a viernes o el de sábado y domingo; «—» para un variable |
| Jornal | «común $1.200,00» o «calificado $1.500,00» (si ese día tuvo horas en un estudio calificado); «—» para un variable |
| Complemento | Lo que falta hasta el jornal, si llegó al mínimo de horas |
| Total del día | Por casos más complemento |

Debajo, **Ajustes**: lo que viene de un mes ya cerrado, con su motivo, por ejemplo «Corrección del caso 4512 del 12/11: completa → rechazada, −$230,00». Sin ajustes, «Sin ajustes en este mes.».

**Cómo se cuenta.**

- Una completa es la última disposición de encuesta del caso, si es completa. Cuenta para el encuestador que hizo la entrevista y el día de la entrevista, aunque la haya corregido o promovido un supervisor otro día. Una completa corregida a otro código deja de contar.
- Por casos = completas × valor del caso × (1 + % antigüedad + % idiomas). Se redondea al centavo una vez por día.
- Un fijo que llegó a las horas mínimas del día (en horas trabajadas) y cobró por casos menos que el jornal recibe la diferencia (el complemento). El jornal es el calificado si ese día trabajó, aunque sea un rato, en un estudio calificado. Un variable cobra solo por casos.
- Cada día se calcula con los valores vigentes ese día: un cambio de valor a mitad de mes no altera los días anteriores.
- Los agentes IA no se liquidan.

**Descargar.** **Descargar Excel** baja tres hojas: **Resumen** (la leyenda en la primera fila, el mes, el estado, la zona, los avisos y una fila por encuestador), **Detalle diario** (una fila por encuestador, día y estudio, con el valor del caso, los sobreprecios, las horas, el mínimo, el jornal y el complemento) y **Ajustes**. **Descargar CSV** baja el detalle diario, separado por punto y coma y con coma decimal. El nombre dice el mes y el estado: `liquidacion_2026-12_abierta.xlsx`, `liquidacion_2026-11_cerrada.csv`. Un mes cerrado baja lo que se guardó al cerrar. Cada descarga queda registrada: quién, qué mes, en qué estado y qué formato.

**Historial del mes.** Si el mes se cerró o se reabrió alguna vez, abajo de **Estado del mes** está el **Historial del mes**: «Cerrado el … por …: $1.430,00 para 2 encuestadores (vigente)» y «Reabierto el … por … (el cierre era de $1.430,00): «motivo»». Cada cierre tiene **· bajar Excel · CSV**: baja ese cierre tal como se guardó, aunque después se haya reabierto (el nombre lleva su número, `liquidacion_2026-11_cerrada_cierre-1.xlsx`).

Cerrar y reabrir el mes es de la administración: ver «Liquidación de los encuestadores» en su capítulo.

### Tablero: vista Sala

La consola es para el momento; el **Tablero** es para mirar después qué pasó con la gente. Entrá por el acceso **Tablero** de la barra lateral: el supervisor ve la vista **Sala**.

Arriba se elige el **estudio** y el **período**: hoy, los últimos 7 días, el operativo completo (lo que se abre por defecto) o entre dos fechas. Los días son los del estudio, en su zona horaria, y los dos extremos entran.

- **Productividad por encuestador**: horas de sesión, ocupación, intentos, contactos, completas, **cooperación** y **completas por hora** en la misma fila. Son exactamente los números del reporte de productividad para ese período. Como en los reportes, se miran juntas: una sola de las dos empuja a la sala en la dirección equivocada. Con menos de 30 casos, la cooperación aparece como «x de y».
- **Calidad de audio**: de las muestras de red tomadas durante los turnos del estudio, cuántas tuvieron red degradada (con los mismos umbrales que la consola), cuántas fueron por TURN y cuántas en Opus, que obliga al servidor a transcodificar.
- **Parciales** y **casos fuera de marco por encuestador**: las mismas listas de la consola, para revisar sin apuro.
- **Del caso a la llamada (preview)**: cuántos segundos pasan entre que le llega el caso al encuestador y sale la llamada, en mediana y percentil 90. Se separa lo que salió solo (disparo automático) de lo que originó el encuestador. Un hueco largo en preview es tiempo de sala que se va leyendo la ficha.
- **Devueltos a la cola**: cuántos casos devolvió cada encuestador en el período. No cuenta los que el sistema liberó solo por no tener número discable, que se dicen aparte. Se cuentan desde esta versión: los devueltos de antes no se distinguen.
- **Correcciones de clasificación**: cuántos intentos de cada encuestador se corrigieron en el período, y cuántos pasaron a completa o dejaron de serlo. Muchas correcciones sobre la misma persona son una señal de capacitación, no de mala fe.
- **Interrumpidas por motivo**: cuántas interrumpidas hubo con cada motivo y qué parte del total son. «Sin motivo de la lista» son las de antes de esta versión.
- **Duración neta**: arriba, «Duración neta media por caso del estudio», y en **Productividad por encuestador** la columna **Duración neta media**. Es el tiempo que los encuestadores tuvieron cada caso trabajado en pantalla, menos su inactividad, sin la escucha de la supervisión, en minutos:segundos.
- **Tiempo asignado e inactividad**: por encuestador, **Logueado**, **Asignado**, **Inactivo** y **Tramos inactivos**, con el total. Asignado menos inactivo es la duración neta. Es tiempo y tramos, no una tasa. En el Excel es la hoja «Inactividad».

El tablero no es en vivo: cada vez que cambiás el estudio o el período lee lo registrado hasta ese momento.

**Exportar a Excel.** El botón de arriba a la derecha baja la vista que estás mirando, con el estudio y el período elegidos: una hoja por tabla, más una «Ficha» con el estudio, el período y la hora del corte. Los números son los mismos de la pantalla. Las tasas son porcentajes de verdad (se pueden sumar o graficar en la planilla), salvo las que tienen menos de 30 casos de base: esas van como texto, «x de y», igual que en pantalla.

## Administrador

### Crear y configurar un estudio

1. **Estudios → Nuevo estudio**: código, nombre, cliente, **tipo de marco** y modo de discado. Marcá «prueba o capacitación» si no es un estudio real: así no aparece en ningún reporte.
2. **Parámetros**: completá el objetivo de completas, los topes de intentos, los reintentos y las franjas. **Tolerancia de inactividad (min)** es cuánto puede quedar quieto un puesto con un caso abierto y sin llamada antes del aviso y la pausa (5 por omisión, de 1 a 60; ver «Inactividad», en Supervisor). Cambiarla rige para los tramos que empiezan después: no reescribe lo pasado.
3. **Muestra**: cargá la guía.
4. El **cuestionario**: el investigador lo publica en el editor, o en **Parámetros → Estudio y muestra** elegís uno que ya existe (ver «El cuestionario del estudio»).
5. **Encuestadores asignados**: marcá quiénes trabajan en el estudio. Con muchos encuestadores, buscá por nombre o elegí **Asignación: asignados** para ver solo los tildados (cuenta lo que está tildado en pantalla, aunque todavía no guardaste).
6. **Activar**. Un estudio sin cuestionario publicado no se puede activar. Al activarse, quedan fijas las versiones del diccionario y de las fórmulas con las que se va a reportar.
   Si el cuestionario usa `{guia.ciudad}` y ninguna guía del estudio carga esa propiedad, la activación lo avisa: el speech la mostraría vacía. No la bloquea, porque puede ser una guía que todavía no se cargó.

**Pausar y cerrar.** **Pausar** y **Cerrar** piden confirmación, porque sacan del estudio a quien está trabajando en él: cada puesto ve «El estudio se pausó» (o «se cerró») y vuelve a la elección de estudio, y el discador deja de llamar en segundos. Quien está en una llamada la termina y la clasifica antes de salir; el aviso de arriba dice cuántos quedaron así. Pausar conserva las agendas personales («Que la retome yo»), que vuelven a valer si se reactiva el estudio; **cerrar las libera**: quedan como agendas generales. La lista de **Estudios** muestra por defecto los no cerrados; para ver los cerrados, elegí **Estado: todos** o **cerrado**.

**Desactivar un usuario.** En **Usuarios → Editar**, destildá **Activo**. Antes de guardar, el sistema dice qué se va a cerrar, por ejemplo «Ana está en llamada en el estudio X y tiene 4 agendas personales para hoy que van a quedar libres para cualquier encuestador». Al confirmar, en un solo paso:

- se le cierra la sesión: la llamada en curso se corta, el caso que tenía vuelve a la cola sin contar intento (como cuando la supervisión cierra un puesto) y el puesto dice «Tu usuario fue desactivado»;
- sus agendas personales, de todos los estudios, quedan como agendas generales;
- no puede volver a entrar.

No se lo saca de sus estudios: en «Encuestadores asignados» aparece atenuado, con la marca «inactivo», y no se lo puede tildar en otro. Si se lo reactiva, vuelve a sus estudios; las agendas liberadas no vuelven. Sacar a un encuestador de un estudio también libera sus agendas personales de ese estudio. Reportes, tablero y grabaciones lo siguen mostrando: la historia no cambia. Quién lo desactivó o reactivó, y cuándo, queda registrado. La lista de **Usuarios** muestra por defecto solo los activos; para ver los demás, elegí **Estado: todos** o **inactivos**.

![Parámetros del estudio](img/parametros.jpg)

**Tipo de marco y casos fuera de marco.**

| Tipo de marco | Fuera de marco por defecto |
| --- | --- |
| Muestra probabilística de población general | Apagado: cualquier agregado rompe el diseño |
| Base de clientes del cliente | Apagado: el marco es cerrado |
| Empresas o instituciones | Prendido: la derivación interna es parte del trabajo |
| Población difícil de alcanzar | Prendido: el referido puede ser el único camino |

La **alerta de composición derivada** (por estrato) es del estudio. El **tope de casos fuera de marco** es de cada guía: al alcanzarlo, el sistema deja de permitir crear derivados en esa guía.

**El modo de discado.** Se elige en una escalera de cinco escalones, de menos a más agresivo:

| Escalón | Quién origina la llamada | Riesgo de abandono |
| --- | --- | --- |
| **Manual** | El encuestador marca los números con el teclado | No |
| **Preview** | El encuestador, cuando toca **Llamar** después de leer la ficha | No |
| **Preview con disparo automático** | El sistema, apenas le llega el caso al encuestador, al teléfono principal | No: la llamada sale con un encuestador ya asignado |
| **Power** | El sistema, varias por encuestador disponible, con N fijo | Sí |
| **Predictivo** | El sistema, con N ajustado al abandono objetivo | Sí |

Los parámetros del discador (abajo) solo aparecen en Power y Predictivo. Pasar a cualquier otro escalón apaga el disparo automático.

**Teléfonos secundarios.** Cada caso tiene un teléfono **principal** y, si tiene más, **secundarios** (se elige al cargar la guía: ver «Muestra y cuotas»). Con disparo automático, en power y en predictivo, el sistema llama al principal; si el principal no se puede discar (lista negra, número prohibido, tipo que el estudio no disca), al primer secundario que sí. Ya no rota entre los números del caso. En la tarjeta **Discado**, la casilla **Llamar automáticamente a los teléfonos secundarios** (apagada de entrada) hace que, si el principal da **3 Ocupado**, **6 No contesta**, **7 Fuera de servicio**, **8 Desconectado**, **9 Contestador verificado**, **31 Contestador detectado** o **33 Falla de red telefónica**, se llame enseguida al secundario siguiente, en su orden, en la misma asignación, hasta que uno da otro resultado o no quedan números. Si la cadena termina sin éxito, el caso se reprograma con la regla de la disposición del principal. **Cada llamada cuenta como intento**, salvo una **33 Falla de red telefónica**: un caso con tres números puede usar tres en una asignación, así que revisá el **Tope de intentos por caso** antes de prenderla. En manual y en preview no aplica (el encuestador elige a qué número llamar), pero el valor se guarda. Cambiarla queda registrado y rige desde la próxima asignación. El documento `docs/Selección de casos y modos de discado — INVOKE 2.md` explica cada modo en detalle y qué tocar para cambiar cada cosa.

**Devolver casos a la cola.** **El encuestador puede devolver casos a la cola** viene tildado. Destildado, el puesto no ofrece **Devolver a la cola**, así que el encuestador llama lo que le toca. Los casos sin un número que se pueda discar vuelven a la cola solos igual.

**Parámetros de discado.**

| Parámetro | Qué controla |
| --- | --- |
| N inicial / N máximo | Llamadas por encuestador disponible al arrancar, y el techo que el ajuste automático no puede superar |
| Abandono objetivo | La tasa de abandono tolerada (0,03 = 3 %). Es del estudio, no del sistema |
| Ajuste automático | Si N se recalcula con la tasa de contacto de la franja o queda fijo |
| Ventana | Minutos de la ventana deslizante del abandono (30 a 60) |
| Mínimo de agentes para predictivo | Con menos encuestadores disponibles que este número, el predictivo trabaja como power |
| Proporción de casos frescos | Probabilidad de que cada pedido de caso salga de los nunca llamados (0,5 = mitad y mitad). Se sortea en cada pedido; si una de las dos poblaciones se agota, se usa la otra |

**Grabación.** Se graban todas las llamadas de encuesta conectadas; las administrativas no. Las grabaciones se suben solas al almacenamiento de la casa y se escuchan desde la consola de supervisión.

**Reintentos y franjas.** Cada resultado reintentable tiene su **espera**, un **tope** opcional y una **ventana**: *misma* (reintenta en la misma franja), *rotar* (siempre en otra franja) o *cualquiera*. Los valores de partida son los del sistema anterior: ocupado 30 min, no contesta y contestador 120 min, fuera de servicio y desconectado 180 min. En los estudios en la versión 3 del diccionario, además, **33 Falla de red telefónica**: 30 min, tope 5, ventana *cualquiera*. Además está el tope de intentos por caso y por franja: al alcanzarlo, el caso pasa a no-contacto definitivo.

**Las fallas de red no gastan intentos.** Cuando una llamada termina por una falla de la red del operador (causas Q.850 34, 38, 41 y 42), el sistema la clasifica solo **33 Falla de red telefónica**: no suma a los intentos del caso ni de la franja, no activa sustitutos ni suplentes y se reintenta con su propia regla; con la quinta, el caso se cierra por tope de disposición. El encuestador no la elige. Los estudios en la versión 1 o 2 del diccionario no tienen la 33: ahí una falla de red queda como **6 No contesta** y cuenta como intento. El discador predictivo no cuenta la 33 en su tasa de contacto.

**Franjas por tipo de día.** Las franjas se arman en tres bloques: **Lunes a viernes**, **Sábado** y **Domingo**, cada uno con sus horarios (**Agregar**, y ✕ para quitar). Con el control de franjas prendido, un día sin franjas no se llama: el próximo intento lo saltea (apagado, ver «Control de franjas»: el reintento solo respeta la espera). Una franja se identifica por su nombre: el tope de intentos por franja y la tasa de contacto del discador cuentan juntos la «tarde» de semana y la del domingo. Si querés contarlas aparte, ponele otro nombre («tarde domingo»).

**Las franjas se pueden cambiar con el estudio en campo.** Cada llamada guarda la franja en que se hizo, así que el tablero, el CDR y la tasa de contacto del discador no se mueven: una llamada de ayer a las 15:00 sigue en «mañana» aunque hoy la mañana termine a las 13:00. Para el tope de intentos por franja, en cambio, los intentos de cada caso se vuelven a contar por la hora de cada llamada con las franjas nuevas: esa llamada cuenta en la franja que hoy cubre las 15:00, y renombrar una franja no deja intentos sueltos. Si renombrás o borrás una franja, el tablero sigue mostrando la vieja, con su nombre de entonces, en los días en que tuvo llamadas.

**Control de franjas.** Arriba de las franjas está la casilla **Control de franjas**, para todo el estudio, prendida de entrada. *Apagado: los reintentos solo respetan la espera; las franjas se usan para reportes y para el cierre del día.* O sea: con el control apagado, un «No contesta» a las 10:00 con espera de 120 minutos queda para las 12:00 aunque las 12:00 caigan fuera de toda franja; no rigen la ventana ni el tope por franja (los topes por caso y por disposición sí). Las llamadas siguen guardando su franja y, al volver a prenderlo, los intentos hechos con el control apagado cuentan en la franja de su hora. Un estudio sin franjas funciona igual con la casilla en cualquier posición. Solo un administrador la cambia, y el cambio queda en el historial del estudio.

**El recálculo de los casos.** Cambiar las reglas de reintento (espera, tope o ventana de una disposición), los topes de intentos por caso o por franja, las franjas, **Control de franjas**, la zona horaria o una cuota que se controla durante la entrevista **recalcula todos los casos del estudio** con la configuración nueva. También el objetivo de completas, si hay cuotas de entrevista por porcentaje. Un caso cuyo próximo intento cambia se reprograma; uno que pasa un tope se cierra; uno cerrado por un tope que ya no lo alcanza vuelve a pendiente con sus intentos y su historia; una agenda conserva su hora. No se tocan los casos frescos, los que están en llamada ni los cerrados por otro motivo, y un caso cerrado que ya activó a su suplente no se reabre. Un estudio pausado recalcula; uno cerrado, no; uno que todavía no llamó, tampoco (no hay qué recalcular). Una cuota que se controla antes de discar no recalcula: se mira en cada entrega.

- **Antes de guardar.** Si algún caso cambia, **Guardar** abre **Este cambio recalcula los casos del estudio**, con lo que va a pasar: **Se reprograman**, **Se cierran por tope de intentos**, **Se cierran por tope de disposición**, **Se cierran por tope de franjas**, **Se reabren por tope**, **Se reabren por Fuera de Cuota**, **Salen de la pantalla de un encuestador** y **Cerrados que no se reabren porque ya activaron un suplente**. Solo aparecen las filas que no dan cero. Se calcula con la misma cuenta que el recálculo, y no escribe nada. **Volver** no guarda nada; **Guardar y recalcular** guarda, y sale «Estudio actualizado. Los casos se recalculan en segundo plano.». Si ningún caso cambia, guarda sin preguntar.
- **Mientras corre.** Corre en segundo plano, de a tandas: el pool y el discador siguen entregando y los encuestadores siguen trabajando. Junto a **Guardar** se ve «Recalculando: 4.200 de 12.000 casos» y, al terminar, «Recalculado el 25/12 a las 14:32 por Laura: 1.240 reprogramados, 35 cerrados, 12 reabiertos». La línea la ve también la supervisión. Si el recálculo tarda en arrancar o se frena, el sistema lo vuelve a lanzar solo y la línea suma «(demorado: se volvió a lanzar)».
- **Si llega otro cambio** mientras corre, gana el último: el anterior se deja («El recálculo del … se reemplazó por uno más nuevo.») y el nuevo recalcula todos los casos con la configuración final. Cerrar el estudio deja el que esté corriendo («… quedó sin terminar: el estudio se cerró.»).
- **Si falla**, la línea dice «El recálculo del … falló: … Se reintenta desde Observabilidad.». Lo hecho hasta ahí queda; **Reintentar** (en **Observabilidad**) sigue desde donde quedó.
- **El primer cambio después de este pedido** recalcula con la configuración de ese momento: además de lo que cambiaste, puede reabrir casos que hoy están cerrados de más (por un tope que se subió antes, o Fuera de Cuota de una cuota que ya no está llena). El aviso lo muestra antes de guardar.
- **Qué queda registrado.** El recálculo queda en la auditoría del estudio (grupo **Recálculos**): quién lo pidió y qué cambió («Recálculo de casos iniciado por cambio de configuración: tope por caso (N casos)»), cada caso que cambió y cuánto tardó («Recálculo de casos terminado: …»). La ficha de cada caso tocado lo dice (ver «Corregir clasificaciones»). Al encuestador que tenía en pantalla un caso que ya no corresponde llamar, el puesto le avisa y le da otro (ver «Clasificar el intento», en Encuestador).

**El cuestionario del estudio.** En **Parámetros → Estudio y muestra**, el campo **Cuestionario** dice cuál usa el estudio y su versión («Bancos 2026» v3), cuántos estudios lo usan («· lo usan 2 estudios») y tiene **Abrir en el editor**. **Cambiar…** (solo la administración) abre una lista con buscador, por nombre del cuestionario o por estudio. Se puede cambiar en cualquier momento, también con el estudio en campo: lo empezado sigue con su cuestionario (una parcial se retoma con el anterior) y las entrevistas nuevas usan el nuevo. Antes de confirmar, el aviso dice de qué a qué pasa, cuántas entrevistas quedan con el anterior, que la base va a mezclar dos estructuras (la exportación trae las variables de los dos) y qué cuotas de entrevista quedan sin su variable, por ejemplo «Cuotas de entrevista que quedan sin su variable: «Usa la app» (P_APP no existe en el cuestionario). No se bloquea: revisalas.». **Confirmar el cambio** lo guarda, con quién, en la auditoría del estudio. Un estudio en campo no puede quedar sin cuestionario ni con uno sin versión publicada.

**Tipos de número que disca.** En **Parámetros**, la tarjeta marca qué tipos de número disca este estudio. Un estudio nuevo arranca con los nacionales (fijo, celular, 0800, 0900 y cortos). Un número de un tipo desmarcado se rechaza al cargar la guía, con el motivo «es de tipo …, que este estudio no disca», y al marcarlo a mano en el puesto; el discador no lo llama. Debajo, **Destinos del exterior** lista los países que el estudio disca; para sumar otro, escribí su nombre o su código (`+54`) en **Agregar un país** y **Agregar**: queda marcado, y se disca cuando guardás. Solo un administrador cambia la tarjeta. Al marcar un tipo internacional, antes de guardar aparece una advertencia: las llamadas internacionales se cobran según el destino, y conviene mirar la tarifa del destino en la página de precios del proveedor de telefonía. Debajo queda **Cambios**: quién habilitó o deshabilitó qué, y cuándo. El 911 no se disca nunca, marques lo que marques.

### Propiedades de guía

Una **propiedad de guía** es un dato de cada caso que viene en la muestra: departamento, segmento, edad, nombre. Se define una sola vez, en **Propiedades de guía** (en el menú, bajo «Casa»), y la usan todos los estudios. Así «segmento» significa lo mismo en todos lados, y un cuestionario o una cuota se pueden reutilizar.

![El catálogo de propiedades de guía](img/propiedades-guia.jpg)

Cada propiedad tiene:

- **Etiqueta**: el nombre que ve la gente («Nivel educativo»).
- **Clave**: el nombre que usan el cuestionario y las cuotas (`nivel_educativo`). Minúsculas sin tildes, números y guión bajo, empezando con una letra. Al escribir la etiqueta, el sistema propone una.
- **Tipo**: **categórica** (un valor de una lista cerrada de categorías: departamento, sexo), **numérica** (edad, antigüedad) o **texto** (nombre).
- **Descripción**, opcional.

Las categóricas tienen sus **categorías**, cada una con etiqueta y clave. Se agregan, se renombran y se ordenan desde «Editar».

Lo que no se puede hacer, y por qué:

- **Cambiar la clave o el tipo de una propiedad con valores cargados.** Es lo que referencian los cuestionarios y las cuotas. La etiqueta y la descripción sí cambian siempre.
- **Borrar una propiedad o una categoría con valores.** Se **desactiva**: deja de ofrecerse en cargas nuevas, selectores y condiciones, y lo ya cargado queda. Una que nunca se usó se puede borrar.

Cada alta, cambio, desactivación o baja queda registrada con quién y cuándo: **Ver historial**, en la columna «Último cambio». El catálogo lo administra el rol administrador; el investigador lo ve en modo lectura. El sistema arranca con el catálogo vacío.

### Muestra y cuotas

La guía se carga como un CSV con encabezado, separado por coma o punto y coma:

```
telefono;telefono2;identificador;estrato;area;nombre;segmento
099123456;24001234;CLI-1001;Montevideo;2;Ana Pérez;Premium
```

**El formato del teléfono** está arriba del formulario, antes de elegir el archivo, con ejemplos de lo que se acepta y lo que no. Después de quitar espacios, puntos, guiones, paréntesis, el prefijo del país (+598 o 00598) y el 0 inicial, el número tiene que ser de alguno de los **tipos que se cargan en la guía** (por defecto fijo y celular, 8 dígitos que empiezan con 2, 4 o 9, y los 0800 y 0900): `099 123 456`, `+598 99 123 456`, `2400 1234` y `0800 1234` sirven; uno de 9 dígitos, o de otro país, no. Un número corto (3 o 4 dígitos) no se carga en la guía (se disca a mano desde el puesto), y un número de la lista de **números que nunca se discan** (911) tampoco. El motivo de cada fila rechazada lo dice. Ese texto sale de la misma tabla de tipos que aplica el sistema al discar (**Administración → Telefonía**).

La carga tiene tres pasos. Elegís el archivo y tocás **Siguiente: mapear columnas**.

**1. El mapeo.** Cada columna del archivo va a exactamente un destino:

| Destino | Qué hace |
| --- | --- |
| Teléfono | `telefono`, `telefono2`… Uno o más números del mismo caso |
| Columna reservada | `identificador`, `estrato`, `area`, `sustituto`, `grupo_sustituto`, que tienen uso propio. En una guía de suplentes uno a uno, `sustituto` es el identificador del titular y `grupo_sustituto` el orden (ver «Suplentes») |
| Propiedad del catálogo | El dato entra como esa propiedad de guía. Solo se ofrecen las activas |
| Solo para la ficha | El encuestador lo ve en la ficha, y nada más: el cuestionario no lo puede citar |
| Ignorar | No entra |

**El teléfono principal.** Las columnas que van a **Teléfono** tienen la columna **Principal**: marcá cuál es el principal de cada caso; las demás columnas de teléfono son secundarias, en su orden. Viene marcada la primera (`telefono` antes que `telefono2`). Si en una línea el principal está vacío o no se carga, hace de principal el primer secundario que se carga. Ver «Teléfonos secundarios», en «Crear y configurar un estudio».

**Todo lo que el cuestionario o una cuota vayan a usar tiene que estar en el catálogo.** Lo demás, si se quiere ver, va «solo para la ficha».

Cuando el encabezado coincide con la clave o la etiqueta de una propiedad, sin importar mayúsculas, tildes ni espacios, el destino aparece **propuesto**. Una columna `Departamento` propone la propiedad `departamento`. Es solo una propuesta: no se aplica hasta que confirmás la carga, y la podés cambiar.

![Mapeo de columnas: destinos propuestos y valores de una categórica](img/carga-mapeo.jpg)

Una columna que va a una **propiedad categórica** se mapea **valor por valor**: cada valor distinto del archivo, con cuántas filas lo tienen, va a una categoría o a **«no mapear»**. Si el valor coincide con una categoría también viene propuesto («montevideo » va a Montevideo). Un valor sin mapear deja al caso **sin valor** en esa propiedad; no se inventa una categoría. Las categorías se crean en el catálogo, nunca desde la carga.

Las **numéricas** aceptan coma o punto decimal (`29,5` o `29.5`), sin separador de miles.

**2. La revisión.** **Siguiente: revisar** muestra, antes de cargar nada, todo lo que va a quedar mal, con la cantidad y las líneas:

- teléfonos no discables, con el motivo, y las líneas que no van a entrar porque no tienen ninguno discable;
- el teléfono principal, «Teléfono principal: «telefono2»; las demás columnas de teléfono son secundarias.», y en cuántas líneas está vacío o no se carga;
- valores categóricos sin mapear, por propiedad;
- valores numéricos ilegibles, por propiedad;
- columnas ignoradas.

![La revisión antes de confirmar](img/carga-revision.jpg)

Si cambiás algo en el mapeo, la revisión se vuelve a pedir.

**3. Confirmar.** Si la revisión encontró problemas, se puede cargar igual (un código de no respuesta sin mapear es una decisión válida), pero hay que tildar «Revisé lo que va a quedar mal y quiero cargar igual». El resumen de la carga repite las mismas cuentas.

En todos los casos:

- El valor **tal como vino en el archivo** se guarda siempre, mapeado o no.
- Las líneas con problemas se informan con su número y el resto se carga igual. También se informa cuántos casos tienen un número en la lista de no llamar.
- Origen **Lista externa**: un agregado que no es parte del diseño. Queda fuera de las tasas del marco y se declara aparte.
- **Semilla del orden aleatorio**: el orden en que se trabajan los casos sale de la semilla y de la fila del archivo. Si la dejás vacía se genera una; queda registrada en la guía. Con la misma semilla y el mismo archivo, el orden es el mismo: sirve para auditar cómo se trabajó la muestra.
- Un caso derivado o reemplazo creado desde el puesto hereda las propiedades de guía de su caso origen.

**Teléfonos repetidos.** Por defecto, un estudio admite el mismo teléfono en dos casos. En **Parámetros**, **Impedir teléfonos repetidos en este estudio** lo prohíbe para todo el estudio, no solo para una guía: una línea cuyo teléfono ya está en otro caso no se carga, y la revisión lo dice antes de confirmar, con el caso con el que choca. El número es el mismo escrito de cualquier forma (`099 123 456` y `+598 99 123 456`). Vale también para el número que un encuestador agrega durante una llamada. Se puede prender con el estudio activo: rige de ahí en adelante y avisa cuántos repetidos ya hay, sin borrar ni juntar ninguno. **Muestra → Teléfonos repetidos → Ver los que ya hay** los lista, con sus casos.

Las guías cargadas antes de que existiera el catálogo quedaron con todas sus columnas «solo para la ficha». Eran de prueba: se vuelven a cargar con el mapeo.

**Desactivar una guía.** **Desactivar**, en la fila de la guía, deja de entregar todos sus casos: los del pool, las agendas y también los reservados para un encuestador. Si la guía tiene casos agendados, antes de desactivar el sistema dice cuántos, por ejemplo «Esta guía tiene 12 casos agendados, 5 de ellos reservados para un encuestador. Mientras esté desactivada no se van a entregar.»; si no tiene, se desactiva sin preguntar. Las reservas se conservan: si la reactivás en el día, siguen siendo de quien las tenía. Si no la vas a reactivar, tildá **Liberar también las reservas de esta guía** y quedan como agendas para cualquiera (cuando la guía vuelva). Activar y desactivar quedan registrados con quién y cuándo, y en la sala esas agendas aparecen como «guía desactivada».

**Cuotas.** Una cuota es un nombre, un objetivo (absoluto, o un % del objetivo del estudio) y **qué casos caen en ella**: una condición armada con el mismo armador del editor (ver «Editor de cuestionario»). Puede mirar propiedades de guía, `estrato`, `area` y respuestas, combinadas: «Segmento es Privado», «EDAD entre 18 y 29», «Departamento es Montevideo y CANALES contiene Web». Las completas, incluidos los casos derivados, cuentan para la cuota.

Dónde se controla sale de la condición, y el formulario lo dice:

- **Antes de discar**, si solo mira propiedades de guía, `estrato` o `area`. Cuando se llena, el sistema deja de entregar los casos que la cumplen, también los agendados y los reservados para un encuestador: nadie llama a quien ya no sirve. Las reservas no se pierden: si la cuota se desocupa, vuelven. Un caso que alguien ya tiene abierto lo termina.
- **Durante la entrevista**, si mira al menos una respuesta. Cuando está llena, el caso que cae en ella con sus respuestas recibe el aviso **Fuera de cuota**. Se mira recién cuando todas las preguntas que usa tienen respuesta, así una condición con «no es» o «no contiene» no corta a nadie por una pregunta que todavía no se hizo. Una cuota mixta (guía y respuestas) se controla acá: no saca a nadie del pool.

**Cuando una cuota de entrevista se desocupa, sus Fuera de Cuota vuelven.** Subir el objetivo o el porcentaje, subir el objetivo de completas del estudio, desactivar la cuota, cambiarle la condición o borrarla, y una corrección de la supervisión que le baja las logradas, recalculan el estudio (ver «El recálculo de los casos», en «Crear y configurar un estudio»). Cada caso cerrado como **Fuera de Cuota** por esa cuota vuelve a pendiente, disponible ya, si ninguna de sus cuotas sigue llena, no superó un tope y no activó a su suplente. La próxima entrevista **empieza de cero**: las respuestas de antes quedan en la historia del caso, pero no cuentan para cuotas, flujos ni respuestas vigentes. Cuando la cuota se vuelve a llenar, los siguientes que caigan vuelven a terminar como Fuera de Cuota. Ejemplo: «Mujeres 18–29» de 50 a 60, con 50 logradas y 12 Fuera de Cuota por esa cuota: los 12 vuelven al pool. Bajar el objetivo no cierra a nadie por adelantado: se sigue controlando durante la entrevista. Vuelven solo los Fuera de Cuota que puso el aviso del puesto (desde este cambio el sistema guarda qué cuotas los sacaron; para los de antes, las cuotas en que caen sus respuestas). El que termina por una regla del cuestionario, el que clasificó a mano el encuestador y el que corrigió la supervisión no vuelven.

**El aviso también aparece en Cuotas.** Crear, editar o borrar una cuota de entrevista muestra antes **Este cambio recalcula los casos del estudio** si algún caso cambia, con **Volver** y **Guardar y recalcular**, como en Parámetros. Crear, cambiar y borrar cualquier cuota, también las que se controlan antes de discar, queda en el historial del estudio, con quién lo hizo («Cuota creada «Mujeres 18–29»», modificada o borrada).

![Nueva cuota: la condición, dónde se controla y la vista previa](img/cuota-vista-previa.jpg)

Mientras armás una cuota que se controla antes de discar, la **vista previa** dice cuántos casos de la muestra cargada caen en ella. Si el objetivo es mayor, avisa «Cuota imposible con la muestra cargada» (se puede guardar igual, por ejemplo si falta cargar otra guía).

La tabla de cuotas muestra cada condición en castellano, dónde se controla y el avance. Las cuotas que existían antes de este cambio se convirtieron solas a su condición: una por área pasó a «Área es alguna de…», una por propiedad a «Propiedad es alguna de…» (con las categorías del catálogo) y una por pregunta a «Pregunta contiene…».

### Suplentes

Un estudio con suplentes reemplaza al titular que cae (rechaza, no es elegible…) por otro caso de una reserva. Se arma en tres pasos, antes de la primera llamada:

1. **Parámetros → Estudio y muestra**: prendé **Usa grupos de sustitutos** y elegí el **Modo de suplentes**:

   | Modo | Quién entra cuando cae un titular |
   | --- | --- |
   | **Uno a uno (la ranura del titular)** | El suplente que la reserva le asignó a ese titular: el 1; si cae el 1, el 2 |
   | **Por cuota (mismas celdas de área y propiedades)** | El primero sin usar de la reserva, en orden aleatorio, que cae en las mismas celdas que el titular en todas las cuotas activas de área y propiedades. Las cuotas por pregunta no cuentan: un suplente sin entrevistar no tiene respuestas. Si el estudio solo tiene cuotas por pregunta, lo avisa: elige como el libre |
   | **Libre (cualquiera de la reserva, en orden aleatorio)** | El primero sin usar de la reserva, en orden aleatorio, sin otro criterio |

   El modo queda fijo con la primera llamada del estudio: después dice «Quedó fijo con la primera llamada (…): el modo no se cambia con el estudio empezado.»
2. **Cuándo se pasa a suplente** (abajo, en **Parámetros**): una fila por disposición que cierra el caso. **Según el diccionario (sí/no)** deja lo que dice el diccionario; **Sí, en este estudio** y **No, en este estudio** lo cambian solo para este estudio. El relevo se evalúa **cuando el caso queda cerrado**: una disposición reintentable, como «Fuera de servicio» o «Desconectado», cuenta cuando con ella se agotan los intentos. **33 Falla de red telefónica** no aparece en la lista: no cuenta como intento y nunca hace pasar a suplente.
3. **Muestra → Cargar guía**: los titulares van en una guía común. Los suplentes, en otra guía cargada con **Es una guía de suplentes (reserva)** marcada: sus casos no se llaman hasta que cae un titular. En **uno a uno**, cada fila de la reserva trae en `sustituto` el identificador de su titular y en `grupo_sustituto` su orden; la carga rechaza, con el motivo, la fila cuyo titular no existe o que no entraría nunca (un orden repetido, o que no es mayor que el del último que entró). En los otros modos no hace falta ranura. La marca va al cargar: una guía con casos no cambia de titular a suplentes ni al revés.

En la lista de guías, la reserva lleva «suplentes · N sin usar». Cada relevo queda registrado con el caso que cayó, el que entró y el modo, también el que no se pudo cubrir porque no quedaba nadie: ese caso queda cerrado igual. Lo cuenta **Tablero → Muestra y cuotas** (ver abajo, en Investigador).

Los suplentes que nunca entraron siguen contando en el marco para las tasas, como contaban los suplentes de antes. Un estudio que ya tenía titulares y suplentes en la misma guía sigue funcionando igual.

### Telefonía: tipos de número y números que nunca se discan

**Administración → Telefonía** (solo administrador) tiene, arriba, el tope de llamadas simultáneas y, abajo, tres partes.

**Llamadas simultáneas.** Es la cantidad de canales que da el tronco contratado (Antel: 30). Ninguna llamada nueva sale, ni del discador ni a mano, mientras haya esa cantidad en curso en todos los estudios juntos. Escribí el número en **Tope** y tocá **Guardar**: «Guardado. Rige desde la próxima llamada, sin reiniciar nada.». Al lado dice «En curso ahora: X / Y» y quién lo cambió por última vez.

- **Bajarlo no corta nada**: las llamadas en curso siguen; solo no sale ninguna más hasta que bajen.
- Al encuestador rechazado le queda el caso, sin intento, con el aviso de que no hay canales libres. El discador, en cambio, pide menos llamadas: antes de pedir descuenta las que hay en curso en todo el sistema.
- No hay reserva para el discado manual: el primero que llega se queda con el canal. **Observabilidad** cuenta los rechazos del discador y los manuales por separado; si los manuales crecen, conviene bajar el **N máximo** de los estudios en predictivo.
- **Avanzado: llamadas huérfanas**: **Minutos** (120 por omisión, mínimo 10) es cuánto tiempo cuenta para el tope una llamada que empezó y nunca terminó, por ejemplo porque `ari` se cayó en medio. Pasado ese tiempo deja de contar, y Observabilidad la muestra aparte. Más corto arriesga descontar llamadas vivas.
- **Historial**: cada cambio, con cuándo, quién y de cuánto a cuánto.

**Aviso de caída del tronco.** La tarjeta tiene los tres valores del aviso que aparece en **Observabilidad** y en la **Sala en vivo** cuando el tronco falla: **Ventana del aviso (minutos)** (10), **Mínimo de llamadas en la ventana** (20) y **Umbral de fallas de red (%)** (20). Con esos valores: si en los últimos 10 minutos hay al menos 20 llamadas originadas, de todos los estudios, y más del 20 % terminó por una causa de red del operador (34, 38, 41 o 42), aparece el aviso; se va solo cuando el porcentaje baja del umbral. Cada uno tiene su **Guardar**: «Guardado. Rige desde la próxima evaluación del aviso (cada 30 s), sin reiniciar nada.». La ventana va de 1 a 120 minutos y el umbral de 1 a 99 %; fuera de eso, «Poné un número entero entre 1 y 99.». El aviso no pausa el discador. Cada cambio queda en el mismo **Historial**.

**Tipos de número.** Cada tipo tiene un nombre, un **patrón** sobre el número ya normalizado (sin espacios, sin +598 y sin el 0 inicial), un ejemplo, dónde se usa y la **plantilla** de discado que recibe Asterisk. Vienen cargados cinco:

| Tipo | Números | Guía | Discador automático | Plantilla |
| --- | --- | --- | --- | --- |
| Fijo | 8 dígitos que empiezan con 2 o 4 (2400 1234) | sí | sí | `PJSIP/+598{numero}@trunk` |
| Celular | 8 dígitos que empiezan con 9 (099 123 456) | sí | sí | `PJSIP/+598{numero}@trunk` |
| Gratuito | 0800 y 0805 más 4 dígitos | sí | no | `PJSIP/{numero}@trunk` |
| Tarifado | 0900 a 0908 más 4 dígitos | sí | no | `PJSIP/{numero}@trunk` |
| Corto | 3 o 4 dígitos (1930) | no | no | `PJSIP/{numero}@trunk` |

Además, **un destino del exterior por código de país**, de todos los países: Argentina (+54), Brasil (+55), Estados Unidos y Canadá (+1), España (+34)… Cada uno es el código y el largo de los números de ese país (Argentina, 54 y 10 u 11 dígitos), se carga en la guía, no lo disca el discador automático y sale con `PJSIP/+{numero}@trunk`. Están plegados en **Destinos del exterior**, con un buscador por nombre o por código.

Los destinos del exterior son **internacionales**: ningún estudio disca uno hasta que un administrador lo agrega en sus **Parámetros** (ver «Tipos de número que disca»). Los cinco nacionales son **para estudios nuevos**: cada estudio que se crea los trae marcados. Un número del exterior tiene que tener nueve dígitos o más contando el código (uno uruguayo tiene ocho o menos), así que unos pocos territorios con números muy cortos (Malvinas, Santa Elena, Islas Cook) no vienen cargados; se pueden agregar con **Nuevo tipo** si el patrón no se solapa con uno uruguayo.

- **Editar** cambia nombre, patrón, ejemplo, plantilla y los dos usos. El patrón se escribe con dígitos, clases (`[24]`, `[0-8]`) y repeticiones (`{7}`, `{3,4}`); el sistema no acepta un patrón que se solape con el de otro tipo ni un ejemplo que no lo cumpla, y lo dice.
- La **plantilla** lleva `{numero}` una vez; el número llega sin el 0 inicial (en Uruguay, 0800 1234 se guarda como 8001234). Si el proveedor pide otro prefijo para algún tipo, se cambia acá, sin tocar código.
- **Probar** disca un número de prueba con la plantilla que está en pantalla (guardada o no) y dice si la troncal atendió o la causa por la que no (por ejemplo «Unallocated number»). La prueba no es una llamada de ningún caso ni cuenta como intento, y no conecta el audio a tu puesto: solo verifica que la troncal acepta la cadena.
- Un tipo nuevo empieza sin usar en la guía ni en el discador automático. Las casillas **Es internacional** y **Lo disca todo estudio nuevo** dicen si es un destino del exterior y si los estudios que se creen después lo traen marcado (un internacional, no). Un tipo nuevo no se marca solo en los estudios que ya existen: se habilita en cada uno. No se puede borrar un tipo que tiene teléfonos cargados.

**Números que nunca se discan.** Viene el 911. **Agregar** pide el número y el motivo (obligatorio); se compara ya normalizado, así que `0 911` y `911` son el mismo. Nadie puede discarlo: ni el puesto, ni el discador, ni la prueba de troncal. Cada intento queda registrado con quién y cuándo.

**Historial.** Cada cambio en tipos o en la lista queda con quién, cuándo y cómo estaba antes y después.

### Motivos de lista negra

**Administración → Motivos de lista negra** es la lista de motivos que el encuestador elige al reportar un número. Se agregan y se dan de baja; no se renombran: un motivo dado de baja deja de ofrecerse, pero los reportes que lo usaron lo siguen diciendo. Vienen tres: «Número equivocado», «Trato agresivo» y «Fuera del marco del estudio».

### Disposiciones: versiones del diccionario

Cada estudio fija su versión del diccionario de disposiciones al crearse y la conserva: cambiar el diccionario **no mueve a ningún estudio que ya existe**. Los estudios nuevos toman la última versión publicada.

**La versión 3** la publicó el sistema con C108: es la 2 más la disposición de teléfono **33 Falla de red telefónica** (la pone solo el sistema, no cuenta como intento, `UD`). La 33 es obligatoria: un borrador sin ella no se publica, y un borrador abierto antes de la versión 3 dice «El borrador está basado en la versión 2, que no tiene la disposición de teléfono 33 «Falla de red telefónica»: descartalo y cloná la vigente.».

**Administración → Disposiciones** muestra las versiones. Para cambiar algo:

1. **Clonar para editar** abre un borrador a partir de la versión vigente. Hay uno solo a la vez.
2. En el borrador se cambian la etiqueta, el comportamiento y el símbolo de cálculo de cada disposición, si la ve el encuestador y si queda en la versión nueva. No se agregan códigos ni se renumeran. Cada cambio se guarda solo.
3. Arriba, la lista de **problemas** dice lo que impide publicar: por ejemplo, «Falta la disposición de teléfono 4 «Contesta»: no se puede sacar porque es la única que habilita la encuesta.» Las que el sistema usa por número no se pueden sacar, y cada una dice por qué.
4. Cambiar un **símbolo de cálculo** cambia el mapeo AAPOR: el aviso lo recuerda. El documento de fórmulas tiene su propia versión y hay que actualizarlo también.
5. **Publicar**, con un motivo, crea la versión nueva con tu nombre y la fecha. Una versión publicada no se edita nunca. **Descartar** tira el borrador.

Supervisión e investigación ven las versiones, sin editarlas.

### Plantilla del documento

**Administración → Plantilla del documento** define cómo salen el **Documento Word** y el PDF de un cuestionario (los del editor): el logo, la tipografía, el color de los títulos y el pie de cada página. La de Equipos es el logo naranja «EQUIPOS CONSULTORES», Montserrat, el naranja de siempre y el pie «Equipos Consultores», sin dirección ni teléfono, para que no quede viejo.

- **Logo**: un PNG o JPEG de hasta 1 MB, mejor con fondo transparente. Reemplaza el actual al guardar. **Sin logo** lo saca.
- **Tipografía**: Montserrat o Arial, las que el sistema ya usa. **Color de los títulos**, y **Pie de página**, en una sola línea de hasta 200 caracteres.
- **Vista previa** muestra cómo queda mientras cambiás; con **como borrador**, el pie suma la marca «BORRADOR».
- **Guardar** la aplica a la próxima exportación de cualquier cuestionario: **no hace falta desplegar**. Arriba dice desde cuándo está vigente y quién la guardó.
- **Quitar la plantilla** (con confirmación) vuelve al documento de siempre, sin logo. El logo y el pie quedan guardados: **Guardar** los vuelve a aplicar.

Con plantilla, el pie dice solo lo que se cargó; el código y la versión siguen en la portada. Un borrador lleva además, en rojo, «BORRADOR — no es la versión que se aplica». Montserrat no va dentro del Word: si la computadora que lo abre no la tiene, Word la reemplaza. Investigación ve la pantalla sin poder cambiarla.

### Encuestadores del estudio: marcar todos y quitar

En **Parámetros → Encuestadores asignados**, arriba de la lista dice cuántos hay asignados («18 de 40 asignados»). **Marcar todos (N)** y **Desmarcar todos (N)** cambian solo a los que el filtro deja ver, y N dice cuántos cambian. Marcar saltea a los desactivados; desmarcar sí los quita. Ninguno guarda: lo hace **Guardar**.

Si al guardar vas a quitar a alguien, primero aparece un aviso con las cuentas de la base: cuántos están trabajando en el estudio ahora y cuántas reservas se liberan (vuelven al pool como agendas generales). Quitar a alguien que está trabajando lo saca del estudio, como pausarlo solo para él:

- el caso que tenía en pantalla sin llamar vuelve a la cola sin contar intento;
- una llamada en curso no se corta, y al clasificarla el puesto dice «Te quitaron de este estudio» y vuelve a la elección de estudio.

Los supervisores y administradores no necesitan estar asignados: su escucha no se toca.

### Liquidación de los encuestadores

La administración carga los valores con los que se liquida (el valor del caso de cada estudio, la condición de cada encuestador y los parámetros del sistema), y cierra y reabre cada mes. La pantalla del mes está en la consola de supervisión (ver «Liquidación» en el capítulo del supervisor).

**Todo con vigencia.** Cada formulario tiene **Rige desde**, que viene con el día de hoy. Un cambio agrega una vigencia nueva y nunca pisa la anterior: cada día se liquida con lo que regía ese día. Una vigencia nueva empieza hoy o después: debajo de la fecha dice «Rige desde hoy. Los días anteriores no cambian.» o «Queda programada: rige desde el 15/01/2027. Hasta entonces sigue la vigente.». La primera de cada estudio, encuestador o del sistema puede empezar antes de hoy («Es la primera: puede empezar antes de hoy, para cubrir el mes que se quiere liquidar, salvo un mes cerrado.»): sirve para la carga inicial. Nunca en un mes cerrado. **Agregar vigencia** pide confirmación y **Agregar** la guarda: «Vigencia agregada.».

- **Corregir.** Una vigencia que todavía no empezó, o la de hoy, se corrige cargando otra con la misma fecha: gana la última y la anterior queda en el historial como «corregida». Una de un día que ya pasó no se puede corregir hacia atrás: se carga otra desde hoy.
- **El historial.** A la derecha de cada formulario, arriba lo vigente y la tabla **Historial**: **Desde**, **Valor**, **Estado** (vigente, programada, anterior o corregida), **Quién** y **Cargado**.

**El valor del caso de un estudio.** En **Parámetros** del estudio, tarjeta **Liquidación** (solo la administración la ve): **Valor del caso completo ($)** y **Estudio calificado**. Sin valor, dice «Sin valor cargado»: sus completas suman $0 y el mes no se puede cerrar. Un estudio que no se paga lleva `0`.

**La condición de un encuestador.** En **Usuarios**, la columna **Liquidación** dice la condición vigente, por ejemplo «fijo · 10 % antig. · 5 % idiomas», o «Sin condición cargada» (se liquida como variable, sin sobreprecios). El botón **Liquidación** de su fila abre **Condición de liquidación**: **Condición** (fijo o variable), **Sobreprecio por antigüedad (%)** y **Sobreprecio por idiomas (%)**, de 0 a 100 con hasta dos decimales. La tienen quienes encuestan, también un supervisor con puesto; quien no encuesta no tiene botón.

**Parámetros del sistema.** Entrada **Parámetros del sistema** (💲) de la barra lateral, tarjeta **Jornal y horas mínimas**: **Jornal mínimo ($)**, **Jornal mínimo calificado ($)**, **Horas mínimas de lunes a viernes (h:mm)** y **Horas mínimas sábado y domingo (h:mm)**. Valen para todos los estudios. Los feriados siguen el día en que caen. Si el calificado es menor que el común, la confirmación avisa («El jornal calificado es menor que el común: un día en un estudio calificado pagaría menos.») y deja guardar igual.

**Cerrar el mes.** En la consola, **Liquidación**, con el mes elegido, **Cerrar el mes**. Pide confirmación: «Vas a cerrar noviembre de 2026 con un total de $1.430,00 para 2 encuestadores. Después no cambia: lo que se corrija entra como ajuste en el mes siguiente, con su motivo.». **Cerrar el mes** lo cierra; **Cancelar** no hace nada. Si el botón está apagado, al lado dice por qué:

- «Diciembre de 2026 todavía no terminó: se puede cerrar desde el 01/01/2027»;
- «Primero se cierra octubre de 2026: el mes anterior está abierto»: se cierran en orden;
- «Hay estudios con completas y sin valor del caso: …» o «Hay fijos sin parámetros del sistema: …»: cargá lo que falta;
- «Octubre de 2026 es anterior al inicio de la liquidación (noviembre de 2026)».

**El primer cierre fija el inicio de la liquidación**: después no se puede cerrar ningún mes anterior. No cierres un mes para probar. Si mientras confirmabas alguien corrigió algo y el total cambió, no cierra y dice los números de ahora.

**Después del cierre.** Un mes cerrado no cambia. Si después se corrige o se promueve una entrevista de ese mes, o cambian sus horas, la diferencia entra como ajuste del primer mes abierto, con su motivo, por ejemplo «Corrección del caso 4512 del 12/11: completa → rechazada, −$230,00». Los ajustes se recalculan mientras ese mes está abierto y quedan fijos cuando se cierra. Un ajuste puede ser negativo, y un total también: se muestra así.

**Reabrir.** Solo el último mes cerrado: **Reabrir el mes** pide confirmación con lo que se reabre («Vas a reabrir noviembre de 2026, cerrado el … por … con un total de $1.430,00 para 2 encuestadores. …») y **Motivo (queda registrado con tu nombre y la hora)**; sin motivo dice «Escribí por qué se reabre.». Al reabrirlo vuelve a calcularse en vivo y los ajustes que había generado en el mes siguiente desaparecen: el mes reabierto absorbe esos cambios. El cierre anterior no se borra: queda en el **Historial del mes**, con su descarga. Si el mes siguiente está cerrado, el botón está apagado y dice «Para reabrir octubre de 2026, primero se reabre noviembre de 2026».

**Queda registrado.** Cada vigencia, cierre, reapertura y descarga queda en el log, con quién y cuándo (sin montos, salvo el total de un cierre). Las cargas de valor de un estudio se ven en su **Auditoría de estudio**, grupo **Liquidación**: «Liquidación: valor del caso, nueva vigencia desde el 01/12/2026».

### Tipos de pausa

**Administración → ☕ Tipos de pausa** (solo administrador): lo que el encuestador elige al pausar. La tabla dice, por tipo, **Nombre**, **Cuenta** (si cuenta como horas trabajadas), **Máximo** («30 min» o «—»), **Orden** (el de la lista del puesto), **Estado** («se ofrece», «desactivado» o «del sistema») y **Último cambio**.

| Tipo de arranque | Cuenta como horas trabajadas | Editable |
| --- | --- | --- |
| Almuerzo | No | Sí |
| Capacitación | Sí | Sí |
| Inactividad | Sí | No: es la pausa automática por inactividad |
| No atendió | Sí | No: es la pausa automática del discador |

- **Nuevo tipo** pide **Nombre** (único, hasta 40 caracteres; «Inactividad» y «No atendió» están reservados), **Cuenta como horas trabajadas**, **Minutos máximos** (opcional, de 1 a 1440: pasarlo solo marca la tarjeta en la sala, no corta la pausa), **Orden** (vacío, al final) y **Activo (se ofrece en el puesto)**.
- **Editar** cambia cualquiera de esos datos. Cambiar si un tipo cuenta rige para las pausas nuevas: las ya hechas siguen contando como cuando se hicieron.
- **Desactivar** deja de ofrecerlo en el puesto. Un tipo no se borra: las pausas hechas con él lo siguen mostrando y siguen contando como antes. **Reactivar** lo vuelve a ofrecer.
- **Historial** dice cada cambio, con quién y cuándo. Cada cambio también queda en el log.

Si no queda ningún tipo activo, el encuestador no puede pausar: el puesto le dice que avise a la coordinación.

### Observabilidad

**Administración → Observabilidad** (solo administrador) dice si el sistema está sano. Se refresca sola cada 30 segundos mientras está a la vista. Arriba, un semáforo general con lo que lo pinta; abajo, cinco bloques, cada uno con su semáforo y la regla que lo pinta escrita al pie:

1. **Servicios.** `ari`, `pacer`, `sala` (por instancia) y `descargas`, con hace cuánto latieron y su revisión. De `ari`, si Asterisk está conectado, el estado del tronco y cuántas llamadas hay en curso. Verde con un latido de menos de 60 segundos, amarillo hasta 3 minutos, rojo más que eso. Una instancia vieja que Cloud Run ya reemplazó aparece en gris. `descargas` corre a pedido: no late si nadie pidió nada.
2. **Base.** Tamaño, las 10 tablas más grandes, conexiones por servicio contra el máximo, las consultas de más de 30 segundos y el crecimiento de los últimos 30 días.
3. **Telefonía, todo el sistema.** De la última hora y de hoy: originadas, atendidas, contestador, fallas del tronco (congestión o no disponible, con su causa), administrativas, llamadas en curso, abandono del predictivo y las 5 causas de fin más frecuentes, cada una con su texto («41 Falla temporaria»). Se pinta en rojo mientras hay un aviso de caída del tronco. Y el tope de **Telefonía**:
   - **Llamadas en curso / tope**, por ejemplo «12 / 30», con el tope vigente.
   - **Ignoradas por antigüedad (más de 120 min)**: llamadas que empezaron hace más que el umbral de huérfanas y nunca terminaron, y que el tope ya no cuenta. Se pinta en amarillo si no es 0: algo se rompió (por ejemplo, `ari` se cayó con llamadas en vuelo), y avisale a desarrollo.
   - **Rechazadas por el tope (última hora)**: automático · manual. Si el manual crece, el discador se está comiendo los canales.
4. **Calidad del audio, por tramo.** Del puesto (lo que mide el navegador) y del tronco (lo que mide `ari` con RTCP): muestras degradadas, jitter, pérdida y RTT. Del puesto, los 5 peores del día y cuántos van por TURN. Un dato que no llegó dice «sin dato», nunca 0.
5. **Recálculos de casos.** Los recálculos de las últimas 24 horas y los que siguen corriendo o fallaron (ver «El recálculo de los casos», en «Crear y configurar un estudio»): **Estudio**, **Pedido** (cuándo), **Por** (quién hizo el cambio), **Estado** (pendiente, corriendo, terminado, reemplazado o falló, con la marca «trabado» si no arranca o no avanza), **Casos** (hechos de total), **Duración** y **Error**. Amarillo si uno falló o está trabado; al mirarlo, el sistema vuelve a lanzar el trabajo de uno trabado. Sin recálculos, gris y «Ningún recálculo en las últimas 24 h.». El que falló trae **Reintentar**: sigue desde donde quedó, sin rehacer lo hecho, y sale «Recálculo reintentado: retoma desde donde quedó.».

**Aviso de caída del tronco.** Mientras está abierto, arriba de todo dice en rojo «Más del 20 % de las llamadas de los últimos 10 minutos fallan por la red del operador. Revisá el tronco antes de seguir», con «Desde las HH:MM» y cuántas fallaron. La tarjeta **Aviso de caída del tronco** dice **Abierto** o **Sin aviso**, la medición de ahora («Ahora: 3 de 25 llamadas (12 %) terminaron por la red del operador en los últimos 10 minutos.»), cuántas hacen falta para que aparezca o se vaya, y **Últimos avisos**: cuándo empezó y terminó cada uno y el porcentaje al empezar y al terminar («sigue abierto» si no terminó). Lo evalúa `ari` cada 30 segundos; no pausa el discador. Los tres valores se cambian en **Telefonía**.

**Infraestructura en Google Cloud** abre el panel de Cloud Monitoring (CPU, memoria, disco e instancias). Las alertas llegan por correo aunque nadie mire la pantalla: sistema degradado, `ari` desconectado de Asterisk, base casi llena y VM `pbx` o `turn` caída.

### Tablero: Operativo y Resumen

El administrador ve las cuatro vistas del **Tablero**. Las de supervisión y de investigación están descritas en sus capítulos; estas dos son propias.

![Tablero, vista Operativo](img/tablero.jpg)

**Operativo** responde «¿el estudio rinde?», con estudio y período elegibles como en la vista Sala:

- **Completas** acumuladas contra el objetivo, las del período y la **fecha estimada de cierre**. La estimación toma el ritmo de los últimos 5 días de campo (días con llamadas; hoy no cuenta porque está a medias) y supone que se mantiene, con la misma frecuencia de días de campo. Es una referencia, no un compromiso.
- **Abandono real y reportado, siempre juntos.** El real suma los falsos positivos del detector de contestador; el reportado no. Al lado, el objetivo del estudio.
- **Fallas de red**: llamadas que terminaron por una causa de red del operador (34, 38, 41 y 42). No cuentan como intento. La tarjeta **Fallas de red por día** las muestra día por día, con las llamadas de cada día.
- **Descartadas**, en su propia tarjeta: son llamadas que el discador soltó antes de que atendieran porque no había encuestador. No son intentos ni abandonos y no se suman a nada.
- **Contactabilidad** (contactos humanos sobre intentos), total y por franja. Lo que se llama fuera de toda franja aparece como «Fuera de franja».
- **N vigente del discador**, en escalones: N no cambia gradualmente, salta en cada ajuste. Cada salto tiene una marca; pasando el mouse se ve cuándo fue, de cuánto a cuánto, si lo hizo el pacer o un supervisor y el motivo. Debajo está la misma lista en una tabla.
- **Abandono por día y franja**, en una grilla: verde por debajo del objetivo, rojo por encima, gris cuando la base es chica para un porcentaje.
- **Detector de contestador** (detectadas y falsos positivos) y **reparto de frescos** efectivo contra el configurado.
- **Tiempo inactivo**: cuánto estuvieron quietos los encuestadores con un caso asignado en el período, en cuántos tramos y sobre cuánto tiempo asignado. Es tiempo, no una tasa.

Abandono, N, AMD y la grilla solo aparecen en estudios power o predictivo.

**Resumen** tiene una fila por operativo abierto (activo o pausado): días de campo, completas contra objetivo, tasa de respuesta parcial, abandono real, fecha estimada, cuántos intentos se corrigieron y el tiempo **Inactivo**. No tiene nombres de encuestadores y los estudios marcados como prueba o capacitación no aparecen. Las filas **no se comparan entre sí**: cada estudio tiene su marco, y una tasa de un estudio de base de clientes no es comparable con una de población general.

Todos los números del tablero son los mismos que dan los reportes y la consola para el mismo período: salen de los hechos registrados, con las mismas funciones.

Cada vista se baja con **Exportar a Excel** (ver «Tablero: vista Sala», en el capítulo del supervisor). El de Operativo trae las hojas Resumen, Por día, Por franja, N vigente (cada ajuste con su motivo) y Abandono por día y franja; el de Resumen, una fila por operativo. Para entregar tasas a un cliente, la cifra oficial sigue siendo la ficha técnica de **Reportes**.

## Investigador

### Editor de cuestionario

El editor produce el mismo documento que ejecuta el puesto. La vista previa usa el mismo motor que el encuestador: lo que ves es lo que va a ver.

**Un cuestionario, varios estudios.** El cuestionario tiene nombre propio y sus versiones, y cada estudio usa uno. Varios estudios pueden usar el mismo: se mantiene una sola vez. Los cuestionarios que ya existían quedaron con el código de su estudio como nombre; **✎ Renombrar**, arriba, le pone el que corresponde.

**Abrir un cuestionario.** Arriba, el buscador: escribí parte del nombre del cuestionario, o del código, el nombre o el cliente de un estudio, y elegilo. La lista trae **Estudios** (se abre el cuestionario que usa) y **Cuestionarios** (📋 con sus estudios). Sin escribir nada, muestra primero **tus recientes**. Para empezar uno de cero, escribí su nombre y tocá **＋ Nuevo cuestionario «…»**. Si tenés cambios sin guardar, pregunta antes de cambiar.

**Usado en.** Arriba dice «Cuestionario «Bancos 2026»» y «Usado en: BCO-2026, SOC-2026», con «· en campo» en los activos, o «Sin estudios: no lo usa ningún estudio todavía». La administración ve además **×** para quitarle un estudio y **+ Agregar estudio**; los dos piden confirmar un aviso, como **Cambiar…** en los parámetros del estudio (ver «El cuestionario del estudio», en Administrador). A un estudio en campo no se le puede quitar el cuestionario sin elegir otro.

**Quién más lo tiene abierto.** Si otra persona tiene abierto el mismo cuestionario, arriba dice «También lo tiene abierto …, desde …», y se va cuando cierra. No bloquea nada: los dos pueden editar, y si los dos guardan, al segundo le aparece el aviso de «Dos personas en el mismo borrador».

![Editor: estructura, propiedades de la pregunta y vista previa](img/editor.jpg)

**Estructura.** El árbol de bloques, pantallas y preguntas está en la barra lateral, a la izquierda, con sus marcas (🔀 aleatorizado, 🔄 rota, 🔁 se repite, 🎲 al azar, ⓘ con condición, 💬 comentarios) y **+ Bloque**. En una pantalla angosta la barra se pliega: **☰ Estructura** la abre y **«** la cierra.

**Buscar en la estructura.** Arriba del árbol hay una caja de búsqueda por variable o por texto de la pregunta. No esconde el contexto: quedan las pantallas que tienen alguna coincidencia, enteras y dentro de su bloque, con lo que coincide resaltado y debajo el texto de la pregunta; las demás preguntas de esas pantallas se ven atenuadas. La cuenta dice cuántas preguntas coinciden del total. Elegir una pregunta no borra la búsqueda.

![La estructura filtrada por «edad»](img/editor-filtro.jpg)

- **Bloques**: agrupan pantallas. **Orden de sus pantallas** dice en qué orden se muestran: **Como está escrito**, **Aleatorizar** o **Rotar** (ver «Aleatorizar o rotar», abajo).
- **Pantallas**: un speech y una o más preguntas. Una pantalla que se queda sin preguntas visibles (todas ocultas por sus condiciones) y no tiene texto propio **no se muestra**, ni corren sus reglas de flujo: se pasa a la siguiente. Si tiene texto, se muestra igual. Pueden tener reglas de **flujo** (ir a otra pantalla o terminar con una disposición) y **validaciones** que cruzan respuestas.
- **Preguntas**: simple, múltiple, grilla, texto, número, código, fecha, hora y fórmula. Las opciones pueden ser «otro» (pide especificar), «exclusiva» (como Ns/Nc en una múltiple) o «fija» (no se aleatoriza).
- **Enunciados**: **+ Enunciado**, al lado de **+ Pregunta**, agrega un texto que el encuestador lee y que no pregunta nada (el panel dice **Enunciado E1**). Lleva texto, ayuda y, si hace falta, una condición para mostrarse. No ocupa variable (no sale en la exportación ni en el diccionario), ninguna condición, cuota, precarga ni llave `{…}` lo puede nombrar, no frena **Siguiente** y sale en el documento sin número. Sus palabras cuentan en la duración estimada de **Simular**. Al aleatorizar las preguntas de la pantalla, queda en su lugar.

**Condiciones.** «Mostrar solo si», las reglas de **flujo** de una pantalla y sus **validaciones** se arman con el mismo **armador**, sin escribir nada. Es el mismo que usan las cuotas.

![El armador: «EDAD entre 18 y 29» y un grupo O negado](img/armador.jpg)

- **+ Condición** agrega una fila. El botón de la izquierda abre, con buscador, todo lo que se puede preguntar: las **preguntas** del cuestionario, cada **fila de una grilla** (`G.a`), el texto de un «otro» (`P1.otro`), las **propiedades de guía** activas del catálogo y las columnas `estrato` y `area` del caso. Después se elige el operador y el valor; si es una categoría o una opción, se elige de la lista.
- Los operadores dependen de lo que elegiste:

| Qué es | Operadores |
| --- | --- |
| Pregunta simple, fila de grilla o propiedad categórica | es, no es, es alguna de, no es ninguna de, está vacía |
| Número, código, fórmula o propiedad numérica | =, ≠, <, ≤, >, ≥, **entre** (incluye los dos extremos: entre 18 y 29 incluye al de 18 y al de 29), está vacía |
| Texto, «otro», fecha, hora o propiedad de texto | es, no es, es alguna de, no es ninguna de, está vacía |
| Pregunta múltiple | contiene (una o varias opciones: alcanza con que tenga alguna), no contiene (ninguna), cantidad elegida (=, <, ≥…), está vacía |

- **+ Grupo** agrega un grupo dentro del grupo. Cada grupo dice si se tienen que cumplir **todas (Y)** o **alguna (O)**, y se puede **negar (NO)**. Así se arma, por ejemplo, «EDAD entre 18 y 29 **y no** (Segmento es Premium **o** CANALES contiene Web)».
- Debajo, la condición se lee **en castellano**, como en el ejemplo. Es la forma de revisar que dice lo que querés.
- **Ver JSON** muestra el árbol que se guarda, para quien lo necesite. **Editar como texto** permite pegarlo o escribirlo; una condición escrita a mano que el armador no sabe dibujar (por ejemplo, con una cuenta adentro) se muestra como JSON de solo lectura y se puede seguir editando como texto.
- Una condición incompleta (sin pregunta, sin valor) no se aplica: el editor dice qué le falta.

Una propiedad de guía categórica se compara por la **clave** de la categoría (`privado`), que no cambia aunque se corrija la etiqueta. El armador muestra la etiqueta.

**Flujo y validaciones.** En las propiedades de la pantalla, **+ Regla** agrega una regla de flujo: una condición y qué hacer si se cumple, **ir a la pantalla** elegida o **terminar con la disposición** elegida en la lista, con su código y su nombre («20 · Filtrada»). La lista sale de la versión del diccionario del estudio y trae solo las que pueden terminar un cuestionario: no los estados internos ni Agendada (que pide día y hora); las de revisión van al final. Se precarga la primera. Si un cuestionario viejo tiene un código que no está en la lista, se ve marcado **fuera de lista** y queda como está hasta que elijas otro. Las reglas se miran en orden, de arriba abajo (↑ sube una), y se aplica la primera que se cumple. **+ Validación** agrega una condición que tiene que cumplirse para seguir, con el mensaje que ve el encuestador si no se cumple.

Por debajo, las condiciones son un lenguaje chico, en JSON, que evalúan igual el navegador, el servidor y, para las cuotas, la base. No se puede escribir JavaScript.

**Textos con datos.** El speech, el texto de la pregunta, la ayuda, las opciones y las filas de una grilla admiten tres referencias:

| Referencia | Pone |
| --- | --- |
| `{guia.ciudad}` | El valor de esa propiedad de guía para el caso. En una categórica, la **etiqueta** de la categoría («Montevideo», no `mvd`). Sin valor, vacío |
| `{P1}` | El código respondido en P1. En una grilla, `{G.a}` es la respuesta de la fila `a`; con una opción «otro», `{P1.otro}` es lo que se especificó |
| `{P1.texto}` | La etiqueta de la opción elegida en P1 (solo preguntas simples y múltiples) |

**No las escribas a mano: pegalas.** Al lado de cada uno de esos campos están **+ Propiedad de guía**, que abre el catálogo con buscador, y **+ Respuesta**, que lista las variables del cuestionario con «Código» o «Etiqueta». La referencia se pega donde está el cursor; en las opciones, en la última que tocaste. `{ficha.x}` ya no existe: lo que el cuestionario cita tiene que estar en el catálogo.

![Insertar respuesta: la variable con su código o su etiqueta](img/editor-referencias.jpg)

En la vista previa, cada `{guia.x}` aparece como la etiqueta de la propiedad entre corchetes, por ejemplo «[Nombre]», porque todavía no hay un caso.

**Guardar y publicar.** Lo que cambiás en el formulario entra al borrador en el momento, sin apretar nada: la estructura y la vista previa lo muestran enseguida. Si algo todavía no vale (un código repetido, una condición a medio armar), lo dice al pie del formulario y no entra hasta que lo corrijas. El identificador entra al salir del campo, porque cambiarlo renombra todas las referencias.

Mientras tanto, los cambios quedan en tu navegador y arriba dice **Cambios sin guardar desde …**. Si cerrás la pestaña sin querer, al volver a abrir el estudio se recuperan. Si mientras tanto alguien guardó el borrador, el editor te pregunta si recuperar lo tuyo o quedarte con lo guardado.

**Guardar** manda todos los cambios juntos al servidor: valida contra el esquema y guarda sin afectar al campo. Está prendido solo si lo que hay en pantalla es distinto de lo guardado: recién abierto está apagado y, al pasar el mouse, dice «No hay cambios para guardar»; un cambio lo prende, y deshacerlo lo vuelve a apagar. Mientras guarda dice «Guardando…». Si el guardado falla, queda prendido y el error a la vista. En un estudio sin cuestionario dice «Todavía no hay nada guardado: Guardar crea el primer borrador». Además revisa cada llave `{…}` de los textos: que esté bien escrita (sin espacios ni tildes), que la propiedad exista y esté activa en el catálogo, y que la variable esté definida. Si algo falla, **guarda igual** y lista dónde: bloque, pantalla, pregunta y campo.

![Guardar con referencias rotas: el borrador se guarda y la lista dice dónde está cada una](img/editor-referencias-rotas.jpg)

**Publicar** no publica si queda una sola referencia rota. Antes de publicar, el aviso dice en qué estudios rige, «Publicar la versión 4 de «Bancos 2026» rige desde ya en los 2 estudios que lo usan», con los que están en campo marcados, y, por estudio, las cuotas de entrevista que quedarían sin su variable (una pregunta borrada o renombrada): «SOC-2026: cuotas de entrevista sin su variable: …». **Publicar** lo confirma: desde ese momento, las entrevistas nuevas de todos esos estudios usan la versión nueva y las empezadas siguen con la suya. Una versión publicada ya no se modifica: las entrevistas quedan atadas a ella, y los cambios posteriores abren una versión nueva. También se puede importar y exportar el JSON; uno importado se valida igual al guardarlo.

**Editar sin perder nada.** El formulario cambia solo los campos que muestra. Lo demás queda como estaba: condiciones de una opción, saltos, atributos que el formulario no tiene. Las filas de una grilla se editan como las opciones: código, texto, «otro», fija.

Cada opción y cada fila tiene, además, sus propias acciones:
- **Condición**: muestra la opción solo si se cumple. Se arma con el armador.
- **Saltar a**, en una pregunta simple: elegir esa opción lleva a otra pantalla.

**Pegar opciones** acepta líneas `código;texto` (o `código;texto;padre`, para una cascada) copiadas de Excel. **Importar CSV** hace lo mismo desde un archivo.

**Mover, duplicar, deshacer y renombrar.**
- **↑** y **↓** cambian el orden dentro del contenedor, y **Mover a…** lleva una pregunta, una pantalla o un bloque a otro lugar.
- **Duplicar** copia con ids nuevos y ajusta las condiciones internas de la copia.
- **↶ Deshacer** (Ctrl+Z) y **↷ Rehacer** (Ctrl+Shift+Z) guardan cien pasos.
- Cambiar el código de una pregunta o de una pantalla reescribe todas sus referencias: condiciones, flujos, validaciones, saltos, fórmulas y textos. Si ese código ya está en una versión publicada, el editor avisa que en la exportación la columna va a cambiar de nombre.
- **Borrar** algo que otra parte cita muestra quién lo cita y pide confirmación.
- Guardar avisa, sin frenar, si una condición usa una respuesta que todavía no se preguntó.

**Ocultar una pregunta en lugar de borrarla.** En toda pregunta, **Oculta: no se le muestra al encuestador (C98)** la saca del cuestionario sin borrarla: no se muestra, no corre su condición ni sus saltos, no se calcula y no frena. En la estructura queda atenuada con la marca **oculta**, y el documento la lista como oculta. Lo que ya se respondió queda: la variable sigue en la exportación y en el diccionario, y los casos posteriores la tienen vacía. Sirve para sacar una pregunta con el campo empezado, en una versión nueva.

No se puede ocultar una pregunta que algo usa: una condición, **Opciones de otra pregunta**, **Filas de otra pregunta**, **En cascada de**, una precarga, una fórmula, una llave `{P5}` en un texto, un grupo que se repite por ella o una cuota activa por pregunta. El formulario dice «Todavía no entra al borrador: P5 está oculta y la usan: …», con quién y dónde, y el cambio no entra hasta que saques esas referencias o la vuelvas a mostrar. Tampoco se puede usar una pregunta oculta en algo nuevo. Si igual llega al servidor (por ejemplo, un JSON importado), guardar y publicar lo rechazan: «No se publicó: hay preguntas ocultas en uso.»

**Pantallas que pasan solas.** En una pantalla, **Avance automático: responder pasa a la siguiente (C95)** hace que el puesto avance apenas se elige la respuesta, sin **Siguiente**. Se puede marcar solo si la pantalla tiene **una sola pregunta y es simple** (los enunciados, las fórmulas y las ocultas no cuentan) y si ninguna de sus reglas de flujo termina la entrevista: después del fin no hay **Atrás**. Si no, la casilla está apagada y dice por qué. Si una pantalla deja de calificar (le agregás otra pregunta, por ejemplo), la casilla se apaga sola y avisa: «Pantalla S1: se apagó el avance automático: tiene que tener una sola pregunta (los enunciados no cuentan).» En la última pantalla, o si las que siguen no se muestran, no avanza: el encuestador confirma.

**Hasta que recarguen los puestos.** Un cuestionario con enunciados, ocultas o avance automático necesita que todos los puestos tengan la versión que los entiende. Después de cada actualización del sistema, publicalo recién cuando la supervisión confirme que la sala recargó.

**Lo que se puede armar.** Además de lo de arriba:

| Qué | Dónde | Cómo se ve en el puesto |
| --- | --- | --- |
| Validación que avisa | Validaciones de la pantalla: **Aviso: se confirma y sigue** en lugar de **Bloquea** | **Corregir** o **Confirmar y seguir**, y queda registrado |
| Opciones o filas de otra pregunta | Opciones: **De otra pregunta**, con qué tomar (las elegidas, las no elegidas o todas). Puede haber varios orígenes | La lista con lo que se respondió antes |
| Repetir un bloque | El bloque: por cada respuesta de una pregunta anterior, o un número de veces | Una vuelta por cada una, con «(2 de 3)». Las variables se llaman `P6[3]`; en el .sav, `P6_3` |
| Azar | Bloques que se aleatorizan o rotan entre sí, el orden de las pantallas de un bloque, de las preguntas de una pantalla y de las opciones o filas de una pregunta (**Aleatorizar** o **Rotar**), k de n pantallas u opciones, y **Ramas A/B** con su peso | El orden no cambia si se retoma. La rama y el orden mostrado se exportan |
| Grilla múltiple, ranking, suma constante, tabla | El tipo de la pregunta | Ver «Durante la entrevista». Ninguno de los cuatro puede usarse en una cuota |
| Precargar | La pregunta: una propiedad de guía o una respuesta anterior, del mismo tipo | Viene marcada y se puede cambiar; la exportación dice si se corrigió |
| Total por columna | En una tabla, la columna numérica: **Tienen que sumar**. La lista de columnas lo muestra («· suman 100») | El total parcial a la vista, y no deja seguir hasta que dé. Las filas ocultas no cuentan |
| Buscador y cascada | La pregunta simple: **buscar** (se prende solo con más de 30 opciones) y **cascada de** otra pregunta, con el **padre** de cada opción | Ver «Listas largas» |
| Formato | Los botones de negrita, cursiva y subrayado de cada texto, con la vista previa al lado | El énfasis |
| Respuestas fuera del recorrido | Por defecto se descartan al cerrar la entrevista, con cualquier final. El cuestionario puede pedir conservarlas | Nunca cuentan para el flujo ni las cuotas. Conservadas, se exportan marcadas en la columna `fuera_de_recorrido`, también en los casos no completos |

**Aleatorizar o rotar.** Bloques, pantallas, opciones y filas tienen un desplegable de orden con tres valores:

- **Como está escrito**: el orden del editor.
- **Aleatorizar**: cada caso ve un orden al azar.
- **Rotar**: los órdenes se reparten en forma cíclica entre los casos. Con cuatro opciones, cada una sale primera en uno de cada cuatro casos, así que con pocos casos el reparto queda parejo. Las opciones fijas no se mueven.

Se elige por elemento: se pueden rotar las opciones de una pregunta y dejar al azar las pantallas. En el cuestionario, **Rotar bloques entre sí (C84)** va al lado de **Aleatorizar bloques entre sí (C42)**: un grupo por línea, y un bloque va en un solo grupo de los dos. En los dos modos, un caso ve siempre el mismo orden, aunque se reabra. El reparto de **Rotar** es por entrevista que empieza: una que se acepta y después se interrumpe también ocupa su turno. No es exacto si la lista cambia según el caso (opciones de otra pregunta, en cascada, k al azar): el editor lo avisa al guardar. En el link de prueba y en la vista previa, el orden sale de la entrevista, no del reparto.

**Reusar.**
- **Traer de otro estudio** elige un estudio (con buscador), una versión publicada y qué copiar. Marcar en el árbol **agrega** bloques, pantallas o preguntas al borrador. **Traer entero** **reemplaza** el borrador por ese cuestionario, después de confirmar; Ctrl+Z lo deshace mientras no cierres el editor.
- **Listas de opciones.** En una pregunta cerrada, **Guardar la lista en la librería** guarda sus opciones con los códigos, los textos y las marcas (otro, exclusiva, fija); las condiciones, los saltos y los padres no viajan, y el editor avisa si había. **Insertar lista de la librería** las agrega al final o reemplaza las que hay, y dice cuál de las dos va a hacer antes. Es una copia: si después cambia la lista en la librería, la pregunta no cambia.
- **Librería** inserta piezas guardadas. Trae de fábrica escalas NPS, acuerdo, satisfacción, diferencial semántico y contacto. Se busca sin importar tildes y se filtra por tipo y etiqueta.
- **Guardar en librería**, en cada elemento, agrega lo propio, con etiquetas.

Si al insertar un código ya existe, la copia queda con `_2`, y sus condiciones se ajustan. El editor avisa de las propiedades de guía que la copia usa y no están activas.

**Revisar antes de publicar.**
- **Simular** corre entre 10 y 5000 entrevistas al azar con el mismo motor del puesto. Una pregunta marcada **El simulador no la responde** queda vacía en todas. Antes de simular se pueden fijar respuestas, por ejemplo P1 = 1 para probar una rama. El informe dice cuántas veces se vio cada pantalla y pregunta, cómo terminaron y qué validación trabó entrevistas. **Duración estimada** da la mediana y el percentil 90 de lo que dura una entrevista, de todas y de las completas, en minutos y segundos: las palabras que lee el encuestador (el texto de la pantalla, las preguntas y las opciones que se leen; no la ayuda ni la presentación) a **Palabras por minuto**, más **Segundos por respuesta** por cada respuesta (150 y 5 de fábrica). Cambiá esos dos valores y las cifras se recalculan sin volver a simular. Si el estudio tiene completas de la versión publicada, al lado va la duración **Real**, para calibrarlos. **Avisos de fatiga** dice dónde hay una grilla de más de 10 filas, más de 3 preguntas abiertas seguidas o recorridos de más de 20 minutos. **Exportar la misma corrida** baja esas entrevistas con las columnas de la exportación real, con `SIMULADO` en el nombre, para armar la sintaxis antes de salir a campo.
- **Comparar con…** muestra qué se agregó, quitó, movió o cambió entre esta versión y otra, campo por campo, con el antes y el después. Las condiciones se comparan leídas en castellano.
- **Comentarios.** Sobre cualquier pregunta, pantalla o bloque del borrador, con **Comentar**. El botón cuenta los abiertos, y el árbol los marca con 💬. Se resuelven, no se borran, y no se editan. En una versión publicada se leen, pero no se agregan. Cada uno dice sobre qué versión y revisión se hizo («v3 rev. 5»); uno hecho antes de los últimos cambios guardados se ve con borde punteado y «sobre una revisión anterior». Los que dejan quienes prueban por un link llegan acá, con el nombre del link como autor.
- **Documento Word** y **Descargar PDF** arman el cuestionario para el cliente: las preguntas en orden, con sus opciones y las condiciones leídas en castellano. El PDF se abre para imprimir. Un borrador sale con **BORRADOR** en la portada y en el pie. Salen con la plantilla de Equipos (logo, tipografía y pie) si administración la cargó (ver «Plantilla del documento»).
- **Con cambios…** baja el mismo documento con un anexo al final, en página nueva, con lo que cambió desde la versión que elijas: lo mismo que muestra **Comparar con…**, con el antes y el después. Sirve para mandarle al cliente la versión nueva sin que tenga que leerla entera. Sale de la versión guardada: si hay cambios sin guardar, primero pregunta si guardarlos.

**Armar desde Word.** Para empezar un cuestionario que llegó en un .docx. La API de Claude lee el documento y arma un borrador, que entra como cualquier otro: se valida, no se publica solo y se revisa como siempre. Tiene que ser un .docx de hasta 10 MB. Mientras tanto, no cierres la pestaña: puede tardar varios minutos. Al terminar, el editor lista lo que no pudo interpretar («si no contestó P3, saltar»: no hay P3), para resolverlo a mano. Si el estudio ya tenía un borrador, pregunta antes de reemplazarlo. Cada importación queda registrada con su tamaño y su costo en tokens. Si el botón dice que no está configurado, el despliegue todavía no lo prendió.

**Dos personas en el mismo borrador.** Si guardás después de que otro guardó, no se pisa nada. Aparece «Alguien guardó este borrador mientras lo editabas», con quién y cuándo, y tres caminos:
- **Ver la diferencia**;
- **Descargar mi JSON**, para no perder lo tuyo;
- **Recargar y perder lo mío**.

### Probar el cuestionario antes del campo

**Simular con la guía.** En **Simular**, el cuadro **Guía simulada** tiene una fila por cada propiedad de guía que el cuestionario usa (solo esas), con sus valores y «sin valor». Cada propiedad se reparte por separado; si una no suma N, **Simular** se apaga y dice cuál. Al cambiar N, las cantidades se reescalan. **Copiar de la guía del estudio** trae las proporciones de la guía real (categorías, tramos para las numéricas, los textos más frecuentes), nunca un caso. El informe muestra la guía usada, y la exportación lleva una columna `guia.clave` por propiedad. El último cuadro con que simulaste **se guarda con el borrador** al tocar **Guardar**, con su N: vuelve aunque abras el cuestionario otro día o en otra computadora, y una línea del diálogo dice si está guardado, si cambió (se guarda con **Guardar**) o si no hay. Simular con otro cuadro lo reemplaza. **Empezar de cero** vuelve al cuadro inicial en pantalla, sin tocar lo guardado hasta que simules, y **Borrar el cuadro guardado** lo saca del borrador. Si una categoría dejó de estar activa, sale del cuadro con un aviso. Una versión nueva arranca con el cuadro de la anterior.

**La vista previa con una guía.** En la vista previa, **Guía del caso** elige un valor para cada propiedad, y el recorrido, las condiciones y los textos se calculan con esos valores.

**Volver atrás en la vista previa y en el link.** Las dos siguen solo el recorrido actual, como el puesto: si volvés y cambiás una respuesta que saltea pantallas, lo contestado en ellas deja de contar, aparece la misma línea gris del puesto («Este cambio deja N respuestas fuera del recorrido…») y, si elegís otra vez la opción anterior, vuelve con lo que tenía. Sirve para probar los saltos antes del campo. El simulador (**Simular**) no cambia: aplica las respuestas fijadas desde el principio.

**Links de prueba.** El botón dice cuántos links activos tiene el cuestionario. **Links de prueba** los lista con su estado y sus contadores (la casilla suma los de otras versiones del estudio). **Generar otro link** crea uno en un clic (14 días, 200 entrevistas, sin guía fija); **Nuevo link** permite elegir todo. Generar uno nuevo no revoca los anteriores. Comparten el borrador para que lo recorra alguien sin usuario (el cliente, un colega):

- El link es una **foto del borrador** en ese momento: seguir editando no lo cambia. La página dice el estudio, la fecha y la revisión del borrador.
- Se elige si la guía queda fija o si quien prueba la elige, el vencimiento (14 días por defecto, hasta 90) y el tope de entrevistas (200 por defecto).
- El link completo se muestra **una sola vez**, al crearlo, con **Copiar el link**. Copialo en ese momento: el sistema guarda solo una huella y no lo puede volver a mostrar. Si lo perdés, generá otro.
- Quien prueba no da nombre ni correo. Si recarga la página, sigue donde estaba.
- Quien prueba puede comentar: debajo de los botones, **Comentar una pregunta**, elige la pregunta de la pantalla (si hay más de una), escribe hasta 2000 caracteres y **Enviar comentario**. El comentario llega a **Comentarios** del editor, sobre esa pregunta, con el nombre del link como autor. Cada link admite hasta 20 comentarios por cada entrevista de su tope. Con el link vencido o revocado, comentar da el mismo aviso que abrirlo.
- Las entrevistas de prueba van aparte: no son casos, no cuentan para cuotas ni reportes y no salen en la exportación del estudio.
- En la lista se ven las entrevistas de cada link, se exportan (con origen «prueba»), se borran (libera lugar en el tope) y se revoca el link. **Duplicar** crea otro con la misma foto y otra guía fija. Una entrevista sin tocar en 24 horas queda como abandonada.

### Reportes

Cada número sale de los hechos registrados, con las fórmulas del documento de fórmulas v1, y siempre con su denominador al lado.

![Reportes del estudio: tasas, ficha técnica y casos por grupo](img/reportes.jpg)

**Parcial o de cierre.** Un reporte **parcial** es de un estudio abierto: los casos sin resolver aparecen «en proceso» y no entran en las tasas. El de **cierre** se pide con el estudio cerrado y es la cifra definitiva. Los dos no se comparan entre sí.

| Tasa | Fórmula | Para qué |
| --- | --- | --- |
| Respuesta | `C / (C + I + R + NC + AB + UD)` | Lo que se declara al cliente (variante conservadora, e = 1) |
| Cooperación | `C / (C + I + R)` | Calidad del contacto y del speech |
| Contacto | `(C + I + R + NE) / (C + I + R + NC + AB + NE + UD)` | Con cuántos casos se habló |
| Rechazo | `R / (C + I + R + NC + AB + UD)` | Mismo denominador que la respuesta |

Con menos de 30 casos en el denominador, la tasa se muestra como «x de y» y no como porcentaje: un «50 %» que en realidad es uno de dos no informa nada.

**Correcciones.** Si la supervisión corrigió intentos del estudio (ver «Corregir clasificaciones»), la ficha técnica dice cuántos, y los números ya los incluyen. Si alguno se corrigió con el estudio cerrado, arriba aparece «Números cambiados después del cierre», con cuántas y la fecha de la última, y en **Estudios** el estudio lleva esa marca. Si el informe ya se entregó, conviene avisar. **Dar por revisado** (investigación o administración) quita la marca y deja registrado quién y cuándo; una corrección posterior la vuelve a poner.

**Evaluar encuestadores.** Nunca con la tasa de respuesta, que depende de la muestra que le tocó a cada uno. Usá la **cooperación** y las **completas por hora** juntas, en la tabla de productividad. Una sola de las dos empuja a la sala en la dirección equivocada.

**Fuera de marco.** Las completas de casos derivados o de listas externas **se entregan**, pero no participan de las tasas del marco ni del análisis ponderado. El reporte las muestra aparte, por origen, y alerta cuando un estrato supera el umbral de composición derivada.

**Exportar.** SPSS (.sav), Excel o CSV. Cada registro trae `origen`, `caso_origen`, el grupo de cálculo, las disposiciones y la variable `ponderable` (0 para fuera de marco). Trae además la columna `notas`, con las notas del caso, su autor y su fecha. Son texto libre de la sala y pueden tener datos personales: la pantalla lo avisa antes de exportar. Revisalas antes de mandarle el archivo a un cliente. Las preguntas múltiples salen como una variable 0/1 por opción y las grillas como una variable por fila. Además:
- Una pregunta dentro de un bloque que se repite sale una vez por vuelta: `P6[3]`, para la vuelta 3, que en el .sav se llama `P6_3` (SPSS no admite corchetes ni puntos).
- Un ranking sale como `R_1`, `R_2`…, con el código de cada posición.
- Una grilla múltiple sale como una variable 0/1 por celda, y una tabla como una variable por celda, `T.fila.columna` (en el .sav, `T_fila_columna`).
- Con ramas A/B sale la rama de cada caso.
- Por cada elemento aleatorizado o rotado sale, al final, una columna con el orden en que se mostró: `_ORDEN_BLOQUES_`, `_ORDEN_PANTALLAS_`, `_ORDEN_VUELTAS_`, `_ORDEN_PREGUNTAS_`, `_ORDEN_OPCIONES_` o `_ORDEN_FILAS_` y el código del elemento (en el .sav, `V_ORDEN_…`). Trae los códigos en el orden en que se mostraron, separados por coma, y queda vacía si el elemento no se mostró. En un bloque que se repite, una por vuelta.
- Al lado de cada pregunta precargada sale `P.corregida` (en el .sav, `P_corregida`): **1** se corrigió, **0** se vio y se dejó como venía (reescribir el mismo valor no es corregir), **2** no se vio (oculta por una condición o la entrevista no llegó). Queda vacía si el caso no traía el dato. En SPSS el 2 es valor perdido, así que la media de la columna es la tasa de corrección.
- Opcionalmente sale la cantidad de avisos confirmados por caso, con una hoja de detalle. El .sav lleva etiquetas de variable y de valor.
- `duracion_neta_s`: los segundos que los encuestadores tuvieron el caso en pantalla, sumando todos sus tramos, menos el tiempo que estuvieron quietos (ver «Inactividad»), sin la escucha de la supervisión. Queda **vacía**, no en cero, si nadie trabajó el caso.
- Si el cuestionario conserva las respuestas fuera del recorrido, la columna `fuera_de_recorrido` lista las variables de cada caso que quedaron afuera, también en los no completos, con la regla de su final: en una Interrumpida o una Agendada, lo salteado antes de la pantalla donde quedó. Si no las conserva, la columna no hace falta: se descartaron al cerrar cada entrevista.
- Una variable que el caso no tiene (porque no se mostró, o porque la pregunta se ocultó después) queda vacía, también en las columnas 0/1 de una múltiple.
- `cuestionario` y `version_cuestionario`: el nombre del cuestionario y la versión con que se tomó **cada caso** (antes, `version_cuestionario` repetía la vigente). Un caso sin entrevista va con la vigente.
- **Un estudio que cambió de cuestionario** exporta las variables de los dos en un solo archivo: primero las del que usa hoy y después las que solo tiene el otro, y cada caso deja vacías las del que no usó. Una variable con el mismo nombre y el mismo tipo en los dos va en una sola columna; con distinto tipo, en dos, con el nombre del cuestionario como sufijo, y la ficha de variables lo explica.

**Abiertas en mayúscula.** **Respuestas abiertas en mayúscula, sin tildes (la Ñ se conserva)** saca en mayúscula y sin tildes ni diéresis las respuestas de texto libre: las preguntas de texto, las celdas de texto de una grilla o una tabla y todo lo especificado en un «otro». «José Muñoz» sale «JOSE MUÑOZ», «pingüino» sale «PINGUINO». Solo cambia el archivo que baja: el dato guardado no se toca, y las etiquetas, los códigos, los nombres de variable, las fechas y las propiedades del caso quedan igual. Se elige en cada exportación.

**Intervenciones.** **Agregar el archivo de intervenciones: una fila por caso y encuestador, con cuántas preguntas respondió y la duración neta de sus tramos** baja un `.zip` con dos archivos en el formato elegido: el de siempre y `…_intervenciones`, con los mismos casos. Columnas: `caso_id`, `identificador`, `participante_id`, `encuestador`, `preguntas_respondidas`, `primera_respuesta`, `ultima_respuesta` y `duracion_neta_s`. Una pregunta corregida por la misma persona cuenta una vez; si dos encuestadores contestaron la misma pregunta, les cuenta a los dos, así que la suma puede pasar las preguntas del cuestionario. Las respuestas vacías y las fórmulas no cuentan; los códigos tipeados sí. Un encuestador que tuvo el caso sin responder nada no tiene fila. Lleva nombres de encuestadores: cuidado al mandarlo afuera.

**Respuestas fuera del recorrido.** Abajo de todo en **Exportar** está la tarjeta **Respuestas fuera del recorrido**. Revisa, con el motor de ahora, los casos ya tomados que guardaron respuestas de una rama que el encuestador abandonó al volver atrás: hasta este cambio, eso se descartaba solo al completar, y una respuesta salteada todavía podía decidir el recorrido. La ven la administración y la investigación. Se calcula a pedido:

1. **Revisar casos**. Arriba dice cuántos casos revisó: solo los que cambiaron alguna respuesta o tienen respuestas de otra versión del cuestionario, porque los demás no pueden tener nada afuera.
2. **No completos (N)**: el caso, su disposición y cada respuesta fuera del recorrido con su valor (`P_APP = 1`). La última columna dice por qué un caso no se va a limpiar: «entrevista en curso: se limpia cuando termine (R101.4)» o «tiene respuestas de otra versión del cuestionario: no se limpia».
3. **Completas inconsistentes (N)** *solo se señalan*: la **Pantalla de más** que la completa visitó y la **Respuesta salteada que la habilitó**. No se pueden corregir sin volver a preguntar: sirven para que procesamiento decida qué hacer con esos casos.
4. **📗 Excel** baja `CODIGO-fuera-de-recorrido.xlsx`, con las hojas **Ficha**, **No completas** y **Completas inconsistentes**.

**Limpiar N casos** aparece solo para la administración, y nunca si el cuestionario conserva las respuestas fuera del recorrido. Aplica a los no completos el mismo descarte que hoy se hace al cerrar una entrevista: cada respuesta queda en blanco con su evento «respuesta_descartada» y el valor anterior. En una Interrumpida se descarta solo lo salteado antes de donde quedó. Antes pide confirmar con el total de casos y respuestas; la limpieza queda registrada con tu nombre, y después el informe se revisa solo. No toca las completas, las entrevistas en curso ni los casos con respuestas de otra versión. Si alguien retomó o cerró uno de los casos entre que revisaste y que limpiaste, dice «los casos cambiaron desde el informe: revisalos de nuevo antes de limpiar» y no cambia nada. Una limpieza se puede revertir desde la base con los eventos que dejó: pedíselo a desarrollo.

Si el informe tarda más de un minuto, la tarjeta dice «El informe tarda más de un minuto: se arma en segundo plano. Te avisamos acá cuando esté listo; también queda en «Mis descargas».». Mira cada 10 segundos, avisa cuando está listo y ofrece **📗 Descargar Excel**. El pedido aparece también en la consola de supervisión, en la tarjeta **Mis descargas** de las vistas **Descargar grabaciones** y **Detalle de llamadas**, como «Informe de respuestas fuera del recorrido (C101)». Un informe armado en segundo plano no ofrece **Limpiar** desde la tarjeta.

### Detalle de llamadas

El investigador también baja el detalle de llamadas, desde el acceso **Detalle de llamadas** de la barra lateral: la consola le muestra solo esa vista. Se usa igual que la describe el capítulo del supervisor («Detalle de llamadas»).

### Tablero: vista Muestra y cuotas

En el **Tablero**, el investigador ve **Muestra y cuotas**, que responde «¿la muestra se comporta?». No tiene selector de período: es un corte parcial al momento en que se abre, igual que la ficha técnica parcial.

- **Tamaño del marco, casos trabajados, completas entregadas y completas fuera de marco**, idénticos a la ficha técnica.
- **Cuotas**, con su objetivo, las logradas (y cuántas de origen fuera de marco) y el avance.
- **Tasas parciales** AAPOR (variante conservadora, e = 1), con la regla de los 30 casos, y la **distribución de disposiciones finales** con la etiqueta del diccionario del estudio.
- **Agotamiento de la muestra**: cuántos casos siguen en proceso (y cuántos nunca se discaron), cuántas completas rinde cada caso resuelto, cuántas completas se esperan del pool si los casos en proceso rinden igual, y si eso **alcanza** para llegar al objetivo. Si no alcanza, es momento de pedir más muestra, no de insistir más sobre la misma.
- **Fuera de marco** por origen y la **composición derivada por estrato**, con la alerta cuando un estrato supera el umbral.
- **Suplentes**, en los estudios que los usan: **Reemplazos pedidos** (titulares que cayeron con una disposición que levanta suplente), **Cubiertos**, **No cubiertos** (no quedaba nadie en la reserva: se marca y avisa) y **Suplentes sin usar**, de cuántos hay en las guías de suplentes. En el Excel es la hoja «Suplentes».
- **Agendas hard (compromiso de hora)**: de las agendas cuya ventana ya terminó, qué parte se marcó como compromiso y qué parte de los compromisos se llamó dentro de su ventana. Si la parte de compromisos sube y el cumplimiento baja, la sala está usando la marca como atajo para que un caso salga antes: hay que hablarlo con los encuestadores.

Si el estudio está marcado como prueba o capacitación, la vista lo avisa arriba: sus tasas no van a ningún informe.

**Exportar a Excel** baja la vista con una hoja por tabla (resumen, cuotas, tasas con numerador y denominador, disposiciones, agotamiento, fuera de marco y agendas hard). Las tasas con menos de 30 casos de base van como «x de y».

## Glosario de disposiciones

Diccionario v1. La definición completa está en `Diccionario de disposiciones — INVOKE 2.md`. La versión 2 es la misma sin los estados extendidos 13 a 17, y la 3, la que toman los estudios nuevos, es la 2 más la **33 Falla de red telefónica**; cada estudio usa la versión que fijó al crearse (**Disposiciones**).

| Teléfono | Etiqueta |
| --- | --- |
| 3 | Ocupado |
| 4 | Contesta |
| 5 | No volver a llamar |
| 6 | No contesta |
| 7 | Fuera de servicio |
| 8 | Desconectado |
| 9 | Contestador verificado |
| 30 | Abandonada por el sistema |
| 31 | Contestador detectado por el sistema |
| 32 | Falso positivo de contestador |
| 33 | Falla de red telefónica (versión 3; la pone solo el sistema) |

| Encuesta | Etiqueta | Grupo |
| --- | --- | --- |
| 3 | Completa | C |
| 4 | Rechazada | R |
| 5 | Agendada | NC |
| 6 | Fuera de Cuota | NC |
| 7 | Interrumpida | I |
| 8 | No cumple condición | NE |
| 20 | Filtrada | NE |
| 21 | Fallecido | NE |
| 22 | No es un hogar | NE |
| 50 | No aplica | NE |

Grupos: C completas · I interrumpidas no promovidas · R rechazos · NC elegibles sin contacto o sin cierre · AB abandonadas por el sistema · NE no elegibles · UD elegibilidad desconocida.

## Preguntas frecuentes

**¿Por qué no me llega ningún caso?** Puede que estés en pausa, que el estudio ya haya llegado a su objetivo, que todos los casos estén esperando su próximo reintento o que las cuotas que se controlan antes de discar estén llenas y los casos que quedan caigan en ellas. La supervisión ve el estado de tu puesto en la sala.

**¿Puedo cambiar una disposición que puse mal?** No desde el puesto: lo registrado es un hecho y no se edita. Avisale a la supervisión: puede corregir la clasificación del intento (queda lo que pusiste y la corrección, con su motivo), aplicar los estados extendidos (Recall, Retomar, Corregir) o promover una parcial.

**¿Por qué el reporte de hoy dice otra cosa que el de ayer?** Si el estudio sigue abierto, es un reporte parcial y cambia a medida que se resuelven casos. Si pedís el mismo corte en el tiempo, el número es exactamente el mismo.

**¿Qué pasa si se cae mi conexión en medio de una llamada?** El audio se corta y el puesto reconecta solo. Si volvés antes de 90 segundos, el caso sigue siendo tuyo: clasificá el intento. Si tardás más, la sesión se cierra, la llamada se corta y el caso vuelve a la cola sin contar intento; al volver a entrar ves a qué hora se cerró.

**¿Por qué se cerró mi sesión?** Arriba de la lista de estudios está el motivo: se perdió la conexión (90 segundos sin señal del puesto), no hubo actividad durante 20 minutos, o la cerró la supervisión. Ver «Cuándo se cierra la sesión sin que toques "Salir"».

**¿Por qué «Clasificar» está apagado?** Porque todavía no llamaste. Un intento sin llamada no existe: si se pudiera clasificar, no quedaría registrado en ningún reporte y el caso te volvería enseguida. Llamá, o si el número no sirve, tocá **Devolver a la cola** → **El teléfono no se puede discar**.

**No encuentro un estudio, un puesto o un usuario que sé que está.** Mirá la cuenta del filtro: si dice «3 de 40», hay un filtro puesto (texto o desplegable). Tocá **Limpiar filtro** o recargá la página.

**¿Por qué la liquidación no da lo mismo que la productividad o el tablero?** Cuentan cosas distintas. La liquidación cuenta una completa por caso (la vigente, después de cualquier corrección), incluidas las parciales promovidas, para el encuestador que hizo la entrevista y en el día de la entrevista en la zona del sistema, y suma todos los estudios. La productividad cuenta, por estudio, cada intento que el encuestador clasificó como completa, en la hora del intento, y deja afuera las promociones. El tablero usa la zona de cada estudio. Además, un mes cerrado no cambia: lo que se corrige después aparece como ajuste en el mes siguiente, y no en el día de la entrevista.

**¿Por qué no puedo entrar a otro estudio?** Porque te quedó una llamada sin clasificar en el estudio anterior. Volvé a ese estudio, clasificá el intento y después cambiá. Así ningún caso queda colgado entre dos estudios.
