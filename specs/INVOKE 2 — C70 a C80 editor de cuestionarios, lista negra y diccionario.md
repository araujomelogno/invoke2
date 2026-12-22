# C70 a C80 editor de cuestionarios, lista negra y diccionario

Dec 22, 2026 · @Equipos

Once pedidos para INVOKE 2, de la sesión de ideación del 22 de diciembre. Tres de ellos ya están total o parcialmente construidos: el documento lo dice en cada caso y reduce el pedido a lo que falta de verdad.

## Resumen

| Pedido | Qué | Dónde pega | Tamaño |
| --- | --- | --- | --- |
| C70 | Buscar el estudio en el editor | Editor, API | Mediano |
| C71 | La estructura a la barra lateral, el editor más ancho | Editor | Mediano |
| C72 | Aviso de presencia (es R46.3, ya pendiente) | Editor, API | Mediano |
| C73 | Listas de opciones en la librería | Editor, API, base | Mediano |
| C74 | Preguntas que el simulador no puebla | Editor, simulador | Chico |
| C75 | Pantallas vacías no se muestran | Motor (Python y JavaScript) | Chico |
| C76 | Traer el cuestionario entero | Editor | Chico |
| C77 | Lista negra reportada y validada | Base, API, puesto, sala, administración | Grande |
| C78 | Volver a tener el link de prueba | Editor, API | Chico |
| C79 | Un solo guardado, borrador en el navegador | Editor | Mediano |
| C80 | Administración de disposiciones | Base, API, administración | Grande |

C80 y C77 son los dos grandes y los únicos que tocan invariantes de la base. C79 cambia cómo se pierde el trabajo cuando algo sale mal, así que conviene leerlo junto con C72. El resto son independientes entre sí y se pueden hacer en cualquier orden.

## C70 — Buscar el estudio en el editor

Hoy el editor abre con un `<select>` plano que lista todos los estudios, y los pide todos al arrancar: `GET /api/estudios` antes de dibujar nada.

Con cientos de estudios, que es el horizonte que Equipos espera, eso falla por dos lados a la vez. El desplegable se vuelve imposible de usar, y la página tarda en abrir aunque vayas siempre al mismo estudio. El segundo problema es el que más va a molestar, y no se arregla cambiando el desplegable.

### Requisitos

**R70.1 — Buscar escribiendo, no desplegar.** Un campo de búsqueda que filtra por nombre, código y cliente, que son los tres datos que ya devuelve la ruta de estudios.

**R70.2 — El editor deja de pedir todos los estudios al abrir.** La búsqueda va contra el servidor con un tope de resultados. Abrir el editor no puede depender de cuántos estudios hay.

**R70.3 — Sin escribir nada, los recientes.** Al abrir el buscador se ven los últimos estudios que esa persona editó, que es a donde vuelve el 90 % de las veces. Una lista vacía que exige escribir es peor que el desplegable de hoy.

**R70.4 — El resguardo de cambios sin guardar se mantiene.** Hoy, cambiar de estudio con cambios pendientes pregunta antes y deja el desplegable como estaba. Con el buscador tiene que seguir pasando lo mismo. Esto se vuelve más importante con C79, donde el borrador vive en el navegador.

### Criterios de aceptación

- Dado un usuario con cientos de estudios asignados, cuando abre el editor, entonces la pantalla aparece sin esperar la lista completa.
- Dado el buscador abierto sin texto, cuando se mira, entonces muestra los estudios editados más recientemente por esa persona.
- Dado un texto que coincide con el código de un estudio, cuando se escribe, entonces ese estudio aparece aunque el nombre no coincida.
- Dado un cuestionario con cambios sin guardar, cuando se elige otro estudio, entonces se pregunta antes y, al cancelar, no se pierde nada.

## C71 — La estructura a la barra lateral, el editor más ancho

La pantalla del editor tiene hoy cuatro columnas: la barra oscura de navegación, **Estructura**, el editor del elemento y **Vista previa**. La barra oscura está casi vacía y el editor, que es donde se trabaja, es la columna más apretada de las cuatro.

Equipos decidió: la estructura se muda a la barra oscura, la vista previa conserva el ancho que tiene hoy, y todo lo que se libera se lo lleva el editor.

### Requisitos

**R71.1 — La estructura vive en la barra lateral** y no pierde nada de lo que hace hoy: el campo «Buscar variable o texto», el árbol de bloques y pantallas, los indicadores de aleatorizado, repetición, al azar y condición, las marcas de comentario y el botón de bloque nuevo.

**R71.2 — La vista previa queda con el ancho actual.** No se achica ni se vuelve un panel que se abre y se cierra.

**R71.3 — El editor se queda con el resto.** Es el único que gana ancho.

**R71.4 — Anda en los monitores que usa Equipos, que varían.** El diseño tiene que servir desde un portátil chico hasta un monitor grande; en los anchos más angostos, la barra lateral se puede plegar.

### Criterios de aceptación

- Dado el editor abierto, cuando se compara con la versión anterior al mismo ancho de pantalla, entonces la columna del editor es más ancha y la vista previa mide lo mismo.
- Dadas todas las acciones que hoy se hacen desde la columna de estructura, cuando se buscan en la barra lateral, entonces están todas.
- Dado un portátil angosto, cuando se abre el editor, entonces no hay desplazamiento horizontal y la barra lateral se puede plegar.

## C72 — Aviso de presencia en el editor

### Lo que ya existe

Dos personas editando el mismo cuestionario **hoy no se sobrescriben**. C46 dejó control optimista: cada guardado suma uno a `cuestionario.revision`, el editor manda la revisión que tenía, y si no coincide la base responde 409 diciendo **quién guardó y cuándo**. Ahí el editor ofrece ver la diferencia, bajarse lo propio o recargar.

Lo que falta es **R46.3, el aviso de presencia**, que quedó pendiente como P1 en DI-143. O sea que esto no es un pedido nuevo: es programar uno que ya está escrito.

### Por qué importa más ahora

El 409 protege el dato, no el trabajo. Quien pierde la carrera se entera recién al guardar, con todo su trabajo hecho y por mergear a mano. Y **C79 lo empeora**: si el borrador vive en el navegador hasta que apretás guardar, pasa más tiempo entre guardados, así que el choque llega más tarde y cuesta más caro. Los dos pedidos conviene hacerlos juntos.

### Requisitos

**R72.1 — Al abrir un cuestionario se ve quién más lo tiene abierto**, con nombre y desde cuándo.

**R72.2 — El aviso es vivo.** Aparece y desaparece mientras la pantalla está abierta, sin recargar.

**R72.3 — No bloquea.** Equipos eligió avisar, no reservar. Los dos pueden editar; el 409 sigue siendo la red abajo.

**R72.4 — La presencia no es un hecho.** No va al log de eventos, que es inmutable por ADR-002. Va en una tabla efímera con el mismo criterio que `invoke.latido`, que ya existe y está documentada como «no es un hecho».

### Criterios de aceptación

- Dados dos usuarios con el mismo cuestionario abierto, cuando el segundo entra, entonces los dos ven al otro, con nombre y hora de inicio.
- Dado uno de ellos que cierra la pestaña, cuando pasa el tiempo de vencimiento, entonces desaparece del aviso del otro sin que nadie recargue.
- Dado el aviso visible, cuando el segundo usuario edita y guarda, entonces no se le impide nada: el comportamiento de C46 no cambia.
- Dado el log de eventos, cuando se abre y cierra el editor muchas veces, entonces no se escribió ningún evento nuevo.

## C73 — Listas de opciones en la librería

### Esto destraba un pendiente

Ya existía como **R48.4**, pendiente P1: «las listas que Equipos usa seguido, como departamentos y localidades, se guardan en la librería de C41 y se insertan desde ahí». Estaba frenado por **P-C48**, que preguntaba qué listas son y de dónde salen.

Equipos dio vuelta la pregunta, y así queda mejor: no importa de dónde salen. Lo que hace falta es que, **cuando ya tenés la lista cargada en una pregunta cerrada, puedas guardarla**. Las listas «de uso frecuente» se van a ir formando solas con el uso, sin que nadie tenga que definirlas por adelantado ni conseguir una fuente oficial. P-C48 deja de bloquear.

La tabla `libreria_elemento` ya existe y acepta `pregunta`, `pantalla` y `bloque`. Sumar `opciones` es extender esa restricción.

### Requisitos

**R73.1 — Guardar desde la pregunta.** En el formulario de una pregunta cerrada, una acción que guarda su lista de opciones en la librería con un nombre y, si se quiere, etiquetas y descripción, como cualquier otro elemento de C41.

**R73.2 — Insertar en otra pregunta cerrada**, que por omisión se agregan al final. Reemplazar las que haya queda disponible como la otra opción. El editor dice cuál de las dos va a hacer antes de hacerla.

**R73.3 — Se guardan los códigos, no solo los textos.** El código de cada opción es lo que usan la exportación y el análisis: una lista que se reinserta con otros códigos no sirve para comparar entre estudios. También viaja la marca de opción fija.

**R73.4 — No viajan las condiciones.** El `mostrar_si` de una opción referencia preguntas del cuestionario de origen y no tiene sentido en otro. Se descarta al guardar, y el editor lo avisa si la lista tenía alguna.

**R73.5 — Es copia, no vínculo.** Al insertar, las opciones pasan a ser del cuestionario. Si después cambia la lista en la librería, los cuestionarios que ya la usaron no se tocan: un cuestionario publicado tiene que seguir dando lo mismo. Avisar que la lista de origen cambió es una mejora posterior, no parte de esto.

**R73.6 — Los mismos permisos que C41.** Guardan quienes ya pueden guardar en la librería; insertan todos los que editan.

### Criterios de aceptación

- Dada una pregunta cerrada con sus opciones, cuando se guarda la lista en la librería y se inserta en otra pregunta, entonces aparecen los mismos textos **y los mismos códigos**.
- Dada una lista guardada, cuando se inserta en una pregunta que ya tenía opciones, entonces se aplica lo que el editor anunció: reemplazar o agregar al final.
- Dada una lista cuyas opciones tenían condiciones, cuando se guarda, entonces el elemento de librería no las tiene y el editor lo avisó.
- Dada una lista en la librería que se edita después, cuando se abre un cuestionario que la había insertado, entonces sus opciones no cambiaron.

## C74 — Preguntas que el simulador no puebla

El simulador genera respuestas para todas las preguntas. A veces eso estorba: hay preguntas que conviene dejar sin responder para ver qué pasa, y abiertas que solo generan ruido.

Equipos decidió el comportamiento sin vueltas: **la pregunta queda sin responder, y si eso traba el flujo, queda trabado**. No se saltea ni se inventa nada.

### Requisitos

**R74.1 — Una marca por pregunta en el editor**, que dice que el simulador no la puebla.

**R74.2 — El simulador no genera valor para esa pregunta.** Ni vacío ni por omisión: no responde.

**R74.3 — Si el flujo se traba, se traba.** Si la pregunta es obligatoria, el caso simulado no llega al final. Eso no es un error del simulador: es el resultado. La pantalla de resultados ya tiene dónde mostrarlo, en el conteo de «sin terminar (bloqueo o error)» y en la tabla de validaciones que más bloquean.

**R74.4 — La marca no existe fuera de la simulación.** No cambia nada en la entrevista real, no se ve en el puesto y no sale en la exportación.

### Criterios de aceptación

- Dada una pregunta marcada, cuando se simulan casos, entonces ninguno tiene respuesta para esa pregunta.
- Dada una pregunta marcada y obligatoria, cuando se simulan casos, entonces aparecen en «sin terminar» y la validación que los trabó figura en la tabla.
- Dada una pregunta marcada, cuando un encuestador recorre el cuestionario de verdad, entonces se comporta igual que antes.

## C75 — Una pantalla vacía no se muestra

Hoy, si todas las preguntas de una pantalla quedan ocultas por sus condiciones, el encuestador igual ve la pantalla, vacía, y tiene que apretar Siguiente sin hacer nada.

La regla no puede ser «sin preguntas, no se muestra», porque una pantalla de solo texto —una presentación, una instrucción— es legítima. Equipos precisó el criterio: **no se muestra cuando no queda ninguna pregunta visible y tampoco queda texto**. Totalmente vacía.

### Requisitos

**R75.1 — El criterio.** Después de evaluar las condiciones, una pantalla sin ninguna pregunta visible y sin texto visible no se muestra: el recorrido sigue a la siguiente.

**R75.2 — Una pantalla de solo texto se sigue mostrando.** Es el caso que esta regla no puede romper.

**R75.3 — En las dos implementaciones gemelas.** Por la regla 9, el cambio va en `invoke/dominio/cuestionario.py` y en `web/js/motor.js`, con su caso en la batería compartida de `tests/compartidos/`. El servidor rehace el recorrido con el motor Python antes de aceptar una completa: si los dos motores no coinciden, se rechazan entrevistas válidas.

**R75.4 — La vista previa y el simulador se comportan igual** que el puesto. Una pantalla que no se ve en la entrevista tampoco se ve al previsualizar.

**R75.5 — Una pantalla que no se muestra no ejecuta sus reglas de flujo.** Ni las que tienen condición ni las que se aplican siempre. El recorrido pasa a la pantalla siguiente como si esa pantalla no estuviera. Puede cambiar el camino de cuestionarios publicados: conviene revisar, antes de desplegar, cuáles tienen reglas en pantallas que podrían quedar vacías.

### La decisión, ya tomada

Una pantalla puede tener reglas de flujo («si… ir a…» o «si… terminar con la disposición…»). **Si la pantalla no se muestra, ¿sus reglas corren igual?**

Una regla que depende de respuestas de esa pantalla no puede cumplirse, porque nadie respondió. Pero una regla sin condición, de las que se aplican siempre, sí se cumpliría, y entonces una pantalla invisible estaría decidiendo el flujo sin que nadie lo vea.

Equipos resolvió: **una pantalla que no se muestra no ejecuta sus reglas de flujo**, sabiendo que eso puede cambiar el recorrido de cuestionarios que ya existen. Va como requisito, abajo.

### Criterios de aceptación

- Dada una pantalla cuyas preguntas quedan todas ocultas y que no tiene texto, cuando el encuestador llega, entonces no la ve y pasa a la siguiente.
- Dada una pantalla sin preguntas pero con texto, cuando el encuestador llega, entonces la ve.
- Dada una pantalla con dos preguntas donde una queda oculta, cuando el encuestador llega, entonces la ve con la que quedó.
- Dado el mismo cuestionario y las mismas respuestas, cuando se recorre en el navegador y en el servidor, entonces las dos pasadas visitan exactamente las mismas pantallas.

## C76 — Traer el cuestionario entero

### Casi todo esto ya existe

El botón **Traer de otro estudio** ya abre un árbol con casillas y termina en **Traer lo marcado**. Su propia ayuda dice «copiar bloques, pantallas o preguntas de una versión publicada». Elegir qué traer, que era la mitad del pedido, está hecho desde C41.

Lo que no hay es el camino corto: traer **todo** sin tener que tildar el árbol entero.

Equipos lo confirmó: esa es la pieza que falta, y va como una opción del mismo diálogo.

### Requisitos

**R76.1 — En el mismo diálogo, la opción de traer entero**, al lado de marcar en el árbol. No es otra pantalla.

**R76.2 — Traer entero reemplaza el borrador.** Traer todo significa partir del cuestionario del otro estudio, no mezclarlo con lo que haya. El diálogo avisa que el borrador actual se reemplaza y pide confirmación, porque es destructivo.

**R76.3 — Marcar en el árbol sigue agregando**, como hoy. Son dos operaciones distintas y el diálogo lo dice.

**R76.4 — Las mismas fuentes que hoy.** Se trae de versiones publicadas, igual que C41.

### Criterios de aceptación

- Dado un borrador con contenido, cuando se trae un cuestionario entero y se confirma, entonces el borrador es el del otro estudio y nada del anterior quedó mezclado.
- Dado ese mismo caso, cuando se cancela la confirmación, entonces no cambió nada.
- Dado el árbol, cuando se marcan dos bloques y se trae, entonces se agregan al borrador y el resto queda como estaba.

## C77 — Lista negra reportada y validada

### La mitad ya está construida

`invoke.lista_negra` existe desde la migración `0003` y funciona mejor de lo que el pedido supone:

- **Ya es global.** Ninguna de las consultas que la miran filtra por estudio. Un número en la lista no se disca en ningún estudio, que es exactamente lo que se pide.
- **Ya la respetan todos los caminos**: el pool de casos, el teléfono a discar y la clasificación de un número marcado a mano, que devuelve la situación `lista_negra`.
- **Ya hay un alta automática**: la disposición «No volver a llamar» la escribe sola, por disparador, en el momento. Ese camino **no se toca**: el respondente que pide no ser llamado tiene que quedar bloqueado ya, sin esperar a nadie.
- **La escribe solo un disparador.** `invoke_app` tiene permiso de lectura y nada más.

Lo que falta es el circuito humano para los otros casos: números equivocados, agresivos, fuera de marco. Y la baja, que hoy no existe por ningún lado.

### La decisión que tomó Equipos

Entre el reporte y la validación, **el número se sigue discando**. Un reporte no bloquea nada por sí solo.

La contra hay que decirla: entre que alguien reporta y el supervisor valida, ese número puede volver a salir, al mismo encuestador o a otro. Es aceptable porque el caso urgente —el respondente que pide no ser llamado— ya se resuelve con la disposición de hoy, que bloquea en el acto. Lo que entra por este circuito puede esperar. A cambio, un encuestador molesto no puede sacar muestra válida de circulación por su cuenta.

### Requisitos

**R77.1 — El encuestador reporta desde el puesto**, sobre el número que está viendo, eligiendo el motivo de una lista. No hay texto libre.

**R77.2 — Reportar no bloquea.** El número sigue disponible para el discador y para cualquier estudio hasta que se valide.

**R77.3 — El supervisor valida desde la sala**, en una lista de pendientes, de a uno o varios a la vez. Puede aprobar o descartar; descartar también deja rastro.

**R77.4 — Validado es global.** El número deja de discarse en todos los estudios, presentes y futuros, por el mismo mecanismo que ya existe.

**R77.5 — Se puede sacar.** Un supervisor puede quitar un número de la lista negra, y el número vuelve a estar disponible.

**R77.6 — Todo pasa por eventos.** Reportar, validar, descartar y dar de baja son hechos en `invoke.evento`, por ADR-002 y porque la aplicación no puede escribir la tabla. `lista_negra` sigue siendo una proyección que mantiene el disparador y que se puede reconstruir.

**R77.7 — La baja alcanza también a las automáticas.** Una disposición «No volver a llamar» puesta por error hoy no tiene vuelta atrás. Con la baja, sí. Queda en manos del supervisor y con rastro de quién lo hizo.

**R77.8 — Trazabilidad completa.** De cada número: quién reportó, cuándo, con qué motivo, quién validó o descartó, y si alguien lo dio de baja. Todo sale de los eventos, sin tabla nueva de historial.

**R77.9 — Por número normalizado.** Como hoy: bloquear alcanza a todos los casos y estudios que tengan ese número, escrito como esté escrito.

**R77.10 — Los motivos de reporte son un catálogo administrable.** No una lista fija en el código: se dan de alta y de baja desde la sección de administración, como cualquier otro catálogo del sistema. El encuestador elige de esa lista y el supervisor ve la cola agrupada por motivo, que es lo que la vuelve trabajable.

Dar de baja un motivo no toca los reportes ya hechos con él: deja de ofrecerse, nada más. Esto agrega una tabla, su pantalla y sus rutas, y es la parte de C77 que no estaba en la primera versión de este documento.

### Criterios de aceptación

- Dado un número reportado y sin validar, cuando el discador arma la próxima tanda, entonces ese número puede salir.
- Dado ese mismo número una vez validado, cuando se lo busca desde cualquier estudio, entonces no se disca y la clasificación manual devuelve `lista_negra`.
- Dados diez números pendientes, cuando el supervisor los valida juntos, entonces los diez quedan bloqueados y cada uno con su evento.
- Dado un número en la lista negra, cuando un supervisor lo da de baja, entonces vuelve a discarse y queda el evento de la baja con su autor.
- Dado un número bloqueado automáticamente por «No volver a llamar», cuando un supervisor lo da de baja, entonces vuelve a discarse.
- Dada la tabla `lista_negra`, cuando se reconstruye desde los eventos, entonces queda igual.

## C78 — Volver a tener el link de prueba

### Por qué hoy no se puede

No es un olvido. De C59, del token del link solo se guarda el **SHA-256**. El link no existe en ningún lado: ni en la base, ni para un administrador, ni para quien lo creó. Las rutas públicas reciben el token en cada pedido y la base compara el hash.

Recuperar el mismo link obligaría a guardarlo de forma reversible y se perdería esa protección. Equipos eligió el otro camino: que generar uno nuevo sea tan fácil que no haga falta recuperar el viejo.

### Requisitos

**R78.1 — Los links de ese cuestionario se ven en el editor**, con su estado y sus contadores. Los estados ya existen en el código: vigente, vencido, revocado y con el tope de entrevistas alcanzado.

**R78.2 — Generar otro, en un clic**, desde esa misma pantalla.

**R78.3 — Al crearlo, el link se muestra una vez, con un botón de copiar bien visible**, y la pantalla dice con todas las letras que después no se va a poder recuperar. Ese aviso es lo que convierte la limitación en algo manejable.

**R78.4 — No cambia cómo se guarda.** Se sigue guardando solo el hash. Es la razón por la que un link filtrado no compromete nada más.

**R78.5 — Generar uno nuevo no revoca el anterior.** Si ya se lo mandaste a alguien, esa persona sigue entrando. Revocar es una acción aparte y explícita, y el estado «revocado» ya existe.

### Criterios de aceptación

- Dado un cuestionario con un link activo, cuando se abre el editor, entonces se ve el link listado con su estado, sin mostrar el token.
- Dado el botón de generar, cuando se usa, entonces aparece el link nuevo completo, con copiar al lado y el aviso de que no se recupera.
- Dado un link anterior, cuando se genera uno nuevo, entonces el anterior sigue funcionando.
- Dado un link revocado, cuando alguien lo abre, entonces recibe el mensaje de revocado que ya existe.

## C79 — Un solo guardado, con el borrador en el navegador

### Lo que se pide

Hoy el editor tiene **Aplicar**, que vuelca el formulario del elemento al borrador en memoria, y **Guardar borrador**, que lo manda al servidor. Equipos quiere que cada cambio chico quede guardado del lado del navegador y que **recién al apretar Guardar viajen todos juntos**. Con eso, Aplicar deja de tener sentido.

### Una distinción que hay que hacer bien

En el editor hay dos cosas distintas que se llaman «Aplicar»:

- El **Aplicar del formulario del elemento**, que es el que sobra: el cambio debería entrar al borrador apenas se edita el campo.
- Los **Aplicar de los diálogos** —la columna de una grilla, el armador de condiciones, el pegado masivo de opciones— que no guardan nada: son el «listo» de ese diálogo. Si se sacan, los diálogos quedan sin botón de confirmación.

Este pedido elimina el primero. Los segundos quedan, aunque conviene que dejen de llamarse igual para que no se confundan.

### El riesgo que trae, y cómo se tapa

Hoy «Guardar borrador» es la red: lo guardado está en el servidor. Si el borrador vive en el navegador hasta que te acordás de guardar, una pestaña cerrada sin querer o un navegador que se cae se lleva el trabajo.

Por eso el borrador tiene que persistir **en el almacenamiento del navegador**, no solo en memoria, y recuperarse al volver a abrir. Es el mismo navegador y la misma persona, así que no viaja a ningun lado ni reemplaza al guardado en el servidor: solo evita perder lo hecho.

Y hay una consecuencia que se cruza con C72: **al espaciarse los guardados, un choque entre dos editores cuesta más caro**. El 409 llega más tarde y con más trabajo encima. Los dos pedidos conviene hacerlos en el mismo tramo.

### Requisitos

**R79.1 — Se va el Aplicar del formulario del elemento.** Lo que se edita entra al borrador en el momento.

**R79.2 — Un solo Guardar manda todo.** Publicar queda como está.

**R79.3 — El borrador sobrevive a cerrar la pestaña.** Se guarda en el navegador, por usuario y por cuestionario, y se limpia cuando el guardado al servidor sale bien.

**R79.4 — Se ve que hay cambios sin guardar**, y desde cuándo. No alcanza con un punto: tiene que notarse.

**R79.5 — Los avisos actuales se mantienen.** Cambiar de estudio o cerrar con cambios pendientes sigue preguntando.

**R79.6 — El control optimista de C46 no cambia.** La revisión sigue subiendo por guardado y el 409 sigue siendo el que evita que alguien se pise.

**R79.7 — Un borrador local viejo se avisa, no se restaura solo.** Si al volver a abrir el borrador guardado en el navegador es anterior a lo que hay en el servidor —porque mientras tanto guardó otra persona— el editor lo dice y deja elegir entre recuperar lo propio o quedarse con lo que está guardado. Restaurarlo en silencio le taparía en pantalla el trabajo del otro.

### Criterios de aceptación

- Dado un cambio en un campo del formulario, cuando se mira el borrador, entonces el cambio ya está, sin haber apretado nada.
- Dados varios cambios en pantallas distintas, cuando se aprieta Guardar, entonces viaja un solo guardado con todos.
- Dado un borrador con cambios sin guardar, cuando se cierra la pestaña y se vuelve a entrar, entonces los cambios siguen ahí.
- Dado ese borrador recuperado, cuando se guarda bien, entonces el navegador queda sin copia pendiente.
- Dados los diálogos de columna, condición y pegado de opciones, cuando se abren, entonces siguen teniendo su botón de confirmación.

## C80 — Administración de disposiciones

### Qué se pide y qué no

Equipos precisó dos cosas, y la precisión cambia mucho el tamaño del pedido:

- **No se quieren definir comportamientos nuevos.** Se quiere **asignarle** a cada disposición cuál de los comportamientos que ya existen le corresponde.
- **Se quieren dar de baja disposiciones que no se usan**, porque hoy sobran.

Eso es viable. Lo que no lo es, y conviene dejarlo escrito: los comportamientos son cuatro —10 Continúa, 20 Termina, 21 Termina y explica, 22 Termina y agenda— y están interpretados **por número** en el código, en Python y en SQL. Un quinto comportamiento cargado desde una pantalla no haría nada, porque no hay código que lo entienda.

### La forma que no rompe el pasado

Por la regla 12, un estudio fija su versión del diccionario al activarse y sus reportes históricos se calculan con esa versión. Entonces la pantalla **nunca edita una versión en uso**: clona la vigente, se edita el clon, y se publica como versión nueva. Los estudios en curso se quedan con la suya y ningún número ya informado se mueve.

«Borrar» una disposición es, en los hechos, **no incluirla en la versión nueva**. Las versiones viejas la conservan, porque los eventos que la usaron siguen existiendo.

### Requisitos

**R80.1 — Clonar, editar, publicar.** La pantalla parte de la versión vigente, crea un borrador de versión, y se publica cuando está lista. No existe editar en el lugar.

**R80.2 — Los estudios en curso no se mueven.** Conservan su versión. Los estudios nuevos arrancan con la última publicada. Pasar un estudio en campo a una versión nueva es una decisión aparte y no entra en este pedido.

**R80.3 — El comportamiento se elige de una lista cerrada**, con los cuatro que existen. La pantalla no ofrece crear comportamientos.

**R80.4 — Una disposición se puede dejar fuera de la versión nueva**, y deja de ofrecerse en los estudios que usen esa versión.

**R80.5 — Hay disposiciones que no se pueden sacar ni renumerar.** El código las nombra por número: la **4 Contesta**, la **5 Agendada** y la **7 Interrumpida**. Publicar una versión sin alguna de ellas tiene que rechazarse, diciendo cuál falta y por qué.

**R80.6 — Antes de publicar, la base valida la versión** contra las invariantes que ya hace cumplir, empezando por la de que solo la disposición que habilita encuesta abre el cuestionario. El rechazo tiene que listar los problemas en castellano, no fallar con un error de restricción.

**R80.7 — Solo administración.** Supervisión e investigación pueden mirar el diccionario, no publicarlo.

**R80.8 — Una versión publicada no se edita.** Una corrección es otra versión, igual que una migración aplicada.

**R80.9 — Queda el rastro** de quién publicó cada versión y cuándo.

**R80.10 — La baja de las extendidas arrastra dos ajustes, en el mismo cambio.** Dar de baja 13, 14, 15, 16 y 17 no alcanza con sacarlas del diccionario:

- **El cierre de un caso sin teléfono discable pasa a la 20 Filtrada.** Hoy ese flujo de C11 usa un estado extendido que cierra, y después de la baja no queda ninguno.
- **La lista de fin de cuestionario de C68 y su prueba se actualizan.** DI-182 la fijó incluyendo las extendidas 13 a 18, y la lista está escrita en `test_r68_3_la_lista_son_las_validas_como_fin_con_las_de_revision`. Si no se toca, CI falla.

### Lo que esta pantalla no resuelve

El diccionario y las **fórmulas** son dos versiones distintas, y el estudio fija las dos. Si al editar una disposición se cambia su símbolo de cálculo, cambia el mapeo AAPOR, y eso vive en el documento de fórmulas, que se implementa literalmente. La pantalla no puede cambiar fórmulas sola: si un cambio de diccionario afecta el cálculo, hay que actualizar también ese documento y su versión. Conviene que la pantalla lo avise cuando se toca un símbolo.

### Criterios de aceptación

- Dada la versión vigente, cuando se publica una versión nueva sin una disposición, entonces los estudios que ya estaban activos la siguen teniendo y sus reportes dan lo mismo que antes.
- Dado un estudio creado después, cuando se activa, entonces usa la versión nueva y no ofrece la disposición quitada.
- Dado un borrador de versión sin la disposición 4, cuando se intenta publicar, entonces se rechaza con un mensaje que dice cuál falta.
- Dada una disposición del borrador, cuando se le cambia el comportamiento, entonces solo se puede elegir entre los cuatro existentes.
- Dada una versión publicada, cuando se intenta editarla, entonces no se puede, y la pantalla ofrece clonarla.
- Dado un usuario de supervisión, cuando abre la pantalla, entonces ve el diccionario y no puede publicar.

## Despliegue

| Pedido | Base | Functions | Hosting |
| --- | --- | --- | --- |
| C70 | — | búsqueda de estudios con tope | buscador del editor |
| C71 | — | — | layout del editor |
| C72 | tabla efímera de presencia | registrar y leer presencia | aviso en el editor |
| C73 | tipo `opciones` en la librería | guardar e insertar listas | editor |
| C74 | — | simulador Python | editor y simulador del navegador |
| C75 | — | motor Python | motor del navegador |
| C76 | — | — | diálogo de traer |
| C77 | eventos, proyección, disparador, accesos y catálogo de motivos | reportar, validar, dar de baja | puesto, sala y administración |
| C78 | — | listar links y generar | editor |
| C79 | — | — | editor |
| C80 | versión nueva y validación al publicar | rutas de diccionario | administración |

**Cuidado con el núcleo compartido.** C75 toca el motor en `invoke/dominio/cuestionario.py`, que no vive solo en Functions: lo llevan también las imágenes de Cloud Run que empaquetan `invoke/`. La guía tiene que decir cuáles hay que reconstruir, porque un motor desparejo entre el navegador y el servidor hace que se rechacen entrevistas válidas.

**Orden:** migraciones, Functions, Hosting y, si corresponde, las imágenes de Cloud Run.

**No corta llamadas**, salvo que haya que reiniciar algún servicio de Cloud Run por lo anterior.

**La advertencia de siempre sobre el pacer.** C77 reemplaza funciones del pool, que el pacer consulta en cada vuelta. Como ya pasó con la migración `0027`, las conexiones abiertas conservan planes preparados y pueden tirar `cached plan must not change result type` unos minutos. Se cura sola; la guía tiene que decirlo para que nadie revierta un despliegue sano.

**Regla 14.** Guía propia en `docs/`, sumada a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py`, y enlazada desde `docs/despliegue.md`.

**Sobre partirlo.** C77 y C80 son los dos grandes y no dependen de nada. Los nueve restantes son chicos o medianos y se pueden entregar antes, sin esperarlos. El antecedente de C64 a C69 fue un PR único por pedido de Equipos (DI-174); acá la diferencia de tamaño es mayor y vale preguntarse si conviene repetirlo.

**Costo.** Ninguno recurrente: no agrega servicios, imágenes ni almacenamiento.

## Preguntas abiertas

**P-C75 — ¿Una pantalla que no se muestra ejecuta sus reglas de flujo?** Resuelta: no las ejecuta. Lo decidió Equipos, sabiendo que puede cambiar el recorrido de cuestionarios que ya existen.

**P-C76 — Resuelta: la** **pieza que falta es el «traer entero».** Va como una opción del mismo diálogo, al lado de marcar en el árbol, como dice R76.1.

**P-C77a — Resuelta: los** **motivos de reporte son un diccionario administrable.** Se cargan y se dan de baja desde la sección de administración; el encuestador elige de esa lista, sin texto libre.

**P-C77b — Resuelta: la** **baja alcanza también a los bloqueos automáticos.** Una disposición puesta por error hoy no tiene vuelta atrás. Queda en manos del supervisor y con rastro, como dice R77.7.

**P-C79 — Resuelta:** **si el borrador del navegador quedó viejo, se avisa y se deja elegir.** Alguien deja cambios sin guardar, otra persona guarda, y después el primero vuelve a abrir. Restaurar el borrador local sin avisar le taparía el trabajo del otro en pantalla. Por eso, antes de restaurarlo, el editor avisa y deja elegir.

**P-C73 — Resuelta:** **por omisión, la lista se agrega** **al final.** Reemplazar sigue disponible, y el editor anuncia cuál de las dos va a hacer, como dice R73.2.

**P-C70 — Resuelta: la** **búsqueda alcanza solo los estudios que** **esa persona puede ver.** Usa el mismo filtro que ya aplica `/api/estudios`; administración no necesita ver todos.

**P-C80a — Resuelta, y abre una consecuencia.** Equipos quiere dar de baja las disposiciones de encuesta **13 Coordinada, 14 Descargada para presencial, 15 Recall, 16 Retomar y 17 Retomada**. La 18 Corregir se conserva.

Las seis son estados extendidos: no se le muestran al encuestador y solo las aplica un supervisor (DI-08). Tres **cierran** el caso —13, 14 y 17— y tres lo **reabren** —15, 16 y 18—. Sacando esas cinco, **no queda ningún estado extendido que cierre un caso**, y eso rompe dos cosas que ya están construidas:

- **La lista de teléfonos no discables de C11.** Por DI-56, el supervisor resuelve un caso sin teléfono discable con «Cerrar caso» usando *un estado extendido que cierra*. Sin 13, 14 ni 17 no hay con qué. Hay una prueba que usa la 14 para eso.
- **La reclasificación de C60.** Por DI-165, el código nuevo tiene que estar visible para el encuestador o ser extendido. Se le achica el repertorio al supervisor.

Y toca una decisión reciente: **DI-182 fijó que las extendidas 13 a 18 entran** en la lista de disposiciones con que puede terminar un cuestionario (C68), con la lista escrita en `test_r68_3_la_lista_son_las_validas_como_fin_con_las_de_revision`. Hay que actualizar la decisión y la prueba en el mismo cambio.

**Resuelto:** el caso sin teléfono discable pasa a cerrarse con la **20 Filtrada**. Encaja bien por el lado operativo: cierra el caso y su comportamiento 21 exige motivo, que es justo lo que ese flujo ya pide.

**Pero cambia los números, y conviene que investigación lo sepa.** Las tres extendidas que cierran hoy no tienen símbolo de cálculo: esos casos se reportan aparte como «sin clasificar» y no entran en ninguna tasa. La 20 Filtrada tiene símbolo **NE**, no elegible, y un caso no elegible **sale del denominador**. Es decir que la tasa de respuesta de un operativo con muchos teléfonos no discables va a subir, sin que haya cambiado nada del trabajo de campo.

Un caso al que no se pudo llamar no es lo mismo que un caso que no calificó. Si investigación prefiere que esos casos no toquen las tasas, hay dos salidas: conservar una de las extendidas que cierran solo para este flujo, o crear en la versión nueva del diccionario un código propio sin símbolo. Queda anotado; la decisión operativa es la 20.

**P-C80b — Resuelta: no hace** **falta mover un estudio en curso a una versión nueva.** Quedó fuera de alcance a propósito, porque cambia reportes ya informados. Los estudios en curso conservan su versión, como dice R80.2.
