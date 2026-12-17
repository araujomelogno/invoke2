# INVOKE 2 — C60 a C62: reclasificar, duplicados y el atajo de la sala

Dec 17, 2026 · @Equipos

Tres pedidos independientes entre sí, escritos contra `main` en la migración `0029`. Se numeran a continuación de C59. El primero es el único que toca datos ya registrados; los otros dos son chicos.

## El pedido

Tres cosas sueltas que salieron de usar el sistema:

- **C60.** Cuando una entrevista quedó clasificada mal, no hay forma de corregirla. Lo único que existe hoy es promover una parcial a completa; para todo lo demás, el error queda.
- **C61.** Una muestra con el mismo teléfono en dos casos se carga sin que nadie avise. Después se llama dos veces a la misma persona y los dos intentos cuentan.
- **C62.** El supervisor ve en la sala cómo está cada encuestador — estado, red, caso en curso — pero no cuánto lleva hecho. Para eso tiene que irse al tablero.

### Objetivos

1. Que un error de clasificación se pueda corregir **sin tocar la historia**: el intento sigue registrado, la corrección es un hecho nuevo, y los reportes se recalculan solos.
2. Que un estudio pueda **exigir** que no haya teléfonos repetidos, cuando el diseño muestral lo pide.
3. Que el supervisor vea el rendimiento de un encuestador **sin cambiar de pantalla**.

### No-objetivos

- **Editar o borrar hechos.** El log de eventos es inmutable (ADR-002) y sigue siéndolo. Corregir es agregar, nunca sobrescribir.
- **Corregir la disposición de teléfono.** Queda afuera: la corrección más frecuente de ese lado — el falso positivo de contestador — ya la resuelve `reclasificacion_amd`, y cambiar un «contesta» por otra cosa dejaría huérfana la disposición de encuesta de ese intento (regla 3: solo 4 habilita encuesta).
- **Deduplicar muestras ya cargadas.** C61 actúa en la carga. Lo que ya está en la base no se toca.
- **Un tablero nuevo.** C62 es un atajo de interfaz sobre datos que ya existen, no una pantalla de análisis: para comparar la sala entera están los tableros.

### Historias de usuario

**Supervisor**

- Como supervisor, cuando descubro que un caso quedó como Rechazada y en realidad fue una completa, quiero corregirlo y que la ficha técnica lo refleje.
- Como supervisor, quiero encontrar el caso a corregir buscando por teléfono, fecha, estudio o encuestador, porque casi nunca tengo el número de caso a mano.
- Como supervisor, quiero ver cuántas completas lleva un encuestador tocando su tarjeta, sin salir de la sala que estoy mirando.

**Coordinación**

- Como coordinador, cuando cargo una muestra que no debería tener repetidos, quiero que el sistema me rechace las filas duplicadas y me diga cuáles son, en lugar de enterarme cuando un respondente se queja de que lo llamaron dos veces.

**Investigación**

- Como investigador, quiero que una corrección hecha después de cerrar el estudio quede visible, para saber que el informe que entregué cambió y poder avisar.

## C60 — Corregir la disposición de encuesta de un intento

### El mecanismo ya existe, dos veces

Esto parecía chocar con ADR-002 y no choca: el patrón de corregir sin editar ya está en el sistema.

| Dónde | Cómo corrige |
| --- | --- |
| `supervision.py::promover_parcial` | Escribe un **evento nuevo** de `disposicion_encuesta` con `{"codigo": 3, "origen": "promocion", "desde": 7, "motivo": …}`. El hecho viejo queda |
| `reclasificacion_amd` | Tipo de evento dedicado a corregir un falso positivo de contestador, con índice único por llamada |

C60 es **generalizar el primero**: el mismo evento, con `origen: 'reclasificacion'`, para cualquier disposición de encuesta y no solo para promover una parcial.

Y sale gratis bastante de lo demás: `reconstruir_caso_estado` reproduce los eventos en orden, así que la proyección se corrige sola; `cuota_avance` se calcula en vivo, así que las cuotas también; y los reportes se calculan sobre eventos y nunca sobre proyecciones (ADR-002), así que la ficha técnica refleja la corrección sin que nadie recalcule nada.

### Decisiones tomadas

- **Solo la disposición de encuesta.** La de teléfono no se toca.
- **Se corrige el intento, no el caso.** Las disposiciones son de la llamada: un caso con seis intentos tiene seis. La búsqueda devuelve intentos, y el supervisor elige cuál.
- **Se puede corregir un estudio cerrado**, con la corrección marcada para que se sepa que el informe cambió.
- **Nunca se edita ni se borra.** El intento original queda tal cual, para siempre.

### Requisitos

**P0**

**R60.1 — La corrección es un hecho nuevo.** Un evento `disposicion_encuesta` con `origen: 'reclasificacion'`, el código nuevo, `desde` con el código anterior, un **motivo obligatorio** y quién la hizo. Misma forma que `promover_parcial`, que pasa a ser un caso particular de esto.

- [ ] `reconstruir_caso_estado` reproduce la corrección: reconstruir un caso corregido da el mismo estado.
- [ ] La corrección **no cuenta como intento nuevo**. Los intentos del caso no cambian.
- [ ] Se puede corregir una corrección. Vale el último evento, y la cadena entera queda en el log.

**R60.2 — Qué cambios se permiten.** No cualquiera a cualquiera. La base lo hace cumplir (regla 3):

| Regla | Por qué |
| --- | --- |
| El intento tiene que tener disposición de teléfono **4** | Sin contacto no hay disposición de encuesta que corregir |
| El código nuevo tiene que existir en la **versión de diccionario del estudio** | Regla 12: un estudio fija su versión al activarse |
| El código nuevo tiene que ser visible para el encuestador, o estar explícitamente habilitado para supervisión | Evita que una corrección meta un estado interno |
| Si la disposición nueva tiene `efecto_caso` distinto del anterior, **se avisa antes de confirmar** qué va a pasar con el caso | Pasar de `cerrar` a `reabrir` devuelve el caso al pool. A veces es lo buscado y a veces no |

- [ ] Un intento sin disposición de teléfono 4 no se puede corregir: la API responde 409 y lo dice.
- [ ] Una disposición que no está en la versión del estudio se rechaza.

**R60.3 — La búsqueda.** Buscar el intento por **teléfono** (normalizado, escrito como sea), **rango de fechas**, **estudio** y **encuestador**, combinables. Reutiliza `invoke.detalle_llamadas`, de C32, que ya tiene exactamente esos filtros y las etiquetas de la versión de diccionario correcta.

- [ ] Cada fila muestra fecha, caso, encuestador, las dos disposiciones y si ya fue corregida.
- [ ] Desde la fila se abre la corrección, sin perder la búsqueda.

**R60.4 — El estudio cerrado se marca.** Corregir un intento de un estudio cerrado está permitido, pero el estudio queda con una marca de que **sus números cambiaron después del cierre**, con la fecha de la última corrección y cuántas hubo.

- [ ] La marca se ve en la lista de estudios y en la ficha técnica.
- [ ] Al confirmar la corrección, la pantalla avisa que el estudio está cerrado y que su informe pudo haberse entregado.
- [ ] La marca no se borra sola: alguien tiene que darla por revisada, y queda registrado quién.

Es lo que convierte una corrección silenciosa en una que alguien puede comunicar al cliente antes de que la encuentre él.

**R60.5 — Quién puede.** Supervisores y administradores, solo de estudios a los que tienen acceso. Mismo criterio que la promoción de parciales.

**R60.6 — El historial, a la vista.** En la ficha del caso, las correcciones se ven junto a los intentos: qué decía antes, qué dice ahora, quién y por qué.

**P1**

**R60.7 — Corregir varios a la vez.** Elegir varias filas de la búsqueda y aplicarles la misma corrección con un solo motivo. Para el caso típico: un encuestador que clasificó mal toda una tarde.

**R60.8 — Las correcciones, contadas.** En el tablero, cuántas correcciones hubo por estudio y por encuestador. Muchas correcciones sobre el mismo encuestador es una señal de capacitación, no de supervisión.

**P2**

- Corregir la disposición de teléfono, con las consecuencias en cascada resueltas.
- Que el encuestador vea que le corrigieron un intento suyo, como devolución.

### Riesgo

El riesgo no es perder datos — no se borra nada — sino **que se corrija de más**. Una herramienta que permite convertir cualquier cosa en Completa es una herramienta para inflar la tasa de respuesta, con o sin mala intención. Por eso el motivo es obligatorio, queda con nombre y fecha, y R60.8 lo hace contable. Si el número de correcciones crece, el problema no es el sistema.

### Costo

**Cero.** No agrega infraestructura ni llamadas.

## C61 — Impedir teléfonos duplicados en un estudio

### Qué pasa hoy

El único control de unicidad que existe es este, en la migración `0003`:

```sql
UNIQUE (caso_id, numero_normalizado)
```

Es decir: **el mismo número dos veces en un mismo caso**. Entre casos distintos del mismo estudio no hay nada. Hay un índice `(estudio_id, numero_normalizado)`, pero sin unicidad: existe para buscar, no para restringir.

Así que cargar una muestra con el mismo teléfono en dos casos funciona, no avisa nada, y después el sistema llama dos veces a la misma persona por dos casos distintos, gastando dos intentos y una paciencia.

**El comportamiento por defecto que pide este pedido ya es el de hoy.** Lo que se agrega es la posibilidad de **prohibirlos**.

### Decisiones tomadas

- Un parámetro del estudio, **apagado por defecto**: los duplicados se siguen permitiendo salvo que alguien decida lo contrario.
- Con el parámetro encendido, la carga **rechaza** la fila duplicada. No la carga y avisa, como ya hace con las demás filas que no entran.
- El alcance es **el estudio entero**, no la carga: un número que ya está en una guía anterior del mismo estudio también cuenta como duplicado.

### Requisitos

**P0**

**R61.1 — El parámetro.** Campo nuevo en `invoke.estudio`, booleano, «impedir teléfonos repetidos en este estudio». Los estudios que ya existen quedan **apagados**: nada cambia para lo que ya está andando.

**R61.2 — El rechazo en la carga.** Con el parámetro encendido, una fila cuyo teléfono ya esté en el estudio no se carga. Se suma a la lista de rechazadas que la carga ya devuelve, con el mismo formato (`{"linea": n, "motivo": …}`), y el motivo dice **con qué caso choca**, no solo que está repetido.

- [ ] Cuenta como duplicado tanto contra los casos que ya estaban en el estudio como contra las filas anteriores del mismo archivo.
- [ ] Una fila con varios teléfonos se rechaza si **alguno** ya está en el estudio, y el motivo dice cuál.
- [ ] El resto de la carga sigue: una fila rechazada no voltea el archivo entero, igual que hoy.
- [ ] La comparación es sobre `numero_normalizado`, así que `099 123 456` y `+598 99 123 456` son el mismo número.

**R61.3 — Que se pueda ver antes de cargar.** El resumen previo de la carga dice cuántas filas se van a rechazar por duplicado, antes de confirmar. Enterarse después de cargar media muestra es el peor momento.

**R61.4 — Los números agregados a mano también.** Con el parámetro encendido, agregar durante una llamada un teléfono que ya está en otro caso del estudio se rechaza, con el mismo mensaje. Si no, el parámetro se evade sin querer.

**P1**

**R61.5 — Ver los duplicados que ya hay.** Un listado de números repetidos en el estudio, para los estudios que se cargaron antes de prender el parámetro. No los corrige — eso es un no-objetivo — pero deja verlos y decidir.

**R61.6 — Avisar al prender.** Prender el parámetro en un estudio que ya tiene duplicados avisa cuántos hay, y aclara que el parámetro rige **de ahí en adelante**: no borra ni fusiona nada.

**P2**

- Detectar duplicados **entre estudios**, para avisar que a una persona la están llamando dos operativos a la vez.
- Fusionar dos casos con el mismo teléfono en lugar de rechazar la fila.

### Una pregunta de diseño muestral, no de software

Vale la pena que Equipos tenga clara la respuesta antes de prender el parámetro: **cuándo un teléfono repetido es un error y cuándo no**.

En una muestra de hogares, dos casos con el mismo número casi siempre son un error de la muestra. En una de empresas, la misma central puede atender a varios contactos distintos y cada uno es un caso legítimo. Por eso el parámetro es por estudio y no una regla global, y por eso viene apagado.

### Costo

**Cero.** La verificación usa el índice `telefono_estudio_numero_idx`, que ya existe, así que ni siquiera encarece la carga.

## C62 — Las completas de un encuestador, desde su tarjeta

### Qué pasa hoy

La tarjeta de cada puesto en la sala muestra el estado operativo: en qué estado está y hace cuánto, el caso en curso, cuántos devolvió, la calidad de la red (pérdida, jitter, códec, TURN) y los botones de escuchar, susurrar y cerrar sesión. Todo eso es **cómo está ahora**.

Lo que no muestra es **cuánto lleva hecho**. Para eso el supervisor tiene que irse al tablero, elegir el estudio, filtrar por persona y volver.

### Por qué es barato

C54 dejó las dos funciones que hacen falta, ya parametrizadas por participante:

| Función | Qué devuelve |
| --- | --- |
| `invoke.mis_numeros(p_participante, p_desde, p_hasta, p_estudio)` | Completas, horas de sesión y horas en llamada, por estudio |
| `invoke.mis_llamadas(p_participante, p_desde, p_hasta, p_estudio)` | Las llamadas con sus dos disposiciones, del detalle de C32 |

La versión del supervisor son **las mismas funciones con otro identificador de participante**, más el control de permisos. No hay consulta nueva ni migración.

### Decisión

Tarjeta por tarjeta, como atajo de interfaz. Para comparar la sala entera están los tableros, y este pedido no los reemplaza.

### Requisitos

**P0**

**R62.1 — El panel.** Al tocar la tarjeta de un encuestador conectado, se abre un panel con **la misma información que el encuestador ve de sí mismo** en su sección: completas, horas de sesión, horas en llamada y el detalle de sus llamadas con las dos disposiciones.

- [ ] Acotado al estudio que el supervisor está mirando y al turno de hoy. Para otros rangos está el tablero.
- [ ] Las etiquetas de disposición salen de la versión de diccionario del estudio, igual que para el encuestador.
- [ ] Se cierra sin perder la sala: al volver, la vista sigue donde estaba y los datos en vivo siguen actualizándose.

**R62.2 — Los botones que ya están no se pierden.** Escuchar, susurrar, dejar y cerrar sesión siguen a un clic desde la tarjeta. Si abrir el panel los esconde, el atajo cuesta más de lo que ahorra.

- [ ] Tocar la tarjeta abre el panel; tocar un botón hace lo del botón. No se pisan.

**R62.3 — Quién puede.** Supervisores y administradores, solo de los estudios a los que tienen acceso. Un encuestador no ve los números de otro.

**P1**

**R62.4 — Comparar sin irse.** Junto al número del encuestador, el promedio de la sala en ese turno. Un número suelto no dice nada; al lado del promedio, sí.

**P2**

- Que el panel sirva también para un encuestador desconectado, buscado por nombre.

### Costo

**Cero.**

## Métricas, preguntas abiertas y despliegue

### Cómo se sabe que funcionó

| Indicador | Qué diría |
| --- | --- |
| **Correcciones por mes** (C60) | Si son muchas y se concentran en pocos encuestadores, el problema es de capacitación. Si se reparten parejo, puede ser el cuestionario o el diccionario |
| **Correcciones sobre estudios cerrados** | Cada una es un informe entregado que cambió. Deberían ser pocas; si no lo son, el estudio se está cerrando antes de tiempo |
| **Filas rechazadas por duplicado** (C61) | En un estudio con el parámetro prendido, es la medida de qué tan sucia venía la muestra |
| **Uso del panel de la tarjeta** (C62) | Si nadie lo abre, el atajo no era el problema |

### Preguntas abiertas

|  | Pregunta | Quién responde | ¿Bloquea? |
| --- | --- | --- | --- |
| **P-C60** | ¿Hay un plazo después del cual un estudio cerrado ya no se corrige, o queda abierto para siempre? | Equipos. Por defecto: sin plazo, con la marca de R60.4 | No |
| **P-C60b** | ¿Quién da por revisada la marca de un estudio corregido: supervisión, investigación o dirección? | Equipos. Por defecto: investigación, que es quien entrega | No |
| **P-C61** | ¿El parámetro se puede cambiar con el estudio activo y la muestra ya cargada? | Equipos. Por defecto: sí, rige de ahí en adelante (R61.6) | No |
| **P-C62** | ¿El panel se limita al turno de hoy o deja elegir rango? | Equipos. Por defecto: el turno de hoy; para el resto están los tableros | No |

### Dependencias

Todo se apoya en lo que ya está en `main`, migración `0029`:

- **C60** reutiliza la forma de `promover_parcial` y los filtros de `invoke.detalle_llamadas` (C32).
- **C61** reutiliza la lista de rechazadas de la carga y el índice `telefono_estudio_numero_idx`.
- **C62** reutiliza `invoke.mis_numeros` y `invoke.mis_llamadas` (C54).

Ninguno depende de los otros dos: se pueden implementar y desplegar por separado, en cualquier orden.

### Orden sugerido

1. **C62** primero: es el más chico, no toca la base y le da al supervisor algo útil el mismo día.
2. **C61** después: una columna, una verificación en la carga y el aviso en el resumen previo.
3. **C60** al final, con tiempo: es el único que toca cómo se cuentan los resultados, y el único donde un error se propaga a la ficha técnica.

### Despliegue

**C60 y C61** traen una migración cada uno (la columna del parámetro, el evento de reclasificación con su validación y la marca del estudio corregido). **C62** es solo Functions y Hosting. Ninguno corta llamadas: no tocan el PBX ni el pacer.

Cada uno con su guía en `docs/DESPLIEGUE - <nombre>.md` (regla 14). Y para C60, una comprobación que no puede faltar: **corregir un intento de prueba y verificar que la ficha técnica del estudio cambia**. Si el número no se mueve, la corrección quedó escrita pero los reportes no la están leyendo, y eso es peor que no tenerla.

### Costo

**Cero** en los tres. Ninguno agrega infraestructura, llamadas ni almacenamiento.
