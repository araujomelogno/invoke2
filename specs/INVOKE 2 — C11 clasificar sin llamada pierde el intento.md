# INVOKE 2 — C11: clasificar sin llamada pierde el intento

Dec 8, 2026 · @Equipos

Encargo para Claude Code. Un encuestador que clasifica un caso sin haber llamado no genera ningún registro: el intento no existe para los reportes y el caso vuelve a entregarse de inmediato, una y otra vez. Verificado por reproducción contra una base limpia en el commit `4172464`. La decisión de Equipos es **bloquear** la clasificación sin llamada en el navegador, y que la API **falle con 400** en lugar de liberar el caso en silencio.

**Desde el 8 de diciembre el encargo incluye cinco ampliaciones, C12 a C16**, acordadas con Equipos antes de que el sistema tenga encuestadores en uso: un catálogo transversal de propiedades de guía, referencias del cuestionario que no se pueden escribir mal, un armador único de condiciones para cuestionario y cuotas, filtros en todos los listados y gestión de la sesión del encuestador. Van en el mismo pedido; C11 se implementa primero.

## El síntoma

Un encuestador en modo preview clasifica un caso como «6 No contesta» y el sistema le entrega el mismo caso otra vez. Y otra. El encuestador queda en un lazo del que no puede salir, porque cada clasificación devuelve el caso al pool exactamente como estaba.

**Lo grave no es el lazo: es que el intento no existe.** No se escribe ningún evento `disposicion_telefono`, así que ese intento no aparece en la ficha técnica, ni en el reporte de productividad, ni en el CDR. Un encuestador puede trabajar un turno entero clasificando así y los reportes van a mostrar cero intentos para él.

### La reproducción

Contra una base limpia con las 16 migraciones aplicadas y la semilla de demostración, los dos caminos dan resultados opuestos.

**Con `llamada_id`, todo funciona.** El caso queda en `intentos = 1`, `ultima_disp_tel = 6` y `disponible_desde` a las 16:30, que es el inicio de la franja rotada que corresponde a la regla de reintento de «No contesta» (120 minutos, ventana `rotar`). El pedido siguiente devuelve otro caso.

**Sin `llamada_id`, el caso vuelve intacto:**

```
caso asignado = 25
 caso_id |  estado   | asignado_a | intentos | ultima_disp_tel | disponible_desde       | disponible_ya
      25 | pendiente |            |        0 |                 | 2000-01-01 00:00:00+00 | t
caso siguiente = 25
```

`intentos` sigue en cero, no hay disposición, y `disponible_desde` quedó en el valor centinela del alta: el caso está disponible desde siempre.

### Por qué pasa todo el tiempo y no de a ratos

En el despliegue actual esto no es un caso de borde. Mientras el discado al trunk vino fallando — el número salía sin normalizar y Twilio rechazaba el INVITE — **ninguna llamada llegó a originarse**, así que toda clasificación hecha en ese período salió sin `llamada_id` y se perdió.

## Dónde se pierde el intento

El recorrido tiene cuatro escalones y el defecto está en el segundo.

**1. El navegador manda la llamada que no existe.** En `web/js/estacion.js`, `finalizar()` arma el cuerpo con `llamada_id: S.llamada`. `S.llamada` solo toma valor cuando una llamada se origina. Si el encuestador nunca tocó «Llamar», o la originación falló, viaja nulo. El botón «Clasificar», en cambio, se dibuja en la pantalla del caso al lado de «Empezar encuesta», **disponible antes de cualquier llamada**.

**2. La API se saltea el registro en silencio.** En `invoke/servicios/estacion.py`, toda la escritura de la disposición de teléfono cuelga de un `if`:

```python
if llamada_id:
    ya = db.uno(cur, "SELECT ... FROM invoke.evento WHERE llamada_id = %s ...")
    if ya is None:
        if disp_tel is None:
            raise ErrorHttp(400, "falta la disposición de teléfono")
        db.evento(cur, "disposicion_telefono", ...)
```

Con `llamada_id` nulo no entra, no escribe y **no levanta ningún error**. La validación que exige la disposición vive adentro del `if`, así que tampoco protege.

**3. Pero el caso sí se libera.** Unas líneas más abajo, fuera del `if`:

```python
if ce["asignado_a"] == pid and disp_tel != 4:
    db.evento(cur, "caso_liberado", ...)
```

Ese evento desasigna el caso y lo devuelve al pool sin tocar `intentos` ni `disponible_desde`.

**4. El asignador lo entrega de nuevo.** `invoke.pedir_al_pool` ordena por `orden_aleatorio` entre los casos con `disponible_desde <= ahora`. El caso que acaba de volver sigue siendo el de menor orden, así que sale primero.

> El cálculo de la espera de reintento está bien y no hay que tocarlo. `invoke.calcular_proximo_intento` aplica correctamente los 120 minutos y la rotación de franja; el problema es que nunca se lo llama, porque quien lo invoca es el disparador de `disposicion_telefono` y ese evento jamás se escribe.

## En el navegador: bloquear hasta que haya llamada

En `web/js/estacion.js`, el botón «Clasificar» de la pantalla del caso queda **deshabilitado mientras `S.llamada` sea nulo**, y al lado lleva una línea que explica por qué, con la salida disponible:

> Para clasificar el intento hay que haber llamado. Si el teléfono no se puede discar, usá «Devolver a la cola».

No alcanza con esconder el botón: el encuestador tiene que entender qué se espera de él, porque si no va a clasificar mal el intento siguiente para poder avanzar.

**Dónde sí se puede clasificar sin que haya llamada en curso:** cuando la llamada ya terminó. `S.llamada` conserva el identificador después de colgar, así que el flujo normal — llamar, hablar, colgar, clasificar — no cambia en nada. Lo único que se bloquea es clasificar un caso que nunca se intentó.

**Lo que no hay que hacer:** deshabilitar también «Devolver a la cola». Es la única salida que le queda al encuestador y tiene que seguir siempre disponible.

## En la API: fallar con 400, no liberar

El navegador es la conveniencia; la API es la garantía. Un cliente viejo, una pestaña que quedó abierta o un reintento tardío pueden mandar la misma petición sin `llamada_id`, y la API no puede volver a tragarla.

En `invoke/servicios/estacion.py`, `finalizar()` empieza rechazando el caso imposible:

```python
if not llamada_id:
    raise ErrorHttp(400, "no se puede clasificar un intento sin llamada: "
                         "devolvé el caso a la cola")
```

La regla que esto hace cumplir es simple y conviene escribirla en el código: **una disposición de teléfono es el resultado de una llamada.** Sin llamada no hay intento, y sin intento no hay nada que clasificar.

Dos consecuencias que hay que respetar al moverlo:

- La validación `"falta la disposición de teléfono"` queda **fuera** del `if llamada_id`, porque ahora ese `if` ya no puede ser falso.
- El `caso_liberado` del final sigue donde está. Con la guardia nueva, solo se alcanza cuando el intento quedó registrado, que es cuando corresponde liberar.

**Un test por cada mitad.** Uno que compruebe que `finalizar()` sin `llamada_id` responde 400 y **no escribe ningún evento**; otro que recorra el camino completo — originar, clasificar 6, pedir caso — y verifique que el caso sale del pool con `intentos = 1` y `disponible_desde` en el futuro, y que el pedido siguiente devuelve un caso distinto. El segundo es el que habría atajado este defecto.

## El caso que no se puede discar

Bloquear la clasificación sin llamada deja un hueco que hay que cubrir en el mismo cambio: el caso cuyo teléfono **no se puede discar**. Un número mal cargado en la muestra, uno que C9 dejó fuera de lo normalizable, o uno que el encuestador sabe que está mal.

Antes de este cambio ese caso se sacaba del medio clasificándolo, que es justamente lo que lo hacía desaparecer de los reportes. Con el bloqueo, la única salida es «Devolver a la cola», y eso **lo devuelve al pool para que se lo coma el próximo encuestador**. El problema rota, no se resuelve.

La salida es que `saltar_caso()` — que ya existe en `estacion.py` y ya pide motivo — ofrezca un motivo nuevo, **«teléfono no discable»**, y que ese motivo haga dos cosas que el salteo común no hace:

- Empujar `disponible_desde` del caso unas horas, para que no vuelva a aparecer en el mismo turno.
- Dejar el caso listado para la coordinación, que es quien puede corregir el número en la muestra o cerrar el caso.

No es una disposición de teléfono: no hubo intento y no tiene que contar como tal. Es un problema de dato de muestra y se trata como tal.

## Los datos que ya se perdieron

Los intentos que no se registraron **no se pueden reconstruir**. No quedó el evento, no quedó la llamada y nadie sabe qué disposición eligió el encuestador. El log es inmutable y eso corta en las dos direcciones: nadie puede borrar un hecho, y nadie puede inventar uno que no ocurrió.

Lo que sí se puede es **medir el alcance**, porque los casos afectados dejaron una huella reconocible: fueron liberados con motivo «clasificado» y siguen con cero intentos.

```sql
SELECT ce.estudio_id, count(*) AS casos_afectados
FROM invoke.caso_estado ce
WHERE ce.intentos = 0
  AND EXISTS (SELECT 1 FROM invoke.evento e
              WHERE e.caso_id = ce.caso_id AND e.tipo = 'caso_liberado'
                AND e.datos ->> 'motivo' = 'clasificado')
GROUP BY 1;
```

**Qué hacer con el resultado.** Si da cero, el defecto no llegó a producir daño y alcanza con aplicar el arreglo. Si da un número bajo y son del estudio de prueba, también. Si aparecen casos de un operativo real, esos casos simplemente vuelven al pool y se trabajan de nuevo: no hay nada corrupto, hay trabajo que se perdió.

Lo que **no** hay que hacer es escribir eventos retroactivos para «tapar» el hueco. Un intento inventado es peor que un intento faltante, porque entra en las tasas que se le declaran al cliente.

## Criterios de aceptación de C11

- [ ] `POST /api/estacion/finalizar` sin `llamada_id` responde **400** con un mensaje que nombra la salida, y no escribe ningún evento. Un test lo verifica contando los eventos antes y después.
- [ ] El botón «Clasificar» está deshabilitado mientras no haya una llamada, con la explicación visible al lado.
- [ ] «Devolver a la cola» sigue habilitado siempre.
- [ ] Después de colgar, «Clasificar» sigue habilitado: el flujo normal no cambia.
- [ ] Un test recorre originar → clasificar 6 → pedir caso, y verifica que el caso queda con `intentos = 1`, `ultima_disp_tel = 6` y `disponible_desde` en el futuro, y que el pedido siguiente devuelve **otro** caso.
- [ ] `saltar_caso()` acepta el motivo «teléfono no discable», empuja `disponible_desde` y el caso queda listado para coordinación.
- [ ] El laboratorio del Apéndice A recorre el camino de clasificar sin llamada y comprueba que se rechaza.
- [ ] La suite entera sigue verde: `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .`.
- [ ] `docs/manual.md` dice, en la tarea de clasificar del capítulo del encuestador, que no se puede clasificar sin haber llamado y cuál es la salida.

## Fuera de alcance de C11

- **Reconstruir los intentos perdidos.** No hay con qué, y fabricarlos sería peor.
- **El cálculo de la espera de reintento.** `invoke.calcular_proximo_intento` funciona bien; quedó verificado en la reproducción.
- **El asignador.** `invoke.asignar_caso` y `invoke.pedir_al_pool` hacen lo correcto con los datos que reciben.
- **La clasificación automática del sistema.** Cuando la llamada no se conecta, el sistema clasifica solo y siempre tiene `llamada_id`: ese camino no cambia.

## Ampliación: el problema y lo que se busca

Los datos de la guía entran hoy como texto suelto. Cada columna del CSV se guarda con el nombre que trajo, en minúsculas, y de ahí salen tres problemas que ya aparecieron en las pruebas:

- **El cuestionario referencia nombres que nadie controla.** Equipos escribió `{ficha.ciudad }` con un espacio antes de la llave y el speech mostró el texto literal al encuestador. La expresión que reconoce referencias no admite espacios, tildes ni eñes, y nada avisa antes de publicar.
- **Las cuotas y las condiciones no ven los datos de la guía como datos.** El motor ya acepta propiedades de la ficha en una condición, pero el editor solo deja elegir una pregunta: para condicionar por una propiedad hay que escribir el árbol en JSON a mano. Las cuotas por propiedad comparan texto exacto, sin rangos.
- **Cada estudio inventa su vocabulario.** «segmento», «Segmento» y «seg\_cliente» son tres cosas distintas, y un cuestionario o una cuota no se pueden reutilizar entre estudios.

A eso se suman dos huecos operativos: ningún listado tiene filtro, y la sesión de un encuestador que cierra el navegador queda abierta. Lo segundo es grave en power y predictivo, porque **un puesto fantasma que figura como disponible hace que el pacer disque para nadie**, y cada atendida sin encuestador es un abandono que quema un caso.

### Objetivos

1. Que toda referencia del cuestionario a un dato de la guía o a una respuesta esté **verificada antes de publicar**: cero referencias rotas en versiones publicadas.
2. Que una propiedad de guía signifique **lo mismo en todos los estudios**, con tipo y categorías canónicas, y que cargar una guía haga explícito cómo entra cada columna.
3. Que cualquier condición — de cuestionario o de cuota — se pueda armar **sin escribir JSON**, incluidos rangos y combinaciones con Y, O y NO.
4. Que **ningún puesto sin conexión viva cuente como disponible** más de 90 segundos.
5. Que cualquier listado se pueda filtrar.

### No-objetivos

- **No se crean categorías desde la carga.** El vocabulario se define en el catálogo; permitirlo al cargar reintroduce el problema que el catálogo resuelve. Mismo criterio que R-MAP en `paneles`.
- **No hay compatibilidad con `{ficha.x}`.** Equipos lo decidió: no hay cuestionarios en uso real. Una versión que lo use no se publica.
- **No hay consultas entre estudios sobre los casos.** El catálogo es transversal; los valores son de cada caso y el caso muere con su estudio. Es la diferencia de fondo con `paneles`, donde la persona es transversal.
- **No hay paginación ni filtros del lado del servidor.** Los listados se cargan enteros hoy y filtrar en el navegador alcanza.
- **Los umbrales de la sesión no son configurables por estudio.** Son constantes del sistema; si hace falta, se vuelven parámetro después.

### Historias de usuario

**Administrador**

- Como administrador, quiero definir una vez qué es «segmento» y cuáles son sus valores, para que todos los estudios lo usen igual.
- Como administrador, quiero decir al cargar una guía a qué propiedad va cada columna y a qué categoría cada valor, para que el dato entre bien.
- Como administrador, quiero enterarme **antes de confirmar** qué teléfonos no se pueden discar y qué valores quedaron sin mapear, y no descubrirlo en una cuota que no cierra.
- Como administrador, quiero definir una cuota como «mujeres de 18 a 29 en Montevideo» sin escribir código.

**Investigador**

- Como investigador, quiero insertar una propiedad de guía en el speech eligiéndola de una lista, para no equivocarme al escribirla.
- Como investigador, quiero mostrar una pregunta solo a quienes tienen cierto valor en una propiedad de guía, eligiendo la propiedad y el valor.
- Como investigador, quiero que el sistema no me deje publicar un cuestionario con una referencia rota.

**Supervisor**

- Como supervisor, quiero cerrar la sesión de un encuestador desde la sala, para sacar de la operación un puesto que quedó colgado.
- Como supervisor, quiero que un puesto que se desconectó deje de figurar disponible solo, sin que tenga que detectarlo yo.

**Encuestador**

- Como encuestador, quiero filtrar la lista de estudios, porque nadie me saca de los que ya no trabajo y la lista crece.
- Como encuestador, quiero saber por qué se cerró mi sesión cuando vuelvo a entrar.

## C12 — Catálogo de propiedades de guía

Una **propiedad de guía** es un dato de cada caso que viene en la muestra: departamento, segmento, edad, nombre. Hoy no existe como entidad; desde este cambio se define una vez, en un catálogo que comparten todos los estudios, y cada guía dice cómo sus columnas se corresponden con él. El modelo es el de los atributos demográficos de `paneles` (`boveda/0008` y la spec R-MAP), con una diferencia: acá lo transversal es el vocabulario, no los valores.

**Terminología.** «Propiedad de guía» es el dato y su definición. «Ficha» sigue siendo la tarjeta que el encuestador ve en el puesto, que muestra esas propiedades. El manual y la interfaz cambian «propiedad de ficha» por «propiedad de guía» en todos lados.

### P0 — El catálogo

Tres tablas nuevas, en una migración nueva (regla 4):

| Tabla | Qué guarda |
| --- | --- |
| `propiedad_guia` | `clave`, `etiqueta`, `tipo` (`categorica`, `numerica` o `texto`), `descripcion`, `activa`, `orden`, `creada_por`, `creada_en` |
| `propiedad_categoria` | Las categorías canónicas de una propiedad categórica: `clave`, `etiqueta`, `orden`, `activa` |
| `caso_propiedad` | El valor de cada caso: `categoria_id`, `valor_num` o `valor_texto` según el tipo, y siempre `valor_crudo`, el valor tal como vino del archivo |

Reglas que tiene que hacer valer la base, no Python:

- La `clave` es un identificador: minúsculas, sin tildes ni espacios, `^[a-z][a-z0-9_]*$`, única. **No cambia una vez que hay valores cargados**, porque es lo que referencian los cuestionarios y las cuotas. El `tipo`, tampoco.
- Una propiedad o una categoría con valores **no se borra: se desactiva**. Deja de ofrecerse en cargas, selectores y condiciones nuevas, y conserva lo cargado.
- Un valor por caso y propiedad.
- Un valor categórico guarda la categoría canónica, nunca texto libre. El crudo va aparte.

La administración es una sección nueva, **Administración → Propiedades de guía**, del rol administrador: crear, editar etiqueta y descripción, ordenar, desactivar, y administrar las categorías. Toda alta, cambio o desactivación queda con autor y fecha. El investigador la ve en modo lectura.

### P0 — Cargar una guía con mapeo de columnas

Entre elegir el archivo y confirmar aparece un paso de **mapeo**. Cada columna del CSV tiene exactamente un destino:

| Destino | Qué hace |
| --- | --- |
| Teléfono | `telefono`, `telefono2`… como hoy |
| Columna reservada | `identificador`, `estrato`, `area`, `sustituto`, `grupo_sustituto`, como hoy |
| **Propiedad del catálogo** | Desplegable con buscador. Solo ofrece propiedades activas |
| Solo para la ficha | Se muestra al encuestador y nada más: no se puede referenciar en el cuestionario ni usar en condiciones ni cuotas |
| Ignorar | No entra |

La regla que separa los dos destinos del medio es simple y conviene escribirla en la pantalla: **todo lo que el cuestionario o una cuota vayan a usar tiene que estar en el catálogo**. Lo demás, si se quiere ver, es «solo para la ficha».

**El sistema propone, quien carga confirma.** Si el encabezado coincide con la clave o la etiqueta de una propiedad — sin distinguir mayúsculas, tildes ni espacios — el destino viene preseleccionado. Nunca se aplica solo.

**Las categóricas se mapean valor por valor**, como R-MAP: para cada valor distinto que aparece en esa columna, un desplegable con las categorías de la propiedad y la opción explícita «no mapear». La sugerencia por coincidencia de etiqueta funciona igual que la de columnas. Un valor sin mapear deja al caso **sin valor** en esa propiedad: no se inventa categoría ni se guarda el crudo como si fuera una.

**Las numéricas aceptan coma o punto decimal.** Un valor que no se puede leer como número se informa con su línea.

### P0 — El formato del teléfono, dicho antes y verificado antes de confirmar

La pantalla de carga dice el formato **antes** de elegir el archivo, con ejemplos. La regla es la de `invoke.telefono_discable`, la única que existe: el número normalizado tiene que tener **8 dígitos y empezar con 2, 4 o 9**.

| Se acepta | Se rechaza |
| --- | --- |
| `099 123 456`, `+598 99 123 456`, `0059899123456` | Números de 7 o de 9 dígitos después de normalizar |
| `2400 1234` (Montevideo), `4xxx xxxx` (interior) | Números que empiezan con otro dígito |
| Con espacios, puntos, guiones o paréntesis | Números de otro país |

El texto de la pantalla se arma a partir de esa regla, no se escribe aparte: si la regla cambia, la pantalla cambia sola.

### P0 — La revisión antes de confirmar

Antes de ingestar, la pantalla muestra todo lo que va a quedar mal, con cantidad de filas y ejemplos de líneas:

- Teléfonos no discables, con el motivo.
- Valores categóricos sin mapear, por propiedad.
- Valores numéricos ilegibles, por propiedad.
- Columnas que se van a ignorar.

Se puede confirmar igual — un código de no respuesta sin mapear es una decisión válida —, pero **de forma consciente**. El resumen de la carga terminada repite las mismas cuentas.

### P1

- **Recordar el mapeo.** Al cargar otra guía con los mismos encabezados, el mapeo de la anterior viene propuesto.
- **Remapear sin recargar.** Corregir el mapeo de una categórica y recalcular desde `valor_crudo`, con autor, fecha y cantidad de casos afectados. Es R-MAP.5 de `paneles`.

### P2

- **Propiedades derivadas**, como el tramo etario calculado desde la edad. No se construyen ahora, pero el modelo no tiene que impedirlas: en `paneles` existen con el tipo `derivado`.

### Lo que pasa con lo que ya está

`caso.propiedades` (el `jsonb` de hoy) queda como el almacén de lo «solo para la ficha». Los estudios cargados antes de este cambio son de prueba: **no se migran** al catálogo y se pueden volver a cargar.

### Criterios de aceptación de C12

- [ ] La base rechaza una `clave` con mayúsculas, tildes o espacios, y rechaza cambiar `clave` o `tipo` de una propiedad con valores.
- [ ] Una propiedad con valores no se puede borrar; desactivada, deja de ofrecerse y conserva lo cargado.
- [ ] Cargar un CSV con una columna `Departamento` propone la propiedad `departamento`, y no la aplica hasta que se confirma.
- [ ] Una columna categórica con un valor que no está en el catálogo aparece en la revisión con su cantidad de filas, y el caso queda sin valor en esa propiedad.
- [ ] Un CSV con un teléfono de 9 dígitos muestra la línea en la revisión **antes** de confirmar.
- [ ] El valor crudo se guarda siempre, mapeado o no.
- [ ] `python scripts/verificar_accesos.py` pasa con las tablas nuevas.

## C13 — Referencias del cuestionario que no se pueden escribir mal

El defecto que disparó esto es `{ficha.ciudad }`: un espacio antes de la llave, la expresión de reemplazo no lo reconoce, y el encuestador ve el texto literal. Se resuelve en tres capas, porque mientras se pueda escribir a mano el selector solo no alcanza.

### P0 — Sintaxis nueva

| Referencia | Pone |
| --- | --- |
| `{guia.clave}` | El valor de esa propiedad de guía para el caso. En una categórica, la **etiqueta** de la categoría |
| `{P1}` | El código respondido en P1, como hoy |
| `{P1.texto}` | La etiqueta de la opción elegida en P1, como hoy |

`{ficha.x}` deja de existir. Un caso sin valor en la propiedad muestra vacío, igual que hoy.

### P0 — Selector en el editor

Al lado de cada campo de texto del editor que admite referencias — speech, texto de la pregunta, ayuda, texto de las opciones, filas de grilla — hay dos acciones:

- **Insertar propiedad de guía**: abre el catálogo con buscador por clave o etiqueta, y pega `{guia.clave}` en la posición del cursor.
- **Insertar respuesta**: lo mismo con las variables del cuestionario, con la opción de insertar el código o la etiqueta.

La referencia se escribe siempre bien porque no la escribe una persona.

### P0 — Validación al guardar y al publicar

Toda llave `{…}` de un texto del cuestionario se valida contra la gramática y contra lo que existe:

- `{guia.clave}` con una clave que **existe y está activa** en el catálogo.
- `{VARIABLE}` o `{VARIABLE.texto}` con una variable **definida en el cuestionario**.
- Cualquier otra cosa entre llaves — un espacio, una tilde, `{ficha.x}`, una variable que no existe — es un error.

**Guardar borrador** lista los errores con su ubicación (bloque, pantalla, pregunta y campo) y guarda igual. **Publicar** no publica si hay uno solo. La validación vive en el servidor, en el mismo lugar que hoy valida contra el esquema, para que no la pueda saltear un cliente.

La validación es deliberadamente estricta y el reemplazo no se vuelve tolerante a espacios: hacer que `{ guia.ciudad }` funcione sería una tercera regla, a mantener igual en las dos implementaciones del motor, para un caso que el validador ya impide publicar.

### P0 — El reemplazo llega a todos los textos

Hoy el reemplazo se aplica al speech y al texto de la pregunta, pero no a la ayuda, a las opciones ni a las filas de grilla, que salen tal cual. Pasa a aplicarse en todos, en las dos implementaciones del motor (`motor.js` y `cuestionario.py`) y con casos nuevos en la batería compartida `tests/compartidos/`, como exige la regla 9.

### P1 — Aviso al activar el estudio

Si el cuestionario publicado usa `{guia.ciudad}` y **ninguna guía del estudio carga esa propiedad**, la activación lo avisa. No la bloquea: puede ser una guía que todavía no se cargó.

### Criterios de aceptación de C13

- [ ] Publicar un cuestionario con `{guia.ciudad }` falla y el error dice dónde está.
- [ ] Publicar con `{ficha.ciudad}` falla.
- [ ] Publicar con `{guia.ciudad}` funciona si `ciudad` existe y está activa, y falla si está desactivada.
- [ ] «Insertar propiedad de guía» pega la referencia en la posición del cursor, en los cinco tipos de campo.
- [ ] Una referencia en la ayuda, en una opción y en una fila de grilla se reemplaza en el puesto, y la batería compartida lo verifica en las dos implementaciones.
- [ ] Una categórica muestra la etiqueta de la categoría, no su clave.

## C14 — Un solo armador de condiciones

El motor **ya** sabe condicionar por un dato de la guía: `{"ficha": "segmento"}` es un operando válido en las dos implementaciones del lenguaje de expresiones. Lo que falta es el editor: la condición simple de hoy solo acepta una pregunta, y para cualquier otra cosa hay que escribir el árbol en JSON a mano. Las cuotas, por su lado, tienen tres tipos fijos que comparan texto exacto y no admiten rangos ni combinaciones.

La solución es **un único armador visual de condiciones**, el mismo componente en los cinco lugares que hoy aceptan una condición:

| Dónde | Qué condiciona |
| --- | --- |
| Pantalla → Mostrar solo si | Si la pantalla aparece |
| Pregunta → Mostrar solo si | Si la pregunta aparece, incluida la condición por propiedad de guía que pidió Equipos |
| Pantalla → Flujo | A qué pantalla saltar, o con qué disposición terminar |
| Pantalla → Validaciones | Qué combinación de respuestas es inválida |
| **Cuota** | Qué casos caen en la cuota |

### P0 — El armador

Cada condición simple tiene tres partes. El **operando** se elige con buscador entre las preguntas del cuestionario y las propiedades activas del catálogo, más `estrato` y `area`, que son columnas reservadas de la guía. Los **operadores** dependen del tipo del operando:

| Tipo | Operadores | El valor se elige con |
| --- | --- | --- |
| Categórica, o pregunta cerrada | es · no es · es alguna de · no es ninguna de · está vacía | Casillas con las categorías del catálogo, o con las opciones de la pregunta |
| Numérica, o pregunta numérica | = · ≠ · < · ≤ · > · ≥ · **entre** · está vacía | Uno o dos números |
| Texto, o pregunta abierta | es · contiene · está vacía | Texto |
| Pregunta múltiple | contiene · no contiene · cantidad elegida | Casillas, o un número |

Las condiciones se combinan en **grupos**: un grupo es Y u O, se puede negar, y puede contener otros grupos. Eso es un paréntesis sin escribirlo. Con eso, «mujeres de 18 a 29 en Montevideo o Canelones» es un grupo Y de tres condiciones.

Debajo del armador hay siempre una **lectura en castellano** de la condición armada — «sexo es Mujer **y** edad entre 18 y 29 **y** departamento es alguna de Montevideo, Canelones» — para verificarla sin leer el árbol.

**El JSON sigue existiendo como escape**, para lo que el armador no representa, como una fórmula. Una condición armada visualmente tiene que poder ir y volver al JSON sin perder nada; una escrita a mano que el armador no puede representar se muestra como JSON, en solo lectura, con la opción de editarla como texto.

### P0 — Cambios en el lenguaje de expresiones

Dos, y los dos siguen la regla 9: se hacen en `expresiones.py` y `expresiones.js` a la vez, con casos nuevos en la batería compartida.

- **El operando `{"guia": "clave"}`** reemplaza a `{"ficha": "clave"}`, que deja de aceptarse. En una categórica evalúa a la **clave** de la categoría, que es estable; la etiqueta es solo para mostrar.
- **El operador `entre`**: `{"op": "entre", "args": [x, a, b]}`, verdadero si `a ≤ x ≤ b`, **con los dos extremos incluidos**. Con `x` vacío es falso. Se agrega en vez de usar dos comparaciones con `and` porque el armador tiene que poder leer el rango como rango al volver del JSON.

### P0 — Las cuotas pasan a ser una condición

Una cuota es un **nombre, un objetivo** — absoluto o porcentaje del objetivo del estudio, como hoy — **y una condición armada**. Los tres tipos fijos (`pregunta`, `propiedad`, `area`) dejan de existir como elección del usuario. Las cuotas cruzadas, como sexo por tramo de edad, son simplemente varias cuotas con condiciones Y.

**Dónde se evalúa una cuota se deduce de su condición**, y el armador lo dice debajo:

| La condición usa | Se evalúa | Efecto cuando se llena |
| --- | --- | --- |
| Solo propiedades de guía, `estrato` o `area` | **Antes de discar** | El caso sale del pool: no se gasta una llamada en él |
| Al menos una respuesta | **Durante la entrevista**, en cada pantalla | «Fuera de cuota», como hoy |

Una condición mixta — propiedad **y** respuesta — es de la segunda fila: no puede filtrar el pool, porque el pool no sabe qué va a responder la persona. El armador muestra «esta cuota se controla durante la entrevista» para que quien la arma no espere el otro comportamiento.

### P0 — Un solo evaluador de cuotas, en la base

Las cuotas ya se evalúan en SQL en los tres momentos en que importan: el conteo de logradas (`invoke.caso_en_cuota`, que usa `invoke.cuota_avance`), la exclusión del pool (`invoke.propiedades_llenas` y `invoke.areas_llenas`) y el control en vivo durante la entrevista (`invoke.evaluar_cuotas`, que recibe las respuestas en curso). La regla 3 lo exige: el conteo de cuotas es una invariante de la base.

Por eso el árbol de una cuota necesita un **evaluador en SQL**, que lea `caso_propiedad` para los operandos de guía y las respuestas — vigentes o en curso — para los de pregunta. Las tres funciones de arriba pasan a usarlo. Es una **tercera implementación** del lenguaje, y ese es el riesgo técnico principal de este encargo: si diverge de las otras dos, una misma persona puede ver una pregunta que la cuota cuenta distinto.

La condición que lo controla: **el evaluador SQL corre la misma batería compartida que las implementaciones de Python y JavaScript**, para el subconjunto de operadores que el armador produce. Si un operador no está en ese subconjunto, la base rechaza guardar una cuota que lo use.

### P0 — Migración de las cuotas

`invoke.cuota` suma la columna `condicion` (`jsonb`). Una migración nueva convierte cada cuota existente en su condición equivalente — una de pregunta `CANALES` con valores `{1}` pasa a `CANALES contiene 1` — y deja `tipo`, `pregunta`, `propiedad` y `valores` sin uso. No se eliminan en esta migración.

### P1

- **Vista previa de la cuota**: al armar una cuota por propiedades, cuántos casos de la muestra cargada caen en ella. Avisa de una cuota imposible — objetivo 200, 40 casos en la muestra — antes de salir a campo.

### Criterios de aceptación de C14

- [ ] «Mostrar esta pregunta solo si segmento es Privado» se arma eligiendo la propiedad y la categoría, sin escribir nada, y funciona en el puesto.
- [ ] Una cuota «edad entre 18 y 29» cuenta a quien tiene 18 y a quien tiene 29, y no a quien tiene 30.
- [ ] Un grupo O negado dentro de un grupo Y se arma, se guarda, se reabre idéntico y se lee bien en castellano.
- [ ] Una cuota solo por propiedades, llena, saca del pool a los casos que la cumplen: el próximo pedido no entrega ninguno.
- [ ] Una cuota mixta no saca a nadie del pool y produce «Fuera de cuota» durante la entrevista.
- [ ] El evaluador SQL pasa la batería compartida completa del subconjunto, y un test falla si una implementación agrega un operador que las otras no tienen.
- [ ] Las cuotas existentes, migradas, dan las mismas logradas antes y después de la migración.
- [ ] El editor ya no ofrece escribir la condición simple a mano ni muestra el campo de JSON por defecto.

## C15 — Filtros en todos los listados

Ningún listado del sistema tiene filtro. Verificado en `aa0771e`: ningún archivo de `web/js/` busca ni filtra. Algunos listados crecen sin que nadie los poda: la lista de estudios del encuestador, por ejemplo, suma cada estudio activo al que lo asignan, y la coordinación no necesariamente lo saca cuando deja de trabajarlo.

### P0 — Un solo componente

Un componente de filtro en `web/js/comun.js`, reutilizado en todos los listados. No se escriben dieciséis filtros aparte: divergirían en comportamiento al primer arreglo hecho de un solo lado.

Lo que hace:

- Una caja de texto que busca en las columnas que el listado declara, sin distinguir mayúsculas ni tildes, mientras se escribe.
- Uno o dos desplegables opcionales por listado, para los campos con valores cerrados — estado, rol, tipo.
- La cuenta de lo que se ve: «12 de 48».
- Cuando no hay resultados, lo dice y ofrece limpiar el filtro. Nunca una tabla vacía sin explicación.
- El filtro se conserva mientras la página esté abierta. Al recargar, se limpia.

Filtra en el navegador, sobre el listado ya cargado: todos se cargan enteros hoy. La consola de supervisión se actualiza sola, así que en la sala el filtro **se reaplica en cada actualización** y no se pierde.

### P0 — Los dieciséis listados

| Pantalla | Listado | Busca en | Desplegables |
| --- | --- | --- | --- |
| Administración | Estudios | Código, nombre, cliente | Estado, modo de discado |
|  | Encuestadores asignados | Nombre | Asignado o no |
|  | Guías cargadas | Nombre | Origen |
|  | Cuotas | Nombre | Dónde se evalúa (C14) |
|  | Productividad, en reportes | Encuestador | — |
|  | Usuarios | Nombre, correo | Rol |
|  | **Propiedades de guía** (C12) | Clave, etiqueta | Tipo, activa |
| Supervisión | Puestos de la sala | Nombre | Estado del puesto |
|  | Parciales | Encuestador, identificador del caso | — |
|  | Revisión de AMD | Identificador del caso | Revisada o pendiente |
|  | Fuera de marco | Encuestador | — |
|  | Revisión prioritaria de grabaciones | Encuestador, identificador del caso | — |
| Puesto | **Estudios del encuestador** | Código, nombre, cliente | Modo de discado |
| Tablero | Resumen | Estudio | Estado |
|  | Sala | Encuestador | — |
| Editor | Estructura del cuestionario | Variable, texto de la pregunta | — |

En el editor, filtrar no oculta la estructura: muestra las pantallas que contienen una coincidencia, con la coincidencia resaltada, para no perder el contexto de dónde está cada pregunta.

**Quedan afuera cuatro listas fijas y cortas**, que no crecen con el uso: reintentos por disposición, franjas horarias, casos del marco por grupo e historial del caso. Las tres primeras están acotadas por el diccionario y la configuración del estudio; el historial es de un solo caso.

### P1

- **Una prueba que vigile la regla.** Que falle si una pantalla nueva dibuja una tabla con más de, por ejemplo, diez filas posibles sin el componente. Si no se puede escribir de forma confiable, alcanza con la lista de arriba como prueba de que los dieciséis lo tienen.

### P2

- **Filtros del lado del servidor y paginación**, cuando un listado deje de poder cargarse entero. El componente tiene que poder pasarle el filtro a la API sin cambiar su interfaz.

### Criterios de aceptación de C15

- [ ] Los dieciséis listados de la tabla tienen el filtro, y todos usan el mismo componente.
- [ ] Buscar «montevideo» encuentra «Montevideo», y buscar «nunez» encuentra «Núñez».
- [ ] El contador dice cuántos se ven de cuántos hay.
- [ ] En la sala en vivo, el filtro sigue aplicado después de cada actualización automática.
- [ ] Un filtro sin resultados lo dice y ofrece limpiarlo.

## C16 — La sesión del encuestador

Hoy una sesión solo se cierra cuando el encuestador toca «Salir». Si cierra la pestaña, se le corta internet o se va y deja el navegador abierto, el puesto queda en el estado en que estaba. El navegador ya manda un `ping` por el WebSocket de la sala, pero del lado del servidor nadie actúa cuando deja de llegar.

Eso tiene tres consecuencias, de menor a mayor gravedad:

- La sala muestra puestos que no existen.
- Las horas de sesión del reporte de productividad quedan mal: la vista `invoke.sesion` corta una sesión sin cierre en el último evento del participante, que puede estar muy lejos del momento real en que se fue.
- **En power y predictivo, un puesto fantasma que figura disponible y con audio hace que el pacer origine llamadas para él.** Cuando alguien atiende y no hay nadie del otro lado, es un abandono: quema un caso. Es la consecuencia que hace urgente este punto antes de usar power.

### P0 — Cerrar la sesión desde la sala

Cada tarjeta de puesto suma la acción **«Cerrar sesión»**, del rol supervisor, con confirmación. Al confirmar:

1. Si hay una llamada en curso, se cuelga.
2. Si el puesto tiene un caso asignado, el caso vuelve a la cola, sin contar intento, con el motivo `cierre_supervisor`.
3. Se registra `sesion_finalizada` con el motivo `supervisor` y el supervisor como autor.
4. El navegador del encuestador muestra «La supervisión cerró tu sesión» y vuelve a la elección de estudio.

Si la llamada ya terminó pero falta clasificarla, el diálogo de confirmación lo advierte: «hay un intento sin clasificar; si cerrás la sesión queda sin disposición». Qué disposición le corresponde a ese intento es una pregunta abierta, más abajo.

### P0 — El latido

El navegador manda un **latido cada 30 segundos** por el WebSocket de la sala, que ya existe. El latido lleva cuántos segundos pasaron desde la última interacción del encuestador — mouse, teclado o toque — en esa pestaña.

El servicio `sala` guarda el último latido de cada participante en una tabla operativa nueva, `invoke.latido` (`participante_id`, `visto_en`, `interaccion_en`), con un `upsert`. Tiene que ser una tabla aparte por dos razones: `participante_estado` es una proyección que solo escribe el disparador de eventos (regla 2), y `sala` puede correr hasta en tres instancias, así que el dato no puede vivir en la memoria de una.

`invoke.latido` **no es un hecho**: se sobrescribe, ningún reporte la lee y no entra al log. Sus GRANT van a `db/accesos_esperados.txt` en el mismo cambio.

### P0 — Los dos cierres automáticos

Los decide **un único proceso**: el bucle del `pacer`, que corre con exactamente una instancia, cada 30 segundos y para todos los estudios activos, no solo los de power y predictivo. Así nunca hay dos procesos cerrando la misma sesión.

| Situación | Umbral | Qué se registra |
| --- | --- | --- |
| **Conexión caída** | 90 segundos sin latido | `sesion_finalizada` con motivo `sin_latido` |
| **Pestaña abierta sin uso** | 20 minutos sin interacción y sin llamada en curso | `sesion_finalizada` con motivo `inactividad` |

En los dos casos, si había un caso asignado vuelve a la cola sin contar intento, igual que en el cierre desde la sala.

**La hora del cierre es la real, no la de la detección.** El evento se registra con `ocurrido_en` igual al último latido, en el primer caso, o a la última interacción, en el segundo. Si no, cada cierre automático le sumaría 90 segundos o 20 minutos de más a las horas de sesión.

Los umbrales son constantes del sistema, configurables por variable de entorno, no por estudio.

### P0 — La llamada entregada a nadie, en power y predictivo

En power y predictivo la llamada llega al puesto ya conectada. Si el encuestador no interactúa en los **15 segundos** siguientes, el puesto pasa a **pausa** de inmediato, con el motivo `no_atendio`, para que el pacer deje de originar para él. La llamada en curso se queda en el puesto: la persona ya está en línea y no hay a dónde mandarla mejor. La tarjeta del puesto se marca en la sala para que la supervisión intervenga.

Esto no reemplaza al latido: lo complementa. El latido detecta el puesto que se fue en 90 segundos; esto evita que en esos 90 segundos le sigan entregando llamadas.

### P0 — El encuestador sabe qué pasó

Cuando un encuestador vuelve a entrar después de un cierre que no hizo él, la pantalla le dice por qué y cuándo: «Tu sesión se cerró a las 15:42 porque se perdió la conexión», o «porque no hubo actividad durante 20 minutos», o «porque la cerró la supervisión».

### Costo

Cero. El latido viaja por el WebSocket que ya existe, el registro lo escribe el servicio `sala` que ya corre, y el control lo hace el bucle del `pacer`, que ya está siempre prendido. Con 20 puestos son 40 escrituras por minuto en una tabla de 20 filas: no se nota en la base.

### Criterios de aceptación de C16

- [ ] Cerrar la pestaña de un puesto disponible lo saca de disponible en menos de 2 minutos, y la sesión queda cerrada a la hora del último latido.
- [ ] Un puesto con la pestaña abierta y sin interacción durante 20 minutos se cierra; uno en llamada durante 25 minutos, no.
- [ ] Con el pacer en power, un puesto sin latido no cuenta como agente disponible.
- [ ] Un caso asignado a una sesión que se cierra sola vuelve a la cola sin intento contado.
- [ ] «Cerrar sesión» desde la sala cuelga la llamada en curso, devuelve el caso y deja registrado quién la cerró.
- [ ] Una llamada entregada en power a un puesto que no interactúa en 15 segundos lo pasa a pausa.
- [ ] El encuestador que vuelve ve el motivo y la hora del cierre.
- [ ] `python scripts/verificar_accesos.py` pasa con `invoke.latido`.

## Cómo se mide, qué falta decidir y en qué orden

### Métricas

El sistema todavía no tiene encuestadores, así que las métricas son de corrección y se miden en el primer operativo real, no de adopción.

| Métrica | Meta | Cómo se mide |
| --- | --- | --- |
| Intentos clasificados sin llamada | 0 | La consulta de «Los datos que ya se perdieron», sobre el operativo |
| Referencias rotas en versiones publicadas | 0 | Garantizado por la validación de C13; se verifica recorriendo las versiones |
| Columnas de la guía que entraron como texto libre al cuestionario | 0 | Toda referencia es `{guia.clave}` |
| Puestos sin latido contados como disponibles por el pacer | 0 | Cruce de los eventos `pacer_ajuste` con `invoke.latido` |
| Abandonos con el puesto destino sin latido | 0 | Eventos `llamada_abandonada` cruzados con `invoke.latido` |
| Diferencia entre la hora de cierre registrada y el último latido | Menos de 30 s | `sesion_finalizada` contra `invoke.latido` |

### Preguntas abiertas

Ninguna bloquea el arranque. Cada una tiene un valor por defecto que Claude Code puede implementar si nadie contesta antes.

- [ ] **Qué disposición lleva un intento conectado y sin clasificar cuando se cierra la sesión** — desde la sala o por latido. *Coordinación de campo.* Por defecto: ninguna; el caso vuelve a la cola y la llamada queda en el CDR como terminada sin disposición, visible para la supervisión.
- [ ] **Quién administra el catálogo de propiedades.** *Equipos.* Por defecto: solo el rol administrador; el investigador lo ve.
- [ ] **Si el sistema arranca con propiedades sembradas** — nombre, saludo, departamento, sexo, edad — o con el catálogo vacío. *Equipos.* Por defecto: vacío, para no imponer un vocabulario que después haya que desactivar.
- [ ] **Si los 20 minutos de inactividad sirven para todos los modos.** *Coordinación de campo.* Por defecto: sí. En power, esperar 20 minutos sin que entre ninguna llamada ya es en sí una señal de que algo anda mal.

### Orden de implementación

1. **C11**, antes que todo: es el único que hoy pierde datos.
2. **C12**, el catálogo, porque C13 y C14 lo necesitan.
3. **C13**, las referencias.
4. **C14**, el armador y las cuotas. Es el más grande y el del riesgo técnico: el evaluador SQL.
5. **C16**, la sesión. Es independiente de los anteriores y tiene que estar antes de usar power o predictivo con encuestadores reales.
6. **C15**, los filtros. Independiente; va al final porque el listado de propiedades y el de cuotas cambian con C12 y C14.

La suite entera tiene que seguir verde al cerrar cada uno: `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .`. Y `docs/manual.md` se actualiza en el mismo cambio que cada parte: «propiedad de guía» en lugar de «propiedad de ficha», la sección del catálogo para el administrador, el armador para el investigador, y el cierre de sesión para el supervisor y el encuestador.
