# INVOKE 2 — C34 a C53: lo que le falta al editor de cuestionarios

Dec 15, 2026 · @Equipos

Encargo para Claude Code. Diecinueve mejoras del editor y del motor de cuestionarios, numeradas a continuación de C33, que salen de comparar INVOKE 2 con Alchemer, y un defecto de las descargas de grabaciones que se suma como C53. Verificado en `788a51f`: la última migración es la `0026` y el esquema del cuestionario está en `formato: 1`. **Queda afuera el multi-idioma**, por decisión de Equipos. Lo propio de encuestas web autoadministradas también queda afuera, porque supone un canal que INVOKE 2 no tiene. La tabla «Cobertura de Alchemer», al final, ubica cada tipo de pregunta, regla de lógica y acción de Alchemer: ya está, va en un punto de este encargo o queda afuera.

## El pedido

El editor ya hace lo central: árbol de bloques, pantallas y preguntas, armador único de condiciones (C14), referencias que no se escriben mal (C13), vista previa con el mismo motor, versiones inmutables e importación y exportación del JSON. Lo que falta cae en cuatro grupos:

- **El editor pierde datos.** Al pulsar Aplicar en una pregunta se borran en silencio los filtros y saltos por opción y los atributos de las filas de grilla, aunque el motor los ejecuta (C34). Y al revés: después de volver atrás, las respuestas de pantallas que quedaron fuera del recorrido siguen en la base y en la exportación (C52).
- **Mantener un cuestionario largo exige JSON a mano.** No se puede mover, duplicar, deshacer, renombrar una variable sin romper sus referencias, ni reusar preguntas de otro estudio, y los textos no admiten negrita ni subrayado (C35, C41, C46, C51).
- **Hay diseños habituales de CATI que no se pueden expresar.** Listas que dependen de una respuesta anterior, preguntas repetidas por cada marca, avisos que el encuestador confirma, rotaciones y versiones A/B, grilla de respuesta múltiple, ranking, datos precargados, listas largas con búsqueda y en cascada, tablas con columnas de distinto tipo y MaxDiff (C36 a C38, C42 a C44, C48 a C50).
- **No hay cómo revisar y probar antes del campo.** No sale un documento para que el cliente apruebe, no hay datos de prueba generados ni una duración estimada, y no se ve qué cambió entre versiones (C39, C40, C45).

### Objetivos

1. Que **nada de lo que el motor ejecuta se pierda al editar**, y que un test lo garantice.
2. Que un cuestionario de 60 preguntas se arme y se mantenga **sin tocar el JSON**.
3. Que los diseños de la lista de arriba se puedan expresar, ejecutar igual en el navegador y en el servidor, y exportar con nombres de variable estables.
4. Que el cliente apruebe y el equipo pruebe el cuestionario **antes de publicarlo**.

### No-objetivos

- **Multi-idioma.** Decisión de Equipos.
- **JavaScript libre en el cuestionario.** La regla 9 lo prohíbe; la acción de JavaScript de Alchemer no se replica.
- **Edición colaborativa en tiempo real.** Alcanza con que dos personas no se pisen sin aviso (C46).
- **Modificar una versión publicada.** Sigue siendo inmutable.
- **Respuestas de prueba dentro del estudio real**, como hace Alchemer. Los datos simulados de C40 no tocan `invoke.evento` ni las respuestas.
- **Implementar el canal web.** Equipos decidió dejarlo afuera, con todo lo que solo sirve en una encuesta web autoadministrada.

### Historias de usuario

**Investigador**

- Como investigador, quiero filtrar o saltar desde una opción y que el filtro siga ahí después de corregir el texto de esa opción.
- Como investigador, quiero mover una pregunta a otra pantalla y renombrar su variable sin romper las condiciones que la usan.
- Como investigador, quiero que la pregunta de satisfacción muestre solo las marcas que la persona dijo conocer, y que se repita para cada una.
- Como investigador, quiero traer el bloque sociodemográfico de otro estudio en vez de cargarlo de nuevo.
- Como investigador, quiero mandarle al cliente el cuestionario en Word, con los filtros escritos en castellano, para que lo apruebe.
- Como investigador, quiero correr 1.000 entrevistas simuladas antes de publicar y ver qué pantallas nunca se alcanzan.

**Encuestador**

- Como encuestador, quiero que el sistema me avise de una respuesta rara, como una edad de 97, y me deje confirmarla y seguir.
- Como encuestador, quiero ver precargado el dato que ya tenemos del caso y solo confirmarlo o corregirlo.

**Coordinación de campo**

- Como coordinadora, quiero saber qué cambió entre la versión 3 y la 4 antes de publicarla, para avisarle a la sala.

## C34 — El editor conserva lo que no muestra

### Qué pasa hoy

El esquema define opciones y filas de grilla con el mismo tipo (`$defs/opcion`): `codigo`, `texto`, `otro`, `exclusiva`, `fija`, `mostrar_si` e `ir_a`. El motor ejecuta los siete: filtra opciones y filas por `mostrar_si` y aplica el `ir_a` de una opción simple antes que las reglas de flujo de la pantalla (`Motor.siguiente` en `web/js/motor.js`).

El editor, en cambio, al pulsar **Aplicar** en una pregunta (`web/js/editor.js`, líneas 346 a 352):

- rearma `q.opciones` con solo `codigo`, `texto`, `otro`, `exclusiva` y `fija`, y
- rearma `q.filas` desde un cuadro de texto `codigo: texto`, sin ningún otro atributo.

El resultado: un `mostrar_si` o un `ir_a` por opción cargado por JSON **desaparece en silencio** la primera vez que alguien corrige un texto. En las filas se pierden además `otro`, `fija` y `mostrar_si`. No hay error, no hay aviso, y el cuestionario publicado deja de filtrar.

### Decisión

Es un defecto y va primero, solo, porque todo lo demás de este encargo edita preguntas.

### Requisitos

**P0**

**R34.1 — Aplicar no borra.** Aplicar parte del objeto que ya existe y pisa solo los campos que la pantalla muestra. Cualquier atributo que el editor no conoce queda como estaba.

- [ ] Dada una opción con `mostrar_si` e `ir_a` importada por JSON, cuando se cambia su texto y se pulsa Aplicar, el JSON guardado conserva los dos.
- [ ] Lo mismo para pantallas y bloques, aunque hoy no pierdan nada: la regla es una sola.

**R34.2 — Las filas de grilla se editan como filas.** El cuadro de texto se reemplaza por el mismo editor de filas que usan las opciones: código, texto, otro, fija y las acciones de R34.3. Las referencias de C13 siguen disponibles en cada fila.

**R34.3 — Condición por opción y por fila.** Cada opción y cada fila tiene una acción **Condición** que abre el armador de C14 para su `mostrar_si`. La fila muestra un indicador cuando tiene condición, y al pasar sobre él, la lectura en castellano.

**R34.4 — Salto por opción.** En una pregunta simple, cada opción tiene **Saltar a**, con un selector de pantallas. El panel de la pantalla dice, junto a sus reglas de flujo, que un salto por opción se aplica antes que ellas, porque así lo hace el motor.

- [ ] El salto elegido funciona en la vista previa y en el puesto.
- [ ] Un salto a una pantalla que no existe sigue sin poder guardarse, como hoy.

**R34.5 — Test de ida y vuelta.** Para cada cuestionario de `tests/compartidos/`, un test carga el documento en el editor, pulsa Aplicar en cada bloque, pantalla y pregunta sin tocar nada, y verifica que el JSON resultante es **idéntico** al original. Es la red que impide que este defecto vuelva con cada campo nuevo que agregue este encargo.

### Costo

Cero. Es solo `web/js/editor.js` y sus tests.

## C35 — Mover, duplicar, deshacer y renombrar

### Qué pasa hoy

El editor agrega y borra. Para cambiar el orden de dos preguntas, pasar una pregunta a otra pantalla o copiar una pantalla, hay que exportar el JSON, editarlo a mano e importarlo. Cambiar el id de una pregunta rompe cada condición, flujo, validación y texto que la cita; C13 lo detecta al guardar, pero no lo arregla.

### Requisitos

**P0**

**R35.1 — Reordenar y mover.** Bloques, pantallas, preguntas, opciones y filas se reordenan dentro de su contenedor arrastrando o con ↑ y ↓. Una pregunta se puede mover a otra pantalla y una pantalla a otro bloque.

**R35.2 — Duplicar.** Pregunta, pantalla y bloque tienen **Duplicar**. La copia recibe ids nuevos y únicos (el siguiente libre: `P5` pasa a `P5_2`), y las referencias que apuntan **dentro** de lo duplicado se reescriben hacia la copia; las que apuntan afuera quedan como están.

- [ ] Duplicar una pantalla con una validación que cruza dos de sus preguntas produce una pantalla cuya validación cruza las dos preguntas copiadas.

**R35.3 — Deshacer y rehacer.** Ctrl+Z y Ctrl+Shift+Z, con al menos 50 pasos, dentro de la sesión del editor. Cubre toda operación que cambie el documento: Aplicar, mover, duplicar, borrar, importar.

**R35.4 — Renombrar una variable.** Cambiar el id de una pregunta o de una pantalla actualiza todas sus referencias en el documento: condiciones, flujos, validaciones, `ir_a`, fórmulas y textos (`{P1}`, `{P1.texto}`, `{P1.otro}`, `{G.a}`).

- [ ] Solo en un borrador.
- [ ] Si una cuota del estudio usa la variable, el servidor lo devuelve al guardar y el editor lo avisa: las cuotas viven en `invoke.cuota`, fuera del documento, y no se reescriben solas.
- [ ] Si la variable existe en una versión ya publicada con respuestas, el editor avisa que la columna de la exportación cambia de nombre entre versiones.

**R35.5 — Borrar con referencias.** Borrar una pregunta o una pantalla que alguien cita muestra la lista de quién la cita y pide confirmación.

**P1**

**R35.6 — Referencias hacia adelante.** Guardar avisa, sin bloquear, cuando una condición usa una respuesta que en el orden del cuestionario todavía no se preguntó. Es el error típico después de mover algo.

### Costo

Cero. Editor y validación del servidor.

## C36 — Validación blanda

### Qué pasa hoy

Las validaciones de pantalla (`validaciones: [{si, error}]`) siempre bloquean. No hay forma de decir «esto es raro, confirmalo» y seguir, que en CATI es lo habitual para edades extremas, cantidades atípicas o inconsistencias leves.

### Requisitos

**P0**

**R36.1 — Tipo de validación.** Cada validación suma `"tipo": "bloquea" | "aviso"`, con `bloquea` por defecto, de modo que los cuestionarios existentes no cambian. El cambio va en el esquema, en los dos motores y con casos nuevos en la batería compartida (regla 9).

**R36.2 — En el puesto.** Un aviso muestra su mensaje con dos botones: **Corregir** y **Confirmar y seguir**. Confirmar deja un evento `aviso_confirmado` con el encuestador, la validación y las respuestas que la dispararon (regla 2). Volver atrás y cambiar la respuesta lo vuelve a evaluar.

**R36.3 — En el editor.** El panel de validaciones tiene, por cada una, el selector Bloquea o Aviso.

- [ ] Dada una validación de aviso «EDAD > 90», cuando el encuestador carga 97, ve el aviso, confirma y pasa a la pantalla siguiente; el evento queda registrado.
- [ ] Una validación sin `tipo` sigue bloqueando.

**P1**

**R36.4 — Avisos confirmados en la exportación.** Una columna opcional con la cantidad de avisos confirmados por caso y una hoja con el detalle, para control de calidad.

### Costo

Cero.

## C37 — Opciones y filas que vienen de otra pregunta

### Qué pasa hoy

No se puede decir «las opciones de P5 son las marcas que eligió en P4». La única forma es copiar las opciones de P4 en P5 y ponerle a cada una un `mostrar_si` «P4 contiene k», a mano y una por una. Con 20 marcas son 20 condiciones, y cualquier cambio en P4 obliga a repetirlo. Además, hasta que se arregle C34, esas condiciones se pierden al editar.

### Decisión

Se declara el origen en vez de copiar: el motor arma la lista en el momento. Los códigos se conservan, para que P4 y P5 se crucen sin recodificar.

### Requisitos

**P0**

**R37.1 — Opciones desde otra pregunta.** Una pregunta simple o múltiple suma `opciones_desde: {pregunta, tomar}`, con `tomar` en `elegidas`, `no_elegidas` o `todas`. Las opciones son las de la pregunta de origen, con su código, su texto y sus marcas `exclusiva` y `fija`. La pregunta puede sumar opciones propias, que van al final, como «Ninguna» o «Ns/Nc».

**R37.2 — Filas desde otra pregunta.** Lo mismo para las filas de una grilla, con `filas_desde`. Es el caso típico de «satisfacción con cada marca que conoce».

**R37.3 — Reglas del motor.** En los dos motores y con casos en la batería compartida (regla 9):

- Si la lista queda vacía, la pregunta no se muestra; si la pantalla queda sin preguntas, se saltea, igual que hoy con `mostrar_si`.
- La opción «otro» de origen se muestra con lo que se especificó: «Otro: Marca Z».
- `aleatorizar_opciones` baraja la lista heredada con la semilla del caso, como hoy.
- El origen tiene que ser una pregunta simple o múltiple anterior en el orden del cuestionario.

**R37.4 — En el editor.** El panel de opciones de la pregunta elige entre «Propias» y «De otra pregunta». En el segundo caso muestra el selector de pregunta, el selector de qué tomar y la lista heredada en solo lectura, debajo de las opciones propias.

**R37.5 — Validación al guardar.** Error si el origen no existe, no es anterior o no es simple o múltiple, y si un código propio choca con uno heredado.

**R37.6 — Exportación.** `invoke/servicios/exportacion.py` resuelve `opciones_desde` y `filas_desde` antes de armar las variables: una múltiple heredada exporta `P5_k` por cada código del origen, con su etiqueta, igual que si las opciones estuvieran copiadas.

- [ ] Dado P4 múltiple con 1, 3 y 5 elegidas, P5 con `tomar: elegidas` muestra esas tres y las propias.
- [ ] Dado P4 sin respuesta, P5 no se muestra y la entrevista sigue.
- [ ] La exportación de un estudio con `opciones_desde` tiene las mismas columnas que la del mismo cuestionario con las opciones copiadas.

**P1**

**R37.7 — Opciones desde varias preguntas.** `opciones_desde` acepta también una lista de orígenes, cada uno con su `tomar`. Las opciones se unen por código y sin repetir, en el orden de los orígenes. Es el caso de «marcas que conoce» armado con la mención espontánea más la guiada.

- [ ] Si un código aparece en dos orígenes con textos distintos, gana el del primero y el guardado lo avisa.
- [ ] Casos de unión en la batería compartida, en los dos motores.

### Costo

Cero.

## C38 — Repetir un bloque por cada respuesta

### Qué pasa hoy

Para preguntar lo mismo por cada marca conocida hay que duplicar las pantallas tantas veces como marcas haya y filtrar cada copia. No hay repetición.

### Decisión

La unidad que se repite es el **bloque**, que ya agrupa pantallas y es lo que un investigador piensa como «la batería por marca». Es el cambio más grande del encargo: toca el esquema, los dos motores, el almacenamiento de respuestas, las cuotas y la exportación.

### Requisitos

**P0**

**R38.1 — El bloque que se repite.** Un bloque suma `repetir: {por, tomar}` con la misma semántica que C37 (`por` es una pregunta simple o múltiple anterior), o `repetir: {veces}` con un número o una expresión. Dentro del bloque hay dos referencias nuevas, `{iter.codigo}` e `{iter.texto}`, y un operando nuevo para condiciones, `{"iter": "codigo"}`.

**R38.2 — Nombres de variable.** Cada pregunta dentro del bloque guarda una respuesta por vuelta, con el código de la vuelta entre corchetes: `P6[3]`. En la exportación pasa a `P6_3`, a través de `_nombre_spss`, con la etiqueta «P6 — Marca C». El nombre tiene que no chocar con las formas que ya existen (`G.a`, `P_1`, `P1.otro`); la convención final es la pregunta abierta P-C38.

**R38.3 — Reglas del motor.** En los dos motores y con casos en la batería compartida:

- Las vueltas siguen el orden del origen, o el barajado si el bloque tiene `aleatorizar`.
- **Atrás** recorre las vueltas hacia atrás sin perder respuestas.
- Un `ir_a` dentro del bloque solo puede ir a pantallas del mismo bloque y queda dentro de la vuelta; `fin` termina la entrevista como siempre.
- Si el origen queda vacío, el bloque no se muestra.
- Si la respuesta de origen cambia después de haber recorrido vueltas, las respuestas de las vueltas que ya no corresponden quedan fuera de las vigentes.

**R38.4 — Referencias desde afuera.** Después del bloque, `{P6[3]}` y las condiciones sobre `P6[3]` funcionan como cualquier variable, y el armador las lista.

**R38.5 — Cuotas.** El evaluador SQL de C14 acepta variables con corchetes. Una cuota sobre `P6[3]` cuenta igual que sobre cualquier pregunta.

**R38.6 — En el editor.** El panel del bloque tiene «Repetir por cada…», con el selector de pregunta y de qué tomar. La vista previa muestra las vueltas con un rótulo «Marca C (2 de 3)».

- [ ] Dado P4 con 2 y 5 elegidas, el bloque se recorre dos veces y quedan `P6[2]` y `P6[5]`.
- [ ] La exportación a SPSS tiene `P6_2` y `P6_5` con sus etiquetas.
- [ ] Volver a P4 y desmarcar el 5 deja `P6[5]` fuera de las respuestas vigentes y de la exportación.

**P2**

- Repeticiones anidadas: un bloque que se repite dentro de otro.

### Riesgo

Es la parte más propensa a que las dos implementaciones del motor se separen. Por eso la batería compartida tiene que cubrir, como mínimo, vueltas vacías, Atrás entre vueltas, cambio de origen a mitad de camino y aleatorización de vueltas. Todo cuestionario existente de `tests/compartidos/` tiene que dar exactamente el mismo recorrido que antes.

### Costo

Cero de infraestructura.

## C39 — El cuestionario en Word y PDF, con su lógica

### Qué pasa hoy

La única salida del cuestionario es el JSON. Para que un cliente lo apruebe o para capacitar a la sala, alguien lo vuelve a escribir en Word, y esa copia deja de coincidir con lo publicado en cuanto hay un cambio.

### Requisitos

**P0**

**R39.1 — El documento.** `GET /api/cuestionarios/{id}/documento?formato=docx|html` (investigador, administrador) genera el documento de una versión, borrador o publicada. Contiene:

- Portada: estudio, versión, fecha de publicación o la marca **BORRADOR**.
- Por bloque y pantalla: speech, preguntas con su variable y su tipo, opciones y filas con código y texto, marcas otro, exclusiva y fija, rangos, patrones y obligatoriedad.
- La lógica en castellano: «Mostrar solo si», saltos por opción, reglas de flujo, validaciones (indicando si bloquean o avisan), aleatorizaciones, opciones heredadas (C37) y repeticiones (C38).
- Las referencias `{guia.x}` como la etiqueta de la propiedad entre corchetes, igual que en la vista previa.

**R39.2 — Una sola lectura en castellano.** La lectura de condiciones hoy vive en el armador, en JavaScript. Para generarla en el servidor se porta a `invoke/dominio/lectura.py`, con casos en la batería compartida que verifiquen que las dos producen **el mismo texto**. No es una tercera implementación del lenguaje, porque no evalúa, pero si diverge el cliente aprueba una cosa y el puesto ejecuta otra.

**R39.3 — PDF.** El formato `html` es una página lista para imprimir; el editor tiene **Descargar PDF**, que la abre y usa la impresión del navegador. Así no hace falta un conversor en el servidor.

**R39.4 — Word.** El `docx` se arma con `python-docx`, que se agrega fijado a `requirements.txt`.

- [ ] El documento de un cuestionario de `tests/compartidos/` lista cada pregunta en el orden del cuestionario, y cada condición con el mismo texto que muestra el armador.
- [ ] Un borrador sale marcado como borrador en la portada y en el pie de cada página.

**P1**

**R39.5 — Plantilla de Equipos.** Logo, tipografía y pie institucional, configurables desde administración.

**R39.6 — Anexo de cambios.** Con un parámetro `desde=<versión>`, el documento suma un anexo con lo que cambió, usando la comparación de C45.

### Costo

Cero de infraestructura: corre en las Cloud Functions que ya existen y tarda segundos por documento.

## C40 — Entrevistas simuladas antes de publicar

### Qué pasa hoy

La vista previa recorre el cuestionario de a una entrevista, a mano. No hay forma de saber si hay pantallas a las que nunca se llega, flujos que terminan antes de tiempo o validaciones que no se pueden cumplir, ni de ver cómo sale la exportación sin datos reales. El motor ya sabe recorrer sin interfaz (`Motor.recorrer`, en las dos implementaciones).

### Requisitos

**P0**

**R40.1 — El simulador.** En el editor, **Simular** corre N entrevistas (entre 10 y 5.000) con respuestas al azar válidas para cada tipo: dentro de rango, respetando `exclusiva`, mínimos y máximos de respuestas y patrones. Usa una semilla visible, para poder repetir una corrida. Corre en el navegador, con `motor.js`, sin escribir nada en la base.

**R40.2 — El informe de la simulación.**

| Qué muestra | Para qué |
| --- | --- |
| Pantallas nunca alcanzadas | Saltos o filtros mal armados |
| Fin por disposición, en porcentaje | Filtros que cortan de más |
| Validaciones que más bloquean | Validaciones imposibles o demasiado estrictas |
| Largo medio, mínimo y máximo, en preguntas | Estimar la duración |
| Errores del motor | Expresiones que fallan con ciertas respuestas |

**R40.3 — Exportación de la simulación.** `POST /api/cuestionarios/{id}/simulacion` recibe N, la semilla y el formato, corre la simulación con `cuestionario.py` y devuelve un archivo con **las mismas columnas que la exportación real**, generado con las funciones de `exportacion.py`. No escribe en `invoke.evento` ni en las respuestas; el archivo lleva `SIMULADO` en el nombre y en una columna.

- [ ] Una simulación con la misma semilla da el mismo informe en el navegador y el mismo archivo en el servidor.
- [ ] Después de simular, no hay ninguna fila nueva en `invoke.evento`.

**P1**

**R40.4 — Respuestas fijadas.** Fijar algunas respuestas antes de simular, por ejemplo P1 = 1, para probar una rama.

**R40.5 — Duración estimada y diagnóstico.** El informe de la simulación suma la duración estimada de cada recorrido, con su mediana y su percentil 90. Se calcula con las palabras que lee el encuestador a 150 por minuto más 5 segundos por respuesta; los dos valores se ajustan en el informe. Suma también avisos de fatiga: grillas de más de 10 filas, más de tres abiertas seguidas y recorridos de más de 20 minutos.

- [ ] Cuando el estudio ya tiene completas, el informe pone al lado la duración real de la versión publicada, para calibrar los dos valores.

### Costo

Cero. La simulación en pantalla corre en el navegador; la exportación usa unos segundos de Cloud Functions.

## C41 — Reusar preguntas: copiar de otro estudio y librería

### Qué pasa hoy

El bloque sociodemográfico, el de nivel socioeconómico o el de cierre se cargan de nuevo en cada estudio, o se copian por JSON a mano y se resuelven a mano los ids repetidos.

### Decisión

Lo que se trae de otro lado se **copia**, no se vincula: cambiar la librería no cambia los cuestionarios que ya la usaron. Un cuestionario publicado no puede cambiar por algo que pasó en otro estudio.

### Requisitos

**P0**

**R41.1 — Copiar de otro estudio.** En el editor, **Traer de otro estudio** elige estudio, versión publicada y los bloques, pantallas o preguntas a copiar. Si un id choca, se renombra con la lógica de R35.4 y se reescriben las referencias internas. Las referencias a lo que no se copió se listan y quedan marcadas como rotas, para que C13 las detecte.

**R41.2 — La librería.** Una tabla nueva, `invoke.libreria_elemento`, con nombre, descripción, tipo (bloque, pantalla o pregunta), definición en `jsonb`, autor y fecha. Desde el editor, **Guardar en la librería** sobre un elemento e **Insertar desde la librería** con buscador. Investigador y administrador crean y editan; todos los que editan cuestionarios insertan. La migración nueva sigue la regla 4 y los GRANT van a `db/accesos_esperados.txt` (regla 5).

**R41.3 — Lo que la copia necesita.** Al insertar, el editor avisa de las propiedades de guía que el elemento usa y que no están activas en el catálogo, con la validación de C13.

- [ ] Traer el bloque sociodemográfico de otro estudio a un cuestionario que ya tiene `EDAD` deja la copia como `EDAD_2` y sus condiciones internas apuntan a `EDAD_2`.
- [ ] Cambiar un elemento de la librería no cambia ningún cuestionario que ya lo insertó.

**P1**

**R41.4 — Etiquetas.** Etiquetas libres en la librería («sociodemográficas», «NSE», «cierre») para filtrar.

**R41.5 — Piezas de fábrica.** La librería arranca cargada con lo que en Alchemer son tipos propios y en CATI es una simple o una grilla con otra presentación: NPS de 0 a 10 con sus anclas, acuerdo de 1 a 5, satisfacción de 1 a 5 y de 1 a 7, diferencial semántico (una grilla con «Caro … Barato» en cada fila), preguntas de correo y de teléfono con su `patron`, y un bloque de datos de contacto. Las escalas traen Ns/Nc como opción `fija` al final. Las piezas se editan como cualquier elemento de la librería.

### Costo

Cero. Unos kilobytes por elemento en la base que ya existe.

## C42 — Más aleatorización

### Qué pasa hoy

Se barajan las pantallas de un bloque, las opciones y las filas, con `mulberry32` y la semilla del caso, así que el orden se reproduce. No se puede rotar el orden de los bloques, barajar las preguntas de una pantalla, mostrar una parte al azar ni repartir la muestra entre dos versiones de una pregunta.

### Requisitos

Todo en el esquema, en los dos motores y con casos en la batería compartida (regla 9), con la misma semilla que ya se usa.

**P0**

**R42.1 — Rotar bloques.** El cuestionario suma `aleatorizar_bloques`: una lista de grupos de ids de bloque que se barajan entre sí; los bloques que no están en ningún grupo quedan en su lugar.

**R42.2 — Preguntas dentro de una pantalla.** La pantalla suma `aleatorizar` para barajar sus preguntas.

**R42.3 — Mostrar k de n.** El bloque suma `mostrar_al_azar: k`, que muestra k de sus pantallas; la pregunta suma `opciones_al_azar: k`, que muestra k de sus opciones, más las `fija`, que se muestran siempre.

**R42.4 — Versiones A/B.** El cuestionario suma `ramas: [{id, peso}]`. Cada caso cae en una rama de forma determinística según su semilla, y la rama es un operando nuevo de las condiciones, `{"rama": "A"}`, que se usa en «Mostrar solo si». La rama se exporta como la variable `_RAMA`.

- [ ] Con pesos 50 y 50 y 1.000 casos simulados (C40), cada rama recibe entre 45 % y 55 %.
- [ ] El mismo caso cae siempre en la misma rama, en el navegador y en el servidor.

**P1**

**R42.5 — Rotar en vez de barajar.** Un modo `rotar` que reparte los órdenes en forma cíclica entre los casos, para balancear el efecto orden.

**R42.6 — Orden mostrado en la exportación.** Una variable por cada elemento aleatorizado con el orden en que se mostró, para analizar el efecto orden.

### Costo

Cero.

## C43 — Grilla de respuesta múltiple, ranking y suma constante

### Qué pasa hoy

La grilla admite celdas `simple`, `numero` y `texto`: una respuesta por fila. El ranking se arma hoy con varias preguntas simples («primera mención», «segunda mención») y sin control de que no se repitan.

### Requisitos

Cada tipo nuevo va en el esquema, en los dos motores con la batería compartida, en el editor, en los operadores del armador y en la exportación.

**P0**

**R43.1 — Grilla múltiple.** `tipo_celda: "multiple"`: varias respuestas por fila. Se exporta como `G.a_k` (0 o 1) por fila y opción. En el armador, una fila de grilla múltiple tiene los operadores de una pregunta múltiple.

**R43.2 — Ranking.** Un tipo `ranking` con opciones y `posiciones: k`: se ordenan k de las opciones, sin repetir. Se guarda la lista ordenada y se exporta como `R_1` a `R_k`, cada una con el código que quedó en esa posición. En el armador: «está en la posición» y «está entre las primeras k». En el puesto, se carga eligiendo la opción para cada posición, que es como se hace por teléfono.

**P1**

**R43.3 — Suma constante.** Un tipo `suma` con ítems numéricos que tienen que sumar un total, por ejemplo 100 %. Se valida al pasar de pantalla, con el total parcial a la vista.

Ninguno de los tres tipos se puede usar en una cuota en este encargo: la base rechaza guardar una cuota que los use, como ya hace con los operadores fuera del subconjunto de C14.

### Costo

Cero.

## C44 — Respuestas precargadas

### Qué pasa hoy

Cuando la guía ya trae un dato del caso, como la ciudad o el rubro, la sala lo vuelve a preguntar desde cero o lo lee de la ficha y lo carga a mano.

### Requisitos

**P0**

**R44.1 — Precargar.** Una pregunta suma `precargar` con un operando: `{"guia": "clave"}` o `{"pregunta": "P1"}`. Al llegar a la pregunta, la respuesta aparece cargada y el encuestador la confirma o la cambia. En los dos motores, con la batería compartida.

**R44.2 — Validación.** Al guardar, error si el tipo del origen no es compatible con el de la pregunta (una categórica de la guía en una pregunta simple tiene que tener los mismos códigos que sus opciones).

- [ ] Dado un caso con `ciudad = mvd`, la pregunta de ciudad aparece con Montevideo elegida.
- [ ] Un caso sin el dato muestra la pregunta vacía, como hoy.

**P1**

**R44.3 — Saber si se corrigió.** La exportación suma, por pregunta precargada, si la respuesta final difiere del valor precargado.

### Costo

Cero.

## C45 — Comparar versiones y comentar

### Qué pasa hoy

Cada versión publicada queda guardada, pero no hay forma de ver qué cambió entre dos sin comparar el JSON a mano. Las observaciones de revisión van por correo o por chat, separadas del cuestionario.

### Requisitos

**P0**

**R45.1 — Comparar.** En el editor, **Comparar con…** elige otra versión del mismo estudio y muestra el árbol con lo agregado, lo quitado, lo movido y lo cambiado, y para lo cambiado, qué campo cambió, con el antes y el después. Las condiciones se comparan por su lectura en castellano (R39.2), no por su JSON.

- [ ] Cambiar una sola opción de texto entre la versión 3 y la 4 muestra exactamente ese cambio y nada más.

**P1**

**R45.2 — Comentarios en el borrador.** Investigadores y administradores dejan comentarios sobre una pregunta, pantalla o bloque del borrador, y los marcan como resueltos. Una tabla nueva, `invoke.comentario_cuestionario`, con el cuestionario, el id del elemento, el autor, el texto y si está resuelto. No son hechos de campo, así que no van a `invoke.evento`. Los comentarios de un borrador quedan visibles en la versión que se publica a partir de él, en solo lectura.

**P2**

- Revisión por el cliente sin cuenta en INVOKE 2, con un enlace de solo lectura.

### Costo

Cero.

## C46 — Dos personas editando el mismo borrador

### Qué pasa hoy

Por lo que muestra `invoke/servicios/cuestionarios.py`, `guardar` actualiza el último borrador del estudio sin comparar con lo que había cuando el editor lo cargó. Si dos personas tienen el mismo borrador abierto, **la última que guarda borra el trabajo de la otra sin aviso**. No se reprodujo en vivo; se deduce del código.

### Requisitos

**P0**

**R46.1 — Control optimista.** El borrador suma una columna `revision`, que aumenta en cada guardado. El editor manda la revisión que cargó; si no coincide con la actual, el servidor responde 409 con quién guardó y cuándo, y no guarda.

**R46.2 — Qué hace el editor ante el 409.** Ofrece tres caminos: ver la diferencia con lo que hay ahora (C45), recargar y perder lo propio, o descargar lo propio como JSON para no perderlo.

- [ ] Dos sesiones abren el mismo borrador; la primera guarda; la segunda recibe 409 y su trabajo sigue en pantalla.

**P1**

**R46.3 — Aviso de presencia.** «Ana también está editando este cuestionario», usando la presencia de Firebase, que la regla 1 permite para pintar presencia y nada más.

### Costo

Cero.

## C47 — Armar un borrador desde un Word

### Qué pasa hoy

El cuestionario casi siempre existe antes en Word, escrito por el investigador o enviado por el cliente, y se vuelve a cargar pregunta por pregunta en el editor.

### Decisión

Es la única parte del encargo con costo por uso y la única que manda contenido de un cliente a un tercero. Por eso es **P1 entera** y no se implementa hasta que Equipos conteste P-C47.

### Requisitos

**P1**

**R47.1 — Importar.** En el editor, **Armar desde Word** recibe un `.docx`. Una Cloud Function extrae el texto y le pide a la API de Claude un cuestionario que cumpla `schemas/cuestionario.schema.json`, usando salida estructurada contra ese esquema.

**R47.2 — Siempre a un borrador.** El resultado entra como borrador nuevo, pasa por `validar_definicion` y por la validación de referencias de C13 como cualquier otro, y nunca se publica solo. El editor muestra al lado lo que no pudo interpretar: filtros escritos de forma ambigua, preguntas sin opciones, saltos a pantallas que no encontró.

**R47.3 — Secretos y registro.** La clave de la API va en Secret Manager (regla 11). Cada importación deja un evento con quién la pidió, el estudio, el tamaño del documento y los tokens usados, para seguir el costo.

- [ ] Un Word de prueba de 40 preguntas con filtros escritos en castellano produce un borrador que pasa el esquema, con las preguntas en orden y los filtros armados o marcados como no interpretados.

### Costo

Por importación, para un cuestionario de unas 60 preguntas (del orden de 15.000 tokens de entrada, contando el esquema y las instrucciones, y 20.000 de salida):

| Modelo | Por importación | 10 importaciones al mes |
| --- | --- | --- |
| Claude Opus 5.5 (US$4 / US$20 por millón) | ≈ US$0,46 | ≈ US$5 |
| Claude Sonnet 5.5 (US$2 / US$10 por millón) | ≈ US$0,23 | ≈ US$2,50 |

Si la validación obliga a reintentar, el costo de esa importación sube hasta un 50 %. El cómputo de la Cloud Function y el secreto suman centavos al mes. Precios de lista de la API de Anthropic, a noviembre de 2026.

## C48 — Listas largas con búsqueda y en cascada

### Qué pasa hoy

Una pregunta simple muestra todas sus opciones y el encuestador las recorre con la vista. Con 19 departamentos alcanza; con las localidades del país, las ocupaciones o 300 marcas, no. El tipo `codigo` acepta un entero sin lista detrás, así que no valida que el código exista ni muestra su texto. Una lista que depende de otra respuesta, como departamento y después localidad, hoy solo se arma con un `mostrar_si` en cada opción, cientos de veces. Alchemer lo resuelve con el desplegable en cascada.

### Decisión

La lista sigue dentro de la definición, como cualquier opción, para que una versión publicada no cambie si alguien edita un catálogo. Lo nuevo es cómo se carga en el editor y cómo se busca en el puesto. Una lista de 2.000 opciones pesa unos 100 KB en el JSON de la versión, que `jsonb` y el navegador manejan sin problema.

### Requisitos

**P0**

**R48.1 — Buscar en la lista.** Una pregunta simple suma `buscar: true`. En el puesto, la lista se reemplaza por una caja que filtra mientras se escribe, por texto o por código, sin distinguir tildes ni mayúsculas, y muestra hasta 50 coincidencias. Con más de 30 opciones se activa sola; el investigador la puede apagar.

- [ ] «paysandu» encuentra «Paysandú» y «412» encuentra la opción de código 412.
- [ ] Con 2.000 opciones, cada tecla filtra en menos de 100 ms.

**R48.2 — En cascada.** Cada opción suma `padre`, un código, y la pregunta suma `cascada_de: "P3"`. Se muestran solo las opciones cuyo `padre` es la respuesta a P3. Equivale a un `mostrar_si` por opción, así que va en los dos motores y con casos en la batería compartida (regla 9). Si ninguna opción corresponde, la pregunta se saltea como si su condición fuera falsa.

- [ ] Error al guardar si `cascada_de` no es una pregunta simple anterior o si un `padre` no es un código de ella.
- [ ] Cambiar el departamento después de elegir la localidad deja la localidad sin responder si ya no corresponde.

**R48.3 — Cargar opciones en bloque.** En el editor, **Pegar opciones** acepta líneas `codigo;texto` o `codigo;texto;padre`, copiadas de Excel o de un CSV, e **Importar CSV** hace lo mismo desde un archivo. Antes de aplicar muestra cuántas se agregan, cuántas se reemplazan y qué líneas tienen error, como un código repetido o un padre que no existe. Sirve también para las filas de una grilla.

**P1**

**R48.4 — Listas de uso frecuente.** Las listas que Equipos usa seguido, como departamentos y localidades, se guardan en la librería de C41 y se insertan desde ahí. Cuáles son y de dónde salen es la pregunta P-C48.

La exportación no cambia: una lista larga sigue siendo una variable simple con sus etiquetas.

### Costo

Cero.

## C49 — Tablas con columnas de distinto tipo

### Qué pasa hoy

Una grilla tiene un solo `tipo_celda` y una respuesta por fila. No se puede preguntar, por cada integrante del hogar, la edad, el sexo y si trabaja en la misma tabla, ni el gasto por rubro y por mes. Alchemer lo resuelve con la tabla a medida, la grilla de desplegables y la grilla de cuadros de texto.

### Decisión

Un tipo nuevo, `tabla`, en lugar de estirar la grilla: la grilla queda como está y los cuestionarios existentes no cambian.

### Requisitos

**P0**

**R49.1 — El tipo.** `tipo: "tabla"` lleva `filas` y `columnas`. Las filas son como las de la grilla, incluido `filas_desde` de C37, o salen de `filas_veces` con un número o una expresión, igual que `repetir: {veces}` de C38. Cada columna tiene `id`, `texto` y `tipo` (`simple`, `multiple`, `numero`, `texto` o `fecha`), sus `opciones` si es categórica, y las mismas propiedades de validación que una pregunta de ese tipo.

**R49.2 — Variables.** Cada celda es la variable `T.fila.columna`, por ejemplo `T.3.edad`, y se exporta como `T_3_edad` con la etiqueta «T — Fila 3 — Edad». Una columna múltiple exporta `T_3_columna_k`. La convención final se decide junto con P-C38, porque es el mismo problema de nombres.

**R49.3 — Reglas del motor.** En los dos motores y con casos en la batería compartida:

- Validación por celda, con el mensaje de error de su columna.
- `mostrar_si` por fila y por columna.
- Cada celda es operando de condiciones y referencia de textos (`{T.3.edad}`), y el armador de C14 la lista.

**R49.4 — En el puesto.** La tabla se carga fila por fila con el teclado, con Tab entre celdas, porque por teléfono se pregunta así.

**R49.5 — En el editor.** Un panel de columnas con el mismo editor de opciones de R34.2 para cada columna categórica.

- [ ] El test de ida y vuelta de R34.5 cubre el tipo nuevo.

**P1**

**R49.6 — Total por columna.** Una columna numérica suma `total` opcional: la columna tiene que sumar ese valor, con el total parcial a la vista, como la suma constante de R43.3.

### Costo

Cero.

## C50 — MaxDiff por teléfono

### Qué pasa hoy

No existe. Alchemer lo tiene como tipo propio. Por teléfono es viable con listas cortas: se leen 4 o 5 ítems por tarea y se pregunta cuál es el más y cuál el menos importante.

### Decisión

Es **P2 entera** y se implementa solo si P-C50 dice que Equipos lo vende. El diseño de las tareas se genera al publicar y queda dentro de la versión, así los dos motores muestran lo mismo. INVOKE 2 no calcula utilidades: exporta los datos y el diseño para el software de análisis de Equipos.

### Requisitos

**P2**

**R50.1 — El tipo.** `tipo: "maxdiff"` lleva `items` (como opciones), `por_tarea` (de 3 a 6) y `tareas`. Al publicar, el servidor genera varias versiones del diseño, por ejemplo 10, cada una con sus tareas, y las guarda en la definición. Cada caso toma una versión según su semilla, como la rama de R42.4.

- [ ] En cada versión, la cantidad de veces que aparece cada ítem difiere en uno como máximo.
- [ ] Ningún ítem se repite dentro de una tarea.

**R50.2 — En el puesto.** Cada tarea es una pantalla con sus ítems y dos respuestas, el más y el menos. No pueden ser el mismo ítem.

**R50.3 — Exportación.** La variable `MD_VERSION` y, por tarea, `MD_t_mejor` y `MD_t_peor` con el código del ítem elegido. Aparte, un archivo con el diseño (versión, tarea e ítems mostrados), que es lo que pide el software de análisis.

### Costo

Cero en INVOKE 2. El análisis corre en la herramienta que Equipos ya use.

## C51 — Texto con formato

### Qué pasa hoy

Por lo que muestra el esquema, el speech, la pregunta, la ayuda, las opciones y las filas son texto plano. Alchemer tiene editor de texto enriquecido. En CATI sirve para que el encuestador vea qué enfatizar o qué no leer, como una palabra en negrita o «NO LEER».

### Requisitos

**P1**

**R51.1 — Marcas permitidas.** Negrita `**…**`, cursiva `*…*`, subrayado `__…__` y salto de línea, en el texto y la ayuda de pantallas, preguntas, opciones y filas. Nada más: ni enlaces, ni HTML, ni imágenes. El texto se escapa entero antes de aplicar las marcas, en el puesto y en el editor.

- [ ] Un texto con `<script>` se muestra tal cual, sin ejecutarse.
- [ ] Las referencias de C13 se reemplazan antes del formato y lo que traen se escapa: una respuesta abierta con asteriscos no se vuelve negrita.

**R51.2 — En el editor y en el documento.** Botones de negrita, cursiva y subrayado en cada campo de texto, con la vista previa al lado. El documento de C39 respeta el formato.

### Costo

Cero.

## C52 — Respuestas que quedan fuera del recorrido

### Qué pasa hoy

`invoke.respuesta` solo agrega filas, y `invoke.respuesta_vigente` toma la última por caso y variable. Si el encuestador vuelve atrás y cambia P1, las pantallas que solo correspondían al valor anterior quedan fuera del recorrido, pero sus respuestas siguen siendo vigentes. `_validar_completa` en `invoke/servicios/estacion.py` corre `recorrer` y no hace nada con lo que no visitó, y la exportación toma todas las respuestas vigentes del caso. Es inferido del código, no reproducido. Alchemer lo trata con un ajuste: conservar o no los datos de una pregunta que se mostró y después quedó oculta.

### Decisión

Por defecto se descarta, porque una respuesta fuera del recorrido es una inconsistencia que el analista tiene que limpiar a mano. Descartar no borra nada: agrega.

### Requisitos

**P0**

**R52.1 — Confirmar primero.** Un caso en la batería compartida: P1 = 1, llegar a una pantalla que solo se muestra con P1 = 1, volver, cambiar a P1 = 2 y completar. El test verifica qué queda de esa pantalla en `respuesta_vigente`, en la exportación y en el conteo de cuotas. Si no queda nada, C52 se cierra acá.

**R52.2 — Descartar al completar.** Al aceptar una completa, el servidor ya tiene el recorrido de `recorrer`. Por cada variable vigente de una pantalla que no está en `visitadas`, agrega en `invoke.respuesta` una fila con `valor` nulo, que pasa a ser la vigente, y deja un evento `respuesta_descartada` con la variable y el valor anterior (regla 2). El tipo nuevo de evento va en una migración nueva, porque `invoke.evento` restringe sus tipos con un CHECK (regla 4).

- [ ] Los dos motores, el evaluador SQL de cuotas y la exportación leen el nulo como sin responder.
- [ ] Las respuestas de la guía y las fórmulas de pantallas visitadas no se tocan.

**P1**

**R52.3 — Conservar, si el estudio lo pide.** El cuestionario suma `fuera_de_recorrido: "descartar" | "conservar"`, con `descartar` por defecto. Con `conservar` no se agrega el nulo, y la exportación suma por caso una columna con las variables que quedaron fuera del recorrido.

### Riesgo

Cambia datos de estudios en curso desde el despliegue en adelante. Las completas anteriores no se corrigen solas: hacerlo es un script aparte que corre solo si Equipos lo pide (P-C52).

### Costo

Cero.

## C53 — La descarga de grabaciones falla siempre al cerrar el ZIP

Defecto de C20 encontrado en el entorno desplegado. **Ninguna descarga de grabaciones pudo funcionar nunca**: todas fallan en el último paso del armado. No es del editor de cuestionarios, pero va en este encargo para que Claude Code lo tome junto con el resto.

### Qué pasa

El trabajo `descargas` toma el pedido de la cola, baja las grabaciones del bucket, las va metiendo en el ZIP, y al cerrarlo revienta:

```
io.UnsupportedOperation: Cannot flush without finalizing upload.
Use close() instead, or set ignore_flush=True when constructing this class.
```

El pedido queda en **falló** y el supervisor no recibe nada. No depende del tamaño, de cuántas grabaciones tenga, del formato ni de los filtros: **falla siempre**, en el último paso.

### La causa

En `services/descargas/main.py`, el destino abre el objeto del bucket así:

```python
with blob.open("wb", content_type="application/zip", chunk_size=32 * 1024 * 1024) as fp:
```

Eso devuelve un `BlobWriter` de `google-cloud-storage`, que sube por partes y **no admite `flush()`**. Y es razonable que no lo admita: a mitad de una subida por partes no hay nada que vaciar a disco, porque el objeto no existe hasta que la subida se finaliza.

`services/descargas/armado.py` le monta encima un `zipfile.ZipFile`:

```python
return _Parte(n, objeto, zipfile.ZipFile(fp, "w", compression=zipfile.ZIP_STORED, allowZip64=True), cm)
```

Y al cerrar la parte, `zipfile` escribe el registro final del archivo y llama a `fp.flush()`. Ahí muere. El ZIP quedó escrito salvo su último bloque, y nunca llega a subirse.

El rastro completo, del entorno desplegado:

```
  File "/app/services/descargas/main.py", line 82, in procesar
    partes, n = armado.armar(...)
  File "/app/services/descargas/armado.py", line 154, in armar
    cerrar(actual)
  File "/app/services/descargas/armado.py", line 121, in cerrar
    p.zf.close()
  File "/usr/local/lib/python3.12/zipfile/__init__.py", line 2118, in _write_end_record
    self.fp.flush()
```

### Por qué no lo agarraron los tests

Los tests del armado usan un destino falso en memoria, construido sobre `BytesIO`, que **sí** acepta `flush()`. El doble es más permisivo que la cosa real, así que la prueba pasa y producción falla el 100 % de las veces.

Es el modo clásico en que un doble de prueba tapa un defecto en lugar de encontrarlo: no alcanza con que el falso tenga los mismos métodos, tiene que tener también las mismas restricciones. Por eso el arreglo de R53.1 no es suficiente por sí solo, y R53.2 importa tanto como él.

### Cómo apareció

El defecto estaba desde el despliegue de C20, pero se vio recién ahora porque el paso **D3** de la guía de C17 a C20 — crear el trabajo de Cloud Run — había quedado sin hacer. Mientras el trabajo no existía, los pedidos se quedaban en cola y nunca llegaban a fallar: la API los encolaba, no podía lanzar el trabajo, y devolvía sin avisar.

Así que hubo dos problemas encadenados, y el primero escondió al segundo.

### Requisitos

El arreglo de fondo es un argumento. El segundo requisito importa igual o más: sin él, el mismo defecto vuelve la próxima vez que alguien toque el armado, y los tests van a seguir dando verde.

**P0**

**R53.1 — El arreglo.** Abrir el blob con `ignore_flush=True`, que es lo que indica el propio mensaje de error y lo que `google-cloud-storage` documenta para este caso: el `flush()` de `zipfile` pasa a ser una operación vacía y la subida se finaliza al cerrar, que es lo correcto.

- [ ] Un pedido de una sola grabación queda **lista**, y el ZIP se abre sin errores.
- [ ] Un pedido que se parte en varios ZIP, por encima del límite por parte, deja **todas** las partes bien cerradas, no solo la primera.
- [ ] El `indice.csv` está adentro de cada parte y se lee.
- [ ] Un pedido con grabaciones que ya no están en el bucket sigue funcionando: las faltantes quedan anotadas en el índice, como ya estaba previsto.

**R53.2 — Que el doble de los tests no mienta.** El destino falso tiene que rechazar `flush()` igual que lo rechaza `BlobWriter`, o la prueba del armado tiene que correr contra un emulador de Cloud Storage.

- [ ] Con el doble corregido, el test del armado **falla** sobre el código de hoy y **pasa** con el arreglo de R53.1. Esa es la prueba de que el test sirve para algo: un test que pasa en los dos casos no está probando nada.

**R53.3 — Los pedidos que ya fallaron.** No hay que migrar ni reparar nada en la base: quedan en **falló** y el botón **Reintentar** los rearma con el mismo filtro una vez desplegado el arreglo.

- [ ] Si el armado dejó partes a medio subir en `gs://<proyecto>-descargas`, se borran. El código ya contempla borrar al fallar, pero este error cae en un punto poco habitual: hay que verificar que ese borrado efectivamente ocurrió y, si no, limpiarlas.

**P1**

**R53.4 — Que el error se entienda.** Hoy el supervisor ve el texto crudo de la excepción de Python. Un pedido que falla debería mostrar una línea en castellano — «no se pudo armar el archivo» y qué hacer — y dejar el detalle técnico para los logs, que es donde sirve.

**R53.5 — Una prueba de punta a punta.** Un test que arme un ZIP contra un emulador de Cloud Storage y lo vuelva a abrir para verificar que es un archivo válido. Es lo único que hubiera agarrado esto antes de desplegarlo.

### Qué toca

|  |  |
| --- | --- |
| **Cloud Run** | El trabajo `descargas`: una imagen nueva y actualizar el trabajo |
| **Base** | Nada. Ninguna migración |
| **Functions** | Nada |
| **Hosting** | Nada, salvo que se haga R53.4 |

### Despliegue

Construir la imagen de `descargas` y actualizar el trabajo de Cloud Run con la etiqueta nueva. **No corta llamadas** y no toca la telefonía: el trabajo solo corre cuando hay algo en la cola. Se puede desplegar en horario de sala.

Va con su guía `docs/DESPLIEGUE - C53 la descarga de grabaciones falla al cerrar el ZIP.md` (regla 14), que es corta: construir, actualizar el trabajo, pedir una descarga de prueba y comprobar que queda lista.

### Cómo verificarlo

No alcanza con que el trabajo corra y diga «cola vacía». Hay que pedir una descarga de verdad:

1. En la sala, elegir un estudio con grabaciones ya subidas al bucket.
2. Pedir una descarga de **una sola** grabación, con un rango de fechas angosto.
3. **Comprobá:** en **Mis descargas** el pedido pasa a **lista** en menos de un minuto.
4. Bajar el ZIP, abrirlo, y confirmar que adentro están el audio y el `indice.csv`.
5. Repetir con un pedido grande, de los que se parten en varias partes, y abrir **la última** parte: es la que tenía más chance de quedar mal cerrada.

### La lección para la guía de C20

La comprobación del paso D3 en la guía de C17 a C20 dice:

> Los logs muestran `cola vacía: 0 pedidos armados`: el trabajo llega a la base y no había nada para armar.

Eso verifica que el trabajo arranca, alcanza la base y termina bien. Es exactamente lo que **no** detecta este defecto, porque con la cola vacía nunca se abre un ZIP.

La corrección de la guía vale para todas: **cuando un paso construye algo que produce un archivo, la comprobación tiene que producir un archivo.** Un camino feliz que no ejercita el trabajo real da una sensación de seguridad que no corresponde.

Hay un segundo apunte, más chico. En este despliegue el paso D3 quedó sin hacer y nadie se enteró hasta que un supervisor pidió una descarga: la API encolaba, no podía lanzar el trabajo y devolvía sin avisar. La guía ya tiene ese caso en su tabla de fallas (F20), pero conviene que el último paso de la Parte D sea pedir una descarga de prueba, que habría detectado las dos cosas de una.

### Costo

**Cero.** No agrega infraestructura ni cambia el costo de nada.

## Métricas, preguntas abiertas y orden

### Cómo se sabe que funcionó

**Indicadores tempranos** (primeros tres estudios armados después del cambio)

- Atributos perdidos al editar: **cero**. No es una métrica sino un test, R34.5, que corre en cada cambio.
- Cuestionarios publicados sin importar JSON editado a mano: **todos**. Si alguien sigue exportando, editando e importando, algo del editor no alcanza y hay que preguntar qué.
- Versiones publicadas con al menos una simulación previa (C40): **≥ 90 %**.

**Indicadores tardíos** (primer trimestre)

- Versiones publicadas por estudio después de salir a campo: tiene que bajar, porque los errores se encuentran antes.
- Tiempo de armado de un cuestionario de 60 preguntas, medido por Equipos en los tres primeros estudios contra lo que lleva hoy.

### Preguntas abiertas

|  | Pregunta | Quién responde | ¿Bloquea? |
| --- | --- | --- | --- |
| **P-C38** | ¿La variable de una vuelta se escribe `P6[3]` y se exporta `P6_3`, o Equipos prefiere otra convención de nombres? La respuesta fija también los nombres de las celdas de C49. | Equipos | Sí, C38 y C49 |
| **P-C37** | ¿Una opción «otro» heredada se muestra con lo especificado o solo como «Otro»? | Equipos. Por defecto: con lo especificado | No |
| **P-C42** | ¿Se exporta el orden en que se mostró cada elemento aleatorizado, o alcanza con la rama A/B? | Equipos. Por defecto: solo la rama | No |
| **P-C39** | ¿Hacen falta Word y PDF, o alcanza con uno? ¿Hay plantilla institucional? | Equipos | No; sí para R39.5 |
| **P-C41** | ¿La librería es una para toda la empresa o una por cliente? | Equipos. Por defecto: una sola | No |
| **P-C47** | ¿Se puede mandar el texto del cuestionario de un cliente a la API de Anthropic? ¿Con qué modelo? | Equipos, y legal si hace falta | Sí, C47 entero |
| **P-C48** | ¿Qué listas largas se usan seguido (localidades, ocupaciones, marcas) y de qué fuente salen? | Equipos | No; sí para R48.4 |
| **P-C50** | ¿Equipos vende o va a vender MaxDiff por teléfono? | Equipos | Sí, C50 entero |
| **P-C52** | Si R52.1 confirma el defecto, ¿se corrigen también las completas ya tomadas en estudios en curso? | Equipos. Por defecto: no | No; sí para el script |

### Dependencias

- **C34 va antes que todo.** C37, C42, C43, C48, C49 y C51 agregan campos que el editor tiene que conservar, y el test de ida y vuelta de R34.5 es lo que lo garantiza.
- **C35 antes que C41.** Resolver choques de ids al copiar reusa el renombrado de R35.4.
- **C37 antes que C38 y C49.** La repetición y las filas de una tabla usan la misma semántica de origen y de qué tomar.
- **R52.1 antes que C38.** La repetición multiplica las respuestas que pueden quedar fuera del recorrido; conviene saber antes cómo se comporta hoy.
- **C41 antes que R41.5 y R48.4.** Las piezas y las listas de fábrica viven en la librería.
- **R39.2 antes que C45.** La comparación de condiciones usa la lectura en castellano en el servidor.
- **C45 antes que R46.2.** Ver la diferencia ante un 409 es la comparación de C45.
- **C14 ya está hecho** y es la base de todo: armador, operandos de guía y evaluador SQL de cuotas.

### Orden sugerido

1. **C34** y C53, primeros y en paralelo: los dos son defectos chicos. C34 protege todo lo que sigue y C53 hace que vuelvan a funcionar las descargas de grabaciones, que hoy fallan siempre.
2. **R52.1**: el test que dice si C52 es un defecto real. Si lo es, R52.2 va enseguida, porque cada completa nueva suma datos para limpiar.
3. **C46 y C35**: el editor deja de perder trabajo y se puede mantener sin JSON. R46.2 puede salir con «recargar» y «descargar mi JSON» y sumar «ver diferencia» cuando esté C45.
4. **C36 y C44**: agregados chicos al motor, buenos para ejercitar el circuito esquema, dos motores y batería antes de lo grande.
5. **C37 y después C38**: lo más grande y lo más valioso para CATI. Conviene entregar C38 en dos partes: motor, almacenamiento y batería primero; editor y exportación después.
6. **C48, C42, C43 y C49.**
7. **C39, C40 y C45**: revisar y probar antes de publicar.
8. **C41 y C51.**
9. **C47**, solo si P-C47 se contesta que sí, y **C50**, solo si P-C50 se contesta que sí.

### Despliegue

Cada punto que cambia lo desplegado trae su guía en `docs/DESPLIEGUE - <nombre del pedido>.md` (regla 14). Los que tocan los motores (C36 a C38, C42 a C44, C48 a C50 y C52) cambian cómo se ejecutan las entrevistas de estudios en curso aunque su versión publicada no cambie, así que se despliegan fuera del horario de sala y con una condición: **todos los cuestionarios existentes de `tests/compartidos/` dan exactamente el mismo recorrido que antes del cambio**. Las migraciones nuevas (C41, C45, C46 y C52) siguen la regla 4 y suman sus GRANT a `db/accesos_esperados.txt` (regla 5).

C53 es la excepción: cambia solo la imagen del trabajo `descargas` de Cloud Run, no toca los motores ni la base y se puede desplegar en horario de sala.

Al terminar cada punto, `docs/manual.md` suma lo nuevo en la sección del editor de cuestionario, y la suite entera sigue verde: `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .`.

### Costo total

De C34 a C46 y de C48 a C53, **cero de infraestructura nueva**: todo corre en las Cloud Functions y la base que ya se pagan, y las simulaciones de C40 corren en el navegador. El único costo por uso es C47: del orden de US$2,50 a US$5 al mes con diez importaciones, según el modelo.

## Cobertura de Alchemer

Con C34 a C52, todo lo que Alchemer ofrece para armar un cuestionario, menos el multi-idioma, ya está en INVOKE 2, está especificado en este encargo o queda afuera con su motivo. Lo que solo sirve en una encuesta web queda fuera, por decisión de Equipos. Fuente: la ayuda de Alchemer sobre [tipos de pregunta](https://help.alchemer.com/help/question-types), [lógica y piping](https://help.alchemer.com/help/logic-piping) y [acciones](https://help.alchemer.com/help/action-page-compatibility).

### Tipos de pregunta

| En Alchemer | En INVOKE 2 |
| --- | --- |
| Botones de opción, menú desplegable, escala Likert | Ya está: `simple` |
| Casillas, desplegable de varias respuestas | Ya está: `multiple` |
| Cuadro de texto, respuesta larga | Ya está: `texto` |
| Correo, formulario de contacto | `texto` con `patron`; piezas de fábrica en R41.5 |
| Fecha | Ya está: `fecha` |
| Número, porcentaje | Ya está: `numero` con mínimo, máximo y decimales |
| Grilla de botones, lista de desplegables, lista de cuadros de texto, grilla de estrellas | Ya está: `grilla` con celda simple, numérica o de texto |
| NPS, diferencial semántico | `simple` o `grilla`; escalas de fábrica en R41.5 |
| Grilla de casillas | R43.1 |
| Ranking por arrastre, grilla de ranking | R43.2 |
| Suma constante | R43.3 |
| Desplegable en cascada | C48 |
| Grilla de desplegables, grilla de cuadros de texto, tabla a medida | C49 |
| Grupo a medida | Ya está: varias preguntas en una pantalla |
| Datos del usuario | Ya está: propiedades de guía (C14); precarga en C44 |
| MaxDiff | C50, P2 |
| Deslizador, lista de deslizadores | Por teléfono, `numero` o grilla numérica; el control visual, fuera (solo web) |
| Imagen (una o varias), mapa de calor, resaltador de texto, video y audio con deslizador, video como respuesta, firma, carga de archivo | Fuera: solo web |
| Conjoint, card sort abierto y cerrado, clasificación rápida | Fuera: solo web |

### Lógica, piping y aleatorización

| En Alchemer | En INVOKE 2 |
| --- | --- |
| Mostrar u ocultar pregunta, página, opción o fila | Ya está (`mostrar_si`); el editor de opción y fila, C34 |
| Saltos | Ya está (`siguiente`, `ir_a`); el editor del salto por opción, C34 |
| Descalificar | Ya está: `fin` con un código de disposición |
| Operadores, negaciones, grupos Y/O, contar seleccionadas | Ya está: armador de C14 y `cantidad` |
| Cuotas | Ya está por caso (C14); por opción, fuera de alcance |
| Conservar o descartar lo que quedó oculto | C52 |
| Piping simple, desde variable de URL | Ya está: `{P1}`, `{P1.texto}`, `{guia.clave}` |
| Opciones desde otra pregunta, elegidas o no | C37; desde varias, R37.7 |
| «Otro» especificado en el piping | C37 (P-C37) |
| Repetir pregunta o página por respuesta o por un número | C38 |
| Aleatorizar opciones, filas, pantallas; fijas al aleatorizar | Ya está |
| Aleatorizar preguntas y bloques, rama por porcentaje | C42 |
| Ocultar después de responder | No aplica: en CATI el encuestador corrige |
| Por dispositivo, ubicación o IP | Fuera: solo web |
| Por idioma | Fuera: multi-idioma |
| Por sentimiento de una abierta | Fuera de alcance |

### Acciones y herramientas del editor

| En Alchemer | En INVOKE 2 |
| --- | --- |
| Validación y mensajes de error | Ya está; validación blanda, C36 |
| Puntaje de quiz, valores ocultos | Ya está: `formula` |
| Valores por defecto | C44 |
| Texto enriquecido | C51 |
| Mover, copiar, deshacer | C35 |
| Copiar de otra encuesta, librerías | C41 |
| Imprimir en papel | C39 |
| Respuestas de prueba | C40 |
| Diagnóstico de duración y fatiga | R40.5 |
| Revisión y comentarios | C45 |
| Webhook, correo, redirección, gráfico de resultados | Fuera: solo web |
| Contraseña, reCAPTCHA, límite de tiempo, navegador de secciones, repaso, compartir en redes | Fuera: solo web |
| Planillas de Google, Salesforce, HubSpot, Mailchimp, Slack, Dynamics, LMS, cobros | Fuera de alcance |
| JavaScript y script a medida | Nunca (regla 9) |

## Fuera de alcance

- **Multi-idioma.** Decisión de Equipos.
- **El canal web**, por decisión de Equipos, con todo lo que solo sirve en una encuesta web autoadministrada.
- **Cambiar versiones publicadas** o migrar respuestas ya tomadas a un esquema nuevo. La única excepción posible es el script de P-C52, y solo si Equipos lo pide.
- **Cuotas sobre los tipos nuevos** de C43, C49 y C50 y sobre la rama A/B de C42.
- **Cuotas por opción** que la ocultan al llenarse, como las de Alchemer: en CATI la cuota cierra el caso (C14), no la opción.
- **Conjoint por teléfono**: leer perfiles de varios atributos no da datos confiables; queda fuera con el canal web.
- **Integraciones con otros sistemas** (Salesforce, HubSpot, planillas y similares) y **cobros**: no son edición del cuestionario. Si se piden, son un encargo aparte.
- **Condiciones por sentimiento de una respuesta abierta**: Alchemer analiza el texto con un modelo; no se pide en CATI y tendría costo por uso.
- **Edición simultánea en tiempo real**: C46 evita que dos personas se pisen, no las hace editar juntas.
