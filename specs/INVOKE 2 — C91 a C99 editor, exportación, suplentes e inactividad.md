# C91 a C99: editor, exportación, suplentes e inactividad

Dec 23, 2026 · @Equipos

Nueve pedidos. Dos de ellos — duración neta e inactividad — son la misma medición vista por sus dos caras, así que comparten una definición única. Y una parte de los suplentes ya está construida: conviene leer la primera sección antes que nada.

## Lo que ya está construido

Dos de estos pedidos están parcialmente hechos. Antes de escribir una línea, hay que leer lo que ya existe, porque rehacerlo sería peor que no tocarlo.

### El mecanismo de suplentes existe y funciona

Viene del INVOKE viejo y quedó portado en la `0003` y la `0004`:

| Pieza | Dónde |
| --- | --- |
| El interruptor por estudio | `invoke.estudio.sustitutos_habilitados`, con su casilla «Usa grupos de sustitutos» en Administración (`web/js/admin.js`) |
| La ranura y el orden | `invoke.caso.sustituto` y `invoke.caso.grupo_sustituto`, con `CHECK` de que van los dos o ninguno, e índice `caso_sustituto_idx` |
| La carga desde la muestra | Columnas reservadas en `invoke/servicios/muestra.py`, que rechaza «sustituto sin grupo (o al revés)» |
| Solo uno activo por ranura | `invoke.tg_caso_nace()`: al nacer el caso, activo solo si no hay otro de grupo menor en la misma ranura |
| El relevo | `invoke.activar_siguiente_sustituto()`: levanta el de grupo inmediato superior que no esté cerrado |
| El disparo | Columna `activa_sustituto` en `invoke.disposicion_telefono` y `invoke.disposicion_encuesta`; la llama el disparador de eventos al cerrar el caso |
| La prueba | `tests/test_base.py::test_sustitutos`: un rechazo activa al siguiente |

Es **más rico que «uno a uno»**: una ranura admite una cadena ordenada de suplentes, y cuando se cae el suplente entra el que sigue. El modo uno a uno es esa misma ranura cargada con un solo suplente.

Lo que **no** existe: los modos por cuota y libre, las condiciones por estudio, y la validación de que el titular declarado exista.

### Cada respuesta ya sabe quién la contestó

`invoke.respuesta` tiene `participante_id` y `registrada_en` en cada fila, y la tabla es inmutable. C96 — qué encuestadores intervinieron en un caso y cuántas preguntas respondió cada uno — **no necesita capturar nada nuevo**: es una consulta y una exportación.

### Y una advertencia general

C91, C95 y C98 tocan el motor del cuestionario. Por la **regla 9**, cualquier cambio de semántica va en las dos implementaciones gemelas — `invoke/dominio/cuestionario.py` y `web/js/motor.js` — y en la batería compartida `tests/compartidos/`. Un cambio que entre en una sola de las dos hace que el servidor rechace la entrevista al terminarla.

## El reloj compartido

C94 (duración neta) y C99 (inactividad) son la misma medición vista desde los dos lados. Si se implementan por separado van a dar números que no cierran, y el primero que sume las columnas de un tablero lo va a notar. Así que se define **una sola vez**, acá, y los dos pedidos la usan.

### La señal ya la manda el puesto

Esto es importante y evita el error obvio. La pestaña del encuestador ya manda cada 30 segundos, desde C16, **cuántos segundos pasaron desde la última interacción** — mouse, teclado o toque — en el campo `sin_interaccion_s` de `web/js/latido.js`.

Eso resuelve de entrada la trampa que hundiría a este pedido: si la actividad se midiera por eventos del caso, un encuestador tipeando una respuesta abierta larga **no generaría ningún evento** y el sistema lo marcaría inactivo y lo pondría en pausa mientras escribe. Con `sin_interaccion_s` eso no pasa: tipear es interacción.

Lo que falta no es la señal: es **guardarla como hecho**. Hoy cae en `invoke.latido`, una tabla que se pisa y que, por diseño, ningún reporte lee.

### Las tres definiciones

**Tiempo asignado.** Desde que el caso se le asigna al encuestador (`caso_asignado`) hasta que lo suelta: `caso_liberado`, la disposición que lo cierra, o el fin de su sesión. Un caso que pasa por tres encuestadores tiene tres tramos; uno que vuelve al mismo encuestador dos veces tiene dos.

**Tiempo inactivo.** Dentro de un tramo asignado, y **solo cuando no hay llamada activa**, el período entre la última interacción y la siguiente, siempre que supere la tolerancia del estudio. Se cuenta **entero, desde la última interacción**: con tolerancia de 3 minutos y una parada de 10, el tiempo inactivo son los 10, no los 7 del exceso. La tolerancia decide **cuándo se dispara el aviso**, no desde cuándo se cuenta.

Sin caso asignado no hay inactividad: esperar a que el discador entregue una llamada no es estar inactivo, es estar disponible.

**Duración neta del caso.** La suma de los tiempos asignados de todos los tramos, menos la suma de los tiempos inactivos de esos tramos.

Por construcción, **los tres cierran**: tiempo asignado = duración neta + inactividad. Esa igualdad es un criterio de aceptación, no una casualidad.

### Cómo se guarda

Por la **regla 2**, un reporte consulta hechos, no proyecciones. Pero escribir un evento por latido serían dos por minuto por encuestador, y el registro de eventos no está para eso.

Se escriben **dos eventos por tramo inactivo**, no dos por minuto:

- `inactividad_iniciada` cuando un latido cruza la tolerancia, con `ocurrido_en` puesto en el momento de la última interacción (que el latido informa), no en el del latido. Así el tramo arranca donde de verdad arrancó.
- `inactividad_terminada` cuando vuelve la interacción, se cierra el caso, o termina la sesión.

Los dos llevan `caso_id` y `participante_id`. Un encuestador callado media hora genera dos filas, no sesenta.

**El caso de borde que hay que resolver:** si la pestaña se cierra o se pierde la conexión, nunca llega el latido que cerraría el tramo. El cierre de sesión por vencimiento (`invoke.sesiones_vencidas`, de C16) tiene que escribir también el `inactividad_terminada` pendiente, con la hora del último latido. Sin eso queda un tramo abierto que crece para siempre y arruina el promedio del día.

## C91 — Preguntas de texto

Un elemento que se muestra en pantalla y no pregunta nada: una presentación, una instrucción al encuestador, una aclaración antes de un bloque.

**R91.1 — Se llama `enunciado`, no `texto`.** Cada pregunta ya tiene una propiedad `texto` con su redacción. Un `tipo: 'texto'` al lado de `texto:` es una confusión garantizada en el JSON y en el código. Los tipos actuales son `simple`, `multiple`, `abierta`, `numero`, `grilla`, `suma`, `tabla`, `ranking` y `formula`; este se suma como `enunciado`.

**R91.2 — No ocupa variable.** No genera columna en la exportación, no escribe fila en `invoke.respuesta` y no aparece en el diccionario de variables. No es un dato.

**R91.3 — Sí puede mostrarse condicionalmente.** Un enunciado con condición de visualización es útil: una aclaración que solo ve quien contestó algo antes. Lo que no puede es ser **referenciado**: como no tiene valor, no puede aparecer en la condición de otra pregunta. El editor no lo ofrece en los selectores de pregunta previa.

**R91.4 — Cuenta para la duración estimada.** C83 estima a partir de las palabras a leer, y un enunciado se lee. Entra en el cálculo como cualquier texto.

**R91.5 — Sale en el documento.** Aparece en el PDF y en el Word del cuestionario, sin número de pregunta, para que se lea como lo que es.

Por la regla 9, el tipo nuevo va en `cuestionario.py` y en `motor.js`, con su caso en `tests/compartidos/`.

## C92 — Exportar las abiertas en mayúscula

**R92.1 — Es una opción de la exportación, no del estudio.** Una casilla en el diálogo de exportar, junto a las otras opciones. Se elige en cada exportación, porque la misma base se baja para codificar (donde conviene) y para entregar al cliente (donde no).

**R92.2 — Solo toca el archivo que sale.** El texto guardado no se modifica nunca. `invoke.respuesta` es inmutable y lo que dijo el respondente es el hecho; la mayúscula es una conveniencia de la planilla.

**R92.3 — Solo las abiertas.** Las etiquetas de opciones, los nombres de variable, los códigos y las propiedades del caso quedan como están. Si no, el archivo se vuelve ilegible y las etiquetas dejan de coincidir con el diccionario.

**R92.4 — Mayúscula sin tildes, pero con Ñ.** `José` sale `JOSE` y `María` sale `MARIA`: se quitan las tildes y la diéresis, que es lo cómodo para codificar y para cruzar textos.

La **ñ no se toca**: `Muñoz` sale `MUÑOZ`, no `MUNOZ`. La eñe no es una vocal acentuada, es una letra distinta, y `MUNOZ` es otro apellido. Quitarla sería perder información, no normalizarla.

## C93 — Suplentes

La base de esto ya existe (ver la primera sección). Lo que sigue es lo que falta y lo que hay que cambiar de lo que hay.

### El modo

**R93.1 — Tres modos, uno por estudio.** Un campo nuevo en el estudio, visible solo si `sustitutos_habilitados` está prendido: **uno a uno**, **por cuota** o **libre**.

**R93.2 — El modo no se cambia con el estudio empezado.** Una vez que hay un intento, queda fijo. Cambiarlo a mitad de campo dejaría la mitad de la muestra reemplazada con un criterio y la otra mitad con otro, y el informe no podría explicar cómo se armó. Se cambia solo con el estudio sin intentos.

### La guía de suplentes

**R93.3 — Una guía se marca como de suplentes al cargarla.** Un indicador en la guía, no en el caso. Los tres modos sacan de ahí. Así se distingue la muestra titular de la reserva, y se puede contar cuántos suplentes quedan sin usar.

**R93.4 — Acá hay que cambiar algo de lo que ya está.** El mecanismo actual empareja titular y suplente **dentro de la misma guía**: tanto `invoke.tg_caso_nace()` como `invoke.activar_siguiente_sustituto()` filtran por `c.guia_id = NEW.guia_id`. Con la reserva en una guía aparte, esa consulta no encuentra nunca al suplente.

La clave de emparejamiento pasa de **guía + ranura** a **estudio + ranura**. Hay que cambiarlo en las dos funciones y en el índice `caso_sustituto_idx`. Los estudios que hoy tienen titular y suplente en la misma guía siguen funcionando igual, porque comparten estudio.

### Modo uno a uno

**R93.5 — Es el mecanismo que ya existe.** La guía de suplentes trae, por cada suplente, la ranura (`sustituto`) con el identificador del titular, y el orden (`grupo_sustituto`). Con un solo suplente por ranura queda el uno a uno literal; con varios, una cadena ordenada — que es lo que conviene en campo, porque el suplente también se cae.

**R93.6 — La carga valida que el titular exista.** Hoy la carga solo controla que vengan los dos campos o ninguno. Un suplente cuya ranura no corresponde a ningún caso del estudio se rechaza con el motivo en el informe de carga, como cualquier otra fila mal formada. Si no, queda un suplente que no va a entrar nunca y nadie se entera.

### Modo por cuota

**R93.7 — El suplente tiene que caer en las mismas celdas de cuota que el titular.** Se toma de la guía de suplentes un caso sin usar que coincida con el titular en **todas las cuotas activas de tipo `area` y `propiedad`**.

**Las cuotas de tipo `pregunta` quedan afuera, y no es una omisión.** Una cuota por pregunta se resuelve con la respuesta, y un caso que nunca se entrevistó no tiene respuestas: no hay forma de saber en qué celda cae antes de llamarlo. Si un estudio tiene solo cuotas por pregunta, el modo por cuota se comporta como el libre, y la pantalla lo dice.

**R93.8 — Si hay varios candidatos, el de menor `orden_aleatorio`.** La columna ya existe y es la que usa el resto del sistema para desempatar sin sesgo.

### Modo libre

**R93.9 — Cualquier caso sin usar de la guía de suplentes**, por `orden_aleatorio`, sin ningún otro criterio.

### Cuándo se pasa a suplente

**R93.10 — Las condiciones se eligen por estudio.** Hoy el disparo vive en la columna `activa_sustituto` del diccionario de disposiciones, que se comparte entre todos los estudios de la misma versión. Se agrega una **anulación por estudio**: para cada disposición que cierra el caso, el estudio puede decir si levanta suplente o no. Sin anulación vale lo que dice el diccionario.

Las cuatro del pedido son disposiciones existentes: rechazo, intentos de no contacto excedidos, caso interrumpido y número fuera de servicio. No hay condiciones nuevas que inventar, solo elegir cuáles cuentan.

### Lo que pasa alrededor

**R93.11 — El relevo queda como hecho.** Un evento `suplente_activado` con el caso que se cayó, el que entra y el modo que lo eligió. Sin eso no hay forma de explicar después cómo se armó la muestra final, y el informe de campo lo necesita.

**R93.12 — Quedarse sin suplentes se ve.** Si no hay candidato, el caso queda cerrado y no pasa nada más — pero el tablero del estudio muestra cuántos reemplazos se pidieron y cuántos no se pudieron cubrir. Una reserva agotada a mitad de campo es una decisión de supervisión, no un detalle técnico.

## C94 — Duración neta del caso

**R94.1 — Se calcula como dice el reloj compartido**: la suma de los tramos asignados de todos los encuestadores que tocaron el caso, menos los tramos inactivos de esos mismos tramos. No es una definición nueva.

**R94.2 — Sale del registro de eventos, no de un contador.** Por la regla 2, es una consulta. Nada de una columna que se va incrementando.

**R94.3 — En la exportación va en segundos.** Un entero, para que se pueda promediar y filtrar en la planilla sin parsear nada. En los tableros se muestra como minutos:segundos, igual que las cifras de C83.

**R94.4 — Un caso que nadie trabajó no tiene duración neta: queda vacía, no en cero.** Un caso cerrado por tope de intentos sin que nadie lo atendiera nunca y un caso que llevó cero segundos son cosas distintas, y un cero los confunde al promediar.

**R94.5 — La escucha del supervisor no suma.** Escuchar una llamada no es trabajar el caso; los eventos `escucha_iniciada` y `escucha_finalizada` quedan afuera del cálculo.

**R94.6 — Entra como indicador de estudio.** Promedio por estudio y promedio por encuestador, en los tableros donde ya están los otros indicadores de productividad.

## C95 — Avance automático de pantalla

**R95.1 — Es una propiedad de la pantalla, no de la pregunta.** `avance_automatico`, booleano, por omisión apagado.

**R95.2 — Solo se puede prender si la pantalla tiene exactamente una pregunta y es `simple`.** Con múltiple no hay forma de saber cuándo terminó de elegir. Los enunciados de C91 no cuentan como pregunta: una pantalla con un enunciado y una simple califica.

Si en el editor se agrega una segunda pregunta a una pantalla con avance automático, la casilla se apaga sola y se avisa.

**R95.3 — Avanza al instante, sin retardo.** Se eligió así a propósito: el valor de esta función es el ritmo, y un retardo de seguridad se lo come. Si el encuestador se equivocó, aprieta **Volver**.

**R95.4 — Por eso Volver tiene que estar.** Si la pantalla siguiente no permite volver a la anterior, el editor no ofrece el avance automático en esa pantalla. Un avance irreversible sobre un clic equivocado es peor que no tener la función.

**R95.5 — No cambia la semántica del cuestionario.** Es presentación: las mismas preguntas, en el mismo orden, con los mismos flujos. Así que el motor gemelo no cambia; lo único que tiene que acompañar del lado Python es la validación del campo nuevo en `cuestionario.py`, para que el servidor acepte la definición.

## C96 — Encuestadores que intervinieron en cada caso

Este no necesita capturar nada: `invoke.respuesta` ya guarda `participante_id` y `registrada_en` en cada fila. Es exportar lo que ya hay.

**R96.1 — Archivo adicional de la exportación**, no columnas en la base. El grano es distinto — una fila por caso y encuestador, no una por caso — y meterlo en el archivo principal obligaría a inventar columnas `encuestador_1`, `encuestador_2` sin saber cuántas hacen falta.

**R96.2 — Una fila por caso y encuestador**, con: identificador del caso, encuestador, cuántas preguntas respondió, primera y última respuesta suya, y la duración neta de sus tramos en ese caso (de C94).

**R96.3 — Se cuentan variables distintas, no filas.** Una respuesta corregida escribe una fila nueva: quien contestó P1 y después la cambió respondió una pregunta, no dos.

**R96.4 — Si dos encuestadores contestaron la misma pregunta, le cuenta a los dos.** Es un registro de trabajo hecho, no un reparto de la base final. Por eso la suma de las columnas puede superar la cantidad de variables del cuestionario, y está bien que así sea.

**R96.5 — Ordenado por caso y, dentro del caso, por la primera respuesta de cada uno**, que es el orden en que intervinieron.

## C97 — Guardar activo solo con cambios pendientes

El pedido es chico y el riesgo es puntual: **un botón apagado mientras hay cambios sin guardar es peor que el botón siempre prendido**, porque la persona le cree y cierra la pestaña. Todo lo que sigue apunta a que eso no pase.

**R97.1 — El estado sale de comparar, no de contar ediciones.** El editor guarda la definición tal como la trajo y compara la actual contra esa copia. El botón está activo si difieren.

La alternativa — marcar «sucio» en cada controlador que modifica algo — es la que produce falsos negativos: alcanza con que un camino de edición nuevo se olvide de marcar y el botón queda apagado con cambios adentro. Comparar no se puede olvidar.

**R97.2 — La comparación es sobre la definición normalizada**, no sobre el texto del JSON: el orden de las claves o un espacio no pueden encender el botón, ni apagarlo.

**R97.3 — Deshacer hasta el estado original lo apaga de nuevo.** Sale solo de comparar, y es el comportamiento correcto: si quedó igual que lo guardado, no hay nada que guardar.

**R97.4 — Si el guardado falla, el botón vuelve a quedar activo.** Un error de red no puede dejar la pantalla diciendo que está todo guardado.

**R97.5 — El aviso al salir de la página con cambios se mantiene.** El botón apagado no lo reemplaza: son dos protecciones distintas y la segunda es la que salva cuando la primera se equivoca.

**R97.6 — Apagado, el botón explica por qué**: «No hay cambios para guardar». Un botón gris sin explicación se lee como un error del sistema.

## C98 — Pregunta oculta

**R98.1 — `oculta`, booleano en la pregunta**, por omisión apagado.

**R98.2 — No se muestra al encuestador, desde el momento en que se oculta.** No aparece en pantalla y no se puede contestar.

**R98.3 — No se ejecutan sus flujos ni sus condiciones.** Las reglas de salto que cuelgan de ella no corren.

### Lo que hace que esto sea seguro

**R98.4 — El editor no deja ocultar una pregunta que otra referencia.** Esta es la regla central del pedido.

Si P12 tiene la condición `P5 == 1` y se oculta P5, P5 nunca se contesta, la condición nunca se cumple y **P12 desaparece sin que nadie lo haya pedido**. No falla nada, no hay error: una rama entera del cuestionario deja de existir en silencio y se descubre mirando la base, con el campo terminado.

La referencia puede estar en más lugares de los que parece, y hay que revisarlos todos:

| Dónde | Qué es |
| --- | --- |
| Condiciones de visualización y reglas de flujo | El caso obvio |
| `opciones_desde`, `filas_desde` | Opciones o filas que salen de otra pregunta |
| `cascada_de` | La pregunta en cascada depende de la anterior |
| `precargar` | Precarga de valores de otra pregunta |
| Preguntas de tipo `formula` | La fórmula la nombra |
| **Cuotas de tipo `pregunta`** | Una cuota sobre una pregunta oculta no se llena nunca |

La cuota es la más traicionera, porque no está en el cuestionario sino en la configuración del estudio: se puede ocultar la pregunta sin ver jamás la cuota que depende de ella.

**R98.5 — El rechazo dice quién la referencia.** No alcanza con «no se puede ocultar»: el mensaje nombra los elementos que la usan, para que se puedan arreglar primero.

### Lo que ya se respondió

**R98.6 — Las respuestas ya recogidas quedan.** `invoke.respuesta` es inmutable y lo contestado es un hecho. La variable sigue en la exportación, con valor en los casos que la contestaron y vacía en los posteriores. Ocultar no borra.

**R98.7 — La variable sigue en el diccionario.** Una pregunta oculta no es una pregunta eliminada: el diccionario tiene que seguir explicando qué es esa columna.

**R98.8 — No cuenta para la duración estimada ni para los avisos de fatiga de C83.** No se lee, así que no lleva tiempo.

Por la regla 9, `oculta` va en `cuestionario.py` y en `motor.js`, con su caso en `tests/compartidos/`.

## C99 — Inactividad

La medición está definida en el reloj compartido. Acá va lo que se ve y lo que pasa.

### La tolerancia

**R99.1 — Minutos, por estudio.** Un campo en el estudio, **con 5 minutos por omisión**: clasificar una llamada lleva uno o dos, agendar otro tanto, y cinco deja margen sin volverse decorativo. Se cambia en caliente, sin desplegar.

**R99.2 — Cambiar la tolerancia no reescribe el pasado.** Los tramos ya registrados quedan como están. La tolerancia nueva rige para los que empiezan después.

### Lo que ve el encuestador

**R99.3 — Al cruzar la tolerancia aparece una advertencia en su pantalla**, visible pero no modal: no puede taparle el caso que tiene abierto.

**R99.4 — Y pasa a pausa, con motivo «inactividad».** Un evento `estado_participante` con `estado: 'pausa'`. El motivo tiene que estar: una pausa sin explicación en el informe del día no se distingue de una que el encuestador pidió.

Esto importa para el discador: un encuestador quieto que sigue contando como disponible infla el objetivo del pacer y produce llamadas que nadie atiende.

**R99.5 — El caso no se le quita.** Sigue siendo suyo, en el mismo estado. Puede estar escribiendo una nota larga o buscando un dato; sacarle el caso por estar quieto cinco minutos es resolver un problema creando otro.

**R99.6 — La primera interacción lo saca de la pausa automática** y lo devuelve al estado que tenía. Solo la automática: una pausa que el encuestador pidió se termina cuando él la termina. Si no, el sistema lo deja en pausa sin que lo sepa y deja de recibir llamadas sin entender por qué.

### Lo que ve el supervisor

**R99.7 — En la sala, el tiempo inactivo acumulado del día en la card de cada encuestador**, junto a los otros indicadores.

**R99.8 — Y quién está inactivo ahora**, con hace cuánto. Es lo que permite actuar en el momento, que es cuando sirve.

**R99.9 — En los tableros de gestión**, el tiempo inactivo como un indicador más, por encuestador y por estudio.

### El informe

**R99.10 — Exportable, filtrado por fecha y por estudios**: uno, varios o todos. Una fila por encuestador y día, con tiempo logueado, tiempo asignado, tiempo inactivo y cantidad de tramos.

La cantidad de tramos importa tanto como el total: veinte minutos en un tramo es alguien que se fue; veinte minutos en quince tramos es otra cosa, y se corrige distinto.

## Criterios de aceptación

En `tests/test_c91_c99.py`, `tests/js/` y `tests/compartidos/` según corresponda.

### El reloj (C94 y C99)

1. **Tiempo asignado = duración neta + inactividad**, para todo caso y todo encuestador. Este es el criterio que ata los dos pedidos. — `test_el_reloj_cierra`
2. Con tolerancia de 3 minutos y una parada de 10, el tiempo inactivo son **600 segundos**, no 420. — `test_la_inactividad_se_cuenta_entera`
3. Un encuestador quieto con llamada activa **no acumula inactividad**. — `test_en_llamada_no_hay_inactividad`
4. Un encuestador quieto **sin caso asignado** no acumula inactividad. — `test_sin_caso_no_hay_inactividad`
5. Tipear una respuesta abierta durante ocho minutos, sin cambiar de pantalla, **no dispara la advertencia**: el latido informa la interacción. — `test_tipear_cuenta_como_actividad`
6. Un tramo inactivo genera **exactamente dos eventos**, no uno por latido. — `test_dos_eventos_por_tramo`
7. El `inactividad_iniciada` lleva `ocurrido_en` en la última interacción, no en el latido que lo detectó. — `test_el_tramo_arranca_en_la_interaccion`
8. Una sesión que vence con un tramo abierto lo cierra con la hora del último latido. — `test_la_sesion_vencida_cierra_el_tramo`

### C91 enunciados

9. Un `enunciado` no genera columna en la exportación ni fila en `invoke.respuesta`. — `test_c91_no_ocupa_variable`
10. Acepta condición de visualización y **no aparece** en los selectores de pregunta previa. — `test_c91_se_muestra_condicional`, `test_c91_no_es_referenciable`
11. Sus palabras cuentan en la duración estimada de C83. — `test_c91_cuenta_en_la_duracion`

### C92 mayúsculas

12. `José` sale `JOSE` y `Muñoz` sale `MUÑOZ`. — `test_c92_mayuscula_sin_tildes_con_enie`
13. Las etiquetas de opciones y los nombres de variable **no cambian**. — `test_c92_solo_las_abiertas`
14. El texto guardado en `invoke.respuesta` queda idéntico después de exportar. — `test_c92_no_toca_el_dato`

### C93 suplentes

15. Con titular y suplente en **guías distintas** del mismo estudio, la caída del titular activa al suplente. — `test_c93_empareja_por_estudio`
16. Un estudio que hoy tiene los dos en la misma guía **sigue funcionando igual**. — `test_c93_no_rompe_lo_anterior`
17. Una ranura con dos suplentes los activa en orden, uno tras otro. — `test_c93_cadena_ordenada`
18. Un suplente cuya ranura no corresponde a ningún titular **se rechaza en la carga**, con el motivo. — `test_c93_valida_el_titular`
19. En modo por cuota, el suplente elegido coincide en todas las cuotas activas de `area` y `propiedad`. — `test_c93_cuota_coincide`
20. Una cuota de tipo `pregunta` **no participa** de la elección. — `test_c93_cuota_por_pregunta_se_ignora`
21. Una disposición con `activa_sustituto` en el diccionario pero anulada en el estudio **no levanta suplente**, y al revés. — `test_c93_anulacion_por_estudio`
22. El modo no se puede cambiar con el estudio con intentos. — `test_c93_el_modo_se_congela`
23. Cada relevo escribe un `suplente_activado` con el caso caído, el que entra y el modo. — `test_c93_queda_el_hecho`
24. Sin candidato, el caso queda cerrado y el tablero cuenta el reemplazo no cubierto. — `test_c93_sin_suplentes`

### C94 duración neta

25. Un caso que pasa por tres encuestadores suma los tres tramos. — `test_c94_suma_los_tramos`
26. Un caso que nadie trabajó exporta **vacío, no cero**. — `test_c94_sin_trabajo_es_nulo`
27. Una escucha de supervisor no cambia la duración neta. — `test_c94_la_escucha_no_suma`

### C95 avance automático

28. Con una pantalla de una pregunta `simple`, responder avanza sin tocar nada más. — `tests/js/avance.test.mjs`
29. Agregar una segunda pregunta apaga la casilla y avisa. — `test_c95_se_apaga_sola`
30. Una pantalla con un enunciado y una simple **sí** califica. — `test_c95_el_enunciado_no_cuenta`
31. Si la pantalla siguiente no permite volver, el editor no ofrece la casilla. — `test_c95_exige_volver`

### C96 intervenciones

32. Dos encuestadores en un caso dan dos filas, con sus conteos. — `test_c96_una_fila_por_encuestador`
33. Una respuesta corregida por la misma persona cuenta **una** pregunta. — `test_c96_cuenta_variables_distintas`
34. La misma pregunta contestada por dos personas le cuenta a las dos. — `test_c96_cuenta_a_los_dos`

### C97 Guardar

35. Recién abierto, el botón está apagado. Con un cambio, activo. Deshaciendo el cambio, apagado. — `tests/js/guardar.test.mjs`
36. Reordenar claves del JSON sin cambiar contenido **no** enciende el botón. — `test_c97_compara_normalizado`
37. Un guardado que falla deja el botón activo. — `test_c97_el_error_reactiva`

### C98 oculta

38. Una pregunta oculta no se muestra y no ejecuta sus flujos. — `tests/compartidos/oculta.json`
39. El editor **rechaza** ocultar una pregunta referenciada por una condición, por `opciones_desde`, por `filas_desde`, por `cascada_de`, por `precargar`, por una `formula` **y por una cuota de tipo `pregunta`**, y en cada caso nombra quién la usa. — `test_c98_bloquea_referenciadas` (un caso por fuente)
40. Las respuestas anteriores siguen en la exportación y la variable sigue en el diccionario. — `test_c98_no_borra_nada`

### C99 inactividad

41. Al cruzar la tolerancia aparece la advertencia y el participante queda en `pausa` con motivo «inactividad». — `test_c99_avisa_y_pausa`
42. El caso **sigue asignado** al mismo encuestador. — `test_c99_conserva_el_caso`
43. La primera interacción lo saca de la pausa automática; una pausa pedida por él **no** se deshace sola. — `test_c99_solo_la_automatica_se_deshace`
44. El informe filtra por fecha y por un estudio, varios o todos, y trae tramos además de total. — `test_c99_informe`

## Despliegue

### Lo que toca

| Pieza | Qué cambia |
| --- | --- |
| Base | Tres tipos de evento nuevos (`inactividad_iniciada`, `inactividad_terminada`, `suplente_activado`); columnas en `invoke.estudio` (modo de suplentes, tolerancia de inactividad); indicador de guía de suplentes; tabla de anulación de `activa_sustituto` por estudio; cambio de `tg_caso_nace()`, `activar_siguiente_sustituto()` y `caso_sustituto_idx` para emparejar por estudio |
| Cuestionario | Tipo `enunciado`, campo `oculta` en la pregunta, campo `avance_automatico` en la pantalla — en `cuestionario.py`, `motor.js` y `tests/compartidos/` |
| Cloud Function `api` | Opciones de exportación, archivo adicional de C96, informe de inactividad, validación de ocultamiento, carga de guía de suplentes |
| Cloud Run `sala` | Detectar el cruce de la tolerancia en el latido y escribir los eventos |
| Hosting | Editor (enunciado, oculta, avance automático, botón Guardar), estación (advertencia), sala (card e inactivos), tableros, Administración |

Va con su `docs/DESPLIEGUE - C91 a C99 editor, exportación, suplentes e inactividad.md`, sumado a `GUIAS` en `tests/test_despliegue_doc.py` **y** en `scripts/verificar_despliegues.py` (regla 14).

### El `CHECK` de `invoke.evento` es el riesgo del despliegue

Agregar tres tipos de evento obliga a rehacer el `CHECK (tipo IN (...))` de `invoke.evento`, que es la tabla más grande del sistema. Un `DROP CONSTRAINT` + `ADD CONSTRAINT` común **recorre la tabla entera con un lock exclusivo**: mientras tanto no entra ningún evento, y es el mismo problema que el índice de la `0041`, pero peor, porque escala con todo el histórico.

Se hace en dos tiempos:

1. `ADD CONSTRAINT ... NOT VALID` en la migración. Es instantáneo, no recorre nada, y ya rechaza los tipos inválidos que lleguen de ahí en adelante.
2. `VALIDATE CONSTRAINT` en un paso aparte, **fuera de la transacción de la migración y fuera de horario de sala**. El `VALIDATE` recorre la tabla pero toma un lock que **no bloquea las escrituras**.

Si se hace de una sola vez, en horario, la sala se frena.

### El orden

1. Migración, con el `CHECK` en `NOT VALID`.
2. Cloud Function `api`.
3. Cloud Run `sala`.
4. Hosting. **Todos los puestos tienen que recargar**: un puesto con el `motor.js` anterior no entiende `enunciado` ni `oculta` y arma un recorrido distinto del que valida el servidor.
5. `VALIDATE CONSTRAINT`, fuera de horario.

### Con C90

C90 (tope global de llamadas simultáneas) está escrito y sin implementar. No chocan: C90 reescribe `tg_evento_validar_discado()` y esto no lo toca. Lo único compartido es el número de migración, así que el que salga segundo toma el siguiente.

### Costo

**Cero en infraestructura.** Lo único que crece es el registro de eventos: dos filas por tramo inactivo, que con veinte encuestadores y diez tramos por día son cuatrocientas filas diarias. Nada.

El diseño de escribir por tramo y no por latido es justamente lo que lo mantiene en cero: un evento por latido serían casi un millón de filas al mes.

## Decisiones tomadas

No quedan preguntas abiertas. Lo que se discutió se resolvió antes de cerrar el documento, con el motivo, para que no se vuelva a decidir durante la implementación.

| Decisión | Por qué |
| --- | --- |
| La inactividad se cuenta **entera**, desde la última interacción | Así tiempo asignado = duración neta + inactividad, y los tableros cierran |
| La advertencia **avisa y pasa a pausa** | Un encuestador quieto que cuenta como disponible infla el objetivo del pacer |
| Pero **no se le quita el caso** | Puede estar escribiendo una nota; sacarle el caso crea otro problema |
| Los suplentes salen de una **guía marcada como tal** | Separa muestra titular de reserva y deja contar cuántos quedan |
| Uno a uno **es el mecanismo que ya existe** | Una ranura con un solo suplente. No hay que construir un segundo camino |
| El emparejamiento pasa de guía a **estudio + ranura** | Con la reserva en otra guía, el filtro por `guia_id` no la encuentra nunca |
| Las cuotas de tipo `pregunta` **no participan** del modo por cuota | Un caso sin entrevistar no tiene respuestas: no hay con qué compararlo |
| Mayúscula **sin tildes pero con Ñ** | `MUNOZ` es otro apellido que `MUÑOZ`: la eñe no es un acento |
| Las mayúsculas son opción **de la exportación**, no del estudio | La misma base se baja para codificar y para entregar |
| El tipo nuevo se llama **`enunciado`**, no `texto` | Toda pregunta ya tiene una propiedad `texto`; convivir sería confuso |
| Un enunciado **no ocupa variable** pero **sí** admite condición de visualización | No es un dato, pero mostrarlo solo a algunos es útil |
| El avance automático es **sin retardo** | El valor es el ritmo; un retardo de seguridad se lo come. Para el error está Volver |
| El editor **bloquea** ocultar una pregunta referenciada | Es la única forma de que una rama no desaparezca en silencio |
| Guardar sale de **comparar definiciones**, no de marcar ediciones | Comparar no se puede olvidar; marcar sí, y el falso negativo pierde trabajo |
| C96 es un **archivo adicional** | El grano es caso × encuestador, no caso |

### Lo que queda explícitamente fuera

**Combinar modos de suplentes en un mismo estudio.** Un estudio elige uno. Mezclar criterios en la misma muestra hace que el informe de campo no pueda explicar cómo se armó.

**Reponer la guía de suplentes desde el sistema.** Si la reserva se agota, se carga otra guía. Generar suplentes automáticamente desde el marco es otro pedido.

**Mostrar la inactividad en vivo al propio encuestador** (un cronómetro en su pantalla). Está la advertencia al cruzar la tolerancia; un contador permanente vigilando es otra cosa, y no se pidió.

**Arreglar `invoke.latido` para que sea un hecho.** Sigue siendo operativa y se sigue pisando. Lo que se persiste son los tramos, no los latidos.
