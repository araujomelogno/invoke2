# Invoke 2: funcionalidades de edición de cuestionarios que faltan frente a Alchemer

Dec 15, 2026 @Equipos

## Resumen

A Invoke 2 le falta sobre todo comodidad de edición, no capacidad de lógica. Ya tiene saltos, filtros, validaciones cruzadas, aleatorización reproducible, sustitución de textos y cuotas, que es el núcleo de un CATI.

Las brechas que más pesan en la sala telefónica son seis: reordenar, duplicar y copiar elementos; exponer en el editor los filtros y saltos por opción que el motor ya ejecuta; piping de opciones; repetir preguntas por cada respuesta (loops); generar datos de prueba; y bajar el cuestionario en Word o PDF con su lógica para que lo apruebe el cliente.

Hay además un riesgo concreto: al tocar «Aplicar» en una pregunta, el editor rearma las opciones y filas solo con código, texto, otro, exclusiva y fija. Un filtro o un salto por opción cargado por JSON se pierde sin aviso.

Casi todo lo demás que ofrece Alchemer (unos 40 tipos de pregunta, buena parte multimedia, temas visuales, acciones de integración, firma, video) es propio de encuestas web y no suma en una entrevista telefónica.

## Alcance y fuentes

Se comparó solo la edición del cuestionario: cómo se arma, qué lógica admite y cómo se prueba y publica. Quedan fuera distribución, reportes y paneles de contactos.

- **Alchemer:** su centro de ayuda público, leído el 15 de diciembre de 2026 (lista de fuentes al final).
- **Invoke 2:** rama main del repo araujomelogno/invoke2. Se leyeron `schemas/cuestionario.schema.json`, el editor (`web/js/editor.js`), el motor (`web/js/motor.js` e `invoke/dominio/cuestionario.py`), el servicio de versiones (`invoke/servicios/cuestionarios.py`), el capítulo «Editor de cuestionario» de `docs/manual.md`, el ADR-006 y las decisiones C13 y C14 de `docs/decisiones.md`.

Cuando el esquema y el editor no coinciden, el documento dice qué ejecuta el motor y qué se puede editar en pantalla.

## Qué ya tiene Invoke 2

El cuestionario es un JSON validado contra un esquema, y la vista previa del editor corre el mismo motor que el puesto del encuestador.

- **Estructura:** bloques, pantallas (speech, ayuda y una o más preguntas) y preguntas. Buscador en el árbol por variable o texto.
- **Tipos de pregunta (9):** simple, múltiple, grilla (celda simple, número o texto), texto, número, código, fecha, hora y fórmula calculada.
- **Opciones:** «otro» con especificación, exclusiva (Ns/Nc), fija al aleatorizar, mínimo y máximo de respuestas en múltiple.
- **Lógica:** «mostrar solo si» en bloque, pantalla y pregunta; reglas de flujo ordenadas por pantalla (ir a otra pantalla o terminar con una disposición); armador visual con grupos Y/O negables que lee la condición en castellano.
- **Validaciones:** por tipo (rango, decimales, largo, expresión regular, mensaje propio) y cruzadas por pantalla.
- **Aleatorización:** de pantallas dentro de un bloque, de opciones y de filas, reproducible por caso (si se retoma la entrevista, el orden es el mismo).
- **Textos con datos:** `{guia.x}`, `{P1}` y `{P1.texto}` en speech, ayuda, opciones y filas, con botones para insertarlas y validación al guardar.
- **Cuotas:** con el mismo armador, sobre guía, estrato, área y respuestas; se controlan antes de discar o durante la entrevista («Fuera de cuota»). Se configuran en Administración, no en el editor.
- **Versiones:** borrador y publicación; una versión publicada no se modifica y cada respuesta queda atada a su versión.
- **Importar y exportar** el JSON.
- **Navegación del encuestador:** botón Atrás en el puesto.

El motor también ejecuta filtros (`mostrar_si`) y saltos (`ir_a`) por opción, y filtros por fila de grilla, pero el editor no los muestra ni permite editarlos.

## Comparación por área

Invoke 2 cubre la lógica central y está mejor en versiones; las brechas se concentran en reutilización, loops, pruebas y comodidad de edición.

| Área | Alchemer | Invoke 2 | Estado |
| --- | --- | --- | --- |
| Tipos básicos | Radio, checkbox, desplegable, texto, ensayo, número, porcentaje, fecha, email | Simple, múltiple, texto, número, código, fecha, hora | Tiene |
| Grillas | 9 variantes: radio, checkbox, texto, desplegable, slider, ranking, estrellas | Una grilla con celda simple, número o texto; no hay grilla de múltiple | Parcial |
| Tipos avanzados | Ranking, suma constante, escala, NPS, MaxDiff, conjoint, card sort, diferencial semántico, desplegables en cascada | Ninguno | Falta |
| Multimedia y web | Imagen, heatmap, resaltado de texto, video, audio, firma, archivo | Ninguno | Falta |
| Mostrar u ocultar preguntas y páginas | Sí, con Y/O y condiciones negativas | Sí, en bloque, pantalla y pregunta, con armador visual | Tiene |
| Filtro por opción y fila de grilla | Sí | El motor lo ejecuta; el editor no lo muestra y lo borra al aplicar | Parcial |
| Saltos y descalificación | Skip y disqualify | Reglas de flujo ordenadas, salto por opción y fin con disposición | Tiene |
| Piping de textos | Merge codes, URL, otro | {guia.x}, {P1}, {P1.texto}, {P1.otro} | Tiene |
| Piping de opciones | Seleccionadas, no seleccionadas, de varias preguntas | No | Falta |
| Repetición (loops) | Pregunta o página por cada opción elegida o por un valor | No | Falta |
| Aleatorización | Preguntas, páginas, opciones, alfabético, una al azar, A/B por porcentaje | Pantallas en bloque, opciones y filas, reproducible por caso | Parcial |
| Cuotas | Total, segmentadas, por link, por opción, menos llenas | Por condición, antes de discar o en la entrevista | Tiene |
| Variables calculadas y ocultas | Hidden value, scripts | Pregunta tipo fórmula | Tiene |
| Validaciones | Obligatoria, obligatoria blanda, rangos, scripts | Obligatoria, por tipo, regex y cruzadas por pantalla; sin aviso que deje seguir | Parcial |
| Respuesta por defecto | Sí | No | Falta |
| Multi-idioma | Unos 200 idiomas, exportar e importar textos | No | Falta |
| Reutilización | Librería de preguntas y páginas, plantillas, copiar entre encuestas | Solo importar y exportar el JSON entero | Falta |
| Comodidad de edición | Reordenar, restaurar borrados, edición masiva de opciones y numeración | Agregar y borrar; filas de grilla como texto; sin mover, duplicar ni deshacer | Falta |
| Pruebas y revisión | Datos de prueba generados, diagnóstico de largo, modo comentarios para revisores | Vista previa con el mismo motor del puesto | Parcial |
| Documento del cuestionario | Bajar en Word o PDF con lógica; crear desde Word | No | Falta |
| Versiones | Se edita en vivo; cambios llegan al link en 15 a 20 min | Versiones inmutables, cada respuesta atada a la suya | Mejor en Invoke 2 |
| Acciones e integraciones | Webhook, email, JavaScript, CRM | No, y por diseño no admite JavaScript | Falta |

## Funcionalidades que faltan, por prioridad

La prioridad pondera cuánto usa la sala telefónica cada cosa y cuánto cuesta construirla. Cada una dice si importa en CATI, en web o en ambos. El esfuerzo es una estimación relativa a partir del código, no una cotización.

### Prioridad alta

1. **Que el editor conserve los filtros y saltos por opción (CATI).** Hoy, al tocar «Aplicar» en una pregunta, las opciones y filas se rearman solo con código, texto, otro, exclusiva y fija, y se borran los `mostrar_si` e `ir_a` que el motor sí ejecuta. Implica agregar a cada fila de opción el armador de «mostrar solo si» y un «saltar a», y pasar las filas de grilla de un bloque de texto a filas como las opciones. Esfuerzo bajo: solo el editor; esquema y motor ya lo soportan.
2. **Reordenar, mover, duplicar y deshacer (ambos).** Subir y bajar preguntas, pantallas, bloques y opciones; mover una pregunta a otra pantalla; duplicar con variable nueva; deshacer dentro de la sesión. Al renombrar una variable conviene actualizar las condiciones, flujos y textos que la citan, que hoy solo se detectan como rotas al guardar. Esfuerzo bajo a medio, solo el editor.
3. **Validación blanda (CATI).** Un aviso que el encuestador confirma y sigue, por ejemplo edad mayor a 90 o una cantidad atípica, dejando registro de la confirmación. Hoy toda validación bloquea. Implica un tipo «aviso» en las validaciones de pantalla, en los dos motores gemelos y en la batería compartida. Esfuerzo bajo.
4. **Piping de opciones y repetición de preguntas (CATI).** Por ejemplo, mostrar en P5 solo las marcas mencionadas en P4 y preguntar satisfacción por cada una. Es lo que más cambia el modelo: atributos nuevos en el esquema (opciones tomadas de otra pregunta, pantalla o bloque que se repite por cada opción elegida o por un número), cambios en `motor.js` y `cuestionario.py`, y variables de salida por iteración (P5\_1, P5\_2…) en la exportación a SPSS, Excel y CSV. Esfuerzo alto.
5. **Documento del cuestionario en Word o PDF con su lógica (ambos).** Sirve para que el cliente apruebe y para capacitar encuestadores. Se genera desde el JSON, y la lectura de condiciones en castellano ya existe en el armador. Esfuerzo medio.
6. **Datos de prueba generados (ambos).** Recorrer el cuestionario cientos de veces con respuestas al azar usando el motor sin interfaz (`Motor.recorrer`), para ver saltos rotos, pantallas a las que nunca se llega, largo estimado y cómo sale la exportación. Esfuerzo medio.
7. **Reutilizar preguntas entre estudios (ambos).** Copiar pantallas o bloques desde otro estudio o desde una librería de bloques estándar, como sociodemográficas o nivel socioeconómico. Implica una tabla de librería, un selector en el editor y resolver choques de variables. Esfuerzo medio.

### Prioridad media

1. **Más aleatorización (CATI).** Rotar el orden de bloques, barajar preguntas dentro de una pantalla, mostrar k de n elementos al azar y dividir la muestra en versiones A/B por porcentaje. Útil para orden de marcas y experimentos de redacción. Esfuerzo medio, en los dos motores.
2. **Grilla de respuesta múltiple y ranking (CATI).** Hoy la grilla admite una respuesta por fila. El ranking por teléfono se hace como primera y segunda mención; un tipo propio evita armarlo con varias simples. Esfuerzo medio.
3. **Respuesta precargada (CATI).** Precargar desde la guía para confirmar datos de la muestra, por ejemplo «¿Sigue viviendo en {guia.ciudad}?». Esfuerzo bajo a medio.
4. **Comparar versiones y comentar antes de publicar (ambos).** Ver qué cambió entre la versión 3 y la 4, y que un investigador o el cliente deje comentarios por pantalla. Encaja con las versiones inmutables que ya existen. Esfuerzo medio.
5. **Proteger la edición simultánea (ambos).** Por lo que muestra el código, guardar reemplaza el último borrador sin mirar si otra persona lo cambió, así que dos editores se pisan sin aviso. Implica un control por número de revisión. Esfuerzo bajo.

### Prioridad baja o propia de encuestas web

1. **Multi-idioma (ambos).** Solo importa si aparecen estudios en otro idioma. Implica textos por idioma en el esquema y exportación de textos para traducir. Esfuerzo alto.
2. **Importar desde Word (ambos).** Ahorra digitación; ver su costo en la sección siguiente si se hace con IA.
3. **Tipos multimedia y web (web).** Imagen, heatmap, video, audio, firma, archivo, NPS visual, MaxDiff, conjoint y card sort necesitan que el respondente vea la pantalla. Solo suman si Invoke 2 corre como encuesta autoadministrada, que el PRD deja para una fase futura.
4. **Temas visuales, guardar y seguir más tarde, y acciones (web).** Webhooks, emails y scripts son de encuesta web; el JavaScript libre además contradice la regla 9 del repo, que lo prohíbe en el cuestionario.

## Costos

Ninguna funcionalidad de prioridad alta o media agrega costo recurrente: todas corren en el editor, el motor y la base que ya están desplegados en Google Cloud. El costo es horas de desarrollo.

Solo dos ideas opcionales tendrían costo por uso, si se hicieran con un modelo de IA (precios de la API de Claude al 3 de noviembre de 2026):

- **Importar un cuestionario desde Word:** un cuestionario de unas 30 páginas son unos 20.000 tokens de entrada y 25.000 de salida en JSON. Con Claude Sonnet 5.5 (US$2 de entrada y US$10 de salida por millón) da unos US$0,30 por importación, hasta US$0,50 con el razonamiento del modelo. Con Claude Opus 5.5 (US$4 y US$20) da US$0,60 a US$1. Con 50 cuestionarios al año, menos de US$50 anuales.
- **Traducción automática a otro idioma:** unos US$0,20 por idioma y cuestionario con Sonnet 5.5. Traducir a mano no cuesta nada aparte de las horas.

## Próximos pasos

- [ ] Elegir qué funcionalidades de prioridad alta entran en el próximo encargo.
- [ ] Escribir la especificación de las elegidas para que Claude Code las implemente, empezando por que el editor conserve los filtros y saltos por opción.
- [ ] Confirmar si hay estudios en otros idiomas o encuestas web en el horizonte, porque eso cambia la prioridad del bloque baja.

## Fuentes

Centro de ayuda de Alchemer, consultado el 15 de diciembre de 2026:

- [Tipos de pregunta](https://help.alchemer.com/help/question-types)
- [Lógica y piping](https://help.alchemer.com/help/logic-piping)
- [Acciones y compatibilidad por página](https://help.alchemer.com/help/action-page-compatibility)
- [Probar la encuesta](https://help.alchemer.com/help/testing-your-survey)
- [Traducciones](https://help.alchemer.com/help/getting-started-with-survey-translations)
- [Glosario](https://help.alchemer.com/help/alchemer-glossary)
- [Librerías](https://help.alchemer.com/help/libraries-506b7c6)
- [Preguntas frecuentes de armado](https://help.alchemer.com/help/survey-building-faq)
- [Copiar preguntas entre encuestas](https://help.alchemer.com/help/copy-questions-from-one-survey-to-another)
- [Imprimir la encuesta en papel](https://help.alchemer.com/help/print-a-paper-survey)
- [Generar respuestas de prueba](https://help.alchemer.com/help/generate-test-responses)

Invoke 2, repositorio araujomelogno/invoke2, rama main, leído el 15 de diciembre de 2026: `schemas/cuestionario.schema.json`, `web/js/editor.js`, `web/js/motor.js`, `invoke/dominio/cuestionario.py`, `invoke/servicios/cuestionarios.py`, `docs/manual.md`, `docs/decisiones.md`, el PRD y `CLAUDE.md`.
