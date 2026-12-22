# C81 a C89 lo que quedó pendiente del editor y el simulador

Dec 22, 2026 · @Equipos

Nueve pedidos que recogen la deuda acumulada: requisitos ya especificados y aprobados en pedidos anteriores que quedaron marcados como pendientes y nunca se construyeron. No hay nada nuevo acá: cada uno cita el requisito original.

## De dónde sale esta lista

De la revisión de los 14 specs y de `docs/` del 22 de diciembre. Las tablas de criterios del repositorio registran 350 criterios de aceptación; 16 no están cumplidos. De esos 16, estos nueve son los que siguen teniendo sentido construir.

Cada pedido cita el requisito original. No se reinterpreta ni se agranda nada: si el texto de origen dejaba algo sin definir, queda como pregunta abierta en vez de resolverse por cuenta propia.

| Pedido | Requisito original | Qué es | Tamaño |
| --- | --- | --- | --- |
| C81 | R39.5 | Plantilla institucional en la exportación | Chico |
| C82 | R39.6 | Anexo de cambios en la exportación | Mediano |
| C83 | R40.5 | Duración estimada y avisos de fatiga | Mediano |
| C84 | R42.5 y R42.6 | Rotar órdenes y exportar el orden mostrado | Grande |
| C85 | R44.3 | Saber si se corrigió una precarga | Chico |
| C86 | R49.6 | Total por columna en una grilla | Chico |
| C87 | R53.5 | Prueba de punta a punta del ZIP | Mediano |
| C88 | R58.6 | Guardar el cuadro de la simulación | Chico |
| C89 | R59.8 | Comentar desde el link de prueba | Grande |

### Lo que quedó afuera, y por qué

Tres de los 16 ya tienen pedido propio y **no se repiten acá**, para no construir dos veces lo mismo:

- **R46.3, aviso de presencia** → es **C72** del documento C70 a C80.
- **R48.4, listas de uso frecuente** → lo absorbió **C73**, con el enfoque nuevo de guardar la lista desde la pregunta.

Y tres están descartados por decisión de Equipos, así que no son deuda: **C50 MaxDiff**, **R63.6** (lista de códecs parametrizable) y **R63.7** (rastro del códec por llamada). Y el 22 de diciembre se sumó a esa lista la transferencia de llamada, que en el primer borrador de este documento figuraba como C90.

Tampoco entran dos cosas que aparecieron en la revisión pero **no son desarrollo**: que C47 esté construido pero apagado en producción por falta de `INVOKE_CLAUDE_MODELO` y de la clave, y que la lista de números que nunca se discan tenga solo el 911. Las dos se resuelven configurando, no programando.

## C81 — Plantilla institucional en la exportación

**Requisito original, R39.5:** «Logo, tipografía y pie institucional, configurables desde administración.»

La exportación del cuestionario ya funciona; lo que sale no tiene identidad de Equipos.

### La plantilla, ya definida

P-C39 venía abierta desde C34 a C53 y era lo único que frenaba este pedido. **Equipos la contestó el 22 de diciembre y ya no bloquea nada.**

- **Logo:** el isotipo naranja con el logotipo «EQUIPOS CONSULTORES», entregado como PNG con fondo transparente, 450 por 149 píxeles. Para una exportación impresa conviene pedirle a diseño la versión vectorial, pero con este se puede empezar.
- **Tipografía y colores:** los que el sistema ya usa. No hay que incorporar fuentes nuevas ni licencias.
- **Pie:** solo el nombre, «Equipos Consultores». Sin dirección, sin teléfono y sin sitio web, para que no quede viejo.

### Requisitos

**R81.1 — Logo, tipografía y pie en el documento exportado.** El pie dice «Equipos Consultores» y nada más.

**R81.2 — Configurables desde administración**, no escritos en el código. Cambiar el pie o reemplazar el logo no puede necesitar un despliegue.

**R81.3 — Un cuestionario sin plantilla configurada se exporta igual**, con el formato actual. La plantilla mejora el documento; no es un requisito para obtenerlo.

### Criterios de aceptación

- Dada una plantilla cargada, cuando se exporta un cuestionario, entonces el documento sale con el logo, la tipografía y el pie de Equipos.
- Dado un despliegue sin plantilla cargada, cuando se exporta, entonces sale el documento de hoy, sin error.
- Dado un cambio del pie desde administración, cuando se exporta de nuevo, entonces el documento nuevo lo trae, sin desplegar nada.

## C82 — Anexo de cambios en la exportación

**Requisito original, R39.6:** «Con un parámetro `desde=<versión>`, el documento suma un anexo con lo que cambió, usando la comparación de C45.»

Sirve para mandarle a un cliente la versión nueva del cuestionario sin que tenga que leerla entera buscando qué se movió.

### Requisitos

**R82.1 — Un parámetro `desde=<versión>` en la exportación.** Sin él, el documento sale como hoy.

**R82.2 — El anexo usa la comparación de C45**, que ya está construida y probada. No se escribe una segunda forma de comparar versiones: si las dos difirieran, el cliente vería una cosa en pantalla y otra en el documento.

**R82.3 — El anexo va al final**, después del cuestionario, para que el documento se siga leyendo igual que siempre.

**R82.4 — Una versión que no existe se rechaza con un mensaje claro**, no con un anexo vacío.

### Criterios de aceptación

- Dada una versión publicada anterior, cuando se exporta con `desde`, entonces el documento trae el cuestionario y, al final, el anexo con lo que cambió.
- Dado el mismo par de versiones, cuando se comparan en pantalla con C45 y en el anexo, entonces dicen lo mismo.
- Dada una exportación sin `desde`, cuando se descarga, entonces no hay anexo y el documento es igual al de hoy.
- Dado un `desde` que no corresponde a ninguna versión, cuando se exporta, entonces se rechaza explicando cuál es el problema.

## C83 — Duración estimada y avisos de fatiga

**Requisito original, R40.5:** el informe de la simulación suma la duración estimada de cada recorrido, con su mediana y su percentil 90, calculada con «las palabras que lee el encuestador a 150 por minuto más 5 segundos por respuesta», con los dos valores ajustables en el informe. Suma también avisos de fatiga: «grillas de más de 10 filas, más de tres abiertas seguidas y recorridos de más de 20 minutos». Y, cuando el estudio ya tiene completas, pone al lado la duración real de la versión publicada para calibrar.

Es lo que permite contestar «cuánto dura» antes de salir a campo, que es la primera pregunta de cualquier cliente y hoy se responde a ojo.

### Requisitos

**R83.1 — Duración estimada por recorrido simulado**, con mediana y percentil 90 en el informe.

**R83.2 — El cálculo es el del requisito**: las palabras que lee el encuestador a 150 por minuto, más 5 segundos por respuesta.

**R83.3 — Los dos valores se ajustan en el informe**, sin reconstruir nada: quien lo mira prueba con 130 o con 170 y ve cómo se mueve.

**R83.4 — Avisos de fatiga**, los tres del requisito: grillas de más de diez filas, más de tres abiertas seguidas y recorridos de más de veinte minutos. Cada aviso dice dónde está el problema, no solo que existe.

**R83.5 — La duración real al lado, cuando la hay.** Si el estudio ya tiene completas de la versión publicada, el informe muestra la duración real junto a la estimada. Es lo que permite calibrar las 150 palabras y los 5 segundos con datos propios en vez de dejarlos en el valor de fábrica.

### Criterios de aceptación

- Dada una simulación, cuando termina, entonces el informe muestra mediana y percentil 90 de la duración estimada.
- Dado el informe, cuando se cambian las palabras por minuto, entonces las dos cifras se recalculan sin volver a simular.
- Dado un cuestionario con una grilla de doce filas, cuando se simula, entonces aparece el aviso y nombra esa grilla.
- Dado un estudio con completas de la versión publicada, cuando se simula, entonces el informe muestra la duración real al lado de la estimada.
- Dado un estudio sin completas, cuando se simula, entonces el informe no muestra duración real y no falla.

## C84 — Rotar órdenes y exportar el orden mostrado

Son dos requisitos que van juntos porque sirven a lo mismo: **medir y balancear el efecto orden**. Uno sin el otro queda a mitad de camino.

**R42.5:** «Un modo `rotar` que reparte los órdenes en forma cíclica entre los casos, para balancear el efecto orden.»

**R42.6:** «Una variable por cada elemento aleatorizado con el orden en que se mostró, para analizar el efecto orden.»

Hoy el orden se aleatoriza en forma reproducible a partir del id del caso. Eso garantiza que el mismo caso vea siempre lo mismo, pero no garantiza que los órdenes queden parejos entre casos: con pocos casos, una opción puede salir primera mucho más seguido que las demás. Rotar reparte en forma cíclica y resuelve eso por construcción.

### Cómo se llaman los dos modos

**C69 saca la palabra «rotar» del editor** y unifica todo en «aleatorizar», porque hoy «Rotar bloques» quiere decir aleatorizarlos. Si C84 introduce un modo llamado «rotar» que significa otra cosa —reparto cíclico— se vuelve a tener dos palabras confusas, al revés que antes.

**Equipos decidió: «Aleatorizar» para el modo de hoy y «Rotar» para el nuevo.** O sea que «rotar» vuelve al editor, pero con un significado distinto y bien acotado: ya no quiere decir «aleatorizar bloques» sino «repartir los órdenes en forma cíclica».

Por eso el orden de entrega importa: **C69 tiene que entrar antes que C84**. Si C84 llegara primero, el editor tendría «rotar» con los dos significados a la vez y nadie podría distinguirlos.

### Requisitos

**R84.1 — Un modo de orden rotativo**, alternativo al de hoy, que reparte los órdenes en forma cíclica entre los casos del estudio.

**R84.2 — Se elige por elemento aleatorizado**, no para todo el cuestionario: puede convenir rotar las opciones de una pregunta y dejar al azar el orden de las pantallas.

**R84.3 — Sigue siendo reproducible.** Un caso tiene que ver siempre el mismo orden, igual que hoy: si cambia entre dos aperturas, la entrevista deja de ser auditable.

**R84.4 — La exportación trae una variable por elemento aleatorizado** con el orden en que se mostró, cualquiera sea el modo. Sirve para analizar el efecto orden, que es para lo que se aleatoriza.

**R84.5 — En las dos implementaciones gemelas.** Por la regla 9, el modo nuevo va en `invoke/dominio/cuestionario.py` y en `web/js/motor.js`, con su caso en la batería compartida. Un orden distinto entre el navegador y el servidor hace que el servidor rechace completas válidas.

### Criterios de aceptación

- Dada una pregunta con orden rotativo y cien casos simulados, cuando se cuenta cuántas veces salió primera cada opción, entonces el reparto es parejo.
- Dado un caso cualquiera, cuando se abre dos veces, entonces ve el mismo orden las dos veces.
- Dada una entrevista completa, cuando se exporta, entonces hay una variable con el orden en que se mostró cada elemento aleatorizado.
- Dado el mismo caso, cuando lo recorren el motor del navegador y el del servidor, entonces los dos arman el mismo orden.

## C85 — Saber si se corrigió una precarga

**Requisito original, R44.3:** «La exportación suma, por pregunta precargada, si la respuesta final difiere del valor precargado.»

Una pregunta precargada llega con un valor que viene de la muestra. Si el encuestador lo corrige, eso es información sobre la calidad del marco, y hoy se pierde: en la exportación solo queda el valor final, sin señal de que hubo corrección.

### Requisitos

**R85.1 — Una marca por pregunta precargada** en la exportación, que dice si la respuesta final difiere del valor precargado.

**R85.2 — La comparación es sobre el valor, no sobre el texto.** Un valor que se reescribe igual no es una corrección.

**R85.3 — Una pregunta precargada que no se llegó a ver no es una corrección** ni lo contrario: queda distinguible de la que se vio y se dejó igual.

### Criterios de aceptación

- Dada una pregunta precargada que el encuestador cambió, cuando se exporta, entonces la marca dice que se corrigió.
- Dada una que se vio y se dejó como venía, cuando se exporta, entonces la marca dice que no se corrigió.
- Dada una que quedó oculta por una condición, cuando se exporta, entonces se distingue de las dos anteriores.

## C86 — Total por columna en una grilla

**Requisito original, R49.6:** «Una columna numérica suma `total` opcional: la columna tiene que sumar ese valor, con el total parcial a la vista, como la suma constante de R43.3.»

Es el caso de repartir cien puntos entre varias filas, o declarar porcentajes que tienen que cerrar. Hoy la suma constante existe en una pregunta suelta (R43.3, construida) pero no en una columna de grilla.

### Requisitos

**R86.1 — Una columna numérica acepta un `total` opcional.** Sin él, la columna se comporta como hoy.

**R86.2 — El total parcial está a la vista** mientras se carga, para que el encuestador sepa cuánto le falta sin hacer la cuenta.

**R86.3 — La validación es la misma que la suma constante de R43.3**, que ya está construida y probada. No se escribe una segunda.

**R86.4 — Solo cuentan las filas visibles.** Si una condición oculta una fila, no entra en la suma: exigir un total que incluye filas que nadie ve deja la grilla imposible de completar.

### Criterios de aceptación

- Dada una columna con `total` 100, cuando las filas suman 90, entonces no se puede avanzar y el total parcial muestra 90.
- Dada esa misma columna, cuando suman 100, entonces se avanza.
- Dada una fila oculta por una condición, cuando se calcula el total, entonces esa fila no se cuenta.
- Dada una columna sin `total`, cuando se carga, entonces se comporta igual que antes de este cambio.

## C87 — Prueba de punta a punta del ZIP

**Requisito original, R53.5:** «Un test que arme un ZIP contra un emulador de Cloud Storage y lo vuelva a abrir para verificar que es un archivo válido. Es lo único que hubiera agarrado esto antes de desplegarlo.»

### Ese «esto» ya volvió a pasar

El requisito se escribió después de que la descarga de grabaciones fallara en producción: el escritor del bucket rechaza `flush()`, y `zipfile` lo llama al cerrar, así que el trabajo terminaba con código cero y dejaba un ZIP roto. Nadie se enteró hasta que un supervisor pidió una descarga y quedó «en cola».

Los tests que hay prueban el armado contra el sistema de archivos, donde `flush()` existe. Por eso pasaron.

Es el único de los diez que **no agrega funcionalidad y aun así lo pondría primero**: es barato, y es el que evita repetir una falla que ya costó un día.

### Requisitos

**R87.1 — Una prueba que arma el ZIP contra un emulador de Cloud Storage**, no contra el disco.

**R87.2 — Y lo vuelve a abrir.** Que el trabajo no falle no alcanza: la prueba tiene que leer el archivo resultante y verificar que es un ZIP válido con el contenido esperado.

**R87.3 — Corre en CI**, sin credenciales de GCP ni red.

**R87.4 — Falla con el código anterior.** Antes de darla por buena, hay que verificar que con la versión sin corregir la prueba se pone en rojo. Una prueba que pasa con el defecto presente no sirve de nada.

### Criterios de aceptación

- Dado el código actual, cuando corre la prueba, entonces pasa.
- Dado el código anterior a la corrección, cuando corre la prueba, entonces falla.
- Dado CI sin credenciales de GCP, cuando corre la batería, entonces la prueba corre igual.

## C88 — Guardar el cuadro de la simulación

**Requisito original, R58.6:** «El último cuadro usado queda guardado con el borrador, para no cargarlo de nuevo en cada simulación.»

Está cumplido a medias: el cuadro dura **la sesión del editor**. Se cierra la pestaña y hay que cargarlo otra vez. Como simular es algo que se hace muchas veces seguidas mientras se arma el cuestionario, eso se paga varias veces por día.

### Requisitos

**R88.1 — El cuadro queda guardado con el borrador**, no con la sesión. Al volver a abrir el cuestionario, aunque sea otro día u otra computadora, el cuadro sigue ahí.

**R88.2 — Se puede reemplazar y se puede borrar.** Quedar pegado a un cuadro viejo sin forma de sacarlo es peor que cargarlo de nuevo.

**R88.3 — Viaja con el borrador en C79.** Si C79 ya está hecho, el cuadro se guarda cuando se guarda el borrador, no por separado: dos mecanismos de guardado en la misma pantalla se desincronizan.

### Criterios de aceptación

- Dado un cuadro cargado y el borrador guardado, cuando se cierra el navegador y se vuelve a abrir el cuestionario, entonces el cuadro sigue cargado.
- Dado ese cuadro, cuando se carga otro, entonces reemplaza al anterior.
- Dado un cuestionario sin cuadro, cuando se abre la simulación, entonces se comporta como hoy.

## C89 — Comentar desde el link de prueba

**Requisito original, R59.8:** «Quien prueba deja un comentario en una pregunta, que aparece en los comentarios del borrador de C45 con el nombre del link como autor.» El propio requisito dice cómo entra sin rehacer nada: `invoke.comentario_cuestionario` ya identifica el elemento comentado; «habría que sumarle el link de origen y la revisión del borrador».

Hoy quien prueba el cuestionario por el link tiene que anotar aparte y mandarlo por otro canal, y después alguien lo transcribe al editor. Ahí se pierden observaciones.

### Requisitos

**R89.1 — Comentar sobre una pregunta desde el recorrido del link.**

**R89.2 — El comentario aparece en los del borrador**, en el mismo lugar donde ya se leen los de C45, no en una bandeja aparte.

**R89.3 — El autor es el nombre del link.** Quien prueba no tiene usuario de INVOKE y no se le va a pedir uno. Equipos confirmó que **con eso alcanza**: no hace falta filtrarlos ni marcarlos aparte de los comentarios internos.

**R89.4 — Queda registrada la revisión del borrador** sobre la que se comentó. Un comentario sobre una versión que ya cambió se tiene que poder distinguir de uno sobre la actual.

**R89.5 — La ruta es pública y hay que tratarla como tal.** Recibe el token en cada pedido, como las demás de C59, y el volumen queda acotado por el tope de entrevistas del link. Un comentario no puede crear ni modificar nada fuera de la tabla de comentarios.

### Criterios de aceptación

- Dado alguien recorriendo el cuestionario por un link, cuando comenta una pregunta, entonces el comentario aparece en el editor sobre esa pregunta.
- Dado ese comentario, cuando se mira el autor, entonces dice el nombre del link.
- Dado un comentario hecho sobre una revisión anterior, cuando se lo lee después de guardar cambios, entonces se distingue de los de la revisión actual.
- Dado un token inválido, vencido o revocado, cuando se intenta comentar, entonces se rechaza con el mismo mensaje que ya usan las otras rutas del link.

## Descartado: transferencia de llamada

Estaba en el primer borrador como C90, a partir de P-07. **Equipos lo descartó el 22 de diciembre**, así que no se implementa.

Queda una sola cosa chica, que conviene meter en cualquiera de los otros pedidos: la estación hoy **acepta `transferir` como tipo de comando válido** y `ari` lo rechaza con «comando no soportado». Como no hay botón nunca se dispara, pero la puerta queda abierta a un comando que se encola para morir. Conviene que la estación deje de aceptarlo.

## Despliegue

| Pedido | Base | Functions | Hosting |
| --- | --- | --- | --- |
| C81 | configuración de la plantilla | exportación | administración |
| C82 | — | exportación con `desde` | — |
| C83 | — | simulador | informe de simulación |
| C84 | — | motor y exportación | motor y editor |
| C85 | — | exportación | — |
| C86 | — | motor | motor y editor |
| C87 | — | — | — |
| C88 | el cuadro con el borrador | guardado del borrador | simulación |
| C89 | dos columnas en `comentario_cuestionario` | rutas públicas del link | página del link y editor |

**C87 no despliega nada.** Es una prueba. Por eso lo pondría primero: entra en cualquier PR, no tiene riesgo y cierra un agujero que ya nos mordió.

**Cuidado con el núcleo compartido, otra vez.** C84 y C86 tocan el motor en `invoke/dominio/cuestionario.py`, que viaja en las imágenes de Cloud Run que empaquetan `invoke/`, no solo en Functions. La guía tiene que decir cuáles reconstruir: un motor desparejo entre el navegador y el servidor hace que se rechacen entrevistas válidas.

**Entrega: un solo PR**, como se hizo con C64 a C69. Una guía de despliegue y una ventana para los nueve.

**Pero el orden interno importa en un caso: C69 tiene que estar antes que C84**, porque C84 reusa la palabra «rotar» que C69 libera. Si C69 todavía no se desplegó cuando entre este paquete, C84 se implementa igual pero no se publica hasta que C69 esté.

Dentro del PR, lo primero que pondría a andar es C87: no agrega funcionalidad, no despliega nada y cierra el agujero que dejó pasar el ZIP roto.

**No corta llamadas**, salvo el reinicio de los servicios de Cloud Run que exijan C84 y C86.

**Regla 14.** Guía propia en `docs/`, sumada a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py`, y enlazada desde `docs/despliegue.md`. Si se entregan en varios PR, una guía por entrega.

**Costo.** Los requisitos de origen dicen «costo cero» en casi todos: corren en las Functions y el Hosting que ya existen. Lo único nuevo es el logo de C81 en el bucket, que es despreciable, y las dos tablas de C89, acotadas por el tope de entrevistas de cada link.

## Decisiones tomadas

Este documento **no deja preguntas abiertas**: todo lo que hacía falta decidir se resolvió con Equipos el 22 de diciembre, antes de cerrarlo.

| Venía de | Qué se decidió |
| --- | --- |
| P-C39, abierta desde C34 a C53 | La plantilla: logo entregado, tipografía y colores los actuales, pie solo con «Equipos Consultores». C81 se destraba |
| P-C84 | Los modos se llaman «Aleatorizar» y «Rotar», y C69 entra antes que C84 |
| P-C85 | Corregir una precarga se mide sobre el valor, no sobre lo tecleado. Queda en R85.2 |
| P-C89 | El nombre del link como autor alcanza: sin filtro ni marca aparte |
| P-C90 | La transferencia de llamada se descarta |
| Entrega | Un solo PR para los nueve |
